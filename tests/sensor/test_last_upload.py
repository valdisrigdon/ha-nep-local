"""Tests for the "Last upload" sensor, which keeps the time of each inverter's latest upload."""

from datetime import datetime, timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed, mock_restore_cache_with_extra_data
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.nep_local.const import DOMAIN
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, EntityCategory
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr, entity_registry as er

LAST_UPLOAD = "sensor.nep_bdm_1200_lv_deadbeef_last_upload"
TEMPERATURE = "sensor.nep_bdm_1200_lv_deadbeef_temperature"
UPLOAD_TIME = "2026-12-11T14:04:27+00:00"


async def _post(hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator, upload: bytes) -> None:
    client = await hass_client_no_auth()
    response = await client.post("/t.php", data=upload)
    assert response.status == 200
    await hass.async_block_till_done()


async def _tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory, delta: timedelta) -> None:
    freezer.tick(delta)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


@pytest.fixture
def upload_time(freezer: FrozenDateTimeFactory) -> datetime:
    """Freeze the clock at the moment the test's first upload arrives."""
    freezer.move_to(UPLOAD_TIME)
    return datetime.fromisoformat(UPLOAD_TIME)


@pytest.mark.usefixtures("upload_time", "init_integration")
async def test_reports_when_the_upload_arrived(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    entity_registry: er.EntityRegistry,
    uploads: dict[str, bytes],
) -> None:
    await _post(hass, hass_client_no_auth, uploads["bdm1200lv"])

    state = hass.states.get(LAST_UPLOAD)
    assert state is not None
    assert state.state == UPLOAD_TIME
    assert state.attributes["device_class"] == "timestamp"
    entry = entity_registry.async_get(LAST_UPLOAD)
    assert entry is not None
    assert entry.entity_category is EntityCategory.DIAGNOSTIC
    assert entry.unique_id == "deadbeef_last_upload"


@pytest.mark.usefixtures("init_integration")
async def test_follows_each_upload(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    freezer: FrozenDateTimeFactory,
    upload_time: datetime,
    bdm1200lv_capture: list[bytes],
) -> None:
    await _post(hass, hass_client_no_auth, bdm1200lv_capture[0])
    await _tick(hass, freezer, timedelta(minutes=5))
    await _post(hass, hass_client_no_auth, bdm1200lv_capture[1])

    assert hass.states.get(LAST_UPLOAD).state == (upload_time + timedelta(minutes=5)).isoformat()


@pytest.mark.usefixtures("init_integration")
async def test_stays_available_when_the_inverter_goes_quiet(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    freezer: FrozenDateTimeFactory,
    upload_time: datetime,
    uploads: dict[str, bytes],
) -> None:
    """At dusk the readings go unavailable; the time of the last one is what is left to show."""
    await _post(hass, hass_client_no_auth, uploads["bdm1200lv"])

    await _tick(hass, freezer, timedelta(hours=10))

    assert hass.states.get(TEMPERATURE).state == STATE_UNAVAILABLE
    assert hass.states.get(LAST_UPLOAD).state == upload_time.isoformat()


@pytest.mark.usefixtures("mock_relay")
async def test_keeps_its_time_across_a_restart(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    config_entry: MockConfigEntry,
) -> None:
    """After a restart, before the inverter reports again, the stored time is shown."""
    _register_inverter(hass, device_registry, config_entry)
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State(LAST_UPLOAD, UPLOAD_TIME),
                {
                    "native_value": {"__type": "<class 'datetime.datetime'>", "isoformat": UPLOAD_TIME},
                    "native_unit_of_measurement": None,
                },
            )
        ],
    )

    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get(LAST_UPLOAD).state == UPLOAD_TIME
    assert hass.states.get(TEMPERATURE).state == STATE_UNAVAILABLE


@pytest.mark.usefixtures("mock_relay")
async def test_a_new_upload_replaces_the_stored_time(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    freezer: FrozenDateTimeFactory,
    device_registry: dr.DeviceRegistry,
    config_entry: MockConfigEntry,
    uploads: dict[str, bytes],
) -> None:
    _register_inverter(hass, device_registry, config_entry)
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State(LAST_UPLOAD, UPLOAD_TIME),
                {
                    "native_value": {"__type": "<class 'datetime.datetime'>", "isoformat": UPLOAD_TIME},
                    "native_unit_of_measurement": None,
                },
            )
        ],
    )
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    freezer.move_to("2026-12-12T13:00:00+00:00")

    await _post(hass, hass_client_no_auth, uploads["bdm1200lv"])

    assert hass.states.get(LAST_UPLOAD).state == "2026-12-12T13:00:00+00:00"


@pytest.mark.parametrize(
    "stored",
    [
        pytest.param(None, id="nothing-stored"),
        pytest.param({"native_value": "not a time", "native_unit_of_measurement": None}, id="not-a-time"),
    ],
)
@pytest.mark.usefixtures("mock_relay")
async def test_known_inverter_without_a_stored_time_is_unknown(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    config_entry: MockConfigEntry,
    stored: dict[str, object] | None,
) -> None:
    """Unknown, not unavailable: the sensor works, it has just never seen an upload."""
    _register_inverter(hass, device_registry, config_entry)
    if stored is not None:
        mock_restore_cache_with_extra_data(hass, [(State(LAST_UPLOAD, "not a time"), stored)])

    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get(LAST_UPLOAD).state == STATE_UNKNOWN


def _register_inverter(hass: HomeAssistant, device_registry: dr.DeviceRegistry, config_entry: MockConfigEntry) -> None:
    """Make the BDM-1200-LV `deadbeef` a known inverter, as if Home Assistant had seen it before a restart."""
    config_entry.add_to_hass(hass)
    device_registry.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={(DOMAIN, "deadbeef")},
        name="NEP BDM-1200-LV deadbeef",
        model="BDM-1200-LV",
    )
