"""Turns a user's prompt into a post whose every sentence is backed by a source.

Facts are collected first and their quotes verified in code, the post is written only from those
facts and improved by an editing pass, and each sentence is then reviewed until no unsupported one is left.
"""

import asyncio
import logging
import re
from datetime import date

from app.integrations.ai import prompts
from app.integrations.ai.grounding import clean_text, find_date, find_quote, missing_numbers
from app.integrations.ai.llm_client import LLMError, call_gemini
from app.integrations.ai.research import merge_sources, search_web

logger = logging.getLogger(__name__)

OFFICIAL_TEXT_CHARS = 40000  # Long announcements put results and limits far down the page.
GENERAL_TEXT_CHARS = 6000
PICK_TEXT_CHARS = 1500
MAX_CAVEAT_RESULTS = 3
MIN_FACTS = 4
MIN_FACT_SENTENCES = 3
MAX_REVIEWS = 5
MAX_SECONDS = 240  # The app waits 360 seconds; making the image can take 120 of them.
# Wording from our own prompts that means nothing to a reader.
INTERNAL_LABELS = re.compile(r"general web|official or primary|\bfacts? \[?\d", re.IGNORECASE)

OPENING_CREDIT = re.compile(r"(?:According to|As (?:noted|stated|reported) by) ([^,]{2,80}), (?=\S)")
CLOSING_CREDIT = re.compile(
    r",? (?:according to|as (?:noted|stated|reported) (?:by|on)) ([^,]{2,80}?)(?=[.]$)"
)
# "Latency dropped from 60 seconds." without saying what it dropped to.
HALF_COMPARISON = re.compile(
    r"\b(?:drop|fell|fall|rose|ris|grew|grow|increas|decreas|reduc|improv|expand|went)\w*\b"
    r"[^.]{0,60}? from \W?\d(?!.*\bto\b)",
    re.IGNORECASE,
)
SELF_CREDIT = re.compile(
    r"(?:The )?(\w+)(?: \w+){0,2} (?:announced|introduced|launched|released|says|said|states|reports)\b"
)
# "Acme also announced that ..."
SPEAKER_CREDIT = re.compile(
    r"(However, )?(?:[Tt]he )?([A-Z][\w.]*(?: [A-Z][\w.]*){0,4}) (?:also )?"
    r"(?:announced|says|said|states|stated|notes|noted|reports|reported) that (?=\S)"
)
# Image models fill these with unreadable fake text.
WRITING_SURFACES = re.compile(
    r"\b(?:screens?|monitors?|displays?|laptops?|computers?|(?:smart)?phones?|tablets?|code|"
    r"dashboards?|interfaces?|documents?|books?|whiteboards?|signs?|labels?|papers?|diagrams?|blueprints?|charts?|logos?|text)\b",
    re.IGNORECASE,
)
REPEATED_WORDS_SHARE = 0.6
# Makes no claim, so it needs no review. Used when the model can't write a safe question.
FALLBACK_QUESTION = "What would you want to check first?"


class NotEnoughEvidenceError(Exception):
    """The sources can't support an accurate post. The message is safe to show to the user."""


async def create_draft(user_prompt: str, previous_posts: list[str]) -> dict:
    """Return {"post_text", "hashtags", "image_prompt", "sources"} for `user_prompt`."""
    try:
        async with asyncio.timeout(MAX_SECONDS):
            return await _create_draft(user_prompt, previous_posts)
    except TimeoutError as exc:
        raise LLMError("The AI service is too busy right now, please try again") from exc


async def _create_draft(user_prompt: str, previous_posts: list[str]) -> dict:
    subject, sources, not_before = await _research(user_prompt, previous_posts)
    facts = await _collect_facts(user_prompt, subject, sources, not_before)
    written = await call_gemini(
        prompts.build_write_prompt(user_prompt, subject, facts), temperature=0.3
    )
    sentences = await _edit(user_prompt, _read_sentences(written), facts)
    sentences = await _review(sentences, facts)
    names = {prompts.site_name(f["source"]["url"]): f["source"]["publisher"] for f in facts}

    image_prompt = await _image_prompt(written)
    cited = {f["source"]["url"]: f for f in facts}
    return {
        "post_text": _join(sentences, names),
        "hashtags": [h for h in written.get("hashtags") or [] if isinstance(h, str)][:5],
        "image_prompt": image_prompt,
        "sources": [
            {"title": f["source"]["title"], "url": url, "content": f["context"]}
            for url, f in cited.items()
        ],
    }


