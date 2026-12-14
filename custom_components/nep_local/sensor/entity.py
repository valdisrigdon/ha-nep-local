"""Sensor entity for nep_local."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from custom_components.nep_local.api import Telemetry
from custom_components.nep_local.entity import NepLocalEntity
from homeassistant.components.sensor import RestoreSensor, SensorEntityDescription
from homeassistant.helpers.typing import StateType
from homeassistant.util import dt as dt_util


class WhenQuiet(Enum):
    """
    What a sensor shows once its inverter has stopped reporting, which every night it does.

    The integration cannot tell a night from a fault (the inverter starts and stops on light, not on the sun), and
    does not try: each sensor shows what is true of a sleeping inverter, and "Last upload" tells the two apart.
    """

    UNAVAILABLE = "unavailable"
    """No honest value without a reading: temperature, frequency, grid status and the like."""

    ZERO = "zero"
    """Power: an inverter that is not reporting is not producing."""

    DAY_TOTAL = "day_total"
    """Energy counters: the day's total stays until local midnight, then reads 0 until the next upload."""


@dataclass(frozen=True, kw_only=True)
class NepLocalSensorEntityDescription(SensorEntityDescription):
    """Describes a sensor, how to read its value from an inverter's decoded upload, and what it shows at night."""

    value_fn: Callable[[Telemetry], StateType]
    when_quiet: WhenQuiet = WhenQuiet.UNAVAILABLE


class NepLocalSensor(RestoreSensor, NepLocalEntity):
    """One value of one inverter's latest upload."""

    entity_description: NepLocalSensorEntityDescription

    _restored_value: StateType = None
    _restored_at: datetime | None = None

    async def async_added_to_hass(self) -> None:
        """For a day total, take the value stored before a restart, kept only if it is from today."""
        await super().async_added_to_hass()
        if self.entity_description.when_quiet is not WhenQuiet.DAY_TOTAL:
            return
        state = await self.async_get_last_state()
        stored = await self.async_get_last_sensor_data()
        if state is not None and stored is not None and isinstance(stored.native_value, int | float):
            self._restored_value = stored.native_value
            self._restored_at = state.last_updated

    @property
    def available(self) -> bool:
        """
        Report the sensor available while its reading is current, or always for power and energy.

        Returns:
            For power and energy, whether the integration runs; for the rest, whether the inverter's latest reading is
            current.

        """
        if self.entity_description.when_quiet is WhenQuiet.UNAVAILABLE:
            return super().available
        return self.coordinator.last_update_success

    @property
    def native_value(self) -> StateType:
        """
        Return the value read from the inverter's latest upload, or what the sensor shows while the inverter is quiet.

        Returns:
            The value from a current reading. Otherwise: 0 for power; for a day total, the latest value received
            today, the one stored before a restart today, or 0; None for the rest (which are unavailable then).

        """
        description = self.entity_description
        telemetry = self.telemetry
        if description.when_quiet is WhenQuiet.DAY_TOTAL:
            return self._day_total()
        if telemetry is not None and self.coordinator.is_current(self.serial_hex):
            return description.value_fn(telemetry)
        if description.when_quiet is WhenQuiet.ZERO:
            return 0
        return None

    def _day_total(self) -> StateType:
        """
        Return today's total: the latest received today, else the one restored from today, else 0 after midnight.

        Returns:
            The energy counter's value for today.

        """
        reading = (self.coordinator.data or {}).get(self.serial_hex)
        if reading is not None and _is_today(reading.received):
            return self.entity_description.value_fn(reading.telemetry)
        if self._restored_at is not None and _is_today(self._restored_at):
            return self._restored_value
        return 0


def _is_today(moment: datetime) -> bool:
    """
    Tell whether a moment falls on today's date in Home Assistant's time zone.

    Returns:
        True when its local date is today's.

    """
    return dt_util.as_local(moment).date() == dt_util.now().date()
