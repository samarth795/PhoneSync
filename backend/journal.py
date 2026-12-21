"""Crash-safe, file-level checkpoints. No credentials, photo bytes or delete consent."""

import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from backend.errors import DeviceError


def publish(part: Path, target: Path):
    """Commit a verified sibling exclusively, even if another writer won the race."""
    if os.name == "nt":
        os.rename(part, target)  # Windows fails on an existing target
    else:
        os.link(part, target)
        part.unlink()


def fingerprint(item):
    return [item.size_bytes, item.companion_size_bytes, str(item.modified_at)]


class Journal:
    def __init__(self, index):
        self.path = Path(index.path).with_suffix(".transfers.sqlite3")

    @contextmanager
    def db(self):
        try:
            self.path.parent.mkdir(exist_ok=True, parents=True)
            con = sqlite3.connect(self.path, timeout=2)
            con.row_factory = sqlite3.Row
            try:
                with con:
                    con.execute("""CREATE TABLE IF NOT EXISTS jobs (
                        id TEXT PRIMARY KEY, device TEXT, config TEXT, started REAL,
                        discarded REAL, status TEXT DEFAULT 'interrupted')""")
                    con.execute("""CREATE TABLE IF NOT EXISTS entries (
                        job TEXT, position INTEGER, item TEXT, name TEXT, signature TEXT,
                        state TEXT DEFAULT 'pending', PRIMARY KEY(job, position))""")
                    con.execute("""CREATE TABLE IF NOT EXISTS receipts (
                        job TEXT, position INTEGER, component INTEGER, path TEXT, digest TEXT,
                        PRIMARY KEY(job,position,component))""")
                    yield con
            finally:
                con.close()
        except (OSError, sqlite3.Error) as exc:
            raise DeviceError(
                "journal_unavailable",
                "Could not update transfer history.",
                action="Check local free space and permissions.",
                status_code=507,
            ) from exc

    def create(self, device, config, entries):
        key = uuid.uuid4().hex
        with self.db() as db:
            db.execute(
                "INSERT INTO jobs(id,device,config,started) VALUES(?,?,?,?)",
                (key, device, json.dumps(config), time.time()),
            )
            db.executemany(
                "INSERT INTO entries(job,position,item,name,signature) VALUES(?,?,?,?,?)",
                (
                    (key, pos, item, name, json.dumps(sig))
                    for pos, (item, name, sig) in enumerate(entries, 1)
                ),
            )
        return key

    def pending(self, key):
        with self.db() as db:
            row = db.execute(
                "SELECT * FROM jobs WHERE id=? AND discarded IS NULL", (key,)
            ).fetchone()
            if not row:
                raise DeviceError(
                    "unknown_transfer",
                    "This record is no longer available.",
                    status_code=404,
                )
            entries = db.execute(
                """SELECT * FROM entries WHERE job=? AND state IN ('pending','failed')
                ORDER BY position""",
                (key,),
            ).fetchall()
            return row["device"], json.loads(row["config"]), [dict(e) for e in entries]

    def mark(self, key, pos, state):
        with self.db() as db:
            db.execute(
                "UPDATE entries SET state=? WHERE job=? AND position=?",
                (state, key, pos),
            )

    def finish(self, key, status):
        with self.db() as db:
            db.execute("UPDATE jobs SET status=? WHERE id=?", (status, key))

    def receipt(self, key, pos, component, path=None, digest=None):
        with self.db() as db:
            if path is not None:
                db.execute(
                    "INSERT OR REPLACE INTO receipts VALUES(?,?,?,?,?)",
                    (key, pos, component, str(path), digest),
                )
            else:
                return db.execute(
                    "SELECT path,digest FROM receipts WHERE job=? AND position=? AND component=?",
                    (key, pos, component),
                ).fetchone()

    def history(self):
        with self.db() as db:
            # A short tombstone permits verified Undo without touching any media.
            for table in ("entries", "receipts"):
                db.execute(
                    f"DELETE FROM {table} WHERE job IN (SELECT id FROM jobs WHERE discarded<?)",
                    (time.time() - 30,),
                )
            db.execute("DELETE FROM jobs WHERE discarded<?", (time.time() - 30,))
            rows = db.execute("""SELECT j.id,j.started,j.device,j.config,j.status,COUNT(*) total,
              SUM(e.state='saved') saved,SUM(e.state='skipped') skipped,SUM(e.state='failed') failed,
              SUM(e.state IN ('pending','failed')) remaining
              FROM jobs j JOIN entries e ON j.id=e.job WHERE j.discarded IS NULL
              GROUP BY j.id ORDER BY remaining>0 DESC,j.started DESC""")
            result = []
            for row in rows:
                data = dict(row)
                data["destination"] = json.loads(data.pop("config"))["destination"]
                if not data["remaining"]:
                    data["status"] = "completed"
                result.append(data)
            return result

    def discard(self, key, restore=False):
        with self.db() as db:
            now = time.time()
            cursor = (
                db.execute(
                    "UPDATE jobs SET discarded=NULL WHERE id=? AND discarded>=?",
                    (key, now - 30),
                )
                if restore
                else db.execute(
                    "UPDATE jobs SET discarded=? WHERE id=? AND discarded IS NULL",
                    (now, key),
                )
            )
            if not cursor.rowcount:
                raise DeviceError(
                    "undo_expired", "Record changed or undo time expired."
                )
