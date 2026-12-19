"""Desktop launcher: start the PhoneSync server and open the browser.

Used by the packaged Windows/macOS app. Picks the next free port if 8765
is busy, opens http://127.0.0.1:<port> once the server answers /api/health,
and keeps running until closed.

IMPORTANT (Windows): the app runs under pythonw.exe, which has NO console —
sys.stdout/sys.stderr are None. Uvicorn's logging setup calls
sys.stdout.isatty() and crashes instantly ("Unable to configure formatter
'default'"), silently, before the server ever starts. So the very first
thing this launcher does is redirect stdout/stderr to a log file:
  Windows: %LOCALAPPDATA%\\PhoneSync\\phonesync.log
  macOS:   ~/Library/Logs/PhoneSync.log
If startup fails, a visible error dialog points at that log instead of
nothing happening.
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

# Make `backend` importable both from source and from the packaged bundle.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def log_path() -> Path:
    override = os.environ.get("PHONESYNC_LOG")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
        return base / "PhoneSync" / "phonesync.log"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / "PhoneSync.log"
    return Path.home() / ".phonesync.log"


LOG_FILE = log_path()


def setup_logging() -> None:
    """Redirect stdout/stderr to the log file (pythonw has neither)."""
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        stream = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
    except OSError:
        stream = open(os.devnull, "w", encoding="utf-8")
    sys.stdout = stream
    sys.stderr = stream


def show_error(message: str) -> None:
    """Visible error dialog — never fail silently."""
    full = f"{message}\n\nDetails were written to:\n{LOG_FILE}"
    try:
        if sys.platform == "win32":
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, full, "PhoneSync", 0x10)
            return
        if sys.platform == "darwin":
            import subprocess

            subprocess.run(
                ["osascript", "-e",
                 f'display dialog {full!r} with title "PhoneSync" buttons {{"OK"}}'],
                timeout=30,
            )
            return
    except Exception:
        pass
    print(full, file=sys.stderr)


def find_free_port(start: int) -> int:
    for port in range(start, start + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("0.0.0.0", port))
                return port
            except OSError:
                continue
    return start


def open_browser_when_ready(port: int, timeout: float = 45.0) -> None:
    url = f"http://127.0.0.1:{port}"
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/api/health", timeout=1) as res:
                if res.status == 200:
                    webbrowser.open(url)
                    return
        except Exception:
            time.sleep(0.5)
    show_error(
        "PhoneSync started but its local server did not respond.\n"
        f"Try opening {url} in your browser, or restart PhoneSync."
    )


def main() -> None:
    setup_logging()
    print(f"PhoneSync launcher starting (python {sys.version.split()[0]}, {sys.platform})")
    try:
        import uvicorn

        from backend.app import app, settings, upload_manager
    except BaseException:
        traceback.print_exc()
        show_error("PhoneSync could not start.")
        raise SystemExit(1)

    port = find_free_port(settings.port)
    upload_manager.port = port
    print(f"PhoneSync is running at http://127.0.0.1:{port}")
    threading.Thread(
        target=open_browser_when_ready, args=(port,), daemon=True
    ).start()
    try:
        uvicorn.run(app, host=settings.host, port=port)
    except BaseException:
        traceback.print_exc()
        show_error("PhoneSync's local server stopped unexpectedly.")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
