"""Diagnostics support: app version + an in-memory log ring buffer.

Backend code logs through the ``phonesync`` logger (children like
``phonesync.save``). A handler captures the last lines in RAM only —
nothing is written to disk — for GET /api/diagnostics, which the user can
copy and send when something goes wrong. Log lines must never contain
photo paths (the destination folder is the one allowed path), and the
user's home directory is scrubbed to ``~`` on capture.
"""

from __future__ import annotations

import logging
import os
import platform
import sys
from collections import deque
from pathlib import Path

APP_VERSION = "1.1.1"
MAX_LOG_LINES = 500
LOG_TAIL_LINES = 100


def scrub_home(text: str) -> str:
    home = str(Path.home())
    if home and home != "/":
        text = text.replace(home, "~")
    return text


class RingBufferHandler(logging.Handler):
    """Keeps the last MAX_LOG_LINES formatted, home-scrubbed log lines."""

    def __init__(self, capacity: int = MAX_LOG_LINES) -> None:
        super().__init__(level=logging.DEBUG)
        self._lines: deque[str] = deque(maxlen=capacity)
        self.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        )

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if os.getenv("PHONESYNC_MOCK") == "1":
                self._lines.append(scrub_home(self.format(record)))
            else:
                # Never copy exception text, request URLs or file paths.
                category = record.name.split(".")[0]
                if category not in {"backend", "uvicorn", "pymobiledevice3", "asyncio"}:
                    category = "runtime"
                self._lines.append(
                    f"{record.levelname} · {category} · {int(record.created)}"
                )
        except Exception:
            pass  # diagnostics must never break the app

    def tail(self, count: int = LOG_TAIL_LINES) -> list[str]:
        return list(self._lines)[-count:]

    def clear(self) -> None:
        self._lines.clear()


log_buffer = RingBufferHandler()
_installed = False


def install_log_capture() -> RingBufferHandler:
    """Attach the ring buffer to the phonesync + uvicorn.error loggers."""
    global _installed
    if not _installed:
        app_logger = logging.getLogger("phonesync")
        app_logger.setLevel(logging.INFO)
        if log_buffer not in app_logger.handlers:
            app_logger.addHandler(log_buffer)
        uvicorn_logger = logging.getLogger("uvicorn.error")
        if log_buffer not in uvicorn_logger.handlers:
            uvicorn_logger.addHandler(log_buffer)
        _installed = True
    return log_buffer


def os_description() -> str:
    return f"{platform.system()} {platform.release()} ({platform.machine()})".strip()


def python_description() -> str:
    return platform.python_version() or sys.version.split()[0]


def diagnostics_payload(
    *,
    devices: list[dict],
    library_counts: dict,
    destination: str,
    free_space: int | None,
    device_error: dict | None = None,
) -> dict:
    install_log_capture()
    payload: dict = {
        "app_version": APP_VERSION,
        "os": os_description(),
        "python": python_description(),
        "devices": devices,
        "library_counts": library_counts,
        "destination": scrub_home(destination),
        "free_space": free_space,
        "log_tail": log_buffer.tail(),
    }
    if device_error is not None:
        payload["device_error"] = device_error
    # Environment sanity without leaking values: mock mode is already
    # visible in /api/health, and support needs to know it.
    payload["mock_mode"] = os.getenv("PHONESYNC_MOCK", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    if not payload["mock_mode"]:
        payload["devices"] = [
            {"id": f"Device {n}", "status": d["status"]}
            for n, d in enumerate(devices, 1)
        ]
        payload["library_counts"] = {
            f"Device {n}": library_counts[d["id"]]
            for n, d in enumerate(devices, 1)
            if d["id"] in library_counts
        }
        payload["destination"] = "Configured" if destination else "Unset"
        if device_error:
            payload["device_error"] = {
                "message": "USB scan failed. Check trust and unlock. On Windows install Apple Devices."
            }
    return payload
