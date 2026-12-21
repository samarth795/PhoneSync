"""Wi-Fi upload sessions (Stage D).

Security model: the server binds the LAN so an iPhone on the same Wi-Fi can
reach the upload page, but a middleware (see app.py) restricts non-loopback
clients to /upload + /api/upload/* only, and those endpoints require a
one-session token (128-bit, in the QR URL) or a 6-digit short code for manual
entry. Sessions expire after 30 minutes (each successful upload extends the
expiry to now + 30 minutes, capped at 4 hours from creation); creating a new
one revokes the old; wrong-token attempts are rate-limited per IP. The
library/save/delete APIs are never reachable from the network.

Receive options (chosen when the session is created): format
original|jpg|both, size original|large|medium (JPG max dimension),
structure flat|year_month, naming keep|datetime. UUID filenames (what iOS
Safari sends) are always renamed to IMG_YYYYMMDD_HHMMSS, whatever the
naming option says.
"""

from __future__ import annotations

from collections import deque
import asyncio
import hashlib
from backend.journal import publish
import hmac
import io
import logging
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

from backend.disk_space import check_free_space
from backend.errors import DeviceError
from backend.filename_template import render_stem, validate_filename_template
from backend.import_index import WIFI_DEVICE_ID, ImportIndex, sha256_file, wifi_item_key
from backend.share_service import ShareStore
from backend.models import (
    SaveFormat,
    SaveStructure,
    UploadNaming,
    UploadOptions,
    UploadSize,
)

logger = logging.getLogger("phonesync.upload")

SESSION_TTL = timedelta(minutes=30)
SESSION_MAX_LIFETIME = timedelta(hours=4)
MAX_FILE_BYTES = 20 * 1024**3  # 20 GB per file
ALLOWED_EXTENSIONS = {
    "heic",
    "heif",
    "jpg",
    "jpeg",
    "png",
    "gif",
    "webp",
    "dng",
    "mov",
    "mp4",
    "m4v",
}
VIDEO_EXTENSIONS = {"mov", "mp4", "m4v"}
JPEG_EXTENSIONS = {"jpg", "jpeg"}
SIZE_MAX_DIMENSION: dict[UploadSize, int | None] = {
    UploadSize.ORIGINAL: None,
    UploadSize.LARGE: 2048,
    UploadSize.MEDIUM: 1024,
}
MAX_FAILURES = 10
FAILURE_WINDOW_SECONDS = 300
LOCKOUT_SECONDS = 300

# iOS Safari uploads arrive named like a bare UUID. Never keep those.
_UUID_STEM = re.compile(
    r"^(?:[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[0-9a-fA-F]{32})$"
)


def is_uuid_stem(stem: str) -> bool:
    return bool(_UUID_STEM.match(stem))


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


# -- photo date ---------------------------------------------------------------
# Priority: EXIF DateTimeOriginal (the real capture time) -> the browser's
# lastModified -> now. Drives naming, year_month folders and preserved mtime.


def _parse_exif_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip().rstrip("\x00").strip()
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            parsed = datetime.strptime(text, fmt)
        except ValueError:
            continue
        if 1990 <= parsed.year <= 2100:
            return parsed.astimezone()  # EXIF is naive local time
    return None


def _exif_photo_date(path: Path) -> datetime | None:
    try:
        from PIL import Image

        try:
            from pillow_heif import register_heif_opener

            register_heif_opener()
        except Exception:
            pass
        with Image.open(path) as image:
            exif = image.getexif()
            if not exif:
                return None
            for tag in (36867, 36868, 306):  # DateTimeOriginal, CreateDate, DateTime
                found = _parse_exif_datetime(exif.get(tag))
                if found is not None:
                    return found
            try:
                ifd = exif.get_ifd(0x8769)  # Exif IFD
            except Exception:
                ifd = {}
            for tag in (36867, 36868):
                found = _parse_exif_datetime(ifd.get(tag))
                if found is not None:
                    return found
    except Exception:
        return None
    return None


def photo_date(
    part: Path, extension: str, last_modified_ms: float | None
) -> tuple[datetime, bool]:
    """(local photo date, True if it came from EXIF/lastModified, not now)."""
    if extension not in VIDEO_EXTENSIONS:
        exif_date = _exif_photo_date(part)
        if exif_date is not None:
            return exif_date, True
    if last_modified_ms:
        stamp = last_modified_ms / 1000.0
        if 0 < stamp < 4102444800:  # before 2100
            return datetime.fromtimestamp(stamp, tz=timezone.utc).astimezone(), True
    return datetime.now().astimezone(), False


