import asyncio
import errno
import io
import os
import runpy
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageFilter, ImageDraw

os.environ["PHONESYNC_MOCK"] = "1"
import backend.app as api
from backend.analysis import features
from backend.devices.mock import MOCK_DEVICE_ID as DEVICE
from backend.models import SaveRequest
from backend.save_service import SaveJobManager
from backend.errors import DeviceError

BASE = "/api/devices/" + DEVICE
lan = TestClient(api.app, client=("192.168.1.50", 12345))


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    monkeypatch.setattr(api.import_index, "path", tmp_path / "index.db")
    monkeypatch.setattr(api.settings_store, "path", tmp_path / "settings.json")
    monkeypatch.setattr(api.upload_manager, "_detect_lan_ip", lambda: "192.168.1.12")
    api.upload_manager.revoke()
    with TestClient(api.app) as c:
        yield c
    api.upload_manager.revoke()


def test_blur_and_low_detail():
    def scan(im):
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        return features(buf.getvalue())

    im = Image.new("L", (160, 160))
    assert not scan(im)["usable"]
    for x in range(0, 160, 32):
        ImageDraw.Draw(im).rectangle((x, 0, x + 15, 159), fill=255)
    assert not scan(im)["soft"]
    assert scan(im.filter(ImageFilter.GaussianBlur(4)))["soft"]


def test_restart_after_disk_full(desktop, tmp_path, monkeypatch):
    ids = [
        i["id"]
        for i in desktop.get(BASE + "/photos?kind=photo&limit=2").json()["items"]
    ]
    dest = tmp_path / "backup"
    req = SaveRequest(
        destination=str(dest),
        item_ids=ids,
        skip_existing=False,
        filename_template="{index}",
    )
    assert (
        len(
            desktop.post(BASE + "/rehearse", json=req.model_dump(mode="json")).json()[
                "files"
            ]
        )
        == 2
    )
    assert not dest.exists()

    async def run():
        def manager():
            return SaveJobManager(api.registry, api.settings_store, api.import_index)

        m = manager()
        write = m._write_output

        async def interrupted(job, item, *args):
            if item.id == ids[1]:
                raise OSError(errno.ENOSPC, "Full")
            return await write(job, item, *args)

        monkeypatch.setattr(m, "_write_output", interrupted)
        p = await m.start(DEVICE, req)
        await m._jobs[p.job_id].task
        (first,) = dest.iterdir()
        stamp = first.stat().st_mtime_ns
        m = manager()
        key = p.journal_id
        device, config, entries = m.journal.pending(key)
        assert not config.get("delete_after") and len(entries) == 1
        p = await m.resume(key)
        await m._jobs[p.job_id].task
        assert first.stat().st_mtime_ns == stamp and len(list(dest.iterdir())) == 2
        assert not list(dest.glob("*.part"))
        with pytest.raises(DeviceError):
            await m.resume(key)

    asyncio.run(run())


def session(c, tmp_path):
    return c.post(
        "/api/upload-session", json={"destination": str(tmp_path / "inbox")}
    ).json()["token"]


def test_grant_range_and_revoke(desktop, tmp_path):
    token = session(desktop, tmp_path)
    item = desktop.get(BASE + "/photos?kind=video&limit=1").json()["items"][0]
    body = {"session": token, "ids": [item["id"]], "private": False, "motion": False}
    assert lan.post(BASE + "/share", json=body).status_code == 403
    shared = desktop.post(BASE + "/share", json=body).json()["files"][0]
    url = "/api/upload/share/" + shared["id"]
    h = {"X-Upload-Token": token, "Range": "bytes=2-17"}
    assert lan.get(url).status_code >= 400
    r = lan.get(url, headers=h)
    assert r.status_code == 206 and len(r.content) == 16
    assert (
        lan.get(url, headers={**h, "Range": "bytes=9999999999999-"}).status_code == 416
    )
    new = session(desktop, tmp_path)
    assert lan.get(url, headers=h).status_code >= 400
    assert lan.get(url, headers={**h, "X-Upload-Token": new}).status_code >= 400
    assert desktop.post(BASE + "/share", json=body).status_code >= 400


