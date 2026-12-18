from __future__ import annotations

from collections.abc import AsyncIterator

from backend.errors import DeviceError
from backend.models import DeviceInfo, MediaItem


class AndroidProvider:
    """Registered seam for the later ADB/MTP provider.

    This is an explicit product stub, not a hidden placeholder: it reports no
    devices today and every operation explains that Android comes later.
    """

    platform = "android"

    def owns(self, device_id: str) -> bool:
        return device_id.startswith("android:")

    async def list_devices(self) -> list[DeviceInfo]:
        return []

    async def pair(self, device_id: str) -> DeviceInfo:
        raise self._not_yet()

    async def list_media(self, device_id: str) -> list[MediaItem]:
        raise self._not_yet()

    async def read_file(self, device_id: str, path: str) -> bytes:
        raise self._not_yet()

    async def stream_file(
        self, device_id: str, path: str, offset: int, length: int
    ) -> AsyncIterator[bytes]:
        raise self._not_yet()
        yield b""  # pragma: no cover - makes this an async generator

    async def delete_file(self, device_id: str, path: str) -> None:
        raise self._not_yet()

    @staticmethod
    def _not_yet() -> DeviceError:
        return DeviceError(
            "android_not_yet_supported",
            "Android support is planned after the iPhone flow works end to end.",
            action="Use an iPhone over USB, or the Wi-Fi upload page when Stage D lands.",
            status_code=501,
        )
