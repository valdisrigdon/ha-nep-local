"""Tests for relaying uploads to the NEP cloud and reporting a relay that would loop."""

import logging
from unittest.mock import AsyncMock

import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.nep_local.api.upstream import UpstreamLoopError, UpstreamUnreachableError
from custom_components.nep_local.const import CONF_FORWARD_UPSTREAM, CONF_UPSTREAM_HOST, DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

FORWARD = {CONF_FORWARD_UPSTREAM: True}
# A framed message in a layout the decoder does not know: start byte, any bytes, both checksums.
UNKNOWN_FRAME = bytes.fromhex("790011223344") + bytes((0xAA, 0x44))


async def _upload(hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator, path: str, body: bytes) -> None:
    client = await hass_client_no_auth()
    await client.post(path, data=body)
    # The relay runs as a background task, so the inverter's reply never waits for the cloud.
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.mark.parametrize("config_entry", [FORWARD], indirect=True)
@pytest.mark.usefixtures("init_integration")
async def test_relays_each_upload_unchanged(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator, mock_relay: AsyncMock, uploads: dict[str, bytes]
) -> None:
    tphp = uploads["bdm1200lv"]

    await _upload(hass, hass_client_no_auth, "/i.php", uploads["bdm400"])
    await _upload(hass, hass_client_no_auth, "/t.php", tphp)

    assert [call.args[1:] for call in mock_relay.call_args_list] == [("/i.php", uploads["bdm400"]), ("/t.php", tphp)]
    assert mock_relay.call_args.args[0].host == "www.nepviewer.net"


@pytest.mark.parametrize("config_entry", [FORWARD], indirect=True)
@pytest.mark.usefixtures("init_integration")
async def test_relays_a_frame_it_cannot_decode(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator, mock_relay: AsyncMock
) -> None:
    """The cloud may know a layout the decoder does not; a well-framed message is passed on."""
    await _upload(hass, hass_client_no_auth, "/i.php", UNKNOWN_FRAME)

    assert mock_relay.call_args.args[1:] == ("/i.php", UNKNOWN_FRAME)


@pytest.mark.parametrize("config_entry", [FORWARD], indirect=True)
@pytest.mark.usefixtures("init_integration")
async def test_does_not_relay_noise(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator, mock_relay: AsyncMock
) -> None:
    """Anything on the network can post to the endpoint; only NEP frames reach the cloud."""
    await _upload(hass, hass_client_no_auth, "/i.php", b"hello")

    mock_relay.assert_not_called()


@pytest.mark.usefixtures("init_integration")
async def test_relays_nothing_by_default(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator, mock_relay: AsyncMock, uploads: dict[str, bytes]
) -> None:
    await _upload(hass, hass_client_no_auth, "/i.php", uploads["bdm400"])

    mock_relay.assert_not_called()


@pytest.mark.parametrize("config_entry", [{**FORWARD, CONF_UPSTREAM_HOST: "47.88.12.34"}], indirect=True)
@pytest.mark.usefixtures("init_integration")
async def test_relays_to_a_pinned_address(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator, mock_relay: AsyncMock, uploads: dict[str, bytes]
) -> None:
    await _upload(hass, hass_client_no_auth, "/i.php", uploads["bdm400"])

    assert mock_relay.call_args.args[0].host == "47.88.12.34"


@pytest.mark.parametrize("config_entry", [FORWARD], indirect=True)
@pytest.mark.usefixtures("init_integration")
async def test_loop_raises_an_issue_until_a_relay_succeeds(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    mock_relay: AsyncMock,
    issue_registry: ir.IssueRegistry,
    uploads: dict[str, bytes],
) -> None:
    mock_relay.side_effect = UpstreamLoopError("www.nepviewer.net", "192.168.1.231")
    await _upload(hass, hass_client_no_auth, "/i.php", uploads["bdm400"])

    issue = issue_registry.async_get_issue(DOMAIN, "upstream_loop")
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.WARNING
    assert issue.translation_placeholders == {"host": "www.nepviewer.net", "address": "192.168.1.231"}

    mock_relay.side_effect = None
    await _upload(hass, hass_client_no_auth, "/i.php", uploads["bdm400"])

    assert issue_registry.async_get_issue(DOMAIN, "upstream_loop") is None


@pytest.mark.parametrize("config_entry", [FORWARD], indirect=True)
async def test_turning_the_relay_off_clears_the_loop_issue(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    mock_relay: AsyncMock,
    issue_registry: ir.IssueRegistry,
    init_integration: MockConfigEntry,
    uploads: dict[str, bytes],
) -> None:
    mock_relay.side_effect = UpstreamLoopError("www.nepviewer.net", "192.168.1.231")
    await _upload(hass, hass_client_no_auth, "/i.php", uploads["bdm400"])
    assert issue_registry.async_get_issue(DOMAIN, "upstream_loop") is not None

    hass.config_entries.async_update_entry(
        init_integration, options={**init_integration.options, CONF_FORWARD_UPSTREAM: False}
    )
    assert await hass.config_entries.async_reload(init_integration.entry_id)

    assert issue_registry.async_get_issue(DOMAIN, "upstream_loop") is None


@pytest.mark.parametrize("config_entry", [FORWARD], indirect=True)
@pytest.mark.usefixtures("init_integration")
async def test_unreachable_cloud_is_logged_once_and_its_recovery_too(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    mock_relay: AsyncMock,
    caplog: pytest.LogCaptureFixture,
    uploads: dict[str, bytes],
) -> None:
    """A cloud outage of hours would otherwise log a warning for every upload."""
    mock_relay.side_effect = UpstreamUnreachableError("cannot connect to 203.0.113.7:80")
    with caplog.at_level(logging.INFO, logger="custom_components.nep_local"):
        for _ in range(3):
            await _upload(hass, hass_client_no_auth, "/i.php", uploads["bdm400"])
        mock_relay.side_effect = None
        await _upload(hass, hass_client_no_auth, "/i.php", uploads["bdm400"])

    messages = [
        (record.levelno, record.getMessage())
        for record in caplog.records
        if record.name.startswith("custom_components.nep_local") and record.levelno >= logging.INFO
    ]
    assert messages == [
        (logging.WARNING, "Cannot relay uploads to the NEP cloud: cannot connect to 203.0.113.7:80"),
        (logging.INFO, "Relaying uploads to the NEP cloud works again"),
    ]


@pytest.mark.parametrize("config_entry", [FORWARD], indirect=True)
async def test_a_failing_relay_never_reaches_the_inverter(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    mock_relay: AsyncMock,
    init_integration: MockConfigEntry,
    uploads: dict[str, bytes],
) -> None:
    mock_relay.side_effect = UpstreamUnreachableError("no answer")
    client = await hass_client_no_auth()

    response = await client.post("/i.php", data=uploads["bdm400"])
    await hass.async_block_till_done(wait_background_tasks=True)

    assert response.status == 200
    assert (await response.text()).isdigit()
