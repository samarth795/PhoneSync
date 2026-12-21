"""Dedupe index, filename templates, diagnostics, share/clipboard,
screenshot heuristic."""

import hashlib
import io
import logging
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ["PHONESYNC_MOCK"] = "1"

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import backend.app as app_module
import backend.save_service as save_service
import backend.share_service as share_service
from backend.app import app, upload_manager
from backend.devices.mock import MOCK_DEVICE_ID
from backend.filename_template import (
    render_filename,
    render_stem,
    sanitize_stem,
    validate_filename_template,
)
from backend.import_index import ImportIndex, wifi_item_key
from backend.screenshot import is_screenshot

client = TestClient(app)
client.__enter__()
lan_client = TestClient(app, client=("192.168.1.50", 12345))

LOCAL_DT = datetime(2024, 3, 15, 10, 20, 30).astimezone()
STAMP_MS = LOCAL_DT.timestamp() * 1000


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch):
    app_module.settings_store.path = tmp_path / "settings.json"
    app_module.import_index.path = tmp_path / "import_index.db"
    monkeypatch.setattr(upload_manager, "_detect_lan_ip", lambda: "192.168.1.20")
    upload_manager.revoke()
    upload_manager._failures.clear()
    upload_manager._lockouts.clear()
    app_module.registry.providers[0].deleted.clear()
    yield
    upload_manager.revoke()


def _items(kind: str = "photo", limit: int = 50) -> list[dict]:
    page = client.get(
        f"/api/devices/{MOCK_DEVICE_ID}/photos",
        params={"kind": kind, "limit": limit},
    ).json()
    return page["items"]


