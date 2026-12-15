"""Tests for the BDNZ-WIFI coordinator: every broadcast is taken, the entities see one mean per minute."""

from collections.abc import Callable
from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.nep_local.coordinator import BdnzCoordinator
from homeassistant.core import HomeAssistant

pytestmark = pytest.mark.unit

# PROTOCOL.md section 8.7: device ID 0xFEEDFACE, control value 1,600.
EXAMPLE = bytes.fromhex("7917004015000000aaaaaaaa00001600aaaaaaaacefaedfe40067d5fa717")


def coordinator_of(entry: MockConfigEntry) -> BdnzCoordinator:
    coordinator = entry.runtime_data.bdnz
    assert coordinator is not None
    return coordinator


async def next_minute(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_first_broadcast_is_published_at_once(
    hass: HomeAssistant, init_bdnz: MockConfigEntry, bdnz_broadcast: Callable[..., bytes]
) -> None:
    coordinator = coordinator_of(init_bdnz)
    coordinator.async_handle_datagram(bdnz_broadcast(1536))

    reading = coordinator.data["feedface"]
    assert reading.control_value == 1536
    assert reading.online is True


async def test_publishes_the_minutes_mean_rounded_to_a_step(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    init_bdnz: MockConfigEntry,
    bdnz_broadcast: Callable[..., bytes],
) -> None:
    coordinator = coordinator_of(init_bdnz)
    coordinator.async_handle_datagram(bdnz_broadcast(1500))
    for value in (1512, 1516, 1516, 1520, 1600):
        freezer.tick(timedelta(seconds=1.8))
        coordinator.async_handle_datagram(bdnz_broadcast(value))
    # Further values arrive between publications without changing what the entities see.
    assert coordinator.data["feedface"].control_value == 1500

    await next_minute(hass, freezer)

    # mean(1512, 1516, 1516, 1520, 1600) = 1532.8, rounded to a multiple of 4.
    assert coordinator.data["feedface"].control_value == 1532


async def test_silence_marks_the_limiter_offline(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    init_bdnz: MockConfigEntry,
    bdnz_broadcast: Callable[..., bytes],
) -> None:
    coordinator = coordinator_of(init_bdnz)
    coordinator.async_handle_datagram(bdnz_broadcast(1536))

    await next_minute(hass, freezer)

    reading = coordinator.data["feedface"]
    assert reading.online is False
    assert reading.control_value is None


async def test_a_broadcast_shortly_before_publication_keeps_it_online(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    init_bdnz: MockConfigEntry,
    bdnz_broadcast: Callable[..., bytes],
) -> None:
    coordinator = coordinator_of(init_bdnz)
    coordinator.async_handle_datagram(bdnz_broadcast(1536))
    freezer.tick(timedelta(seconds=55))
    coordinator.async_handle_datagram(bdnz_broadcast(1540))

    # The first broadcast published at once, so the next publication is a minute after it: 5 s after the latest.
    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    reading = coordinator.data["feedface"]
    assert reading.online is True
    assert reading.control_value == 1540


async def test_limiters_are_kept_apart(
    hass: HomeAssistant, init_bdnz: MockConfigEntry, bdnz_broadcast: Callable[..., bytes]
) -> None:
    coordinator = coordinator_of(init_bdnz)
    coordinator.async_handle_datagram(bdnz_broadcast(1536))
    coordinator.async_handle_datagram(bdnz_broadcast(1400, bdnz_id=0x0BADF00D))

    assert coordinator.data["feedface"].control_value == 1536
    assert coordinator.data["0badf00d"].control_value == 1400


@pytest.mark.parametrize(
    "payload",
    [b"", b"noise", EXAMPLE[:-1], EXAMPLE[:-1] + b"\x00"],
    ids=["empty", "noise", "short", "bad-checksum"],
)
async def test_counts_and_ignores_what_does_not_decode(
    hass: HomeAssistant, init_bdnz: MockConfigEntry, payload: bytes
) -> None:
    coordinator = coordinator_of(init_bdnz)
    coordinator.async_handle_datagram(payload)

    assert coordinator.data == {}
    assert coordinator.stats.rejected == 1
    assert coordinator.stats.accepted == 0
    assert coordinator.stats.last_rejection is not None
