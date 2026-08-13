"""FakeCamera uses a real socket.socketpair(), the same technique used
mid-session to prove the multi-chunk JSON fix, rather than a mocking
framework, so _send()/_read_json() run their real code against a real
socket we control both ends of."""

import json
import socket
import threading
from typing import Any

import pytest


class FakeCamera:
    def __init__(self) -> None:
        self.server_socket, self.client_socket = socket.socketpair()
        self.client_socket.settimeout(2.0)
        self.received: list[dict[str, Any]] = []
        self._responses: list[bytes] = []
        self._thread: threading.Thread | None = None

    def queue_response(self, response: dict[str, Any]) -> None:
        self._responses.append(json.dumps(response).encode("utf-8"))

    def queue_raw(self, raw: bytes) -> None:
        self._responses.append(raw)

    def start(self) -> None:
        def _serve() -> None:
            try:
                data = self.server_socket.recv(65536)
            except OSError:
                return
            if not data:
                return
            try:
                self.received.append(json.loads(data.decode("utf-8")))
            except json.JSONDecodeError:
                self.received.append({"_raw": data})
            self.server_socket.sendall(b"".join(self._responses))
            self._responses.clear()

        self._thread = threading.Thread(target=_serve, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self.server_socket.close()
        self.client_socket.close()


@pytest.fixture
def fake_camera():
    cam = FakeCamera()
    yield cam
    cam.close()


def pytest_addoption(parser):
    parser.addoption("--host", action="store", default=None,
                      help="IP address of the bench camera for hardware tests (required)")