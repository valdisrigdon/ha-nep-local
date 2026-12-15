"""
Base entity for the BDNZ-WIFI export limiter: one limiter, one device.

The limiter's device is registered under `bdnz_identifier`, which is how a BDM-1200-LV that names it in its uploads
finds it and is shown as connected via it (base.py).
"""

from typing import TYPE_CHECKING

from custom_components.nep_local.const import MANUFACTURER
from custom_components.nep_local.coordinator import BdnzCoordinator
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .base import BDNZ_IDENTIFIER_PREFIX, bdnz_identifier

if TYPE_CHECKING:
    from custom_components.nep_local.coordinator import BdnzReading
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity import EntityDescription

BDNZ_MODEL = "BDNZ-WIFI"
"""The model shown for the device; the broadcast does not say which hardware revision sent it."""


def bdnz_device_info(bdnz_hex: str) -> DeviceInfo:
    """
    Describe a BDNZ-WIFI export limiter as a device.

    Args:
        bdnz_hex: The limiter's device ID as 8 lowercase hex digits.

    Returns:
        The device info shared by every entity of the limiter.

    """
    return DeviceInfo(
        identifiers={bdnz_identifier(bdnz_hex)},
        name=f"NEP {BDNZ_MODEL} {bdnz_hex}",
        manufacturer=MANUFACTURER,
        model=BDNZ_MODEL,
        serial_number=bdnz_hex,
    )


def registered_bdnz_ids(hass: HomeAssistant, config_entry_id: str) -> list[str]:
    """
    List the limiters the entry already has a device for, so their entities return at startup before they broadcast.

    Returns:
        Each limiter's device ID as 8 lowercase hex digits.

    """
    found: list[str] = []
    for device in dr.async_entries_for_config_entry(dr.async_get(hass), config_entry_id):
        for _domain, value in device.identifiers:
            if value.startswith(BDNZ_IDENTIFIER_PREFIX):
                found.append(value.removeprefix(BDNZ_IDENTIFIER_PREFIX))
    return found


class NepLocalBdnzEntity(CoordinatorEntity[BdnzCoordinator]):
    """
    Base entity for one value of one export limiter.

    The unique ID is `bdnz_{id}_{key}`: the ID is in every broadcast, so it survives a reinstall and a change of network.
    """

    _attr_has_entity_name = True

    def __init__(self, coordinator: BdnzCoordinator, entity_description: EntityDescription, bdnz_hex: str) -> None:
        """Initialize the entity for the limiter with the given device ID."""
        super().__init__(coordinator)
        self.entity_description = entity_description
        self.bdnz_hex = bdnz_hex
        self._attr_unique_id = f"{BDNZ_IDENTIFIER_PREFIX}{bdnz_hex}_{entity_description.key}"
        self._attr_device_info = bdnz_device_info(bdnz_hex)

    @property
    def reading(self) -> BdnzReading | None:
        """
        Return the limiter's latest published reading.

        Returns:
            The reading, or None before its first broadcast since Home Assistant started.

        """
        return (self.coordinator.data or {}).get(self.bdnz_hex)