async def _edit(user_prompt: str, sentences: list[dict], facts: list[dict]) -> list[dict]:
    """Let the model improve its own draft. The fact review runs on the result, never before it."""
    main = {f["id"] for f in facts if f.get("main")}
    first = sentences[0]["paragraph"]
    stated = {
        fact
        for s in sentences
        if s["paragraph"] == first and isinstance(s["facts"], list)
        for fact in s["facts"]
        if isinstance(fact, int)
    }
    try:
        edited = await call_gemini(
            prompts.build_edit_prompt(user_prompt, sentences, facts, bool(main) and not main & stated)
        )
        return _read_sentences(edited)
    except LLMError:
        logger.warning("Editing failed, keeping the first draft")
        return sentences


async def _image_prompt(written: dict) -> str:
    image_prompt = _text(written.get("image_prompt"))
    if not image_prompt:
        raise LLMError("Gemini response missing the image prompt")
    if WRITING_SURFACES.search(image_prompt):
        rewritten = await call_gemini(prompts.build_image_rewrite_prompt(image_prompt))
        image_prompt = _text(rewritten.get("image_prompt")) or image_prompt
    return image_prompt


async def _research(
    user_prompt: str, previous_posts: list[str]
) -> tuple[str, list[dict], date | None]:
    plan = await call_gemini(prompts.build_plan_prompt(user_prompt))
    query = _text(plan.get("search_query")) or user_prompt
    domains = plan.get("official_domains") or []
    not_before = _date(plan.get("not_before"))
    subject = user_prompt

    if plan.get("open_ended") is True:
        found = await search_web(query, domains, not_before)
        if not found:
            raise NotEnoughEvidenceError(_NOTHING_FOUND)
        pick = await call_gemini(
            prompts.build_pick_prompt(
                user_prompt, _with_text(found, PICK_TEXT_CHARS), not_before, previous_posts
            )
        )
        subject = _text(pick.get("development"))
        if not subject:
            raise NotEnoughEvidenceError(_NOTHING_FOUND)
        query = _text(pick.get("search_query")) or subject
        domains = pick.get("official_domains") or []
        # A date filter would hide official docs, which are often undated. The announcement
        # date itself is still checked when the facts are collected.
        not_before_filter = None
    else:
        not_before_filter = not_before

    # The second search looks for corrections and limits that the announcement leaves out.
    main, caveats = await asyncio.gather(
        search_web(query, domains, not_before_filter),
        search_web(f"{query} limitations update correction", max_general=MAX_CAVEAT_RESULTS),
        return_exceptions=True,
    )
    if isinstance(main, BaseException):
        raise main
    sources = main
    if main and not isinstance(caveats, BaseException):
        sources = merge_sources(main + caveats)
    if not sources:
        raise NotEnoughEvidenceError(_NOTHING_FOUND)
    return subject, _with_text(sources), not_before


async def _collect_facts(
    user_prompt: str, subject: str, sources: list[dict], not_before: date | None
) -> list[dict]:
    parsed = await call_gemini(
        prompts.build_facts_prompt(user_prompt, subject, sources), think=True
    )

    if not_before:
        announced = _date(parsed.get("announced_on"))
        if announced is None or not not_before <= announced <= prompts.today():
            raise NotEnoughEvidenceError(
                "We couldn't confirm a development from the dates you asked for. "
                "Try naming a specific product or widening the dates."
            )

    publishers = parsed.get("publishers")
    for number, source in enumerate(sources, start=1):
        name = _text(publishers.get(str(number))) if isinstance(publishers, dict) else ""
        source["publisher"] = name or prompts.site_name(source["url"])

    facts = verify_facts(parsed.get("facts"), sources)
    if not any(f["main"] for f in facts) or len(facts) < MIN_FACTS:
        proven = {f["quote"] for f in facts}
        quotes = [_text(f.get("quote")) for f in parsed.get("facts") or [] if isinstance(f, dict)]
        retry = await call_gemini(
            prompts.build_facts_prompt(
                user_prompt, subject, sources, [q for q in quotes if q and q not in proven]
            ),
            think=True,
        )
        again = verify_facts(retry.get("facts"), sources)
        if len(again) >= MIN_FACTS or len(again) > len(facts):
            facts = again
    announced_fact = _announcement_fact(parsed, sources, len(facts) + 1)
    if announced_fact:
        facts.append(announced_fact)
    if len(facts) < MIN_FACTS:
        raise NotEnoughEvidenceError(
            "We couldn't verify enough facts for an accurate post on this topic. "
            "Try a more specific topic."
        )
    return facts


