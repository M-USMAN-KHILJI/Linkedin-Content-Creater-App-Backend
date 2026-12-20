from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.db.session import get_db
from app.modules.auth.schemas import TokenResponse
from app.modules.linkedin import repository as linkedin_repo
from app.modules.linkedin import service
from app.modules.users.models import User

router = APIRouter(prefix="/linkedin", tags=["linkedin"])


class ExchangeCodeRequest(BaseModel):
    code: str


class LinkedInAccountStatus(BaseModel):
    connected: bool
    name: str | None = None
    email: str | None = None
    profile_picture: str | None = None


@router.get("/auth-url")
async def get_auth_url() -> dict[str, str]:
    return service.build_authorization_url()


@router.get("/callback", response_class=HTMLResponse)
async def linkedin_callback(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    error_description: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> str:
    if error or not code or not state:
        reason = error_description or error or "LinkedIn login was cancelled"
        deep_link = f"linkedinapp://linkedin-callback?error={reason}"
    else:
        one_time_code = await service.handle_callback(db, code=code, state=state)
        deep_link = f"linkedinapp://linkedin-callback?code={one_time_code}"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta http-equiv="refresh" content="0;url={deep_link}" />
  <title>Returning to App</title>
</head>
<body style="font-family:system-ui,sans-serif;text-align:center;padding:2rem;">
  <p>Returning to LinkedIn AI Studio...</p>
  <a href="{deep_link}">Open App</a>
  <script>window.location.href = "{deep_link}";</script>
</body>
</html>"""


@router.post("/exchange", response_model=TokenResponse)
async def exchange_code(payload: ExchangeCodeRequest) -> TokenResponse:
    return service.exchange_one_time_code(payload.code)


@router.get("/me", response_model=LinkedInAccountStatus)
async def get_linkedin_status(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LinkedInAccountStatus:
    account = await linkedin_repo.get_by_user_id(db, current_user.id)
    if account is None:
        return LinkedInAccountStatus(connected=False)

    return LinkedInAccountStatus(
        connected=True,
        name=account.name,
        email=account.email,
        profile_picture=account.profile_picture,
    )


@router.delete("/me", response_model=LinkedInAccountStatus)
async def disconnect_linkedin(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LinkedInAccountStatus:
    await service.disconnect_account(db, current_user.id)
    return LinkedInAccountStatus(connected=False)
