from __future__ import annotations

import hashlib
import posixpath
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone

from backend.models import MediaItem, MediaKind

PHOTO_EXTENSIONS = {".heic", ".heif", ".jpg", ".jpeg", ".png", ".dng"}
VIDEO_EXTENSIONS = {".mov", ".mp4", ".m4v"}
MEDIA_EXTENSIONS = PHOTO_EXTENSIONS | VIDEO_EXTENSIONS


@dataclass(frozen=True)
class RawMediaFile:
    path: str
    size_bytes: int
    modified_at: datetime | None
    # Pixel dimensions when the provider knows them (AFC listing does not).
    width: int | None = None
    height: int | None = None

    @property
    def name(self) -> str:
        return posixpath.basename(self.path)

    @property
    def folder(self) -> str:
        return posixpath.dirname(self.path) or "/"

    @property
    def extension(self) -> str:
        return posixpath.splitext(self.name)[1].lower()

    @property
    def stem_key(self) -> tuple[str, str]:
        return (self.folder.lower(), posixpath.splitext(self.name)[0].lower())


def is_media_path(path: str) -> bool:
    return posixpath.splitext(path)[1].lower() in MEDIA_EXTENSIONS


def stable_media_id(device_id: str, path: str) -> str:
    digest = hashlib.sha256(f"{device_id}\0{path}".encode("utf-8")).hexdigest()
    return digest[:24]


def group_media_files(device_id: str, files: list[RawMediaFile]) -> list[MediaItem]:
    """Group a still image and same-stem MOV into one Live Photo item.

    A MOV with no matching still remains a normal video. If several stills
    share a stem (for example HEIC + JPG), the largest still is the primary
    item and the others remain visible as their own photos.
    """

    by_stem: dict[tuple[str, str], list[RawMediaFile]] = defaultdict(list)
    for file in files:
        if file.extension in MEDIA_EXTENSIONS:
            by_stem[file.stem_key].append(file)

    items: list[MediaItem] = []
    for group in by_stem.values():
        stills = sorted(
            (f for f in group if f.extension in PHOTO_EXTENSIONS),
            key=lambda f: f.size_bytes,
            reverse=True,
        )
        videos = sorted(
            (f for f in group if f.extension in VIDEO_EXTENSIONS),
            key=lambda f: f.size_bytes,
            reverse=True,
        )

        companion: RawMediaFile | None = None
        if stills and videos:
            companion = videos[0]
            videos = videos[1:]

        for index, still in enumerate(stills):
            is_live = index == 0 and companion is not None
            items.append(
                MediaItem(
                    id=stable_media_id(device_id, still.path),
                    device_id=device_id,
                    name=still.name,
                    path=still.path,
                    folder=still.folder,
                    kind=MediaKind.LIVE_PHOTO if is_live else MediaKind.PHOTO,
                    extension=still.extension.removeprefix("."),
                    size_bytes=still.size_bytes,
                    modified_at=still.modified_at,
                    companion_path=companion.path if is_live else None,
                    companion_size_bytes=companion.size_bytes if is_live else None,
                    width=still.width,
                    height=still.height,
                )
            )

        for video in videos:
            items.append(
                MediaItem(
                    id=stable_media_id(device_id, video.path),
                    device_id=device_id,
                    name=video.name,
                    path=video.path,
                    folder=video.folder,
                    kind=MediaKind.VIDEO,
                    extension=video.extension.removeprefix("."),
                    size_bytes=video.size_bytes,
                    modified_at=video.modified_at,
                    width=video.width,
                    height=video.height,
                )
            )

    epoch = datetime.min.replace(tzinfo=timezone.utc)
    return sorted(items, key=lambda item: item.modified_at or epoch, reverse=True)
