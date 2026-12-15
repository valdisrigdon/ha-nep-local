"""Tests for the BDNZ-WIFI export limiter's device and entities, and the inverter's link to it."""

from collections.abc import Callable
from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.nep_local.const import DOMAIN
from custom_components.nep_local.coordinator import BdnzCoordinator
from custom_components.nep_local.entity import bdnz_identifier
from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import SensorStateClass
from homeassistant.const import ATTR_DEVICE_CLASS, STATE_OFF, STATE_ON, STATE_UNAVAILABLE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

pytestmark = pytest.mark.unit

EXPORT_LIMIT = "sensor.nep_bdnz_wifi_feedface_export_limit"
ONLINE = "binary_sensor.nep_bdnz_wifi_feedface_online"
LIMITER = bdnz_identifier("feedface")


def coordinator_of(entry: MockConfigEntry) -> BdnzCoordinator:
    coordinator = entry.runtime_data.bdnz
    assert coordinator is not None
    return coordinator


async def broadcast(hass: HomeAssistant, entry: MockConfigEntry, frame: bytes) -> None:
    coordinator_of(entry).async_handle_datagram(frame)
    await hass.async_block_till_done()


async def tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: float) -> None:
    """Let time pass and run whatever falls due, such as the once-a-minute publication."""
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_first_broadcast_adds_the_device_and_its_entities(
    hass: HomeAssistant, init_bdnz: MockConfigEntry, bdnz_broadcast: Callable[..., bytes]
) -> None:
    await broadcast(hass, init_bdnz, bdnz_broadcast(1536))

    device = dr.async_get(hass).async_get_device_by_identifier(LIMITER, init_bdnz.entry_id)
    assert device is not None
    assert device.name == "NEP BDNZ-WIFI feedface"
    assert device.model == "BDNZ-WIFI"
    assert device.serial_number == "feedface"

    limit = hass.states.get(EXPORT_LIMIT)
    assert limit is not None
    assert limit.state == "1536"
    assert limit.attributes["state_class"] is SensorStateClass.MEASUREMENT
    assert "unit_of_measurement" not in limit.attributes
    online = hass.states.get(ONLINE)
    assert online is not None
    assert online.state == STATE_ON
    assert online.attributes[ATTR_DEVICE_CLASS] == BinarySensorDeviceClass.CONNECTIVITY

    registry = er.async_get(hass)
    assert registry.async_get(ONLINE).entity_category is EntityCategory.DIAGNOSTIC  # type: ignore[union-attr]
    assert registry.async_get(EXPORT_LIMIT).unique_id == "bdnz_feedface_export_limit"  # type: ignore[union-attr]


async def test_export_limit_changes_once_a_minute(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    init_bdnz: MockConfigEntry,
    bdnz_broadcast: Callable[..., bytes],
) -> None:
    await broadcast(hass, init_bdnz, bdnz_broadcast(1536))
    await tick(hass, freezer, 48)
    for value in (1596, 1600, 1600, 1596):
        await tick(hass, freezer, 2)
        await broadcast(hass, init_bdnz, bdnz_broadcast(value))

    assert hass.states.get(EXPORT_LIMIT).state == "1536"  # type: ignore[union-attr]
    # The first broadcast published at once; the next publication is a minute after it, 4 s after the latest.
    await tick(hass, freezer, 4)
    assert hass.states.get(EXPORT_LIMIT).state == "1600"  # type: ignore[union-attr]


async def test_a_quiet_limiter_goes_offline_and_its_limit_unavailable(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    init_bdnz: MockConfigEntry,
    bdnz_broadcast: Callable[..., bytes],
) -> None:
    await broadcast(hass, init_bdnz, bdnz_broadcast(1536))
    await tick(hass, freezer, 60)

    assert hass.states.get(ONLINE).state == STATE_OFF  # type: ignore[union-attr]
    assert hass.states.get(EXPORT_LIMIT).state == STATE_UNAVAILABLE  # type: ignore[union-attr]

    # Back within the next minute: online again at the following publication.
    await tick(hass, freezer, 55)
    await broadcast(hass, init_bdnz, bdnz_broadcast(1544))
    await tick(hass, freezer, 5)
    assert hass.states.get(ONLINE).state == STATE_ON  # type: ignore[union-attr]
    assert hass.states.get(EXPORT_LIMIT).state == "1544"  # type: ignore[union-attr]


async def test_entities_return_after_a_restart_before_the_limiter_broadcasts(
    hass: HomeAssistant,
    init_bdnz: MockConfigEntry,
    bdnz_broadcast: Callable[..., bytes],
) -> None:
    await broadcast(hass, init_bdnz, bdnz_broadcast(1536))
    # The fixture's patch of the listener port is still active here, so the reload binds a free port again.
    assert await hass.config_entries.async_reload(init_bdnz.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get(ONLINE).state == STATE_OFF  # type: ignore[union-attr]
    assert hass.states.get(EXPORT_LIMIT).state == STATE_UNAVAILABLE  # type: ignore[union-attr]


async def test_inverter_is_linked_to_the_limiter_it_names(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    hass_client_no_auth: ClientSessionGenerator,
    init_bdnz: MockConfigEntry,
    uploads: dict[str, bytes],
    bdnz_broadcast: Callable[..., bytes],
) -> None:
    """The test capture's BDM-1200-LV names limiter 0xFEEDFACE, the one broadcasting here."""
    client = await hass_client_no_auth()
    assert (await client.post("/t.php", data=uploads["bdm1200lv"])).status == 200
    await broadcast(hass, init_bdnz, bdnz_broadcast(1536))
    # The inverter coordinator's one-minute update makes the link.
    await tick(hass, freezer, 60)

    registry = dr.async_get(hass)
    inverter = registry.async_get_device_by_identifier((DOMAIN, "deadbeef"), init_bdnz.entry_id)
    limiter = registry.async_get_device_by_identifier(LIMITER, init_bdnz.entry_id)
    assert inverter is not None
    assert limiter is not None
    assert inverter.via_device_id == limiter.id


@pytest.mark.usefixtures("init_integration")
async def test_nothing_is_added_with_the_option_off(hass: HomeAssistant) -> None:
    assert hass.states.async_entity_ids("binary_sensor") == []
