import asyncio
import json

import httpx

from app.core.api_keys import get_api_key
from app.core.config import settings

MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"
REQUEST_TIMEOUT_SECONDS = 60
BACKUP_AFTER_SECONDS = 20  # An overloaded model often hangs instead of refusing.
RATE_LIMIT_WAIT_SECONDS = 20  # The Gemini quota is per minute.


class LLMError(Exception):
    def __init__(self, message: str, status: int | None = None, temporary: bool = True):
        super().__init__(message)
        self.status = status
        self.temporary = temporary


async def call_gemini(
    prompt: str, temperature: float = 0.0, retries: int = 3, think: bool = False
) -> dict:
    """Send `prompt` to Gemini and return the JSON object it answers with.

    `think` is slower, but without it the model misses subtle factual errors.
    """
    if not get_api_key("gemini"):
        raise LLMError("GEMINI_API_KEY is not configured")

    generation_config = {"responseMimeType": "application/json", "temperature": temperature}
    if think:
        generation_config["thinkingConfig"] = {"thinkingLevel": "high"}
    body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": generation_config}

    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
        for attempt in range(retries):
            try:
                return await _first_answer(client, body)
            except LLMError as exc:
                if not exc.temporary or attempt == retries - 1:
                    raise
                delay = RATE_LIMIT_WAIT_SECONDS if exc.status == 429 else 3 * 2**attempt
            await asyncio.sleep(delay)
    raise LLMError("Gemini request failed")


async def _first_answer(client: httpx.AsyncClient, body: dict) -> dict:
    """Ask the main model, and the backup too if the main one fails or is slow.

    Raises the main model's error if neither answers.
    """
    main = asyncio.create_task(_request(client, settings.GEMINI_TEXT_MODEL, body))
    backup = None
    try:
        await asyncio.wait({main}, timeout=BACKUP_AFTER_SECONDS)
        if main.done() and (main.exception() is None or not main.exception().temporary):
            return main.result()
        if not settings.GEMINI_BACKUP_MODEL:
            return await main

        backup = asyncio.create_task(_request(client, settings.GEMINI_BACKUP_MODEL, body))
        pending = {main, backup}
        while pending:
            done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                if task.exception() is None:
                    return task.result()
        return main.result()
    finally:
        for task in (main, backup):
            if task and not task.done():
                task.cancel()


async def _request(client: httpx.AsyncClient, model: str, body: dict) -> dict:
    try:
        response = await client.post(
            f"{MODELS_URL}/{model}:generateContent",
            # Never pass the key as a URL parameter: httpx puts the URL in
            # its error messages, which reach the app.
            headers={"x-goog-api-key": get_api_key("gemini")},
            json=body,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        raise LLMError(
            f"Gemini request failed (HTTP {status})", status, status in (429, 500, 502, 503, 504)
        ) from exc
    except httpx.HTTPError as exc:
        raise LLMError(f"Gemini request failed ({type(exc).__name__})") from exc
    return _parse(response)


def _parse(response: httpx.Response) -> dict:
    try:
        text = response.json()["candidates"][0]["content"]["parts"][-1]["text"]
        parsed = json.loads(text)
    except (KeyError, IndexError, ValueError) as exc:
        raise LLMError("Gemini returned an unreadable answer") from exc
    if not isinstance(parsed, dict):
        raise LLMError("Gemini did not return a JSON object")
    return parsed
