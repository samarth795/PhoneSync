"""EXIF/photo info for the preview panel. Location is presence-only."""

from __future__ import annotations

import asyncio
import io
from typing import Any

from backend.models import MediaItem, MediaKind, PhotoInfo

_MAX_EXIF_BYTES = 80 * 1024 * 1024
_cache: dict[tuple[str, str], PhotoInfo] = {}


def _ratio(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _parse_exif(data: bytes) -> dict[str, Any]:
    from PIL import Image

    try:
        from pillow_heif import register_heif_opener

        register_heif_opener()
    except Exception:
        pass
    out: dict[str, Any] = {}
    with Image.open(io.BytesIO(data)) as image:
        out["width"], out["height"] = image.size
        exif = image.getexif()
        if not exif:
            return out
        make = str(exif.get(271) or "").strip()
        model = str(exif.get(272) or "").strip()
        camera = " ".join(part for part in [make, model] if part and part not in make or part == make)
        # Avoid "Apple Apple iPhone..." duplication.
        if make and model.startswith(make):
            camera = model
        elif make and model:
            camera = f"{make} {model}"
        else:
            camera = model or make
        if camera:
            out["camera"] = camera
        if exif.get(36867):
            out["date_taken"] = str(exif.get(36867))
        try:
            ifd = exif.get_ifd(0x8769)  # Exif IFD
        except Exception:
            ifd = {}
        focal = _ratio(ifd.get(37386))
        if focal:
            out["focal_length"] = f"{focal:g} mm"
        aperture = _ratio(ifd.get(33437))
        if aperture:
            out["aperture"] = f"ƒ/{aperture:g}"
        exposure = _ratio(ifd.get(33434))
        if exposure and exposure > 0:
            out["shutter"] = f"{exposure:g} s"
        if ifd.get(34855):
            try:
                out["iso"] = int(ifd[34855])
            except (TypeError, ValueError):
                pass
        if ifd.get(42036):
            out["lens"] = str(ifd[42036]).strip()
        if not out.get("date_taken") and ifd.get(36867):
            out["date_taken"] = str(ifd[36867])
        try:
            gps = exif.get_ifd(0x8825)  # GPS IFD: presence only, never coordinates
            out["has_location"] = bool(gps)
        except Exception:
            out["has_location"] = False
    return out


async def photo_info(registry: Any, device_id: str, item: MediaItem) -> PhotoInfo:
    key = (device_id, item.id)
    if key in _cache:
        return _cache[key]
    info = PhotoInfo(
        name=item.name,
        kind=item.kind,
        size_bytes=item.total_size_bytes,
        path=item.path,
        modified_at=item.modified_at,
    )
    if item.kind in (MediaKind.PHOTO, MediaKind.LIVE_PHOTO) and item.size_bytes <= _MAX_EXIF_BYTES:
        try:
            provider = registry.provider_for(device_id)
            data = await provider.read_file(device_id, item.path)
            parsed = await asyncio.to_thread(_parse_exif, data)
            for field_name, value in parsed.items():
                setattr(info, field_name, value)
        except Exception:
            pass  # info panel still shows file facts
    if len(_cache) > 500:
        _cache.clear()
    _cache[key] = info
    return info
