from __future__ import annotations

import asyncio
import hashlib
import io
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone

from backend.devices.media import RawMediaFile, group_media_files
from backend.errors import DeviceError
from backend.models import DeviceInfo, DeviceStatus, MediaItem

MOCK_DEVICE_ID = "mock:iphone-16-pro-max"


class MockIOSProvider:
    """Deterministic metadata for UI development without a cable.

    Enabled only with PHONESYNC_MOCK=1. It never creates photo files; it only
    returns the same metadata shape the real AFC provider returns.
    """

    platform = "ios"

    def __init__(self) -> None:
        self.deleted: list[str] = []

    def owns(self, device_id: str) -> bool:
        return device_id == MOCK_DEVICE_ID

    async def list_devices(self) -> list[DeviceInfo]:
        return [
            DeviceInfo(
                id=MOCK_DEVICE_ID,
                platform="ios",
                name="Samarth's iPhone (mock)",
                model="iPhone 16 Pro Max",
                os_version="iOS 26",
                connection="mock",
                status=DeviceStatus.CONNECTED,
                message="Mock device for development — no phone is being read.",
                udid_suffix="MOCK",
            )
        ]

    async def pair(self, device_id: str) -> DeviceInfo:
        self._require(device_id)
        return (await self.list_devices())[0]

    async def list_media(self, device_id: str) -> list[MediaItem]:
        self._require(device_id)
        now = datetime.now(timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0)
        files: list[RawMediaFile] = []
        extensions = [".HEIC", ".JPG", ".PNG", ".HEIC", ".JPG"]
        import os
        for index in range(int(os.getenv("PHONESYNC_MOCK_COUNT", "240"))):
            modified = now - timedelta(hours=index * 7, minutes=index % 43)
            folder = f"/DCIM/{100 + (index // 80)}APPLE"
            stem = f"IMG_{9000 - index:04d}"
            if index % 17 == 0:
                files.append(
                    RawMediaFile(
                        path=f"{folder}/{stem}.MOV",
                        size_bytes=48_000_000 + index * 91_000,
                        modified_at=modified,
                    )
                )
            elif index % 5 == 0:
                files.append(
                    RawMediaFile(
                        path=f"{folder}/{stem}.HEIC",
                        size_bytes=3_200_000 + index * 7_100,
                        modified_at=modified,
                    )
                )
                files.append(
                    RawMediaFile(
                        path=f"{folder}/{stem}.MOV",
                        size_bytes=5_400_000 + index * 11_000,
                        modified_at=modified,
                    )
                )
            else:
                extension = extensions[index % len(extensions)]
                files.append(
                    RawMediaFile(
                        path=f"{folder}/{stem}{extension}",
                        size_bytes=2_400_000 + index * 5_300,
                        modified_at=modified,
                        # Mock PNGs are screenshots (known iPhone size).
                        width=1290 if extension == ".PNG" else None,
                        height=2796 if extension == ".PNG" else None,
                    )
                )
        return group_media_files(device_id, files)

    async def read_file(self, device_id: str, path: str) -> bytes:
        self._require(device_id)
        if "/Thumbnails/" in path:
            return await asyncio.to_thread(_mock_image,path, 400, 300)
        return await asyncio.to_thread(_mock_image,path, 1200, 900)

    async def stream_file(
        self, device_id: str, path: str, offset: int, length: int
    ) -> AsyncIterator[bytes]:
        """Yield exactly `length` bytes (mock metadata sizes are fictional).

        The first bytes are a real JPEG so previews render; the rest is
        padding, chunked like the real AFC stream so save/cancel behave
        the same way they do against hardware.
        """
        self._require(device_id)
        data = _mock_image(path, 800, 600)
        remaining = length
        position = offset
        while remaining > 0:
            chunk_size = min(262_144, remaining)
            if position < len(data):
                chunk = data[position : position + chunk_size]
                chunk = chunk + b"\0" * (chunk_size - len(chunk))
            else:
                chunk = b"\0" * chunk_size
            yield chunk
            position += chunk_size
            remaining -= chunk_size
            await asyncio.sleep(0.001)

    async def delete_file(self, device_id: str, path: str) -> None:
        self._require(device_id)
        self.deleted.append(path)

    @staticmethod
    def _require(device_id: str) -> None:
        if device_id != MOCK_DEVICE_ID:
            raise DeviceError(
                "device_not_found",
                "That mock device is not available.",
                status_code=404,
            )


def _mock_image(path: str, width: int, height: int) -> bytes:
    """Deterministic gradient 'photo' so the UI can be judged without a phone."""
    from PIL import Image, ImageDraw

    digest = hashlib.sha256(path.encode()).digest()
    top = (digest[0], digest[1], digest[2])
    bottom = (digest[3], digest[4], digest[5])
    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)
    for y in range(height):
        ratio = y / max(height - 1, 1)
        draw.line(
            [(0, y), (width, y)],
            fill=tuple(int(top[i] + (bottom[i] - top[i]) * ratio) for i in range(3)),
        )
    # A soft sun/moon disc and horizon so tiles do not look like flat swatches.
    cx, cy, r = width * (0.25 + digest[6] / 512), height * 0.32, height * 0.16
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 244, 214))
    draw.rectangle([0, height * 0.72, width, height], fill=(20, 32, 48))
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=85)
    return out.getvalue()
