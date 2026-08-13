# tests/test_exceptions.py
import pytest

from u3000py.exceptions import (
    FileBusyError, ResourceBusyError, SessionCorruptedError, CommandError, raise_for_rval,
)


def test_known_rval_codes_map_to_specific_exceptions():
    with pytest.raises(FileBusyError):
        raise_for_rval(-25, msg_id=1285)
    with pytest.raises(SessionCorruptedError):
        raise_for_rval(-14, msg_id=257)


def test_rval_minus_23_maps_to_resource_busy_regardless_of_msg_id():
    """Confirmed on hardware: -23 came from both DB_LOCK (2059) and the
    unrelated AP_INFO (2070). This is why it's ResourceBusyError, not
    DbLockedError. Both must map the same way."""
    with pytest.raises(ResourceBusyError):
        raise_for_rval(-23, msg_id=2059)
    with pytest.raises(ResourceBusyError):
        raise_for_rval(-23, msg_id=2070)


def test_unrecognized_negative_rval_still_raises_generically():
    with pytest.raises(CommandError) as exc_info:
        raise_for_rval(-999, msg_id=1)
    assert exc_info.value.rval == -999


def test_non_negative_rval_does_not_raise():
    raise_for_rval(0, msg_id=2050)