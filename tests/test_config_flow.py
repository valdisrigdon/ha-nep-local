"""Tests for the setup and options flows."""

from collections.abc import Iterator
import socket
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.nep_local import async_setup_entry
from custom_components.nep_local.const import (
    CONF_FORWARD_UPSTREAM,
    CONF_INVERTER_MODEL,
    CONF_LISTEN_BDNZ,
    CONF_LISTEN_PORT,
    CONF_UPSTREAM_HOST,
    DOMAIN,
)
from homeassistant.components.http import ApiConfig
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component

SETUP_ENTRY = "custom_components.nep_local.async_setup_entry"
# The options of the `config_entry` fixture.
DEFAULT_OPTIONS: dict[str, Any] = {
    CONF_INVERTER_MODEL: "bdm-400",
    CONF_LISTEN_PORT: 0,
    CONF_FORWARD_UPSTREAM: False,
    CONF_UPSTREAM_HOST: "www.nepviewer.net",
    CONF_LISTEN_BDNZ: False,
}
USER_INPUT: dict[str, Any] = {
    CONF_INVERTER_MODEL: "bdm-800",
    CONF_LISTEN_PORT: 0.0,  # The number selector submits a float.
    CONF_FORWARD_UPSTREAM: True,
    CONF_UPSTREAM_HOST: "  WWW.NepViewer.net ",
    CONF_LISTEN_BDNZ: False,
}
VALIDATED_BDNZ_PORT = "custom_components.nep_local.config_flow_handler.validators.options.BDNZ_BROADCAST_PORT"
LISTENED_BDNZ_PORT = "custom_components.nep_local.BDNZ_BROADCAST_PORT"


@pytest.fixture
def held_port() -> Iterator[int]:
    """Return a port another program is listening on."""
    with socket.socket() as holder:
        holder.bind(("", 0))
        holder.listen()
        yield holder.getsockname()[1]


def _defaults(result: dict[str, Any]) -> dict[str, Any]:
    return {str(key): key.default() for key in result["data_schema"].schema}


@pytest.fixture
async def home_assistant_port(hass: HomeAssistant, request: pytest.FixtureRequest) -> int:
    """Pretend Home Assistant's web server listens on the parametrized port."""
    # Setting up http, which the integration depends on, writes hass.config.api; override it afterwards.
    assert await async_setup_component(hass, "http", {})
    hass.config.api = ApiConfig("192.168.1.231", "192.168.1.231", request.param, use_ssl=False)
    return request.param


