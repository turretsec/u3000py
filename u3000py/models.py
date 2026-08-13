"""Two shapes:

- GET_STATUS responses come back as a list of single-key dicts over a
  FIXED set of fields. CameraStatusModel flattens that.
- LS responses are variable-length, each entry its own {filename:
  timestamp} pair. FileEntry unpacks one pair per instance instead.
"""

from __future__ import annotations

import re
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class CameraStatusModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    @model_validator(mode="before")
    @classmethod
    def _flatten(cls, data: Any) -> Any:
        if isinstance(data, list):
            merged: dict[str, Any] = {}
            for item in data:
                merged.update(item)
            return merged
        return data


class DeviceInfo(CameraStatusModel):
    liveview_url: str
    micom_version: int = Field(alias="micom_ver")
    channel_num: int
    preview_channel: str = Field(alias="preview_ch")
    supports_thumbnail: bool = Field(alias="support_thumb")
    supports_driving_data: bool = Field(alias="support_drivingdata")

    @field_validator("supports_thumbnail", "supports_driving_data", mode="before")
    @classmethod
    def _support_string_to_bool(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value == "support"
        return value


class SystemStatus(CameraStatusModel):
    power: str
    sdcard: str
    rec_status: str
    rtsp: str

    @property
    def is_recording(self) -> bool:
        return self.rec_status == "recording"


class SpaceInfo(CameraStatusModel):
    free_kb: int = Field(alias="free")
    total_kb: int = Field(alias="total")

    @property
    def free_gb(self) -> float:
        return self.free_kb / (1024 ** 2)

    @property
    def total_gb(self) -> float:
        return self.total_kb / (1024 ** 2)


class GpsInfo(CameraStatusModel):
    connection: str = Field(alias="conn")
    sensitivity: str = Field(alias="sens")
    time: str
    speed: str
    altitude: str
    hdop: str

    @property
    def is_connected(self) -> bool:
        return self.connection == "connected"


class WifiInfo(CameraStatusModel):
    """plaintext WiFi password over an unauthenticated
    socket. Real value stays on .password; repr()/str()"""

    ssid: str
    password: str
    mac: str

    def __repr_args__(self):
        return [("ssid", self.ssid), ("password", "***redacted***"), ("mac", self.mac)]


class FileEntry(BaseModel):
    """modified_at is confirmed NOT identical to the recording-start time
    in the filename, off by a few seconds, likely close vs. start."""

    filename: str
    modified_at: datetime

    @model_validator(mode="before")
    @classmethod
    def _from_single_key_dict(cls, data: Any) -> Any:
        if isinstance(data, dict) and len(data) == 1:
            (filename, modified_at), = data.items()
            return {"filename": filename, "modified_at": modified_at}
        return data


class VideoCategory(str, Enum):
    """Only CONTINUOUS confirmed via LS. Not independently verified."""

    CONTINUOUS = "cont_rec"
    EVENT = "evt_rec"
    PARKING = "parking_rec"
    MANUAL = "manual_rec"


class Channel(str, Enum):
    FRONT = "F"
    REAR = "R"


_FILENAME_RE = re.compile(r"^REC_(?P<date>\d{8})_(?P<time>\d{6})_(?P<channel>[FR])\.MP4$", re.IGNORECASE)


class VideoFile(BaseModel):
    filename: str
    path: str
    category: VideoCategory
    channel: Channel | None
    recording_started_at: datetime | None
    modified_at: datetime

    @classmethod
    def from_entry(cls, entry: FileEntry, category: VideoCategory, directory: str) -> "VideoFile":
        match = _FILENAME_RE.match(entry.filename)
        channel = None
        recording_started_at = None
        if match:
            channel = Channel(match.group("channel").upper())
            recording_started_at = datetime.strptime(
                match.group("date") + match.group("time"), "%Y%m%d%H%M%S"
            )
        return cls(
            filename=entry.filename,
            path=f"{directory}/{entry.filename}",
            category=category,
            channel=channel,
            recording_started_at=recording_started_at,
            modified_at=entry.modified_at,
        )
    
class LiveViewData(CameraStatusModel):
    """Parsed response from GET_STATUS "liveview": telemetry/overlay
    data, NOT RTSP connection info despite the name."""

    recording_mode: str = Field(alias="rec_status")
    voltage: str
    speed: str
    date_time: str
    gps: str
    mic: str

    @property
    def is_gps_connected(self) -> bool:
        return self.gps == "connected"

    @property
    def is_mic_on(self) -> bool:
        return self.mic == "on"
    

class HotspotInfo(CameraStatusModel):
    count: int = Field(alias="list_cnt")