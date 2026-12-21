import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ["PHONESYNC_MOCK"] = "1"

import pytest
from fastapi.testclient import TestClient

import backend.app as app_module
from backend.app import app, upload_manager
from backend.devices.mock import MOCK_DEVICE_ID

client = TestClient(app)
client.__enter__()
# A client that looks like another device on the LAN.
lan_client = TestClient(app, client=("192.168.1.50", 12345))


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


def _create_session(tmp_path: Path) -> dict:
    res = client.post("/api/upload-session", json={"destination": str(tmp_path / "inbox")})
    assert res.status_code == 200, res.text
    return res.json()


def test_session_create_status_revoke(tmp_path: Path) -> None:
    session = _create_session(tmp_path)
    assert session["active"] is True
    assert len(session["short_code"]) == 6 and session["short_code"].isdigit()
    assert session["url"].startswith("http://192.168.1.20:")
    assert "/upload?token=" in session["url"]
    assert len(session["token"]) >= 22  # 128-bit urlsafe

    status = client.get("/api/upload-session").json()
    assert status["active"] is True
    assert status["received_count"] == 0

    # Creating a second session revokes the first token.
    second = _create_session(tmp_path)
    assert second["token"] != session["token"]
    stale = lan_client.get("/api/upload/session-info", params={"token": session["token"]})
    assert stale.status_code == 401

    assert client.delete("/api/upload-session").json() == {"revoked": True}
    assert client.get("/api/upload-session").json()["active"] is False


def test_upload_success_skip_rename_and_mtime(tmp_path: Path) -> None:
    session = _create_session(tmp_path)
    headers = {"X-Upload-Token": session["token"]}
    stamp_ms = 1_700_000_000_000

    first = lan_client.post(
        "/api/upload/files",
        headers=headers,
        files={"file": ("IMG_0001.JPG", b"\xff\xd8hello", "image/jpeg")},
        data={"last_modified": str(stamp_ms)},
    )
    assert first.status_code == 200, first.text
    assert first.json()["skipped"] is False
    saved = tmp_path / "inbox" / "IMG_0001.JPG"
    assert saved.read_bytes() == b"\xff\xd8hello"
    assert abs(saved.stat().st_mtime - stamp_ms / 1000) < 2

    # Same name + size -> skipped, no duplicate.
    again = lan_client.post(
        "/api/upload/files",
        headers=headers,
        files={"file": ("IMG_0001.JPG", b"\xff\xd8hello", "image/jpeg")},
    )
    assert again.json()["skipped"] is True
    assert not (tmp_path / "inbox" / "IMG_0001 (1).JPG").exists()

    # Same name, different size -> renamed.
    renamed = lan_client.post(
        "/api/upload/files",
        headers=headers,
        files={"file": ("IMG_0001.JPG", b"\xff\xd8different!", "image/jpeg")},
    )
    assert renamed.json()["name"] == "IMG_0001 (1).JPG"
    assert (tmp_path / "inbox" / "IMG_0001 (1).JPG").exists()

    status = client.get("/api/upload-session").json()
    assert status["received_count"] == 3
    assert [r["skipped"] for r in status["received"]] == [False, True, False]


def test_short_code_works_and_wrong_token_rejected(tmp_path: Path) -> None:
    session = _create_session(tmp_path)
    info = lan_client.get("/api/upload/session-info", params={"token": session["short_code"]})
    assert info.status_code == 200
    assert info.json()["destination_name"] == "inbox"

    wrong = lan_client.get("/api/upload/session-info", params={"token": "wrong-token"})
    assert wrong.status_code == 401
    no_token = lan_client.post(
        "/api/upload/files",
        files={"file": ("IMG_2.JPG", b"x", "image/jpeg")},
    )
    assert no_token.status_code == 401


def test_expired_session_rejected(tmp_path: Path) -> None:
    session = _create_session(tmp_path)
    upload_manager._session.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    res = lan_client.get("/api/upload/session-info", params={"token": session["token"]})
    assert res.status_code == 401
    assert "expired" in res.json()["error"]["message"].lower()
    assert client.get("/api/upload-session").json()["active"] is False


