"""Wi-Fi receive options, UUID/datetime naming, free-space guard,
session auto-extend and recent destinations."""

import io
import os
import shutil
import time
from collections import namedtuple
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ["PHONESYNC_MOCK"] = "1"

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import backend.app as app_module
from backend.app import app, upload_manager
from backend.devices.mock import MOCK_DEVICE_ID
from backend.disk_space import check_free_space
from backend.errors import DeviceError
from backend.upload_service import is_uuid_stem

client = TestClient(app)
client.__enter__()
lan_client = TestClient(app, client=("192.168.1.50", 12345))

# A fixed local instant so IMG_YYYYMMDD_HHMMSS expectations are tz-proof.
LOCAL_DT = datetime(2024, 3, 15, 10, 20, 30).astimezone()
STAMP_MS = LOCAL_DT.timestamp() * 1000
EXPECTED_STEM = "IMG_20240315_102030"
UUID_NAME = "3F2504E0-4F89-41D3-9A0C-0305E82C3301"


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch):
    app_module.settings_store.path = tmp_path / "settings.json"
    app_module.import_index.path = tmp_path / "import_index.db"
    monkeypatch.setattr(upload_manager, "_detect_lan_ip", lambda: "192.168.1.20")
    upload_manager.revoke()
    upload_manager._failures.clear()
    upload_manager._lockouts.clear()
    yield
    upload_manager.revoke()


def _create_session(tmp_path: Path, options: dict | None = None, dest: str = "inbox") -> dict:
    payload: dict = {"destination": str(tmp_path / dest)}
    if options is not None:
        payload["options"] = options
    res = client.post("/api/upload-session", json=payload)
    assert res.status_code == 200, res.text
    return res.json()


def _upload(session: dict, filename: str, data: bytes, last_modified_ms=STAMP_MS) -> dict:
    form = {}
    if last_modified_ms is not None:
        form["last_modified"] = str(last_modified_ms)
    res = lan_client.post(
        "/api/upload/files",
        headers={"X-Upload-Token": session["token"]},
        files={"file": (filename, data, "application/octet-stream")},
        data=form,
    )
    assert res.status_code == 200, res.text
    return res.json()


def _png(width: int, height: int) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), (30, 120, 200)).save(buf, format="PNG")
    return buf.getvalue()


def _jpeg(width: int, height: int, exif_date: str | None = None) -> bytes:
    image = Image.new("RGB", (width, height), (200, 120, 30))
    buf = io.BytesIO()
    kwargs: dict = {"format": "JPEG", "quality": 90}
    if exif_date:
        exif = image.getexif()
        exif[36867] = exif_date  # DateTimeOriginal
        exif[306] = exif_date
        kwargs["exif"] = exif.tobytes()
    image.save(buf, **kwargs)
    return buf.getvalue()


def _heic(width: int, height: int) -> bytes:
    from pillow_heif import register_heif_opener

    register_heif_opener()
    buf = io.BytesIO()
    Image.new("RGB", (width, height), (10, 200, 90)).save(buf, format="HEIF")
    return buf.getvalue()


def _dims(path: Path) -> tuple[int, int]:
    with Image.open(path) as image:
        return image.size


# -- options validation / echo -------------------------------------------------


def test_options_defaults_and_echo(tmp_path: Path, monkeypatch) -> None:
    _mock_free(monkeypatch, 10 * 1024 * MB)  # real /tmp may be nearly full
    session = _create_session(tmp_path)
    assert session["options"] == {
        "format": "original",
        "size": "original",
        "structure": "flat",
        "naming": "keep",
        "filename_template": "{original}",
    }
    assert session["warning"] is None
    assert session["free_bytes"] > 0

    options = {
        "format": "both",
        "size": "large",
        "structure": "year_month",
        "naming": "datetime",
    }
    session = _create_session(tmp_path, options)
    expected_options = {**options, "filename_template": "{original}"}
    assert session["options"] == expected_options
    assert client.get("/api/upload-session").json()["options"] == expected_options
    info = lan_client.get(
        "/api/upload/session-info", params={"token": session["token"]}
    )
    assert info.status_code == 200
    assert info.json()["options"] == expected_options

    # options: null also means defaults.
    res = client.post(
        "/api/upload-session",
        json={"destination": str(tmp_path / "inbox"), "options": None},
    )
    assert res.status_code == 200, res.text
    assert res.json()["options"]["format"] == "original"

    # Partial options fill the rest with defaults.
    session = _create_session(tmp_path, {"format": "jpg"})
    assert session["options"]["format"] == "jpg"
    assert session["options"]["size"] == "original"
    assert session["options"]["naming"] == "keep"