@pytest.mark.parametrize(
    ("home_assistant_port", "suggested"),
    [
        pytest.param(80, 0, id="home-assistant-on-80"),
        pytest.param(8123, 80, id="home-assistant-on-8123"),
    ],
    indirect=["home_assistant_port"],
)
@pytest.mark.usefixtures("home_assistant_port")
async def test_form_suggests_a_listener_only_where_needed(hass: HomeAssistant, suggested: int) -> None:
    """Where Home Assistant already serves port 80 it receives the uploads itself; no listener is needed."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert _defaults(result) == {
        CONF_INVERTER_MODEL: "bdm-400",
        CONF_LISTEN_PORT: suggested,
        CONF_FORWARD_UPSTREAM: False,
        CONF_UPSTREAM_HOST: "www.nepviewer.net",
        CONF_LISTEN_BDNZ: False,
    }


@pytest.mark.usefixtures("mock_relay")
async def test_creates_the_entry_with_normalised_options(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})

    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "NEP Local"
    entry = result["result"]
    assert entry.data == {}
    assert entry.options == {
        CONF_INVERTER_MODEL: "bdm-800",
        CONF_LISTEN_PORT: 0,
        CONF_FORWARD_UPSTREAM: True,
        CONF_UPSTREAM_HOST: "www.nepviewer.net",
        CONF_LISTEN_BDNZ: False,
    }
    assert isinstance(entry.options[CONF_LISTEN_PORT], int)


@pytest.mark.parametrize("home_assistant_port", [8123], indirect=True)
async def test_refuses_home_assistants_own_port(hass: HomeAssistant, home_assistant_port: int) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, CONF_LISTEN_PORT: home_assistant_port}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_LISTEN_PORT: "port_is_home_assistant"}
    assert _defaults(result)[CONF_LISTEN_PORT] == home_assistant_port


@pytest.mark.usefixtures("socket_enabled")
async def test_refuses_a_port_in_use(hass: HomeAssistant, held_port: int) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, CONF_LISTEN_PORT: held_port}
    )

    assert result["errors"] == {CONF_LISTEN_PORT: "port_unavailable"}


@pytest.mark.parametrize(
    "host",
    [
        pytest.param("", id="empty"),
        pytest.param("http://www.nepviewer.net/", id="url"),
        pytest.param("nep viewer", id="space"),
        pytest.param("-nep.example", id="leading-hyphen"),
        pytest.param("a" * 64 + ".example", id="long-label"),
    ],
)
async def test_refuses_an_invalid_cloud_address(hass: HomeAssistant, host: str) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {**USER_INPUT, CONF_UPSTREAM_HOST: host})

    assert result["errors"] == {CONF_UPSTREAM_HOST: "invalid_host"}


@pytest.mark.parametrize("host", ["47.88.12.34", "2001:db8::1", "nepviewer.net."])
@pytest.mark.usefixtures("mock_relay")
async def test_accepts_an_address_or_a_name(hass: HomeAssistant, host: str) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {**USER_INPUT, CONF_UPSTREAM_HOST: host})
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].options[CONF_UPSTREAM_HOST] == host


@pytest.mark.usefixtures("init_integration")
async def test_allows_a_single_entry(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_options_change_reloads_once(init_integration: MockConfigEntry, hass: HomeAssistant) -> None:
    """New options take effect through one reload."""
    with patch(SETUP_ENTRY, wraps=async_setup_entry) as setup_entry:
        result = await hass.config_entries.options.async_init(init_integration.entry_id)
        assert _defaults(result) == DEFAULT_OPTIONS
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {**DEFAULT_OPTIONS, CONF_INVERTER_MODEL: "bdm-800"}
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert init_integration.options[CONF_INVERTER_MODEL] == "bdm-800"
    assert setup_entry.call_count == 1


@pytest.mark.usefixtures("socket_enabled", "mock_relay")
async def test_options_keep_the_listeners_own_port(hass: HomeAssistant) -> None:
    """The listener holds its port while the options are edited; that does not make the port unavailable."""
    with socket.socket() as probe:
        probe.bind(("", 0))
        port = probe.getsockname()[1]
    entry = MockConfigEntry(domain=DOMAIN, title="NEP Local", options={**DEFAULT_OPTIONS, CONF_LISTEN_PORT: port})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**DEFAULT_OPTIONS, CONF_LISTEN_PORT: port, CONF_FORWARD_UPSTREAM: True}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_FORWARD_UPSTREAM] is True
    assert entry.runtime_data.listener is not None


@pytest.mark.usefixtures("socket_enabled")
async def test_options_refuse_a_port_in_use(
    hass: HomeAssistant, init_integration: MockConfigEntry, held_port: int
) -> None:
    result = await hass.config_entries.options.async_init(init_integration.entry_id)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**DEFAULT_OPTIONS, CONF_LISTEN_PORT: held_port}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_LISTEN_PORT: "port_unavailable"}
    assert _defaults(result)[CONF_LISTEN_PORT] == held_port


@pytest.mark.usefixtures("socket_enabled", "mock_relay")
async def test_options_start_a_listener_on_a_free_port(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    with socket.socket() as probe:
        probe.bind(("", 0))
        port = probe.getsockname()[1]

    result = await hass.config_entries.options.async_init(init_integration.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**DEFAULT_OPTIONS, CONF_LISTEN_PORT: port}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert init_integration.runtime_data.listener is not None
    assert init_integration.runtime_data.listener.port == port


@pytest.mark.usefixtures("socket_enabled", "mock_relay")
async def test_options_of_an_entry_waiting_to_retry(hass: HomeAssistant, held_port: int) -> None:
    """An entry whose port is taken can still be given another one; no listener of its own holds a port."""
    entry = MockConfigEntry(domain=DOMAIN, title="NEP Local", options={**DEFAULT_OPTIONS, CONF_LISTEN_PORT: held_port})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    refused = await hass.config_entries.options.async_configure(
        result["flow_id"], {**DEFAULT_OPTIONS, CONF_LISTEN_PORT: held_port}
    )
    accepted = await hass.config_entries.options.async_configure(
        result["flow_id"], {**DEFAULT_OPTIONS, CONF_LISTEN_PORT: 0}
    )
    await hass.async_block_till_done()

    assert refused["errors"] == {CONF_LISTEN_PORT: "port_unavailable"}
    assert accepted["type"] is FlowResultType.CREATE_ENTRY
    assert entry.state is ConfigEntryState.LOADED


@pytest.fixture
def held_udp_port() -> Iterator[int]:
    """Return a UDP port another program holds."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as holder:
        holder.bind(("", 0))
        yield holder.getsockname()[1]


@pytest.mark.usefixtures("socket_enabled")
async def test_refuses_the_bdnz_option_when_its_port_is_taken(hass: HomeAssistant, held_udp_port: int) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    with patch(VALIDATED_BDNZ_PORT, held_udp_port):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**USER_INPUT, CONF_LISTEN_BDNZ: True}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_LISTEN_BDNZ: "bdnz_port_unavailable"}


@pytest.mark.usefixtures("socket_enabled", "mock_relay")
async def test_accepts_the_bdnz_option_when_its_port_is_free(hass: HomeAssistant) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("", 0))
        port = probe.getsockname()[1]
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    with patch(VALIDATED_BDNZ_PORT, port), patch(LISTENED_BDNZ_PORT, port):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**USER_INPUT, CONF_LISTEN_BDNZ: True}
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.options[CONF_LISTEN_BDNZ] is True
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.bdnz_listener is not None
    assert entry.runtime_data.bdnz_listener.port == port
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.usefixtures("socket_enabled", "mock_relay")
async def test_options_keep_the_bdnz_listeners_own_port(hass: HomeAssistant) -> None:
    """The broadcast listener holds UDP 8900 while the options are edited; that does not make it unavailable."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("", 0))
        port = probe.getsockname()[1]
    entry = MockConfigEntry(domain=DOMAIN, title="NEP Local", options={**DEFAULT_OPTIONS, CONF_LISTEN_BDNZ: True})
    entry.add_to_hass(hass)
    with patch(VALIDATED_BDNZ_PORT, port), patch(LISTENED_BDNZ_PORT, port):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {**DEFAULT_OPTIONS, CONF_LISTEN_BDNZ: True, CONF_FORWARD_UPSTREAM: True}
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.usefixtures("socket_enabled", "mock_relay")
async def test_setup_retries_when_the_bdnz_port_is_taken(hass: HomeAssistant, held_udp_port: int) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="NEP Local", options={**DEFAULT_OPTIONS, CONF_LISTEN_BDNZ: True})
    entry.add_to_hass(hass)
    with patch(LISTENED_BDNZ_PORT, held_udp_port):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert entry.reason is not None
    assert f"UDP port {held_udp_port}" in entry.reason
