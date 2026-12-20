import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class GeneratePostRequest(BaseModel):
    prompt: str = Field(min_length=5, max_length=2000)


class PostSource(BaseModel):
    title: str
    url: str


class PostOut(BaseModel):
    post_id: uuid.UUID = Field(serialization_alias="postId")
    prompt: str
    post_text: str = Field(serialization_alias="postText")
    hashtags: list[str]
    image_url: str | None = Field(default=None, serialization_alias="imageUrl")
    sources: list[PostSource]
    status: str
    error_message: str | None = Field(default=None, serialization_alias="errorMessage")
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")

    model_config = {"populate_by_name": True}


class PostStatusUpdate(BaseModel):
    status: str