@pytest.mark.parametrize(
    "options",
    [
        {"format": "png"},
        {"size": "small"},
        {"size": "2048"},
        {"structure": "year"},
        {"naming": "random"},
        {"format": "JPG"},
    ],
)
def test_options_validation_422(tmp_path: Path, options: dict) -> None:
    res = client.post(
        "/api/upload-session",
        json={"destination": str(tmp_path / "inbox"), "options": options},
    )
    assert res.status_code == 422, res.text


# -- naming ----------------------------------------------------------------------


def test_uuid_stem_detection() -> None:
    assert is_uuid_stem(UUID_NAME)
    assert is_uuid_stem(UUID_NAME.lower())
    assert is_uuid_stem("3f2504e04f8941d39a0c0305e82c3301")
    assert not is_uuid_stem("IMG_0001")
    assert not is_uuid_stem("photo")
    assert not is_uuid_stem(UUID_NAME + "_1")


def test_uuid_filename_always_renamed_with_dedupe(tmp_path: Path) -> None:
    session = _create_session(tmp_path)  # naming=keep still renames UUIDs
    first = _upload(session, f"{UUID_NAME}.HEIC", b"heic-one")
    assert first["name"] == f"{EXPECTED_STEM}.HEIC"
    assert (tmp_path / "inbox" / f"{EXPECTED_STEM}.HEIC").read_bytes() == b"heic-one"
    assert abs((tmp_path / "inbox" / f"{EXPECTED_STEM}.HEIC").stat().st_mtime
               - LOCAL_DT.timestamp()) < 2

    # Same second, different content -> _1, then _2.
    second = _upload(session, f"{UUID_NAME}.HEIC", b"heic-two-longer")
    assert second["name"] == f"{EXPECTED_STEM}_1.HEIC"
    third = _upload(session, f"{UUID_NAME}.HEIC", b"heic-three-even-longer")
    assert third["name"] == f"{EXPECTED_STEM}_2.HEIC"

    # Same name + size as an existing file -> skipped, no new file.
    again = _upload(session, f"{UUID_NAME}.HEIC", b"heic-one")
    assert again["skipped"] is True
    assert again["name"] == f"{EXPECTED_STEM}.HEIC"
    assert not (tmp_path / "inbox" / f"{EXPECTED_STEM}_3.HEIC").exists()


def test_uuid_rename_uses_exif_date_over_last_modified(tmp_path: Path) -> None:
    session = _create_session(tmp_path)
    data = _jpeg(64, 64, exif_date="2023:05:04 12:34:56")
    result = _upload(session, f"{UUID_NAME}.jpeg", data)
    assert result["name"] == "IMG_20230504_123456.jpeg"
    saved = tmp_path / "inbox" / "IMG_20230504_123456.jpeg"
    expected_mtime = datetime(2023, 5, 4, 12, 34, 56).astimezone().timestamp()
    assert abs(saved.stat().st_mtime - expected_mtime) < 2


def test_datetime_naming_applies_to_all_files(tmp_path: Path) -> None:
    session = _create_session(tmp_path, {"naming": "datetime"})
    first = _upload(session, "IMG_0001.JPG", b"\xff\xd8one")
    assert first["name"] == f"{EXPECTED_STEM}.JPG"
    # Same second + same extension, different size -> _1 suffix.
    second = _upload(session, "IMG_0002.JPG", b"\xff\xd8two-longer")
    assert second["name"] == f"{EXPECTED_STEM}_1.JPG"
    # Different extension is a different filename (Live Photo pairs share
    # a stem), so no suffix. Videos get datetime names too.
    third = _upload(session, "clip.mov", b"movie-bytes")
    assert third["name"] == f"{EXPECTED_STEM}.mov"


def test_keep_naming_keeps_normal_names(tmp_path: Path) -> None:
    session = _create_session(tmp_path)
    assert _upload(session, "IMG_0001.JPG", b"\xff\xd8x")["name"] == "IMG_0001.JPG"
    assert _upload(session, "my photo.png", b"png")["name"] == "my photo.png"


