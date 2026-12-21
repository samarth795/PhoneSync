"""Desktop <-> phone share + clipboard, scoped to one Wi-Fi session.

While a Wi-Fi upload session is active the desktop can offer files and a
text snippet to the phone, and the phone can send a text snippet back:

- Desktop (loopback only, enforced by the LAN guard in app.py):
  POST/GET/DELETE /api/share/files, POST/GET /api/share/text
- Phone (session token, under /api/upload/* only):
  GET /api/upload/share, GET /api/upload/share/{id},
  GET/POST /api/upload/text

Shared files live in a session-scoped temp directory, capped at 500 MB
per file. Everything (files + both text directions) is cleared when the
session is revoked, replaced, or expires. Text from the two directions
is stored separately so neither side overwrites the other's snippet.
"""

from __future__ import annotations

import logging
import mimetypes
import secrets
import shutil
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.errors import DeviceError

logger = logging.getLogger("phonesync.share")

MAX_SHARE_FILE_BYTES = 500 * 1024 * 1024  # 500 MB per shared file
MAX_SHARE_TEXT_CHARS = 100_000


@dataclass
class SharedFile:
    id: str
    name: str
    size: int
    path: Path | None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def content_type(self) -> str:
        return mimetypes.guess_type(self.name)[0] or "application/octet-stream"

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "size": self.size,
            "content_type": self.content_type,
            "created_at": self.created_at.isoformat(),
        }


@dataclass
class SharedText:
    text: str
    at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def public(self) -> dict[str, Any]:
        return {"text": self.text, "at": self.at.isoformat()}


def _safe_share_name(raw: str) -> str:
    """Basename only; keep the name recognizable, kill traversal/control."""
    name = raw.replace("\\", "/").rsplit("/", 1)[-1].strip()
    name = "".join(ch if ord(ch) >= 32 and ord(ch) != 127 else "_" for ch in name)
    name = name.strip(" .")
    if not name:
        name = "shared-file"
    if len(name) > 180:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: 180 - len(ext) - 1] + dot + ext) if dot else name[:180]
    return name


class ShareStore:
    """Files + clipboard for the current session; cleared with it."""

    def __init__(self) -> None:
        self._files: dict[str, SharedFile] = {}
        self._temp_dir: Path | None = None
        self.history = []
        self.desktop_text: SharedText | None = None
        self.phone_text: SharedText | None = None

    # -- lifecycle ---------------------------------------------------------

    def clear(self) -> None:
        self.history.clear()
        self._files.clear()
        self.desktop_text = None
        self.phone_text = None
        if self._temp_dir is not None:
            shutil.rmtree(self._temp_dir, ignore_errors=True)
            self._temp_dir = None

    def _ensure_temp_dir(self) -> Path:
        if self._temp_dir is None or not self._temp_dir.is_dir():
            self._temp_dir = Path(tempfile.mkdtemp(prefix="phonesync-share-"))
        return self._temp_dir

    # -- files ---------------------------------------------------------------

    async def add_file(self, upload: Any) -> SharedFile:
        """Store one desktop-shared file (multipart UploadFile)."""
        name = _safe_share_name(upload.filename or "shared-file")
        file_id = secrets.token_hex(8)
        folder = self._ensure_temp_dir() / file_id
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / name
        size = 0
        try:
            with target.open("wb") as handle:
                while True:
                    chunk = await upload.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > MAX_SHARE_FILE_BYTES:
                        raise DeviceError(
                            "share_file_too_large",
                            f"“{name}” is larger than the 500 MB share limit.",
                            action="Share a smaller file, or split it first.",
                            status_code=413,
                        )
                    handle.write(chunk)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        shared = SharedFile(id=file_id, name=name, size=size, path=target)
        self._files[file_id] = shared
        logger.info("Desktop shared a file for the phone (%d bytes).", size)
        return shared

    def contains(self, shared):
        return self._files.get(shared.id) is shared

    def publish(self, grants, budget):
        total = sum(
            len(getattr(g, "data", None) or b"")
            for g in [*self._files.values(), *grants]
        )
        if total > budget or len(self._files) + len(grants) > 500:
            raise DeviceError(
                "share_limit",
                "Remove older shares or start a new session to free space.",
            )
        self._files.update((g.id, g) for g in grants)

    def list_files(self) -> list[dict[str, Any]]:
        return [shared.public() for shared in self._files.values()]

    def get_file(self, file_id: str) -> SharedFile:
        shared = self._files.get(file_id)
        if shared is None or (shared.path is not None and not shared.path.is_file()):
            raise DeviceError(
                "share_file_not_found",
                "That shared file is no longer available.",
                action="Ask the computer to share it again.",
                status_code=404,
            )
        return shared

    def delete_file(self, file_id: str) -> bool:
        shared = self._files.pop(file_id, None)
        if shared is None:
            return False
        if shared.path is not None:
            shutil.rmtree(shared.path.parent, ignore_errors=True)
        return True

    # -- clipboard text --------------------------------------------------------

    def set_text(self, direction: str, text: str) -> SharedText | None:
        """Store one direction's snippet; empty text clears that direction."""
        if len(text) > MAX_SHARE_TEXT_CHARS:
            raise DeviceError(
                "share_text_too_large",
                "That text is too long to share.",
                action=f"Keep shared text under {MAX_SHARE_TEXT_CHARS} characters.",
                status_code=422,
            )
        if text:
            self.history = [*self.history[-9:], {"direction": direction, "text": text}]
        else:
            self.history = [
                row for row in self.history if row["direction"] != direction
            ]
        value = SharedText(text=text) if text else None
        if direction == "desktop":
            self.desktop_text = value
        else:
            self.phone_text = value
        return value

    def text_payload(self) -> dict[str, Any]:
        return {
            **({"history": self.history} if self.history else {}),
            "desktop": self.desktop_text.public() if self.desktop_text else None,
            "phone": self.phone_text.public() if self.phone_text else None,
        }
