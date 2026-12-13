"""
NEP Local: receive the telemetry NEP microinverters upload to the NEP cloud, without the cloud.

The inverter posts each reading to `http://www.nepviewer.net/i.php` or `/t.php`. Pointing that name at Home
Assistant (a DNS override for the inverter) delivers the uploads here instead: to Home Assistant's own web server
when it serves port 80, otherwise to a listener this integration opens on a port of the user's choosing.

For more details about this integration, please refer to:
https://github.com/valdisrigdon/ha-nep-local
"""

from typing import TYPE_CHECKING

from homeassistant.const import Platform
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import issue_registry as ir
import homeassistant.helpers.config_validation as cv
from homeassistant.loader import async_get_loaded_integration

from .api import ListenerError, UploadListener
from .const import CONF_LISTEN_PORT, DOMAIN
from .coordinator import ISSUE_UPSTREAM_LOOP, NepLocalDataUpdateCoordinator, NepLocalUploadView
from .data import NepLocalData

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.typing import ConfigType

    from .data import NepLocalConfigEntry

PLATFORMS: list[Platform] = [Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """
    Register the upload endpoints on Home Assistant's web server.

    A view cannot be removed again, so it is registered once here rather than per config entry.

    Returns:
        True once the view is registered.

    """
    hass.http.register_view(NepLocalUploadView())
    return True


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NepLocalConfigEntry,
) -> None:
    """
    Set up a config entry: start the listener if one is configured, then forward the platforms.

    Raises:
        ConfigEntryNotReady: If the listener's port cannot be opened; Home Assistant retries later.

    """
    # A loop is only known once a relay fails, and the options may have changed since; the next relay raises it again.
    ir.async_delete_issue(hass, DOMAIN, ISSUE_UPSTREAM_LOOP)
    coordinator = NepLocalDataUpdateCoordinator(hass, entry)

    listener: UploadListener | None = None
    if port := entry.options.get(CONF_LISTEN_PORT):
        listener = UploadListener(port, coordinator.async_handle_upload)
        try:
            await listener.async_start()
        except ListenerError as err:
            raise ConfigEntryNotReady(
                translation_domain=DOMAIN,
                translation_key="listen_failed",
                translation_placeholders={"port": str(port), "error": str(err.__cause__ or err)},
            ) from err
        entry.async_on_unload(listener.async_stop)

    entry.runtime_data = NepLocalData(
        coordinator=coordinator,
        integration=async_get_loaded_integration(hass, entry.domain),
        listener=listener,
    )

    await coordinator.async_config_entry_first_refresh()

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(
    hass: HomeAssistant,
    entry: NepLocalConfigEntry,
) -> None:
    """Unload a config entry; the listener closes its port through the entry's unload callbacks."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
