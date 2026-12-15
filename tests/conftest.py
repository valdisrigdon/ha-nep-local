"""Shared fixtures for the nep_local tests."""

from collections.abc import AsyncIterator, Callable, Generator
import logging
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry, load_fixture, load_json_object_fixture
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.nep_local.api import UPSTREAM_HOST
from custom_components.nep_local.api.upstream import RelayResult, UpstreamRelay
from custom_components.nep_local.const import (
    CONF_FORWARD_UPSTREAM,
    CONF_INVERTER_MODEL,
    CONF_LISTEN_BDNZ,
    CONF_LISTEN_PORT,
    CONF_UPSTREAM_HOST,
    DOMAIN,
)
from homeassistant.core import HomeAssistant

DEFAULT_OPTIONS: dict[str, Any] = {
    CONF_INVERTER_MODEL: "bdm-400",
    CONF_LISTEN_PORT: 0,
    CONF_FORWARD_UPSTREAM: False,
    CONF_UPSTREAM_HOST: UPSTREAM_HOST,
    CONF_LISTEN_BDNZ: False,
}


@pytest.fixture(autouse=True)
def fail_on_deprecation_report(caplog: pytest.LogCaptureFixture) -> Generator[None]:
    """Fail a test when Home Assistant logs a deprecation this integration caused."""
    yield
    reports = [
        message
        for record in [*caplog.get_records("setup"), *caplog.get_records("call")]
        if record.levelno >= logging.WARNING
        and DOMAIN in (message := record.getMessage())
        and message.startswith(("Detected that custom integration", "The deprecated"))
    ]
    assert not reports, "\n".join(reports)


@pytest.fixture(scope="session")
def uploads() -> dict[str, bytes]:
    """
    Return test uploads by name.

    - bdm400: a BDM-400 frame constructed for the protocol specification (section 7.2), serial 0x12345678
    - bdm800: a BDM-800 frame constructed for the protocol specification (section 7.3), serial 0xCAFEF00D
    - bdm1200lv: the first upload of the BDM-1200-LV capture

    The capture has its serial anonymized to 0xDEADBEEF, its BDNZ-WIFI ID to 0xFEEDFACE, and both checksums
    recomputed.
    """
    return {name: bytes.fromhex(payload) for name, payload in load_json_object_fixture("uploads.json").items()} | {
        "bdm1200lv": _bdm1200lv_capture()[0]
    }


@pytest.fixture(scope="session")
def bdm1200lv_capture() -> list[bytes]:
    """Return the 40 /t.php uploads of a 3-hour live BDM-1200-LV capture, oldest first, serial 0xDEADBEEF."""
    return _bdm1200lv_capture()


def _bdm1200lv_capture() -> list[bytes]:
    lines = load_fixture("bdm1200lv_capture.txt").splitlines()
    return [bytes.fromhex(line) for line in lines if line and not line.startswith("#")]


@pytest.fixture
def mock_relay() -> Generator[AsyncMock]:
    """
    Replace the delivery to the NEP cloud, the integration's only outbound call.

    The mock is autospecced, so each call's first argument is the relay itself and its `host` can be checked.
    """
    with patch.object(UpstreamRelay, "async_relay", autospec=True) as relay:
        relay.return_value = RelayResult(address="203.0.113.7", status=200, body=b"20261211090427")
        yield relay


@pytest.fixture
def config_entry(request: pytest.FixtureRequest) -> MockConfigEntry:
    """Return a config entry for this integration; parametrize it indirectly to override its options."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="NEP Local",
        data={},
        options={**DEFAULT_OPTIONS, **getattr(request, "param", {})},
    )


@pytest.fixture
async def init_integration(
    hass: HomeAssistant,
    mock_relay: AsyncMock,
    config_entry: MockConfigEntry,
) -> MockConfigEntry:
    """
    Set up the integration from a config entry, with the relay to the cloud mocked.

    Returns:
        The config entry, now loaded.

    """
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry


@pytest.fixture
async def inverters(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    init_integration: MockConfigEntry,
    uploads: dict[str, bytes],
) -> MockConfigEntry:
    """
    Receive one upload in each format: a BDM-400 on /i.php (serial 12345678) and a BDM-1200-LV on /t.php (deadbeef).

    Returns:
        The loaded config entry, now with both inverters' devices and sensors.

    """
    client = await hass_client_no_auth()
    for path, upload in (("/i.php", "bdm400"), ("/t.php", "bdm1200lv")):
        response = await client.post(path, data=uploads[upload])
        assert response.status == 200
    await hass.async_block_till_done()
    return init_integration


BDNZ_PORT = "custom_components.nep_local.BDNZ_BROADCAST_PORT"


def _bdnz_broadcast(value: int, bdnz_id: int = 0xFEEDFACE) -> bytes:
    """
    Build a BDNZ-WIFI broadcast as PROTOCOL.md section 8.6 lays it out, with the constant bytes as captured.

    Returns:
        The 30-byte frame with both checksums.

    """
    body = (
        bytes.fromhex("7917004015000000aaaaaaaa00001600aaaaaaaa")
        + bdnz_id.to_bytes(4, "little")
        + value.to_bytes(2, "little")
        + ((value + 0x593D) & 0xFFFF).to_bytes(2, "little")
    )
    total = sum(body[1:]) & 0xFF
    parity = 0
    for byte in body[1:]:
        parity ^= byte
    return body + bytes([total, parity])


type BroadcastFactory = Callable[..., bytes]
"""Builds a BDNZ-WIFI broadcast from a control value and, optionally, a device ID (default 0xFEEDFACE)."""


@pytest.fixture
def bdnz_broadcast() -> BroadcastFactory:
    """
    Return a builder of BDNZ-WIFI broadcasts.

    Returns:
        A function of the control value and an optional `bdnz_id`.

    """
    return _bdnz_broadcast


@pytest.fixture
async def init_bdnz(
    hass: HomeAssistant,
    mock_relay: AsyncMock,
    socket_enabled: None,
) -> AsyncIterator[MockConfigEntry]:
    """
    Set up the integration with the BDNZ-WIFI option on, its listener on a free port of 127.0.0.1's choosing.

    Broadcasts are fed to the coordinator directly with `entry.runtime_data.bdnz.async_handle_datagram`.

    Yields:
        The loaded config entry.

    """
    entry = MockConfigEntry(domain=DOMAIN, title="NEP Local", options={**DEFAULT_OPTIONS, CONF_LISTEN_BDNZ: True})
    entry.add_to_hass(hass)
    with patch(BDNZ_PORT, 0):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        yield entry
