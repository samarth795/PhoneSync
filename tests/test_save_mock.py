import os
import time
from pathlib import Path

os.environ["PHONESYNC_MOCK"] = "1"

import pytest
from fastapi.testclient import TestClient

import backend.app as app_module
from backend.app import app
from backend.devices.mock import MOCK_DEVICE_ID

# Context-managed so the portal (and background save tasks) stay alive
# between requests, exactly like the real uvicorn server.
client = TestClient(app)
client.__enter__()


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path: Path):
    app_module.settings_store.path = tmp_path / "settings.json"
    app_module.import_index.path = tmp_path / "import_index.db"
    yield


def _items(kind: str, limit: int = 50) -> list[dict]:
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


def _start(item_ids: list[str], destination: Path, **overrides) -> dict:
    payload = {"item_ids": item_ids, "destination": str(destination)}
    payload.update(overrides)
    res = client.post(f"/api/devices/{MOCK_DEVICE_ID}/save", json=payload)
    assert res.status_code == 200, res.text
    return _wait_job(res.json()["job_id"])


def test_save_original_and_skip_existing(tmp_path: Path) -> None:
    photos = [i for i in _items("photo") if i["extension"] == "heic"][:2]
    dest = tmp_path / "out"
    job = _start([i["id"] for i in photos], dest)
    assert job["state"] == "completed"
    assert job["saved"] == 2 and job["failed"] == 0
    for item in photos:
        saved = dest / item["name"]
        assert saved.is_file()
        assert saved.stat().st_size == item["size_bytes"]

    again = _start([i["id"] for i in photos], dest)
    assert again["skipped"] == 2 and again["saved"] == 0

    renamed = _start([photos[0]["id"]], dest, skip_existing=False)
    assert renamed["saved"] == 1
    stem = Path(photos[0]["name"]).stem
    assert (dest / f"{stem} (1).HEIC").is_file()


def test_save_jpg_conversion_and_both(tmp_path: Path) -> None:
    photo = next(i for i in _items("photo") if i["extension"] == "heic")
    stem = Path(photo["name"]).stem

    job = _start([photo["id"]], tmp_path / "jpg", format="jpg")
    assert job["saved"] == 1
    converted = tmp_path / "jpg" / f"{stem}.JPG"
    assert converted.read_bytes()[:2] == b"\xff\xd8"

    job = _start([photo["id"]], tmp_path / "both", format="both")
    assert job["saved"] == 1
    assert (tmp_path / "both" / photo["name"]).is_file()
    assert (tmp_path / "both" / f"{stem}.JPG").is_file()


def test_save_year_month_structure_and_live_photo(tmp_path: Path) -> None:
    live = _items("live_photo", limit=1)[0]
    job = _start([live["id"]], tmp_path, structure="year_month")
    assert job["saved"] == 1
    saved = list(tmp_path.rglob("*.*"))
    names = {path.name for path in saved}
    assert live["name"] in names
    assert Path(live["companion_path"]).name in names
    for path in saved:
        assert len(path.parent.parts) >= 2  # YYYY/MM nesting exists

    still_only = _start(
        [live["id"]], tmp_path / "still", live_photo="still", format="jpg"
    )
    assert still_only["saved"] == 1
    still_names = {p.name for p in (tmp_path / "still").iterdir()}
    assert still_names == {f"{Path(live['name']).stem}.JPG"}


def test_save_validation_and_settings_round_trip(tmp_path: Path) -> None:
    photo = _items("photo", limit=1)[0]
    bad = client.post(
        f"/api/devices/{MOCK_DEVICE_ID}/save",
        json={"item_ids": [photo["id"]], "destination": "relative/path"},
    )
    assert bad.status_code == 422

    missing = client.post(
        f"/api/devices/{MOCK_DEVICE_ID}/save",
        json={"item_ids": ["does-not-exist"], "destination": str(tmp_path)},
    )
    assert missing.status_code == 404

    before = client.get("/api/settings").json()
    assert before["suggested_destination"].endswith("Pictures/PhoneSync")

    dest = tmp_path / "remembered"
    _start([photo["id"]], dest, format="jpg", structure="year_month", delete_after=True)
    after = client.get("/api/settings").json()
    assert after["destination"] == str(dest)
    assert after["format"] == "jpg"
    assert after["structure"] == "year_month"
    # delete_after is never persisted as a remembered default.
    assert "delete_after" not in after


def test_cancel_save_job(tmp_path: Path) -> None:
    videos = _items("video", limit=20)
    res = client.post(
        f"/api/devices/{MOCK_DEVICE_ID}/save",
        json={
            "item_ids": [v["id"] for v in videos],
            "destination": str(tmp_path / "cancel"),
        },
    )
    assert res.status_code == 200
    job_id = res.json()["job_id"]
    cancelled = client.post(f"/api/save-jobs/{job_id}/cancel")
    assert cancelled.status_code == 200
    job = _wait_job(job_id)
    assert job["state"] == "cancelled"
    assert job["done"] < job["total"]
    assert not list((tmp_path / "cancel").rglob("*.part"))
