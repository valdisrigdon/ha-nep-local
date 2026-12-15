"""
The BDNZ-WIFI export limiter's "Export limit" sensor.

It shows the raw control value the limiter broadcasts, as the mean of each minute (coordinator/bdnz.py). The value
follows household load but is not watts, and that it is the output limit sent to the inverters is a well-founded
guess, not a confirmed fact; so it has no unit and no device class.
"""

from custom_components.nep_local.entity import NepLocalBdnzEntity
from homeassistant.components.sensor import SensorEntity, SensorEntityDescription, SensorStateClass

EXPORT_LIMIT = SensorEntityDescription(
    key="export_limit",
    translation_key="export_limit",
    state_class=SensorStateClass.MEASUREMENT,
    suggested_display_precision=0,
)


class NepLocalBdnzExportLimitSensor(NepLocalBdnzEntity, SensorEntity):
    """The minute's mean control value of one limiter."""

    @property
    def available(self) -> bool:
        """
        Report the sensor available while the limiter broadcasts.

        Returns:
            False before its first broadcast since Home Assistant started, and once it has gone quiet.

        """
        reading = self.reading
        return super().available and reading is not None and reading.online and reading.control_value is not None

    @property
    def native_value(self) -> int | None:
        """
        Return the minute's mean control value.

        Returns:
            The value, rounded to a multiple of 4, or None without a reading.

        """
        reading = self.reading
        return reading.control_value if reading is not None else None
