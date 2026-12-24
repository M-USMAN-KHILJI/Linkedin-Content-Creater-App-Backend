from datetime import date
from unittest.mock import AsyncMock

import pytest

from app.integrations.ai import post_pipeline as pipeline
from app.integrations.ai import research
from app.integrations.ai.grounding import clean_text, find_date, find_quote, missing_numbers

TEXT = clean_text(
    "On **December 9, 2026**, Acme announced the [Widget Server](https://a.com/x). "
    "It lets supported agents connect with Widget Studio. Pricing was not published by Acme. "
    "Acme says it cut drawing time by 60 to 80 percent."
)
SOURCE = {"title": "Acme news", "url": "https://acme.com/n", "official": True, "text": TEXT}


def raw_fact(quote, fact="Acme announced the Widget Server.", source=1):
    return {"fact": fact, "kind": "news", "source": source, "quote": quote}


GOOD_QUOTES = [
    "Acme announced the Widget Server",
    "It lets supported agents connect with Widget Studio",
    "Pricing was not published by Acme",
    "Acme says it cut drawing time by 60 to 80 percent",
]


def test_quotes_must_really_be_in_the_source():
    assert "December 9, 2026" in find_quote(TEXT, "Acme announced the Widget Server.")
    assert find_quote(TEXT, "Acme announced the Widget Cloud Server") is None
    assert find_quote(TEXT, "Acme announced ... Widget Studio") is None
    assert find_quote(TEXT, "Acme") is None


def test_numbers_must_be_in_the_evidence():
    assert missing_numbers("Cut by 60-80% on December 9, 2026", TEXT) == []
    assert missing_numbers("Cut by 90%", TEXT) == ["90"]
    assert missing_numbers("4,900 people in 09", "4900 people, 9") == []
    assert missing_numbers("won $275,000", "the $275k Grand Prize") == []


@pytest.mark.parametrize(
    "item",
    [
        raw_fact("Acme announced a brand new database"),
        raw_fact(GOOD_QUOTES[0], source=2),
        raw_fact(GOOD_QUOTES[0], source=None),
        "not a fact",
    ],
)
def test_unproven_facts_are_dropped(item):
    assert pipeline.verify_facts([item], [SOURCE]) == []


def test_summary_with_an_invented_number_falls_back_to_the_quote():
    item = raw_fact(GOOD_QUOTES[3], fact="Acme cut drawing time by 95 percent.")
    assert pipeline.verify_facts([item], [SOURCE])[0]["fact"] == GOOD_QUOTES[3]


@pytest.mark.parametrize("text", ["Dec. 9, 2026", "9 December 2026", "2026-12-09", "December 9th 2026"])
def test_dates_are_found_in_common_formats(text):
    assert find_date(f"Posted {text} by Acme", date(2026, 12, 9))
    assert find_date(f"Posted {text} by Acme", date(2026, 12, 19)) is None


def test_date_of_a_linked_article_is_not_this_articles_date():
    text = "Read next December 7, 2026 Another article Dec 8, 2026"
    assert find_date(text, date(2026, 12, 7)) is None
    assert find_date(text, date(2026, 12, 8)) is None


def test_html_powers_keep_their_meaning():
    assert clean_text("3 × 10<sup>9</sup> cycles") == "3 × 10^9 cycles"


@pytest.mark.parametrize(("day", "expected"), [("2026-12-09", 1), ("2026-12-22", 0)])
def test_announcement_date_must_be_in_the_source(day, expected):
    fact = pipeline._announcement_fact({"announced_on": day, "announced_source": 1}, [SOURCE], 1)
    assert bool(fact) == bool(expected)


def sentence(text, kind="fact"):
    return {"text": text, "kind": kind, "facts": [1]}


SENTENCES = ["Acme announced it.", "Agents can connect.", "Pricing is missing.", "It is a big shift."]
WRITTEN = {
    "paragraphs": [[sentence(s) for s in SENTENCES], [sentence("What do you think?", "question")]],
    "hashtags": ["#AI"],
    "image_prompt": "A lab",
}
PLAN = {"open_ended": False, "search_query": "acme", "not_before": None, "official_domains": []}
FACTS = {"announced_on": "2026-12-09", "facts": [raw_fact(q) for q in GOOD_QUOTES]}


