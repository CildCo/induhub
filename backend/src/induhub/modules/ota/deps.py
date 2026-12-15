"""Shared dependencies for OTA routes."""

from __future__ import annotations

from functools import lru_cache

from induhub.core.config import settings
from induhub.core.errors import AppError
from induhub.modules.ota.storage import OtaStorage


def require_ota_enabled() -> None:
    """Reject OTA routes when the feature is disabled by configuration.

    The tenant status endpoint stays reachable so the console can show an
    honest disabled state instead of mistaking the 404 for a missing page.
    """
    if not settings.ota_enabled:
        raise AppError("OTA_DISABLED", "OTA 未启用", status_code=404)



@lru_cache(maxsize=8)
def _storage_for(root: str) -> OtaStorage:
    """Cache storage instances by root so concurrent requests share one object."""
    return OtaStorage(root)


def get_ota_storage() -> OtaStorage:
    """Return the configured OTA storage, creating its directories if needed."""
    storage = _storage_for(settings.ota_storage_dir)
    storage.ensure_ready()
    return storage