def _wait_job(job_id: str, timeout: float = 30.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/save-jobs/{job_id}").json()
        if job["state"] != "running":
            return job
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not finish: {job}")


def _save(item_ids: list[str], destination: Path, **overrides) -> dict:
    payload = {"item_ids": item_ids, "destination": str(destination)}
    payload.update(overrides)
    res = client.post(f"/api/devices/{MOCK_DEVICE_ID}/save", json=payload)
    assert res.status_code == 200, res.text
    return _wait_job(res.json()["job_id"])


def _create_session(tmp_path: Path, options: dict | None = None) -> dict:
    payload: dict = {"destination": str(tmp_path / "inbox")}
    if options is not None:
        payload["options"] = options
    res = client.post("/api/upload-session", json=payload)
    assert res.status_code == 200, res.text
    return res.json()


def _upload(session: dict, filename: str, data: bytes) -> dict:
    res = lan_client.post(
        "/api/upload/files",
        headers={"X-Upload-Token": session["token"]},
        files={"file": (filename, data, "application/octet-stream")},
        data={"last_modified": str(STAMP_MS)},
    )
    assert res.status_code == 200, res.text
    return res.json()


def _index_keys(device_id: str) -> list[str]:
    res = client.get("/api/import-index", params={"device_id": device_id})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["count"] == len(body["imported_keys"])
    assert body["device_id"] == device_id
    return body["imported_keys"]


# -- filename templates (unit) -------------------------------------------------


def test_template_tokens_and_extension_kept() -> None:
    when = datetime(2024, 3, 15, 10, 20, 30).astimezone()
    assert render_filename("{original}", "IMG_0001.HEIC", when=when) == "IMG_0001.HEIC"
    assert (
        render_filename("{date}_{time}_{index}_{original}", "IMG_0001.HEIC",
                        when=when, index=7)
        == "2024-03-15_102030_007_IMG_0001.HEIC"
    )
    assert render_filename("Trip {index}", "a.JPG", when=when, index=1000) == "Trip 1000.JPG"
    assert render_stem("{index}", "x", when=when, index=1) == "001"


@pytest.mark.parametrize(
    "bad", ["{foo}", "{}", "{original", "original}", "", "   ", "{ORIGINAL}", "{{original}}"]
)
def test_template_invalid_rejected(bad: str) -> None:
    with pytest.raises(ValueError):
        validate_filename_template(bad)


def test_template_sanitize_and_cap() -> None:
    when = datetime(2024, 1, 1).astimezone()
    rendered = render_filename('a<b>c:d"e/f\\g|h?i*j\x01k', "IMG_1.JPG", when=when)
    assert rendered == "a_b_c_d_e_f_g_h_i_j_k.JPG"
    assert sanitize_stem("name...   ") == "name"
    assert sanitize_stem("...") == "file"
    long_stem = render_stem("{original}" * 30, "IMG_0001", when=when)
    assert len(long_stem) == 120


# -- filename templates (API) ----------------------------------------------------


def test_save_filename_template_and_collision(tmp_path: Path) -> None:
    photos = [i for i in _items() if i["extension"] == "heic"][:2]
    dest = tmp_path / "out"
    job = _save(
        [p["id"] for p in photos], dest,
        filename_template="{date}_{index}_{original}",
    )
    assert job["saved"] == 2 and job["failed"] == 0
    for position, photo in enumerate(photos, start=1):
        date = datetime.fromisoformat(photo["modified_at"]).astimezone().strftime("%Y-%m-%d")
        stem = Path(photo["name"]).stem
        assert (dest / f"{date}_{position:03d}_{stem}.HEIC").is_file()

    # A literal-only template collides; " (1)" suffixes still apply.
    job = _save([p["id"] for p in photos], tmp_path / "trip",
                filename_template="Trip", skip_existing=False)
    assert job["saved"] == 2
    assert (tmp_path / "trip" / "Trip.HEIC").is_file()
    assert (tmp_path / "trip" / "Trip (1).HEIC").is_file()


def test_invalid_template_422_save_and_wifi(tmp_path: Path) -> None:
    photo = _items(limit=1)[0]
    res = client.post(
        f"/api/devices/{MOCK_DEVICE_ID}/save",
        json={"item_ids": [photo["id"]], "destination": str(tmp_path),
              "filename_template": "{nope}"},
    )
    assert res.status_code == 422, res.text
    res = client.post(
        "/api/upload-session",
        json={"destination": str(tmp_path / "inbox"),
              "options": {"filename_template": "{nope}"}},
    )
    assert res.status_code == 422, res.text


def test_wifi_filename_template_index_and_naming(tmp_path: Path) -> None:
    session = _create_session(tmp_path, {"filename_template": "{index}-{original}"})
    assert session["options"]["filename_template"] == "{index}-{original}"
    assert _upload(session, "IMG_0001.JPG", b"\xff\xd8one")["name"] == "001-IMG_0001.JPG"
    assert _upload(session, "IMG_0002.JPG", b"\xff\xd8two")["name"] == "002-IMG_0002.JPG"

    # naming=datetime decides the base stem; {original} is that stem.
    session = _create_session(
        tmp_path, {"naming": "datetime", "filename_template": "{original}_{index}"}
    )
    result = _upload(session, "IMG_0009.JPG", b"\xff\xd8nine")
    assert result["name"] == "IMG_20240315_102030_001.JPG"


# -- dedupe index (unit) ----------------------------------------------------------


def test_import_index_unit_and_env_override(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PHONESYNC_INDEX_DB", str(tmp_path / "env.db"))
    assert ImportIndex().path == tmp_path / "env.db"

    index = ImportIndex(tmp_path / "idx.db")
    assert index.imported_keys("dev1") == []
    assert index.record(device_id="dev1", item_key="k1", name="a.HEIC", size=3,
                        sha256="abc", destination="/x/a.HEIC", source="cable")
    # Upsert: same key, new destination.
    assert index.record(device_id="dev1", item_key="k1", name="a.HEIC", size=3,
                        sha256="abc", destination="/y/a.HEIC", source="cable")
    assert index.imported_keys("dev1") == ["k1"]
    assert index.is_imported("dev1", "k1")
    assert index.get("dev1", "k1")["destination"] == "/y/a.HEIC"
    assert wifi_item_key("IMG_1.JPG", 42) == hashlib.sha256(b"IMG_1.JPG\x0042").hexdigest()


# -- dedupe index (cable) -----------------------------------------------------------


def test_cable_save_records_index_and_skips_across_destinations(tmp_path: Path) -> None:
    photo = next(i for i in _items() if i["extension"] == "heic")
    job = _save([photo["id"]], tmp_path / "first")
    assert job["saved"] == 1
    assert _index_keys(MOCK_DEVICE_ID) == [photo["id"]]

    row = app_module.import_index.get(MOCK_DEVICE_ID, photo["id"])
    saved = tmp_path / "first" / photo["name"]
    assert row["source"] == "cable"
    assert row["name"] == photo["name"]
    assert row["size"] == photo["size_bytes"]
    assert row["destination"] == str(saved)
    assert row["sha256"] == hashlib.sha256(saved.read_bytes()).hexdigest()
    assert row["imported_at"]

    # skip_existing consults the index even when the destination changed.
    job = _save([photo["id"]], tmp_path / "second")
    assert job["skipped"] == 1 and job["saved"] == 0
    assert not (tmp_path / "second" / photo["name"]).exists()

    # skip_existing=False saves again to the new destination.
    job = _save([photo["id"]], tmp_path / "second", skip_existing=False)
    assert job["saved"] == 1
    assert (tmp_path / "second" / photo["name"]).is_file()


def test_jpg_only_save_not_recorded_and_live_companion_key(tmp_path: Path) -> None:
    photo = next(i for i in _items() if i["extension"] == "heic")
    job = _save([photo["id"]], tmp_path / "jpg", format="jpg")
    assert job["saved"] == 1
    assert _index_keys(MOCK_DEVICE_ID) == []

    live = _items("live_photo", limit=1)[0]
    job = _save([live["id"]], tmp_path / "live")
    assert job["saved"] == 1
    assert set(_index_keys(MOCK_DEVICE_ID)) == {live["id"], f"{live['id']}:companion"}


def test_delete_after_only_verified(tmp_path: Path) -> None:
    provider = app_module.registry.providers[0]
    photo = next(i for i in _items() if i["extension"] == "heic")

    # Unverified: same name+size already at destination, different bytes.
    dest = tmp_path / "preexisting"
    dest.mkdir()
    (dest / photo["name"]).write_bytes(b"x" * photo["size_bytes"])
    job = _save([photo["id"]], dest, delete_after=True)
    assert job["skipped"] == 1
    assert provider.deleted == []
    assert any("not checksum-verified" in e for e in job["errors"])
    assert _index_keys(MOCK_DEVICE_ID) == []

    # Verified this job: deleted from the phone.
    job = _save([photo["id"]], tmp_path / "fresh", delete_after=True)
    assert job["saved"] == 1 and job["deleted"] == 1
    assert provider.deleted == [photo["path"]]

    # Verified in a previous import (index skip): still deletable.
    provider.deleted.clear()
    job = _save([photo["id"]], tmp_path / "elsewhere", delete_after=True)
    assert job["skipped"] == 1 and job["deleted"] == 1
    assert provider.deleted == [photo["path"]]


def test_checksum_mismatch_fails_and_never_imports_or_deletes(
    tmp_path: Path, monkeypatch
) -> None:
    photo = next(i for i in _items() if i["extension"] == "heic")
    monkeypatch.setattr(save_service, "sha256_file", lambda path: "0" * 64)
    job = _save([photo["id"]], tmp_path / "out", delete_after=True)
    assert job["failed"] == 1 and job["saved"] == 0 and job["deleted"] == 0
    assert any("Checksum verification failed" in e for e in job["errors"])
    assert not (tmp_path / "out" / photo["name"]).exists()
    assert _index_keys(MOCK_DEVICE_ID) == []
    assert app_module.registry.providers[0].deleted == []


# -- dedupe index (Wi-Fi) --------------------------------------------------------------


def test_wifi_receive_records_index(tmp_path: Path) -> None:
    session = _create_session(tmp_path)
    data = b"\xff\xd8wifi-bytes"
    result = _upload(session, "IMG_7777.JPG", data)
    assert result["skipped"] is False
    key = wifi_item_key("IMG_7777.JPG", len(data))
    assert _index_keys("wifi") == [key]
    row = app_module.import_index.get("wifi", key)
    assert row["source"] == "wifi"
    assert row["sha256"] == hashlib.sha256(data).hexdigest()
    assert row["destination"] == str(tmp_path / "inbox" / "IMG_7777.JPG")

    # Omitting device_id returns all keys.
    body = client.get("/api/import-index").json()
    assert body["device_id"] is None
    assert key in body["imported_keys"] and body["count"] == len(body["imported_keys"])


def test_wifi_jpg_only_not_recorded_both_records_original(tmp_path: Path) -> None:
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), (1, 2, 3)).save(buf, format="PNG")
    png = buf.getvalue()

    session = _create_session(tmp_path, {"format": "jpg"})
    _upload(session, "pic.PNG", png)
    assert _index_keys("wifi") == []

    session = _create_session(tmp_path, {"format": "both"})
    _upload(session, "pic2.PNG", png)
    assert _index_keys("wifi") == [wifi_item_key("pic2.PNG", len(png))]


