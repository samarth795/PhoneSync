from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
from backend.transfers import routes, Incoming, prepare
import re
from pydantic import BaseModel, Field
from backend.analysis import inspect_thumbnail
from backend import direct_share
from pathlib import Path
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from backend.config import Settings
from backend.diagnostics import APP_VERSION, diagnostics_payload, install_log_capture
from backend.disk_space import free_bytes_for
from backend.import_index import ImportIndex
from backend.devices.android import AndroidProvider
from backend.devices.ios import IOSProvider
from backend.devices.mock import MockIOSProvider
from backend.devices.registry import DeviceRegistry
from backend.errors import DeviceError
from backend.folder_picker import pick_folder
from backend.models import (
    AppSettings,
    DeviceInfo,
    Health,
    MediaItem,
    MediaKind,
    MediaPage,
    PairResult,
    PhotoInfo,
    SettingsUpdate,
    SaveJobProgress,
    SaveRequest,
    ShareTextRequest,
    UploadSessionInfo,
    UploadSessionRequest,
    UploadSessionStatus,
)
from backend.save_service import SaveJobManager
from backend.settings_store import SettingsStore
from backend.photo_info import photo_info
from backend.upload_service import UploadManager, computer_name

settings = Settings.from_env()
install_log_capture()
logger = logging.getLogger("phonesync.app")


def build_registry() -> DeviceRegistry:
    providers = [MockIOSProvider()] if settings.mock_mode else [IOSProvider()]
    providers.append(AndroidProvider())
    return DeviceRegistry(providers)


upload_slots = asyncio.Semaphore(2)
registry = build_registry()
settings_store = SettingsStore()
# One dedupe index shared by cable saves and Wi-Fi receives.
import_index = ImportIndex()
save_manager = SaveJobManager(registry, settings_store, import_index)
upload_manager = UploadManager(port=settings.port, import_index=import_index)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    logger.info("PhoneSync %s started (mock_mode=%s).", APP_VERSION, settings.mock_mode)
    desktop.enabled = settings_store.load()["auto_shutdown"]
    yield


app = FastAPI(
    title="PhoneSync",
    version=APP_VERSION,
    description="Local-first iPhone photo browser. Stage D: Wi-Fi QR upload.",
    lifespan=lifespan,
)

# Stage A is loopback-only. The React dev server (Stage B) runs on localhost.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8765",
        "http://127.0.0.1:8765",
    ],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


# --- LAN guard (Stage D) ---------------------------------------------------
# The server binds 0.0.0.0 so an iPhone on the same Wi-Fi can reach the
# upload page. Loopback clients get the full app; everyone else may ONLY
# reach the upload page and /api/upload/* (token-checked per endpoint).
# The library/save/delete/settings APIs are never exposed to the network.
_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}
_LAN_ALLOWED_PREFIXES = ("/assets/", "/api/upload/")
_LAN_ALLOWED_EXACT = {"/upload", "/favicon.ico", "/favicon.png"}


def _is_loopback(host: str | None) -> bool:
    if host in _LOOPBACK_HOSTS:
        return True
    # TestClient's synthetic host: trusted only in mock mode, never real mode.
    return settings.mock_mode and host == "testclient"


@app.middleware("http")
async def lan_guard(request: Request, call_next):
    client_host = request.client.host if request.client else None
    if (
        _is_loopback(client_host)
        and request.url.path.startswith("/api/")
        and not request.url.path.startswith("/api/upload/")
    ):
        origin = request.headers.get("origin")
        if not _is_loopback(request.url.hostname) and not (
            settings.mock_mode and request.url.hostname == "testserver"
        ):
            return Response(status_code=403)
        if (
            origin
            and origin != f"{request.url.scheme}://{request.headers.get('host')}"
            and origin not in {"http://localhost:5173", "http://127.0.0.1:5173"}
        ):
            return Response(status_code=403)
    if not _is_loopback(client_host):
        path = request.url.path
        if path not in _LAN_ALLOWED_EXACT and not path.startswith(
            _LAN_ALLOWED_PREFIXES
        ):
            return JSONResponse(
                status_code=403,
                content={
                    "error": {
                        "code": "lan_forbidden",
                        "message": "PhoneSync's library is only available on the computer itself.",
                        "action": "To send photos, scan the Wi-Fi upload QR code shown on the computer.",
                    }
                },
            )
    if request.url.path.startswith("/api/upload/"):
        await upload_manager.pace_code(
            _upload_credential(request, request.query_params.get("token")),
            client_host or "unknown",
        )
    if (
        request.url.path in {"/api/upload/files", "/api/share/files"}
        and request.method == "POST"
    ):
        if request.url.path == "/api/upload/files":
            # Reject invalid credentials before multipart parsing spools to disk.
            # The route checks again after parsing in case the session expired.
            try:
                upload_manager.validate(
                    _upload_credential(request, request.query_params.get("token")),
                    client_host or "unknown",
                )
            except DeviceError as exc:
                return await device_error_handler(request, exc)
        desktop.busy += 1
        try:
            async with upload_slots:
                return await call_next(request)
        finally:
            desktop.busy -= 1
    return await call_next(request)


