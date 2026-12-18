from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULTS: dict[str, Any] = {
    "destination": None,  # filled with the suggested folder on read
    "structure": "flat",
    "format": "original",
    "live_photo": "both",
    "skip_existing": True,
}


def suggested_destination() -> str:
    return str(Path.home() / "Pictures" / "PhoneSync")


class SettingsStore:
    """Remembered save options in settings.json next to the project.

    delete_after is deliberately never persisted: it must be an explicit
    choice on every save, never a remembered default.
    """

    def __init__(self, path: Path | None = None) -> None:
        env_path = os.environ.get("PHONESYNC_SETTINGS")
        self.path = path or (Path(env_path) if env_path else PROJECT_ROOT / "settings.json")

    def load(self) -> dict[str, Any]:
        data = dict(DEFAULTS)
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key in DEFAULTS:
                    if key in raw:
                        data[key] = raw[key]
        except (OSError, ValueError):
            pass
        if not data.get("destination"):
            data["destination"] = suggested_destination()
        data["suggested_destination"] = suggested_destination()
        return data

    def save(self, values: dict[str, Any]) -> dict[str, Any]:
        current = self.load()
        current.pop("suggested_destination", None)
        for key in DEFAULTS:
            if key in values and values[key] is not None:
                current[key] = values[key]
        try:
            self.path.write_text(json.dumps(current, indent=2), encoding="utf-8")
        except OSError:
            pass  # remembering options is best-effort, never block a save
        return self.load()
