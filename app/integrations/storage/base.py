from abc import ABC, abstractmethod


class StorageBackend(ABC):
    @abstractmethod
    async def save(self, relative_path: str, data: bytes, content_type: str) -> str:
        """Persist bytes at relative_path and return a URL/path the app can serve."""

    @abstractmethod
    def url_for(self, relative_path: str) -> str:
        """Return the public URL for a previously saved relative_path."""

    @abstractmethod
    async def load(self, relative_path: str) -> bytes:
        """Return the raw bytes previously saved at relative_path."""
