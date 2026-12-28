"""Advisory cleanup signals. No disk writes, original hashes or GPS."""

import asyncio
import io

from PIL import Image, ImageFilter, ImageOps, ImageStat

from backend.models import MediaKind

# Keep room for interactive preview and grid reads on the existing AFC pool.
slots = asyncio.Semaphore(2)


def features(data: bytes) -> dict:
    """64 horizontal comparisons, coarse color, and scale-normalized edge energy."""
    with Image.open(io.BytesIO(data)) as source:
        if min(source.size) < 96:
            raise ValueError("Insufficient thumbnail detail")
        rgb = ImageOps.exif_transpose(source).convert("RGB")
        color = list(rgb.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0)))
        gray = ImageOps.fit(rgb.convert("L"), (160, 160), Image.Resampling.LANCZOS)
        grid = gray.resize((9, 8), Image.Resampling.LANCZOS).tobytes()
        bits = 0
        for y in range(8):
            for x in range(8):
                i = y * 9 + x
                bits = bits * 2 + int(grid[i] > grid[i + 1])
        # Absolute four-neighbour Laplacian. Drop the unfiltered border.
        response = gray.filter(
            ImageFilter.Kernel((3, 3), (0, -1, 0, -1, 4, -1, 0, -1, 0), 1, 128)
        )
        sharpness = ImageStat.Stat(response.crop((1, 1, 159, 159))).var[0]
        contrast = ImageStat.Stat(gray).stddev[0]
        return dict(
            hash=f"{bits:016x}",
            color=color,
            sharpness=round(sharpness, 2),
            aspect=round(rgb.width / rgb.height, 2),
            usable=contrast >= 14,
            soft=contrast >= 14 and sharpness < 28,
        )


async def inspect_thumbnail(registry, device_id, item):
    if item.kind == MediaKind.VIDEO or item.extension not in {
        "heic",
        "heif",
        "jpg",
        "jpeg",
        "png",
    }:
        return {"id": item.id, "ignored": True}
    async with slots:
        try:
            data = await registry.media.thumbnail(device_id, item, 256)
            return {"id": item.id, **await asyncio.to_thread(features, data)}
        except Exception:
            # Missing local assets and unavailable thumbnails are never blur evidence.
            return {"id": item.id, "ignored": True}