def review(problems=None, skip=()):
    problems = problems or {}
    return {
        "sentences": [
            {"id": i, "problem": None, "replacement": None, **problems.get(i, {})}
            for i in range(1, 6)
            if i not in skip
        ]
    }


@pytest.fixture
def run(monkeypatch):
    monkeypatch.setattr(pipeline.prompts, "today", lambda: date(2026, 12, 22))

    async def _run(*answers, edited=None):
        if len(answers) > 2 and "paragraphs" in answers[2]:
            # The editing pass keeps the draft as it is unless a test says otherwise.
            edited = edited or {"paragraphs": answers[2]["paragraphs"]}
            answers = (*answers[:3], edited, *answers[3:])
        gemini = AsyncMock(side_effect=answers)
        found = {k: v for k, v in SOURCE.items() if k != "text"}
        search = AsyncMock(return_value=[{**found, "content": TEXT, "full_text": ""}])
        monkeypatch.setattr(pipeline, "call_gemini", gemini)
        monkeypatch.setattr(pipeline, "search_web", search)
        return await pipeline.create_draft("Acme news", []), gemini

    return _run


async def test_clean_post_is_returned_with_its_sources(run):
    draft, _ = await run(PLAN, FACTS, WRITTEN, review())
    assert draft["post_text"] == " ".join(SENTENCES) + "\n\nWhat do you think?"
    assert [s["url"] for s in draft["sources"]] == ["https://acme.com/n"]


async def test_unsupported_sentence_is_removed_and_the_result_reviewed_again(run):
    bad = {4: {"problem": "not in evidence"}}
    draft, gemini = await run(PLAN, FACTS, WRITTEN, review(bad), review(skip=[4]))
    assert "big shift" not in draft["post_text"]
    assert gemini.await_count == 6
    # The next review must know what the reader can no longer see.
    assert "It is a big shift." in gemini.await_args.args[0]


async def test_replacement_is_reviewed_and_may_not_add_numbers(run):
    fixes = {
        3: {"problem": "vague", "replacement": "Acme published no pricing."},
        4: {"problem": "unsupported", "replacement": "It is 95 percent faster."},
    }
    draft, gemini = await run(PLAN, FACTS, WRITTEN, review(fixes), review(skip=[4]))
    assert "Acme published no pricing." in draft["post_text"]
    assert "95" not in draft["post_text"]
    assert gemini.await_count == 6


async def test_invented_number_is_removed_even_if_the_reviewer_misses_it(run):
    written = {**WRITTEN, "paragraphs": [[sentence(s) for s in SENTENCES[:3] + ["It has 700 users."]]]}
    draft, _ = await run(PLAN, FACTS, written, review(), review())
    assert "700" not in draft["post_text"]


async def test_claim_marked_different_counts_as_a_problem(run):
    bad = {4: {"claims": [{"claim": "big shift", "evidence_says": None, "same": False}]}}
    draft, _ = await run(PLAN, FACTS, WRITTEN, review(bad), review(skip=[4]))
    assert "big shift" not in draft["post_text"]


async def test_internal_labels_never_reach_the_post(run):
    written = {**WRITTEN, "paragraphs": [[sentence(s) for s in SENTENCES[:3] + ["A general web source agrees."]]]}
    draft, _ = await run(PLAN, FACTS, written, review(), review())
    assert "general web" not in draft["post_text"]


async def test_post_that_never_passes_review_is_refused(run):
    unreviewed = review(skip=[2])
    with pytest.raises(pipeline.NotEnoughEvidenceError):
        await run(PLAN, FACTS, WRITTEN, *[unreviewed] * pipeline.MAX_REVIEWS)


def lines(*items):
    return [{"paragraph": p, "text": t, "kind": k} for p, t, k in items]


def test_credits_are_not_repeated_and_use_the_publisher_name():
    joined = pipeline._join(
        lines(
            (0, "According to blog.acme.com, it is out.", "fact"),
            (0, "Agents can connect, as stated by blog.acme.com.", "fact"),
            (1, "As noted by blog.acme.com, updates are automatic.", "fact"),
            (1, "According to blog.acme.com, it is 156x faster.", "fact"),
            (2, "According to Beta, it is new.", "fact"),
            (2, "It needs care.", "opinion"),
        ),
        {"blog.acme.com": "Acme"},
    )
    assert joined == (
        "According to Acme, it is out. Agents can connect."
        "\n\nUpdates are automatic. It is 156x faster."
        "\n\nAccording to Beta, it is new. It needs care."
    )