@app.exception_handler(DeviceError)
async def device_error_handler(_: Request, exc: DeviceError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"error": exc.payload()})


FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


@app.get("/", include_in_schema=False)
async def root():
    index = FRONTEND_DIST / "index.html"
    if index.is_file():
        return FileResponse(index)
    return {
        "app": "PhoneSync",
        "stage": "D — Wi-Fi QR upload",
        "mock_mode": settings.mock_mode,
        "next": "Frontend build not found. Run the one-command launcher, which builds it.",
        "links": {
            "health": "/api/health",
            "devices": "/api/devices",
            "device_events": "/api/devices/events",
            "api_docs": "/docs",
        },
    }


@app.get("/upload", include_in_schema=False)
async def upload_page():
    """Phone-facing upload page (same built React app, routed by pathname)."""
    index = FRONTEND_DIST / "index.html"
    if index.is_file():
        return FileResponse(index)
    return JSONResponse(
        status_code=503,
        content={
            "error": {"code": "ui_not_built", "message": "Frontend build not found."}
        },
    )


@app.get("/favicon.png", include_in_schema=False)
async def favicon():
    icon = FRONTEND_DIST / "favicon.png"
    if icon.is_file():
        return FileResponse(icon, media_type="image/png")
    return Response(status_code=404)


@app.get("/api/health", response_model=Health)
async def health() -> Health:
    return Health(mock_mode=settings.mock_mode)


@app.get("/api/devices", response_model=list[DeviceInfo])
async def list_devices() -> list[DeviceInfo]:
    return await registry.list_devices()


@app.post("/api/devices/{device_id}/pair", response_model=PairResult)
async def pair_device(device_id: str) -> PairResult:
    """Start pairing. On first use the iPhone shows Trust / Don't Trust."""
    return PairResult(device=await registry.pair(device_id))


@app.get("/api/devices/{device_id}/photos", response_model=MediaPage)
async def list_photos(
    device_id: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=20000),
    kind: MediaKind | None = None,
    refresh: bool = False,
) -> MediaPage:
    return await registry.media_page(
        device_id,
        offset=offset,
        limit=limit,
        kind=kind,
        refresh=refresh,
    )


