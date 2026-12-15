"""Validation and normalisation of the setup and options forms."""

from collections.abc import Mapping
import ipaddress
import re
import socket
from typing import TYPE_CHECKING, Any

from custom_components.nep_local.api import BDNZ_BROADCAST_PORT
from custom_components.nep_local.const import CONF_LISTEN_BDNZ, CONF_LISTEN_PORT, CONF_UPSTREAM_HOST, INVERTER_PORT

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOSTNAME = re.compile(rf"^{_LABEL}(?:\.{_LABEL})*\.?$")


def home_assistant_port(hass: HomeAssistant) -> int | None:
    """
    Return the port Home Assistant's own web server listens on.

    Returns:
        The port, or None when the web server is not set up.

    """
    return hass.config.api.port if hass.config.api is not None else None


def suggested_listen_port(hass: HomeAssistant) -> int:
    """
    Suggest the listener port for a new setup.

    Returns:
        0 (no listener) where Home Assistant's web server already answers on the inverter's port 80, which then
        receives the uploads itself; otherwise 80.

    """
    return 0 if home_assistant_port(hass) == INVERTER_PORT else INVERTER_PORT


def is_valid_host(host: str) -> bool:
    """
    Tell whether a string is an IP address or a well-formed host name.

    Returns:
        True for a literal IPv4 or IPv6 address, or a name of letters, digits, hyphens and dots.

    """
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return len(host) <= 253 and _HOSTNAME.match(host) is not None
    return True


def port_is_free(port: int) -> bool:
    """
    Tell whether a TCP port can be listened on, by binding it briefly. Blocking; run it in the executor.

    Returns:
        True when the bind succeeds.

    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            # The listener sets SO_REUSEADDR too, so a port it closed a moment ago still counts as free.
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("", port))
    except OSError:
        return False
    return True


def udp_port_is_free(port: int) -> bool:
    """
    Tell whether a UDP port can be bound, by binding it briefly. Blocking; run it in the executor.

    Returns:
        True when the bind succeeds.

    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.bind(("", port))
    except OSError:
        return False
    return True


async def validate_options(
    hass: HomeAssistant,
    user_input: Mapping[str, Any],
    *,
    own_port: int | None,
    own_bdnz: bool = False,
) -> tuple[dict[str, Any], dict[str, str]]:
    """
    Normalise the submitted form and check that it can work.

    Args:
        hass: The Home Assistant instance.
        user_input: The submitted form.
        own_port: The port this integration's listener holds right now, which counts as free; None without one.
        own_bdnz: Whether this integration holds the BDNZ-WIFI broadcast port right now, which then counts as free.

    Returns:
        The options to store, with the port as an integer and the host trimmed and lowercased, and the form errors
        keyed by field, empty when there are none.

    """
    options = dict(user_input)
    port = options[CONF_LISTEN_PORT] = int(options[CONF_LISTEN_PORT])
    host = options[CONF_UPSTREAM_HOST] = str(options[CONF_UPSTREAM_HOST]).strip().lower()

    errors: dict[str, str] = {}
    if port and port == home_assistant_port(hass):
        errors[CONF_LISTEN_PORT] = "port_is_home_assistant"
    elif port and port != own_port and not await hass.async_add_executor_job(port_is_free, port):
        errors[CONF_LISTEN_PORT] = "port_unavailable"
    if not is_valid_host(host):
        errors[CONF_UPSTREAM_HOST] = "invalid_host"
    if (
        options.get(CONF_LISTEN_BDNZ)
        and not own_bdnz
        and not await hass.async_add_executor_job(udp_port_is_free, BDNZ_BROADCAST_PORT)
    ):
        errors[CONF_LISTEN_BDNZ] = "bdnz_port_unavailable"
    return options, errors


__all__ = [
    "home_assistant_port",
    "is_valid_host",
    "port_is_free",
    "suggested_listen_port",
    "udp_port_is_free",
    "validate_options",
]
