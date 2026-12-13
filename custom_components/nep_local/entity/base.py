"""Base entity class for nep_local: one inverter, one device."""

from typing import TYPE_CHECKING

from custom_components.nep_local.const import DOMAIN, MANUFACTURER
from custom_components.nep_local.coordinator import NepLocalDataUpdateCoordinator
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

if TYPE_CHECKING:
    from custom_components.nep_local.api import InverterModel, Telemetry
    from homeassistant.helpers.entity import EntityDescription


def device_info(serial_hex: str, model: InverterModel) -> DeviceInfo:
    """
    Describe an inverter as a device.

    Args:
        serial_hex: The serial number as eight hexadecimal digits, the device's identifier.
        model: The model, which also tells a restored device which format it uploads.

    Returns:
        The device info shared by every entity of the inverter.

    """
    return DeviceInfo(
        identifiers={(DOMAIN, serial_hex)},
        name=f"NEP {model} {serial_hex}",
        manufacturer=MANUFACTURER,
        model=str(model),
        serial_number=serial_hex,
    )


class NepLocalEntity(CoordinatorEntity[NepLocalDataUpdateCoordinator]):
    """
    Base entity for one value of one inverter.

    The unique ID is `{serial}_{key}`: the serial is printed on the inverter and is in every upload, so it survives
    a reinstall of the integration and a change of network.
    """

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: NepLocalDataUpdateCoordinator,
        entity_description: EntityDescription,
        serial_hex: str,
        model: InverterModel,
    ) -> None:
        """Initialize the entity for the inverter with the given serial number."""
        super().__init__(coordinator)
        self.entity_description = entity_description
        self.serial_hex = serial_hex
        self._attr_unique_id = f"{serial_hex}_{entity_description.key}"
        self._attr_device_info = device_info(serial_hex, model)

    @property
    def available(self) -> bool:
        """
        Report the entity available while its inverter's latest reading is current.

        Returns:
            False before the first upload since Home Assistant started, and once the inverter has missed about three
            uploads in a row, at dusk for instance.

        """
        return super().available and self.coordinator.is_current(self.serial_hex)

    @property
    def telemetry(self) -> Telemetry | None:
        """
        Return the inverter's latest decoded upload.

        Returns:
            The telemetry, or None before the first upload since Home Assistant started.

        """
        reading = (self.coordinator.data or {}).get(self.serial_hex)
        return reading.telemetry if reading is not None else None
