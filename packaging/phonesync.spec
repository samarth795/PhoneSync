# PyInstaller spec for the PhoneSync desktop app (Windows + macOS).
# Build:  pyinstaller packaging/phonesync.spec --noconfirm
# Output: dist/PhoneSync/ (Windows folder app) or dist/PhoneSync.app (macOS)
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent

datas = [
    (str(ROOT / "frontend" / "dist"), "frontend/dist"),
    (str(ROOT / "assets"), "assets"),
]
hiddenimports = collect_submodules("pymobiledevice3") + [
    "pillow_heif",
    "multipart",
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
]

icon = None
if sys.platform.startswith("win"):
    from importlib.metadata import version
    import importlib
    if version("pywin32") != "312":
        raise SystemExit("Install pywin32 312 before building")
    for module in ("win32security", "win32api", "pywintypes", "pythoncom", "colorama", "av", "lzfse"):
        importlib.import_module(module)
        hiddenimports.append(module)
    if (ROOT / "assets" / "icon.ico").exists():
        icon = str(ROOT / "assets" / "icon.ico")
elif sys.platform == "darwin":
    import ioregistry, apple_compress
    hiddenimports.extend(["ioregistry","apple_compress"])
    if (ROOT / "assets" / "icon.icns").exists():
        icon = str(ROOT / "assets" / "icon.icns")

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter.test"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PhoneSync",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,  # keep a console so users see the URL + can close to stop
    icon=icon,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="PhoneSync",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="PhoneSync.app",
        icon=icon,
        bundle_identifier="dev.samarthkapadia.phonesync",
        info_plist={
            "CFBundleName": "PhoneSync",
            "CFBundleDisplayName": "PhoneSync",
            "CFBundleShortVersionString": "1.0.0",
            "NSLocalNetworkUsageDescription": (
                "PhoneSync uses your local network only for Wi-Fi photo "
                "upload from your iPhone to this Mac."
            ),
        },
    )
