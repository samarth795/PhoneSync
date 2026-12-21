"""Build portable PhoneSync software bundles for Windows and macOS (arm64).

Run from the repo root with the build workspace prepared:
  ~/workspace/phonesync-build/{py-win.tar.gz,py-mac.tar.gz,wheels-win/,wheels-mac/,zig-.../}

Outputs in ~/workspace/phonesync-build/dist/:
  PhoneSync-Windows.zip   (PhoneSync/PhoneSync.exe at top)
  PhoneSync-Setup.exe     (self-extracting installer, if zig available)
  PhoneSync-macOS.zip     (PhoneSync.app)
  PhoneSync.dmg           (if libdmg-hfsplus + mkfs.hfsplus available)

Bundles contain a standalone CPython 3.12 runtime + platform wheels +
app code + pre-built frontend. No source-repo layout, no venv.

Windows wheels MUST include pywin32 (cp312/win_amd64): pymobiledevice3
requires it on Windows and its usbmux module imports win32security.
Without it USB detection fails on Windows while Wi-Fi still works.
Prepare/refresh the Windows wheelhouse with:
  python3 -m pip download --only-binary=:all: --platform win_amd64 \
    --python-version 312 --implementation cp --abi cp312 \
    -d ~/workspace/phonesync-build/wheels-win -r requirements.txt
The Windows build fails loudly if pywin32/colorama are missing.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = Path.home() / "workspace" / "phonesync-build"
DIST = BUILD / "dist"
# Proven unused by the AFC/lockdown code path (import-block tested).
PRUNE_WHEELS = ("av-", "ipython-", "jedi-", "pykdebugparser-", "qh3-",
                "parso-", "matplotlib-")
# pymobiledevice3 -> pywin32 on Windows (usbmux imports win32security);
# typer -> colorama on Windows. Missing either breaks the Windows bundle.
REQUIRED_WINDOWS_WHEELS = ("pywin32-", "colorama-")
REQUIRED_WINDOWS_FILES = (
    "win32/win32security.pyd",
    "win32/win32api.pyd",
    "win32/lib/pywintypes.py",
    "win32com/__init__.py",
    "pythoncom.py",
    "pywin32.pth",
    "pywin32_system32/pywintypes312.dll",
    "pywin32_system32/pythoncom312.dll",
)


def log(*a):
    print(*a, flush=True)


def copy_app(dest: Path) -> None:
    """Copy app code (backend + frontend/dist + launcher) into dest."""
    shutil.copytree(ROOT / "backend", dest / "backend",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(ROOT / "frontend" / "dist", dest / "frontend" / "dist")
    (dest / "packaging").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "packaging" / "launcher.py", dest / "packaging" / "launcher.py")
    shutil.copy2(ROOT / "assets" / "icon.svg", dest / "icon.svg")


def install_wheels(wheels_dir: Path, site_packages: Path) -> int:
    site_packages.mkdir(parents=True, exist_ok=True)
    count = 0
    for wheel in sorted(wheels_dir.glob("*.whl")):
        if wheel.name.lower().startswith(PRUNE_WHEELS):
            log("  prune", wheel.name)
            continue
        with zipfile.ZipFile(wheel) as zf:
            zf.extractall(site_packages)
        count += 1
    # Drop test suites / caches that bloat the bundle.
    for junk in site_packages.rglob("__pycache__"):
        shutil.rmtree(junk, ignore_errors=True)
    return count


def require_windows_wheels(wheels_dir: Path) -> None:
    names = [w.name.lower() for w in wheels_dir.glob("*.whl")]
    missing = [prefix for prefix in REQUIRED_WINDOWS_WHEELS
               if not any(name.startswith(prefix) for name in names)]
    if missing:
        raise SystemExit(
            "Windows wheelhouse is missing " + ", ".join(missing) +
            " wheel(s). pymobiledevice3 needs pywin32 on Windows "
            "(usbmux imports win32security); without it USB detection "
            "fails. Download cp312/win_amd64 wheels into " + str(wheels_dir))


def verify_windows_site_packages(site_packages: Path) -> None:
    missing = [rel for rel in REQUIRED_WINDOWS_FILES
               if not (site_packages / rel).is_file()]
    if missing:
        raise SystemExit(
            "Windows bundle is missing pywin32 files: " + ", ".join(missing))


def extract_runtime(tarball: Path, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tarball) as tf:
        tf.extractall(dest, filter="data")
    return dest / "python"


def zip_dir(src: Path, out: Path, arc_prefix: str) -> None:
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in sorted(src.rglob("*")):
            if path.is_dir():
                continue
            info = zipfile.ZipInfo(str(Path(arc_prefix) / path.relative_to(src)))
            info.external_attr = (path.stat().st_mode & 0xFFFF) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, path.read_bytes())


WINDOWS_LAUNCHER_C = r"""
#include <windows.h>
#include <stdio.h>
#include <string.h>

