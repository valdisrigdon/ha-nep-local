"""
Push coordinator for nep_local: it holds the latest upload of every inverter.

The inverters push; nothing is polled. Each upload, whether it arrives on Home Assistant's own web server or on the
integration's listener, goes to `async_handle_upload`, which stores it and notifies the entities at once. The
coordinator's update interval only re-evaluates the entities, so that an inverter which stops reporting — at dusk,
or when it loses power — goes unavailable instead of showing its last values for ever.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from custom_components.nep_local.api import (
    UPSTREAM_HOST,
    Endpoint,
    InverterModel,
    ProtocolError,
    Telemetry,
    UpstreamError,
    UpstreamLoopError,
    UpstreamRelay,
    is_framed,
    parse_upload,
    time_sync_reply,
)
from custom_components.nep_local.const import (
    CONF_FORWARD_UPSTREAM,
    CONF_INVERTER_MODEL,
    CONF_UPSTREAM_HOST,
    DEFAULT_FORWARD_UPSTREAM,
    DEFAULT_INVERTER_MODEL,
    DOMAIN,
    LOGGER,
)
from homeassistant.core import callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

if TYPE_CHECKING:
    from custom_components.nep_local.data import NepLocalConfigEntry
    from homeassistant.core import HomeAssistant

AVAILABILITY_INTERVAL = timedelta(minutes=1)
# How long a reading stays current: about three missed uploads of each format.
REPORT_TIMEOUT: dict[Endpoint, timedelta] = {
    Endpoint.TPHP: timedelta(minutes=15),
    Endpoint.IPHP: timedelta(minutes=50),
}
ISSUE_UPSTREAM_LOOP = "upstream_loop"


@dataclass(frozen=True, slots=True)
class InverterReading:
    """The latest upload of one inverter and when it arrived."""

    telemetry: Telemetry
    received: datetime

    def is_current(self, now: datetime) -> bool:
        """
        Tell whether the reading is recent enough to show.

        Returns:
            True while no more than the format's REPORT_TIMEOUT has passed since the upload.

        """
        return now - self.received <= REPORT_TIMEOUT[self.telemetry.endpoint]


@dataclass(slots=True)
class UploadStats:
    """Counters for diagnostics: what arrived, and what happened to the relayed copies."""

    accepted: int = 0
    rejected: int = 0
    relayed: int = 0
    relay_failures: int = 0
    last_rejection: str | None = None
    last_relay_error: str | None = None


class NepLocalDataUpdateCoordinator(DataUpdateCoordinator[dict[str, InverterReading]]):
    """Keep the latest reading of each inverter, keyed by its serial number in hexadecimal."""

    config_entry: NepLocalConfigEntry

    def __init__(self, hass: HomeAssistant, config_entry: NepLocalConfigEntry) -> None:
        """Read the entry's options; the relay exists only when forwarding is on."""
        super().__init__(
            hass,
            LOGGER,
            name=DOMAIN,
            config_entry=config_entry,
            update_interval=AVAILABILITY_INTERVAL,
            always_update=True,
        )
        options = config_entry.options
        self.iphp_model = InverterModel.from_name(options.get(CONF_INVERTER_MODEL, "")) or DEFAULT_INVERTER_MODEL
        self.relay: UpstreamRelay | None = None
        if options.get(CONF_FORWARD_UPSTREAM, DEFAULT_FORWARD_UPSTREAM):
            self.relay = UpstreamRelay(options.get(CONF_UPSTREAM_HOST) or UPSTREAM_HOST)
        self.stats = UploadStats()
        self._relay_failing = False

    async def _async_update_data(self) -> dict[str, InverterReading]:
        """
        Hand the stored readings out again, so the entities re-check whether each is still current.

        Returns:
            The readings received so far.

        """
        return dict(self.data or {})

    @callback
    def async_handle_upload(self, path: str, body: bytes) -> str:
        """
        Take one upload: relay it if asked to, store what it reports, and answer the inverter.

        The inverter gets the time-sync reply even for an upload that does not decode: the upload did arrive, and
        the reply is what keeps the inverter's clock set.

        Args:
            path: The path the upload was posted to.
            body: The raw upload.

        Returns:
            The body of the reply, the local time as YYYYMMDDHHMMSS.

        """
        if self.relay is not None and is_framed(body):
            self.config_entry.async_create_background_task(
                self.hass, self._async_relay(self.relay, path, body), name=f"{DOMAIN} relay {path}"
            )

        try:
            telemetry = parse_upload(path, body, self.iphp_model)
        except ProtocolError as err:
            self.stats.rejected += 1
            self.stats.last_rejection = f"{path}: {err}"
            LOGGER.warning("Ignoring an upload to %s that does not decode: %s", path, err)
            LOGGER.debug("Undecodable upload to %s: %s", path, body.hex())
        else:
            self.stats.accepted += 1
            LOGGER.debug(
                "Upload from %s to %s: %.1f W, %.1f Wh today",
                telemetry.serial_hex,
                path,
                telemetry.ac_power_w,
                telemetry.daily_energy_wh,
            )
            reading = InverterReading(telemetry=telemetry, received=dt_util.utcnow())
            self.async_set_updated_data({**(self.data or {}), telemetry.serial_hex: reading})

        return time_sync_reply(dt_util.now())

    @callback
    def is_current(self, serial_hex: str) -> bool:
        """
        Tell whether an inverter has a reading recent enough to show.

        Returns:
            True when the inverter's latest reading is within its format's REPORT_TIMEOUT.

        """
        reading = (self.data or {}).get(serial_hex)
        return reading is not None and reading.is_current(dt_util.utcnow())

    async def _async_relay(self, relay: UpstreamRelay, path: str, body: bytes) -> None:
        """Send one upload to the cloud; a failure is logged once and never reaches the inverter."""
        try:
            result = await relay.async_relay(path, body)
        except UpstreamLoopError as err:
            self._record_relay_failure(err)
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                ISSUE_UPSTREAM_LOOP,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_UPSTREAM_LOOP,
                translation_placeholders={"host": err.host, "address": err.address},
            )
        except UpstreamError as err:
            self._record_relay_failure(err)
        else:
            self.stats.relayed += 1
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_UPSTREAM_LOOP)
            if self._relay_failing:
                self._relay_failing = False
                LOGGER.info("Relaying uploads to the NEP cloud works again")
            LOGGER.debug("NEP cloud at %s answered %s to %s: %r", result.address, result.status, path, result.body)

    def _record_relay_failure(self, err: UpstreamError) -> None:
        self.stats.relay_failures += 1
        self.stats.last_relay_error = str(err)
        if not self._relay_failing:
            self._relay_failing = True
            LOGGER.warning("Cannot relay uploads to the NEP cloud: %s", err)


__all__ = ["ISSUE_UPSTREAM_LOOP", "REPORT_TIMEOUT", "InverterReading", "NepLocalDataUpdateCoordinator", "UploadStats"]
