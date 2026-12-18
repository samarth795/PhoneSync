"""Desktop launcher: start the PhoneSync server and open the browser.

Used by the packaged Windows/macOS app (PyInstaller). Picks the next free
port if 8765 is busy, opens http://127.0.0.1:<port> once the server is up,
and keeps running until the window/console is closed.
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

# Make `backend` importable both from source and from the frozen bundle.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def find_free_port(start: int) -> int:
    for port in range(start, start + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("0.0.0.0", port))
                return port
            except OSError:
                continue
    return start


def open_browser_when_ready(port: int) -> None:
    url = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            with urllib.request.urlopen(f"{url}/api/health", timeout=1) as res:
                if res.status == 200:
                    break
        except Exception:
            time.sleep(0.5)
    webbrowser.open(url)


def main() -> None:
    import uvicorn

    from backend.app import app, settings, upload_manager

    port = find_free_port(settings.port)
    upload_manager.port = port
    print(f"PhoneSync is running at http://127.0.0.1:{port}")
    print("Keep this window open while you use PhoneSync. Close it to stop.")
    threading.Thread(target=open_browser_when_ready, args=(port,), daemon=True).start()
    uvicorn.run(app, host=settings.host, port=port)


if __name__ == "__main__":
    main()
