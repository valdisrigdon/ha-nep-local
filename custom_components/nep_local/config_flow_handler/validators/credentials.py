"""Credential validation for the config flow."""

from typing import TYPE_CHECKING

from custom_components.nep_local.api import NepLocalApiClient
from homeassistant.helpers.aiohttp_client import async_get_clientsession

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def validate_credentials(hass: HomeAssistant, username: str, password: str) -> None:
    """
    Test the credentials against the API.

    Args:
        hass: The Home Assistant instance.
        username: The username to validate.
        password: The password to validate.

    Raises:
        NepLocalApiClientAuthenticationError: If the credentials are rejected.
        NepLocalApiClientCommunicationError: If the API cannot be reached.
        NepLocalApiClientError: For any other API failure.

    """
    client = NepLocalApiClient(
        username=username,
        password=password,
        session=async_get_clientsession(hass),
    )
    await client.async_get_data()


__all__ = ["validate_credentials"]