@app.get("/api/devices/{device_id}/photos/{item_id}/thumbnail")
async def photo_thumbnail(
    device_id: str, item_id: str, size: int = Query(default=400, ge=64, le=800)
) -> Response:
    item = await registry.get_item(device_id, item_id)
    data = await registry.media.thumbnail(device_id, item, size)
    return Response(
        content=data,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/devices/{device_id}/photos/{item_id}/preview")
async def photo_preview(device_id: str, item_id: str, request: Request):
    item = await registry.get_item(device_id, item_id)
    if item.kind == MediaKind.VIDEO:
        return await _video_response(device_id, item, request)
    data = await registry.media.preview(device_id, item)
    return Response(
        content=data,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store"},
    )


async def _video_response(
    device_id: str, item: MediaItem, request: Request
) -> StreamingResponse:
    """Stream a video from the phone with HTTP Range support for seeking."""
    total = item.size_bytes
    range_header = request.headers.get("range", "")
    start, end = 0, total - 1
    status = 200
    if range_header and not re.fullmatch(
        r"bytes=(?:[0-9]{1,20}-[0-9]{0,20}|-[0-9]{1,20})", range_header
    ):
        return Response(status_code=416, headers={"Content-Range": f"bytes */{total}"})
    if range_header.startswith("bytes="):
        spec = range_header.removeprefix("bytes=").split(",", 1)[0]
        start_s, _, end_s = spec.partition("-")
        if start_s:
            start = int(start_s)
            end = int(end_s) if end_s else total - 1
        elif end_s:  # suffix range: last N bytes
            start = max(total - int(end_s), 0)
        end = min(end, total - 1)
        if start > end:
            return Response(
                status_code=416, headers={"Content-Range": f"bytes */{total}"}
            )
        status = 206
    length = end - start + 1
    provider = registry.provider_for(device_id)
    media_type = mimetypes.guess_type(item.name)[0] or "video/quicktime"
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(length),
        "Cache-Control": "no-store",
    }
    if status == 206:
        headers["Content-Range"] = f"bytes {start}-{end}/{total}"
    return StreamingResponse(
        provider.stream_file(device_id, item.path, start, length),
        status_code=status,
        media_type=media_type,
        headers=headers,
    )


@app.get("/api/settings", response_model=AppSettings)
async def get_settings() -> AppSettings:
    return AppSettings(**settings_store.load())


@app.post("/api/settings", response_model=AppSettings)
async def update_settings(payload: SettingsUpdate) -> AppSettings:
    values = payload.model_dump(exclude_none=True)
    if "theme" in values and values["theme"] not in {"auto", "light", "dark"}:
        values.pop("theme")
    if "thumbnail_size" in values:
        values["thumbnail_size"] = max(96, min(280, int(values["thumbnail_size"])))
    saved = AppSettings(**settings_store.save(values))
    desktop.enabled = saved.auto_shutdown
    if "auto_shutdown" in values and saved.auto_shutdown != payload.auto_shutdown:
        raise DeviceError(
            "settings_failed",
            "Could not save the shutdown preference.",
            action="Check settings folder permissions.",
            status_code=500,
        )
    return saved


@app.get("/api/devices/{device_id}/photos/{item_id}/info", response_model=PhotoInfo)
async def photo_info_endpoint(device_id: str, item_id: str) -> PhotoInfo:
    item = await registry.get_item(device_id, item_id)
    return await photo_info(registry, device_id, item)


@app.post("/api/pick-folder")
async def pick_folder_endpoint() -> dict[str, object]:
    path = await pick_folder()
    return {"path": path, "cancelled": path is None}


@app.post("/api/open-folder")
async def open_folder(payload: dict) -> dict[str, object]:
    """Open a folder in Finder/Explorer (used after a save completes)."""
    import subprocess
    import sys
    import os

    raw = str(payload.get("path") or "").strip()
    try:
        folder = Path(os.path.normpath(os.path.expanduser(raw)))
        if not raw or not folder.is_absolute() or "\x00" in raw:
            raise DeviceError(
                "invalid_folder",
                "Choose an absolute folder path.",
                action="Use Change folder.",
                status_code=422,
            )
        await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=True)
        if sys.platform == "win32":
            await asyncio.to_thread(os.startfile, str(folder), "explore")
        else:
            opener = "open" if sys.platform == "darwin" else "xdg-open"
            await asyncio.to_thread(
                subprocess.run,
                [opener, str(folder)],
                check=True,
                timeout=15,
                capture_output=True,
            )
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise DeviceError(
            "open_folder_failed",
            "PhoneSync could not create or open this folder.",
            action="Check the path and permissions, or choose another folder.",
            status_code=500,
        ) from exc
    return {"opened": str(folder)}


@app.post("/api/devices/{device_id}/save", response_model=SaveJobProgress)
async def start_save(device_id: str, request: SaveRequest) -> SaveJobProgress:
    return await save_manager.start(device_id, request)


@app.get("/api/save-jobs/{job_id}", response_model=SaveJobProgress)
async def save_job_progress(job_id: str) -> SaveJobProgress:
    return save_manager.get(job_id)


@app.post("/api/save-jobs/{job_id}/cancel", response_model=SaveJobProgress)
async def cancel_save_job(job_id: str) -> SaveJobProgress:
    return save_manager.cancel(job_id)


