"""
Relay of inverter uploads to the NEP cloud, so the NEP app keeps working beside the local data.

The cloud is particular about the request it accepts: the inverter's own request carries `Host`,
`Connection: close` and `Content-Length` and nothing else, and a request from an ordinary HTTP client, with its
extra headers, is reset by the server without an answer (seen in a packet capture of /t.php). So the relay writes
that exact minimal request over a plain TCP connection instead of using an HTTP client.

Whoever spoofs `www.nepviewer.net` for the inverter can also have spoofed it for Home Assistant. The relay would then
send each upload back to Home Assistant, which would relay it again, and so on. A name that resolves to an address
that is not public is therefore refused as a loop; an address given as a literal IP is the user's explicit choice
and is used as it is.
"""

import asyncio
import contextlib
from dataclasses import dataclass
import ipaddress
import socket

UPSTREAM_HOST = "www.nepviewer.net"
UPSTREAM_PORT = 80
CONNECT_TIMEOUT = 5.0
READ_TIMEOUT = 5.0
MAX_RESPONSE_BYTES = 4096


class UpstreamError(Exception):
    """The upload could not be delivered to the cloud."""


class UpstreamUnreachableError(UpstreamError):
    """The cloud did not answer: the name did not resolve, the connection failed or timed out."""


class UpstreamLoopError(UpstreamError):
    """The cloud's name resolves to an address that is not public, which would send the upload back to us."""

    def __init__(self, host: str, address: str) -> None:
        """Keep the name and the address it resolved to for the message."""
        super().__init__(f"{host} resolves to {address}, which is not a public address")
        self.host = host
        self.address = address


@dataclass(frozen=True, slots=True)
class RelayResult:
    """What the cloud answered to one relayed upload."""

    address: str
    status: int | None
    body: bytes


def build_request(path: str, body: bytes, host: str = UPSTREAM_HOST) -> bytes:
    """
    Build the request exactly as the inverter sends it.

    Args:
        path: The upload path, `/i.php` or `/t.php`.
        body: The raw upload.
        host: The value of the `Host` header; the cloud's own name even when the connection goes to a pinned IP.

    Returns:
        The request head and body as bytes.

    """
    head = f"POST {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\nContent-Length: {len(body)}\r\n\r\n"
    return head.encode("ascii") + body


def parse_status(response: bytes) -> int | None:
    """
    Read the status code from the first line of an HTTP response.

    Returns:
        The status code, or None when the response does not start with a valid status line.

    """
    status_line = response.split(b"\r\n", 1)[0].split(b" ")
    if len(status_line) < 2 or not status_line[0].startswith(b"HTTP/") or not status_line[1].isdigit():
        return None
    return int(status_line[1])


def response_body(response: bytes) -> bytes:
    """
    Return the body of an HTTP response.

    Returns:
        Everything after the blank line that ends the head, or nothing when there is no such line.

    """
    _, separator, body = response.partition(b"\r\n\r\n")
    return body if separator else b""


class UpstreamRelay:
    """Deliver raw uploads to the NEP cloud, one TCP connection per upload."""

    def __init__(self, host: str = UPSTREAM_HOST, port: int = UPSTREAM_PORT) -> None:
        """
        Set the destination.

        Args:
            host: The cloud's name, or a literal IP to pin it when Home Assistant cannot resolve the real one.
            port: The TCP port; the cloud only listens on 80.

        """
        self.host = host
        self.port = port

    async def async_relay(self, path: str, body: bytes) -> RelayResult:
        """
        Send one upload to the cloud and read its answer.

        Args:
            path: The path the inverter posted to.
            body: The raw upload, sent unchanged.

        Returns:
            The address used, and the status and body of the cloud's answer.

        Raises:
            UpstreamLoopError: If the cloud's name resolves to an address that is not public.
            UpstreamUnreachableError: If the name does not resolve, or the connection fails or times out.

        """
        address = await self._async_resolve()
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT):
                reader, writer = await asyncio.open_connection(address, self.port)
        except (OSError, TimeoutError) as err:
            raise UpstreamUnreachableError(f"cannot connect to {address}:{self.port}: {err!r}") from err

        try:
            writer.write(build_request(path, body))
            await writer.drain()
            async with asyncio.timeout(READ_TIMEOUT):
                response = await reader.read(MAX_RESPONSE_BYTES)
        except (OSError, TimeoutError) as err:
            raise UpstreamUnreachableError(f"no answer from {address}:{self.port}: {err!r}") from err
        finally:
            writer.close()
            # The cloud closes its side after answering (`Connection: close`); a reset on ours changes nothing.
            with contextlib.suppress(OSError):
                await writer.wait_closed()

        return RelayResult(address=address, status=parse_status(response), body=response_body(response))

    async def _async_resolve(self) -> str:
        """
        Resolve the destination, refusing a name that points back into the local network.

        Returns:
            The address to connect to.

        Raises:
            UpstreamLoopError: If the name resolves to an address that is not public.
            UpstreamUnreachableError: If the name does not resolve.

        """
        try:
            ipaddress.ip_address(self.host)
        except ValueError:
            pass
        else:
            return self.host

        try:
            infos = await asyncio.get_running_loop().getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        except OSError as err:
            raise UpstreamUnreachableError(f"cannot resolve {self.host}: {err!r}") from err

        addresses = [str(info[4][0]) for info in infos]
        for address in addresses:
            # A link-local IPv6 address carries its interface as a "%eth0" suffix, which ip_address rejects.
            if not ipaddress.ip_address(address.split("%", 1)[0]).is_global:
                raise UpstreamLoopError(self.host, address)
        if not addresses:
            raise UpstreamUnreachableError(f"{self.host} resolves to no address")
        return addresses[0]


__all__ = [
    "UPSTREAM_HOST",
    "RelayResult",
    "UpstreamError",
    "UpstreamLoopError",
    "UpstreamRelay",
    "UpstreamUnreachableError",
    "build_request",
    "parse_status",
    "response_body",
]