# -- JPG conversion -------------------------------------------------------------


def _convert_to_jpeg(data: bytes, max_dimension: int | None) -> bytes:
    """Still -> JPG: EXIF orientation baked in, optional downscale, quality 92."""
    from PIL import Image, ImageOps

    try:
        from pillow_heif import register_heif_opener

        register_heif_opener()
    except Exception:
        pass

    with Image.open(io.BytesIO(data)) as image:
        try:
            image.seek(0)  # animated GIF/WebP: first frame
        except Exception:
            pass
        exif = None
        try:
            raw_exif = image.getexif()
            if raw_exif:
                raw_exif[274] = 1  # orientation is baked in below
                exif = raw_exif.tobytes()
        except Exception:
            exif = None
        image = ImageOps.exif_transpose(image)
        if max_dimension and max(image.size) > max_dimension:
            image.thumbnail((max_dimension, max_dimension), Image.LANCZOS)
        if image.mode in ("RGBA", "LA") or (
            image.mode == "P" and "transparency" in image.info
        ):
            rgba = image.convert("RGBA")
            background = Image.new("RGB", rgba.size, (255, 255, 255))
            background.paste(rgba, mask=rgba.split()[3])
            image = background
        elif image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        out = io.BytesIO()
        kwargs: dict[str, Any] = {"format": "JPEG", "quality": 92, "optimize": True}
        if exif:
            kwargs["exif"] = exif
        image.save(out, **kwargs)
        return out.getvalue()


@dataclass
class ReceivedFile:
    name: str
    size: int
    at: datetime
    skipped: bool = False
    relative_path: str | None = None


@dataclass
class UploadSession:
    token: str
    short_code: str
    destination: Path
    lan_ip: str
    port: int
    expires_at: datetime
    options: UploadOptions = field(default_factory=UploadOptions)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    warning: str | None = None
    free_bytes: int | None = None
    received: list[ReceivedFile] = field(default_factory=list)
    # Accepted uploads so far; filename_template {index} is this + 1.
    received_uploads: int = 0
    last_seen: float | None = None
    tickets: dict = field(default_factory=dict)
    receiving: set = field(default_factory=set)
    recovering: bool = False

    @property
    def url(self) -> str:
        return f"http://{self.lan_ip}:{self.port}/upload?token={self.token}"

    @property
    def expired(self) -> bool:
        return datetime.now(timezone.utc) >= self.expires_at

    def extend(self) -> None:
        """Successful upload: expiry = now + 30 min, capped at created + 4 h."""
        cap = self.created_at + SESSION_MAX_LIFETIME
        self.expires_at = min(datetime.now(timezone.utc) + SESSION_TTL, cap)


@dataclass
class _PlannedOutput:
    """One file an upload produces (original and/or converted JPG)."""

    name: str
    converted: bool = False  # write converted bytes instead of the upload