# --- Wi-Fi upload (Stage D) -------------------------------------------------
# Session management is loopback-only (LAN guard blocks it from the network).
# Phone endpoints live under /api/upload/* and require the session token.


@app.post("/api/upload-session", response_model=UploadSessionStatus)
async def create_upload_session(payload: UploadSessionRequest) -> UploadSessionStatus:
    destination = payload.destination or settings_store.load()["destination"]
    upload_manager.create(destination, payload.options)
    # Remember the folder for next time, like the save dialog does.
    settings_store.save({"destination": destination})
    return UploadSessionStatus(**upload_manager.status())


@app.get("/api/upload-session", response_model=UploadSessionStatus)
async def upload_session_status() -> UploadSessionStatus:
    return UploadSessionStatus(**upload_manager.status())


@app.delete("/api/upload-session")
async def revoke_upload_session() -> dict[str, object]:
    return {"revoked": upload_manager.revoke()}


def _upload_credential(request: Request, token: str | None) -> str | None:
    return request.headers.get("x-upload-token") or token


@app.get("/api/upload/session-info", response_model=UploadSessionInfo)
async def upload_session_info(
    request: Request, token: str | None = None
) -> UploadSessionInfo:
    session = upload_manager.validate(
        _upload_credential(request, token),
        request.client.host if request.client else "unknown",
    )
    return UploadSessionInfo(
        remaining=[t[2] for t in session.tickets.values()]
        if session.recovering
        else [],
        computer_name=computer_name(),
        destination_name=session.destination.name or str(session.destination),
        expires_at=session.expires_at,
        options=session.options,
    )


@app.post("/api/upload/files")
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    last_modified: float | None = Form(default=None),
    ticket: str | None = Form(default=None),
    token: str | None = None,
) -> dict[str, object]:
    session = upload_manager.validate(
        _upload_credential(request, token),
        request.client.host if request.client else "unknown",
    )
    from backend.upload_service import sanitize_filename

    journal = save_manager.journal
    if not ticket:
        if session.recovering or not file.size or file.size > 20 * 1024**3:
            raise DeviceError(
                "bad_upload", "Select an unfinished, non-empty file.", status_code=422
            )
        ticket = prepare(
            journal,
            session,
            [
                Incoming(
                    name=file.filename or "upload",
                    size=file.size,
                    modified=last_modified,
                )
            ],
        )[0]
    entry = session.tickets.get(ticket)
    if (
        not entry
        or ticket in session.receiving
        or entry[2:4] != (sanitize_filename(file.filename or "upload"), file.size)
    ):
        raise DeviceError(
            "bad_ticket", "This file does not match the pending transfer."
        )
    key, position, _, _, stamp, ordinal = entry
    session.receiving.add(ticket)
    try:
        records = await upload_manager.store_upload(session, file, stamp, ordinal)
        journal.mark(
            key, position, "skipped" if all(r.skipped for r in records) else "saved"
        )
        session.tickets.pop(ticket, None)
        if not session.tickets:
            session.recovering = False
    except BaseException as exc:
        journal.mark(key, position, "failed")
        if isinstance(exc, OSError):
            raise DeviceError(
                "write_failed",
                "Check disk space and folder permissions on the computer.",
                status_code=507,
            ) from exc
        raise
    finally:
        session.receiving.discard(ticket)
    first = records[0]
    return {
        # Backward-compatible summary of the first produced file; `files`
        # lists every produced file (format=both produces two).
        "name": first.name,
        "size": first.size,
        "skipped": all(record.skipped for record in records),
        "relative_path": first.relative_path,
        "files": [
            {
                "name": record.name,
                "size": record.size,
                "skipped": record.skipped,
                "relative_path": record.relative_path,
            }
            for record in records
        ],
        "received_count": len(session.received),
        # Each successful upload extends the session (now + 30 min, 4 h cap).
        "expires_at": session.expires_at.isoformat(),
    }


# --- Dedupe index + diagnostics (loopback only via LAN guard) --------------


