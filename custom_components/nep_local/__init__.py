"""
NEP Local: receive the telemetry NEP microinverters upload to the NEP cloud, without the cloud.

The inverter posts each reading to `http://www.nepviewer.net/i.php` or `/t.php`. Pointing that name at Home
Assistant (a DNS override for the inverter) delivers the uploads here instead: to Home Assistant's own web server
when it serves port 80, otherwise to a listener this integration opens on a port of the user's choosing.

Optionally, it also listens on UDP port 8900 for the broadcast of a BDNZ-WIFI export limiter on the same network.

For more details about this integration, please refer to:
https://github.com/valdisrigdon/ha-nep-local
"""

from typing import TYPE_CHECKING

from homeassistant.const import Platform
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import issue_registry as ir
import homeassistant.helpers.config_validation as cv
from homeassistant.loader import async_get_loaded_integration

from .api import BDNZ_BROADCAST_PORT, BroadcastListener, ListenerError, UploadListener
from .const import CONF_LISTEN_BDNZ, CONF_LISTEN_PORT, DEFAULT_LISTEN_BDNZ, DOMAIN
from .coordinator import ISSUE_UPSTREAM_LOOP, BdnzCoordinator, NepLocalDataUpdateCoordinator, NepLocalUploadView
from .data import NepLocalData

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.typing import ConfigType

    from .data import NepLocalConfigEntry

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]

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
    Set up a config entry: start the listeners that are configured, then forward the platforms.

    Raises:
        ConfigEntryNotReady: If a listener's port cannot be opened; Home Assistant retries later.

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

    bdnz: BdnzCoordinator | None = None
    bdnz_listener: BroadcastListener | None = None
    if entry.options.get(CONF_LISTEN_BDNZ, DEFAULT_LISTEN_BDNZ):
        bdnz = BdnzCoordinator(hass, entry)
        bdnz_listener = BroadcastListener(bdnz.async_handle_datagram, BDNZ_BROADCAST_PORT)
        try:
            await bdnz_listener.async_start()
        except ListenerError as err:
            raise ConfigEntryNotReady(
                translation_domain=DOMAIN,
                translation_key="bdnz_listen_failed",
                translation_placeholders={"port": str(BDNZ_BROADCAST_PORT), "error": str(err.__cause__ or err)},
            ) from err
        entry.async_on_unload(bdnz_listener.async_stop)

    entry.runtime_data = NepLocalData(
        coordinator=coordinator,
        integration=async_get_loaded_integration(hass, entry.domain),
        listener=listener,
        bdnz=bdnz,
        bdnz_listener=bdnz_listener,
    )

    await coordinator.async_config_entry_first_refresh()
    if bdnz is not None:
        await bdnz.async_config_entry_first_refresh()

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(
    hass: HomeAssistant,
    entry: NepLocalConfigEntry,
) -> None:
    """Unload a config entry; the listeners close their ports through the entry's unload callbacks."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
