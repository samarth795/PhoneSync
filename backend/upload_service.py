"""Wi-Fi upload sessions (Stage D).

Security model: the server binds the LAN so an iPhone on the same Wi-Fi can
reach the upload page, but a middleware (see app.py) restricts non-loopback
clients to /upload + /api/upload/* only, and those endpoints require a
one-session token (128-bit, in the QR URL) or a 6-digit short code for manual
entry. Sessions expire after 30 minutes; creating a new one revokes the old;
wrong-token attempts are rate-limited per IP. The library/save/delete APIs
are never reachable from the network.
"""

from __future__ import annotations

import asyncio
import hmac
import ipaddress
import os
import re
import secrets
import socket
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from backend.errors import DeviceError

SESSION_TTL = timedelta(minutes=30)
MAX_FILE_BYTES = 20 * 1024**3  # 20 GB per file
ALLOWED_EXTENSIONS = {
    "heic", "heif", "jpg", "jpeg", "png", "gif", "webp", "dng",
    "mov", "mp4", "m4v",
}
MAX_FAILURES = 10
FAILURE_WINDOW_SECONDS = 300
LOCKOUT_SECONDS = 300


def detect_lan_ip() -> str | None:
    """Best private IPv4 of this computer, or None if not on a LAN."""
    candidates: list[str] = []
    # UDP "connect" trick: no packet is sent, the OS picks the egress iface.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            candidates.append(sock.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            candidates.append(info[4][0])
    except OSError:
        pass
    for candidate in candidates:
        try:
            ip = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if ip.is_private and not ip.is_loopback and not ip.is_link_local:
            return candidate
    return None


def computer_name() -> str:
    name = socket.gethostname() or "this computer"
    return name.removesuffix(".local")


_UNSAFE = re.compile(r"[^A-Za-z0-9._ ()-]+")


def sanitize_filename(raw: str) -> str:
    """Basename only, safe characters, bounded length. Kills traversal."""
    name = raw.replace("\\", "/").rsplit("/", 1)[-1].strip()
    name = _UNSAFE.sub("_", name).strip(" .")
    if not name:
        name = "upload"
    if len(name) > 180:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: 180 - len(ext) - 1] + dot + ext) if dot else name[:180]
    return name


@dataclass
class ReceivedFile:
    name: str
    size: int
    at: datetime
    skipped: bool = False


@dataclass
class UploadSession:
    token: str
    short_code: str
    destination: Path
    lan_ip: str
    port: int
    expires_at: datetime
    received: list[ReceivedFile] = field(default_factory=list)

    @property
    def url(self) -> str:
        return f"http://{self.lan_ip}:{self.port}/upload?token={self.token}"

    @property
    def expired(self) -> bool:
        return datetime.now(timezone.utc) >= self.expires_at