@app.get("/api/import-index")
async def get_import_index(device_id: str | None = None) -> dict[str, object]:
    """Item keys already imported (verified) for a device.

    Cable keys are media item ids (plus "<id>:companion" for Live Photo
    MOVs); Wi-Fi receives are under device_id="wifi". Omitting device_id
    returns every key, de-duplicated.
    """
    keys = import_index.imported_keys(device_id)
    return {"device_id": device_id, "imported_keys": keys, "count": len(keys)}


@app.get("/api/diagnostics")
async def get_diagnostics() -> dict[str, object]:
    """Copy-paste support bundle: versions, devices, counts, log tail."""
    device_error = None
    try:
        devices = [d.model_dump(mode="json") for d in await registry.list_devices()]
    except DeviceError as exc:
        devices = []
        device_error = exc.payload()
    destination = settings_store.load()["destination"]
    return diagnostics_payload(
        devices=devices,
        library_counts=registry.library_counts(),
        destination=destination,
        free_space=free_bytes_for(Path(destination).expanduser()),
        device_error=device_error,
    )


# --- Share + clipboard (Wi-Fi session) --------------------------------------
# Desktop endpoints are loopback-only (LAN guard). Phone endpoints live
# under /api/upload/* and require the session token. Shared files/text
# clear when the session is revoked, replaced or expires.


class AnalysisBatch(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=16)


@app.post("/api/devices/{device_id}/analysis")
async def analyse(device_id: str, batch: AnalysisBatch):
    items = await registry.get_items(device_id, batch.ids)
    return await asyncio.gather(
        *(inspect_thumbnail(registry, device_id, i) for i in items)
    )


class ShareBatch(BaseModel):
    session: str
    ids: list[str] = Field(min_length=1, max_length=100)
    private: bool = False
    motion: bool = True


@app.post("/api/devices/{device_id}/share")
async def share_selection(device_id: str, batch: ShareBatch):
    import hmac

    current = upload_manager.require_active_session()
    if not batch.session.isascii() or not hmac.compare_digest(
        current.token, batch.session
    ):
        raise DeviceError(
            "changed_session", "The Wi-Fi session changed. Review who is connected."
        )
    return await direct_share.grant(
        upload_manager, registry, device_id, batch.ids, batch.private, batch.motion
    )


@app.post("/api/share/files")
async def share_file_desktop(file: UploadFile = File(...)) -> dict[str, object]:
    session = upload_manager.require_active_session()
    shared = await upload_manager.share.add_file(file)
    if upload_manager.active_session() is not session:
        upload_manager.share.delete_file(shared.id)
        raise DeviceError("expired", "Session ended before sharing completed.")
    return shared.public()


@app.get("/api/share/files")
async def share_files_desktop() -> dict[str, object]:
    upload_manager.active_session()  # clears share if the session expired
    return {"files": upload_manager.share.list_files()}


@app.delete("/api/share/files/{file_id}")
async def share_file_delete_desktop(file_id: str) -> dict[str, object]:
    upload_manager.active_session()
    if not upload_manager.share.delete_file(file_id):
        raise DeviceError(
            "share_file_not_found",
            "That shared file is no longer available.",
            status_code=404,
        )
    return {"deleted": True, "id": file_id}


@app.post("/api/share/text")
async def share_text_desktop(payload: ShareTextRequest) -> dict[str, object]:
    upload_manager.require_active_session()
    upload_manager.share.set_text("desktop", payload.text)
    return upload_manager.share.text_payload()


@app.get("/api/share/text")
async def share_text_desktop_get() -> dict[str, object]:
    upload_manager.active_session()
    return upload_manager.share.text_payload()


@app.get("/api/upload/share")
async def share_files_phone(
    request: Request, token: str | None = None
) -> dict[str, object]:
    upload_manager.validate(
        _upload_credential(request, token),
        request.client.host if request.client else "unknown",
    )
    return {"files": upload_manager.share.list_files()}


@app.get("/api/upload/share/{file_id}")
async def share_file_download_phone(
    file_id: str, request: Request, token: str | None = None
):
    upload_manager.validate(
        _upload_credential(request, token),
        request.client.host if request.client else "unknown",
    )
    shared = upload_manager.share.get_file(file_id)
    if isinstance(shared, direct_share.Grant):
        return await direct_share.download(
            shared,
            upload_manager,
            registry,
            upload_manager.active_session(),
            request,
            _video_response,
        )
    return FileResponse(
        shared.path, filename=shared.name, media_type=shared.content_type
    )


