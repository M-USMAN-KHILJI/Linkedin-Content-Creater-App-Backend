import asyncio
import json

import httpx

from app.core.config import settings


class LLMError(Exception):
    pass


async def generate_post_draft(prompt: str, retries: int = 3) -> dict:
    """Call Gemini to turn `prompt` into {post_text, hashtags, image_prompt}."""
    if not settings.GEMINI_API_KEY:
        raise LLMError("GEMINI_API_KEY is not configured")

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.GEMINI_TEXT_MODEL}:generateContent"
    )

    data = None
    last_error: Exception | None = None
    async with httpx.AsyncClient(timeout=60) as client:
        for attempt in range(retries):
            try:
                response = await client.post(
                    url,
                    params={"key": settings.GEMINI_API_KEY},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "responseMimeType": "application/json",
                            "temperature": 0.8,
                        },
                    },
                )
                response.raise_for_status()
                data = response.json()
                break
            except httpx.HTTPStatusError as exc:
                last_error = exc
                if exc.response.status_code in (503, 429) and attempt < retries - 1:
                    await asyncio.sleep(1.5 * (attempt + 1))
                    continue
                raise

    if data is None:
        raise LLMError(f"Gemini request failed after retries: {last_error}")

    try:
        candidates = data["candidates"]
        text = candidates[0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError) as exc:
        raise LLMError(f"Unexpected Gemini response shape: {data}") from exc

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LLMError(f"Gemini did not return valid JSON: {text!r}") from exc

    post_text = (parsed.get("post_text") or "").strip()
    hashtags = [h for h in parsed.get("hashtags", []) if isinstance(h, str)]
    image_prompt = (parsed.get("image_prompt") or "").strip()

    if not post_text or not image_prompt:
        raise LLMError(f"Gemini response missing required fields: {parsed}")

    return {
        "post_text": post_text,
        "hashtags": hashtags,
        "image_prompt": image_prompt,
    }
