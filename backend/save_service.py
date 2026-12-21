from __future__ import annotations

import asyncio
import hashlib
import io
import json
from backend.journal import Journal, fingerprint, publish
import logging
import os
import posixpath
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from backend.disk_space import check_free_space
from backend.errors import DeviceError
from backend.filename_template import render_filename, validate_filename_template
from backend.import_index import ImportIndex, sha256_bytes, sha256_file
from backend.models import (
    LivePhotoOption,
    MediaItem,
    MediaKind,
    SaveFormat,
    SaveJobProgress,
    SaveJobState,
    SaveRequest,
    SaveStructure,
)
from backend.settings_store import SettingsStore

JPEG_EXTENSIONS = {"jpg", "jpeg"}

logger = logging.getLogger("phonesync.save")


@dataclass
class _Output:
    """One file to write for an item (original, converted JPG, or companion)."""

    source_path: str
    source_size: int
    dest_name: str
    convert_to_jpg: bool = False
    companion: bool = False  # Live Photo MOV (its own dedupe-index key)

    @property
    def is_original(self) -> bool:
        return not self.convert_to_jpg


@dataclass
class _Job:
    progress: SaveJobProgress
    request: SaveRequest
    items: list[MediaItem]
    positions: list[int] = field(default_factory=list)
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None


def _convert_to_jpeg_full(data: bytes) -> bytes:
    """Full-resolution HEIC/PNG -> JPG, EXIF orientation applied, quality 92."""
    from PIL import Image, ImageOps

    try:
        from pillow_heif import register_heif_opener

        register_heif_opener()
    except Exception:
        pass

    with Image.open(io.BytesIO(data)) as image:
        exif = None
        try:
            raw_exif = image.getexif()
            if raw_exif:
                raw_exif[274] = 1  # orientation is baked in below
                exif = raw_exif.tobytes()
        except Exception:
            exif = None
        image = ImageOps.exif_transpose(image)
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        out = io.BytesIO()
        kwargs: dict = {"format": "JPEG", "quality": 92, "optimize": True}
        if exif:
            kwargs["exif"] = exif
        image.save(out, **kwargs)
        return out.getvalue()


def plan_outputs(
    item: MediaItem, request: SaveRequest, index: int = 1
) -> list[_Output]:
    """Outputs for one item; filename_template renders every stem.

    ``index`` is the item's 1-based position in the save job, so a Live
    Photo's still, JPG and companion MOV all share one rendered stem.
    """
    stem = posixpath.splitext(item.name)[0]
    outputs: list[_Output] = []

    def still_outputs() -> list[_Output]:
        original = _Output(item.path, item.size_bytes, item.name)
        if item.extension in JPEG_EXTENSIONS:
            # Already JPEG: converting would only lose quality.
            return [original]
        converted = _Output(
            item.path, item.size_bytes, f"{stem}.JPG", convert_to_jpg=True
        )
        if request.format == SaveFormat.ORIGINAL:
            return [original]
        if request.format == SaveFormat.JPG:
            return [converted]
        return [original, converted]

    if item.kind == MediaKind.VIDEO:
        outputs.append(_Output(item.path, item.size_bytes, item.name))
    elif item.kind == MediaKind.LIVE_PHOTO:
        if request.live_photo in (LivePhotoOption.BOTH, LivePhotoOption.STILL):
            outputs.extend(still_outputs())
        if request.live_photo in (LivePhotoOption.BOTH, LivePhotoOption.VIDEO):
            if item.companion_path:
                outputs.append(
                    _Output(
                        item.companion_path,
                        item.companion_size_bytes or 0,
                        posixpath.basename(item.companion_path),
                        companion=True,
                    )
                )
    else:
        outputs.extend(still_outputs())
    for output in outputs:
        output.dest_name = render_filename(
            request.filename_template,
            output.dest_name,
            when=item.modified_at,
            index=index,
        )
    return outputs


def destination_dir(item: MediaItem, request: SaveRequest) -> Path:
    base = Path(request.destination).expanduser()
    if request.structure == SaveStructure.YEAR_MONTH:
        if item.modified_at is not None:
            local = item.modified_at.astimezone()
            return base / f"{local.year:04d}" / f"{local.month:02d}"
        return base / "Undated"
    return base


