"""
Diagnostics support for nep_local.

Users attach this file to public issues, and the most useful part of it for fixing a decoding problem is the raw
upload. The serial number is the one personal value in an upload: it is masked to its first and last two digits,
which keeps two inverters apart, and its four bytes are blanked out of the raw hex.

https://contributors.home-assistant.io/core/integrations/diagnostics/
"""

from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from homeassistant.helpers.redact import async_redact_data, partial_redact
from homeassistant.util import dt as dt_util

from .api import Endpoint

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .coordinator import InverterReading
    from .data import NepLocalConfigEntry

TO_REDACT = {"serial_number", "serial_hex"}
# Bytes 19-22 of both formats hold the serial number, little-endian; as hex digits, 38 to 46.
_SERIAL_HEX_DIGITS = slice(38, 46)


def masked_hex(raw: bytes) -> str:
    """
    Render an upload as hex with the serial number's four bytes blanked out.

    Returns:
        The hex string, with `x` in place of the serial's eight digits.

    """
    digits = raw.hex()
    return digits[: _SERIAL_HEX_DIGITS.start] + "x" * 8 + digits[_SERIAL_HEX_DIGITS.stop :]


def _reading(reading: InverterReading) -> dict[str, Any]:
    telemetry = reading.telemetry
    decoded = asdict(telemetry)
    decoded.pop("raw")
    return {
        "inverter": partial_redact(telemetry.serial_hex, unmasked_prefix=2, unmasked_suffix=2),
        "received": reading.received.isoformat(),
        "current": reading.is_current(dt_util.utcnow()),
        "decoded": decoded,
        "derived": {
            "dc_current_a": telemetry.dc_current_a,
            "error_state": telemetry.error_state,
            # The /t.php mode word is not decoded; its low byte means nothing known.
            "operating_mode": telemetry.operating_mode if telemetry.endpoint is Endpoint.IPHP else None,
        },
        "raw_hex": masked_hex(telemetry.raw),
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: NepLocalConfigEntry,
) -> dict[str, Any]:
    """
    Return diagnostics for a config entry.

    Returns:
        The entry's options, where uploads arrive, the upload and relay counters, and each inverter's latest
        reading with the serial number masked.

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
        },
        "uploads": asdict(coordinator.stats),
        "inverters": [async_redact_data(_reading(reading), TO_REDACT) for reading in (coordinator.data or {}).values()],
    }
