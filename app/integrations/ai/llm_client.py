import asyncio
import json
import re

import httpx

from app.core.config import settings
from app.integrations.ai.prompts import (
    build_fact_check_prompt,
    build_official_domains_prompt,
    build_remove_claims_prompt,
    source_text,
)

DOMAIN_PATTERN = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$")


class LLMError(Exception):
    pass


async def _call_gemini(prompt: str, temperature: float, retries: int = 3) -> dict:
    if not settings.GEMINI_API_KEY:
        raise LLMError("GEMINI_API_KEY is not configured")

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.GEMINI_TEXT_MODEL}:generateContent"
    )

    async with httpx.AsyncClient(timeout=60) as client:
        for attempt in range(retries):
            try:
                response = await client.post(
                    url,
                    # Never pass the key as a URL parameter: httpx puts the URL in
                    # its error messages, which reach the app.
                    headers={"x-goog-api-key": settings.GEMINI_API_KEY},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "responseMimeType": "application/json",
                            "temperature": temperature,
                        },
                    },
                )
                response.raise_for_status()
                data = response.json()
                break
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                if status not in (429, 500, 502, 503) or attempt == retries - 1:
                    raise LLMError(f"Gemini request failed (HTTP {status})") from exc
            except httpx.TransportError as exc:
                if attempt == retries - 1:
                    raise LLMError(f"Gemini request failed ({type(exc).__name__})") from exc
            await asyncio.sleep(3 * 2**attempt)

    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError) as exc:
        raise LLMError("Unexpected Gemini response shape") from exc

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LLMError("Gemini did not return valid JSON") from exc
    if not isinstance(parsed, dict):
        raise LLMError("Gemini did not return a JSON object")
    return parsed


def _to_draft(parsed: dict) -> dict:
    post_text = (parsed.get("post_text") or "").strip()
    hashtags = [h for h in parsed.get("hashtags") or [] if isinstance(h, str)]
    image_prompt = (parsed.get("image_prompt") or "").strip()

    if not post_text or not image_prompt:
        raise LLMError("Gemini response missing required fields")

    return {
        "post_text": post_text,
        "hashtags": hashtags,
        "image_prompt": image_prompt,
    }


async def generate_post_draft(prompt: str) -> dict:
    """Call Gemini to turn `prompt` into {post_text, hashtags, image_prompt}."""
    return _to_draft(await _call_gemini(prompt, temperature=0.3))


async def suggest_official_domains(topic: str) -> list[str]:
    """Return websites likely to hold official or primary sources for `topic`."""
    parsed = await _call_gemini(build_official_domains_prompt(topic), temperature=0.0)
    domains = [d.strip().lower() for d in parsed.get("domains") or [] if isinstance(d, str)]
    return [d for d in domains if DOMAIN_PATTERN.match(d)][:8]


async def fact_check_draft(draft: dict, sources: list[dict]) -> dict:
    """Return `draft` with claims the sources don't support corrected or removed.

    The checker's quotes are themselves verified in code; claims whose quote isn't
    really in the sources go back to be removed.
    """
    parsed = await _call_gemini(build_fact_check_prompt(draft, sources), temperature=0.0)
    checked = _to_draft(parsed)

    claims = parsed.get("claims")
    if not isinstance(claims, list) or not claims:
        raise LLMError("Fact-check returned no claims")

    unproven = find_unproven_claims(claims, sources)
    if not unproven:
        return checked
    return _to_draft(
        await _call_gemini(
            build_remove_claims_prompt(checked, unproven, sources), temperature=0.0
        )
    )


def find_unproven_claims(claims: list, sources: list[dict]) -> list[str]:
    haystacks = [_normalize(source_text(s)) for s in sources]
    unproven = []
    for item in claims:
        if not isinstance(item, dict) or not item.get("claim"):
            continue
        # Checkers shorten long quotes with "...", so each part is matched on its own.
        parts = [_normalize(p) for p in re.split(r"\.{3,}|…", str(item.get("quote") or ""))]
        parts = [p for p in parts if p]
        proven = (
            item.get("verdict") == "supported"
            and bool(parts)
            and any(all(p in haystack for p in parts) for haystack in haystacks)
        )
        if not proven:
            unproven.append(str(item["claim"]))
    return unproven


def _normalize(text: str) -> str:
    text = re.sub(r"\]\([^)]*\)", "]", text)
    return " ".join(re.findall(r"\w+", text.lower()))
