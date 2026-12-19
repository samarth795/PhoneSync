"""Free-space guard for save / Wi-Fi destinations.

Warn (but proceed) below 500 MB free; hard-block with 507 below 50 MB,
where a transfer would almost certainly fail part-way through.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from backend.errors import DeviceError

WARN_FREE_BYTES = 500 * 1024 * 1024
BLOCK_FREE_BYTES = 50 * 1024 * 1024


def _human(num_bytes: int) -> str:
    if num_bytes >= 1024**3:
        return f"{num_bytes / 1024**3:.1f} GB"
    return f"{num_bytes / 1024**2:.0f} MB"


def free_bytes_for(destination: Path) -> int | None:
    """Free bytes on the destination's volume, or None if unknowable.

    The destination may not exist yet, so walk up to the nearest
    existing ancestor (same volume in practice).
    """
    probe = destination
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    try:
        return shutil.disk_usage(probe).free
    except OSError:
        return None


def check_free_space(destination: Path) -> tuple[str | None, int | None]:
    """Return (warning, free_bytes); raise DeviceError 507 if < 50 MB free."""
    free = free_bytes_for(destination)
    if free is None:
        return None, None
    if free < BLOCK_FREE_BYTES:
        raise DeviceError(
            "destination_disk_full",
            f"Only {_human(free)} free on the destination drive — "
            "PhoneSync needs at least 50 MB free to start.",
            action="Free up space, or pick a destination on another drive.",
            status_code=507,
        )
    if free < WARN_FREE_BYTES:
        return (
            f"Low disk space: only {_human(free)} free on the destination drive.",
            free,
        )
    return None, free
