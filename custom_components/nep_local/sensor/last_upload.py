"""
The "Last upload" sensor: when each inverter last reported.

Once an inverter misses a few uploads, its power reads 0 and its other readings go unavailable, which is what should
happen at dusk, but none of them says when the inverter was last heard from. This one stays available and keeps
that time, across restarts too, so a dashboard can show "6 hours ago" and an automation can tell a quiet night from
a broken DNS override.
"""

from datetime import datetime

from custom_components.nep_local.entity import NepLocalEntity
from homeassistant.components.sensor import RestoreSensor, SensorDeviceClass, SensorEntityDescription
from homeassistant.const import EntityCategory

LAST_UPLOAD = SensorEntityDescription(
    key="last_upload",
    translation_key="last_upload",
    device_class=SensorDeviceClass.TIMESTAMP,
    entity_category=EntityCategory.DIAGNOSTIC,
)


class NepLocalLastUploadSensor(RestoreSensor, NepLocalEntity):
    """When the inverter's latest upload arrived; available whether or not the inverter is reporting."""

    _restored: datetime | None = None

    async def async_added_to_hass(self) -> None:
        """Take the time stored before the last restart, used until the inverter reports again."""
        await super().async_added_to_hass()
        if (stored := await self.async_get_last_sensor_data()) is not None and isinstance(
            stored.native_value, datetime
        ):
            self._restored = stored.native_value

    @property
    def available(self) -> bool:
        """
        Stay available while the integration runs: "not heard from since" is the information here.

        Returns:
            Whether the coordinator's last refresh succeeded, which it always does.

        """
        return self.coordinator.last_update_success

    @property
    def native_value(self) -> datetime | None:
        """
        Return when the inverter's latest upload arrived.

        Returns:
            The time of the latest upload since Home Assistant started, otherwise the one stored before the restart,
            or None for an inverter never heard from.

        """
        reading = (self.coordinator.data or {}).get(self.serial_hex)
        return reading.received if reading is not None else self._restored


__all__ = ["LAST_UPLOAD", "NepLocalLastUploadSensor"]
