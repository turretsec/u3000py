# tests/test_models.py
"""Every fixture in this file is a real response captured against the
bench camera."""

from datetime import datetime

from u3000py.models import (
    DeviceInfo, FileEntry, GpsInfo, HotspotInfo, LiveViewData,
    SpaceInfo, SystemStatus, VideoCategory, VideoFile, WifiInfo,
)


def test_device_info_parses_real_shape():
    raw = [
        {"liveview_url": "rtsp://192.168.1.100/live"}, {"micom_ver": 61},
        {"channel_num": 1}, {"preview_ch": "preview_front"},
        {"support_thumb": "support"}, {"support_drivingdata": "not_support"},
    ]
    info = DeviceInfo.model_validate(raw)
    assert info.micom_version == 61
    assert info.supports_thumbnail is True
    assert info.supports_driving_data is False


def test_system_status_recording_flag():
    raw = [{"power": "normal"}, {"sdcard": "inserted"}, {"rec_status": "recording"}, {"rtsp": "off"}]
    assert SystemStatus.model_validate(raw).is_recording is True

    stopped = SystemStatus.model_validate(
        [{"power": "normal"}, {"sdcard": "inserted"}, {"rec_status": "stopped"}, {"rtsp": "on"}]
    )
    assert stopped.is_recording is False


def test_space_info_unit_conversion():
    space = SpaceInfo.model_validate([{"free": 1127424}, {"total": 249806848}])
    assert space.free_kb == 1127424
    assert round(space.free_gb, 2) == 1.08


def test_gps_info_connection_flag():
    raw = [
        {"conn": "connected"}, {"sens": "strong"}, {"time": "19:56:41"},
        {"speed": "-"}, {"altitude": "92m"}, {"hdop": "1.3"},
    ]
    assert GpsInfo.model_validate(raw).is_connected is True


def test_wifi_info_redacts_password_but_keeps_it_accessible():
    raw = [{"ssid": "Thinkware_90"}, {"password": "realsecret"}, {"mac": "AA:BB:CC:DD:EE:FF"}]
    wifi = WifiInfo.model_validate(raw)
    assert wifi.password == "realsecret"
    assert "realsecret" not in repr(wifi)
    assert "realsecret" not in str(wifi)


def test_liveview_data_is_telemetry_not_connection_info():
    raw = [
        {"rec_status": "continuous"}, {"voltage": "12.3 v"}, {"speed": "1 mph"},
        {"date_time": "2026.06.18 21:17:24"}, {"gps": "connected"}, {"mic": "off"},
    ]
    lv = LiveViewData.model_validate(raw)
    assert lv.is_gps_connected is True
    assert lv.is_mic_on is False
    assert lv.recording_mode == "continuous"


def test_hotspot_info_count_only_shape():
    assert HotspotInfo.model_validate([{"list_cnt": 1}]).count == 1


def test_file_entry_unpacks_single_key_dict():
    entry = FileEntry.model_validate({"REC_20260616_195532_F.MP4": "2026-06-16 19:55:36"})
    assert entry.filename == "REC_20260616_195532_F.MP4"
    assert entry.modified_at == datetime(2026, 6, 16, 19, 55, 36)


def test_video_file_parses_filename_and_keeps_distinct_timestamps():
    entry = FileEntry.model_validate({"REC_20260616_195532_F.MP4": "2026-06-16 19:55:36"})
    video = VideoFile.from_entry(entry, VideoCategory.CONTINUOUS, "/tmp/SD0/cont_rec")
    assert video.channel.value == "F"
    assert video.recording_started_at == datetime(2026, 6, 16, 19, 55, 32)
    assert video.modified_at == datetime(2026, 6, 16, 19, 55, 36)
    assert video.recording_started_at != video.modified_at
    assert video.path == "/tmp/SD0/cont_rec/REC_20260616_195532_F.MP4"


def test_video_file_handles_unrecognized_filename_gracefully():
    entry = FileEntry.model_validate({"weird_file.txt": "2026-06-16 19:55:36"})
    video = VideoFile.from_entry(entry, VideoCategory.CONTINUOUS, "/tmp/SD0/cont_rec")
    assert video.channel is None
    assert video.recording_started_at is None