"""Inspect platform-specific wheels without executing their native code."""

from pathlib import Path
from tempfile import TemporaryDirectory
import sys

from build_bundles import (
    copy_app,
    install_wheels,
    require_windows_wheels,
    verify_mac_site_packages,
    verify_windows_site_packages,
)


def inspect(windows: Path, mac: Path):
    with TemporaryDirectory() as tmp:
        stage = Path(tmp)
        require_windows_wheels(windows)
        install_wheels(windows, stage / "win")
        verify_windows_site_packages(stage / "win")
        install_wheels(mac, stage / "mac")
        verify_mac_site_packages(stage / "mac")
        copy_app(stage / "app")
        for file in (stage / "app").rglob("*"):
            if file.is_file() and file.suffix not in {".js", ".css", ".html", ".py", ".svg"}:
                raise SystemExit(f"Unexpected app payload file: {file.name}")
        print("Platform-specific wheels and app payload OK. Full native builds still required.")


if __name__ == "__main__":
    inspect(Path(sys.argv[1]), Path(sys.argv[2]))