class SaveJobManager:
    """One save job at a time per device, streamed chunk by chunk to disk."""

    def __init__(
        self,
        registry,
        settings_store: SettingsStore,
        import_index: ImportIndex | None = None,
    ) -> None:
        self.registry = registry
        self.settings = settings_store
        self.import_index = import_index or ImportIndex()
        self._jobs: dict[str, _Job] = {}

    @property
    def journal(self):
        return Journal(self.import_index)

    async def resume(self, key):
        device, config, entries = self.journal.pending(key)
        if not entries or device == "wifi":
            raise DeviceError("invalid_retry", "No unfinished cable items.")
        request = SaveRequest(
            **config, item_ids=[row["item"] for row in entries], delete_after=False
        )
        return await self.start(device, request, recovery=(key, entries))

    async def start(
        self, device_id: str, request: SaveRequest, recovery=None
    ) -> SaveJobProgress:
        try:
            validate_filename_template(request.filename_template)
        except ValueError as exc:
            raise DeviceError(
                "invalid_filename_template",
                str(exc),
                action="Use {original}, {date}, {time} and/or {index}.",
                status_code=422,
            ) from exc
        destination = Path(request.destination).expanduser()
        if not destination.is_absolute():
            raise DeviceError(
                "destination_not_absolute",
                "The save folder must be a full path, for example /Users/you/Pictures/PhoneSync.",
                action="Use Browse to pick a folder, or paste a full path.",
                status_code=422,
            )
        for job in self._jobs.values():
            if (
                job.progress.device_id == device_id
                and job.progress.state == SaveJobState.RUNNING
            ):
                raise DeviceError(
                    "save_already_running",
                    "A save is already running for this iPhone.",
                    action="Wait for it to finish, or cancel it first.",
                    status_code=409,
                )
        items = await self.registry.get_items(device_id, request.item_ids)
        request = request.model_copy(update={"destination": str(destination)})
        bytes_total = sum(
            output.source_size
            for item in items
            for output in plan_outputs(item, request)
        )
        # Warn below 500 MB free; hard-block (507) below 50 MB.
        warning, free_bytes = check_free_space(destination)
        job_id = uuid.uuid4().hex[:12]
        progress = SaveJobProgress(
            job_id=job_id,
            device_id=device_id,
            state=SaveJobState.RUNNING,
            destination=str(destination),
            total=len(items),
            bytes_total=bytes_total,
            warning=warning,
            free_bytes=free_bytes,
        )
        if any(
            j.progress.device_id == device_id
            and j.progress.state == SaveJobState.RUNNING
            for j in self._jobs.values()
        ):
            raise DeviceError(
                "save_already_running", "Wait for the current transfer to finish."
            )
        if recovery:
            progress.journal_id, entries = recovery
            if len(entries) != len(items) or any(
                row["item"] != item.id
                or json.loads(row["signature"]) != fingerprint(item)
                for row, item in zip(entries, items)
            ):
                raise DeviceError(
                    "changed",
                    "Some source files changed. Review those files in the library.",
                )
            positions = [row["position"] for row in entries]
        else:
            config = request.model_dump(
                mode="json", exclude={"delete_after", "item_ids"}
            )
            progress.journal_id = self.journal.create(
                device_id, config, ((i.id, i.name, fingerprint(i)) for i in items)
            )
            positions = list(range(1, len(items) + 1))
        job = _Job(progress=progress, request=request, items=items, positions=positions)
        for old in list(self._jobs)[:-19]:
            if self._jobs[old].progress.state != SaveJobState.RUNNING:
                del self._jobs[old]
        # Remember folder + options (never delete_after) for next time.
        self.settings.save(
            {
                "destination": str(destination),
                "structure": request.structure.value,
                "format": request.format.value,
                "live_photo": request.live_photo.value,
                "skip_existing": request.skip_existing,
            }
        )
        self._jobs[job_id] = job
        logger.info("Save started: %d item(s)", len(items))
        job.task = asyncio.create_task(self._run(job))
        return progress

    def running(self):
        return any(
            job.progress.state == SaveJobState.RUNNING for job in self._jobs.values()
        )

    def get(self, job_id: str) -> SaveJobProgress:
        job = self._jobs.get(job_id)
        if job is None:
            raise DeviceError(
                "save_job_not_found",
                "That save job no longer exists.",
                action="Start the save again.",
                status_code=404,
            )
        return job.progress

    def cancel(self, job_id: str) -> SaveJobProgress:
        job = self._jobs.get(job_id)
        if job is None:
            raise DeviceError(
                "save_job_not_found",
                "That save job no longer exists.",
                action="Start the save again.",
                status_code=404,
            )
        job.cancel_event.set()
        return job.progress

    async def _run(self, job: _Job) -> None:
        progress = job.progress
        try:
            for position, item in enumerate(job.items, start=1):
                if job.cancel_event.is_set():
                    progress.state = SaveJobState.CANCELLED
                    break
                progress.current_name = item.name
                failed, skipped = progress.failed, progress.skipped
                original_position = job.positions[position - 1]
                progress.file_total = sum(
                    o.source_size
                    for o in plan_outputs(item, job.request, original_position)
                )
                progress.file_bytes = 0
                await self._save_item(job, item, original_position)
                if progress.state == SaveJobState.CANCELLED:
                    break
                self.journal.mark(
                    progress.journal_id,
                    original_position,
                    "failed"
                    if progress.failed > failed
                    else "skipped"
                    if progress.skipped > skipped
                    else "saved",
                )
                if progress.failed > failed:
                    progress.failed_ids.append(item.id)
                progress.done += 1
                if job.cancel_event.is_set():
                    progress.state = SaveJobState.CANCELLED
                    break
            else:
                progress.state = SaveJobState.COMPLETED
        except asyncio.CancelledError:
            progress.state = SaveJobState.CANCELLED
            raise
        except Exception as exc:  # job-level failure (e.g. destination unwritable)
            progress.state = SaveJobState.FAILED
            progress.errors.append(str(exc))
        finally:
            if progress.state != SaveJobState.COMPLETED:
                progress.failed_ids.extend(i.id for i in job.items[progress.done :])
            try:
                self.journal.finish(progress.journal_id, progress.state.value)
            except DeviceError as exc:
                progress.errors.append(str(exc))
            job.items.clear()
            progress.current_name = None
            logger.info(
                "Save %s: saved=%d skipped=%d failed=%d deleted=%d",
                progress.state.value,
                progress.saved,
                progress.skipped,
                progress.failed,
                progress.deleted,
            )

    async def _save_item(self, job: _Job, item: MediaItem, index: int = 1) -> None:
        progress = job.progress
        request = job.request
        provider = self.registry.provider_for(progress.device_id)
        outputs = plan_outputs(item, request, index=index)
        folder = destination_dir(item, request)
        # Sources whose saved bytes are checksum-verified (this job, or a
        # previous verified import in the dedupe index). delete_after may
        # only delete these — never a merely same-name/same-size file that
        # happened to already sit at the destination.
        verified_sources: list[str] = []
        unverified_sources: list[str] = []
        skipped_all = bool(outputs)
        failed = False

        for component, output in enumerate(outputs):
            if job.cancel_event.is_set():
                progress.state = SaveJobState.CANCELLED
                return
            index_key = None
            if output.is_original:
                index_key = item.id + (":companion" if output.companion else "")
            try:
                folder.mkdir(parents=True, exist_ok=True)
                prior = self.journal.receipt(progress.journal_id, index, component)
                if (
                    prior
                    and Path(prior["path"]).is_file()
                    and await asyncio.to_thread(sha256_file, Path(prior["path"]))
                    == prior["digest"]
                ):
                    progress.bytes_done += output.source_size
                    progress.file_bytes += output.source_size
                    continue
                if (
                    request.skip_existing
                    and index_key is not None
                    and (
                        previous := self.import_index.get(progress.device_id, index_key)
                    )
                    and Path(previous["destination"]).is_file()
                    and await asyncio.to_thread(
                        sha256_file, Path(previous["destination"])
                    )
                    == previous["sha256"]
                ):
                    # Already imported (verified) earlier, even if the
                    # destination folder has changed since.
                    progress.bytes_done += output.source_size
                    progress.file_bytes += output.source_size
                    if request.delete_after:
                        # A phone may reuse a path after reset. An old receipt
                        # alone cannot authorize deleting the current bytes.
                        digest = hashlib.sha256()
                        async for chunk in provider.stream_file(
                            progress.device_id,
                            output.source_path,
                            0,
                            output.source_size,
                        ):
                            if job.cancel_event.is_set():
                                raise _SaveCancelled
                            digest.update(chunk)
                        if digest.hexdigest() != previous["sha256"]:
                            unverified_sources.append(output.source_path)
                            continue
                    verified_sources.append(output.source_path)
                    continue
                target, skip = self._resolve_target(
                    folder, output, request.skip_existing
                )
                if skip:
                    progress.bytes_done += output.source_size
                    progress.file_bytes += output.source_size
                    unverified_sources.append(output.source_path)
                    continue
                skipped_all = False
                saved_sha256 = await self._write_output(
                    job, item, output, target, index, component
                )
                verified_sources.append(output.source_path)
                if index_key is not None:
                    self.import_index.record(
                        device_id=progress.device_id,
                        item_key=index_key,
                        name=target.name,
                        size=target.stat().st_size,
                        sha256=saved_sha256,
                        destination=str(target),
                        source="cable",
                    )
            except _SaveCancelled:
                progress.state = SaveJobState.CANCELLED
                return
            except Exception as exc:
                failed = True
                skipped_all = False
                progress.errors.append(f"{output.dest_name}: {exc}")

        if failed:
            progress.failed += 1
            return
        if skipped_all:
            progress.skipped += 1
        else:
            progress.saved += 1

        if request.delete_after and not job.cancel_event.is_set():
            for source in dict.fromkeys(verified_sources):
                try:
                    await provider.delete_file(progress.device_id, source)
                    progress.deleted += 1
                except Exception as exc:
                    progress.errors.append(
                        f"Saved, but could not delete {posixpath.basename(source)} from iPhone: {exc}"
                    )
            for source in dict.fromkeys(unverified_sources):
                if source not in verified_sources:
                    progress.errors.append(
                        f"Kept {posixpath.basename(source)} on iPhone: the file "
                        "already at the destination was not checksum-verified."
                    )

    @staticmethod
    def _resolve_target(
        folder: Path, output: _Output, skip_existing: bool
    ) -> tuple[Path, bool]:
        target = folder / output.dest_name
        if not target.exists():
            return target, False
        same = output.convert_to_jpg or target.stat().st_size == output.source_size
        if skip_existing and same:
            return target, True
        stem, suffix = target.stem, target.suffix
        counter = 1
        while True:
            candidate = folder / f"{stem} ({counter}){suffix}"
            if not candidate.exists():
                return candidate, False
            counter += 1

    async def _write_output(
        self,
        job: _Job,
        item: MediaItem,
        output: _Output,
        target: Path,
        index: int,
        component: int,
    ) -> str:
        """Write one output and return its verified sha256.

        Originals are hashed while streaming from the phone; conversions
        are hashed from the converted bytes. Before atomic publication the
        saved file is read back and hashed again — a mismatch removes the
        file and fails the item, so it is never marked imported and never
        deleted from the phone.
        """
        progress = job.progress
        provider = self.registry.provider_for(progress.device_id)
        partial = target.with_name(f".phonesync-{uuid.uuid4().hex}.part")
        try:
            if output.convert_to_jpg:
                if output.source_size > 96 * 1024**2:
                    raise ValueError("Too large to convert safely. Save as Original.")
                data = await provider.read_file(progress.device_id, output.source_path)
                if job.cancel_event.is_set():
                    raise _SaveCancelled
                jpeg = await asyncio.to_thread(_convert_to_jpeg_full, data)
                expected_sha256 = sha256_bytes(jpeg)
                await asyncio.to_thread(partial.write_bytes, jpeg)
                progress.file_bytes += output.source_size
                progress.bytes_done += output.source_size
            else:
                hasher = hashlib.sha256()
                written = 0
                with partial.open("wb") as handle:
                    async for chunk in provider.stream_file(
                        progress.device_id, output.source_path, 0, output.source_size
                    ):
                        if job.cancel_event.is_set():
                            raise _SaveCancelled
                        handle.write(chunk)
                        hasher.update(chunk)
                        written += len(chunk)
                        progress.bytes_done += len(chunk)
                        progress.file_bytes += len(chunk)
                if written != output.source_size:
                    raise RuntimeError(
                        f"Transfer incomplete: expected {output.source_size} "
                        f"bytes, received {written}."
                    )
                expected_sha256 = hasher.hexdigest()
            if job.cancel_event.is_set():
                raise _SaveCancelled
            if item.modified_at is not None:
                timestamp = item.modified_at.timestamp()
                os.utime(partial, (timestamp, timestamp))
            saved_sha256 = await asyncio.to_thread(sha256_file, partial)
            if saved_sha256 != expected_sha256:
                partial.unlink(missing_ok=True)
                raise RuntimeError(
                    "Checksum verification failed for the saved file; "
                    "it was removed and not marked as imported."
                )
            if job.cancel_event.is_set():
                raise _SaveCancelled
            # Recovery trusts this intent only if the published bytes match.
            self.journal.receipt(
                progress.journal_id, index, component, target, saved_sha256
            )
            publish(partial, target)
            return saved_sha256
        except BaseException:
            partial.unlink(missing_ok=True)
            raise


class _SaveCancelled(Exception):
    pass