# -- format / size conversion ----------------------------------------------------


def test_wifi_jpg_conversion_and_resize(tmp_path: Path) -> None:
    session = _create_session(tmp_path, {"format": "jpg", "size": "large"})
    result = _upload(session, "photo.PNG", _png(2600, 1300))
    assert result["name"] == "photo.JPG"
    saved = tmp_path / "inbox" / "photo.JPG"
    assert saved.read_bytes()[:2] == b"\xff\xd8"
    assert _dims(saved) == (2048, 1024)  # large = 2048 max dimension
    assert abs(saved.stat().st_mtime - LOCAL_DT.timestamp()) < 2
    assert not (tmp_path / "inbox" / "photo.PNG").exists()

    session = _create_session(tmp_path, {"format": "jpg", "size": "medium"})
    result = _upload(session, "small.png", _png(2000, 500))
    assert _dims(tmp_path / "inbox" / result["name"]) == (1024, 256)

    # Never upscales.
    result = _upload(session, "tiny.png", _png(800, 400))
    assert _dims(tmp_path / "inbox" / result["name"]) == (800, 400)


def test_wifi_heic_to_jpg(tmp_path: Path) -> None:
    session = _create_session(tmp_path, {"format": "jpg"})
    result = _upload(session, "IMG_1234.HEIC", _heic(1200, 600))
    assert result["name"] == "IMG_1234.JPG"
    saved = tmp_path / "inbox" / "IMG_1234.JPG"
    assert saved.read_bytes()[:2] == b"\xff\xd8"
    assert _dims(saved) == (1200, 600)


def test_already_jpeg_kept_as_is_unless_resizing(tmp_path: Path) -> None:
    data = _jpeg(2600, 1300)
    session = _create_session(tmp_path, {"format": "jpg", "size": "original"})
    result = _upload(session, "IMG_9.JPG", data)
    assert result["name"] == "IMG_9.JPG"
    assert (tmp_path / "inbox" / "IMG_9.JPG").read_bytes() == data  # untouched

    session = _create_session(
        tmp_path, {"format": "jpg", "size": "medium"}, dest="resized"
    )
    result = _upload(session, "IMG_9.JPG", data)
    assert result["name"] == "IMG_9.JPG"
    assert _dims(tmp_path / "resized" / "IMG_9.JPG") == (1024, 512)


def test_both_produces_original_and_jpg_records(tmp_path: Path) -> None:
    session = _create_session(tmp_path, {"format": "both", "size": "medium"})
    result = _upload(session, "pic.PNG", _png(2000, 1000))
    assert [f["name"] for f in result["files"]] == ["pic.PNG", "pic.JPG"]
    assert result["received_count"] == 2
    assert (tmp_path / "inbox" / "pic.PNG").exists()
    assert _dims(tmp_path / "inbox" / "pic.JPG") == (1024, 512)

    status = client.get("/api/upload-session").json()
    assert [r["name"] for r in status["received"]] == ["pic.PNG", "pic.JPG"]
    assert status["received_bytes"] == sum(f["size"] for f in result["files"])


def test_both_jpeg_resize_and_video_always_original(tmp_path: Path) -> None:
    session = _create_session(tmp_path, {"format": "both", "size": "large"})
    result = _upload(session, "IMG_1.JPG", _jpeg(2600, 1300))
    assert [f["name"] for f in result["files"]] == ["IMG_1.JPG", "IMG_1_large.JPG"]
    assert _dims(tmp_path / "inbox" / "IMG_1_large.JPG") == (2048, 1024)

    # Videos are never converted, whatever the format.
    session = _create_session(tmp_path, {"format": "jpg", "size": "medium"})
    result = _upload(session, "clip.MOV", b"movie-bytes")
    assert [f["name"] for f in result["files"]] == ["clip.MOV"]
    assert (tmp_path / "inbox" / "clip.MOV").read_bytes() == b"movie-bytes"


def test_unconvertible_still_falls_back_to_original(tmp_path: Path) -> None:
    session = _create_session(tmp_path, {"format": "jpg"})
    result = _upload(session, "IMG_7.HEIC", b"not-really-heic")
    assert result["name"] == "IMG_7.HEIC"
    assert (tmp_path / "inbox" / "IMG_7.HEIC").read_bytes() == b"not-really-heic"


