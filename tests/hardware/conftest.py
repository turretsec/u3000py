import pytest
from u3000py import ThinkLinkClient


@pytest.fixture
def cam(request):
    host = request.config.getoption("--host")
    if not host:
        pytest.fail(
            "Hardware tests need a real camera IP. "
            "Run with: pytest -m hardware --host <camera-ip>"
        )
    with ThinkLinkClient(host) as client:
        yield client