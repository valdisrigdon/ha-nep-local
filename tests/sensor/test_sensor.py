"""Tests for the inverter devices and their sensors."""

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.typing import ClientSessionGenerator
from syrupy.assertion import SnapshotAssertion

from custom_components.nep_local.const import CONF_INVERTER_MODEL, DOMAIN
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

BDM400 = "sensor.nep_bdm_400_12345678"
BDM800 = "sensor.nep_bdm_800_cafef00d"
BDM1200LV = "sensor.nep_bdm_1200_lv_deadbeef"


async def _post(hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator, path: str, body: bytes) -> None:
    client = await hass_client_no_auth()
    response = await client.post(path, data=body)
    assert response.status == 200
    await hass.async_block_till_done()


async def _tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory, delta: timedelta) -> None:
    freezer.tick(delta)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def _value(hass: HomeAssistant, entity_id: str) -> float:
    state = hass.states.get(entity_id)
    assert state is not None, f"{entity_id} does not exist"
    return float(state.state)


@pytest.fixture
def frozen_clock(freezer: FrozenDateTimeFactory) -> None:
    """Pin the clock before the uploads, so the "Last upload" times in the snapshot do not change."""
    freezer.move_to("2026-12-11T14:04:27+00:00")


@pytest.mark.usefixtures("frozen_clock", "entity_registry_enabled_by_default", "inverters")
async def test_entities_match_snapshot(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, snapshot: SnapshotAssertion
) -> None:
    """Every entity of both formats: its registry entry and its state after one upload."""
    entries = sorted(
        er.async_entries_for_config_entry(entity_registry, hass.config_entries.async_entries(DOMAIN)[0].entry_id),
        key=lambda entry: entry.entity_id,
    )

    assert [(entry, hass.states.get(entry.entity_id)) for entry in entries] == snapshot


@pytest.mark.usefixtures("inverters")
async def test_each_inverter_is_a_device_of_its_own(
    device_registry: dr.DeviceRegistry, inverters: MockConfigEntry
) -> None:
    devices = {
        device.serial_number: device
        for device in dr.async_entries_for_config_entry(device_registry, inverters.entry_id)
    }

    assert set(devices) == {"12345678", "deadbeef"}
    tphp = device_registry.async_get_device_by_identifier((DOMAIN, "deadbeef"), inverters.entry_id)
    assert tphp is not None
    assert (tphp.name, tphp.manufacturer, tphp.model) == (
        "NEP BDM-1200-LV deadbeef",
        "Northern Electric Power (NEP)",
        "BDM-1200-LV",
    )
    assert devices["12345678"].model == "BDM-400"


@pytest.mark.usefixtures("inverters")
async def test_bdm1200lv_reports_per_input_values(hass: HomeAssistant) -> None:
    """The first upload of the capture: three inputs sharing about 99 W, 19 counts of 3.4 Wh each so far."""
    assert _value(hass, f"{BDM1200LV}_power") == pytest.approx(99.30, abs=0.01)
    assert [_value(hass, f"{BDM1200LV}_pv_input_{index}_power") for index in (1, 2, 3)] == pytest.approx(
        [32.34, 33.79, 33.13], abs=0.01
    )
    assert _value(hass, f"{BDM1200LV}_energy_today") == pytest.approx(64.6)
    assert [_value(hass, f"{BDM1200LV}_pv_input_{index}_energy_today") for index in (1, 2, 3)] == pytest.approx(
        [20.4, 20.4, 20.4]
    )
    assert hass.states.get(f"{BDM1200LV}_grid_status").state == "ok"
    assert hass.states.get(f"{BDM1200LV}_dc_current") is None
    assert hass.states.get(f"{BDM1200LV}_operating_mode") is None


@pytest.mark.usefixtures("inverters")
async def test_bdm400_reports_its_single_string(hass: HomeAssistant) -> None:
    assert _value(hass, f"{BDM400}_power") == pytest.approx(200.0)
    assert _value(hass, f"{BDM400}_energy_today") == pytest.approx(300.0)
    assert _value(hass, f"{BDM400}_dc_current") == pytest.approx(3.0)
    assert hass.states.get(f"{BDM400}_pv_input_1_power") is None


@pytest.mark.parametrize("config_entry", [{CONF_INVERTER_MODEL: "bdm-800"}], indirect=True)
@pytest.mark.usefixtures("init_integration")
async def test_bdm800_uses_its_calibrated_scales(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator, uploads: dict[str, bytes]
) -> None:
    await _post(hass, hass_client_no_auth, "/i.php", uploads["bdm800"])

    assert _value(hass, f"{BDM800}_power") == pytest.approx(381.97, abs=0.01)
    assert _value(hass, f"{BDM800}_energy_today") == pytest.approx(923.2)
    assert _value(hass, f"{BDM800}_dc_current") == pytest.approx(8.0)
    assert hass.states.get(f"{BDM800}_operating_mode").state == "generating"


