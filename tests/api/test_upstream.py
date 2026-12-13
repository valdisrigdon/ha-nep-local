"""Tests for the relay to the NEP cloud, against a local TCP server standing in for it."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
import contextlib
import socket
from unittest.mock import patch

import pytest

from custom_components.nep_local.api import upstream
from custom_components.nep_local.api.upstream import (
    RelayResult,
    UpstreamLoopError,
    UpstreamRelay,
    UpstreamUnreachableError,
    build_request,
    parse_status,
    response_body,
)

# The stand-in cloud is a real TCP server; sockets stay limited to 127.0.0.1.
pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("socket_enabled")]

BODY = bytes.fromhex("7926004014ffffffffffffffff1c00c3c3c3c3785634120000204e00180000001e003c7210dc05060038ff2e48")
CLOUD_REPLY = b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 14\r\n\r\n20261211090427"

type Responder = Callable[[asyncio.StreamReader, asyncio.StreamWriter], Awaitable[None]]


class FakeCloud:
    """A TCP server on 127.0.0.1 that records what it receives and answers with a fixed reply."""

    def __init__(self) -> None:
        """Start without a server; `serve` starts one."""
        self.received: list[bytes] = []
        self.port = 0

    async def answer(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Read the whole request, then reply like the cloud and close."""
        head = await reader.readuntil(b"\r\n\r\n")
        length = next(
            int(line.split(b":", 1)[1]) for line in head.split(b"\r\n") if line.lower().startswith(b"content-length")
        )
        self.received.append(head + await reader.readexactly(length))
        writer.write(CLOUD_REPLY)
        await writer.drain()
        writer.close()

    @contextlib.asynccontextmanager
    async def serve(self, responder: Responder | None = None) -> AsyncIterator[FakeCloud]:
        """Listen on a free port for the duration of the context."""
        server = await asyncio.start_server(responder or self.answer, "127.0.0.1", 0)
        self.port = server.sockets[0].getsockname()[1]
        async with server:
            yield self


@pytest.fixture
async def cloud() -> AsyncIterator[FakeCloud]:
    """Return a running stand-in for the cloud."""
    async with FakeCloud().serve() as fake:
        yield fake


async def test_relays_the_exact_minimal_request(cloud: FakeCloud) -> None:
    result = await UpstreamRelay("127.0.0.1", cloud.port).async_relay("/i.php", BODY)

    assert cloud.received == [
        b"POST /i.php HTTP/1.1\r\nHost: www.nepviewer.net\r\nConnection: close\r\nContent-Length: 45\r\n\r\n" + BODY
    ]
    assert result == RelayResult(address="127.0.0.1", status=200, body=b"20261211090427")


async def test_relays_tphp_to_its_own_path(cloud: FakeCloud) -> None:
    await UpstreamRelay("127.0.0.1", cloud.port).async_relay("/t.php", b"\x79" * 69)

    assert cloud.received[0].startswith(b"POST /t.php HTTP/1.1\r\n")
    assert cloud.received[0].endswith(b"\r\nContent-Length: 69\r\n\r\n" + b"\x79" * 69)


