import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.content.models import Post


async def create_post(db: AsyncSession, post: Post) -> Post:
    db.add(post)
    await db.commit()
    await db.refresh(post)
    return post


async def get_by_id(db: AsyncSession, post_id: uuid.UUID) -> Post | None:
    result = await db.execute(select(Post).where(Post.id == post_id))
    return result.scalar_one_or_none()


async def list_by_user(db: AsyncSession, user_id: uuid.UUID) -> list[Post]:
    result = await db.execute(
        select(Post).where(Post.user_id == user_id).order_by(Post.created_at.desc())
    )
    return list(result.scalars().all())


async def update_status(
    db: AsyncSession,
    post: Post,
    status: str,
    *,
    error_message: str | None = None,
    linkedin_post_urn: str | None = None,
) -> Post:
    post.status = status
    post.error_message = error_message
    if linkedin_post_urn is not None:
        post.linkedin_post_urn = linkedin_post_urn
    await db.commit()
    await db.refresh(post)
    return post