int WINAPI WinMain(HINSTANCE h, HINSTANCE p, LPSTR cmd, int show) {
    char exe[MAX_PATH];
    GetModuleFileNameA(NULL, exe, MAX_PATH);
    char *slash = strrchr(exe, '\\');
    if (slash) *slash = '\0';
    char settings[MAX_PATH], appdata[MAX_PATH];
    GetEnvironmentVariableA("APPDATA", appdata, MAX_PATH);
    snprintf(settings, MAX_PATH, "%s\\PhoneSync\\settings.json", appdata);
    char dir[MAX_PATH];
    snprintf(dir, MAX_PATH, "%s\\PhoneSync", appdata);
    CreateDirectoryA(dir, NULL);
    SetEnvironmentVariableA("PHONESYNC_SETTINGS", settings);
    char command[2048];
    snprintf(command, sizeof(command),
             "\"%s\\runtime\\pythonw.exe\" \"%s\\app\\packaging\\launcher.py\"",
             exe, exe);
    STARTUPINFOA si; PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si)); si.cb = sizeof(si);
    ZeroMemory(&pi, sizeof(pi));
    if (!CreateProcessA(NULL, command, NULL, NULL, FALSE, 0, NULL, exe, &si, &pi)) {
        MessageBoxA(NULL, "PhoneSync could not start. Please re-download it from getphonesync.pages.dev",
                    "PhoneSync", MB_OK | MB_ICONERROR);
        return 1;
    }
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD code = 0; GetExitCodeProcess(pi.hProcess, &code);
    return (int)code;
}
"""

SETUP_C = r"""
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>

/* Self-extracting installer: the PhoneSync zip is appended to this exe.
   Finds the zip by scanning for the End Of Central Directory record. */
static long find_zip_offset(FILE *f, long size) {
    long tail = size < 65557 ? size : 65557;
    unsigned char *buf = malloc(tail);
    fseek(f, size - tail, SEEK_SET);
    if (fread(buf, 1, tail, f) != (size_t)tail) return -1;
    for (long i = tail - 22; i >= 0; i--) {
        if (buf[i] == 0x50 && buf[i+1] == 0x4b && buf[i+2] == 0x05 && buf[i+3] == 0x06) {
            unsigned cdsize = buf[i+12] | buf[i+13]<<8 | buf[i+14]<<16 | (unsigned)buf[i+15]<<24;
            unsigned cdoff  = buf[i+16] | buf[i+17]<<8 | buf[i+18]<<16 | (unsigned)buf[i+19]<<24;
            long eocd_abs = size - tail + i;
            free(buf);
            return eocd_abs - (long)cdsize - (long)cdoff;
        }
    }
    free(buf);
    return -1;
}

