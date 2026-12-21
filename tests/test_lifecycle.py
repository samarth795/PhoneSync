"""Desktop lifecycle, including real launcher reuse without opening a GUI."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

os.environ["PHONESYNC_MOCK"] = "1"
import backend.app as api
from backend.idle_shutdown import Desktop
from backend.settings_store import SettingsStore


def test_deadline_and_protections(monkeypatch):
    now = 100
    timer = Desktop(lambda: now)
    timer.beat()
    now += 119
    assert not timer.should_stop(api.protected)
    timer.beat()
    now += 119
    assert not timer.should_stop(api.protected)
    now += 1
    monkeypatch.setattr(api.upload_manager, "active_session", lambda: object())
    assert not timer.should_stop(api.protected)
    monkeypatch.setattr(api.upload_manager, "active_session", lambda: None)
    monkeypatch.setattr(api.save_manager, "running", lambda: True)
    assert not timer.should_stop(api.protected)
    monkeypatch.setattr(api.save_manager, "running", lambda: False)
    timer.busy = 1
    assert not timer.should_stop(api.protected)
    timer.busy = 0
    assert timer.should_stop(api.protected)
    timer.enabled = False
    assert not timer.should_stop(api.protected)
    timer.stop = True
    assert timer.should_stop(api.protected)


def test_shutdown_preference(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(api.settings_store, "path", path)
    monkeypatch.setattr(api, "desktop", Desktop())
    with TestClient(api.app) as client:
        assert client.get("/api/settings").json()["auto_shutdown"]
        assert client.post("/api/heartbeat").json()["running"]
        assert api.desktop.last is not None
        client.post("/api/settings", json={"auto_shutdown": False})
        assert not api.desktop.enabled
        assert not SettingsStore(path).load()["auto_shutdown"]
    with TestClient(api.app) as client:
        assert not api.desktop.enabled
        assert client.post("/api/settings", json={"auto_shutdown": True}).json()["auto_shutdown"]
        assert api.desktop.enabled


def test_folder_creation_and_errors(tmp_path, monkeypatch):
    client = TestClient(api.app)
    path = tmp_path / "Space here" / "child"
    calls = []
    if sys.platform == "win32":
        monkeypatch.setattr(os, "startfile", lambda folder, verb: calls.append(folder))
    else:
        monkeypatch.setattr(subprocess, "run", lambda args, **kwargs: calls.append(args[1]))
    post = lambda p: client.post("/api/open-folder", json={"path": str(p)})
    assert post("relative").status_code == 422
    assert post(path.parent / "extra" / ".." / "child").status_code == 200
    assert path.is_dir() and calls == [str(path)]
    file = tmp_path / "file"
    file.touch()
    assert post(file).json()["error"]["code"] == "open_folder_failed"


def test_real_launcher_reuse_shutdown_and_restart(tmp_path):
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        port = reserved.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    # Use the packaged Python entry point and record browser opens without a GUI.
    code = """
import runpy, webbrowser
from pathlib import Path
def record(url):
    with Path('opened').open('a') as f:
        print(url, file=f)
    return True
webbrowser.open = record
runpy.run_path(LAUNCHER, run_name='__main__')
"""
    launcher = Path(__file__).resolve().parents[1] / "packaging" / "launcher.py"
    args = [sys.executable, "-c", f"LAUNCHER={str(launcher)!r}\n" + code]
    env = dict(os.environ, PHONESYNC_HOST="127.0.0.1", PHONESYNC_PORT=str(port),
               PHONESYNC_SETTINGS=str(tmp_path / "settings.json"),
               PHONESYNC_LOG=str(tmp_path / "launcher.log"),
               PHONESYNC_INDEX_DB=str(tmp_path / "index.db"))
    marker = tmp_path / "opened"
    with httpx.Client(base_url=url, trust_env=False, timeout=3) as client:
        for run in range(2):
            process = subprocess.Popen(args, cwd=tmp_path, env=env)
            try:
                deadline = time.monotonic() + 15
                while not marker.exists() or len(marker.read_text().splitlines()) < run * 2 + 1:
                    assert process.poll() is None and time.monotonic() < deadline
                    time.sleep(.1)
                assert client.post("/api/heartbeat").json()["running"]
                subprocess.run(args, cwd=tmp_path, env=env, check=True, timeout=15)
                assert marker.read_text().splitlines() == [url] * (run * 2 + 2)
                assert process.poll() is None
                assert client.post("/api/shutdown").json() == {"running": False}
                assert process.wait(timeout=10) == 0
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=10)


def test_windows_folder_opener(tmp_path, monkeypatch):
    import asyncio

    calls = []
    folder = tmp_path / "Phone Sync"
    with monkeypatch.context() as scoped:
        scoped.setattr(os, "startfile", lambda path, verb: calls.append((path, verb)), raising=False)
        scoped.setattr(sys, "platform", "win32")
        asyncio.run(api.open_folder({"path": str(folder)}))
    assert calls == [(str(folder), "explore")]
