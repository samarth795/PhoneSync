from __future__ import annotations

import asyncio
import io
import posixpath
from collections import OrderedDict

from backend.errors import DeviceError
from backend.models import MediaItem, MediaKind

# iOS keeps its own JPEG thumbnails under
# /PhotoData/Thumbnails/V2/DCIM/<folder>/<filename>/5005.JPG
# Reading those is ~50x less USB traffic than decoding the original HEIC.
THUMBNAIL_CANDIDATES = ("5005.JPG", "5003.JPG", "5002.JPG", "5001.JPG")

MAX_THUMBNAIL_CACHE_BYTES = 64 * 1024 * 1024
MAX_PREVIEW_CACHE_BYTES = 96 * 1024 * 1024


class _ByteLRU:
    """RAM-only cache with a byte budget. Nothing ever touches disk."""

    def __init__(self, max_bytes: int) -> None:
        self.max_bytes = max_bytes
        self._entries: OrderedDict[tuple[str, str, int], bytes] = OrderedDict()
        self._total = 0

    def get(self, key: tuple[str, str, int]) -> bytes | None:
        value = self._entries.get(key)
        if value is not None:
            self._entries.move_to_end(key)
        return value

    def put(self, key: tuple[str, str, int], value: bytes) -> None:
        if len(value) > self.max_bytes:
            return
        old = self._entries.pop(key, None)
        if old is not None:
            self._total -= len(old)
        self._entries[key] = value
        self._total += len(value)
        while self._total > self.max_bytes and self._entries:
            _, evicted = self._entries.popitem(last=False)
            self._total -= len(evicted)

    def clear_device(self, device_id: str) -> None:
        for key in [k for k in self._entries if k[0] == device_id]:
            self._total -= len(self._entries.pop(key))


def ios_thumbnail_paths(item: MediaItem) -> list[str]:
    folder = posixpath.basename(item.folder)
    base = f"/PhotoData/Thumbnails/V2/DCIM/{folder}/{item.name}"
    return [f"{base}/{candidate}" for candidate in THUMBNAIL_CANDIDATES]


def _decode_to_jpeg(data: bytes, max_dimension: int, quality: int) -> bytes:
    from PIL import Image, ImageOps

    try:
        from pillow_heif import register_heif_opener

        register_heif_opener()
    except Exception:
        pass  # JPG/PNG still work; HEIC will fail below with a clear error.

    with Image.open(io.BytesIO(data)) as image:
        image = ImageOps.exif_transpose(image)
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        image.thumbnail((max_dimension, max_dimension), Image.LANCZOS)
        out = io.BytesIO()
        image.save(out, format="JPEG", quality=quality, optimize=True)
        return out.getvalue()


class MediaService:
    """Thumbnails and previews, generated on demand and cached in RAM only."""

    def __init__(self, registry) -> None:  # DeviceRegistry, avoids a cycle
        self.registry = registry
        self._thumbnails = _ByteLRU(MAX_THUMBNAIL_CACHE_BYTES)
        self._previews = _ByteLRU(MAX_PREVIEW_CACHE_BYTES)
        # Bound parallel USB reads so scrolling fast cannot flood AFC.
        self._read_semaphore = asyncio.Semaphore(6)
        self._inflight: dict[tuple[str, str, int], asyncio.Task[bytes]] = {}

    def clear_device(self, device_id: str) -> None:
        self._thumbnails.clear_device(device_id)
        self._previews.clear_device(device_id)

    async def thumbnail(self, device_id: str, item: MediaItem, size: int) -> bytes:
        key = (device_id, item.id, size)
        cached = self._thumbnails.get(key)
        if cached is not None:
            return cached
        return await self._dedupe(key, self._make_thumbnail(device_id, item, size), self._thumbnails)

    async def preview(self, device_id: str, item: MediaItem) -> bytes:
        """Full-size still preview as JPEG (max 2048px). Videos stream instead."""
        key = (device_id, item.id, 2048)
        cached = self._previews.get(key)
        if cached is not None:
            return cached
        return await self._dedupe(key, self._make_preview(device_id, item), self._previews)

    async def _dedupe(self, key, coro, cache: _ByteLRU) -> bytes:
        task = self._inflight.get(key)
        if task is None:
            async def run() -> bytes:
                async with self._read_semaphore:
                    data = await coro
                cache.put(key, data)
                return data

            task = asyncio.create_task(run())
            self._inflight[key] = task
            task.add_done_callback(lambda _: self._inflight.pop(key, None))
        else:
            coro.close()
        return await asyncio.shield(task)

    async def _make_thumbnail(self, device_id: str, item: MediaItem, size: int) -> bytes:
        provider = self.registry.provider_for(device_id)

        # Fast path: iOS's own thumbnail (works for photos, Live Photos, videos).
        for path in ios_thumbnail_paths(item):
            try:
                data = await provider.read_file(device_id, path)
            except DeviceError:
                break
            except Exception:
                continue
            if data:
                try:
                    return await asyncio.to_thread(_decode_to_jpeg, data, size, 80)
                except Exception:
                    return data  # already a JPEG; serve as-is

        # Fallback: decode the original still.
        if item.kind in (MediaKind.PHOTO, MediaKind.LIVE_PHOTO):
            if item.size_bytes > 96 * 1024**2:
                raise DeviceError("large_image", "Save as Original to view this large image.", action="Use Original.", status_code=422)
            data = await provider.read_file(device_id, item.path)
            try:
                return await asyncio.to_thread(_decode_to_jpeg, data, size, 80)
            except Exception as exc:
                raise DeviceError(
                    "thumbnail_failed",
                    f"Could not make a thumbnail for {item.name}.",
                    action="The file may be iCloud-only or in a format PhoneSync cannot decode yet.",
                    status_code=422,
                ) from exc

        raise DeviceError(
            "thumbnail_unavailable",
            f"No thumbnail is available for {item.name} yet.",
            action="Open it on the iPhone once so iOS generates a thumbnail, then refresh.",
            status_code=404,
        )

    async def _make_preview(self, device_id: str, item: MediaItem) -> bytes:
        provider = self.registry.provider_for(device_id)
        if item.size_bytes > 96 * 1024**2:
            raise DeviceError("large_image", "Save as Original to view this large image.", action="Use Original.", status_code=422)
        data = await provider.read_file(device_id, item.path)
        try:
            return await asyncio.to_thread(_decode_to_jpeg, data, 2048, 88)
        except Exception as exc:
            raise DeviceError(
                "preview_failed",
                f"Could not preview {item.name}.",
                action="The file may be iCloud-only or in a format PhoneSync cannot decode yet.",
                status_code=422,
            ) from exc