int WINAPI WinMain(HINSTANCE h, HINSTANCE p, LPSTR cmd, int show) {
    char self[MAX_PATH];
    GetModuleFileNameA(NULL, self, MAX_PATH);
    FILE *f = fopen(self, "rb");
    if (!f) return 1;
    fseek(f, 0, SEEK_END);
    long size = ftell(f);
    long offset = find_zip_offset(f, size);
    if (offset <= 0) { fclose(f); return 1; }

    char local[MAX_PATH], target[MAX_PATH], zippath[MAX_PATH];
    GetEnvironmentVariableA("LOCALAPPDATA", local, MAX_PATH);
    snprintf(target, MAX_PATH, "%s\\PhoneSync", local);
    snprintf(zippath, MAX_PATH, "%s\\PhoneSync-install.zip", local);
    CreateDirectoryA(target, NULL);

    FILE *out = fopen(zippath, "wb");
    fseek(f, offset, SEEK_SET);
    char buf[65536]; size_t n;
    while ((n = fread(buf, 1, sizeof(buf), f)) > 0) fwrite(buf, 1, n, out);
    fclose(out); fclose(f);

    char command[4096];
    snprintf(command, sizeof(command),
             "cmd.exe /c tar.exe -xf \"%s\" -C \"%s\" --strip-components=1 && del \"%s\"",
             zippath, target, zippath);
    STARTUPINFOA si; PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si)); si.cb = sizeof(si); ZeroMemory(&pi, sizeof(pi));
    si.dwFlags = STARTF_USESHOWWINDOW; si.wShowWindow = SW_HIDE;
    if (!CreateProcessA(NULL, command, NULL, NULL, FALSE, CREATE_NO_WINDOW, NULL, NULL, &si, &pi)) return 1;
    WaitForSingleObject(pi.hProcess, INFINITE);

    /* Start Menu + Desktop shortcuts via PowerShell WScript.Shell */
    char ps[4096];
    snprintf(ps, sizeof(ps),
      "powershell.exe -NoProfile -ExecutionPolicy Bypass -Command \""
      "$s=(New-Object -ComObject WScript.Shell);"
      "foreach($d in @([Environment]::GetFolderPath('Programs'),[Environment]::GetFolderPath('Desktop'))){"
      "$l=$s.CreateShortcut((Join-Path $d 'PhoneSync.lnk'));"
      "$l.TargetPath='%s\\PhoneSync.exe';$l.WorkingDirectory='%s';$l.Save()}\"",
      target, target);
    ZeroMemory(&si, sizeof(si)); si.cb = sizeof(si); ZeroMemory(&pi, sizeof(pi));
    si.dwFlags = STARTF_USESHOWWINDOW; si.wShowWindow = SW_HIDE;
    if (CreateProcessA(NULL, ps, NULL, NULL, FALSE, CREATE_NO_WINDOW, NULL, NULL, &si, &pi))
        WaitForSingleObject(pi.hProcess, INFINITE);

    MessageBoxA(NULL, "PhoneSync is installed. It will open in your browser now.\n\n"
                      "For USB photo browsing, install Apple's free \"Apple Devices\" app from the Microsoft Store once.",
                "PhoneSync", MB_OK | MB_ICONINFORMATION);
    char exe[MAX_PATH];
    snprintf(exe, MAX_PATH, "%s\\PhoneSync.exe", target);
    ShellExecuteA(NULL, "open", exe, NULL, target, SW_SHOWNORMAL);
    return 0;
}
"""

MAC_LAUNCHER = """#!/bin/bash
DIR="$(cd "$(dirname "$0")/.." && pwd)"
export PHONESYNC_SETTINGS="$HOME/Library/Application Support/PhoneSync/settings.json"
mkdir -p "$HOME/Library/Application Support/PhoneSync"
exec "$DIR/Resources/runtime/bin/python3" "$DIR/Resources/app/packaging/launcher.py"
"""

INFO_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>PhoneSync</string>
  <key>CFBundleDisplayName</key><string>PhoneSync</string>
  <key>CFBundleIdentifier</key><string>dev.samarth.phonesync</string>
  <key>CFBundleVersion</key><string>1.1.1</string>
  <key>CFBundleShortVersionString</key><string>1.1.1</string>
  <key>CFBundleExecutable</key><string>PhoneSync</string>
  <key>CFBundleIconFile</key><string>icon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>NSLocalNetworkUsageDescription</key>
  <string>PhoneSync receives photos from your iPhone over your home Wi-Fi.</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
"""


