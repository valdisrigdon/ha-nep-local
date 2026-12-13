"""
API package for nep_local: everything that touches the inverter's protocol, with no Home Assistant import.

- protocol.py: decodes the /i.php and /t.php uploads and builds the time-sync reply
- listener.py: a small HTTP server for the uploads, for when Home Assistant does not serve port 80
- upstream.py: relays an upload to the NEP cloud

Exceptions:
    ProtocolError (a ValueError): an upload that is not a valid frame
    ListenerError: the listener's port cannot be opened
    UpstreamError
    ├── UpstreamUnreachableError: the cloud did not answer
    └── UpstreamLoopError: the cloud's name resolves back into the local network

The coordinator is the only caller; entities never import this package.
"""

from .listener import ListenerError, UploadListener, async_read_upload
from .protocol import (
    Endpoint,
    ErrorState,
    InverterModel,
    OperatingMode,
    ProtocolError,
    Telemetry,
    checksums_valid,
    format_serial,
    is_framed,
    parse_upload,
    time_sync_reply,
)
from .upstream import UPSTREAM_HOST, UpstreamError, UpstreamLoopError, UpstreamRelay, UpstreamUnreachableError

__all__ = [
    "UPSTREAM_HOST",
    "Endpoint",
    "ErrorState",
    "InverterModel",
    "ListenerError",
    "OperatingMode",
    "ProtocolError",
    "Telemetry",
    "UploadListener",
    "UpstreamError",
    "UpstreamLoopError",
    "UpstreamRelay",
    "UpstreamUnreachableError",
    "async_read_upload",
    "checksums_valid",
    "format_serial",
    "is_framed",
    "parse_upload",
    "time_sync_reply",
]
