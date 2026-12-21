from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
import posixpath
import time
from datetime import datetime, timezone
from typing import Any

from backend.devices.media import RawMediaFile, group_media_files, is_media_path
from backend.errors import DeviceError
from backend.models import DeviceInfo, DeviceStatus, MediaItem

# ProductType -> marketing name for recent models. Unknown types are shown
# as-is rather than guessed.
MODEL_NAMES = {
    "iPhone15,4": "iPhone 15",
    "iPhone15,5": "iPhone 15 Plus",
    "iPhone16,1": "iPhone 15 Pro",
    "iPhone16,2": "iPhone 15 Pro Max",
    "iPhone17,3": "iPhone 16",
    "iPhone17,4": "iPhone 16 Plus",
    "iPhone17,1": "iPhone 16 Pro",
    "iPhone17,2": "iPhone 16 Pro Max",
    "iPhone17,5": "iPhone 16e",
    "iPhone18,3": "iPhone 17",
    "iPhone18,1": "iPhone 17 Pro",
    "iPhone18,2": "iPhone 17 Pro Max",
    "iPhone18,4": "iPhone Air",
}


def _exception_names(exc: BaseException) -> set[str]:
    return {cls.__name__ for cls in type(exc).__mro__}


def _is_not_paired(exc: BaseException) -> bool:
    names = _exception_names(exc)
    text = str(exc).lower()
    return bool(
        names
        & {
            "NotPairedError",
            "NotTrustedError",
            "PairingDialogResponsePendingError",
            "UserDeniedPairingError",
            "InvalidHostIDError",
        }
    ) or "not paired" in text or "trust" in text


def _is_locked(exc: BaseException) -> bool:
    names = _exception_names(exc)
    text = str(exc).lower()
    return "PasswordRequiredError" in names or "password protected" in text or (
        "unlock" in text and "device" in text
    )


def _usbmux_unavailable(exc: BaseException) -> DeviceError:
    return DeviceError(
        "apple_device_service_unreachable",
        "PhoneSync cannot reach Apple's device service on this computer.",
        action=(
            "On Windows, open Apple's free Apple Devices app (or iTunes) from "
            "the Microsoft Store, keep the iPhone unlocked, tap Trust if asked, "
            "then replug the cable. On Linux, install and start usbmuxd."
        ),
        status_code=503,
    )