# -- diagnostics -------------------------------------------------------------------------


def test_diagnostics_shape_counts_and_log_scrub(tmp_path: Path) -> None:
    _items(limit=5)  # populate the RAM library index
    client.post("/api/settings", json={"destination": str(tmp_path / "pics")})
    logging.getLogger("phonesync.test").info(
        "diagnostics probe under %s/Pictures/secret", Path.home()
    )
    res = client.get("/api/diagnostics")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["app_version"] == "1.1.0"
    assert isinstance(body["os"], str) and body["os"]
    assert body["python"][0].isdigit()
    assert body["devices"][0]["id"] == MOCK_DEVICE_ID
    assert body["devices"][0]["status"] == "connected"
    counts = body["library_counts"][MOCK_DEVICE_ID]
    assert counts["total"] > 200
    assert counts["photo"] + counts["video"] + counts["live_photo"] == counts["total"]
    assert counts["screenshots"] > 0
    assert body["destination"] == str(tmp_path / "pics")
    assert isinstance(body["free_space"], int) and body["free_space"] > 0
    assert isinstance(body["log_tail"], list) and len(body["log_tail"]) <= 100
    probe = [line for line in body["log_tail"] if "diagnostics probe" in line]
    assert probe and "~/Pictures/secret" in probe[-1]
    assert str(Path.home()) not in probe[-1]


