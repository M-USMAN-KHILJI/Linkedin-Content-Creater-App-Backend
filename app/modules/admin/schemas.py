from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.core.api_keys import Provider


class ApiKeyOut(BaseModel):
    """Never contains the key itself, only its last characters."""

    provider: Provider
    source: Literal["panel", "env", "none"]
    ending: str
    has_backup: bool = Field(description="Whether .env has a key to go back to")
    updated_at: datetime | None = None


class ApiKeyUpdate(BaseModel):
    api_key: str


class ApiKeyStatus(BaseModel):
    status: Literal["working", "limit_reached", "invalid", "unknown"]
    message: str