def test_context_ends_at_a_full_sentence():
    text = "The Widget Server is very fast. " + "a " * 145 + "it dropped from 60 seconds to 5. Next."
    assert find_quote(text, "The Widget Server is very fast").endswith("to 5.")


def test_half_comparisons_are_caught():
    assert pipeline.HALF_COMPARISON.search("Latency dropped from 60 seconds.")
    assert not pipeline.HALF_COMPARISON.search("Latency dropped from 60 seconds to 5.")
    assert not pipeline.HALF_COMPARISON.search("It expands from 50 languages to 103 languages.")


def test_repeated_speakers_are_dropped():
    joined = pipeline._join(
        lines(
            (0, "Acme announced that it is out.", "fact"),
            (0, "Acme also announced that queries are stable.", "fact"),
            (1, "However, Acme announced that caching is off.", "fact"),
            (1, "Beta says that it is slow.", "fact"),
        )
    )
    assert joined == (
        "Acme announced that it is out. Queries are stable."
        "\n\nHowever, caching is off. Beta says that it is slow."
    )


def test_dated_and_doubled_credits():
    joined = pipeline._join(
        lines(
            (0, "According to Acme on May 1, 2026, it is out.", "fact"),
            (0, "Acme announced a server, according to the Acme Blog.", "fact"),
            (1, "It is new.", "fact"),
            (1, "According to the Acme Blog, it works.", "fact"),
        )
    )
    assert joined == (
        "According to Acme on May 1, 2026, it is out. Acme announced a server."
        "\n\nIt is new. It works."
    )


def test_figures_in_a_new_paragraph_keep_their_credit():
    joined = pipeline._join(
        lines(
            (0, "According to Acme, it is out.", "fact"),
            (0, "It is new.", "fact"),
            (1, "According to Acme, it is 156x faster.", "fact"),
            (1, "It is small.", "fact"),
        )
    )
    assert joined.endswith("According to Acme, it is 156x faster. It is small.")


def test_one_line_paragraphs_are_joined_but_the_question_stands_alone():
    joined = pipeline._join(
        lines((0, "A.", "fact"), (1, "B.", "fact"), (2, "C.", "fact"), (3, "D?", "question"))
    )
    assert joined == "A. B.\n\nC.\n\nD?"


async def test_opinion_that_repeats_a_fact_is_removed(run):
    fact = "Existing speech integrations move to the new version with no code changes."
    opinion = "To me, the useful part is that existing speech integrations move with no code changes."
    written = {
        **WRITTEN,
        "paragraphs": [[*(sentence(s) for s in [*SENTENCES[:3], fact]), sentence(opinion, "opinion")]],
    }
    draft, _ = await run(PLAN, FACTS, written, review(), review())
    assert fact in draft["post_text"]
    assert "To me" not in draft["post_text"]


async def test_image_prompt_with_a_screen_is_rewritten(run):
    written = {**WRITTEN, "image_prompt": "A monitor showing code"}
    draft, _ = await run(PLAN, FACTS, written, review(), {"image_prompt": "Friends talking"})
    assert draft["image_prompt"] == "Friends talking"


async def test_edited_version_is_the_one_reviewed_and_returned(run):
    better = {"paragraphs": [[sentence(s) for s in ["Acme now connects agents.", *SENTENCES[1:3]]]]}
    draft, gemini = await run(PLAN, FACTS, WRITTEN, review(), edited=better)
    assert draft["post_text"].startswith("Acme now connects agents.")
    assert "Acme now connects agents." in gemini.await_args.args[0]


async def test_unusable_edit_keeps_the_first_draft(run):
    draft, _ = await run(PLAN, FACTS, WRITTEN, review(), edited={"paragraphs": []})
    assert draft["post_text"].startswith(SENTENCES[0])


