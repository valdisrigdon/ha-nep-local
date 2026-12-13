"""Sensor entity for nep_local."""

from collections.abc import Callable
from dataclasses import dataclass

from custom_components.nep_local.api import Telemetry
from custom_components.nep_local.entity import NepLocalEntity
from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.helpers.typing import StateType


@dataclass(frozen=True, kw_only=True)
class NepLocalSensorEntityDescription(SensorEntityDescription):
    """Describes a sensor and how to read its value from an inverter's decoded upload."""

    value_fn: Callable[[Telemetry], StateType]


class NepLocalSensor(SensorEntity, NepLocalEntity):
    """One value of one inverter's latest upload."""

    entity_description: NepLocalSensorEntityDescription

    @property
    def native_value(self) -> StateType:
        """
        Return the value read from the inverter's latest upload.

        Returns:
            The value, or None before the first upload since Home Assistant started.

        """
        telemetry = self.telemetry
        return self.entity_description.value_fn(telemetry) if telemetry is not None else None
