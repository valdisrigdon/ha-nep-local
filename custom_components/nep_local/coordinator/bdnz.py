"""
Coordinator for the BDNZ-WIFI export limiter's broadcast.

The limiter broadcasts about every 1.8 seconds. Every datagram is received and decoded, but the entities are not
updated per datagram, which would write about 8,000 states a day: the coordinator collects each limiter's control
values and publishes, once a minute, their mean rounded to the value's step of 4. That is about 1,000 states a day and
smooths the value's jitter of one step. A limiter seen for the first time is published at once, so that its device
appears without waiting for the minute to pass.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import fmean
from typing import TYPE_CHECKING

from custom_components.nep_local.api import ProtocolError, parse_bdnz_broadcast
from custom_components.nep_local.const import DOMAIN, LOGGER
from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

if TYPE_CHECKING:
    from custom_components.nep_local.data import NepLocalConfigEntry
    from homeassistant.core import HomeAssistant

BDNZ_PUBLISH_INTERVAL = timedelta(minutes=1)
# A limiter broadcasts about every 1.8 s; this many seconds without one means it is gone.
BDNZ_ONLINE_TIMEOUT = timedelta(seconds=10)
# Every control value seen is a multiple of 4.
CONTROL_VALUE_STEP = 4


@dataclass(frozen=True, slots=True)
class BdnzReading:
    """What one limiter broadcast over the last minute."""

    control_value: int | None
    """The mean control value of the minute, rounded to a multiple of 4; None if nothing arrived in it."""

    last_seen: datetime
    """When its latest broadcast arrived."""

    online: bool
    """Whether a broadcast arrived within BDNZ_ONLINE_TIMEOUT of the latest publication."""


@dataclass(slots=True)
class BroadcastStats:
    """Counters for diagnostics."""

    accepted: int = 0
    rejected: int = 0
    last_rejection: str | None = None


class BdnzCoordinator(DataUpdateCoordinator[dict[str, BdnzReading]]):
    """Keep one reading per limiter, keyed by its device ID in hexadecimal, published once a minute."""

    config_entry: NepLocalConfigEntry

    def __init__(self, hass: HomeAssistant, config_entry: NepLocalConfigEntry) -> None:
        """Start with no limiter known."""
        super().__init__(
            hass,
            LOGGER,
            name=f"{DOMAIN} BDNZ-WIFI",
            config_entry=config_entry,
            update_interval=BDNZ_PUBLISH_INTERVAL,
            always_update=False,
        )
        self.stats = BroadcastStats()
        self._samples: dict[str, list[int]] = {}
        self._last_seen: dict[str, datetime] = {}

    @callback
    def async_handle_datagram(self, payload: bytes) -> None:
        """
        Take one datagram from UDP port 8900: keep its control value for the minute's mean.

        A datagram that does not decode is counted and logged at debug level only: anything on the network may send
        to this port, and the limiter itself sends about 2,000 an hour.
        """
        try:
            broadcast = parse_bdnz_broadcast(payload)
        except ProtocolError as err:
            self.stats.rejected += 1
            self.stats.last_rejection = str(err)
            LOGGER.debug("Ignoring a datagram on the BDNZ-WIFI port that does not decode: %s", err)
            return
        self.stats.accepted += 1
        bdnz_hex = broadcast.bdnz_hex
        self._samples.setdefault(bdnz_hex, []).append(broadcast.control_value)
        self._last_seen[bdnz_hex] = dt_util.utcnow()
        if bdnz_hex not in (self.data or {}):
            LOGGER.debug("First broadcast from BDNZ-WIFI %s", bdnz_hex)
            self.async_set_updated_data({**(self.data or {}), bdnz_hex: self._publish(bdnz_hex, dt_util.utcnow())})

    async def _async_update_data(self) -> dict[str, BdnzReading]:
        """
        Publish each limiter's reading for the minute that just ended.

        Returns:
            One reading per limiter heard from since Home Assistant started.

        """
        now = dt_util.utcnow()
        return {bdnz_hex: self._publish(bdnz_hex, now) for bdnz_hex in self._last_seen}

    def _publish(self, bdnz_hex: str, now: datetime) -> BdnzReading:
        """
        Turn a limiter's collected values into its reading, and start collecting afresh.

        Returns:
            The reading.

        """
        samples = self._samples.pop(bdnz_hex, [])
        last_seen = self._last_seen[bdnz_hex]
        value = round(fmean(samples) / CONTROL_VALUE_STEP) * CONTROL_VALUE_STEP if samples else None
        return BdnzReading(control_value=value, last_seen=last_seen, online=now - last_seen <= BDNZ_ONLINE_TIMEOUT)


__all__ = [
    "BDNZ_ONLINE_TIMEOUT",
    "BDNZ_PUBLISH_INTERVAL",
    "BdnzCoordinator",
    "BdnzReading",
    "BroadcastStats",
]
