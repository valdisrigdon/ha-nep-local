"""Tests for what the sensors show while the inverter is not reporting, as every night."""

from datetime import datetime

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed, mock_restore_cache_with_extra_data
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.nep_local.const import DOMAIN
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr

DEVICE = "sensor.nep_bdm_1200_lv_deadbeef"
POWERS = [f"{DEVICE}_power", *(f"{DEVICE}_pv_input_{index}_power" for index in (1, 2, 3))]
ENERGIES = [f"{DEVICE}_energy_today", *(f"{DEVICE}_pv_input_{index}_energy_today" for index in (1, 2, 3))]
UNAVAILABLE_AT_NIGHT = [f"{DEVICE}_temperature", f"{DEVICE}_grid_frequency", f"{DEVICE}_grid_status"]
# The capture's last upload: 499.3 W in total and 697.0 Wh today, 227.8 / 234.6 / 231.2 Wh per input.
LAST_ENERGIES = [697.0, 227.8, 234.6, 231.2]
# 4:19 PM in New York, a few minutes before a December sunset.
DUSK = "2026-12-13T16:19:24-05:00"


@pytest.fixture
async def new_york(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Run Home Assistant in New York, the clock at the last upload of the day."""
    await hass.config.async_set_time_zone("America/New_York")
    freezer.move_to(DUSK)


@pytest.fixture
async def last_upload_of_the_day(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    init_integration: MockConfigEntry,
    bdm1200lv_capture: list[bytes],
) -> MockConfigEntry:
    """
    Receive the capture's last upload at dusk; no upload follows.

    Returns:
        The loaded config entry.

    """
    client = await hass_client_no_auth()
    response = await client.post("/t.php", data=bdm1200lv_capture[-1])
    assert response.status == 200
    await hass.async_block_till_done()
    return init_integration


async def _move_to(hass: HomeAssistant, freezer: FrozenDateTimeFactory, moment: str) -> None:
    freezer.move_to(moment)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def _values(hass: HomeAssistant, entity_ids: list[str]) -> list[float]:
    return [float(hass.states.get(entity_id).state) for entity_id in entity_ids]


def _restore(hass: HomeAssistant, values: list[float], stored_at: datetime) -> None:
    """Fill the restore cache as if Home Assistant had stopped with these day totals, written at `stored_at`."""
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State(entity_id, str(value), last_updated=stored_at),
                {"native_value": value, "native_unit_of_measurement": "Wh"},
            )
            for entity_id, value in zip(ENERGIES, values, strict=True)
        ],
    )


async def _restart_with_known_inverter(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """Set the entry up with the inverter already in the device registry, as after a restart."""
    config_entry.add_to_hass(hass)
    dr.async_get(hass).async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={(DOMAIN, "deadbeef")},
        name="NEP BDM-1200-LV deadbeef",
        model="BDM-1200-LV",
    )
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.usefixtures("new_york", "last_upload_of_the_day")
async def test_power_reads_zero_once_the_inverter_stops(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """An inverter that is not reporting is not producing: 0 W, not a gap in the graph."""
    assert _values(hass, POWERS) == pytest.approx([499.3, 164.3, 168.24, 166.68], abs=0.01)

    await _move_to(hass, freezer, "2026-12-13T16:35:00-05:00")

    assert _values(hass, POWERS) == [0, 0, 0, 0]


@pytest.mark.usefixtures("new_york", "last_upload_of_the_day")
async def test_energy_keeps_the_days_total_all_evening(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await _move_to(hass, freezer, "2026-12-13T23:59:00-05:00")

    assert _values(hass, ENERGIES) == pytest.approx(LAST_ENERGIES)


@pytest.mark.usefixtures("new_york", "last_upload_of_the_day")
async def test_energy_returns_to_zero_at_local_midnight(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """At 1 AM "today" has produced nothing yet; yesterday's total is history, not today's."""
    await _move_to(hass, freezer, "2026-12-14T00:01:00-05:00")

    assert _values(hass, ENERGIES) == [0, 0, 0, 0]


@pytest.mark.usefixtures("new_york", "last_upload_of_the_day")
async def test_readings_without_a_night_value_go_unavailable(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await _move_to(hass, freezer, "2026-12-13T16:35:00-05:00")

    assert [hass.states.get(entity_id).state for entity_id in UNAVAILABLE_AT_NIGHT] == [STATE_UNAVAILABLE] * 3


@pytest.mark.usefixtures("new_york", "last_upload_of_the_day")
async def test_the_first_upload_of_the_morning_takes_over(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    freezer: FrozenDateTimeFactory,
    bdm1200lv_capture: list[bytes],
) -> None:
    await _move_to(hass, freezer, "2026-12-14T08:00:00-05:00")
    client = await hass_client_no_auth()

    await client.post("/t.php", data=bdm1200lv_capture[0])
    await hass.async_block_till_done()

    assert _values(hass, [ENERGIES[0], POWERS[0]]) == pytest.approx([64.6, 99.3], abs=0.01)
    assert hass.states.get(UNAVAILABLE_AT_NIGHT[0]).state != STATE_UNAVAILABLE


@pytest.mark.usefixtures("new_york", "mock_relay")
async def test_restart_in_the_evening_keeps_the_days_total(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    _restore(hass, LAST_ENERGIES, datetime.fromisoformat(DUSK))

    await _restart_with_known_inverter(hass, config_entry)

    assert _values(hass, ENERGIES) == pytest.approx(LAST_ENERGIES)
    assert _values(hass, POWERS) == [0, 0, 0, 0]


@pytest.mark.usefixtures("new_york", "mock_relay")
async def test_restart_after_midnight_starts_the_day_at_zero(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, config_entry: MockConfigEntry
) -> None:
    """The stored totals are from yesterday, so they are not today's."""
    _restore(hass, LAST_ENERGIES, datetime.fromisoformat(DUSK))
    freezer.move_to("2026-12-14T06:30:00-05:00")

    await _restart_with_known_inverter(hass, config_entry)

    assert _values(hass, ENERGIES) == [0, 0, 0, 0]


@pytest.mark.usefixtures("new_york", "mock_relay")
async def test_restored_total_lasts_until_midnight(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, config_entry: MockConfigEntry
) -> None:
    _restore(hass, LAST_ENERGIES, datetime.fromisoformat(DUSK))
    await _restart_with_known_inverter(hass, config_entry)

    await _move_to(hass, freezer, "2026-12-14T00:01:00-05:00")

    assert _values(hass, ENERGIES) == [0, 0, 0, 0]


@pytest.mark.usefixtures("new_york", "mock_relay")
async def test_restart_without_stored_totals_starts_at_zero(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    await _restart_with_known_inverter(hass, config_entry)

    assert _values(hass, ENERGIES) == [0, 0, 0, 0]
    assert _values(hass, POWERS) == [0, 0, 0, 0]


@pytest.mark.usefixtures("new_york", "mock_relay")
async def test_a_stored_value_that_is_not_a_number_is_ignored(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State(ENERGIES[0], "unknown", last_updated=datetime.fromisoformat(DUSK)),
                {"native_value": None, "native_unit_of_measurement": "Wh"},
            )
        ],
    )

    await _restart_with_known_inverter(hass, config_entry)

    assert _values(hass, ENERGIES[:1]) == [0]
