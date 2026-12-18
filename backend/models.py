from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class DeviceStatus(str, Enum):
    CONNECTED = "connected"
    TRUST_REQUIRED = "trust_required"
    LOCKED = "locked"
    UNAVAILABLE = "unavailable"
    DISCONNECTED = "disconnected"


class MediaKind(str, Enum):
    PHOTO = "photo"
    VIDEO = "video"
    LIVE_PHOTO = "live_photo"


class DeviceInfo(BaseModel):
    id: str
    platform: str
    name: str
    model: str | None = None
    os_version: str | None = None
    connection: str
    status: DeviceStatus
    message: str
    udid_suffix: str | None = None


class MediaItem(BaseModel):
    id: str
    device_id: str
    name: str
    path: str
    folder: str
    kind: MediaKind
    extension: str
    size_bytes: int = Field(ge=0)
    modified_at: datetime | None = None
    companion_path: str | None = None
    companion_size_bytes: int | None = Field(default=None, ge=0)

    @property
    def total_size_bytes(self) -> int:
        return self.size_bytes + (self.companion_size_bytes or 0)


class MediaPage(BaseModel):
    device_id: str
    items: list[MediaItem]
    total: int
    offset: int
    limit: int
    next_offset: int | None = None
    scanned_at: datetime
    from_memory_index: bool


class PairResult(BaseModel):
    device: DeviceInfo


class Health(BaseModel):
    ok: bool = True
    app: str = "PhoneSync"
    stage: str = "D — Wi-Fi QR upload"
    mock_mode: bool = False


class SaveStructure(str, Enum):
    FLAT = "flat"
    YEAR_MONTH = "year_month"


class SaveFormat(str, Enum):
    ORIGINAL = "original"
    JPG = "jpg"
    BOTH = "both"


class LivePhotoOption(str, Enum):
    BOTH = "both"
    STILL = "still"
    VIDEO = "video"


class SaveRequest(BaseModel):
    item_ids: list[str] = Field(min_length=1)
    destination: str
    structure: SaveStructure = SaveStructure.FLAT
    format: SaveFormat = SaveFormat.ORIGINAL
    live_photo: LivePhotoOption = LivePhotoOption.BOTH
    skip_existing: bool = True
    delete_after: bool = False


class SaveJobState(str, Enum):
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class SaveJobProgress(BaseModel):
    job_id: str
    device_id: str
    state: SaveJobState
    destination: str
    total: int
    done: int = 0
    saved: int = 0
    skipped: int = 0
    failed: int = 0
    deleted: int = 0
    bytes_done: int = 0
    bytes_total: int = 0
    current_name: str | None = None
    errors: list[str] = Field(default_factory=list)


class AppSettings(BaseModel):
    destination: str
    suggested_destination: str
    structure: SaveStructure = SaveStructure.FLAT
    format: SaveFormat = SaveFormat.ORIGINAL
    live_photo: LivePhotoOption = LivePhotoOption.BOTH
    skip_existing: bool = True
    theme: str = "auto"
    thumbnail_size: int = 152


class SettingsUpdate(BaseModel):
    destination: str | None = None
    structure: SaveStructure | None = None
    format: SaveFormat | None = None
    live_photo: LivePhotoOption | None = None
    skip_existing: bool | None = None
    theme: str | None = None
    thumbnail_size: int | None = None


class PhotoInfo(BaseModel):
    name: str
    kind: MediaKind
    size_bytes: int
    path: str
    modified_at: datetime | None = None
    width: int | None = None
    height: int | None = None
    camera: str | None = None
    lens: str | None = None
    focal_length: str | None = None
    aperture: str | None = None
    iso: int | None = None
    date_taken: str | None = None
    has_location: bool = False


class UploadSessionRequest(BaseModel):
    destination: str | None = None


class ReceivedFileInfo(BaseModel):
    name: str
    size: int
    at: datetime
    skipped: bool = False


class UploadSessionStatus(BaseModel):
    active: bool
    token: str | None = None
    short_code: str | None = None
    url: str | None = None
    lan_ip: str | None = None
    expires_at: datetime | None = None
    destination: str | None = None
    computer_name: str | None = None
    received: list[ReceivedFileInfo] = Field(default_factory=list)
    received_count: int = 0
    received_bytes: int = 0


class UploadSessionInfo(BaseModel):
    """What the phone page may see: no token, no library, just the target."""

    computer_name: str
    destination_name: str
    expires_at: datetime
