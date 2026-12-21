import os
import time

os.environ["PHONESYNC_MOCK"] = "1"
from fastapi.testclient import TestClient
from backend.app import app
from backend.idle_shutdown import Desktop
from backend.devices.mock import MOCK_DEVICE_ID
from backend.share_service import ShareStore


def test_timer():
    clock = Desktop()
    assert not clock.expired()
    clock.beat()
    clock.last -= 121
    assert clock.expired()
    clock.beat()
    assert not clock.expired()


def test_lan_restricted():
    client = TestClient(app, client=("192.168.1.5", 9123))
    for path in ("settings", "shutdown", "heartbeat", "desktop", "devices", "devices/x/save",
                 "devices/x/delete", "devices/x/photos/y/digest", "devices/x/photos/y/motion",
                 "diagnostics", "save-jobs/x", "share/text", "import-index"):
        for method in ("GET", "POST", "DELETE"):
            assert client.request(method, "/api/" + path).status_code == 403


def test_motion_and_hash():
    with TestClient(app) as client:
        url = f"/api/devices/{MOCK_DEVICE_ID}/photos"
        items = client.get(url).json()["items"]
        item = next(i for i in items if i["companion_path"])
        url += "/" + item["id"]
        response = client.get(url + "/motion", headers={"Range": "bytes=0-15"})
        assert response.status_code == 206 and len(response.content) == 16
        hashes = client.get(url + "/digest").json()["hashes"]
        assert len(hashes) == 2 and all(len(h) == 64 for h in hashes)
        assert client.get(url + "/digest").json()["hashes"] == hashes


def test_history():
    share = ShareStore()
    for i in range(12):
        share.set_text("desktop", str(i))
    assert len(share.history) == 10
    share.clear()
    assert not share.history
