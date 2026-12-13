"""Config flow for nep_local: one entry receives the uploads of every inverter."""

from typing import Any

from custom_components.nep_local.api import UPSTREAM_HOST
from custom_components.nep_local.const import DOMAIN
from homeassistant import config_entries

from .options_flow import NepLocalOptionsFlow
from .schemas import get_options_schema
from .validators import suggested_listen_port, validate_options

TITLE = "NEP Local"


class NepLocalConfigFlowHandler(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up the single entry; the manifest's single_config_entry refuses a second one."""

    VERSION = 1

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> NepLocalOptionsFlow:
        """
        Return the options flow for this handler.

        Returns:
            The options flow instance.

        """
        return NepLocalOptionsFlow()

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """
        Ask which model uploads to /i.php, where to listen, and whether to relay to the cloud.

        The answers are stored as options, so the options flow edits the same values later.

        Returns:
            The form, or the created config entry.

        """
        errors: dict[str, str] = {}

        if user_input is not None:
            options, errors = await validate_options(self.hass, user_input, own_port=None)
            if not errors:
                return self.async_create_entry(title=TITLE, data={}, options=options)

        return self.async_show_form(
            step_id="user",
            data_schema=get_options_schema(user_input or {}, listen_port=suggested_listen_port(self.hass)),
            errors=errors,
            description_placeholders={"cloud_host": UPSTREAM_HOST},
        )


__all__ = ["NepLocalConfigFlowHandler"]
