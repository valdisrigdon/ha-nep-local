"""Button platform for nep_local."""

from typing import TYPE_CHECKING

from .reset_filter import ENTITY_DESCRIPTIONS, NepLocalButton

# Acts on the device: the coordinator does not limit outbound calls.
PARALLEL_UPDATES = 1

if TYPE_CHECKING:
    from custom_components.nep_local.data import NepLocalConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NepLocalConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the button platform."""
    async_add_entities(
        NepLocalButton(entry.runtime_data.coordinator, description) for description in ENTITY_DESCRIPTIONS
    )
