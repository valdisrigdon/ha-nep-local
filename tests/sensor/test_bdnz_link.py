"""Tests for linking a BDM-1200-LV's device to the BDNZ-WIFI export limiter it names in its uploads."""

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.nep_local.const import DOMAIN
from custom_components.nep_local.entity import bdnz_identifier
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

pytestmark = pytest.mark.unit

# The test capture names the limiter 0xFEEDFACE, the BDM-1200-LV is 0xDEADBEEF and the BDM-400 0x12345678.
INVERTER = (DOMAIN, "deadbeef")
IPHP_INVERTER = (DOMAIN, "12345678")
LIMITER = bdnz_identifier("feedface")


def register_limiter(hass: HomeAssistant, entry: MockConfigEntry) -> dr.DeviceEntry:
    """Stand in for the limiter's own device, which a later change will register."""
    return dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={LIMITER}, manufacturer="NEP", model="BDNZ-WIFI-2"
    )


def device(hass: HomeAssistant, entry: MockConfigEntry, identifier: tuple[str, str]) -> dr.DeviceEntry:
    entry_device = dr.async_get(hass).async_get_device_by_identifier(identifier, entry.entry_id)
    assert entry_device is not None
    return entry_device


async def refresh(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Let the coordinator's one-minute update run, as it does between uploads."""
    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def test_identifier_is_prefixed_to_stay_apart_from_inverter_serials() -> None:
    assert bdnz_identifier("feedface") == (DOMAIN, "bdnz_feedface")


async def test_no_limiter_device_leaves_the_inverter_unlinked(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, inverters: MockConfigEntry
) -> None:
    await refresh(hass, freezer)

    assert device(hass, inverters, INVERTER).via_device_id is None
    assert dr.async_get(hass).async_get_device_by_identifier(LIMITER, inverters.entry_id) is None


async def test_limiter_registered_later_is_linked_on_the_next_update(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, inverters: MockConfigEntry
) -> None:
    limiter = register_limiter(hass, inverters)
    await refresh(hass, freezer)

    assert device(hass, inverters, INVERTER).via_device_id == limiter.id


async def test_iphp_inverter_is_never_linked(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, inverters: MockConfigEntry
) -> None:
    register_limiter(hass, inverters)
    await refresh(hass, freezer)

    assert device(hass, inverters, IPHP_INVERTER).via_device_id is None


async def test_link_survives_a_restart(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, inverters: MockConfigEntry
) -> None:
    limiter = register_limiter(hass, inverters)
    await refresh(hass, freezer)
    assert await hass.config_entries.async_reload(inverters.entry_id)
    await hass.async_block_till_done()

    assert device(hass, inverters, INVERTER).via_device_id == limiter.id