def test_wifi_resume_collision_and_restore(desktop, tmp_path):
    info = {"name": "same.jpg", "size": 5}

    def plan(token, files):
        return lan.post(
            "/api/upload/plan", headers={"X-Upload-Token": token}, json={"files": files}
        ).json()["tickets"]

    def send(token, ticket, data):
        r = lan.post(
            "/api/upload/files",
            headers={"X-Upload-Token": token},
            data={"ticket": ticket},
            files={"file": ("same.jpg", data, "image/jpeg")},
        )
        assert r.status_code == 200, r.text

    token = session(desktop, tmp_path)
    tickets = plan(token, [info, info])
    send(token, tickets[0], b"hello")
    desktop.delete("/api/upload-session")
    assert lan.get("/api/transfers").status_code == 403
    (job,) = desktop.get("/api/transfers").json()
    assert job["remaining"] == 1
    url = "/api/transfers/" + job["id"]
    assert desktop.post(url + "/resume").is_success
    token = desktop.get("/api/upload-session").json()["token"]
    send(token, plan(token, [info])[0], b"world")
    assert {f.read_bytes() for f in (tmp_path / "inbox").rglob("*.jpg")} == {
        b"hello",
        b"world",
    }
    assert desktop.delete(url).is_success
    assert desktop.get("/api/transfers").json() == []
    assert desktop.post(url + "/restore").is_success
    assert desktop.get("/api/transfers").json()[0]["remaining"] == 0


def test_packaging_guards(tmp_path):
    build = runpy.run_path("packaging/build_bundles.py")
    for fn in (
        "require_windows_wheels",
        "verify_windows_site_packages",
        "verify_mac_site_packages",
    ):
        with pytest.raises(SystemExit):
            build[fn](tmp_path)
    build["copy_app"](tmp_path)
    assert not any(
        f.suffix in {".db", ".sqlite3", ".json", ".env", ".log"}
        for f in tmp_path.rglob("*")
    )


def test_private_export_strips_metadata():
    from backend.direct_share import clean_jpg

    data = io.BytesIO()
    exif = Image.Exif()
    exif[315] = "Fixture Artist"
    Image.new("RGB", (128, 128)).save(data, "JPEG", exif=exif)
    result = clean_jpg(data.getvalue())
    assert not Image.open(io.BytesIO(result)).getexif()
    assert b"Fixture Artist" not in result


def test_multiple_grants_expire(desktop, tmp_path):
    from datetime import datetime, timedelta, timezone

    token = session(desktop, tmp_path)
    ids = [
        i["id"]
        for i in desktop.get(BASE + "/photos?kind=photo&limit=2").json()["items"]
    ]
    response = desktop.post(
        BASE + "/share",
        json={"session": token, "ids": ids, "motion": False, "private": False},
    )
    assert len(response.json()["files"]) == 2
    url = "/api/upload/share"
    assert lan.get(url, headers={"X-Upload-Token": "wrong"}).status_code == 401
    headers = {"X-Upload-Token": token}
    assert len(lan.get(url, headers=headers).json()["files"]) == 2
    api.upload_manager.active_session().expires_at = datetime.now(
        timezone.utc
    ) - timedelta(minutes=1)
    assert lan.get(url, headers=headers).status_code == 401
    assert desktop.get("/api/share/files").json()["files"] == []


def test_publish_never_replaces(tmp_path):
    from backend.journal import publish

    target = tmp_path / "existing.jpg"
    part = tmp_path / "stage.part"
    target.write_bytes(b"safe")
    part.write_bytes(b"new")
    with pytest.raises(FileExistsError):
        publish(part, target)
    assert target.read_bytes() == b"safe"