@app.get("/api/upload/text")
async def share_text_phone(
    request: Request, token: str | None = None
) -> dict[str, object]:
    upload_manager.validate(
        _upload_credential(request, token),
        request.client.host if request.client else "unknown",
    )
    return upload_manager.share.text_payload()


@app.post("/api/upload/text")
async def share_text_phone_post(
    payload: ShareTextRequest, request: Request, token: str | None = None
) -> dict[str, object]:
    upload_manager.validate(
        _upload_credential(request, token),
        request.client.host if request.client else "unknown",
    )
    upload_manager.share.set_text("phone", payload.text)
    return upload_manager.share.text_payload()


@app.get("/api/devices/events")
async def device_events(request: Request) -> StreamingResponse:
    """Server-sent events for plug / unplug / trust-state changes.

    Polling usbmux every two seconds is deliberately boring and reliable on
    Windows, macOS and Linux; the stream only emits when the visible state
    actually changes.
    """

    async def stream() -> AsyncIterator[str]:
        last_payload: str | None = None
        while not desktop.stop and not await request.is_disconnected():
            try:
                devices = await registry.list_devices()
                payload_obj: dict[str, object] = {
                    "devices": [device.model_dump(mode="json") for device in devices]
                }
            except DeviceError as exc:
                payload_obj = {"devices": [], "error": exc.payload()}
            payload = json.dumps(payload_obj, separators=(",", ":"), sort_keys=True)
            if payload != last_payload:
                last_payload = payload
                yield f"event: devices\ndata: {payload}\n\n"
            else:
                yield ": keep-alive\n\n"
            await asyncio.sleep(2)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


app.include_router(routes(save_manager, upload_manager))

if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")


from backend.idle_shutdown import desktop, serve

hash_slot = asyncio.Semaphore(1)


@app.get("/api/devices/{device_id}/photos/{item_id}/digest")
async def digest(device_id: str, item_id: str, request: Request):
    """Hash every component with bounded memory on explicit cleanup scans."""
    import hashlib

    item = await registry.get_item(device_id, item_id)
    provider = registry.provider_for(device_id)
    sources = [(item.path, item.size_bytes)]
    if item.companion_path:
        sources.append((item.companion_path, item.companion_size_bytes))
    hashes = []
    async with hash_slot:
        for path, size in sources:
            if not size:
                return Response(status_code=422)
            sha = hashlib.sha256()
            received = 0
            async for chunk in provider.stream_file(device_id, path, 0, size):
                if await request.is_disconnected():
                    return Response(status_code=499)
                sha.update(chunk)
                received += len(chunk)
            if received != size:
                return Response(status_code=409)
            hashes.append(sha.hexdigest())
    return {"hashes": hashes}


@app.get("/api/desktop")
async def desktop_identity():
    return "PhoneSync"


@app.post("/api/heartbeat")
async def heartbeat():
    desktop.beat()
    return {"running": not desktop.stop}


@app.post("/api/shutdown")
async def shutdown():
    if save_manager.running() or desktop.busy:
        raise DeviceError(
            "busy",
            "A transfer is active.",
            action="Finish or cancel it first.",
            status_code=409,
        )
    desktop.stop = True
    return {"running": False}


@app.get("/api/devices/{device_id}/photos/{item_id}/motion")
async def motion(device_id: str, item_id: str, request: Request):
    item = await registry.get_item(device_id, item_id)
    if not item.companion_path or not item.companion_size_bytes:
        return Response(status_code=404)
    return await _video_response(
        device_id,
        item.model_copy(
            update={
                "name": item.companion_path,
                "path": item.companion_path,
                "size_bytes": item.companion_size_bytes,
            }
        ),
        request,
    )


def protected() -> bool:
    return save_manager.running() or upload_manager.active_session() is not None


def main() -> None:
    print(f"PhoneSync: http://127.0.0.1:{settings.port}")
    print("Wi-Fi upload: open the Wi-Fi Upload tab to show the QR code.")
    if settings.mock_mode:
        print("Mock mode is ON (PHONESYNC_MOCK=1) — no real phone will be read.")
    serve(app, settings, protected)


if __name__ == "__main__":
    main()
