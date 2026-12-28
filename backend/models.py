from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, field_validator, model_validator

from backend.filename_template import DEFAULT_TEMPLATE, validate_filename_template
from backend.screenshot import is_screenshot as _is_screenshot_heuristic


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
    # Pixel dimensions when known from metadata (usually unknown over AFC).
    width: int | None = Field(default=None, ge=1)
    height: int | None = Field(default=None, ge=1)
    # Heuristic (see backend/screenshot.py): PNG + screenshot-like name or
    # known iPhone screenshot dimensions. Computed when not set explicitly.
    is_screenshot: bool = False

    @model_validator(mode="after")
    def _flag_screenshot(self) -> "MediaItem":
        if not self.is_screenshot:
            self.is_screenshot = _is_screenshot_heuristic(
                self.name, self.extension, self.width, self.height, self.path
            )
        return self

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


def _validate_template_field(value: object) -> str:
    # ValueError from the helper becomes a 422 at the API layer.
    return validate_filename_template(value)


class SaveRequest(BaseModel):
    item_ids: list[str] = Field(min_length=1)
    destination: str
    structure: SaveStructure = SaveStructure.FLAT
    format: SaveFormat = SaveFormat.ORIGINAL
    live_photo: LivePhotoOption = LivePhotoOption.BOTH
    skip_existing: bool = True
    delete_after: bool = False
    # Stem template: {original} {date} {time} {index}; extension is kept.
    filename_template: str = DEFAULT_TEMPLATE

    @field_validator("filename_template")
    @classmethod
    def _check_filename_template(cls, value: object) -> str:
        return _validate_template_field(value)


class SaveJobState(str, Enum):
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class SaveJobProgress(BaseModel):
    journal_id: str = ""
    file_bytes: int = 0
    file_total: int = 0
    job_id: str
    device_id: str
    state: SaveJobState
    destination: str
    total: int
    done: int = 0
    saved: int = 0
    skipped: int = 0
    failed_ids: list[str] = Field(default_factory=list)
    failed: int = 0
    deleted: int = 0
    bytes_done: int = 0
    bytes_total: int = 0
    current_name: str | None = None
    errors: list[str] = Field(default_factory=list)
    # Low-disk-space heads-up at job creation (None when space is fine).
    warning: str | None = None
    free_bytes: int | None = None


class AppSettings(BaseModel):
    auto_shutdown: bool = True
    destination: str
    suggested_destination: str
    structure: SaveStructure = SaveStructure.FLAT
    format: SaveFormat = SaveFormat.ORIGINAL
    live_photo: LivePhotoOption = LivePhotoOption.BOTH
    skip_existing: bool = True
    theme: str = "auto"
    thumbnail_size: int = 152
    # Last 5 destinations used (save + Wi-Fi), most recent first.
    recent_destinations: list[str] = Field(default_factory=list)


class SettingsUpdate(BaseModel):
    auto_shutdown: bool | None = None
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
    shutter: str | None = None
    iso: int | None = None
    date_taken: str | None = None
    has_location: bool = False


class UploadSize(str, Enum):
    """Max dimension for JPG conversion (never upscales)."""

    ORIGINAL = "original"
    LARGE = "large"  # 2048 px
    MEDIUM = "medium"  # 1024 px


class UploadNaming(str, Enum):
    KEEP = "keep"  # keep names, except UUID stems are always renamed
    DATETIME = "datetime"  # IMG_YYYYMMDD_HHMMSS for every file


class UploadOptions(BaseModel):
    """How Wi-Fi-received files are stored. Bad enum values -> 422."""

    format: SaveFormat = SaveFormat.ORIGINAL
    size: UploadSize = UploadSize.ORIGINAL
    structure: SaveStructure = SaveStructure.FLAT
    naming: UploadNaming = UploadNaming.KEEP
    # Stem template applied after naming decides the base stem (keep /
    # datetime / UUID rename): {original} is that base stem.
    filename_template: str = DEFAULT_TEMPLATE

    @field_validator("filename_template")
    @classmethod
    def _check_filename_template(cls, value: object) -> str:
        return _validate_template_field(value)


class UploadSessionRequest(BaseModel):
    destination: str | None = None
    options: UploadOptions = Field(default_factory=UploadOptions)

    @field_validator("options", mode="before")
    @classmethod
    def _options_none_means_defaults(cls, value: object) -> object:
        return {} if value is None else value


class ReceivedFileInfo(BaseModel):
    name: str
    size: int
    at: datetime
    skipped: bool = False
    # Path relative to the session destination, e.g. "2024/01/IMG_1.JPG"
    # with structure=year_month, else just the name.
    relative_path: str | None = None


class UploadSessionStatus(BaseModel):
    phone_active: bool = False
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
    options: UploadOptions = Field(default_factory=UploadOptions)
    # Low-disk-space heads-up at session creation (None when space is fine).
    warning: str | None = None
    free_bytes: int | None = None


class UploadSessionInfo(BaseModel):
    remaining: list[str] = Field(default_factory=list)
    """What the phone page may see: no token, no library, just the target."""

    computer_name: str
    destination_name: str
    expires_at: datetime
    options: UploadOptions = Field(default_factory=UploadOptions)


class ShareTextRequest(BaseModel):
    """Clipboard snippet shared desktop->phone or phone->desktop.

    Empty text clears that direction's snippet.
    """

    text: str = Field(default="", max_length=100_000)
