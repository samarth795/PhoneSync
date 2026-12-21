from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULTS: dict[str, Any] = {
    "destination": None,  # filled with the suggested folder on read
    "structure": "flat",
    "format": "original",
    "live_photo": "both",
    "skip_existing": True,
    "theme": "auto",
    "auto_shutdown": True,
    "thumbnail_size": 152,
    "recent_destinations": [],  # last 5 used (save + Wi-Fi), newest first
}

MAX_RECENT_DESTINATIONS = 5


def _clean_recent(values: Any) -> list[str]:
    """Strings only, de-duplicated (order kept), capped at 5."""
    cleaned: list[str] = []
    if isinstance(values, list):
        for value in values:
            if isinstance(value, str) and value and value not in cleaned:
                cleaned.append(value)
    return cleaned[:MAX_RECENT_DESTINATIONS]


def suggested_destination() -> str:
    return str(Path.home() / "Pictures" / "PhoneSync")


def user_data_dir() -> Path:
    """Where the packaged app keeps settings (dev mode uses the project)."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "PhoneSync"
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "PhoneSync"
    return Path.home() / ".local" / "share" / "PhoneSync"


class SettingsStore:
    """Remembered save options in settings.json next to the project.

    delete_after is deliberately never persisted: it must be an explicit
    choice on every save, never a remembered default.
    """

    def __init__(self, path: Path | None = None) -> None:
        env_path = os.environ.get("PHONESYNC_SETTINGS")
        if path:
            self.path = path
        elif env_path:
            self.path = Path(env_path)
        elif getattr(sys, "frozen", False):
            self.path = user_data_dir() / "settings.json"
        else:
            self.path = PROJECT_ROOT / "settings.json"

    def load(self) -> dict[str, Any]:
        data = dict(DEFAULTS)
        data["recent_destinations"] = []
        legacy_destination: str | None = None
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key in DEFAULTS:
                    if key in raw:
                        data[key] = raw[key]
                if "recent_destinations" not in raw and raw.get("destination"):
                    # Settings written before recent_destinations existed.
                    legacy_destination = str(raw["destination"])
        except (OSError, ValueError):
            pass
        data["recent_destinations"] = _clean_recent(data.get("recent_destinations"))
        if not data["recent_destinations"] and legacy_destination:
            data["recent_destinations"] = [legacy_destination]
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
        current["recent_destinations"] = _clean_recent(
            current.get("recent_destinations")
        )
        destination = values.get("destination")
        if isinstance(destination, str) and destination:
            # Any explicit destination (cable save, Wi-Fi session, settings
            # change) becomes the most recent one.
            current["recent_destinations"] = _clean_recent(
                [destination, *current["recent_destinations"]]
            )
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(current, indent=2), encoding="utf-8")
        except OSError:
            pass  # remembering options is best-effort, never block a save
        return self.load()
