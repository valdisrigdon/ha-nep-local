"""
Sensor platform for nep_local.

Inverters are not configured; each one appears with its first upload. An inverter seen before keeps its device in
the registry, and its sensors are created again at startup from that device, before it next reports, so that its
history and dashboards carry on across restarts and nights. What each sensor shows until then is in its description
(WhenQuiet in entity.py). Each inverter also gets a "Last upload" sensor (last_upload.py). An inverter that names a
BDNZ-WIFI export limiter is linked to the limiter's device once that device exists (entity/base.py).

With the BDNZ-WIFI option on, each export limiter gets an "Export limit" sensor (bdnz.py), added the same way: from
the device registry at startup, and as a new limiter's first broadcast arrives.
"""

from typing import TYPE_CHECKING

from custom_components.nep_local.api import Endpoint, InverterModel
from custom_components.nep_local.const import DOMAIN
from custom_components.nep_local.entity import async_link_inverter_to_bdnz, registered_bdnz_ids
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr

from .bdnz import EXPORT_LIMIT, NepLocalBdnzExportLimitSensor
from .descriptions import BY_ENDPOINT
from .entity import NepLocalSensor
from .last_upload import LAST_UPLOAD, NepLocalLastUploadSensor

# Read-only platform: the coordinator already serializes updates.
PARALLEL_UPDATES = 0

if TYPE_CHECKING:
    from custom_components.nep_local.coordinator import NepLocalDataUpdateCoordinator
    from custom_components.nep_local.data import NepLocalConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NepLocalConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors of every known inverter and limiter, and of each new one as it is first heard from."""
    coordinator = entry.runtime_data.coordinator
    known: set[str] = set()

    @callback
    def add_inverter(serial_hex: str, model: InverterModel) -> None:
        known.add(serial_hex)
        async_add_entities(
            [
                *(
                    NepLocalSensor(coordinator, description, serial_hex, model)
                    for description in BY_ENDPOINT[model.endpoint]
                ),
                NepLocalLastUploadSensor(coordinator, LAST_UPLOAD, serial_hex, model),
            ]
        )

    for serial_hex, model in _registered_inverters(hass, entry, coordinator):
        add_inverter(serial_hex, model)

    @callback
    def add_new_inverters() -> None:
        for serial_hex, reading in (coordinator.data or {}).items():
            if serial_hex not in known:
                add_inverter(serial_hex, reading.telemetry.model)
            # A new inverter's device is registered as its sensors are added, after this call: the link follows on
            # the next update, at most a minute later.
            if (bdnz_hex := reading.telemetry.bdnz_hex) is not None:
                async_link_inverter_to_bdnz(hass, entry.entry_id, serial_hex, bdnz_hex)

    add_new_inverters()
    entry.async_on_unload(coordinator.async_add_listener(add_new_inverters))

    if (bdnz := entry.runtime_data.bdnz) is None:
        return
    known_limiters: set[str] = set()

    @callback
    def add_limiters(bdnz_ids: list[str]) -> None:
        new = [bdnz_hex for bdnz_hex in bdnz_ids if bdnz_hex not in known_limiters]
        known_limiters.update(new)
        async_add_entities(NepLocalBdnzExportLimitSensor(bdnz, EXPORT_LIMIT, bdnz_hex) for bdnz_hex in new)

    add_limiters(registered_bdnz_ids(hass, entry.entry_id))
    add_limiters(list(bdnz.data or {}))
    entry.async_on_unload(bdnz.async_add_listener(lambda: add_limiters(list(bdnz.data or {}))))


def _registered_inverters(
    hass: HomeAssistant, entry: NepLocalConfigEntry, coordinator: NepLocalDataUpdateCoordinator
) -> list[tuple[str, InverterModel]]:
    """
    List the inverters this entry has a device for.

    An /i.php inverter takes the configured model rather than the stored one, which is out of date after the model
    option changed.

    Returns:
        The serial and model of each inverter.

    """
    inverters: list[tuple[str, InverterModel]] = []
    for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id):
        serial_hex = next((value for domain, value in device.identifiers if domain == DOMAIN), None)
        model = InverterModel.from_name(device.model or "")
        if serial_hex is None or model is None:
            continue
        inverters.append((serial_hex, model if model.endpoint is Endpoint.TPHP else coordinator.iphp_model))
    return inverters
