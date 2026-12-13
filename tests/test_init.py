"""Tests for setting up and unloading the config entry, with and without the listener."""

import asyncio
import socket

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.nep_local.const import CONF_LISTEN_PORT, DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant


def _with_listener(config_entry: MockConfigEntry, port: int) -> MockConfigEntry:
    return MockConfigEntry(domain=DOMAIN, title="NEP Local", options={**config_entry.options, CONF_LISTEN_PORT: port})


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


async def _post(port: int, path: str, body: bytes) -> bytes:
    """
    Post an upload the way the inverter does and read the whole response.

    Returns:
        The raw response.

    """
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(
        f"POST {path} HTTP/1.1\r\nHost: www.nepviewer.net\r\nConnection: close\r\nContent-Length: {len(body)}\r\n\r\n".encode()
        + body
    )
    await writer.drain()
    response = await reader.read()
    writer.close()
    await writer.wait_closed()
    return response


async def test_setup_and_unload(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Without a listener the entry loads and unloads cleanly."""
    assert init_integration.state is ConfigEntryState.LOADED

    assert await hass.config_entries.async_unload(init_integration.entry_id)
    await hass.async_block_till_done()

    assert init_integration.state is ConfigEntryState.NOT_LOADED


@pytest.mark.usefixtures("socket_enabled", "mock_relay")
async def test_listener_receives_uploads_until_unload(
    hass: HomeAssistant, config_entry: MockConfigEntry, uploads: dict[str, bytes]
) -> None:
    """A configured listener answers the inverter, and its port is closed again on unload."""
    port = _free_port()
    entry = _with_listener(config_entry, port)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    response = await _post(port, "/i.php", uploads["bdm400"])

    assert entry.state is ConfigEntryState.LOADED
    assert response.startswith(b"HTTP/1.1 200 OK\r\n")
    assert response.split(b"\r\n\r\n", 1)[1].isdigit()

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    with pytest.raises(OSError, match="Connect call failed|refused"):
        await _post(port, "/i.php", uploads["bdm400"])


@pytest.mark.usefixtures("socket_enabled", "mock_relay")
async def test_taken_port_retries_setup(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """A port another program holds leaves the entry waiting to retry, not failed for good."""
    with socket.socket() as holder:
        holder.bind(("", 0))
        holder.listen()
        port = holder.getsockname()[1]
        entry = _with_listener(config_entry, port)
        entry.add_to_hass(hass)
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert f"port {port}" in (entry.reason or "")
