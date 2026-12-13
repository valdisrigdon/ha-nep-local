"""Tests for the upload listener, driven over real TCP connections the way the inverter sends."""

import asyncio
from collections.abc import AsyncIterator

import pytest

from custom_components.nep_local.api.listener import MAX_UPLOAD_BYTES, ListenerError, UploadListener

# The listener is a real TCP server; sockets stay limited to 127.0.0.1.
pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("socket_enabled")]

BODY = bytes.fromhex("7926004014ffffffffffffffff1c00c3c3c3c3785634120000204e00180000001e003c7210dc05060038ff2e48")


class Recorder:
    """An upload handler that remembers what it was given and answers with a fixed time."""

    def __init__(self) -> None:
        """Start with nothing received."""
        self.uploads: list[tuple[str, bytes]] = []

    def __call__(self, path: str, body: bytes) -> str:
        """
        Record one upload.

        Returns:
            A fixed time-sync string.

        """
        self.uploads.append((path, body))
        return "20261211090427"


@pytest.fixture
def recorder() -> Recorder:
    """Return a fresh recording handler."""
    return Recorder()


@pytest.fixture
async def listener(recorder: Recorder) -> AsyncIterator[UploadListener]:
    """Return a listener running on a free port of 127.0.0.1."""
    server = UploadListener(0, recorder, host="127.0.0.1")
    await server.async_start()
    yield server
    await server.async_stop()


async def send(port: int, request: bytes) -> bytes:
    """
    Send raw request bytes and read the whole response.

    Returns:
        The raw response.

    """
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(request)
    await writer.drain()
    response = await reader.read()
    writer.close()
    await writer.wait_closed()
    return response


def inverter_request(path: str, body: bytes) -> bytes:
    """
    Build the request exactly as the inverter sends it.

    Returns:
        The request bytes.

    """
    return (
        f"POST {path} HTTP/1.1\r\nHost: www.nepviewer.net\r\nConnection: close\r\nContent-Length: {len(body)}\r\n\r\n"
    ).encode() + body


@pytest.mark.parametrize("path", ["/i.php", "/t.php"])
async def test_answers_the_inverter_with_the_handler_reply(
    listener: UploadListener, recorder: Recorder, path: str
) -> None:
    response = await send(listener.port, inverter_request(path, BODY))

    assert response.startswith(b"HTTP/1.1 200 OK\r\n")
    assert response.endswith(b"\r\n\r\n20261211090427")
    assert recorder.uploads == [(path, BODY)]


async def test_refuses_an_oversized_upload(listener: UploadListener, recorder: Recorder) -> None:
    response = await send(listener.port, inverter_request("/i.php", b"\x79" * (MAX_UPLOAD_BYTES + 1)))

    assert response.startswith(b"HTTP/1.1 413 ")
    assert recorder.uploads == []


async def test_refuses_an_oversized_chunked_upload(listener: UploadListener, recorder: Recorder) -> None:
    chunk = b"\x79" * (MAX_UPLOAD_BYTES + 1)
    request = (
        b"POST /t.php HTTP/1.1\r\nHost: x\r\nConnection: close\r\nTransfer-Encoding: chunked\r\n\r\n"
        + f"{len(chunk):x}\r\n".encode()
        + chunk
        + b"\r\n0\r\n\r\n"
    )

    response = await send(listener.port, request)

    assert response.startswith(b"HTTP/1.1 413 ")
    assert recorder.uploads == []


@pytest.mark.parametrize(
    ("request_line", "status"),
    [
        pytest.param(b"GET /i.php HTTP/1.1", b"405", id="get"),
        pytest.param(b"POST /x.php HTTP/1.1", b"404", id="other-path"),
    ],
)
async def test_serves_only_the_upload_paths(
    listener: UploadListener, recorder: Recorder, request_line: bytes, status: bytes
) -> None:
    response = await send(listener.port, request_line + b"\r\nHost: x\r\nConnection: close\r\n\r\n")

    assert response.split(b" ")[1] == status
    assert recorder.uploads == []


async def test_reports_a_port_in_use(listener: UploadListener, recorder: Recorder) -> None:
    second = UploadListener(listener.port, recorder, host="127.0.0.1")

    with pytest.raises(ListenerError, match=f"cannot listen on port {listener.port}"):
        await second.async_start()
    assert second.port == listener.port


async def test_stops_and_releases_the_port(recorder: Recorder) -> None:
    server = UploadListener(0, recorder, host="127.0.0.1")
    await server.async_start()
    port = server.port
    await server.async_stop()
    await server.async_stop()

    with pytest.raises(OSError, match="Connect call failed|refused"):
        await asyncio.open_connection("127.0.0.1", port)

    again = UploadListener(port, recorder, host="127.0.0.1")
    await again.async_start()
    await again.async_stop()


def test_port_before_start_is_the_requested_one(recorder: Recorder) -> None:
    assert UploadListener(8080, recorder).port == 8080