async def test_editor_is_told_when_the_main_news_is_missing(run):
    first, last = WRITTEN["paragraphs"]
    buried = {**WRITTEN, "paragraphs": [[{**s, "facts": [2]} for s in first], last]}
    for written, missing in ((WRITTEN, False), (buried, True)):
        _, gemini = await run(PLAN, FACTS, written, review())
        assert ("This must be fixed" in gemini.await_args_list[3].args[0]) is missing


async def test_facts_are_collected_again_when_the_main_news_has_no_real_quote(run):
    invented = {**FACTS, "facts": [raw_fact("Acme doubled the speed of everything"), *FACTS["facts"]]}
    draft, gemini = await run(PLAN, invented, FACTS, WRITTEN, WRITTEN, review())
    assert draft["post_text"].startswith(SENTENCES[0])
    assert "- Acme doubled the speed of everything" in gemini.await_args_list[2].args[0]


async def test_an_unsafe_question_never_sinks_the_post(run):
    bad = {5: {"problem": "assumes something"}}
    draft, gemini = await run(PLAN, FACTS, WRITTEN, review(bad))
    assert draft["post_text"].endswith("\n\n" + pipeline.FALLBACK_QUESTION)
    assert gemini.await_count == 5


async def test_a_deleted_sentence_is_first_restated_from_its_fact(run):
    paragraph = [{**sentence(s), "facts": [n]} for n, s in enumerate(SENTENCES, 1)]
    written = {**WRITTEN, "paragraphs": [paragraph, WRITTEN["paragraphs"][1]]}
    draft, _ = await run(PLAN, FACTS, written, review({2: {"problem": "added a word"}}), review())
    assert SENTENCES[1] not in draft["post_text"]
    assert raw_fact(GOOD_QUOTES[1])["fact"] in draft["post_text"]


async def test_later_reviews_only_need_to_judge_what_changed(run):
    fix = {2: {"problem": "vague", "replacement": "Agents can now connect."}}
    draft, gemini = await run(PLAN, FACTS, WRITTEN, review(fix), review(skip=[1, 3, 4, 5]))
    assert "Agents can now connect." in draft["post_text"]
    assert "Sentences [1, 3, 4, 5] were already checked" in gemini.await_args.args[0]


async def test_a_changed_sentence_must_be_reviewed_again(run):
    fix = {2: {"problem": "vague", "replacement": "Agents can now connect."}}
    unjudged = review(skip=[1, 2, 3, 4, 5])
    with pytest.raises(pipeline.NotEnoughEvidenceError):
        await run(PLAN, FACTS, WRITTEN, review(fix), *[unjudged] * (pipeline.MAX_REVIEWS - 1))


async def test_reviews_use_the_thinking_mode(run):
    _, gemini = await run(PLAN, FACTS, WRITTEN, review())
    assert gemini.await_args.kwargs == {"think": True}


async def test_too_few_facts_is_refused(run):
    with pytest.raises(pipeline.NotEnoughEvidenceError):
        few = {**FACTS, "facts": FACTS["facts"][:2]}
        await run(PLAN, few, few)


@pytest.mark.parametrize("announced", ["2026-11-01", "2027-01-05", None])
async def test_development_outside_the_requested_dates_is_refused(run, announced):
    with pytest.raises(pipeline.NotEnoughEvidenceError):
        await run({**PLAN, "not_before": "2026-12-08"}, {**FACTS, "announced_on": announced})


async def test_search_puts_official_pages_first_without_duplicates(monkeypatch):
    payloads = []

    def page(url, text):
        return {"title": "", "url": url, "content": text, "full_text": ""}

    async def search(query, limit, not_before, domains=None):
        payloads.append(domains)
        if domains:
            return [page("https://www.acme.com/x", "a")]
        return [page("https://blog.com", "b"), page("http://acme.com/x/#top", "c"), page("https://copy.com", "b")]

    monkeypatch.setattr(research, "_search", search)
    monkeypatch.setattr(research, "get_api_key", lambda _: "k")
    found = await research.search_web("q", ["www.acme.com", "github.com", "not a domain"])
    assert [(s["url"], s["official"]) for s in found] == [
        ("https://www.acme.com/x", True),
        ("https://blog.com", False),
    ]
    assert payloads == [None, ["acme.com"]]
