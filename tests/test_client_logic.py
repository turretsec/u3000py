# tests/test_client_logic.py
import json
import threading
import time

import pytest

from u3000py.client import ThinkLinkClient, _read_json
from u3000py.exceptions import NotConnectedError
from u3000py.protocol import WifiMode


@pytest.fixture
def disconnected_client():
    return ThinkLinkClient("192.168.1.100", client_ip="0.0.0.0")


@pytest.mark.parametrize("method_name,args", [
    ("reset_settings", ()), ("reset_system", ()), ("format_sdcard", ()),
    ("delete_file", (3,)), ("connect_to_ap", ("ssid", "pwd")),
    ("connect_to_scanned_network", ("ssid", "pwd")),
    ("set_wifi_credentials", ("ssid", "pwd")), ("connect_hotspot", (1,)),
    ("delete_all_aps", ()), ("reset_modem", ()),
])
def test_destructive_methods_refuse_without_confirm(disconnected_client, method_name, args):
    with pytest.raises(ValueError):
        getattr(disconnected_client, method_name)(*args)


def test_set_wifi_mode_refuses_without_confirm(disconnected_client):
    with pytest.raises(ValueError):
        disconnected_client.set_wifi_mode(WifiMode.STA)


def test_read_json_reassembles_response_split_across_multiple_packets(fake_camera):
    big_response = {
        "rval": 0, "msg_id": 1282,
        "listing": [{f"REC_2026061{i}_120000_F.MP4": "2026-06-19 00:00:00"} for i in range(50)],
    }
    payload = json.dumps(big_response).encode("utf-8")
    half = len(payload) // 2
    fake_camera.server_socket.sendall(payload[:half])

    def send_rest():
        time.sleep(0.05)
        fake_camera.server_socket.sendall(payload[half:])
    threading.Thread(target=send_rest).start()

    result, leftover = _read_json(fake_camera.client_socket)
    assert result["msg_id"] == 1282
    assert len(result["listing"]) == 50
    assert leftover == b""


def test_send_skips_unsolicited_notification_and_finds_real_response(fake_camera):
    client = ThinkLinkClient("192.168.1.100", client_ip="0.0.0.0")
    client._cmd_sock = fake_camera.client_socket
    client._token = 13

    fake_camera.queue_response({
        "token": 13, "msg_id": 7, "type": "put_file_complete",
        "param": [{"bytes received": 49}, {"md5sum": "abc123"}],
    })
    fake_camera.queue_response({"rval": 0, "msg_id": 1282, "listing": []})
    fake_camera.start()

    result = client._send(1282, param="/tmp")
    assert result["msg_id"] == 1282
    assert len(client._notifications) == 1
    assert client._notifications[0]["type"] == "put_file_complete"


def test_send_raises_not_connected_before_connect():
    client = ThinkLinkClient("192.168.1.100", client_ip="0.0.0.0")
    with pytest.raises(NotConnectedError):
        client._send(2050, param="system")

def test_read_json_preserves_leftover_bytes_when_two_objects_arrive_together():
    """Regression test for a real bug found via a Windows test failure:
    when two JSON objects arrive in the same recv(), the original
    implementation silently discarded the second one."""
    import socket as _socket

    server, client = _socket.socketpair()
    client.settimeout(2.0)
    try:
        obj1 = json.dumps({"msg_id": 7, "type": "notification"}).encode()
        obj2 = json.dumps({"msg_id": 1282, "rval": 0}).encode()
        server.sendall(obj1 + obj2)

        first, leftover = _read_json(client)
        assert first["msg_id"] == 7

        second, leftover = _read_json(client, leftover)
        assert second["msg_id"] == 1282
    finally:
        server.close()
        client.close()