"""Tests for the BDNZ-WIFI broadcast listener, driven over real UDP the way the limiter sends."""

import asyncio
import socket

import pytest

from custom_components.nep_local.api.broadcast_listener import BroadcastListener
from custom_components.nep_local.api.listener import ListenerError

# The listener is a real UDP socket; traffic stays on 127.0.0.1.
pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("socket_enabled")]

FRAME = bytes.fromhex("7917004015000000aaaaaaaa00001600aaaaaaaacefaedfe40067d5fa717")


async def send(port: int, payload: bytes) -> None:
    """Send one datagram to the listener and give the event loop a moment to deliver it."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        sender.sendto(payload, ("127.0.0.1", port))
    for _ in range(50):
        await asyncio.sleep(0.01)


async def test_passes_each_datagram_on() -> None:
    received: list[bytes] = []
    listener = BroadcastListener(received.append, port=0, host="127.0.0.1")
    await listener.async_start()
    try:
        await send(listener.port, FRAME)
        await send(listener.port, b"noise")
    finally:
        await listener.async_stop()

    assert received == [FRAME, b"noise"]


async def test_reports_the_requested_port_until_started() -> None:
    listener = BroadcastListener(lambda _payload: None, port=8900)

    assert listener.port == 8900


async def test_a_held_port_raises_listener_error() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as holder:
        holder.bind(("127.0.0.1", 0))
        port = holder.getsockname()[1]
        listener = BroadcastListener(lambda _payload: None, port=port, host="127.0.0.1")

        with pytest.raises(ListenerError, match=f"cannot listen on UDP port {port}"):
            await listener.async_start()


async def test_the_port_can_be_taken_again_right_after_stopping() -> None:
    """A config entry reload stops the listener and starts a new one on the same port at once."""
    first = BroadcastListener(lambda _payload: None, port=0, host="127.0.0.1")
    await first.async_start()
    port = first.port
    await first.async_stop()

    second = BroadcastListener(lambda _payload: None, port=port, host="127.0.0.1")
    await second.async_start()
    await second.async_stop()


async def test_stop_is_idempotent() -> None:
    listener = BroadcastListener(lambda _payload: None, port=0, host="127.0.0.1")
    await listener.async_stop()
    await listener.async_start()
    await listener.async_stop()
    await listener.async_stop()
