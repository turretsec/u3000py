"""Synchronous client for the Thinkware U3000's TCP control protocol."""

from __future__ import annotations

import json
import socket
import time
from pathlib import Path
from typing import Any, Callable
from datetime import datetime

from .exceptions import NotConnectedError, ProtocolError, ThinkLinkError, raise_for_rval
from .models import (
    DeviceInfo, FileEntry, GpsInfo, SpaceInfo, SystemStatus,
    VideoCategory, VideoFile, WifiInfo, LiveViewData, HotspotInfo
)
from .protocol import COMMAND_PORT, DATA_PORT, MessageID, StatusParam, SetStatusParam, WifiMode

_decoder = json.JSONDecoder()

_CATEGORY_DIRS: dict[VideoCategory, str] = {
    VideoCategory.CONTINUOUS: "/tmp/SD0/cont_rec",
    VideoCategory.EVENT: "/tmp/SD0/evt_rec",
    VideoCategory.PARKING: "/tmp/SD0/parking_rec",
    VideoCategory.MANUAL: "/tmp/SD0/manual_rec",
}


def _read_json(sock: socket.socket, buf: bytes = b"") -> tuple[dict[str, Any], bytes]:
    """Pass in leftover bytes from a previous call as `buf`. If more than
    one JSON object arrives in the same recv(), the bytes after the first
    object are returned, not discarded."""
    while True:
        try:
            text = buf.decode("utf-8", errors="strict")
            obj, end = _decoder.raw_decode(text)
            return obj, text[end:].lstrip().encode("utf-8")
        except (json.JSONDecodeError, UnicodeDecodeError):
            pass
        chunk = sock.recv(4096)
        if not chunk:
            raise ProtocolError("Connection closed by camera mid-response")
        buf += chunk