@pytest.mark.usefixtures("inverters")
@pytest.mark.parametrize(
    "entity",
    [
        f"{BDM400}_internal_voltage",
        f"{BDM400}_dc_current_channel_1",
        f"{BDM400}_dc_current_channel_2",
        f"{BDM400}_reactive_power",
        f"{BDM1200LV}_internal_voltage",
    ],
)
async def test_uncertain_values_are_disabled_by_default(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, entity: str
) -> None:
    entry = entity_registry.async_get(entity)

    assert entry is not None
    assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert hass.states.get(entity) is None


@pytest.mark.usefixtures("init_integration")
async def test_updates_follow_each_upload(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator, bdm1200lv_capture: list[bytes]
) -> None:
    """Replaying the 3-hour capture: the energy counter climbs to the last upload's 697 Wh."""
    seen: list[float] = []
    for upload in bdm1200lv_capture:
        await _post(hass, hass_client_no_auth, "/t.php", upload)
        seen.append(_value(hass, f"{BDM1200LV}_energy_today"))

    assert seen == sorted(seen)
    assert seen[-1] == pytest.approx(697.0)
    assert _value(hass, f"{BDM1200LV}_power") == pytest.approx(499.3, abs=0.01)


@pytest.mark.parametrize(
    ("entity", "still_current", "expired"),
    [
        pytest.param(f"{BDM1200LV}_temperature", timedelta(minutes=14), timedelta(minutes=2), id="tphp-15-min"),
        pytest.param(f"{BDM400}_temperature", timedelta(minutes=49), timedelta(minutes=2), id="iphp-50-min"),
    ],
)
@pytest.mark.usefixtures("inverters")
async def test_goes_unavailable_after_missed_uploads(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    entity: str,
    still_current: timedelta,
    expired: timedelta,
) -> None:
    """At dusk the inverter stops uploading; its last readings must not linger as if current."""
    await _tick(hass, freezer, still_current)
    assert hass.states.get(entity).state != STATE_UNAVAILABLE

    await _tick(hass, freezer, expired)
    assert hass.states.get(entity).state == STATE_UNAVAILABLE


@pytest.mark.usefixtures("inverters")
async def test_a_new_upload_makes_it_available_again(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    freezer: FrozenDateTimeFactory,
    bdm1200lv_capture: list[bytes],
) -> None:
    await _tick(hass, freezer, timedelta(hours=10))
    assert hass.states.get(f"{BDM1200LV}_temperature").state == STATE_UNAVAILABLE

    await _post(hass, hass_client_no_auth, "/t.php", bdm1200lv_capture[1])

    assert _value(hass, f"{BDM1200LV}_temperature") > 0


async def test_known_inverters_are_restored_after_a_restart(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    entity_registry: er.EntityRegistry,
    inverters: MockConfigEntry,
    uploads: dict[str, bytes],
) -> None:
    """Sensors exist before the first upload after a restart, so history and dashboards carry on."""
    entities_before = set(entity_registry.entities)
    assert await hass.config_entries.async_reload(inverters.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get(f"{BDM1200LV}_temperature").state == STATE_UNAVAILABLE
    assert hass.states.get(f"{BDM400}_temperature").state == STATE_UNAVAILABLE
    assert _value(hass, f"{BDM1200LV}_power") == 0
    assert set(entity_registry.entities) == entities_before

    await _post(hass, hass_client_no_auth, "/t.php", uploads["bdm1200lv"])

    assert _value(hass, f"{BDM1200LV}_power") == pytest.approx(99.30, abs=0.01)
    assert hass.states.get(f"{BDM400}_temperature").state == STATE_UNAVAILABLE


async def test_restored_iphp_inverter_takes_the_configured_model(
    hass: HomeAssistant, device_registry: dr.DeviceRegistry, inverters: MockConfigEntry
) -> None:
    """After the model option changes, a restored /i.php device shows the new model before it next reports."""
    hass.config_entries.async_update_entry(inverters, options={**inverters.options, CONF_INVERTER_MODEL: "bdm-800"})
    assert await hass.config_entries.async_reload(inverters.entry_id)
    await hass.async_block_till_done()

    device = device_registry.async_get_device_by_identifier((DOMAIN, "12345678"), inverters.entry_id)
    assert device is not None
    assert device.model == "BDM-800"


async def test_an_unrecognised_device_is_skipped(
    hass: HomeAssistant, device_registry: dr.DeviceRegistry, config_entry: MockConfigEntry, mock_relay: object
) -> None:
    """A device whose model this version does not know gets no sensors rather than failing the setup."""
    config_entry.add_to_hass(hass)
    device_registry.async_get_or_create(
        config_entry_id=config_entry.entry_id, identifiers={(DOMAIN, "cafef00d")}, model="BDM-2000"
    )

    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.async_entity_ids("sensor") == []


@pytest.mark.usefixtures("init_integration")
async def test_an_upload_that_does_not_decode_adds_nothing(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    device_registry: dr.DeviceRegistry,
    init_integration: MockConfigEntry,
) -> None:
    await _post(hass, hass_client_no_auth, "/t.php", b"\x79" * 69)

    assert dr.async_entries_for_config_entry(device_registry, init_integration.entry_id) == []
    assert hass.states.async_entity_ids("sensor") == []
