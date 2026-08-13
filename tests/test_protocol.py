# tests/test_protocol.py
from u3000py.protocol import MessageID, SetStatusParam, StatusParam, WifiMode


def test_messageid_values_match_decompiled_source():
    assert MessageID.GET_FILE == 1285
    assert MessageID.PUT_FILE == 1286  # easy pair to transpose by accident
    assert MessageID.START_SESSION == 257
    assert MessageID.SET_STATUS == 2049
    assert MessageID.GET_STATUS == 2050


def test_no_duplicate_messageid_values():
    values = [m.value for m in MessageID]
    assert len(values) == len(set(values))


def test_set_status_param_separator_conventions():
    assert SetStatusParam.WIFI_PREFIX == "wifi_set;"        # ';' baked in
    assert SetStatusParam.HOTSPOT_ADD == "hotspot_add"      # caller adds ';'
    assert SetStatusParam.DELETE_FILE_PREFIX == "delfile_index;"


def test_wifi_mode_values():
    assert WifiMode.AP.value == "ap"
    assert WifiMode.STA.value == "sta"
    assert WifiMode.OFF.value == "off"

def test_status_param_strings_are_unique():
    from u3000py.protocol import StatusParam
    values = [v for k, v in vars(StatusParam).items() if not k.startswith("_")]
    assert len(values) == len(set(values))