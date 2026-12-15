"""
Base entity class for nep_local: one inverter, one device.

Also the device identity of the BDNZ-WIFI export limiter. A BDM-1200-LV names its site's limiter in every upload, so
the inverter's device is linked to the limiter's device by that ID as soon as both are registered, whichever of the
two appears first.
"""

from typing import TYPE_CHECKING

from custom_components.nep_local.const import DOMAIN, MANUFACTURER
from custom_components.nep_local.coordinator import NepLocalDataUpdateCoordinator
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

if TYPE_CHECKING:
    from custom_components.nep_local.api import InverterModel, Telemetry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity import EntityDescription

BDNZ_IDENTIFIER_PREFIX = "bdnz_"
"""Keeps a BDNZ-WIFI identifier apart from an inverter serial: both are 8 hex digits."""


def bdnz_identifier(bdnz_hex: str) -> tuple[str, str]:
    """
    Return the device registry identifier of a BDNZ-WIFI export limiter.

    The limiter's own device must be registered under exactly this identifier for its inverters to be linked to it.

    Args:
        bdnz_hex: The limiter's device ID as 8 lowercase hex digits, as `Telemetry.bdnz_hex` gives it.

    Returns:
        The `(domain, value)` pair, e.g. `("nep_local", "bdnz_feedface")`.

    """
    return (DOMAIN, f"{BDNZ_IDENTIFIER_PREFIX}{bdnz_hex}")


@callback
def async_link_inverter_to_bdnz(hass: HomeAssistant, config_entry_id: str, serial_hex: str, bdnz_hex: str) -> None:
    """
    Show an inverter as connected through its BDNZ-WIFI export limiter, once both devices are registered.

    Does nothing while either device is missing, or when the link is already in place. Safe to call on every upload.

    Args:
        hass: Home Assistant.
        config_entry_id: The entry that owns both devices.
        serial_hex: The inverter's serial number, its device identifier.
        bdnz_hex: The limiter's device ID that the inverter reported.

    """
    registry = dr.async_get(hass)
    inverter = registry.async_get_device_by_identifier((DOMAIN, serial_hex), config_entry_id)
    limiter = registry.async_get_device_by_identifier(bdnz_identifier(bdnz_hex), config_entry_id)
    if inverter is None or limiter is None or inverter.via_device_id == limiter.id:
        return
    registry.async_update_device(inverter.id, via_device_id=limiter.id)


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
