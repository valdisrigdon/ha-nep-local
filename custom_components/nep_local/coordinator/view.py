"""
The upload endpoints on Home Assistant's own web server.

The inverter posts to port 80 of whatever `www.nepviewer.net` resolves to. Where Home Assistant's web server
answers on port 80 — the default for a new Home Assistant OS installation since 2026.8 — pointing that name at Home
Assistant is the whole setup, and the uploads arrive here.

The view is registered once, when the integration loads, and cannot be removed again; it hands each upload to the
loaded config entry, and answers 503 while there is none, which the inverter simply retries.
"""

from http import HTTPStatus

from aiohttp import web

from custom_components.nep_local.api import async_read_upload
from custom_components.nep_local.const import DOMAIN
from homeassistant.components.http import KEY_HASS, HomeAssistantView


class NepLocalUploadView(HomeAssistantView):
    """Receive POST /i.php and /t.php without authentication: the inverter cannot sign in."""

    url = "/i.php"
    extra_urls = ["/t.php"]
    name = f"api:{DOMAIN}:upload"
    requires_auth = False

    async def post(self, request: web.Request) -> web.Response:
        """
        Pass one upload to the loaded config entry.

        Returns:
            The time-sync reply, or 503 when the integration has no loaded entry.

        """
        hass = request.app[KEY_HASS]
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            return web.Response(status=HTTPStatus.SERVICE_UNAVAILABLE)
        body = await async_read_upload(request)
        return web.Response(text=entries[0].runtime_data.coordinator.async_handle_upload(request.path, body))


__all__ = ["NepLocalUploadView"]
