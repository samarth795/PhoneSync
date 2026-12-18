from datetime import datetime, timezone

from backend.devices.media import RawMediaFile, group_media_files
from backend.models import MediaKind

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)


def raw(path: str, size: int = 100) -> RawMediaFile:
    return RawMediaFile(path=path, size_bytes=size, modified_at=NOW)


def test_live_photo_pair_becomes_one_item() -> None:
    items = group_media_files(
        "ios:test",
        [
            raw("/DCIM/100APPLE/IMG_0001.HEIC", 300),
            raw("/DCIM/100APPLE/IMG_0001.MOV", 500),
        ],
    )
    assert len(items) == 1
    assert items[0].kind == MediaKind.LIVE_PHOTO
    assert items[0].companion_path == "/DCIM/100APPLE/IMG_0001.MOV"
    assert items[0].total_size_bytes == 800


def test_standalone_mov_is_video_and_png_is_photo() -> None:
    items = group_media_files(
        "ios:test",
        [
            raw("/DCIM/100APPLE/IMG_0002.MOV"),
            raw("/DCIM/101APPLE/IMG_0003.PNG"),
            raw("/DCIM/101APPLE/notes.txt"),
        ],
    )
    assert {item.kind for item in items} == {MediaKind.VIDEO, MediaKind.PHOTO}
    assert len(items) == 2


def test_same_stem_in_different_folders_does_not_pair() -> None:
    items = group_media_files(
        "ios:test",
        [
            raw("/DCIM/100APPLE/IMG_0004.JPG"),
            raw("/DCIM/101APPLE/IMG_0004.MOV"),
        ],
    )
    assert len(items) == 2
    assert {item.kind for item in items} == {MediaKind.PHOTO, MediaKind.VIDEO}
