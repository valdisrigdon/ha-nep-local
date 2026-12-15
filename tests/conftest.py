"""Shared fixtures for the nep_local tests."""

from collections.abc import Generator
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
