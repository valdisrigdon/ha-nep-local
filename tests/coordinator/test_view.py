"""Tests for the upload endpoints on Home Assistant's own web server."""

from http import HTTPStatus
import logging

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.nep_local.api.listener import MAX_UPLOAD_BYTES
from custom_components.nep_local.const import DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component


@pytest.fixture
async def time_zone(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Set Home Assistant to New York at 14:04:27 UTC on 2026-12-11, which is 09:04:27 local time."""
    await hass.config.async_set_time_zone("America/New_York")
    freezer.move_to("2026-12-11T14:04:27+00:00")


@pytest.mark.usefixtures("time_zone", "init_integration")
@pytest.mark.parametrize(("path", "upload"), [("/i.php", "bdm400"), ("/t.php", "bdm1200lv")])
async def test_answers_with_the_local_time(
    hass_client_no_auth: ClientSessionGenerator, uploads: dict[str, bytes], path: str, upload: str
) -> None:
    """The inverter sets its clock from the reply, so it is Home Assistant's local time, not UTC."""
    client = await hass_client_no_auth()

    response = await client.post(path, data=uploads[upload])

    assert response.status == HTTPStatus.OK
    assert await response.text() == "20261211090427"


@pytest.mark.usefixtures("time_zone", "init_integration")
async def test_answers_an_upload_that_does_not_decode(
    hass_client_no_auth: ClientSessionGenerator, caplog: pytest.LogCaptureFixture
) -> None:
    """The upload still arrived, and the reply is what keeps the inverter's clock set."""
    client = await hass_client_no_auth()

    with caplog.at_level(logging.WARNING):
        response = await client.post("/t.php", data=b"\x79not an upload")

    assert response.status == HTTPStatus.OK
    assert await response.text() == "20261211090427"
    assert "Ignoring an upload to /t.php that does not decode: payload too short" in caplog.text


@pytest.mark.usefixtures("init_integration")
async def test_refuses_an_oversized_upload(hass_client_no_auth: ClientSessionGenerator) -> None:
    client = await hass_client_no_auth()

    response = await client.post("/i.php", data=b"\x79" * (MAX_UPLOAD_BYTES + 1))

    assert response.status == HTTPStatus.REQUEST_ENTITY_TOO_LARGE


@pytest.mark.usefixtures("init_integration")
async def test_needs_no_authentication_but_only_takes_posts(hass_client_no_auth: ClientSessionGenerator) -> None:
    client = await hass_client_no_auth()

    response = await client.get("/i.php")

    assert response.status == HTTPStatus.METHOD_NOT_ALLOWED


async def test_unavailable_without_a_loaded_entry(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator, uploads: dict[str, bytes]
) -> None:
    """The view outlives an unloaded entry; until one is loaded again the inverter is told to retry."""
    assert await async_setup_component(hass, DOMAIN, {})
    client = await hass_client_no_auth()

    response = await client.post("/i.php", data=uploads["bdm400"])

    assert response.status == HTTPStatus.SERVICE_UNAVAILABLE


async def test_unavailable_after_unload(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    init_integration: MockConfigEntry,
    uploads: dict[str, bytes],
) -> None:
    assert await hass.config_entries.async_unload(init_integration.entry_id)
    client = await hass_client_no_auth()

    response = await client.post("/i.php", data=uploads["bdm400"])

    assert response.status == HTTPStatus.SERVICE_UNAVAILABLE
