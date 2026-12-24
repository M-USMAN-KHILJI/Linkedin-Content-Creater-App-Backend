from fastapi import APIRouter

from app.modules.admin.router import router as admin_router
from app.modules.auth.router import router as auth_router
from app.modules.content.router import router as content_router
from app.modules.linkedin.router import router as linkedin_router
from app.modules.notifications.router import router as notifications_router
from app.modules.publishing.router import router as publishing_router
from app.modules.users.router import router as users_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(admin_router)
api_router.include_router(users_router)
api_router.include_router(linkedin_router)
api_router.include_router(content_router)
api_router.include_router(publishing_router)
api_router.include_router(notifications_router)
