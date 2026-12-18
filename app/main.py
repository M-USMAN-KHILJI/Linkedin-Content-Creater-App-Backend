from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.event_loop import use_selector_event_loop_on_windows
from app.core.exceptions import AppError

use_selector_event_loop_on_windows()


def create_app() -> FastAPI:
    app = FastAPI(title=settings.APP_NAME, version=settings.APP_VERSION)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(AppError)
    async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Surface the first, most relevant message instead of pydantic's raw
        # error list, so the frontend can show it directly under the field.
        errors = exc.errors()
        detail = errors[0]["msg"] if errors else "Invalid request"
        detail = detail.removeprefix("Value error, ")
        # pydantic's raw error dicts can hold a non-JSON-serializable "ctx"
        # (e.g. the ValueError instance itself); jsonable_encoder sanitizes it.
        return JSONResponse(
            status_code=422,
            content={"detail": detail, "errors": jsonable_encoder(errors)},
        )

    app.include_router(api_router, prefix=settings.API_V1_PREFIX)

    media_root = Path(settings.MEDIA_ROOT)
    media_root.mkdir(parents=True, exist_ok=True)
    app.mount("/media", StaticFiles(directory=str(media_root)), name="media")

    @app.get("/", response_class=HTMLResponse, tags=["health"])
    async def root() -> str:
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{settings.APP_NAME} - Backend Status</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; display: flex; align-items: center; justify-content: center; min-height: 100vh; margin: 0; }}
    .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 2rem 2.5rem; max-width: 460px; box-shadow: 0 10px 25px rgba(0,0,0,0.3); }}
    .badge {{ display: inline-block; background: #065f46; color: #6ee7b7; font-size: 0.85rem; font-weight: 600; padding: 0.25rem 0.75rem; border-radius: 9999px; margin-bottom: 1rem; }}
    h1 {{ margin: 0 0 0.5rem; font-size: 1.5rem; color: #f8fafc; }}
    p {{ margin: 0 0 1.25rem; color: #94a3b8; line-height: 1.5; }}
    .links a {{ color: #38bdf8; text-decoration: none; margin-right: 1.25rem; font-weight: 500; }}
    .links a:hover {{ text-decoration: underline; }}
  </style>
</head>
<body>
  <div class="card">
    <div class="badge">● Backend Running</div>
    <h1>{settings.APP_NAME}</h1>
    <p>Version {settings.APP_VERSION} &middot; Environment: {settings.ENVIRONMENT}</p>
    <div class="links">
      <a href="/health">Health Check (/health)</a>
      <a href="/docs">API Docs (/docs)</a>
    </div>
  </div>
</body>
</html>"""

    @app.get("/health", tags=["health"])
    async def health() -> dict:
        return {"status": "ok"}

    return app


app = create_app()
