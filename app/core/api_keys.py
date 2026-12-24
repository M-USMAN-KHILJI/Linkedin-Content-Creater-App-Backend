"""The AI provider keys in use: one saved in the admin panel wins over the one in .env."""

from typing import Literal

from app.core.config import settings

Provider = Literal["gemini", "tavily", "pollinations"]
ENV_NAMES: dict[str, str] = {
    "gemini": "GEMINI_API_KEY",
    "tavily": "TAVILY_API_KEY",
    "pollinations": "POLLINATIONS_API_KEY",
}
_saved: dict[str, str] = {}


def get_api_key(provider: Provider) -> str:
    return _saved.get(provider) or getattr(settings, ENV_NAMES[provider])


def set_saved_keys(keys: dict[str, str]) -> None:
    _saved.clear()
    _saved.update(keys)
