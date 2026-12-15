"""Options flow for nep_local: change the setup answers; the entry reloads with them."""

from typing import Any

from custom_components.nep_local.api import UPSTREAM_HOST
from homeassistant import config_entries

from .schemas import get_options_schema
from .validators import suggested_listen_port, validate_options


class NepLocalOptionsFlow(config_entries.OptionsFlowWithReload):
    """Edit the model, the listener port, the relay settings and the BDNZ-WIFI option."""

    async def async_step_init(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """
        Show and process the options form.

        Returns:
            The form, or the stored options.

        """
        errors: dict[str, str] = {}

        if user_input is not None:
            options, errors = await validate_options(
                self.hass, user_input, own_port=self._listener_port(), own_bdnz=self._holds_bdnz_port()
            )
            if not errors:
                return self.async_create_entry(title="", data=options)

        return self.async_show_form(
            step_id="init",
            data_schema=get_options_schema(
                user_input or self.config_entry.options, listen_port=suggested_listen_port(self.hass)
            ),
            errors=errors,
            description_placeholders={"cloud_host": UPSTREAM_HOST},
        )

    def _listener_port(self) -> int | None:
        """
        Return the port the entry's listener holds; the listener restarts on reload, so that port counts as free.

        Returns:
            The port, or None when the entry is not loaded or has no listener.

        """
        if self.config_entry.state is not config_entries.ConfigEntryState.LOADED:
            return None
        listener = self.config_entry.runtime_data.listener
        return listener.port if listener is not None else None

    def _holds_bdnz_port(self) -> bool:
        """
        Tell whether the entry listens for the BDNZ-WIFI broadcast; the port is released and taken again on reload.

        Returns:
            True when the entry is loaded with its broadcast listener running.

        """
        if self.config_entry.state is not config_entries.ConfigEntryState.LOADED:
            return False
        return self.config_entry.runtime_data.bdnz_listener is not None


__all__ = ["NepLocalOptionsFlow"]