def test_lan_cannot_reach_diagnostics_index_or_desktop_share(tmp_path: Path) -> None:
    _create_session(tmp_path)
    for method, path in [
        ("GET", "/api/diagnostics"),
        ("GET", "/api/import-index"),
        ("GET", "/api/share/files"),
        ("POST", "/api/share/files"),
        ("DELETE", "/api/share/files/abc"),
        ("GET", "/api/share/text"),
        ("POST", "/api/share/text"),
    ]:
        res = lan_client.request(method, path)
        assert res.status_code == 403, (method, path, res.status_code)


# -- screenshot heuristic ------------------------------------------------------------------


def test_screenshot_heuristic_unit() -> None:
    assert is_screenshot("IMG_0001.PNG", "png")
    assert is_screenshot("Screenshot 2024-03-15 at 10.20.30.png", "png")
    assert is_screenshot("Screen Shot 2024-03-15.png", "png")
    assert is_screenshot("random.png", "png", width=1290, height=2796)
    assert is_screenshot("random.png", "png", width=2796, height=1290)  # landscape
    assert not is_screenshot("IMG_0001.HEIC", "heic")
    assert not is_screenshot("IMG_0001.JPG", "jpg", width=1290, height=2796)
    assert not is_screenshot("holiday.png", "png")
    assert not is_screenshot("holiday.png", "png", width=800, height=600)


def test_screenshot_flag_in_photos_listing() -> None:
    items = _items(limit=200)
    assert all(isinstance(i["is_screenshot"], bool) for i in items)
    pngs = [i for i in items if i["extension"] == "png"]
    assert pngs and all(i["is_screenshot"] for i in pngs)
    assert all(i["width"] == 1290 and i["height"] == 2796 for i in pngs)
    others = [i for i in items if i["extension"] in ("heic", "jpg")]
    assert others and not any(i["is_screenshot"] for i in others)


# -- share + clipboard ------------------------------------------------------------------------


def test_share_files_desktop_to_phone(tmp_path: Path) -> None:
    # No session: desktop POST is a clear 409, GETs are empty.
    res = client.post("/api/share/files",
                      files={"file": ("a.txt", b"hi", "text/plain")})
    assert res.status_code == 409, res.text
    assert res.json()["error"]["code"] == "share_no_session"
    assert client.get("/api/share/files").json() == {"files": []}
    assert client.get("/api/share/text").json() == {"desktop": None, "phone": None}

    session = _create_session(tmp_path)
    res = client.post(
        "/api/share/files",
        files={"file": ("../../notes.txt", b"hello phone", "text/plain")},
    )
    assert res.status_code == 200, res.text
    shared = res.json()
    assert shared["name"] == "notes.txt"  # traversal stripped
    assert shared["size"] == len(b"hello phone")
    assert shared["content_type"] == "text/plain"
    assert client.get("/api/share/files").json()["files"] == [shared]

    headers = {"X-Upload-Token": session["token"]}
    phone_list = lan_client.get("/api/upload/share", headers=headers)
    assert phone_list.status_code == 200
    assert phone_list.json()["files"] == [shared]

    download = lan_client.get(f"/api/upload/share/{shared['id']}", headers=headers)
    assert download.status_code == 200
    assert download.content == b"hello phone"
    assert "notes.txt" in download.headers["content-disposition"]

    # Token required; short code also works like other phone endpoints.
    assert lan_client.get("/api/upload/share").status_code == 401
    assert lan_client.get(
        "/api/upload/share", params={"token": session["short_code"]}
    ).status_code == 200

    # Delete removes it for the phone too; unknown id is 404.
    assert client.delete(f"/api/share/files/{shared['id']}").json() == {
        "deleted": True, "id": shared["id"],
    }
    assert lan_client.get(
        f"/api/upload/share/{shared['id']}", headers=headers
    ).status_code == 404
    assert client.delete(f"/api/share/files/{shared['id']}").status_code == 404


