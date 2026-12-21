"""Windows USB packaging guards.

Regression: the v1.1.0 Windows bundle omitted pywin32, which
pymobiledevice3 requires on Windows (usbmux -> win_util -> win32security).
USB detection therefore failed on Windows while Wi-Fi worked.
"""
import asyncio
import sys
from pathlib import Path

import pytest

from backend.devices.ios import IOSProvider
from backend.errors import DeviceError

ROOT = Path(__file__).resolve().parent.parent


def test_requirements_declare_windows_only_deps():
    req = (ROOT / "requirements.txt").read_text()
    assert 'pywin32' in req and 'platform_system == "Windows"' in req
    assert 'colorama' in req


def test_build_fails_loudly_without_pywin32():
    build = (ROOT / "packaging" / "build_bundles.py").read_text()
    assert "REQUIRED_WINDOWS_WHEELS" in build
    assert "pywin32-" in build and "colorama-" in build
    assert "win32/win32security.pyd" in build
    assert "pywin32_system32/pywintypes312.dll" in build
    assert "require_windows_wheels" in build
    assert "verify_windows_site_packages" in build


def test_launcher_wires_bundled_pywin32_paths():
    launcher = (ROOT / "packaging" / "launcher.py").read_text()
    assert "setup_windows_pywin32_paths" in launcher
    assert "pywin32_system32" in launcher
    assert "add_dll_directory" in launcher


def test_missing_usb_component_surfaces_plain_error(monkeypatch):
    # Simulate the v1.1.0 Windows failure: usbmux import blows up because
    # win32security is absent. The API must say so plainly, not look like
    # "no iPhone connected".
    monkeypatch.setitem(sys.modules, "pymobiledevice3.usbmux", None)
    provider = IOSProvider()
    with pytest.raises(DeviceError) as caught:
        asyncio.run(provider._list_mux_devices())
    assert caught.value.code == "pymobiledevice3_unavailable"
    assert "USB component could not load" in caught.value.message
    assert "Re-download" in (caught.value.action or "")
