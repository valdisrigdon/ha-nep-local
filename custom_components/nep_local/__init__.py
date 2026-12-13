"""
Custom integration to integrate nep_local with Home Assistant.

For more details about this integration, please refer to:
https://github.com/valdisrigdon/ha-nep-local
"""

from typing import TYPE_CHECKING

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import homeassistant.helpers.config_validation as cv
from homeassistant.loader import async_get_loaded_integration

from .api import NepLocalApiClient
from .const import DOMAIN
from .coordinator import NepLocalDataUpdateCoordinator
from .data import NepLocalData

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .data import NepLocalConfigEntry

PLATFORMS: list[Platform] = [Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NepLocalConfigEntry,
) -> None:
    """Set up a config entry: fetch the first data, then forward every platform."""
    client = NepLocalApiClient(
        username=entry.data[CONF_USERNAME],
        password=entry.data[CONF_PASSWORD],
        session=async_get_clientsession(hass),
    )

    coordinator = NepLocalDataUpdateCoordinator(hass, entry)

    entry.runtime_data = NepLocalData(
        client=client,
        integration=async_get_loaded_integration(hass, entry.domain),
        coordinator=coordinator,
    )

    await coordinator.async_config_entry_first_refresh()

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(
    hass: HomeAssistant,
    entry: NepLocalConfigEntry,
) -> None:
    """Unload a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
