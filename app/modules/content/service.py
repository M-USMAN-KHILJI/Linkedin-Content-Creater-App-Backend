import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.integrations.ai.image_generator import generate_post_image
from app.integrations.ai.llm_client import generate_post_draft
from app.integrations.ai.prompts import build_draft_prompt
from app.integrations.ai.research import research_topic
from app.integrations.linkedin.publisher import publish_post
from app.integrations.storage import get_storage_backend
from app.modules.content import repository as content_repo
from app.modules.content.models import Post
from app.modules.content.schemas import PostOut, PostSource
from app.modules.content.state_machine import InvalidTransition, ensure_transition
from app.modules.linkedin.service import get_publishing_credentials
from app.modules.users.models import User
from app.shared.enums import PostStatus


class PostGenerationError(AppError):
    status_code = 502


class PostNotFoundError(AppError):
    status_code = 404


class InvalidPostStatusError(AppError):
    status_code = 400


async def generate_post(db: AsyncSession, user: User, prompt: str) -> PostOut:
    try:
        sources = await research_topic(prompt)
    except Exception as exc:  # noqa: BLE001 - surface any provider failure uniformly
        raise PostGenerationError(f"Research step failed: {exc}") from exc

    try:
        draft = await generate_post_draft(build_draft_prompt(prompt, sources))
    except Exception as exc:  # noqa: BLE001
        raise PostGenerationError(f"Content drafting failed: {exc}") from exc

    try:
        image_bytes = await generate_post_image(draft["image_prompt"])
    except Exception as exc:  # noqa: BLE001
        raise PostGenerationError(f"Image generation failed: {exc}") from exc

    post_id = uuid.uuid4()
    relative_path = f"posts/{post_id}.jpg"
    storage = get_storage_backend()
    image_url = await storage.save(relative_path, image_bytes, "image/jpeg")

    post = Post(
        id=post_id,
        user_id=user.id,
        prompt=prompt,
        post_text=draft["post_text"],
        hashtags=draft["hashtags"],
        image_path=relative_path,
        sources=sources,
        status=PostStatus.PENDING_APPROVAL.value,
    )
    post = await content_repo.create_post(db, post)

    return _to_post_out(post, image_url)


async def list_posts(db: AsyncSession, user: User) -> list[PostOut]:
    posts = await content_repo.list_by_user(db, user.id)
    storage = get_storage_backend()
    return [
        _to_post_out(p, storage.url_for(p.image_path) if p.image_path else None)
        for p in posts
    ]


async def set_post_status(db: AsyncSession, user: User, post_id: uuid.UUID, status: str) -> PostOut:
    post = await content_repo.get_by_id(db, post_id)
    if post is None or post.user_id != user.id:
        raise PostNotFoundError("Post not found")

    try:
        target = PostStatus(status)
    except ValueError as exc:
        raise InvalidPostStatusError(f"Invalid status: {status}") from exc

    current = PostStatus(post.status)

    if target == PostStatus.PUBLISHED:
        # "Accept" means "approve, then publish" - drive the real state
        # machine through APPROVED -> PUBLISHING -> PUBLISHED/FAILED instead
        # of just writing PUBLISHED directly. A previously FAILED attempt
        # can be retried by going straight back to PUBLISHING.
        try:
            if current == PostStatus.PENDING_APPROVAL:
                ensure_transition(current, PostStatus.APPROVED)
                post = await content_repo.update_status(db, post, PostStatus.APPROVED.value)
                current = PostStatus.APPROVED
            ensure_transition(current, PostStatus.PUBLISHING)
        except InvalidTransition as exc:
            raise InvalidPostStatusError(str(exc)) from exc
        post = await content_repo.update_status(db, post, PostStatus.PUBLISHING.value)
        post = await _publish_to_linkedin(db, user, post)
    else:
        try:
            ensure_transition(current, target)
        except InvalidTransition as exc:
            raise InvalidPostStatusError(str(exc)) from exc
        post = await content_repo.update_status(db, post, target.value)

    storage = get_storage_backend()
    return _to_post_out(post, storage.url_for(post.image_path) if post.image_path else None)


async def _publish_to_linkedin(db: AsyncSession, user: User, post: Post) -> Post:
    try:
        access_token, person_urn = await get_publishing_credentials(db, user.id)

        storage = get_storage_backend()
        image_bytes = await storage.load(post.image_path) if post.image_path else None

        # Deliberately excludes the verified research sources - only the
        # post text and hashtags are ever sent to LinkedIn.
        hashtag_line = " ".join(post.hashtags)
        commentary = f"{post.post_text}\n\n{hashtag_line}" if hashtag_line else post.post_text

        linkedin_post_urn = await publish_post(access_token, person_urn, commentary, image_bytes)
    except Exception as exc:  # noqa: BLE001 - any failure here must resolve PUBLISHING, never leave it stuck
        message = exc.message if isinstance(exc, AppError) else str(exc)
        return await content_repo.update_status(
            db, post, PostStatus.FAILED.value, error_message=message
        )

    return await content_repo.update_status(
        db, post, PostStatus.PUBLISHED.value, linkedin_post_urn=linkedin_post_urn
    )


def _to_post_out(post: Post, image_url: str | None) -> PostOut:
    return PostOut(
        post_id=post.id,
        prompt=post.prompt,
        post_text=post.post_text,
        hashtags=post.hashtags,
        image_url=image_url,
        sources=[PostSource(**s) for s in post.sources],
        status=post.status,
        error_message=post.error_message,
        created_at=post.created_at,
        updated_at=post.updated_at,
    )
