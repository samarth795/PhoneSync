from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

from backend.models import DeviceInfo, MediaItem


class DeviceProvider(Protocol):
    """The seam Android will implement later without changing the API or UI."""

    platform: str

    async def list_devices(self) -> list[DeviceInfo]:
        ...

    async def pair(self, device_id: str) -> DeviceInfo:
        ...

    async def list_media(self, device_id: str) -> list[MediaItem]:
        ...

    async def read_file(self, device_id: str, path: str) -> bytes:
        """Read a whole file from the device (thumbnails, still previews)."""
        ...

    def stream_file(
        self, device_id: str, path: str, offset: int, length: int
    ) -> AsyncIterator[bytes]:
        """Stream a byte range from the device (video preview seeking)."""
        ...

    async def delete_file(self, device_id: str, path: str) -> None:
        """Delete one file from the device (only after a confirmed save)."""
        ...

    def owns(self, device_id: str) -> bool:
        ...
