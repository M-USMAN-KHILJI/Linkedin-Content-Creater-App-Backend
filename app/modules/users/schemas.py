from pydantic import BaseModel, Field, field_validator


class NotificationPreferences(BaseModel):
    push_enabled: bool = True
    post_ready: bool = True
    published: bool = True
    rejected_failed: bool = True


class ProfileOut(BaseModel):
    id: str
    name: str
    email: str
    avatar_url: str | None
    notification_preferences: NotificationPreferences


class ProfileUpdate(BaseModel):
    """Only the fields that are sent are changed."""

    name: str | None = Field(default=None, max_length=50)
    photo_base64: str | None = Field(default=None, max_length=7_000_000)  # about 5 MB
    remove_photo: bool = False
    notification_preferences: NotificationPreferences | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Enter a username")
        return value.strip() if value else value
