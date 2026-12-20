from pathlib import Path

from app.core.config import settings
from app.integrations.storage.base import StorageBackend


class LocalStorageBackend(StorageBackend):
    def __init__(self, media_root: str | None = None) -> None:
        self._root = Path(media_root or settings.MEDIA_ROOT)
        self._root.mkdir(parents=True, exist_ok=True)

    async def save(self, relative_path: str, data: bytes, content_type: str) -> str:
        destination = self._root / relative_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        return self.url_for(relative_path)

    async def load(self, relative_path: str) -> bytes:
        return (self._root / relative_path).read_bytes()

    def url_for(self, relative_path: str) -> str:
        # Returned as a path only; the backend's reachable host/port varies
        # (emulator alias, LAN IP, adb reverse tunnel), so the frontend joins
        # this with its own configured API origin rather than the backend
        # guessing an externally-reachable absolute URL.
        normalized = relative_path.replace("\\", "/")
        return f"/media/{normalized}"
