from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.api_keys import Provider
from app.db.session import get_db
from app.modules.admin import service
from app.modules.admin.auth import require_admin
from app.modules.admin.schemas import ApiKeyOut, ApiKeyStatus, ApiKeyUpdate

router = APIRouter(
    prefix="/admin/api-keys", tags=["admin"], dependencies=[Depends(require_admin)]
)


@router.get("", response_model=list[ApiKeyOut])
async def list_keys(db: AsyncSession = Depends(get_db)) -> list[ApiKeyOut]:
    return await service.list_keys(db)


@router.put("/{provider}", response_model=ApiKeyStatus)
async def save_key(
    provider: Provider, payload: ApiKeyUpdate, db: AsyncSession = Depends(get_db)
) -> ApiKeyStatus:
    return await service.save_key(db, provider, payload.api_key)


@router.delete("/{provider}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_key(provider: Provider, db: AsyncSession = Depends(get_db)) -> None:
    await service.remove_key(db, provider)


@router.post("/{provider}/check", response_model=ApiKeyStatus)
async def check_key(provider: Provider, db: AsyncSession = Depends(get_db)) -> ApiKeyStatus:
    return await service.check_current_key(db, provider)
