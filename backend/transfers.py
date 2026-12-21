"""Loopback recovery controls and session-scoped upload tickets."""

import asyncio
import json
import secrets
from pathlib import Path

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from backend.disk_space import check_free_space
from backend.errors import DeviceError
from backend.models import SaveRequest, UploadOptions
from backend.save_service import destination_dir, plan_outputs
from backend.upload_service import sanitize_filename, MAX_FILE_BYTES, ALLOWED_EXTENSIONS


class Incoming(BaseModel):
    name: str = Field(min_length=1, max_length=512)
    size: int = Field(gt=0, le=MAX_FILE_BYTES)
    modified: float | None = None


class UploadPlan(BaseModel):
    files: list[Incoming] = Field(min_length=1, max_length=20000)


def prepare(journal, session, files):
    if len(session.tickets) + len(files) > 20000:
        raise DeviceError("queue_full", "Finish pending uploads first.")
    start = session.received_uploads
    entries = []
    for pos, file in enumerate(files, start + 1):
        name = sanitize_filename(file.name)
        if name.rpartition(".")[2].lower() not in ALLOWED_EXTENSIONS:
            raise DeviceError(
                "bad_type", "Select photos or videos only.", status_code=422
            )
        entries.append((secrets.token_hex(16), name, [file.size, file.modified, pos]))
    key = journal.create(
        "wifi",
        {
            "destination": str(session.destination),
            "options": session.options.model_dump(mode="json"),
        },
        entries,
    )
    session.received_uploads += len(files)
    for n, (ticket, name, sig) in enumerate(entries, 1):
        session.tickets[ticket] = (key, n, name, *sig)
    return [e[0] for e in entries]


def rehearsal(manager, items, request):
    dest = Path(request.destination).expanduser()
    if not dest.is_absolute():
        raise DeviceError("invalid_folder", "Choose an absolute destination.")
    warning, free = check_free_space(dest)
    imported = (
        manager.import_index.imported_keys(items[0].device_id)
        if request.skip_existing
        else set()
    )
    reserved = set()
    results = []
    total = 0
    for position, item in enumerate(items, 1):
        folder = destination_dir(item, request)
        for output in plan_outputs(item, request, position):
            target, skip = manager._resolve_target(
                folder, output, request.skip_existing
            )
            index_key = item.id + (":companion" if output.companion else "")
            if output.is_original and index_key in imported:
                action = "Check prior import"
            elif skip:
                action = "Skip existing"
            else:
                count = 0
                original = folder / output.dest_name
                while target in reserved or target.exists():
                    count += 1
                    target = original.with_name(
                        f"{original.stem} ({count}){original.suffix}"
                    )
                action = "Rename" if target != original else "Save"
                reserved.add(target)
                total += output.source_size
            results.append(
                {"source": output.source_path, "path": str(target), "action": action}
            )
    return {"files": results, "warning": warning, "free": free, "estimated": total}


def routes(manager, uploads):
    router = APIRouter()

    @router.post("/api/devices/{device_id}/rehearse")
    async def plan(device_id: str, request: SaveRequest):
        items = await manager.registry.get_items(device_id, request.item_ids)
        return await asyncio.to_thread(rehearsal, manager, items, request)

    @router.get("/api/transfers")
    async def transfers():
        jobs = await asyncio.to_thread(manager.journal.history)
        active = uploads.active_session()
        for job in jobs:
            live = next(
                (
                    j.progress
                    for j in manager._jobs.values()
                    if j.progress.journal_id == job["id"]
                    and j.progress.state == "running"
                ),
                None,
            )
            if live:
                job.update(status="running", progress=live.model_dump(mode="json"))
            elif active and any(
                t[0] == job["id"] and token in active.receiving
                for token, t in active.tickets.items()
            ):
                job.update(status="receiving")
        return jobs

    @router.post("/api/transfers/{key}/resume")
    async def resume(key: str):
        device, config, entries = manager.journal.pending(key)
        if device != "wifi":
            return await manager.resume(key)
        if not entries:
            raise DeviceError("complete", "Already finished.")
        if uploads.active_session():
            raise DeviceError("session_active", "Stop the current Wi-Fi session first.")
        session = uploads.create(
            config["destination"], UploadOptions(**config["options"])
        )
        for entry in entries:
            sig = json.loads(entry["signature"])
            session.tickets[secrets.token_hex(16)] = (
                key,
                entry["position"],
                entry["name"],
                *sig,
            )
            session.received_uploads = max(session.received_uploads, sig[2])
        session.recovering = True
        return {"wifi": True}

    @router.delete("/api/transfers/{key}")
    async def discard(key: str):
        session = uploads.active_session()
        if (
            any(
                j.progress.journal_id == key and j.progress.state == "running"
                for j in manager._jobs.values()
            )
            or session
            and any(t[0] == key for t in session.tickets.values())
        ):
            raise DeviceError("busy", "Cancel the save or end the Wi-Fi session first.")
        manager.journal.discard(key)
        return {"discarded": True}

    @router.post("/api/transfers/{key}/restore")
    async def restore(key: str):
        manager.journal.discard(key, True)
        return {"restored": True}

    @router.post("/api/upload/plan")
    async def upload_plan(payload: UploadPlan, request: Request):
        session = uploads.validate(
            request.headers.get("x-upload-token"), request.client.host
        )
        if session.recovering:
            available = dict(session.tickets)
            tickets = []
            for file in payload.files:
                token = next(
                    (
                        k
                        for k, v in available.items()
                        if v[2:4] == (sanitize_filename(file.name), file.size)
                    ),
                    None,
                )
                if not token:
                    raise DeviceError(
                        "mismatch",
                        "Select only the unfinished files shown. Safari may have converted a file.",
                    )
                del available[token]
                tickets.append(token)
            return {"tickets": tickets}
        return {"tickets": prepare(manager.journal, session, payload.files)}

    return router
