"""Screenshot heuristic for media listing items.

Honest heuristic, not ground truth: iOS screenshots are PNGs, while camera
photos are HEIC/JPG, so a PNG whose name looks like a camera/screenshot
name — or whose pixel dimensions (when known from metadata) exactly match
a known iPhone screenshot size, portrait or landscape — is flagged.
A PNG with an unrelated name and unknown/other dimensions is not flagged.
"""

from __future__ import annotations

import posixpath
import re

# (width, height) portrait screenshot sizes for iPhone models.
IPHONE_SCREENSHOT_SIZES: frozenset[tuple[int, int]] = frozenset(
    {
        (640, 1136),    # iPhone 5 / SE (1st gen)
        (750, 1334),    # iPhone 6/7/8, SE (2nd/3rd gen)
        (1080, 1920),   # iPhone 6/7/8 Plus (display-zoom screenshots)
        (1242, 2208),   # iPhone 6/7/8 Plus
        (828, 1792),    # iPhone XR, 11
        (1125, 2436),   # iPhone X, XS, 11 Pro
        (1242, 2688),   # iPhone XS Max, 11 Pro Max
        (1170, 2532),   # iPhone 12, 12 Pro, 13, 13 Pro, 14
        (1284, 2778),   # iPhone 12/13 Pro Max, 14 Plus
        (1179, 2556),   # iPhone 14 Pro, 15, 15 Pro, 16
        (1290, 2796),   # iPhone 14/15 Pro Max, 15/16 Plus
        (1206, 2622),   # iPhone 16 Pro
        (1320, 2868),   # iPhone 16 Pro Max
    }
)

_NAME_PATTERNS = (
    re.compile(r"^IMG_\d{3,}$", re.IGNORECASE),          # DCIM screenshot name
    re.compile(r"^IMG_\d{3,}[-_ ]?\d*$", re.IGNORECASE),
    re.compile(r"^screenshot\b", re.IGNORECASE),
    re.compile(r"^screen[ _-]?shot\b", re.IGNORECASE),
    re.compile(r"screenshot", re.IGNORECASE),
)


def is_screenshot(
    name: str,
    extension: str | None = None,
    width: int | None = None,
    height: int | None = None,
    path: str | None = None,
) -> bool:
    ext = (extension or posixpath.splitext(name)[1]).lower().lstrip(".")
    if ext != "png":
        return False
    if width and height:
        if (width, height) in IPHONE_SCREENSHOT_SIZES or (
            height,
            width,
        ) in IPHONE_SCREENSHOT_SIZES:
            return True
    if path and "screenshot" in path.lower():
        return True
    stem = posixpath.splitext(posixpath.basename(name))[0]
    return any(pattern.search(stem) for pattern in _NAME_PATTERNS)
