from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8765
    mock_mode: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            host=os.getenv("PHONESYNC_HOST", "127.0.0.1"),
            port=int(os.getenv("PHONESYNC_PORT", "8765")),
            mock_mode=os.getenv("PHONESYNC_MOCK", "").strip().lower()
            in {"1", "true", "yes", "on"},
        )
