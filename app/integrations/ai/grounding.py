"""Code-level checks that text handed to us by the model really comes from a source."""

import re
from datetime import date

CONTEXT_CHARS = 300
MIN_QUOTE_WORDS = 4
# A date just after one of these belongs to a different article.
OTHER_ARTICLES = re.compile(
    r"read next|read more|related (?:posts|articles|stories|news)|more from|recommended|"
    r"(?:latest|recent|previous|next) (?:posts?|articles?|news|stories)|you may also like",
    re.IGNORECASE,
)
OTHER_ARTICLES_CHARS = 400


def clean_text(text: str) -> str:
    """Drop markdown link targets and emphasis, which models omit when they copy a passage."""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\]\([^)]*\)", "]", text)
    text = re.sub(r"(?<=\d)<sup>(\W?\d+)</sup>", r"^\1", text)
    text = re.sub(r"</?[a-zA-Z][^<>]*>", " ", text)
    return re.sub(r"[*`]+|__+", "", text)


def find_quote(text: str, quote: str) -> str | None:
    """Return the passage of `text` around `quote`, or None if the quote isn't in it."""
    wanted = [m.group().lower() for m in re.finditer(r"\w+", clean_text(quote))]
    if len(wanted) < MIN_QUOTE_WORDS:
        return None

    words = list(re.finditer(r"\w+", text))
    haystack = " " + " ".join(m.group().lower() for m in words) + " "
    position = haystack.find(" " + " ".join(wanted) + " ")
    if position == -1:
        return None

    first = haystack.count(" ", 0, position)
    start = max(0, words[first].start() - CONTEXT_CHARS)
    end = _sentence_end(text, words[first + len(wanted) - 1].end() + CONTEXT_CHARS)
    return re.sub(r"\s+", " ", text[start:end]).strip()


def _sentence_end(text: str, position: int) -> int:
    """Move `position` forward to the end of its sentence, so a result is never cut in half."""
    end = re.compile(r"[.!?](?=\s|$)|\n\s*\n").search(text, position, position + CONTEXT_CHARS)
    return end.end() if end else position


def find_date(text: str, day: date) -> str | None:
    """Return the passage of `text` that dates it to `day`, or None.

    Dates listed beside links to other articles don't count.
    """
    month = f"{day:%b}[a-z]*\\.?"
    number = rf"0?{day.day}(?:st|nd|rd|th)?"
    matches = re.finditer(
        rf"\b(?:{month}\s+{number},?\s+{day.year}|{number}\s+{month},?\s+{day.year}|{day.isoformat()})",
        text,
        re.IGNORECASE,
    )
    for match in matches:
        if OTHER_ARTICLES.search(text[max(0, match.start() - OTHER_ARTICLES_CHARS) : match.start()]):
            continue
        start = max(0, match.start() - CONTEXT_CHARS)
        return re.sub(r"\s+", " ", text[start : match.end() + CONTEXT_CHARS]).strip()
    return None


def missing_numbers(sentence: str, evidence: str) -> list[str]:
    """Numbers written in `sentence` that appear nowhere in `evidence`."""
    known = set(_numbers(evidence))
    return [n for n in _numbers(sentence) if n not in known]


def _numbers(text: str) -> list[str]:
    # "$275k" and "$275,000" are the same number.
    text = re.sub(r"(?<=\d)[kK]\b", ",000", text)
    found = re.findall(r"\d+(?:[.,]\d+)*", text)
    # "09" and "9", or "4,900" and "4900", are the same number.
    return [n.replace(",", "").lstrip("0") or "0" for n in found]
