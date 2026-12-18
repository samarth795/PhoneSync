from __future__ import annotations

import asyncio
import io
import os
import posixpath
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from backend.errors import DeviceError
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


@dataclass
class _Output:
    """One file to write for an item (original, converted JPG, or companion)."""

    source_path: str
    source_size: int
    dest_name: str
    convert_to_jpg: bool = False


@dataclass
class _Job:
    progress: SaveJobProgress
    request: SaveRequest
    items: list[MediaItem]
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


def plan_outputs(item: MediaItem, request: SaveRequest) -> list[_Output]:
    stem = posixpath.splitext(item.name)[0]
    outputs: list[_Output] = []

    def still_outputs() -> list[_Output]:
        original = _Output(item.path, item.size_bytes, item.name)
        if item.extension in JPEG_EXTENSIONS:
            # Already JPEG: converting would only lose quality.
            return [original]
        converted = _Output(item.path, item.size_bytes, f"{stem}.JPG", convert_to_jpg=True)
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
                    )
                )
    else:
        outputs.extend(still_outputs())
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

    def __init__(self, registry, settings_store: SettingsStore) -> None:
        self.registry = registry
        self.settings = settings_store
        self._jobs: dict[str, _Job] = {}

    async def start(self, device_id: str, request: SaveRequest) -> SaveJobProgress:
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
            output.source_size for item in items for output in plan_outputs(item, request)
        )
        job_id = uuid.uuid4().hex[:12]
        progress = SaveJobProgress(
            job_id=job_id,
            device_id=device_id,
            state=SaveJobState.RUNNING,
            destination=str(destination),
            total=len(items),
            bytes_total=bytes_total,
        )
        job = _Job(progress=progress, request=request, items=items)
        self._jobs[job_id] = job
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
        job.task = asyncio.create_task(self._run(job))
        return progress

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
            for item in job.items:
                if job.cancel_event.is_set():
                    progress.state = SaveJobState.CANCELLED
                    break
                progress.current_name = item.name
                await self._save_item(job, item)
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
            progress.current_name = None

    async def _save_item(self, job: _Job, item: MediaItem) -> None:
        progress = job.progress
        request = job.request
        provider = self.registry.provider_for(progress.device_id)
        outputs = plan_outputs(item, request)
        folder = destination_dir(item, request)
        saved_sources: list[str] = []
        skipped_all = bool(outputs)
        failed = False

        for output in outputs:
            if job.cancel_event.is_set():
                progress.state = SaveJobState.CANCELLED
                return
            try:
                folder.mkdir(parents=True, exist_ok=True)
                target, skip = self._resolve_target(folder, output, request.skip_existing)
                if skip:
                    progress.bytes_done += output.source_size
                    saved_sources.append(output.source_path)
                    continue
                skipped_all = False
                await self._write_output(job, item, output, target)
                saved_sources.append(output.source_path)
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

        if request.delete_after and saved_sources:
            # Only delete device files whose content was actually saved
            # (or already existed at the destination with the same size).
            for source in dict.fromkeys(saved_sources):
                try:
                    await provider.delete_file(progress.device_id, source)
                    progress.deleted += 1
                except Exception as exc:
                    progress.errors.append(
                        f"Saved, but could not delete {posixpath.basename(source)} from iPhone: {exc}"
                    )

    @staticmethod
    def _resolve_target(folder: Path, output: _Output, skip_existing: bool) -> tuple[Path, bool]:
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
        self, job: _Job, item: MediaItem, output: _Output, target: Path
    ) -> None:
        progress = job.progress
        provider = self.registry.provider_for(progress.device_id)
        partial = target.with_name(target.name + ".part")
        try:
            if output.convert_to_jpg:
                data = await provider.read_file(progress.device_id, output.source_path)
                if job.cancel_event.is_set():
                    raise _SaveCancelled
                jpeg = await asyncio.to_thread(_convert_to_jpeg_full, data)
                partial.write_bytes(jpeg)
                progress.bytes_done += output.source_size
            else:
                with partial.open("wb") as handle:
                    async for chunk in provider.stream_file(
                        progress.device_id, output.source_path, 0, output.source_size
                    ):
                        if job.cancel_event.is_set():
                            raise _SaveCancelled
                        handle.write(chunk)
                        progress.bytes_done += len(chunk)
            os.replace(partial, target)
            if item.modified_at is not None:
                timestamp = item.modified_at.timestamp()
                os.utime(target, (timestamp, timestamp))
        except BaseException:
            partial.unlink(missing_ok=True)
            raise


class _SaveCancelled(Exception):
    pass
