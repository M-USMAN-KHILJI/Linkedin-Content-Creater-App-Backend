import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.integrations.ai.image_generator import generate_post_image
from app.integrations.ai.llm_client import fact_check_draft, generate_post_draft
from app.integrations.ai.prompts import build_draft_prompt
from app.integrations.ai.research import research_topic
from app.integrations.linkedin.publisher import publish_post
from app.integrations.storage import get_storage_backend
from app.modules.content import repository as content_repo
from app.modules.content.models import Post
from app.modules.content.schemas import PostOut, PostSource
from app.modules.content.state_machine import InvalidTransition, ensure_transition
from app.modules.linkedin.service import get_publishing_credentials
from app.modules.notifications.service import notify
from app.modules.users.models import User
from app.shared.enums import NotificationType, PostStatus


class PostGenerationError(AppError):
    status_code = 502


class NoSourcesFoundError(AppError):
    status_code = 422


class PostNotFoundError(AppError):
    status_code = 404


class InvalidPostStatusError(AppError):
    status_code = 400


async def generate_post(db: AsyncSession, user: User, prompt: str) -> PostOut:
    existing_posts = await content_repo.list_by_user(db, user.id)
    previous_topics = [
        p.post_text.splitlines()[0][:120]
        for p in existing_posts[:15]
        if p.post_text
    ]

    try:
        sources = await research_topic(prompt)
    except Exception as exc:  # noqa: BLE001 - surface any provider failure uniformly
        await _notify_generation_failed(db, user.id, prompt)
        raise PostGenerationError(f"Research step failed: {exc}") from exc

    if not sources:
        await _notify_generation_failed(db, user.id, prompt)
        raise NoSourcesFoundError(
            "We couldn't find reliable sources for this topic. Try a more specific topic."
        )

    draft_prompt = build_draft_prompt(prompt, sources)
    if previous_topics:
        avoid_list = "\n".join(f"- {topic}" for topic in previous_topics)
        draft_prompt += (
            "\n\nIMPORTANT: The user has already generated posts on the following "
            "topics/angles. Do NOT repeat them — choose a fresh, distinct topic or angle:\n"
            f"{avoid_list}"
        )

    try:
        draft = await generate_post_draft(draft_prompt)
    except Exception as exc:  # noqa: BLE001
        await _notify_generation_failed(db, user.id, prompt)
        raise PostGenerationError(f"Content drafting failed: {exc}") from exc

    try:
        draft = await fact_check_draft(draft, sources)
    except Exception as exc:  # noqa: BLE001
        await _notify_generation_failed(db, user.id, prompt)
        raise PostGenerationError(f"Fact-check failed: {exc}") from exc

    post_topic = (
        draft["post_text"].splitlines()[0][:120]
        if draft.get("post_text")
        else prompt
    )
    image_prompt = (
        f"{draft['image_prompt']}. "
        f"Visual theme must directly match this LinkedIn post topic: {post_topic}"
    )

    try:
        image_bytes = await generate_post_image(image_prompt)
    except Exception as exc:  # noqa: BLE001
        await _notify_generation_failed(db, user.id, prompt)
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
        sources=[
            {"title": s["title"], "url": s["url"], "content": s["content"]} for s in sources
        ],
        status=PostStatus.PENDING_APPROVAL.value,
    )
    post = await content_repo.create_post(db, post)

    await notify(
        db,
        user.id,
        NotificationType.POST_CREATED,
        "Post ready for review",
        f'Your post "{_preview(post.post_text)}" is ready - review and approve it.',
        post_id=post.id,
    )

    return _to_post_out(post, image_url)


def _preview(text: str, length: int = 60) -> str:
    text = text.strip().splitlines()[0] if text.strip() else ""
    return text if len(text) <= length else text[: length - 1] + "…"


async def _notify_generation_failed(db: AsyncSession, user_id: uuid.UUID, prompt: str) -> None:
    await notify(
        db,
        user_id,
        NotificationType.POST_FAILED,
        "Post creation failed",
        f'We could not generate a post for "{_preview(prompt)}". Please try again.',
    )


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
        await notify(
            db,
            user.id,
            NotificationType.POST_ACCEPTED,
            "Post accepted",
            f'"{_preview(post.post_text)}" was approved and is now being published to LinkedIn.',
            post_id=post.id,
        )
        post = await _publish_to_linkedin(db, user, post)
    else:
        try:
            ensure_transition(current, target)
        except InvalidTransition as exc:
            raise InvalidPostStatusError(str(exc)) from exc
        post = await content_repo.update_status(db, post, target.value)
        if target == PostStatus.REJECTED:
            await notify(
                db,
                user.id,
                NotificationType.POST_REJECTED,
                "Post rejected",
                f'"{_preview(post.post_text)}" was rejected and will not be published.',
                post_id=post.id,
            )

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
        post = await content_repo.update_status(
            db, post, PostStatus.FAILED.value, error_message=message
        )
        await notify(
            db,
            user.id,
            NotificationType.POST_FAILED,
            "Publishing failed",
            f'We could not publish "{_preview(post.post_text)}" to LinkedIn: {message}',
            post_id=post.id,
        )
        return post

    post = await content_repo.update_status(
        db, post, PostStatus.PUBLISHED.value, linkedin_post_urn=linkedin_post_urn
    )
    await notify(
        db,
        user.id,
        NotificationType.POST_PUBLISHED,
        "Post published",
        f'"{_preview(post.post_text)}" is now live on LinkedIn.',
        post_id=post.id,
    )
    return post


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