def find_zig() -> Path | None:
    for cand in sorted(BUILD.glob("zig-*/zig")):
        return cand
    return None


def build_windows() -> Path:
    log("== Windows bundle")
    stage = BUILD / "stage-win" / "PhoneSync"
    if stage.parent.exists():
        shutil.rmtree(stage.parent)
    stage.mkdir(parents=True)
    runtime = extract_runtime(BUILD / "py-win.tar.gz", BUILD / "stage-win" / "runtime-tmp")
    shutil.move(str(runtime), str(stage / "runtime"))
    shutil.rmtree(BUILD / "stage-win" / "runtime-tmp", ignore_errors=True)
    # Trim runtime junk
    for junk in ("Lib/test", "Lib/idlelib", "Lib/tkinter", "tcl"):
        shutil.rmtree(stage / "runtime" / junk, ignore_errors=True)
    require_windows_wheels(BUILD / "wheels-win")
    site = stage / "runtime" / "Lib" / "site-packages"
    n = install_wheels(BUILD / "wheels-win", site)
    verify_windows_site_packages(site)
    log("  wheels installed:", n)
    copy_app(stage / "app")
    shutil.copy2(ROOT / "packaging" / "README-Windows.txt", stage / "README.txt")

    zig = find_zig()
    if zig:
        src = BUILD / "launcher-win.c"
        src.write_text(WINDOWS_LAUNCHER_C)
        shutil.copy2(ROOT / "assets" / "icon.ico", BUILD / "icon.ico")
        rc = BUILD / "launcher-win.rc"
        rc.write_text('1 ICON "icon.ico"\n')
        subprocess.run([str(zig), "cc", "-target", "x86_64-windows-gnu",
                        "-Wl,--subsystem,windows", "-O2", "-o", str(stage / "PhoneSync.exe"),
                        str(src), str(rc)], check=True, cwd=BUILD)
        log("  PhoneSync.exe compiled")
    else:
        (stage / "PhoneSync.bat").write_text(
            "@echo off\r\nstart \"\" \"%~dp0runtime\\pythonw.exe\" \"%~dp0app\\packaging\\launcher.py\"\r\n")
        log("  WARNING: no zig, .bat launcher")

    out = DIST / "PhoneSync-Windows.zip"
    zip_dir(stage, out, "PhoneSync")
    log(" ", out, out.stat().st_size // 1048576, "MB")

    if zig:
        src = BUILD / "setup-win.c"
        src.write_text(SETUP_C)
        rc = BUILD / "setup-win.rc"
        rc.write_text('1 ICON "icon.ico"\n')
        setup = DIST / "PhoneSync-Setup.exe"
        subprocess.run([str(zig), "cc", "-target", "x86_64-windows-gnu",
                        "-Wl,--subsystem,windows", "-O2", "-o", str(setup),
                        str(src), str(rc)], check=True, cwd=BUILD)
        with open(setup, "ab") as fh:
            fh.write(out.read_bytes())
        log(" ", setup, setup.stat().st_size // 1048576, "MB")
    return out


def build_mac() -> Path:
    log("== macOS bundle")
    app = BUILD / "stage-mac" / "PhoneSync.app"
    if app.parent.exists():
        shutil.rmtree(app.parent)
    contents = app / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Resources").mkdir(parents=True)
    runtime = extract_runtime(BUILD / "py-mac.tar.gz", BUILD / "stage-mac" / "runtime-tmp")
    shutil.move(str(runtime), str(contents / "Resources" / "runtime"))
    shutil.rmtree(BUILD / "stage-mac" / "runtime-tmp", ignore_errors=True)
    rt = contents / "Resources" / "runtime"
    for junk in ("lib/python3.12/test", "lib/python3.12/idlelib",
                 "lib/python3.12/tkinter", "lib/tcl8.6", "lib/tk8.6"):
        shutil.rmtree(rt / junk, ignore_errors=True)
    site = rt / "lib" / "python3.12" / "site-packages"
    n = install_wheels(BUILD / "wheels-mac", site)
    log("  wheels installed:", n)
    copy_app(contents / "Resources" / "app")
    shutil.copy2(ROOT / "assets" / "icon.icns", contents / "Resources" / "icon.icns")
    (contents / "Info.plist").write_text(INFO_PLIST)
    # CFBundleExecutable must be a real Mach-O binary on Apple Silicon;
    # a shell script there makes macOS say "can't be opened". Compile the
    # tiny C launcher (packaging/launcher-mac.c) with zig, then ad-hoc sign
    # the whole bundle with rcodesign so Gatekeeper offers right-click Open.
    launcher = contents / "MacOS" / "PhoneSync"
    zig = BUILD / "zig-x86_64-linux-0.17.1" / "zig"
    subprocess.run([str(zig), "cc", "-target", "aarch64-macos.11.0", "-O2",
                    "-o", str(launcher), str(ROOT / "packaging" / "launcher-mac.c")],
                   check=True)
    launcher.chmod(0o755)
    rcodesign = BUILD / "rcodesign"
    if rcodesign.exists():
        subprocess.run([str(rcodesign), "sign", str(app)], check=True)
    # Ensure runtime binaries are executable
    for p in (rt / "bin").iterdir():
        if p.is_file():
            p.chmod(0o755)

    out = DIST / "PhoneSync-macOS.zip"
    zip_dir(app, out, "PhoneSync.app")
    log(" ", out, out.stat().st_size // 1048576, "MB")
    build_dmg(app)
    return out


def build_dmg(app: Path) -> None:
    mkfs = BUILD / "hfsprogs" / "sbin" / "mkfs.hfsplus"
    hfsplus = BUILD / "libdmg-hfsplus" / "build" / "hfs" / "hfsplus"
    dmg = BUILD / "libdmg-hfsplus" / "build" / "dmg" / "dmg"
    if not (mkfs.exists() and hfsplus.exists() and dmg.exists()):
        log("  DMG tools missing, skipping .dmg")
        return
    log("== DMG")
    size_mb = int(sum(p.stat().st_size for p in app.rglob("*") if p.is_file()) / 1048576) + 300
    img = BUILD / "phonesync-hfs.img"
    with open(img, "wb") as fh:
        fh.truncate(size_mb * 1048576)
    subprocess.run([str(mkfs), "-v", "PhoneSync", str(img)], check=True,
                   capture_output=True)
    # Stage folder with app + Applications symlink note + README
    stage = BUILD / "dmg-stage"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir()
    shutil.copytree(app, stage / "PhoneSync.app", symlinks=True)
    shutil.copy2(ROOT / "packaging" / "README-macOS.txt", stage / "README.txt")
    subprocess.run([str(hfsplus), str(img), "addall", str(stage)], check=True,
                   capture_output=True)
    # hfsplus addall strips executable bits (everything lands 100644),
    # which makes macOS say the app "can't be opened". Restore +x in-image
    # for every file that is executable in the staged app.
    for f in stage.rglob("*"):
        if f.is_file() and not f.is_symlink() and (f.stat().st_mode & 0o111):
            rel = "/" + str(f.relative_to(stage))
            subprocess.run([str(hfsplus), str(img), "chmod", "755", rel],
                           check=True, capture_output=True)
    out = DIST / "PhoneSync.dmg"
    subprocess.run([str(dmg), "build", str(img), str(out)], check=True,
                   capture_output=True)
    log(" ", out, out.stat().st_size // 1048576, "MB")


def main() -> None:
    DIST.mkdir(parents=True, exist_ok=True)
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    if which in ("all", "win"):
        build_windows()
    if which in ("all", "mac"):
        build_mac()
    for p in sorted(DIST.iterdir()):
        log(p.name, round(p.stat().st_size / 1048576, 1), "MB")


if __name__ == "__main__":
    main()