def _announcement_fact(parsed: dict, sources: list[dict], fact_id: int) -> dict | None:
    day, number = _date(parsed.get("announced_on")), parsed.get("announced_source")
    if day is None or not isinstance(number, int) or not 1 <= number <= len(sources):
        return None
    source = sources[number - 1]
    context = find_date(source["text"], day)
    if context is None:
        return None
    written = f"{day:%B} {day.day}, {day.year}"
    return {
        "id": fact_id,
        "fact": f"The source gives the date {written}. The surrounding text shows what it dates.",
        "kind": "news",
        "quote": written,
        "context": context,
        "source": source,
    }


def verify_facts(raw_facts: object, sources: list[dict]) -> list[dict]:
    """Keep only facts whose quote really appears in the source they name."""
    facts = []
    for position, item in enumerate(raw_facts if isinstance(raw_facts, list) else []):
        if not isinstance(item, dict):
            continue
        number, quote = item.get("source"), _text(item.get("quote"))
        fact = _text(item.get("fact"))
        if not isinstance(number, int) or not 1 <= number <= len(sources) or not fact:
            continue
        source = sources[number - 1]
        context = find_quote(source["text"], quote)
        if context is None:
            logger.info("Dropped a fact whose quote is not in its source: %s", fact)
            continue
        if missing_numbers(fact, f"{context} {source['title']}"):
            # The quote is real but the summary adds a number, so keep only the quote.
            fact = quote
        kind = item.get("kind")
        facts.append(
            {
                "id": len(facts) + 1,
                "fact": fact,
                "kind": kind if kind in ("background", "limitation") else "news",
                "main": position == 0,
                "quote": quote,
                "context": context,
                "source": source,
            }
        )
    return facts


def _read_sentences(written: dict) -> list[dict]:
    sentences = []
    for number, paragraph in enumerate(written.get("paragraphs") or []):
        for item in paragraph if isinstance(paragraph, list) else [paragraph]:
            text = _text(item.get("text")) if isinstance(item, dict) else _text(item)
            if text:
                kind = item.get("kind") if isinstance(item, dict) else None
                sentences.append(
                    {
                        "id": len(sentences) + 1,
                        "paragraph": number,
                        "text": text,
                        "kind": kind if kind in ("opinion", "question") else "fact",
                        "facts": item.get("facts") if isinstance(item, dict) else None,
                    }
                )
    if not sentences:
        raise LLMError("Gemini did not return a post")
    return sentences


async def _review(sentences: list[dict], facts: list[dict]) -> list[dict]:
    """Review and repair until a review of the exact final text finds nothing wrong."""
    evidence = " ".join(f"{f['source']['title']} {f['context']}" for f in facts)
    deleted: list[str] = []
    approved: set[int] = set()

    for attempt in range(MAX_REVIEWS):
        parsed = await call_gemini(
            prompts.build_review_prompt(sentences, facts, deleted, approved), think=True
        )
        verdicts = {
            v["id"]: v
            for v in parsed.get("sentences") or []
            if isinstance(v, dict) and isinstance(v.get("id"), int)
        }

        kept, changed = [], False
        for sentence in sentences:
            if sentence["text"] == FALLBACK_QUESTION:
                kept.append(sentence)
                continue
            verdict = verdicts.get(sentence["id"])
            if verdict is None and sentence["id"] in approved:
                kept.append(sentence)
                continue
            if verdict is None:
                # An unreviewed sentence is not an approved one.
                changed = True
                kept.append(sentence)
                continue
            problem = _text(verdict.get("problem")) or _unproven_claim(verdict, sentence)
            wrong_numbers = missing_numbers(sentence["text"], evidence)
            if INTERNAL_LABELS.search(sentence["text"]):
                problem = problem or "uses an internal label"
            if HALF_COMPARISON.search(sentence["text"]):
                problem = problem or "gives only half of a comparison"
            if sentence["kind"] == "opinion" and _repeats(sentence["text"], kept):
                problem = problem or "repeats an earlier sentence"
            if not problem and not wrong_numbers:
                approved.add(sentence["id"])
                kept.append(sentence)
                continue
            approved.discard(sentence["id"])
            logger.info("Review: %s -> %s", sentence["text"], problem or wrong_numbers)
            replacement = _text(verdict.get("replacement"))
            if not replacement and sentence["kind"] == "fact":
                # Later sentences may build on this one, so restate its fact before giving up.
                replacement = _restated_fact(sentence, sentences, facts)
            if sentence["kind"] == "question" and (attempt > 0 or not replacement):
                # Nothing follows the closing question, so this can't break the reviewed text.
                kept.append({**sentence, "text": FALLBACK_QUESTION})
                continue
            changed = True
            # Late in the process deleting is safer than yet another rewrite.
            if (
                attempt < MAX_REVIEWS - 2
                and replacement
                and replacement != sentence["text"]
                and not missing_numbers(replacement, evidence)
                and not INTERNAL_LABELS.search(replacement)
                and not HALF_COMPARISON.search(replacement)
                and not (sentence["kind"] == "opinion" and _repeats(replacement, kept))
            ):
                kept.append({**sentence, "text": replacement})
            else:
                deleted.append(sentence["text"])

        sentences = kept
        if sum(s["kind"] == "fact" for s in sentences) < MIN_FACT_SENTENCES:
            break
        if not changed:
            return sentences

    raise NotEnoughEvidenceError(
        "We couldn't confirm every statement in this post, so it wasn't saved. "
        "Please try again or use a more specific topic."
    )