class IOSProvider:
    """Real iPhone provider: usbmux detection, lockdown pairing, AFC listing.

    Imports of pymobiledevice3 are deferred so the rest of the app (and the
    mock provider) still runs if the package is missing or broken; the error
    then surfaces as a clear message instead of a crash on startup.
    """

    platform = "ios"

    def __init__(self) -> None:
        # serial -> (monotonic timestamp, DeviceInfo). Avoids opening a fresh
        # lockdown connection on every 2-second presence poll.
        self._info_cache: dict[str, tuple[float, DeviceInfo]] = {}
        # serial -> (lockdown, afc). One persistent AFC session per phone so
        # thumbnail requests do not redo the lockdown/TLS handshake each time.
        self._sessions: dict[str, tuple[Any, Any]] = {}
        self._session_lock = asyncio.Lock()

    def owns(self, device_id: str) -> bool:
        return device_id.startswith("ios:")

    # -- detection ---------------------------------------------------------

    async def list_devices(self) -> list[DeviceInfo]:
        mux_devices = await self._list_mux_devices()
        present = {self._serial(device) for device in mux_devices}
        for serial in list(self._info_cache):
            if serial not in present:
                self._info_cache.pop(serial, None)
        for serial in list(self._sessions):
            if serial not in present:
                await self._drop_session(serial)

        devices: list[DeviceInfo] = []
        for mux_device in mux_devices:
            serial = self._serial(mux_device)
            if not serial:
                continue
            cached = self._info_cache.get(serial)
            if cached:
                age = time.monotonic() - cached[0]
                # Connected devices are stable; re-check trust/locked states
                # periodically in case the user acted on the phone.
                if cached[1].status == DeviceStatus.CONNECTED or age < 10:
                    devices.append(cached[1])
                    continue
            info = await self._describe(mux_device, serial)
            self._info_cache[serial] = (time.monotonic(), info)
            devices.append(info)
        return devices

    async def _list_mux_devices(self) -> list[Any]:
        try:
            from pymobiledevice3.usbmux import list_devices
        except Exception as exc:  # package missing/broken (e.g. pywin32)
            missing = getattr(exc, "name", None)
            detail = f" Missing component: {missing}." if missing else ""
            raise DeviceError(
                "pymobiledevice3_unavailable",
                "PhoneSync's USB component could not load, so cable detection "
                f"is unavailable.{detail}",
                action=(
                    "Re-download and reinstall the latest PhoneSync, then "
                    "reopen it with the iPhone unlocked. Wi-Fi Upload still "
                    "works meanwhile. If it persists, copy the diagnostic "
                    "log from Settings."
                ),
                status_code=503,
            ) from exc
        try:
            return list(await asyncio.wait_for(list_devices(), timeout=8))
        except (ConnectionRefusedError, FileNotFoundError, OSError) as exc:
            raise _usbmux_unavailable(exc) from exc
        except Exception as exc:
            if "usbmux" in type(exc).__name__.lower() or "connection" in str(exc).lower():
                raise _usbmux_unavailable(exc) from exc
            raise DeviceError(
                "device_scan_failed",
                "PhoneSync could not check for connected iPhones.",
                action="Reconnect the cable, unlock the iPhone, and try again.",
                status_code=503,
            ) from exc

    async def _describe(self, mux_device: Any, serial: str) -> DeviceInfo:
        connection = self._connection_kind(mux_device)
        base = dict(
            id=f"ios:{serial}",
            platform="ios",
            connection=connection,
            udid_suffix=serial[-6:] if len(serial) > 6 else serial,
        )
        try:
            lockdown = await self._open_lockdown(serial, autopair=False)
        except Exception as exc:
            if _is_locked(exc):
                return DeviceInfo(
                    **base,
                    name="iPhone",
                    status=DeviceStatus.LOCKED,
                    message="iPhone is locked. Unlock it and keep it awake.",
                )
            if _is_not_paired(exc):
                return DeviceInfo(
                    **base,
                    name="iPhone",
                    status=DeviceStatus.TRUST_REQUIRED,
                    message=(
                        "This computer is not trusted yet. Unlock the iPhone, "
                        "then start pairing and tap Trust."
                    ),
                )
            return DeviceInfo(
                **base,
                name="iPhone",
                status=DeviceStatus.UNAVAILABLE,
                message="iPhone was detected but could not be opened. Replug the cable and unlock it.",
            )

        try:
            values = self._device_values(lockdown)
            paired = getattr(lockdown, "paired", None)
            name = str(values.get("DeviceName") or "iPhone")
            model = MODEL_NAMES.get(str(values.get("ProductType")), values.get("ProductType"))
            version = values.get("ProductVersion")
            if paired is False:
                return DeviceInfo(
                    **base,
                    name=name,
                    model=str(model) if model else None,
                    os_version=f"iOS {version}" if version else None,
                    status=DeviceStatus.TRUST_REQUIRED,
                    message=(
                        "This computer is not trusted yet. Unlock the iPhone, "
                        "then start pairing and tap Trust."
                    ),
                )
            return DeviceInfo(
                **base,
                name=name,
                model=str(model) if model else None,
                os_version=f"iOS {version}" if version else None,
                status=DeviceStatus.CONNECTED,
                message="Connected over USB." if connection == "usb" else "Connected.",
            )
        finally:
            await self._close(lockdown)

    # -- pairing -----------------------------------------------------------

    async def pair(self, device_id: str) -> DeviceInfo:
        serial = self._serial_from_id(device_id)
        self._info_cache.pop(serial, None)
        try:
            lockdown = await self._open_lockdown(serial, autopair=True, pair_timeout=90)
        except Exception as exc:
            names = _exception_names(exc)
            if "UserDeniedPairingError" in names:
                raise DeviceError(
                    "trust_denied",
                    "Trust was declined on the iPhone.",
                    action=(
                        "To see the prompt again: Settings → General → Transfer "
                        "or Reset iPhone → Reset → Reset Location & Privacy, "
                        "then replug the cable."
                    ),
                ) from exc
            if _is_locked(exc):
                raise DeviceError(
                    "device_locked",
                    "The iPhone is locked, so pairing cannot finish.",
                    action="Unlock the iPhone, keep it awake, and pair again.",
                ) from exc
            if _is_not_paired(exc):
                raise DeviceError(
                    "trust_pending",
                    "Waiting for Trust on the iPhone.",
                    action="Unlock the iPhone and tap Trust, then pair again.",
                ) from exc
            raise DeviceError(
                "pairing_failed",
                "Pairing did not finish.",
                action="Unlock the iPhone, replug the cable, and try again.",
                status_code=503,
            ) from exc
        try:
            values = self._device_values(lockdown)
            model = MODEL_NAMES.get(str(values.get("ProductType")), values.get("ProductType"))
            version = values.get("ProductVersion")
            info = DeviceInfo(
                id=device_id,
                platform="ios",
                name=str(values.get("DeviceName") or "iPhone"),
                model=str(model) if model else None,
                os_version=f"iOS {version}" if version else None,
                connection="usb",
                status=DeviceStatus.CONNECTED,
                message="Trusted and connected over USB.",
                udid_suffix=serial[-6:] if len(serial) > 6 else serial,
            )
            self._info_cache[serial] = (time.monotonic(), info)
            return info
        finally:
            await self._close(lockdown)

    # -- media listing -----------------------------------------------------

    async def list_media(self, device_id: str) -> list[MediaItem]:
        serial = self._serial_from_id(device_id)
        afc = await self._afc_session(serial)
        try:
            files = await asyncio.wait_for(self._scan_dcim(afc), timeout=600)
        except DeviceError:
            raise
        except Exception as exc:
            await self._drop_session(serial)
            raise self._media_open_error(exc) from exc
        return group_media_files(device_id, files)

    async def read_file(self, device_id: str, path: str) -> bytes:
        serial = self._serial_from_id(device_id)
        afc = await self._afc_session(serial)
        try:
            return await asyncio.wait_for(afc.get_file_contents(path), timeout=120)
        except Exception as exc:
            if type(exc).__name__ in {"AfcFileNotFoundError", "AfcException"}:
                raise FileNotFoundError(path) from exc
            await self._drop_session(serial)
            raise self._media_open_error(exc) from exc

    async def stream_file(
        self, device_id: str, path: str, offset: int, length: int
    ) -> AsyncIterator[bytes]:
        serial = self._serial_from_id(device_id)
        afc = await self._afc_session(serial)
        handle = await afc.fopen(path, "r")
        try:
            remaining = length
            position = offset
            while remaining > 0:
                chunk = await afc.pread(handle, min(262_144, remaining), position)
                if not chunk:
                    break
                position += len(chunk)
                remaining -= len(chunk)
                yield chunk
        finally:
            try:
                await afc.fclose(handle)
            except Exception:
                pass

    async def delete_file(self, device_id: str, path: str) -> None:
        serial = self._serial_from_id(device_id)
        afc = await self._afc_session(serial)
        try:
            await afc.rm_single(path)
        except Exception as exc:
            if type(exc).__name__ in {"AfcFileNotFoundError", "AfcException"}:
                raise FileNotFoundError(path) from exc
            await self._drop_session(serial)
            raise self._media_open_error(exc) from exc

    async def _afc_session(self, serial: str) -> Any:
        existing = self._sessions.get(serial)
        if existing is not None:
            return existing[1]
        async with self._session_lock:
            existing = self._sessions.get(serial)
            if existing is not None:
                return existing[1]
            try:
                from pymobiledevice3.services.afc import AfcService
            except Exception as exc:
                raise DeviceError(
                    "pymobiledevice3_unavailable",
                    "The iPhone communication library (pymobiledevice3) is not available.",
                    action="Re-run run.bat / run.sh so dependencies install into .venv.",
                    status_code=503,
                ) from exc
            try:
                lockdown = await self._open_lockdown(serial, autopair=False)
            except Exception as exc:
                raise self._media_open_error(exc) from exc
            if getattr(lockdown, "paired", None) is False:
                await self._close(lockdown)
                raise DeviceError(
                    "trust_required",
                    "This computer is not trusted yet, so photos cannot be read.",
                    action="Unlock the iPhone, start pairing, and tap Trust.",
                )
            afc = AfcService(lockdown)
            try:
                await afc.__aenter__()
            except Exception as exc:
                await self._close(lockdown)
                raise self._media_open_error(exc) from exc
            self._sessions[serial] = (lockdown, afc)
            return afc

    async def _drop_session(self, serial: str) -> None:
        session = self._sessions.pop(serial, None)
        if session is None:
            return
        lockdown, afc = session
        try:
            await afc.__aexit__(None, None, None)
        except Exception:
            pass
        await self._close(lockdown)

    async def _scan_dcim(self, afc: Any) -> list[RawMediaFile]:
        """Walk /DCIM/<folder>/… collecting metadata only — never file bytes."""
        try:
            top_level = await afc.listdir("/DCIM")
        except Exception as exc:
            raise DeviceError(
                "dcim_unreadable",
                "The iPhone's DCIM folder could not be read.",
                action=(
                    "Unlock the iPhone and make sure this computer is trusted. "
                    "If photos are iCloud-only, open them on the phone first so "
                    "they download to the device."
                ),
            ) from exc

        files: list[RawMediaFile] = []
        for entry in top_level:
            if entry in {".", ".."}:
                continue
            path = f"/DCIM/{entry}"
            if is_media_path(path):
                raw = await self._stat_media(afc, path)
                if raw:
                    files.append(raw)
                continue
            if not await self._is_dir(afc, path):
                continue
            try:
                names = await afc.listdir(path)
            except Exception:
                continue  # one unreadable folder should not sink the scan
            for name in names:
                if name in {".", ".."}:
                    continue
                child = f"{path}/{name}"
                if is_media_path(child):
                    raw = await self._stat_media(afc, child)
                    if raw:
                        files.append(raw)
        return files

    async def _stat_media(self, afc: Any, path: str) -> RawMediaFile | None:
        try:
            info = await afc.stat(path)
        except Exception:
            return None
        if not isinstance(info, dict):
            return None
        size = self._as_int(info.get("st_size"))
        if size is None:
            return None
        return RawMediaFile(
            path=path,
            size_bytes=size,
            modified_at=self._as_datetime(info.get("st_mtime")),
        )

    async def _is_dir(self, afc: Any, path: str) -> bool:
        try:
            info = await afc.stat(path)
        except Exception:
            return False
        if not isinstance(info, dict):
            return False
        ifmt = str(info.get("st_ifmt") or "")
        if ifmt:
            return "DIR" in ifmt.upper()
        # Older AFC replies: a directory stat has no meaningful file size.
        return posixpath.splitext(path)[1] == ""

    # -- lockdown plumbing ---------------------------------------------------

    async def _open_lockdown(
        self, serial: str, *, autopair: bool, pair_timeout: float | None = None
    ) -> Any:
        from pymobiledevice3.lockdown import create_using_usbmux

        kwargs: dict[str, Any] = {"serial": serial, "autopair": autopair}
        if pair_timeout is not None:
            kwargs["pair_timeout"] = pair_timeout
        try:
            return await asyncio.wait_for(
                create_using_usbmux(**kwargs),
                timeout=(pair_timeout + 30) if pair_timeout else 20,
            )
        except TypeError:
            # Older/newer signature without pair_timeout: retry without it.
            kwargs.pop("pair_timeout", None)
            return await asyncio.wait_for(create_using_usbmux(**kwargs), timeout=120)

    @staticmethod
    async def _close(lockdown: Any) -> None:
        close = getattr(lockdown, "close", None)
        if close is None:
            return
        try:
            result = close()
            if asyncio.iscoroutine(result):
                await result
        except Exception:
            pass

    @staticmethod
    def _device_values(lockdown: Any) -> dict[str, Any]:
        values = getattr(lockdown, "all_values", None)
        if isinstance(values, dict):
            return values
        return {}

    @staticmethod
    def _serial(mux_device: Any) -> str:
        for attr in ("serial", "udid", "serial_number"):
            value = getattr(mux_device, attr, None)
            if value:
                return str(value)
        return ""

    @staticmethod
    def _connection_kind(mux_device: Any) -> str:
        raw = str(
            getattr(mux_device, "connection_type", "")
            or getattr(mux_device, "connection", "")
        ).lower()
        if "network" in raw or "wifi" in raw or "wi-fi" in raw:
            return "wifi"
        return "usb"

    @staticmethod
    def _serial_from_id(device_id: str) -> str:
        if not device_id.startswith("ios:") or device_id == "ios:":
            raise DeviceError(
                "device_not_found",
                "That device is no longer connected.",
                action="Reconnect it and try again.",
                status_code=404,
            )
        return device_id.removeprefix("ios:")

    @staticmethod
    def _media_open_error(exc: BaseException) -> DeviceError:
        if _is_locked(exc):
            return DeviceError(
                "device_locked",
                "The iPhone is locked, so photos cannot be listed.",
                action="Unlock the iPhone, keep it awake, and try again.",
            )
        if _is_not_paired(exc):
            return DeviceError(
                "trust_required",
                "This computer is not trusted yet, so photos cannot be listed.",
                action="Unlock the iPhone, start pairing, and tap Trust.",
            )
        return DeviceError(
            "device_unavailable",
            "The iPhone could not be opened for photo listing.",
            action="Replug the cable, unlock the iPhone, and try again.",
            status_code=503,
        )

    @staticmethod
    def _as_int(value: Any) -> int | None:
        try:
            return int(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _as_datetime(value: Any) -> datetime | None:
        if isinstance(value, datetime):
            if value.tzinfo:
                return value.astimezone(timezone.utc)
            # pymobiledevice3 returns a naive local datetime; interpret it in
            # the PC's timezone, then normalise to UTC for the API.
            return datetime.fromtimestamp(value.timestamp(), tz=timezone.utc)
        if isinstance(value, (int, float)) and value > 0:
            # AFC has historically reported nanoseconds in some versions.
            seconds = value / 1_000_000_000 if value > 10_000_000_000 else value
            try:
                return datetime.fromtimestamp(seconds, tz=timezone.utc)
            except (OverflowError, OSError, ValueError):
                return None
        if isinstance(value, str) and value.isdigit():
            return IOSProvider._as_datetime(int(value))
        return None
