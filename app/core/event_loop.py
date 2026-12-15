import asyncio
import sys


def use_selector_event_loop_on_windows() -> None:
    """
    psycopg's async driver cannot run on Windows' default ProactorEventLoop.
    Call this once, before any event loop is created, on every async entrypoint
    (uvicorn, alembic, pytest-asyncio).
    """
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