class UploadManager:
    def __init__(
        self,
        port: int,
        lan_ip_detector: Callable[[], str | None] = detect_lan_ip,
    ) -> None:
        self.port = port
        self._detect_lan_ip = lan_ip_detector
        self._session: UploadSession | None = None
        self._failures: dict[str, list[float]] = {}
        self._lockouts: dict[str, float] = {}
        self._finalize_lock = asyncio.Lock()

    # -- session lifecycle (loopback only, enforced by middleware) ----------

    def create(self, destination: str) -> UploadSession:
        dest = Path(destination).expanduser()
        if not dest.is_absolute():
            raise DeviceError(
                "destination_not_absolute",
                "Choose a destination folder with a full path.",
                action="Use Browse, or type a full path like /Users/you/Pictures/PhoneSync.",
                status_code=422,
            )
        lan_ip = self._detect_lan_ip()
        if not lan_ip:
            raise DeviceError(
                "no_lan_address",
                "PhoneSync could not find this computer on a Wi-Fi network.",
                action="Connect this computer to Wi-Fi (the same network as your iPhone), then start the session again.",
                status_code=503,
            )
        try:
            dest.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise DeviceError(
                "destination_unwritable",
                f"PhoneSync cannot write to {dest}.",
                action="Pick a different destination folder.",
                status_code=422,
            ) from exc
        # One active session: creating a new one revokes the old token.
        self._session = UploadSession(
            token=secrets.token_urlsafe(16),  # 128-bit
            short_code=f"{secrets.randbelow(1_000_000):06d}",
            destination=dest,
            lan_ip=lan_ip,
            port=self.port,
            expires_at=datetime.now(timezone.utc) + SESSION_TTL,
        )
        return self._session

    def revoke(self) -> bool:
        existed = self._session is not None
        self._session = None
        return existed

    def status(self) -> dict[str, Any]:
        session = self._session
        if session is None or session.expired:
            return {
                "active": False,
                "received": [self._received_dict(r) for r in session.received] if session else [],
                "received_count": len(session.received) if session else 0,
                "received_bytes": sum(r.size for r in session.received if not r.skipped) if session else 0,
            }
        return {
            "active": True,
            "token": session.token,
            "short_code": session.short_code,
            "url": session.url,
            "lan_ip": session.lan_ip,
            "expires_at": session.expires_at.isoformat(),
            "destination": str(session.destination),
            "computer_name": computer_name(),
            "received": [self._received_dict(r) for r in session.received],
            "received_count": len(session.received),
            "received_bytes": sum(r.size for r in session.received if not r.skipped),
        }

    @staticmethod
    def _received_dict(item: ReceivedFile) -> dict[str, Any]:
        return {
            "name": item.name,
            "size": item.size,
            "at": item.at.isoformat(),
            "skipped": item.skipped,
        }

    # -- phone-facing auth ---------------------------------------------------

    def validate(self, credential: str | None, client_ip: str) -> UploadSession:
        now = time.monotonic()
        locked_until = self._lockouts.get(client_ip, 0)
        if locked_until > now:
            raise DeviceError(
                "upload_rate_limited",
                "Too many wrong codes from this device. Wait a few minutes and try again.",
                action="Scan the QR code on the computer instead of typing a code.",
                status_code=429,
            )
        session = self._session
        ok = False
        if session is not None and credential:
            ok = hmac.compare_digest(credential, session.token) or hmac.compare_digest(
                credential, session.short_code
            )
        if not ok or session is None or session.expired:
            self._record_failure(client_ip, now)
            if session is not None and session.expired and ok:
                raise DeviceError(
                    "upload_session_expired",
                    "This upload session has expired.",
                    action="Start a new Wi-Fi upload session on the computer and scan the new QR code.",
                    status_code=401,
                )
            raise DeviceError(
                "upload_unauthorized",
                "That upload code is not valid.",
                action="Scan the QR code shown on the computer, or check the 6-digit code.",
                status_code=401,
            )
        return session

    def _record_failure(self, client_ip: str, now: float) -> None:
        attempts = [t for t in self._failures.get(client_ip, []) if now - t < FAILURE_WINDOW_SECONDS]
        attempts.append(now)
        self._failures[client_ip] = attempts
        if len(attempts) >= MAX_FAILURES:
            self._lockouts[client_ip] = now + LOCKOUT_SECONDS
            self._failures[client_ip] = []

    # -- receiving files ------------------------------------------------------

    async def store_upload(
        self,
        session: UploadSession,
        upload: Any,  # starlette UploadFile
        last_modified_ms: float | None,
    ) -> ReceivedFile:
        name = sanitize_filename(upload.filename or "upload")
        extension = name.rpartition(".")[2].lower() if "." in name else ""
        if extension not in ALLOWED_EXTENSIONS:
            raise DeviceError(
                "upload_type_not_allowed",
                f"“{name}” is not a photo or video PhoneSync accepts.",
                action="Send HEIC, JPG, PNG, GIF, WebP, DNG, MOV, MP4 or M4V files.",
                status_code=422,
            )
        destination = session.destination
        destination.mkdir(parents=True, exist_ok=True)
        part = destination / f".{name}.{secrets.token_hex(4)}.part"
        size = 0
        try:
            with part.open("wb") as handle:
                while True:
                    chunk = await upload.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > MAX_FILE_BYTES:
                        raise DeviceError(
                            "upload_too_large",
                            f"“{name}” is larger than the 20 GB per-file limit.",
                            action="Send it over the USB cable instead.",
                            status_code=413,
                        )
                    handle.write(chunk)
            async with self._finalize_lock:
                final, skipped = self._resolve_collision(destination, name, size)
                if skipped:
                    part.unlink(missing_ok=True)
                else:
                    os.replace(part, final)
                    if last_modified_ms:
                        stamp = last_modified_ms / 1000.0
                        try:
                            os.utime(final, (stamp, stamp))
                        except OSError:
                            pass
                record = ReceivedFile(
                    name=final.name,
                    size=size,
                    at=datetime.now(timezone.utc),
                    skipped=skipped,
                )
                session.received.append(record)
                return record
        except BaseException:
            part.unlink(missing_ok=True)
            raise

    @staticmethod
    def _resolve_collision(destination: Path, name: str, size: int) -> tuple[Path, bool]:
        candidate = destination / name
        if not candidate.exists():
            return candidate, False
        if candidate.is_file() and candidate.stat().st_size == size:
            return candidate, True  # same name + size: already have it
        stem, dot, ext = name.rpartition(".")
        for index in range(1, 10000):
            renamed = destination / (f"{stem} ({index}){dot}{ext}" if dot else f"{name} ({index})")
            if not renamed.exists():
                return renamed, False
            if renamed.is_file() and renamed.stat().st_size == size:
                return renamed, True
        raise DeviceError(
            "upload_name_conflict",
            f"Too many files named like “{name}” in the destination.",
            action="Pick a different destination folder.",
            status_code=409,
        )
