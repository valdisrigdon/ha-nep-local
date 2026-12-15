"""
API package for nep_local: everything that touches the inverter's protocol, with no Home Assistant import.

- protocol.py: decodes the /i.php and /t.php uploads and builds the time-sync reply
- bdnz.py: decodes the broadcast a BDNZ-WIFI export limiter sends on the local network
- broadcast_listener.py: receives that broadcast on UDP port 8900
- listener.py: a small HTTP server for the uploads, for when Home Assistant does not serve port 80
- upstream.py: relays an upload to the NEP cloud

Exceptions:
    ProtocolError (a ValueError): an upload or broadcast that is not a valid frame
    ListenerError: a listener's port cannot be opened
    UpstreamError
    ├── UpstreamUnreachableError: the cloud did not answer
    └── UpstreamLoopError: the cloud's name resolves back into the local network

The coordinator is the only caller; entities never import this package.
"""

from .bdnz import BDNZ_BROADCAST_PORT, BdnzBroadcast, parse_bdnz_broadcast
from .broadcast_listener import BroadcastListener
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
    "BDNZ_BROADCAST_PORT",
    "UPSTREAM_HOST",
    "BdnzBroadcast",
    "BroadcastListener",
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
    "parse_bdnz_broadcast",
    "parse_upload",
    "time_sync_reply",
]
