"""
A small HTTP server for the uploads, for installations where Home Assistant does not serve port 80.

The inverter always posts to port 80. Where Home Assistant's own web server answers there — the default for a new
Home Assistant OS installation since 2026.8 — the uploads reach it directly and this server is not needed. Elsewhere,
it listens on its own port, which the user points the inverter's traffic at.
"""

from collections.abc import Callable

from aiohttp import web

UPLOAD_PATHS = ("/i.php", "/t.php")
MAX_UPLOAD_BYTES = 1024

type UploadHandler = Callable[[str, bytes], str]
"""Takes the path and the raw body of one upload and returns the body of the reply."""


class ListenerError(Exception):
    """The listener could not start, usually because another program holds the port."""


async def async_read_upload(request: web.Request) -> bytes:
    """
    Read an upload's body, refusing anything larger than an inverter ever sends.

    Args:
        request: The incoming request.

    Returns:
        The raw body.

    Raises:
        web.HTTPRequestEntityTooLarge: If the body is larger than MAX_UPLOAD_BYTES.

    """
    if request.content_length is not None and request.content_length > MAX_UPLOAD_BYTES:
        raise web.HTTPRequestEntityTooLarge(max_size=MAX_UPLOAD_BYTES, actual_size=request.content_length)
    body = await request.content.read(MAX_UPLOAD_BYTES + 1)
    if len(body) > MAX_UPLOAD_BYTES:
        raise web.HTTPRequestEntityTooLarge(max_size=MAX_UPLOAD_BYTES, actual_size=len(body))
    return body


class UploadListener:
    """Serve POST /i.php and /t.php on a port of its own and pass each upload to a handler."""

    def __init__(self, port: int, handler: UploadHandler, host: str | None = None) -> None:
        """
        Prepare the server without opening the port.

        Args:
            port: The TCP port to listen on; 0 picks a free one, which tests use.
            handler: Called with each upload's path and body; its return value is the reply.
            host: The address to listen on; None listens on every interface.

        """
        self._requested_port = port
        self._handler = handler
        self._host = host
        self._runner: web.AppRunner | None = None

    @property
    def port(self) -> int:
        """
        Return the port the server listens on.

        Returns:
            The bound port while running, otherwise the requested one.

        """
        if self._runner is not None:
            for address in self._runner.addresses:
                return int(address[1])
        return self._requested_port

    async def async_start(self) -> None:
        """
        Open the port and start serving.

        Raises:
            ListenerError: If the port cannot be opened.

        """
        app = web.Application(client_max_size=MAX_UPLOAD_BYTES)
        app.add_routes([web.post(path, self._async_handle) for path in UPLOAD_PATHS])
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        try:
            await web.TCPSite(runner, self._host, self._requested_port).start()
        except OSError as err:
            await runner.cleanup()
            raise ListenerError(f"cannot listen on port {self._requested_port}: {err.strerror or err}") from err
        self._runner = runner

    async def async_stop(self) -> None:
        """Stop serving and close the port; does nothing when not running."""
        if self._runner is not None:
            runner, self._runner = self._runner, None
            await runner.cleanup()

    async def _async_handle(self, request: web.Request) -> web.Response:
        """
        Pass one upload to the handler.

        Returns:
            The handler's reply as a 200 response.

        """
        body = await async_read_upload(request)
        return web.Response(text=self._handler(request.path, body))


__all__ = [
    "MAX_UPLOAD_BYTES",
    "UPLOAD_PATHS",
    "ListenerError",
    "UploadHandler",
    "UploadListener",
    "async_read_upload",
]
