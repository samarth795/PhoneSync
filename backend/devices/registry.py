from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from backend.devices.base import DeviceProvider
from backend.errors import DeviceError
from backend.media_service import MediaService
from backend.models import DeviceInfo, DeviceStatus, MediaItem, MediaKind, MediaPage

INDEX_TTL = timedelta(minutes=10)


@dataclass
class _IndexEntry:
    scanned_at: datetime
    items: list[MediaItem]
    lookup: dict[str, MediaItem]


class DeviceRegistry:
    """Routes API calls to providers and keeps only a short-lived RAM index.

    The index contains metadata (name/path/size/date), never photo bytes and
    never anything on disk. It exists so paging through a large DCIM scan does
    not re-walk the phone for every page. A disconnect drops it immediately.
    """

    def __init__(self, providers: list[DeviceProvider]) -> None:
        self.providers = providers
        self._index: dict[str, _IndexEntry] = {}
        self._scan_locks: dict[str, asyncio.Lock] = {}
        self.media = MediaService(self)

    async def list_devices(self) -> list[DeviceInfo]:
        batches = await asyncio.gather(
            *(provider.list_devices() for provider in self.providers),
            return_exceptions=True,
        )
        devices: list[DeviceInfo] = []
        first_error: DeviceError | None = None
        for batch in batches:
            if isinstance(batch, DeviceError):
                first_error = first_error or batch
            elif isinstance(batch, BaseException):
                first_error = first_error or DeviceError(
                    "device_scan_failed",
                    "PhoneSync could not check for connected devices.",
                    action="Reconnect the cable and try again.",
                    status_code=503,
                )
            else:
                devices.extend(batch)

        connected_ids = {
            device.id for device in devices if device.status == DeviceStatus.CONNECTED
        }
        for cached_id in list(self._index):
            if cached_id not in connected_ids:
                self._index.pop(cached_id, None)
                self.media.clear_device(cached_id)

        if not devices and first_error is not None:
            raise first_error
        return devices

    async def pair(self, device_id: str) -> DeviceInfo:
        provider = self.provider_for(device_id)
        device = await provider.pair(device_id)
        self._index.pop(device_id, None)
        return device

    async def media_page(
        self,
        device_id: str,
        *,
        offset: int,
        limit: int,
        kind: MediaKind | None,
        refresh: bool,
    ) -> MediaPage:
        items, scanned_at, from_index = await self._media_index(device_id, refresh=refresh)
        filtered = [item for item in items if kind is None or item.kind == kind]
        page = filtered[offset : offset + limit]
        next_offset = offset + limit if offset + limit < len(filtered) else None
        return MediaPage(
            device_id=device_id,
            items=page,
            total=len(filtered),
            offset=offset,
            limit=limit,
            next_offset=next_offset,
            scanned_at=scanned_at,
            from_memory_index=from_index,
        )

    async def _media_index(
        self, device_id: str, *, refresh: bool
    ) -> tuple[list[MediaItem], datetime, bool]:
        now = datetime.now(timezone.utc)
        cached = self._index.get(device_id)
        if cached and not refresh and now - cached.scanned_at < INDEX_TTL:
            return cached.items, cached.scanned_at, True

        lock = self._scan_locks.setdefault(device_id, asyncio.Lock())
        async with lock:
            # Another request may have completed the scan while we waited.
            now = datetime.now(timezone.utc)
            cached = self._index.get(device_id)
            if cached and not refresh and now - cached.scanned_at < INDEX_TTL:
                return cached.items, cached.scanned_at, True

            provider = self.provider_for(device_id)
            try:
                items = await provider.list_media(device_id)
            except DeviceError:
                self._index.pop(device_id, None)
                raise
            scanned_at = datetime.now(timezone.utc)
            self.media.clear_device(device_id)
            self._index[device_id] = _IndexEntry(scanned_at, items, {i.id: i for i in items})
            return items, scanned_at, False

    async def get_item(self, device_id: str, item_id: str) -> MediaItem:
        items, _, _ = await self._media_index(device_id, refresh=False)
        item = self._index[device_id].lookup.get(item_id)
        if item:
            return item
        raise DeviceError(
            "media_not_found",
            "That photo is no longer in the library listing.",
            action="Refresh the library and try again.",
            status_code=404,
        )

    async def get_items(self, device_id: str, item_ids: list[str]) -> list[MediaItem]:
        items, _, _ = await self._media_index(device_id, refresh=False)
        by_id = self._index[device_id].lookup
        missing = [item_id for item_id in item_ids if item_id not in by_id]
        if missing:
            raise DeviceError(
                "media_not_found",
                f"{len(missing)} selected item(s) are no longer in the library listing.",
                action="Refresh the library and select again.",
                status_code=404,
            )
        # Preserve selection order, drop duplicates.
        seen: set[str] = set()
        result: list[MediaItem] = []
        for item_id in item_ids:
            if item_id not in seen:
                seen.add(item_id)
                result.append(by_id[item_id])
        return result

    def library_counts(self) -> dict[str, dict[str, int]]:
        """Counts from the RAM index only; never triggers a device scan.

        Empty dict when no library has been scanned yet (diagnostics
        reports counts only "if known").
        """
        counts: dict[str, dict[str, int]] = {}
        for device_id, entry in self._index.items():
            per_kind = {"total": len(entry.items), "photo": 0, "video": 0,
                        "live_photo": 0, "screenshots": 0}
            for item in entry.items:
                per_kind[item.kind.value] += 1
                if item.is_screenshot:
                    per_kind["screenshots"] += 1
            counts[device_id] = per_kind
        return counts

    def provider_for(self, device_id: str) -> DeviceProvider:
        for provider in self.providers:
            if provider.owns(device_id):
                return provider
        raise DeviceError(
            "device_not_found",
            "That device is no longer connected.",
            action="Reconnect it, wait for the connected badge, then try again.",
            status_code=404,
        )
