"""Tests for the config entry diagnostics."""

from datetime import datetime
import json
from unittest.mock import AsyncMock

import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.diagnostics import get_diagnostics_for_config_entry
from pytest_homeassistant.typing import ClientSessionGenerator
from syrupy.assertion import SnapshotAssertion

from custom_components.nep_local.api.upstream import UpstreamUnreachableError
from custom_components.nep_local.const import CONF_FORWARD_UPSTREAM
from homeassistant.core import HomeAssistant


async def test_diagnostics_match_snapshot(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    inverters: MockConfigEntry,
    snapshot: SnapshotAssertion,
) -> None:
    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, inverters)

    # The reception time is the test's wall clock; check its shape and keep it out of the snapshot.
    for inverter in diagnostics["inverters"]:
        assert datetime.fromisoformat(inverter.pop("received")).tzinfo is not None
    assert diagnostics == snapshot


async def test_serial_numbers_never_appear(
    hass: HomeAssistant, hass_client: ClientSessionGenerator, inverters: MockConfigEntry
) -> None:
    """Not in hexadecimal, not as the raw little-endian bytes, not as the decimal number."""
    text = json.dumps(await get_diagnostics_for_config_entry(hass, hass_client, inverters))

    for secret in ("deadbeef", "efbeadde", str(0xDEADBEEF), "12345678", "78563412", str(0x12345678)):
        assert secret not in text
    assert "de***ef" in text
    assert "12***78" in text


async def test_bdnz_id_never_appears(
    hass: HomeAssistant, hass_client: ClientSessionGenerator, inverters: MockConfigEntry
) -> None:
    """The BDM-1200-LV upload names the site's BDNZ-WIFI limiter, 0xFEEDFACE in the test capture."""
    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, inverters)
    text = json.dumps(diagnostics)

    for secret in ("feedface", "FEEDFACE", "cefaedfe", str(0xFEEDFACE)):
        assert secret not in text
    assert sorted(str(inverter["bdnz"]) for inverter in diagnostics["inverters"]) == ["None", "fe***ce"]


@pytest.mark.parametrize("config_entry", [{CONF_FORWARD_UPSTREAM: True}], indirect=True)
async def test_diagnostics_report_relay_failures(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    hass_client_no_auth: ClientSessionGenerator,
    init_integration: MockConfigEntry,
    mock_relay: AsyncMock,
    uploads: dict[str, bytes],
) -> None:
    mock_relay.side_effect = UpstreamUnreachableError("cannot connect to 203.0.113.7:80")
    client = await hass_client_no_auth()
    await client.post("/i.php", data=uploads["bdm400"])
    await client.post("/i.php", data=b"noise")
    await hass.async_block_till_done(wait_background_tasks=True)

    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, init_integration)

    assert diagnostics["receiving"]["relay_host"] == "www.nepviewer.net"
    assert diagnostics["uploads"] == {
        "accepted": 1,
        "rejected": 1,
        "relayed": 0,
        "relay_failures": 1,
        "last_rejection": "/i.php: payload too short: expected 45 bytes, got 5",
        "last_relay_error": "cannot connect to 203.0.113.7:80",
    }
