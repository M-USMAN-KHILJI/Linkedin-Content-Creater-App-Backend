"""Asks each provider whether a key works. Makes no image and uses next to no quota."""

import httpx

from app.core.api_keys import Provider
from app.core.config import settings
from app.integrations.ai.llm_client import MODELS_URL
from app.modules.admin.schemas import ApiKeyStatus

WORKING = ApiKeyStatus(status="working", message="This key works.")
INVALID = ApiKeyStatus(status="invalid", message="This key was not accepted. Check it and try again.")
LIMIT = ApiKeyStatus(status="limit_reached", message="This key has reached its usage limit.")
UNKNOWN = ApiKeyStatus(
    status="unknown", message="The service did not answer, so the key could not be checked."
)


async def check_key(provider: Provider, key: str) -> ApiKeyStatus:
    checks = {"gemini": _gemini, "tavily": _tavily, "pollinations": _pollinations}
    try:
        async with httpx.AsyncClient(timeout=25) as client:
            return await checks[provider](client, key)
    except (httpx.HTTPError, ValueError):
        return UNKNOWN


async def _gemini(client: httpx.AsyncClient, key: str) -> ApiKeyStatus:
    headers = {"x-goog-api-key": key}
    model = f"{MODELS_URL}/{settings.GEMINI_TEXT_MODEL}"
    found = await client.get(model, headers=headers)
    if found.status_code in (400, 401, 403):
        return INVALID
    if found.status_code != 200:
        return UNKNOWN
    answer = await client.post(
        f"{model}:generateContent",
        headers=headers,
        json={"contents": [{"parts": [{"text": "Reply with OK"}]}]},
    )
    if answer.status_code == 429:
        return LIMIT
    if answer.status_code in (400, 401, 403):
        return INVALID
    if answer.status_code != 200:
        return ApiKeyStatus(
            status="working", message="This key is accepted, but Google is busy right now."
        )
    return WORKING


async def _tavily(client: httpx.AsyncClient, key: str) -> ApiKeyStatus:
    response = await client.get(
        "https://api.tavily.com/usage", headers={"Authorization": f"Bearer {key}"}
    )
    if response.status_code in (400, 401, 403):
        return INVALID
    if response.status_code != 200:
        return UNKNOWN
    account = response.json().get("account") or {}
    used, limit = account.get("plan_usage"), account.get("plan_limit")
    if used is None or not limit:
        return WORKING
    if used >= limit and not account.get("paygo_limit"):
        return LIMIT
    return ApiKeyStatus(
        status="working", message=f"This key works. {used} of {limit} searches used."
    )


async def _pollinations(client: httpx.AsyncClient, key: str) -> ApiKeyStatus:
    headers = {"Authorization": f"Bearer {key}"}
    response = await client.get("https://gen.pollinations.ai/account/key", headers=headers)
    if response.status_code in (400, 401, 403):
        return INVALID
    if response.status_code != 200:
        return UNKNOWN
    if response.json().get("valid") is not True:
        return INVALID

    balance = await client.get("https://gen.pollinations.ai/account/balance", headers=headers)
    amount = balance.json().get("balance") if balance.status_code == 200 else None
    if not isinstance(amount, (int, float)):
        return ApiKeyStatus(
            status="working",
            message="This key is accepted. It is not allowed to show its remaining credit.",
        )
    if amount <= 0:
        return LIMIT
    return ApiKeyStatus(status="working", message=f"This key works. Credit left: {amount:.2f}.")
