from sqlalchemy import JSON, Boolean, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    # None: never set, so the LinkedIn picture is used. "": the user removed their photo.
    avatar_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Only the switches the user has changed; every other one is on.
    notification_preferences: Mapped[dict | None] = mapped_column(JSON, nullable=True)
