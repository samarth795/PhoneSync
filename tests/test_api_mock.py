import os

os.environ["PHONESYNC_MOCK"] = "1"

from fastapi.testclient import TestClient

from backend.app import app
from backend.devices.mock import MOCK_DEVICE_ID

client = TestClient(app)


def test_health_and_device_detection() -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["mock_mode"] is True

    devices = client.get("/api/devices")
    assert devices.status_code == 200
    assert devices.json()[0]["id"] == MOCK_DEVICE_ID
    assert devices.json()[0]["status"] == "connected"


def test_photo_listing_pages_and_filters() -> None:
    first = client.get(
        f"/api/devices/{MOCK_DEVICE_ID}/photos",
        params={"offset": 0, "limit": 25},
    )
    assert first.status_code == 200
    body = first.json()
    assert body["total"] > 200
    assert len(body["items"]) == 25
    assert body["next_offset"] == 25

    videos = client.get(
        f"/api/devices/{MOCK_DEVICE_ID}/photos",
        params={"kind": "video", "limit": 1000},
    )
    assert videos.status_code == 200
    assert videos.json()["items"]
    assert all(item["kind"] == "video" for item in videos.json()["items"])

    live = client.get(
        f"/api/devices/{MOCK_DEVICE_ID}/photos",
        params={"kind": "live_photo", "limit": 1000},
    )
    assert live.status_code == 200
    assert live.json()["items"]
    assert all(item["companion_path"] for item in live.json()["items"])


def test_thumbnail_and_preview_are_jpegs() -> None:
    page = client.get(
        f"/api/devices/{MOCK_DEVICE_ID}/photos", params={"kind": "photo", "limit": 1}
    ).json()
    item_id = page["items"][0]["id"]
    thumb = client.get(f"/api/devices/{MOCK_DEVICE_ID}/photos/{item_id}/thumbnail")
    assert thumb.status_code == 200
    assert thumb.headers["content-type"] == "image/jpeg"
    assert thumb.content[:2] == b"\xff\xd8"
    preview = client.get(f"/api/devices/{MOCK_DEVICE_ID}/photos/{item_id}/preview")
    assert preview.status_code == 200
    assert preview.content[:2] == b"\xff\xd8"


def test_video_preview_supports_range() -> None:
    page = client.get(
        f"/api/devices/{MOCK_DEVICE_ID}/photos", params={"kind": "video", "limit": 1}
    ).json()
    item = page["items"][0]
    res = client.get(
        f"/api/devices/{MOCK_DEVICE_ID}/photos/{item['id']}/preview",
        headers={"Range": "bytes=0-99"},
    )
    assert res.status_code == 206
    assert res.headers["content-range"].startswith("bytes 0-99/")
    assert len(res.content) == 100
