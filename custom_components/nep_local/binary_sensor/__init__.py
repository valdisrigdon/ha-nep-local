"""
Binary sensor platform for nep_local: whether each BDNZ-WIFI export limiter is broadcasting.

Only set up with the BDNZ-WIFI option on. A limiter seen before keeps its device, and its entities return at startup
before it next broadcasts.
"""

from typing import TYPE_CHECKING

from custom_components.nep_local.entity import NepLocalBdnzEntity, registered_bdnz_ids
from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import callback

# Read-only platform: the coordinator already serializes updates.
PARALLEL_UPDATES = 0

if TYPE_CHECKING:
    from custom_components.nep_local.data import NepLocalConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

ONLINE = BinarySensorEntityDescription(
    key="online",
    translation_key="online",
    device_class=BinarySensorDeviceClass.CONNECTIVITY,
    entity_category=EntityCategory.DIAGNOSTIC,
)


class NepLocalBdnzOnlineBinarySensor(NepLocalBdnzEntity, BinarySensorEntity):
    """On while the limiter broadcasts; checked once a minute, with BDNZ_ONLINE_TIMEOUT of grace."""

    @property
    def available(self) -> bool:
        """
        Stay available while the integration runs: "not broadcasting" is the information here.

        Returns:
            Whether the coordinator's last refresh succeeded, which it always does.

        """
        return self.coordinator.last_update_success

    @property
    def is_on(self) -> bool:
        """
        Return whether the limiter is broadcasting.

        Returns:
            True when a broadcast arrived shortly before the latest publication; False before its first one.

        """
        reading = self.reading
        return reading is not None and reading.online


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NepLocalConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the online sensor of every known limiter, and of each new one as its first broadcast arrives."""
    coordinator = entry.runtime_data.bdnz
    if coordinator is None:
        return
    known: set[str] = set()

    @callback
    def add_limiters(bdnz_ids: list[str]) -> None:
        new = [bdnz_hex for bdnz_hex in bdnz_ids if bdnz_hex not in known]
        known.update(new)
        async_add_entities(NepLocalBdnzOnlineBinarySensor(coordinator, ONLINE, bdnz_hex) for bdnz_hex in new)

    add_limiters(registered_bdnz_ids(hass, entry.entry_id))
    add_limiters(list(coordinator.data or {}))
    entry.async_on_unload(coordinator.async_add_listener(lambda: add_limiters(list(coordinator.data or {}))))
