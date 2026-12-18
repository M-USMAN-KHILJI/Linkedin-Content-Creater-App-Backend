import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.db.session import get_db
from app.modules.content import service as content_service
from app.modules.content.schemas import GeneratePostRequest, PostOut, PostStatusUpdate
from app.modules.users.models import User

router = APIRouter(prefix="/content", tags=["content"])


@router.post("/posts/generate", response_model=PostOut)
async def generate_post(
    payload: GeneratePostRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PostOut:
    return await content_service.generate_post(db, current_user, payload.prompt.strip())


@router.get("/posts", response_model=list[PostOut])
async def list_posts(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PostOut]:
    return await content_service.list_posts(db, current_user)


@router.patch("/posts/{post_id}/status", response_model=PostOut)
async def update_post_status(
    post_id: uuid.UUID,
    payload: PostStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PostOut:
    return await content_service.set_post_status(db, current_user, post_id, payload.status)
