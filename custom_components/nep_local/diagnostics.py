"""
Diagnostics support for nep_local.

Users attach this file to public issues, and the most useful part of it for fixing a decoding problem is the raw
upload. Two values in an upload identify the user's hardware: the inverter's serial number, and on /t.php the device
ID of the site's BDNZ-WIFI export limiter. Each is masked to its first and last two digits, which keeps two devices
apart, and its four bytes are blanked out of the raw hex.

https://contributors.home-assistant.io/core/integrations/diagnostics/
"""

from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from homeassistant.helpers.redact import async_redact_data, partial_redact
from homeassistant.util import dt as dt_util

from .api import Endpoint

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .coordinator import BdnzCoordinator, BdnzReading, InverterReading
    from .data import NepLocalConfigEntry

TO_REDACT = {"serial_number", "serial_hex", "bdnz_id"}
# Bytes 19-22 of both formats hold the serial number, little-endian; as hex digits, 38 to 46.
_SERIAL_HEX_DIGITS = slice(38, 46)
# Bytes 15-18 of /t.php hold the BDNZ-WIFI device ID; as hex digits, 30 to 38. On /i.php they are a marker.
_BDNZ_HEX_DIGITS = slice(30, 38)


def masked_hex(raw: bytes, endpoint: Endpoint) -> str:
    """
    Render an upload as hex with the serial number's four bytes blanked out, and on /t.php the BDNZ-WIFI ID's too.

    Returns:
        The hex string, with `x` in place of each blanked-out digit.

    """
    digits = list(raw.hex())
    spans = [_SERIAL_HEX_DIGITS, _BDNZ_HEX_DIGITS] if endpoint is Endpoint.TPHP else [_SERIAL_HEX_DIGITS]
    for span in spans:
        digits[span] = "x" * (span.stop - span.start)
    return "".join(digits)


def _reading(reading: InverterReading) -> dict[str, Any]:
    telemetry = reading.telemetry
    decoded = asdict(telemetry)
    decoded.pop("raw")
    return {
        "inverter": partial_redact(telemetry.serial_hex, unmasked_prefix=2, unmasked_suffix=2),
        "bdnz": None
        if telemetry.bdnz_hex is None
        else partial_redact(telemetry.bdnz_hex, unmasked_prefix=2, unmasked_suffix=2),
        "received": reading.received.isoformat(),
        "current": reading.is_current(dt_util.utcnow()),
        "decoded": decoded,
        "derived": {
            "dc_current_a": telemetry.dc_current_a,
            "error_state": telemetry.error_state,
            # The /t.php mode word is not decoded; its low byte means nothing known.
            "operating_mode": telemetry.operating_mode if telemetry.endpoint is Endpoint.IPHP else None,
        },
        "raw_hex": masked_hex(telemetry.raw, telemetry.endpoint),
    }


def _limiter(bdnz_hex: str, reading: BdnzReading) -> dict[str, Any]:
    return {
        "bdnz": partial_redact(bdnz_hex, unmasked_prefix=2, unmasked_suffix=2),
        "control_value": reading.control_value,
        "online": reading.online,
        "last_seen": reading.last_seen.isoformat(),
    }


def _bdnz(coordinator: BdnzCoordinator | None) -> dict[str, Any] | None:
    if coordinator is None:
        return None
    return {
        "broadcasts": asdict(coordinator.stats),
        "limiters": [_limiter(bdnz_hex, reading) for bdnz_hex, reading in (coordinator.data or {}).items()],
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: NepLocalConfigEntry,
) -> dict[str, Any]:
    """
    Return diagnostics for a config entry.

    Returns:
        The entry's options, where uploads arrive, the upload and relay counters, each inverter's latest reading
        with the serial number and BDNZ-WIFI device ID masked, and, when listening for BDNZ-WIFI export limiters, the
        broadcast counters and each limiter's latest reading with its ID masked; None otherwise.

    """
    runtime = entry.runtime_data
    coordinator = runtime.coordinator

    return {
        "entry": {
            "version": entry.version,
            "minor_version": entry.minor_version,
            "state": str(entry.state),
            "options": async_redact_data(entry.options, TO_REDACT),
        },
        "receiving": {
            "home_assistant_port": hass.config.api.port if hass.config.api is not None else None,
            "listener_port": runtime.listener.port if runtime.listener is not None else None,
            "iphp_model": coordinator.iphp_model,
            "relay_host": coordinator.relay.host if coordinator.relay is not None else None,
            "bdnz_port": runtime.bdnz_listener.port if runtime.bdnz_listener is not None else None,
        },
        "uploads": asdict(coordinator.stats),
        "inverters": [async_redact_data(_reading(reading), TO_REDACT) for reading in (coordinator.data or {}).values()],
        "bdnz": _bdnz(runtime.bdnz),
    }