async def test_reports_a_reply_without_a_status_line() -> None:
    async def mumble(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read(1024)
        writer.write(b"garbage")
        writer.close()

    async with FakeCloud().serve(mumble) as fake:
        result = await UpstreamRelay("127.0.0.1", fake.port).async_relay("/i.php", BODY)

    assert result.status is None
    assert result.body == b""


async def test_reports_a_closed_connection_as_an_empty_reply() -> None:
    async def hang_up(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read(1024)
        writer.close()

    async with FakeCloud().serve(hang_up) as fake:
        result = await UpstreamRelay("127.0.0.1", fake.port).async_relay("/i.php", BODY)

    assert result == RelayResult(address="127.0.0.1", status=None, body=b"")


async def test_times_out_when_the_cloud_never_answers() -> None:
    release = asyncio.Event()

    async def stall(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await release.wait()
        writer.close()

    async with FakeCloud().serve(stall) as fake:
        with patch.object(upstream, "READ_TIMEOUT", 0.05), pytest.raises(UpstreamUnreachableError, match="no answer"):
            await UpstreamRelay("127.0.0.1", fake.port).async_relay("/i.php", BODY)
        release.set()


async def test_refused_connection_is_unreachable() -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        closed_port = probe.getsockname()[1]

    with pytest.raises(UpstreamUnreachableError, match="cannot connect"):
        await UpstreamRelay("127.0.0.1", closed_port).async_relay("/i.php", BODY)


async def test_connect_timeout_is_unreachable() -> None:
    async def never_connects(*_args: object, **_kwargs: object) -> None:
        await asyncio.sleep(10)

    with (
        patch.object(upstream, "CONNECT_TIMEOUT", 0.05),
        patch.object(upstream.asyncio, "open_connection", never_connects),
        pytest.raises(UpstreamUnreachableError, match="cannot connect"),
    ):
        await UpstreamRelay("127.0.0.1", 80).async_relay("/i.php", BODY)


async def test_refuses_a_name_that_resolves_back_into_the_network() -> None:
    """localhost stands in for a DNS spoof that points the cloud's name at Home Assistant itself."""
    with pytest.raises(UpstreamLoopError) as caught:
        await UpstreamRelay("localhost", 80).async_relay("/i.php", BODY)

    assert caught.value.host == "localhost"
    assert caught.value.address in {"127.0.0.1", "::1"}


@pytest.mark.parametrize(
    ("addresses", "expected"),
    [
        pytest.param(["192.168.1.231"], UpstreamLoopError, id="private"),
        pytest.param(["47.88.12.34", "10.0.0.5"], UpstreamLoopError, id="any-private"),
        pytest.param(["fe80::1%eth0"], UpstreamLoopError, id="link-local-with-scope"),
        pytest.param([], UpstreamUnreachableError, id="no-address"),
    ],
)
async def test_resolution_guard(addresses: list[str], expected: type[Exception]) -> None:
    infos = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 80)) for address in addresses]

    async def resolve(*_args: object, **_kwargs: object) -> list[tuple[object, ...]]:
        return infos

    with patch.object(asyncio.get_running_loop(), "getaddrinfo", resolve), pytest.raises(expected):
        await UpstreamRelay().async_relay("/i.php", BODY)


async def test_connects_to_the_first_public_address(cloud: FakeCloud) -> None:
    """The cloud's real addresses are public; the relay connects to the first one."""
    infos = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("47.88.12.34", 80))]

    async def resolve(*_args: object, **_kwargs: object) -> list[tuple[object, ...]]:
        return infos

    real_open_connection = asyncio.open_connection
    targets: list[str] = []

    async def open_connection(host: str, port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        targets.append(host)
        return await real_open_connection("127.0.0.1", cloud.port)

    with (
        patch.object(asyncio.get_running_loop(), "getaddrinfo", resolve),
        patch.object(upstream.asyncio, "open_connection", open_connection),
    ):
        result = await UpstreamRelay().async_relay("/i.php", BODY)

    assert targets == ["47.88.12.34"]
    assert result.address == "47.88.12.34"
    assert result.status == 200


async def test_unresolvable_name_is_unreachable() -> None:
    async def fail(*_args: object, **_kwargs: object) -> None:
        raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")

    with (
        patch.object(asyncio.get_running_loop(), "getaddrinfo", fail),
        pytest.raises(UpstreamUnreachableError, match="cannot resolve"),
    ):
        await UpstreamRelay().async_relay("/i.php", BODY)


def test_build_request_uses_the_given_host() -> None:
    assert build_request("/t.php", b"ab", host="example.test") == (
        b"POST /t.php HTTP/1.1\r\nHost: example.test\r\nConnection: close\r\nContent-Length: 2\r\n\r\nab"
    )


@pytest.mark.parametrize(
    ("response", "status"),
    [
        (CLOUD_REPLY, 200),
        (b"HTTP/1.0 503 Service Unavailable\r\n\r\n", 503),
        (b"HTTP/1.1\r\n\r\n", None),
        (b"SSH-2.0-OpenSSH_9.6\r\n", None),
        (b"HTTP/1.1 OK 200\r\n", None),
        (b"", None),
    ],
)
def test_parse_status(response: bytes, status: int | None) -> None:
    assert parse_status(response) == status


def test_response_body() -> None:
    assert response_body(CLOUD_REPLY) == b"20261211090427"
    assert response_body(b"HTTP/1.1 200 OK\r\n") == b""