def test_extension_allowlist_and_traversal_sanitized(tmp_path: Path) -> None:
    session = _create_session(tmp_path)
    headers = {"X-Upload-Token": session["token"]}

    bad = lan_client.post(
        "/api/upload/files",
        headers=headers,
        files={"file": ("evil.exe", b"MZ", "application/octet-stream")},
    )
    assert bad.status_code == 422

    traversal = lan_client.post(
        "/api/upload/files",
        headers=headers,
        files={"file": ("../../etc/IMG_9.HEIC", b"heic-bytes", "image/heic")},
    )
    assert traversal.status_code == 200, traversal.text
    assert traversal.json()["name"] == "IMG_9.HEIC"
    assert (tmp_path / "inbox" / "IMG_9.HEIC").exists()
    assert not (tmp_path / "etc").exists()


def test_lan_clients_cannot_reach_library_apis(tmp_path: Path) -> None:
    _create_session(tmp_path)
    for method, path in [
        ("GET", "/api/devices"),
        ("GET", "/api/settings"),
        ("GET", "/api/health"),
        ("GET", "/"),
        ("POST", "/api/upload-session"),
        ("DELETE", "/api/upload-session"),
        ("GET", "/api/upload-session"),
        ("POST", "/api/pick-folder"),
        ("GET", "/docs"),
    ]:
        res = lan_client.request(method, path)
        assert res.status_code == 403, (method, path, res.status_code)
    # But the upload page itself is reachable from the LAN.
    assert lan_client.get("/upload").status_code == 200


def test_rate_limit_locks_out_after_repeated_failures(tmp_path: Path) -> None:
    _create_session(tmp_path)
    for _ in range(10):
        res = lan_client.get("/api/upload/session-info", params={"token": "nope"})
        assert res.status_code == 401
    locked = lan_client.get("/api/upload/session-info", params={"token": "nope"})
    assert locked.status_code == 429


def test_settings_round_trip_and_photo_info(tmp_path: Path) -> None:
    updated = client.post(
        "/api/settings",
        json={
            "destination": str(tmp_path / "pics"),
            "structure": "year_month",
            "format": "both",
            "theme": "dark",
            "thumbnail_size": 200,
        },
    )
    assert updated.status_code == 200, updated.text
    body = client.get("/api/settings").json()
    assert body["structure"] == "year_month"
    assert body["format"] == "both"
    assert body["theme"] == "dark"
    assert body["thumbnail_size"] == 200

    page = client.get(
        f"/api/devices/{MOCK_DEVICE_ID}/photos", params={"kind": "photo", "limit": 1}
    ).json()
    item_id = page["items"][0]["id"]
    info = client.get(f"/api/devices/{MOCK_DEVICE_ID}/photos/{item_id}/info")
    assert info.status_code == 200, info.text
    assert info.json()["width"] == 1200
    assert info.json()["has_location"] is False


def test_reconnect_after_stale_session(tmp_path):
    previous = _create_session(tmp_path)
    for _ in range(12):
        lan_client.get("/api/upload/session-info", params={"token": "wrong"})
    fresh = _create_session(tmp_path)
    assert lan_client.get("/api/upload/session-info", params={"token": previous["token"]}).status_code == 401
    response = lan_client.get("/api/upload/session-info", params={"token": fresh["short_code"]})
    assert response.status_code == 200
    assert client.get("/api/upload-session").json()["phone_active"]


def test_reconnect_wrong_guesses_only(tmp_path):
    def check(value):
        return lan_client.get("/api/upload/session-info", headers={"X-Upload-Token": value}).status_code

    assert check("missing") == 401
    assert not upload_manager._failures
    retired = _create_session(tmp_path)
    upload_manager._session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert check(retired["token"]) == check("guess") == 401
    assert not upload_manager._failures
    current = _create_session(tmp_path)
    for _ in range(12):
        assert check(retired["token"]) == 401
    assert not upload_manager._failures
    for key in ("short_code", "token"):
        for _ in range(10):
            assert check("wrong") == 401
        assert check("wrong") == 429
        assert check(current[key]) == 200
        assert not upload_manager._lockouts and not upload_manager._failures