def test_collision_applies_per_produced_file(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox"
    inbox.mkdir(parents=True)
    (inbox / "pic.JPG").write_bytes(b"pre-existing-different-size")
    session = _create_session(tmp_path, {"format": "both"})
    result = _upload(session, "pic.PNG", _png(100, 50))
    assert [f["name"] for f in result["files"]] == ["pic.PNG", "pic (1).JPG"]
    assert (inbox / "pic (1).JPG").read_bytes()[:2] == b"\xff\xd8"

    # Generated (datetime) names de-duplicate with _1 instead.
    (inbox / f"{EXPECTED_STEM}.JPG").write_bytes(b"pre-existing-different-size")
    session = _create_session(tmp_path, {"format": "both", "naming": "datetime"})
    result = _upload(session, "pic.PNG", _png(120, 60))
    assert [f["name"] for f in result["files"]] == [
        f"{EXPECTED_STEM}.PNG",
        f"{EXPECTED_STEM}_1.JPG",
    ]


# -- structure ---------------------------------------------------------------------


def test_structure_year_month(tmp_path: Path) -> None:
    session = _create_session(
        tmp_path, {"structure": "year_month", "format": "both"}
    )
    result = _upload(session, "pic.PNG", _png(100, 50))
    assert [f["relative_path"] for f in result["files"]] == [
        "2024/03/pic.PNG",
        "2024/03/pic.JPG",
    ]
    assert (tmp_path / "inbox" / "2024" / "03" / "pic.PNG").exists()
    status = client.get("/api/upload-session").json()
    assert status["received"][0]["relative_path"] == "2024/03/pic.PNG"

    # EXIF date decides the folder when present.
    data = _jpeg(64, 64, exif_date="2022:12:25 08:00:00")
    result = _upload(session, "IMG_5.JPG", data, last_modified_ms=None)
    assert result["relative_path"] == "2022/12/IMG_5.JPG"


# -- session auto-extend -------------------------------------------------------------


def _expires_at() -> datetime:
    raw = client.get("/api/upload-session").json()["expires_at"]
    return datetime.fromisoformat(raw)


def test_successful_upload_extends_session(tmp_path: Path) -> None:
    session = _create_session(tmp_path)
    now = datetime.now(timezone.utc)
    upload_manager._session.created_at = now
    upload_manager._session.expires_at = now + timedelta(minutes=5)
    result = _upload(session, "IMG_1.JPG", b"\xff\xd8x")
    expires = _expires_at()
    assert expires > now + timedelta(minutes=29)
    assert expires <= now + timedelta(minutes=31)
    assert datetime.fromisoformat(result["expires_at"]) == expires


def test_session_extension_capped_at_four_hours(tmp_path: Path) -> None:
    session = _create_session(tmp_path)
    now = datetime.now(timezone.utc)
    created = now - timedelta(hours=3, minutes=50)
    upload_manager._session.created_at = created
    upload_manager._session.expires_at = now + timedelta(minutes=5)
    _upload(session, "IMG_1.JPG", b"\xff\xd8x")
    expires = _expires_at()
    assert abs((expires - (created + timedelta(hours=4))).total_seconds()) < 2
    assert expires < now + timedelta(minutes=11)


# -- free-space guard ------------------------------------------------------------------

_Usage = namedtuple("_Usage", ["total", "used", "free"])
MB = 1024 * 1024


def _mock_free(monkeypatch, free_bytes: int) -> None:
    monkeypatch.setattr(
        shutil, "disk_usage", lambda path: _Usage(10**12, 10**12 - free_bytes, free_bytes)
    )


def test_free_space_thresholds(tmp_path: Path, monkeypatch) -> None:
    _mock_free(monkeypatch, 600 * MB)
    assert check_free_space(tmp_path) == (None, 600 * MB)
    _mock_free(monkeypatch, 500 * MB)
    assert check_free_space(tmp_path)[0] is None  # warn only below 500 MB
    _mock_free(monkeypatch, 500 * MB - 1)
    warning, free = check_free_space(tmp_path)
    assert warning and "Low disk space" in warning and free == 500 * MB - 1
    _mock_free(monkeypatch, 50 * MB)
    assert check_free_space(tmp_path)[0] is not None  # warns, does not block
    _mock_free(monkeypatch, 50 * MB - 1)
    with pytest.raises(DeviceError) as excinfo:
        check_free_space(tmp_path)
    assert excinfo.value.status_code == 507


def test_free_space_warning_and_block_on_session_create(tmp_path: Path, monkeypatch) -> None:
    _mock_free(monkeypatch, 100 * MB)
    session = _create_session(tmp_path)
    assert session["warning"] and "100 MB" in session["warning"]
    assert session["free_bytes"] == 100 * MB
    # Warning persists on status polls for the UI.
    assert client.get("/api/upload-session").json()["warning"] == session["warning"]

    _mock_free(monkeypatch, 10 * MB)
    res = client.post(
        "/api/upload-session", json={"destination": str(tmp_path / "other")}
    )
    assert res.status_code == 507, res.text
    assert res.json()["error"]["code"] == "destination_disk_full"
    assert "50 MB" in res.json()["error"]["message"]


def _one_photo_id() -> str:
    page = client.get(
        f"/api/devices/{MOCK_DEVICE_ID}/photos", params={"kind": "photo", "limit": 1}
    ).json()
    return page["items"][0]["id"]


def _wait_job(job_id: str, timeout: float = 30.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/save-jobs/{job_id}").json()
        if job["state"] != "running":
            return job
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not finish: {job}")


def test_free_space_warning_and_block_on_save_create(tmp_path: Path, monkeypatch) -> None:
    item_id = _one_photo_id()
    _mock_free(monkeypatch, 100 * MB)
    res = client.post(
        f"/api/devices/{MOCK_DEVICE_ID}/save",
        json={"item_ids": [item_id], "destination": str(tmp_path / "out")},
    )
    assert res.status_code == 200, res.text
    assert res.json()["warning"] and "100 MB" in res.json()["warning"]
    assert res.json()["free_bytes"] == 100 * MB
    job = _wait_job(res.json()["job_id"])
    assert job["state"] == "completed"
    assert job["warning"] == res.json()["warning"]

    _mock_free(monkeypatch, 10 * MB)
    res = client.post(
        f"/api/devices/{MOCK_DEVICE_ID}/save",
        json={"item_ids": [item_id], "destination": str(tmp_path / "out2")},
    )
    assert res.status_code == 507, res.text
    assert res.json()["error"]["code"] == "destination_disk_full"


# -- recent destinations -----------------------------------------------------------------


def test_recent_destinations_save_and_wifi_capped_at_five(tmp_path: Path) -> None:
    assert client.get("/api/settings").json()["recent_destinations"] == []

    _create_session(tmp_path, dest="a")
    _create_session(tmp_path, dest="b")
    _create_session(tmp_path, dest="a")  # repeat moves to front, no duplicate
    settings = client.get("/api/settings").json()
    assert settings["recent_destinations"] == [str(tmp_path / "a"), str(tmp_path / "b")]

    # Cable save destinations join the same list.
    res = client.post(
        f"/api/devices/{MOCK_DEVICE_ID}/save",
        json={"item_ids": [_one_photo_id()], "destination": str(tmp_path / "c")},
    )
    assert res.status_code == 200, res.text
    _wait_job(res.json()["job_id"])
    settings = client.get("/api/settings").json()
    assert settings["recent_destinations"] == [
        str(tmp_path / "c"),
        str(tmp_path / "a"),
        str(tmp_path / "b"),
    ]

    for name in ("d", "e", "f", "g"):
        _create_session(tmp_path, dest=name)
    settings = client.get("/api/settings").json()
    assert settings["recent_destinations"] == [
        str(tmp_path / name) for name in ("g", "f", "e", "d", "c")
    ]



def test_recent_destinations_legacy_settings_file(tmp_path: Path) -> None:
    import json

    from backend.settings_store import SettingsStore

    path = tmp_path / "settings.json"
    # Pre-recents settings file: the remembered destination seeds the list.
    path.write_text(json.dumps({"destination": "/pics/old"}), encoding="utf-8")
    assert SettingsStore(path).load()["recent_destinations"] == ["/pics/old"]
    # An explicit empty list stays empty (destination may be the suggestion).
    path.write_text(
        json.dumps({"destination": "/pics/suggested", "recent_destinations": []}),
        encoding="utf-8",
    )
    assert SettingsStore(path).load()["recent_destinations"] == []
