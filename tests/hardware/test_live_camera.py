"""Read-only smoke tests against the bench camera. Deliberately
conservative: no destructive ops, no WiFi mode changes.
Formalizes the ad-hoc checks run by hand throughout.
"""

import pytest

pytestmark = pytest.mark.hardware


def test_connects_and_reports_device_info(cam):
    assert cam.get_device_info().channel_num >= 1


def test_system_status_has_expected_fields(cam):
    status = cam.get_system_status()
    assert status.rec_status in ("recording", "stopped")
    assert status.sdcard == "inserted"


def test_can_list_continuous_recordings(cam):
    from u3000py import VideoCategory
    assert isinstance(cam.list_files(VideoCategory.CONTINUOUS), list)


def test_liveview_data_round_trips(cam):
    assert cam.get_liveview_data().gps in ("connected", "disconnected")