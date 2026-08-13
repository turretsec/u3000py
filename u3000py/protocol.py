"""Wire-level constants for the Thinkware U3000's TCP control protocol.

Every value here has been confirmed by hand, against real hardware. 
See docs/protocol-reference.md for the larger, less-certain 
reverse-engineered command set this device supports.
"""

from enum import IntEnum, Enum

COMMAND_PORT = 7878
DATA_PORT = 8787

class WifiMode(str, Enum):
    AP = "ap"
    STA = "sta"
    OFF = "off"


class MessageID(IntEnum):
    START_SESSION = 257
    SET_CLNT_INFO = 261
    LS = 1282
    GET_FILE = 1285
    PUT_FILE = 1286
    GET_STATUS = 2050
    APP_CONNECT = 2052
    APP_DISCONNECT = 2053
    APP_SWITCH_TO_MAIN = 2054
    APP_SWITCH_TO_THUMB = 2058
    MAKE_THUMBNAIL = 2057
    DB_LOCK = 2059
    DB_UNLOCK = 2060
    WIFI_RESTART = 2056
    SET_STATUS = 2049
    AP_INFO = 2070
    AP_CONNECT = 2071
    SCAN_INFO = 2072
    SCAN_CONNECT = 2073


class StatusParam:
    """Param strings for GET_STATUS."""

    DEVICE = "device"
    SYSTEM = "system"
    SPACE = "space"
    GPS = "gps"
    WIFI_INFO = "wifi_info"
    LIVEVIEW = "liveview"
    HOTSPOT_INFO = "hotspot_info"
    CURR_SSID = "curr_ssid"
    MODEM_INFO = "modem_info"
    PARKING_EVENT = "parking_event"
    STATE_HISTORY_PREFIX = "state_history"

class SetStatusParam:
    """Param strings for SET_STATUS. Confirmed from the decompiled
    Status.kt literal table."""

    RTSP_ON = "rtsp;on"
    RTSP_OFF = "rtsp;off"
    CHANNEL_FRONT = "preview_front"
    CHANNEL_REAR = "preview_rear"
    AUDIO_REC_ON = "voice_rec;on"
    AUDIO_REC_OFF = "voice_rec;off"
    GPS_RESET = "gps_reset"
    ADAS_RESET = "adas_reset"
    CONFIG_INIT = "cfg_init"
    SYSTEM_RESET = "system_reset"
    FORMAT = "format"
    DELETE_FILE_PREFIX = "delfile_index;"
    SET_TIME_PREFIX = "set_time;"
    WIFI_PREFIX = "wifi_set;"
    HOTSPOT_ADD = "hotspot_add"
    HOTSPOT_DEL = "hotspot_del"
    HOTSPOT_RENAME = "hotspot_rename"
    HOTSPOT_INDEX = "hotspot_index"
    PROVISIONING = "provisioning"
    AP_DEL = "ap_del"
    AP_DEL_ALL = "ap_all_del"
    IOT_RESET = "iot_reset"
    WIFI_MODE_AP = "wifi_mode;ap"
    WIFI_MODE_STA = "wifi_mode;sta"
    WIFI_MODE_OFF = "wifi_mode;off"
    FRONT_ONLY = "front_only"
    DUAL_RESOLUTION = "dual_resolution"
