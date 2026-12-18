from __future__ import annotations

import asyncio
import shutil
import sys

from backend.errors import DeviceError


async def pick_folder() -> str | None:
    """Open the OS folder dialog. Returns the path, or None if cancelled.

    Native dialogs per platform (osascript on macOS, WinForms on Windows,
    zenity/tkinter on Linux) because the backend has no GUI main loop.
    Raises DeviceError when no dialog is available so the UI can fall back
    to a typed path.
    """
    if sys.platform == "darwin":
        return await _run_picker(
            [
                "osascript",
                "-e",
                'POSIX path of (choose folder with prompt "Choose where PhoneSync saves photos")',
            ],
            cancel_markers=("-128", "User canceled"),
        )
    if sys.platform.startswith("win"):
        script = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
            "$d.Description = 'Choose where PhoneSync saves photos'; "
            "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) "
            "{ [Console]::Out.Write($d.SelectedPath) }"
        )
        return await _run_picker(
            ["powershell", "-NoProfile", "-STA", "-Command", script],
            cancel_markers=(),
            empty_means_cancel=True,
        )
    if shutil.which("zenity"):
        return await _run_picker(
            ["zenity", "--file-selection", "--directory", "--title=Choose save folder"],
            cancel_markers=(),
            empty_means_cancel=True,
        )
    return await asyncio.to_thread(_pick_with_tkinter)


async def _run_picker(
    command: list[str], cancel_markers: tuple[str, ...], empty_means_cancel: bool = False
) -> str | None:
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as exc:
        raise _unavailable() from exc
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=300)
    except asyncio.TimeoutError:
        process.kill()
        return None
    path = stdout.decode(errors="replace").strip()
    if path:
        return path
    error_text = stderr.decode(errors="replace")
    if empty_means_cancel or any(marker in error_text for marker in cancel_markers):
        return None
    raise _unavailable()


def _pick_with_tkinter() -> str | None:
    try:
        import tkinter
        from tkinter import filedialog
    except Exception as exc:
        raise _unavailable() from exc
    try:
        root = tkinter.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        path = filedialog.askdirectory(title="Choose where PhoneSync saves photos")
        root.destroy()
    except Exception as exc:
        raise _unavailable() from exc
    return path or None


def _unavailable() -> DeviceError:
    return DeviceError(
        "folder_picker_unavailable",
        "PhoneSync could not open a folder picker on this computer.",
        action="Type or paste the full folder path instead.",
        status_code=501,
    )
