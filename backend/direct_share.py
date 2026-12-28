"""Explicit session grants for individual AFC files, never arbitrary paths."""

import asyncio
import io
import posixpath
import secrets
from dataclasses import dataclass
from urllib.parse import quote

from fastapi import Response
from PIL import Image, ImageOps

from backend.errors import DeviceError
from backend.models import MediaItem, MediaKind
from backend.share_service import SharedFile, _safe_share_name

MAX_JPEG_BYTES = 64 * 1024**2
convert_slot = asyncio.Semaphore(1)
stream_slots = asyncio.Semaphore(2)


@dataclass
class Grant(SharedFile):
    source: MediaItem | None = None
    data: bytes | None = None


def clean_jpg(raw):
    from pillow_heif import register_heif_opener

    register_heif_opener()
    with Image.open(io.BytesIO(raw)) as image:
        if image.width * image.height > 60_000_000:
            raise ValueError("Image too large")
        still = ImageOps.exif_transpose(image).convert("RGB")
        still.info.clear()
        out = io.BytesIO()
        still.save(out, "JPEG", quality=92)
        return out.getvalue()


async def grant(manager, registry, device_id, ids, private, include_motion):
    session = manager.require_active_session()
    items = await registry.get_items(device_id, ids)
    grants = []
    used = 0
    for item in items:
        if private and item.kind == MediaKind.VIDEO:
            raise DeviceError(
                "video_metadata",
                "Private JPG requires stills only. Remove videos or choose originals.",
            )
        if manager.active_session() is not session:
            raise DeviceError("session_changed", "Reconnect the phone before sharing.")
        sources = [item]
        if (
            not private
            and include_motion
            and item.companion_path
            and item.companion_size_bytes
        ):
            sources.append(
                item.model_copy(
                    update={
                        "path": item.companion_path,
                        "name": posixpath.basename(item.companion_path),
                        "size_bytes": item.companion_size_bytes,
                    }
                )
            )
        for source in sources:
            name = _safe_share_name(source.name)
            data = None
            if private:
                if source.size_bytes > MAX_JPEG_BYTES:
                    raise DeviceError(
                        "share_size", "Still exceeds the private conversion budget."
                    )
                async with convert_slot:
                    raw = await registry.provider_for(device_id).read_file(
                        device_id, source.path
                    )
                    try:
                        data = await asyncio.to_thread(clean_jpg, raw)
                    except Exception as exc:
                        raise DeviceError(
                            "share_conversion",
                            "Could not strip metadata. Nothing shared.",
                        ) from exc
                    del raw
                used += len(data)
                if used > MAX_JPEG_BYTES:
                    raise DeviceError(
                        "share_size",
                        "Private copies exceed 64 MiB. Share fewer photos.",
                    )
                name = f"Photo-{secrets.token_hex(4)}.jpg"
            grants.append(
                Grant(
                    id=secrets.token_hex(16),
                    name=name,
                    size=len(data) if data else source.size_bytes,
                    path=None,
                    source=source if data is None else None,
                    data=data,
                )
            )
    if manager.active_session() is not session:
        raise DeviceError("session_changed", "Session changed. Nothing shared.")
    manager.share.publish(grants, MAX_JPEG_BYTES)
    return {"files": [g.public() for g in grants]}


async def download(shared, manager, registry, session, request, stream_response):
    headers = {
        "Content-Disposition": "attachment; filename*=UTF-8''"
        + quote(shared.name, safe=""),
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }
    if shared.data is not None:
        return Response(shared.data, media_type="image/jpeg", headers=headers)
    source = shared.source
    current = await registry.get_item(source.device_id, source.id)
    if current.modified_at != source.modified_at or (
        source.path,
        source.size_bytes,
    ) not in {
        (current.path, current.size_bytes),
        (current.companion_path, current.companion_size_bytes),
    }:
        raise DeviceError(
            "changed", "The original changed. Share it again.", status_code=409
        )
    response = await stream_response(source.device_id, source, request)
    response.headers.update(headers)
    if response.status_code == 416:
        return response
    chunks = response.body_iterator

    async def stream():
        async with stream_slots:
            try:
                async for chunk in chunks:
                    if (
                        manager.active_session() is not session
                        or not manager.share.contains(shared)
                    ):
                        break
                    yield chunk
            finally:
                await chunks.aclose()

    response.body_iterator = stream()
    return response
