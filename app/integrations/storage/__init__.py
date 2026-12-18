from app.core.config import settings
from app.integrations.storage.base import StorageBackend
from app.integrations.storage.local import LocalStorageBackend


def get_storage_backend() -> StorageBackend:
    if settings.STORAGE_BACKEND == "s3":
        from app.integrations.storage.s3 import S3StorageBackend

        return S3StorageBackend()
    return LocalStorageBackend()
