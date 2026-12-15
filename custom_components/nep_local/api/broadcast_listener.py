"""
A UDP listener for the BDNZ-WIFI export limiter's broadcast.

The limiter sends to the local network's broadcast address on port 8900, so anything on the same network segment
that holds that port receives it; nothing needs to be redirected. Broadcasts do not cross into another VLAN, so Home
Assistant must be on the limiter's network.
"""

import asyncio
from collections.abc import Callable

from .bdnz import BDNZ_BROADCAST_PORT
from .listener import ListenerError

type DatagramHandler = Callable[[bytes], None]
"""Takes the payload of one datagram."""


class _Protocol(asyncio.DatagramProtocol):
    """Pass every datagram's payload on; the sender's address is not needed."""

    def __init__(self, handler: DatagramHandler) -> None:
        self._handler = handler
        self.closed: asyncio.Future[None] = asyncio.get_running_loop().create_future()

    def connection_lost(self, exc: Exception | None) -> None:
        """Note that the socket is closed, so the port can be taken again."""
        if not self.closed.done():
            self.closed.set_result(None)

    def datagram_received(self, data: bytes, addr: tuple[str | int, ...]) -> None:
        """Hand the payload to the handler."""
        self._handler(data)


class BroadcastListener:
    """Receive the datagrams sent to a UDP port and pass each payload to a handler."""

    def __init__(self, handler: DatagramHandler, port: int = BDNZ_BROADCAST_PORT, host: str = "0.0.0.0") -> None:
        """
        Prepare the listener without opening the port.

        Args:
            handler: Called with the payload of each datagram, in the event loop.
            port: The UDP port; 0 picks a free one, which tests use.
            host: The address to bind; every interface by default, which is what receives broadcasts.

        """
        self._handler = handler
        self._requested_port = port
        self._host = host
        self._transport: asyncio.DatagramTransport | None = None
        self._protocol: _Protocol | None = None

    @property
    def port(self) -> int:
        """
        Return the port the listener holds.

        Returns:
            The bound port while running, otherwise the requested one.

        """
        if self._transport is not None:
            return int(self._transport.get_extra_info("sockname")[1])
        return self._requested_port

    async def async_start(self) -> None:
        """
        Open the port.

        Raises:
            ListenerError: If the port cannot be opened, usually because another program holds it.

        """
        loop = asyncio.get_running_loop()
        try:
            transport, protocol = await loop.create_datagram_endpoint(
                lambda: _Protocol(self._handler), local_addr=(self._host, self._requested_port)
            )
        except OSError as err:
            raise ListenerError(f"cannot listen on UDP port {self._requested_port}: {err.strerror or err}") from err
        self._transport = transport
        self._protocol = protocol

    async def async_stop(self) -> None:
        """
        Close the port and wait until it is released; does nothing when not running.

        The socket closes on the event loop's next pass, not inside `close()`; waiting for it lets a reload of the
        config entry take the same port again at once.
        """
        if self._transport is not None and self._protocol is not None:
            transport, self._transport = self._transport, None
            protocol, self._protocol = self._protocol, None
            transport.close()
            await protocol.closed


__all__ = ["BroadcastListener", "DatagramHandler"]