class ThinkLinkClient:
    def __init__(
        self,
        host: str,
        command_port: int = COMMAND_PORT,
        data_port: int = DATA_PORT,
        timeout: float = 5.0,
        data_timeout: float = 60.0,
        client_ip: str | None = None,
    ) -> None:
        self.host = host
        self.command_port = command_port
        self.data_port = data_port
        self.timeout = timeout
        self.data_timeout = data_timeout
        self.client_ip = client_ip or self._detect_local_ip()

        self._cmd_sock: socket.socket | None = None
        self._data_sock: socket.socket | None = None
        self._token: int | None = None
        self._browse_mode_active = False

        self._notifications: list[dict[str, Any]] = []

    @property
    def is_connected(self) -> bool:
        return self._token is not None

    @property
    def liveview_url(self) -> str:
        return f"rtsp://{self.host}/live"

    def connect(self) -> None:
        """Data socket opens FIRST, before any command-socket traffic at
        all, confirmed empirically. Opening it later (e.g. only right
        before GET_FILE) caused a download to hang with zero network
        activity."""
        if self.is_connected:
            return

        self._data_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._data_sock.settimeout(self.data_timeout)
        self._data_sock.connect((self.host, self.data_port))

        self._cmd_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._cmd_sock.settimeout(self.timeout)
        self._cmd_sock.connect((self.host, self.command_port))

        resp = self._send(MessageID.START_SESSION)
        self._token = resp["param"]

        self._send(MessageID.SET_CLNT_INFO, param=self.client_ip, type="TCP")
        self._send(MessageID.APP_CONNECT)

    def disconnect(self) -> None:
        if self._cmd_sock is not None:
            try:
                self._send(MessageID.APP_DISCONNECT)
            except Exception:
                pass  # best-effort, closing the socket regardless, including on timeouts
            self._cmd_sock.close()
        if self._data_sock is not None:
            self._data_sock.close()

        self._cmd_sock = None
        self._data_sock = None
        self._token = None
        self._browse_mode_active = False

    def reconnect(self) -> None:
        self.disconnect()
        self.connect()

    def __enter__(self) -> "ThinkLinkClient":
        self.connect()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.disconnect()

    def get_device_info(self) -> DeviceInfo:
        resp = self._send(MessageID.GET_STATUS, param=StatusParam.DEVICE)
        return DeviceInfo.model_validate(resp["param"])

    def get_system_status(self) -> SystemStatus:
        resp = self._send(MessageID.GET_STATUS, param=StatusParam.SYSTEM)
        return SystemStatus.model_validate(resp["param"])

    def get_space_info(self) -> SpaceInfo:
        resp = self._send(MessageID.GET_STATUS, param=StatusParam.SPACE)
        return SpaceInfo.model_validate(resp["param"])

    def get_gps_info(self) -> GpsInfo:
        resp = self._send(MessageID.GET_STATUS, param=StatusParam.GPS)
        return GpsInfo.model_validate(resp["param"])

    def get_wifi_info(self) -> WifiInfo:
        resp = self._send(MessageID.GET_STATUS, param=StatusParam.WIFI_INFO)
        return WifiInfo.model_validate(resp["param"])
    
    def get_liveview_data(self) -> LiveViewData:
        resp = self._send(MessageID.GET_STATUS, param=StatusParam.LIVEVIEW)
        return LiveViewData.model_validate(resp["param"])

    def list_dir(self, path: str) -> list[FileEntry]:
        resp = self._send(MessageID.LS, param=path)
        return [FileEntry.model_validate(entry) for entry in resp["listing"]]

    def list_files(self, category: VideoCategory) -> list[VideoFile]:
        directory = _CATEGORY_DIRS[category]
        entries = self.list_dir(directory)
        return [VideoFile.from_entry(e, category, directory) for e in entries]

    def download(
        self,
        path: str,
        dest: str | Path | None = None,
        *,
        progress: Callable[[int, int], None] | None = None,
    ) -> bytes | Path:
        """Switches into browse mode first, confirmed required for
        GET_FILE specifically, unlike LS. This is the one operation
        confirmed to interrupt the camera's normal recording."""
        if self._data_sock is None:
            raise NotConnectedError("Not connected. Call connect() first.")

        self._ensure_browse_mode()

        resp = self._send(MessageID.GET_FILE, param=path, fetch_size=0, offset=0)
        size = resp["size"]

        buf = bytearray()
        while len(buf) < size:
            chunk = self._data_sock.recv(65536)
            if not chunk:
                raise ProtocolError(
                    f"Camera closed data connection early: got {len(buf)} of {size} bytes"
                )
            buf.extend(chunk)
            if progress is not None:
                progress(len(buf), size)

        if dest is not None:
            dest = Path(dest)
            if dest.is_dir():
                dest = dest / Path(path).name
            dest.write_bytes(buf)
            return dest
        return bytes(buf)
    
    # ------------------------------------------------------------------
    # Camera configuration & housekeeping
    # ------------------------------------------------------------------

    def rtsp_on(self) -> None:
        """NOT fully verified: the ack succeeds (rval 0), but there is no
        confirmed proof the live stream itself starts. GET_STATUS "system"
        doesn't reflect this (the real app doesn't check it either, it
        trusts the ack). A raw TCP probe of port 554 stayed open regardless
        of state, so that's not a useful signal either. A live VLC test
        against rtsp://<host>/live failed to connect during this
        investigation. Root cause not found; low priority since nothing
        else in this library depends on it.
        """
        self._send(MessageID.SET_STATUS, param=SetStatusParam.RTSP_ON)

    def rtsp_off(self) -> None:
        """See rtsp_on(); same unresolved verification gap."""
        self._send(MessageID.SET_STATUS, param=SetStatusParam.RTSP_OFF)

    def set_channel(self, front: bool) -> None:
        param = SetStatusParam.CHANNEL_FRONT if front else SetStatusParam.CHANNEL_REAR
        self._send(MessageID.SET_STATUS, param=param)

    def set_dual_resolution(self, enabled: bool) -> None:
        """The on/off values are inferred from the convention every other
        toggle in this protocol uses. Not independently confirmed.
        Wire format and msg_id are confirmed; the accepted values are a
        reasonable guess, not a verified fact."""
        value = "on" if enabled else "off"
        self._send(MessageID.SET_STATUS, param=f"{SetStatusParam.DUAL_RESOLUTION};{value}")

    def set_front_only(self, enabled: bool) -> None:
        """Same caveat as set_dual_resolution(): on/off inferred by
        convention, not independently confirmed."""
        value = "on" if enabled else "off"
        self._send(MessageID.SET_STATUS, param=f"{SetStatusParam.FRONT_ONLY};{value}")

    def set_audio_recording(self, enabled: bool) -> None:
        param = SetStatusParam.AUDIO_REC_ON if enabled else SetStatusParam.AUDIO_REC_OFF
        self._send(MessageID.SET_STATUS, param=param)

    def make_thumbnail(self, path: str) -> None:
        """Confirmed via hardware test: requires browse mode, same as
        download(). Times out otherwise while recording is active."""
        self._ensure_browse_mode()
        self._send(MessageID.MAKE_THUMBNAIL, param=path)

    def lock_db(self) -> None:
        self._send(MessageID.DB_LOCK)

    def unlock_db(self) -> None:
        self._send(MessageID.DB_UNLOCK)

    def restart_wifi(self) -> None:
        self._send(MessageID.WIFI_RESTART)

    def reset_gps(self) -> None:
        self._send(MessageID.SET_STATUS, param=SetStatusParam.GPS_RESET)

    def reset_adas(self) -> None:
        self._send(MessageID.SET_STATUS, param=SetStatusParam.ADAS_RESET)

    def reset_settings(self, *, confirm: bool = False) -> None:
        if not confirm:
            raise ValueError("This resets all camera settings to factory defaults. Pass confirm=True.")
        self._send(MessageID.SET_STATUS, param=SetStatusParam.CONFIG_INIT)

    def reset_system(self, *, confirm: bool = False) -> None:
        if not confirm:
            raise ValueError("This performs a full system reset. Pass confirm=True.")
        self._send(MessageID.SET_STATUS, param=SetStatusParam.SYSTEM_RESET)

    def format_sdcard(self, *, confirm: bool = False) -> None:
        if not confirm:
            raise ValueError("This formats the SD card and destroys all recordings. Pass confirm=True.")
        self._send(MessageID.SET_STATUS, param=SetStatusParam.FORMAT)

    def delete_file(self, index: int, *, confirm: bool = False) -> None:
        """index's meaning is unconfirmed; see module notes."""
        if not confirm:
            raise ValueError("This deletes a file from the camera. Pass confirm=True.")
        self._send(MessageID.SET_STATUS, param=f"{SetStatusParam.DELETE_FILE_PREFIX}{index}")

    def set_sync_time(self, dt: datetime) -> None:
        """Confirmed NOT to work with an ISO 8601 string. The command
        acks successfully but the camera's clock does not change. Correct
        format still unknown."""
        self._send(MessageID.SET_STATUS, param=f"{SetStatusParam.SET_TIME_PREFIX}{dt.isoformat()}")

    # ------------------------------------------------------------------
    # WiFi / hotspot / provisioning
    # ------------------------------------------------------------------

    def get_ap_info(self) -> dict[str, Any]:
        """Confirmed on hardware to fail with ResourceBusyError on this
        unit while in normal STA mode. Prerequisite not yet found, the
        same shape as the make_thumbnail/db_lock mysteries that turned
        out to need browse mode, though that is not confirmed to be the
        fix here too."""
        return self._send(MessageID.AP_INFO, param="ap_info")

    def get_wifi_scan_info(self) -> dict[str, Any]:
        """Same caveat as get_ap_info()."""
        return self._send(MessageID.SCAN_INFO, param="scan_info")

    def connect_to_ap(self, ssid: str, password: str, *, confirm: bool = False) -> None:
        if not confirm:
            raise ValueError("This changes which network the camera connects to. Pass confirm=True.")
        self._send(MessageID.AP_CONNECT, param=f"SSID={ssid},pwd={password};")

    def connect_to_scanned_network(self, ssid: str, password: str, *, confirm: bool = False) -> None:
        if not confirm:
            raise ValueError("This changes which network the camera connects to. Pass confirm=True.")
        self._send(MessageID.SCAN_CONNECT, param=f"SSID={ssid},pwd={password};")

    def set_wifi_credentials(self, ssid: str, password: str, *, confirm: bool = False) -> None:
        if not confirm:
            raise ValueError("This changes the camera's own WiFi credentials. Pass confirm=True.")
        self._send(MessageID.SET_STATUS, param=f"{SetStatusParam.WIFI_PREFIX}{ssid},{password}")

    def get_hotspot_info(self) -> HotspotInfo:
        resp = self._send(MessageID.GET_STATUS, param=StatusParam.HOTSPOT_INFO)
        return HotspotInfo.model_validate(resp["param"])

    def add_hotspot(self, ssid: str, password: str) -> None:
        self._send(MessageID.SET_STATUS, param=f"{SetStatusParam.HOTSPOT_ADD};{ssid},{password}")

    def delete_hotspot(self, ssid: str, password: str) -> None:
        self._send(MessageID.SET_STATUS, param=f"{SetStatusParam.HOTSPOT_DEL};{ssid},{password}")

    def rename_hotspot(self, index: int, ssid: str, password: str) -> None:
        self._send(
            MessageID.SET_STATUS,
            param=f"{SetStatusParam.HOTSPOT_RENAME};{index},{ssid},{password}",
        )

    def connect_hotspot(self, index: int, *, confirm: bool = False) -> None:
        if not confirm:
            raise ValueError("This changes the camera's active hotspot connection. Pass confirm=True.")
        self._send(MessageID.SET_STATUS, param=f"{SetStatusParam.HOTSPOT_INDEX};{index}")

    def set_provisioning(self, language: str, timezone: str, locale_id: str) -> None:
        self._send(
            MessageID.SET_STATUS,
            param=SetStatusParam.PROVISIONING,
            lng=language,
            tz=timezone,
            local_id=locale_id,
        )

    def get_current_ap(self) -> dict[str, Any]:
        """Confirmed on hardware to return {"type": "unknown", "param": -1},
        the camera's standard "don't recognize this status string"
        fallback. Either firmware-version skew from the app source this
        was pulled from, or not implemented on this unit at all."""
        return self._send(MessageID.GET_STATUS, param=StatusParam.CURR_SSID)

    def delete_ap(self, index: int) -> None:
        self._send(MessageID.SET_STATUS, param=f"{SetStatusParam.AP_DEL};{index}")

    def delete_all_aps(self, *, confirm: bool = False) -> None:
        if not confirm:
            raise ValueError("This deletes every saved access point. Pass confirm=True.")
        self._send(MessageID.SET_STATUS, param=SetStatusParam.AP_DEL_ALL)

    def set_wifi_mode(self, mode: WifiMode, *, confirm: bool = False) -> None:
        if not confirm:
            raise ValueError(
                "This changes the camera's WiFi mode and may disconnect your "
                "current session immediately. Pass confirm=True."
            )
        param = {
            WifiMode.AP: SetStatusParam.WIFI_MODE_AP,
            WifiMode.STA: SetStatusParam.WIFI_MODE_STA,
            WifiMode.OFF: SetStatusParam.WIFI_MODE_OFF,
        }[mode]
        self._send(MessageID.SET_STATUS, param=param)

    # ------------------------------------------------------------------
    # Diagnostics
    #
    # Genuinely separate from WiFi/hotspot management. These ended up
    # bundled into that section during incremental development, but
    # none of them are wifi-specific.
    # ------------------------------------------------------------------

    def get_modem_info(self) -> dict[str, Any]:
        """This unit is presumably WiFi-only. A failure/empty response
        here is likely confirmation of that, not a bug."""
        return self._send(MessageID.GET_STATUS, param=StatusParam.MODEM_INFO)

    def get_parking_event(self) -> dict[str, Any]:
        """Confirmed on hardware to return {"type": "unknown", "param": -1}.
        Same caveat as get_current_ap()."""
        return self._send(MessageID.GET_STATUS, param=StatusParam.PARKING_EVENT)

    def get_state_history(self, index: int) -> dict[str, Any]:
        """Confirmed on hardware to return {"type": "unknown", "param": -1}.
        Same caveat as get_current_ap()."""
        return self._send(MessageID.GET_STATUS, param=f"{StatusParam.STATE_HISTORY_PREFIX};{index}")

    def reset_modem(self, *, confirm: bool = False) -> None:
        if not confirm:
            raise ValueError("This resets the device's IoT/modem subsystem. Pass confirm=True.")
        self._send(MessageID.SET_STATUS, param=SetStatusParam.IOT_RESET)

    def _ensure_browse_mode(self) -> None:
        if self._browse_mode_active:
            return
        self._send(MessageID.APP_SWITCH_TO_MAIN)
        time.sleep(1)
        self._send(MessageID.APP_SWITCH_TO_THUMB)
        self._send(MessageID.SET_CLNT_INFO, param=self.client_ip, type="TCP")
        time.sleep(1)
        self._browse_mode_active = True

    def _send(self, msg_id: int, **fields: Any) -> dict[str, Any]:
        if self._cmd_sock is None:
            raise NotConnectedError("Not connected. Call connect() first.")

        message: dict[str, Any] = {
            "token": self._token if self._token is not None else 1,
            "msg_id": int(msg_id),
        }
        message.update(fields)

        self._cmd_sock.sendall(json.dumps(message).encode("utf-8"))

        buf = b""
        for _ in range(10):
            resp, buf = _read_json(self._cmd_sock, buf)
            if resp.get("msg_id") == int(msg_id):
                break
            self._notifications.append(resp)
        else:
            raise ProtocolError(f"No response for msg_id={msg_id} after 10 unrelated messages")

        if "rval" not in resp:
            raise ProtocolError(f"Response missing 'rval': {resp!r}")
        raise_for_rval(resp["rval"], int(msg_id))
        return resp

    @staticmethod
    def _detect_local_ip() -> str:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("8.8.8.8", 80))
            return probe.getsockname()[0]
        finally:
            probe.close()