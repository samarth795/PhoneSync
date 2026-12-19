"""Dedupe index: which items were already imported, verified by checksum.

SQLite (stdlib) at ``settings_store.user_data_dir() / "import_index.db"``,
overridable with the ``PHONESYNC_INDEX_DB`` environment variable (tests).
One row per (device_id, item_key):

    imports(device_id, item_key, name, size, sha256, destination,
            imported_at, source)   -- source is 'cable' or 'wifi'

- Cable: item_key is the media item id (already a stable hash of
  device + path); a Live Photo companion gets ``"<item_id>:companion"``.
  Only original files are recorded (a JPG-only conversion is not), and
  only after the saved file's sha256 matches the hash of the bytes
  streamed from the phone.
- Wi-Fi: device_id is the constant ``"wifi"`` (a browser upload carries
  no device identity) and item_key is
  ``sha256("<sanitized original name>\\0<size>")`` hex. Only the received
  original file is recorded, after the same checksum verification.

Recording is best-effort: a broken/unwritable index must never fail a
save that already wrote verified bytes, so write errors are logged and
swallowed. Reads return empty on error for the same reason.
"""

from __future__ import annotations

import hashlib
import logging
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from backend.settings_store import user_data_dir

logger = logging.getLogger("phonesync.import_index")

WIFI_DEVICE_ID = "wifi"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS imports (
    device_id   TEXT NOT NULL,
    item_key    TEXT NOT NULL,
    name        TEXT NOT NULL,
    size        INTEGER NOT NULL,
    sha256      TEXT NOT NULL,
    destination TEXT NOT NULL,
    imported_at TEXT NOT NULL,
    source      TEXT NOT NULL CHECK (source IN ('cable', 'wifi')),
    PRIMARY KEY (device_id, item_key)
)
"""


def default_index_path() -> Path:
    env = os.environ.get("PHONESYNC_INDEX_DB")
    if env:
        return Path(env).expanduser()
    return user_data_dir() / "import_index.db"


def wifi_item_key(name: str, size: int) -> str:
    """Stable key for a Wi-Fi-received file: hash of name + size."""
    return hashlib.sha256(f"{name}\0{size}".encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


class ImportIndex:
    """Thread-safe wrapper; one short-lived connection per operation."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path).expanduser() if path else default_index_path()
        self._lock = threading.Lock()
        self._memory: sqlite3.Connection | None = None

    def _connect(self) -> sqlite3.Connection:
        if str(self.path) == ":memory:":
            if self._memory is None:
                self._memory = sqlite3.connect(":memory:", check_same_thread=False)
                self._memory.execute(_SCHEMA)
            return self._memory
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=10)
        conn.execute(_SCHEMA)
        return conn

    def _close(self, conn: sqlite3.Connection) -> None:
        if conn is not self._memory:
            conn.close()

    def record(
        self,
        *,
        device_id: str,
        item_key: str,
        name: str,
        size: int,
        sha256: str,
        destination: str,
        source: str,
        imported_at: datetime | None = None,
    ) -> bool:
        """Upsert one verified import. Returns False (logged) on DB error."""
        stamp = (imported_at or datetime.now(timezone.utc)).isoformat()
        try:
            with self._lock:
                conn = self._connect()
                try:
                    conn.execute(
                        """
                        INSERT INTO imports
                            (device_id, item_key, name, size, sha256,
                             destination, imported_at, source)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(device_id, item_key) DO UPDATE SET
                            name=excluded.name, size=excluded.size,
                            sha256=excluded.sha256,
                            destination=excluded.destination,
                            imported_at=excluded.imported_at,
                            source=excluded.source
                        """,
                        (device_id, item_key, name, int(size), sha256,
                         destination, stamp, source),
                    )
                    conn.commit()
                finally:
                    self._close(conn)
            return True
        except (OSError, sqlite3.Error) as exc:
            logger.warning("Could not record import in dedupe index: %s", exc)
            return False

    def is_imported(self, device_id: str, item_key: str) -> bool:
        return item_key in self.imported_keys(device_id)

    def imported_keys(self, device_id: str | None = None) -> list[str]:
        """Imported item keys (one device, or all devices de-duplicated)."""
        try:
            with self._lock:
                conn = self._connect()
                try:
                    if device_id is None:
                        rows = conn.execute(
                            "SELECT DISTINCT item_key FROM imports "
                            "ORDER BY item_key"
                        ).fetchall()
                    else:
                        rows = conn.execute(
                            "SELECT item_key FROM imports WHERE device_id = ? "
                            "ORDER BY imported_at, item_key",
                            (device_id,),
                        ).fetchall()
                finally:
                    self._close(conn)
            return [row[0] for row in rows]
        except (OSError, sqlite3.Error) as exc:
            logger.warning("Could not read dedupe index: %s", exc)
            return []

    def get(self, device_id: str, item_key: str) -> dict | None:
        try:
            with self._lock:
                conn = self._connect()
                try:
                    conn.row_factory = sqlite3.Row
                    row = conn.execute(
                        "SELECT * FROM imports WHERE device_id = ? AND item_key = ?",
                        (device_id, item_key),
                    ).fetchone()
                finally:
                    self._close(conn)
            return dict(row) if row is not None else None
        except (OSError, sqlite3.Error) as exc:
            logger.warning("Could not read dedupe index: %s", exc)
            return None
