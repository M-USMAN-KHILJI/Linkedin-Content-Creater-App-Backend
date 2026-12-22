import asyncio
import json

import httpx

from app.core.config import settings

REQUEST_TIMEOUT_SECONDS = 45
RATE_LIMIT_WAIT_SECONDS = 20  # The Gemini quota is per minute.


class LLMError(Exception):
    pass


async def call_gemini(
    prompt: str, temperature: float = 0.0, retries: int = 4, think: bool = False
) -> dict:
    """Send `prompt` to Gemini and return the JSON object it answers with.

    `think` is slower, but without it the model misses subtle factual errors.
    """
    if not settings.GEMINI_API_KEY:
        raise LLMError("GEMINI_API_KEY is not configured")

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.GEMINI_TEXT_MODEL}:generateContent"
    )

    generation_config = {"responseMimeType": "application/json", "temperature": temperature}
    if think:
        generation_config["thinkingConfig"] = {"thinkingLevel": "high"}

    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
        for attempt in range(retries):
            delay = 3 * 2**attempt
            try:
                response = await client.post(
                    url,
                    # Never pass the key as a URL parameter: httpx puts the URL in
                    # its error messages, which reach the app.
                    headers={"x-goog-api-key": settings.GEMINI_API_KEY},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": generation_config,
                    },
                )
                response.raise_for_status()
                return _parse(response)
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                if status not in (429, 500, 502, 503) or attempt == retries - 1:
                    raise LLMError(f"Gemini request failed (HTTP {status})") from exc
                if status == 429:
                    delay = RATE_LIMIT_WAIT_SECONDS
            except httpx.TransportError as exc:
                if attempt == retries - 1:
                    raise LLMError(f"Gemini request failed ({type(exc).__name__})") from exc
            except LLMError:
                if attempt == retries - 1:
                    raise
            await asyncio.sleep(delay)
    raise LLMError("Gemini request failed")


def _parse(response: httpx.Response) -> dict:
    try:
        text = response.json()["candidates"][0]["content"]["parts"][-1]["text"]
        parsed = json.loads(text)
    except (KeyError, IndexError, ValueError) as exc:
        raise LLMError("Gemini returned an unreadable answer") from exc
    if not isinstance(parsed, dict):
        raise LLMError("Gemini did not return a JSON object")
    return parsed