def test_share_file_size_cap(tmp_path: Path, monkeypatch) -> None:
    _create_session(tmp_path)
    monkeypatch.setattr(share_service, "MAX_SHARE_FILE_BYTES", 4)
    res = client.post("/api/share/files",
                      files={"file": ("big.bin", b"12345", "application/octet-stream")})
    assert res.status_code == 413, res.text
    assert res.json()["error"]["code"] == "share_file_too_large"
    assert client.get("/api/share/files").json() == {"files": []}
    assert share_service.MAX_SHARE_FILE_BYTES == 4  # monkeypatched only


def test_share_text_both_directions(tmp_path: Path) -> None:
    session = _create_session(tmp_path)
    headers = {"X-Upload-Token": session["token"]}

    res = client.post("/api/share/text", json={"text": "from desktop"})
    assert res.status_code == 200, res.text
    assert res.json()["desktop"]["text"] == "from desktop"
    assert res.json()["phone"] is None

    phone_view = lan_client.get("/api/upload/text", headers=headers).json()
    assert phone_view["desktop"]["text"] == "from desktop"

    res = lan_client.post("/api/upload/text", headers=headers,
                          json={"text": "from phone"})
    assert res.status_code == 200, res.text
    desktop_view = client.get("/api/share/text").json()
    assert desktop_view["desktop"]["text"] == "from desktop"  # not overwritten
    assert desktop_view["phone"]["text"] == "from phone"
    assert desktop_view["phone"]["at"]

    # Empty text clears only that direction.
    lan_client.post("/api/upload/text", headers=headers, json={"text": ""})
    desktop_view = client.get("/api/share/text").json()
    assert desktop_view["phone"] is None
    assert desktop_view["desktop"]["text"] == "from desktop"

    assert lan_client.get("/api/upload/text").status_code == 401
    assert lan_client.post("/api/upload/text", json={"text": "x"}).status_code == 401


def test_share_cleared_on_revoke_replace_and_expiry(tmp_path: Path) -> None:
    session = _create_session(tmp_path)
    client.post("/api/share/files", files={"file": ("a.txt", b"hi", "text/plain")})
    client.post("/api/share/text", json={"text": "secret-ish"})
    assert client.delete("/api/upload-session").json() == {"revoked": True}
    assert client.get("/api/share/files").json() == {"files": []}
    assert client.get("/api/share/text").json() == {"desktop": None, "phone": None}
    assert lan_client.get(
        "/api/upload/share", headers={"X-Upload-Token": session["token"]}
    ).status_code == 401

    # Replacing the session clears the old share.
    _create_session(tmp_path)
    client.post("/api/share/files", files={"file": ("b.txt", b"hi", "text/plain")})
    _create_session(tmp_path)
    assert client.get("/api/share/files").json() == {"files": []}

    # Expiry clears on first sight (desktop poll or phone attempt).
    session = _create_session(tmp_path)
    client.post("/api/share/files", files={"file": ("c.txt", b"hi", "text/plain")})
    client.post("/api/share/text", json={"text": "later"})
    upload_manager._session.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    assert client.get("/api/share/files").json() == {"files": []}
    assert client.get("/api/share/text").json() == {"desktop": None, "phone": None}
    assert lan_client.get(
        "/api/upload/text", headers={"X-Upload-Token": session["token"]}
    ).status_code == 401
    # And sharing again needs a fresh session.
    assert client.post("/api/share/text", json={"text": "x"}).status_code == 409


def test_index_db_schema_columns(tmp_path: Path) -> None:
    photo = next(i for i in _items() if i["extension"] == "heic")
    _save([photo["id"]], tmp_path / "out")
    conn = sqlite3.connect(tmp_path / "import_index.db")
    try:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(imports)")]
    finally:
        conn.close()
    assert columns == [
        "device_id", "item_key", "name", "size", "sha256",
        "destination", "imported_at", "source",
    ]