class UploadManager:
    def __init__(
        self,
        port: int,
        lan_ip_detector: Callable[[], str | None] = detect_lan_ip,
        import_index: ImportIndex | None = None,
    ) -> None:
        self.port = port
        self._detect_lan_ip = lan_ip_detector
        self.import_index = import_index or ImportIndex()
        # Desktop<->phone share + clipboard, scoped to the live session.
        self.share = ShareStore()
        self._session: UploadSession | None = None
        self._failures: dict[str, list[float]] = {}
        # Recognize recently retired credentials without retaining usable tokens.
        self._retired = deque(maxlen=128)
        self._retirement_key = secrets.token_bytes(32)
        self._code_gates: dict[str, asyncio.Lock] = {}
        self._lockouts: dict[str, float] = {}
        self._finalize_lock = asyncio.Lock()

    # -- session lifecycle (loopback only, enforced by middleware) ----------

    def create(
        self, destination: str, options: UploadOptions | None = None
    ) -> UploadSession:
        try:
            validate_filename_template((options or UploadOptions()).filename_template)
        except ValueError as exc:
            raise DeviceError(
                "invalid_filename_template",
                str(exc),
                action="Use {original}, {date}, {time} and/or {index}.",
                status_code=422,
            ) from exc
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
        # Warn below 500 MB free; hard-block (507) below 50 MB.
        warning, free_bytes = check_free_space(dest)
        try:
            dest.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise DeviceError(
                "destination_unwritable",
                f"PhoneSync cannot write to {dest}.",
                action="Pick a different destination folder.",
                status_code=422,
            ) from exc
        now = datetime.now(timezone.utc)
        # One active session: creating a new one revokes the old token
        # and clears anything shared under it.
        self.share.clear()
        self._retire()
        self._failures.clear()
        self._lockouts.clear()
        self._code_gates.clear()
        self._session = UploadSession(
            token=secrets.token_urlsafe(16),  # 128-bit
            short_code=f"{secrets.randbelow(1_000_000):06d}",
            destination=dest,
            lan_ip=lan_ip,
            port=self.port,
            expires_at=now + SESSION_TTL,
            options=options or UploadOptions(),
            created_at=now,
            warning=warning,
            free_bytes=free_bytes,
        )
        logger.info("Wi-Fi upload session started")
        return self._session

    def _fingerprint(self, credential: str) -> bytes:
        return hmac.digest(self._retirement_key, credential.encode(), "sha256")

    def _retire(self) -> None:
        if self._session:
            for value in (self._session.short_code, self._session.token):
                self._retired.append(self._fingerprint(value))

    def revoke(self) -> bool:
        self._retire()
        existed = self._session is not None
        self._session = None
        self.share.clear()
        if existed:
            logger.info("Wi-Fi upload session revoked; shared files/text cleared.")
        return existed

    def _clear_share_if_expired(self) -> None:
        if self._session is not None and self._session.expired:
            self.share.clear()

    def active_session(self) -> UploadSession | None:
        """Live session for desktop share endpoints, or None.

        An expired session clears shared files/text on first sight.
        """
        self._clear_share_if_expired()
        if self._session is None or self._session.expired:
            return None
        return self._session

    def require_active_session(self) -> UploadSession:
        session = self.active_session()
        if session is None:
            raise DeviceError(
                "share_no_session",
                "Start a Wi-Fi upload session first, then share files or text.",
                action="Open the Wi-Fi Upload tab and start a session.",
                status_code=409,
            )
        return session

    def status(self) -> dict[str, Any]:
        self._clear_share_if_expired()
        session = self._session
        if session is None or session.expired:
            return {
                "active": False,
                "received": [self._received_dict(r) for r in session.received]
                if session
                else [],
                "received_count": len(session.received) if session else 0,
                "received_bytes": sum(r.size for r in session.received if not r.skipped)
                if session
                else 0,
                "options": (session.options if session else UploadOptions()).model_dump(
                    mode="json"
                ),
                "warning": session.warning if session else None,
                "free_bytes": session.free_bytes if session else None,
            }
        return {
            "active": True,
            "phone_active": session.last_seen is not None
            and time.monotonic() - session.last_seen < 15,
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
            "options": session.options.model_dump(mode="json"),
            "warning": session.warning,
            "free_bytes": session.free_bytes,
        }

    @staticmethod
    def _received_dict(item: ReceivedFile) -> dict[str, Any]:
        return {
            "name": item.name,
            "size": item.size,
            "at": item.at.isoformat(),
            "skipped": item.skipped,
            "relative_path": item.relative_path or item.name,
        }

    # -- phone-facing auth ---------------------------------------------------

    async def pace_code(self, credential: str | None, client_ip: str) -> None:
        """Serialize six-digit checks during cooldown, before testing validity.

        A correct code must still work, so 429 responses alone would not
        constrain the rate at which codes could be tested.
        """
        if not credential or len(credential) != 6 or not credential.isdecimal():
            return
        if self._lockouts.get(client_ip, 0) > time.monotonic():
            gate = self._code_gates.setdefault(client_ip, asyncio.Lock())
            async with gate:
                if self._lockouts.get(client_ip, 0) > time.monotonic():
                    await asyncio.sleep(1)

    def validate(self, credential: str | None, client_ip: str) -> UploadSession:
        now = time.monotonic()
        self._clear_share_if_expired()
        session = self._session
        ok = False
        if session is not None and credential and credential.isascii():
            ok = hmac.compare_digest(credential, session.token) or hmac.compare_digest(
                credential, session.short_code
            )
        if not ok or session is None or session.expired:
            if (
                session
                and not session.expired
                and credential
                and self._fingerprint(credential) not in self._retired
            ):
                if self._lockouts.get(client_ip, 0) > now:
                    raise DeviceError(
                        "upload_rate_limited",
                        "Too many incorrect codes.",
                        action="Check the current code or scan the QR code.",
                        status_code=429,
                    )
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
        session.last_seen = now
        self._failures.pop(client_ip, None)
        self._lockouts.pop(client_ip, None)
        return session

    def _record_failure(self, client_ip: str, now: float) -> None:
        attempts = [
            t
            for t in self._failures.get(client_ip, [])
            if now - t < FAILURE_WINDOW_SECONDS
        ]
        attempts.append(now)
        self._failures[client_ip] = attempts
        if len(attempts) >= MAX_FAILURES:
            self._lockouts[client_ip] = now + LOCKOUT_SECONDS
            self._failures[client_ip] = []

    # -- receiving files ------------------------------------------------------

    @staticmethod
    def _plan_outputs(
        name: str,
        extension: str,
        options: UploadOptions,
        taken_on: datetime,
        index: int = 1,
    ) -> tuple[list[_PlannedOutput], bool]:
        """Outputs for one upload + whether the stem was generated.

        Generated stems (naming=datetime, or a UUID stem under naming=keep)
        de-duplicate with _1/_2; kept names keep the "name (1)" collision
        style. Videos are always stored as the original file.
        """
        stem, dot, ext = name.rpartition(".")
        generated = options.naming == UploadNaming.DATETIME or is_uuid_stem(stem)
        if generated:
            stem = taken_on.strftime("IMG_%Y%m%d_%H%M%S")
        # Filename template renders the stem naming decided on:
        # {original} is the kept name, or the generated IMG_... stem.
        stem = render_stem(options.filename_template, stem, when=taken_on, index=index)
        original_name = f"{stem}{dot}{ext}" if dot else stem

        if extension in VIDEO_EXTENSIONS or options.format == SaveFormat.ORIGINAL:
            return [_PlannedOutput(original_name)], generated

        is_jpeg = extension in JPEG_EXTENSIONS
        if is_jpeg and options.size == UploadSize.ORIGINAL:
            # Already a full-size JPEG: converting would only lose quality,
            # for format=jpg and format=both alike.
            return [_PlannedOutput(original_name)], generated

        if options.format == SaveFormat.JPG:
            # A resized JPEG keeps its own name; other stills become .JPG.
            jpg_name = original_name if is_jpeg else f"{stem}.JPG"
            return [_PlannedOutput(jpg_name, converted=True)], generated

        # format=both: original plus a JPG. A resized copy of a JPEG would
        # clash with the original's name, so it carries the size suffix.
        jpg_name = f"{stem}_{options.size.value}.JPG" if is_jpeg else f"{stem}.JPG"
        return [
            _PlannedOutput(original_name),
            _PlannedOutput(jpg_name, converted=True),
        ], generated

    async def store_upload(
        self,
        session: UploadSession,
        upload: Any,  # starlette UploadFile
        last_modified_ms: float | None,
        ordinal: int | None = None,
    ) -> list[ReceivedFile]:
        """Store one uploaded file; returns one record per produced file."""
        name = sanitize_filename(upload.filename or "upload")
        extension = name.rpartition(".")[2].lower() if "." in name else ""
        if extension not in ALLOWED_EXTENSIONS:
            raise DeviceError(
                "upload_type_not_allowed",
                f"“{name}” is not a photo or video PhoneSync accepts.",
                action="Send HEIC, JPG, PNG, GIF, WebP, DNG, MOV, MP4 or M4V files.",
                status_code=422,
            )
        options = session.options
        destination = session.destination
        destination.mkdir(parents=True, exist_ok=True)
        part = destination / f".{name}.{secrets.token_hex(4)}.part"
        size = 0
        hasher = hashlib.sha256()  # hash while streaming; verified on save
        try:
            with part.open("wb") as handle:
                while True:
                    chunk = await upload.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    hasher.update(chunk)
                    if size > MAX_FILE_BYTES:
                        raise DeviceError(
                            "upload_too_large",
                            f"“{name}” is larger than the 20 GB per-file limit.",
                            action="Send it over the USB cable instead.",
                            status_code=413,
                        )
                    handle.write(chunk)

            uploaded_sha256 = hasher.hexdigest()
            taken_on, dated = await asyncio.to_thread(
                photo_date, part, extension, last_modified_ms
            )
            if ordinal is None:
                session.received_uploads += 1
            outputs, generated = self._plan_outputs(
                name,
                extension,
                options,
                taken_on,
                index=ordinal or session.received_uploads,
            )

            converted: bytes | None = None
            if any(output.converted for output in outputs):
                try:
                    if size > 96 * 1024**2:
                        raise ValueError("Use original for large stills")
                    converted = await asyncio.to_thread(
                        _convert_to_jpeg,
                        await asyncio.to_thread(part.read_bytes),
                        SIZE_MAX_DIMENSION[options.size],
                    )
                except Exception:
                    # Never lose a photo to a conversion failure (e.g. a DNG
                    # Pillow cannot decode): keep the original instead.
                    converted = None
                    stem = outputs[0].name.rpartition(".")[0]
                    ext = name.rpartition(".")[2]
                    outputs = [_PlannedOutput(f"{stem}.{ext}")]

            if options.structure == SaveStructure.YEAR_MONTH:
                folder = destination / f"{taken_on.year:04d}" / f"{taken_on.month:02d}"
            else:
                folder = destination

            async with self._finalize_lock:
                if self.active_session() is not session:
                    raise DeviceError(
                        "expired", "Session ended before completion.", status_code=401
                    )
                folder.mkdir(parents=True, exist_ok=True)
                records: list[ReceivedFile] = []
                part_consumed = False
                for output in outputs:
                    data = converted if output.converted else None
                    output_size = len(data) if data is not None else size
                    expected = (
                        hashlib.sha256(data).hexdigest()
                        if data is not None
                        else uploaded_sha256
                    )
                    final, skipped = await asyncio.to_thread(
                        self._resolve_collision,
                        folder,
                        output.name,
                        output_size,
                        expected,
                        underscore=generated,
                    )
                    if not skipped:
                        stage = (
                            part
                            if data is None
                            else folder / f".phonesync-{secrets.token_hex(12)}.part"
                        )
                        try:
                            if data is not None:
                                await asyncio.to_thread(stage.write_bytes, data)
                            if await asyncio.to_thread(sha256_file, stage) != expected:
                                raise DeviceError(
                                    "upload_checksum_failed",
                                    "Received data failed verification.",
                                    status_code=500,
                                )
                            if self.active_session() is not session:
                                raise DeviceError(
                                    "expired", "Session expired.", status_code=401
                                )
                            publish(stage, final)
                            if data is None:
                                part_consumed = True
                        finally:
                            if data is not None:
                                stage.unlink(missing_ok=True)
                        if dated:
                            stamp = taken_on.timestamp()
                            try:
                                os.utime(final, (stamp, stamp))
                            except OSError:
                                pass
                    if not output.converted:
                        # Stage or matching destination was already hashed.
                        # Publication does not copy or mutate the verified bytes.
                        self.import_index.record(
                            device_id=WIFI_DEVICE_ID,
                            item_key=wifi_item_key(name, size),
                            name=final.name,
                            size=output_size,
                            sha256=expected,
                            destination=str(final),
                            source="wifi",
                        )
                    record = ReceivedFile(
                        name=final.name,
                        size=output_size,
                        at=datetime.now(timezone.utc),
                        skipped=skipped,
                        relative_path=final.relative_to(destination).as_posix(),
                    )
                    session.received.append(record)
                    records.append(record)
                if not part_consumed:
                    part.unlink(missing_ok=True)
                session.extend()
                logger.info(
                    "Wi-Fi received %d file(s), %d bytes",
                    len(records),
                    size,
                )
                return records
        except BaseException:
            part.unlink(missing_ok=True)
            raise

    @staticmethod
    def _resolve_collision(
        destination: Path,
        name: str,
        size: int,
        digest: str,
        *,
        underscore: bool = False,
    ) -> tuple[Path, bool]:
        candidate = destination / name
        if not candidate.exists():
            return candidate, False
        if (
            candidate.is_file()
            and candidate.stat().st_size == size
            and sha256_file(candidate) == digest
        ):
            return candidate, True
        stem, dot, ext = name.rpartition(".")
        for index in range(1, 10000):
            if underscore:
                renamed_name = f"{stem}_{index}{dot}{ext}" if dot else f"{name}_{index}"
            else:
                renamed_name = (
                    f"{stem} ({index}){dot}{ext}" if dot else f"{name} ({index})"
                )
            renamed = destination / renamed_name
            if not renamed.exists():
                return renamed, False
            if (
                renamed.is_file()
                and renamed.stat().st_size == size
                and sha256_file(renamed) == digest
            ):
                return renamed, True
        raise DeviceError(
            "upload_name_conflict",
            f"Too many files named like “{name}” in the destination.",
            action="Pick a different destination folder.",
            status_code=409,
        )
