from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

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

    @app.get("/health", tags=["health"])
    async def health() -> dict:
        return {"status": "ok"}

    return app


app = create_app()
