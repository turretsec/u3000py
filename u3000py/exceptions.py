"""CommandError and subclasses mean the camera responded but reported
failure (rval < 0). ProtocolError means the response itself didn't match
what u3000py expects; a different failure mode, kept separate."""

from __future__ import annotations


class ThinkLinkError(Exception):
    """Base class for every exception this library raises on purpose."""


class NotConnectedError(ThinkLinkError):
    """A method needing an active session was called before connect()."""


class ProtocolError(ThinkLinkError):
    """The camera's response didn't match the expected wire format."""


class CommandError(ThinkLinkError):
    """The camera responded with rval < 0."""

    def __init__(self, rval: int, msg_id: int) -> None:
        self.rval = rval
        self.msg_id = msg_id
        super().__init__(f"msg_id={msg_id} failed with rval={rval}")


class FileBusyError(CommandError):
    """rval -25. Confirmed meaning: not in browse mode yet."""


class ResourceBusyError(CommandError):
    """rval -23. Confirmed observed in two unrelated contexts: DB_LOCK/
    DB_UNLOCK while the recording process holds the lock, and AP_INFO
    (cause there unconfirmed). Most likely a generic "not available right
    now" code the firmware reuses across subsystems, not something
    specific to database locking. DbLockedError was a misleading name
    once -23 showed up from an unrelated command.
    """


class SessionCorruptedError(CommandError):
    """rval -14. Recovery is reconnect(), not retry."""


_RVAL_EXCEPTIONS: dict[int, type[CommandError]] = {
    -14: SessionCorruptedError,
    -23: ResourceBusyError,
    -25: FileBusyError,
}


def raise_for_rval(rval: int, msg_id: int) -> None:
    if rval < 0:
        exc_type = _RVAL_EXCEPTIONS.get(rval, CommandError)
        raise exc_type(rval, msg_id)