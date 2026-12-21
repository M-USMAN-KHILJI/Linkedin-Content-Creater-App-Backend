import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class NotificationOut(BaseModel):
    id: uuid.UUID
    type: str
    title: str
    message: str
    post_id: uuid.UUID | None = Field(default=None, serialization_alias="postId")
    is_read: bool = Field(serialization_alias="isRead")
    created_at: datetime = Field(serialization_alias="createdAt")

    model_config = {"populate_by_name": True}


class UnreadCountOut(BaseModel):
    count: int


class DeviceTokenRequest(BaseModel):
    token: str = Field(min_length=10)
    platform: str = Field(default="android")