def _restated_fact(sentence: dict, sentences: list[dict], facts: list[dict]) -> str:
    """The verified summary of the one fact behind `sentence`, if no other sentence uses it."""
    if not isinstance(sentence["facts"], list) or len(sentence["facts"]) != 1:
        return ""
    number = sentence["facts"][0]
    if any(s is not sentence and number in (s["facts"] or []) for s in sentences):
        return ""
    return next((f["fact"] for f in facts if f["id"] == number and "main" in f), "")


def _unproven_claim(verdict: dict, sentence: dict) -> str:
    """The reviewer sometimes marks a claim as different but forgets to report the problem."""
    if sentence["kind"] != "fact":
        return ""
    for claim in verdict.get("claims") or []:
        if isinstance(claim, dict) and claim.get("same") is False:
            return f"evidence differs: {_text(claim.get('claim'))}"
    return ""


def _repeats(text: str, earlier: list[dict]) -> bool:
    """Whether most of the words of `text` already appear together in one earlier sentence."""
    words = _content_words(text)
    return any(
        len(words & _content_words(s["text"])) >= REPEATED_WORDS_SHARE * len(words)
        for s in earlier
        if words
    )


def _content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) > 3}


def _join(sentences: list[dict], names: dict[str, str] | None = None) -> str:
    """Build the post text: readable source names, no repeated credits, no one-line paragraphs."""
    paragraphs: list[list[dict]] = []
    last_source = last_paragraph = None
    for sentence in sentences:
        text, number = sentence["text"], sentence["paragraph"]
        for site, name in (names or {}).items():
            text = re.sub(rf"\b(?:www\.)?{re.escape(site)}(?!\w)", lambda _, n=name: n, text)

        credit = OPENING_CREDIT.match(text) or CLOSING_CREDIT.search(text)
        if credit:
            # "According to Acme on May 1, 2026, ..." credits Acme, and its date must stay.
            dated = re.search(r"\d", credit.group(1))
            source = re.split(r" (?:on|in) ", credit.group(1).lower())[0]
            # In a new paragraph, figures keep their credit so a claim never looks established.
            repeated = source == last_source and (
                number == last_paragraph or not re.search(r"\d", text)
            )
            speaker = SELF_CREDIT.match(text)
            if speaker and speaker.group(1).lower() in source.split():
                repeated = True  # "Acme announced X, according to the Acme Blog."
            if repeated and not dated:
                text = text[: credit.start()] + text[credit.end() :]
                text = text[0].upper() + text[1:]
            last_source = source
        elif speaker := SPEAKER_CREDIT.match(text):
            source = speaker.group(2).lower()
            if source == last_source and (number == last_paragraph or not re.search(r"\d", text)):
                text = (speaker.group(1) or "") + text[speaker.end() :]
                text = text[0].upper() + text[1:]
            last_source = source

        if number == last_paragraph:
            paragraphs[-1].append({**sentence, "text": text})
        else:
            paragraphs.append([{**sentence, "text": text}])
        last_paragraph = number

    merged: list[list[dict]] = []
    for paragraph in paragraphs:
        single = len(paragraph) == 1 and paragraph[0]["kind"] != "question"
        if single and merged and len(merged[-1]) == 1:
            merged[-1] += paragraph
        else:
            merged.append(paragraph)
    return "\n\n".join(" ".join(s["text"] for s in paragraph) for paragraph in merged)


def _with_text(sources: list[dict], limit: int | None = None) -> list[dict]:
    prepared = []
    for source in sources:
        size = limit or (OFFICIAL_TEXT_CHARS if source["official"] else GENERAL_TEXT_CHARS)
        text = clean_text(f"{source['content']}\n[...]\n{source['full_text']}")
        prepared.append({**source, "text": text[:size]})
    return prepared


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _date(value: object) -> date | None:
    try:
        return date.fromisoformat(_text(value))
    except ValueError:
        return None


_NOTHING_FOUND = (
    "We couldn't find reliable sources for this topic. Try a more specific topic or wider dates."
)
