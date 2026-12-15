"""probatio schemas for the setup and options forms; both ask the same questions."""

from collections.abc import Mapping
from typing import Any

import probatio

from custom_components.nep_local.api import UPSTREAM_HOST
from custom_components.nep_local.const import (
    CONF_FORWARD_UPSTREAM,
    CONF_INVERTER_MODEL,
    CONF_LISTEN_BDNZ,
    CONF_LISTEN_PORT,
    CONF_UPSTREAM_HOST,
    DEFAULT_FORWARD_UPSTREAM,
    DEFAULT_INVERTER_MODEL,
    DEFAULT_LISTEN_BDNZ,
    IPHP_MODELS,
)
from homeassistant.helpers import selector

_MODEL_SELECTOR = selector.SelectSelector(
    selector.SelectSelectorConfig(
        options=[model.lower() for model in IPHP_MODELS],
        mode=selector.SelectSelectorMode.DROPDOWN,
        translation_key=CONF_INVERTER_MODEL,
    ),
)
_PORT_SELECTOR = selector.NumberSelector(
    selector.NumberSelectorConfig(min=0, max=65535, step=1, mode=selector.NumberSelectorMode.BOX),
)


def get_options_schema(defaults: Mapping[str, Any], *, listen_port: int) -> probatio.Schema:
    """
    Build the form shared by the setup and options steps.

    Args:
        defaults: Values to pre-fill: the submitted input after an error, or the entry's current options.
        listen_port: The listener port to suggest when `defaults` has none: 0 where Home Assistant already serves
            port 80, otherwise 80.

    Returns:
        The probatio schema for the form.

    """
    return probatio.Schema(
        {
            probatio.Required(
                CONF_INVERTER_MODEL,
                default=defaults.get(CONF_INVERTER_MODEL, DEFAULT_INVERTER_MODEL.lower()),
            ): _MODEL_SELECTOR,
            probatio.Required(
                CONF_LISTEN_PORT,
                default=defaults.get(CONF_LISTEN_PORT, listen_port),
            ): _PORT_SELECTOR,
            probatio.Required(
                CONF_FORWARD_UPSTREAM,
                default=defaults.get(CONF_FORWARD_UPSTREAM, DEFAULT_FORWARD_UPSTREAM),
            ): selector.BooleanSelector(),
            probatio.Required(
                CONF_UPSTREAM_HOST,
                default=defaults.get(CONF_UPSTREAM_HOST, UPSTREAM_HOST),
            ): selector.TextSelector(),
            probatio.Required(
                CONF_LISTEN_BDNZ,
                default=defaults.get(CONF_LISTEN_BDNZ, DEFAULT_LISTEN_BDNZ),
            ): selector.BooleanSelector(),
        },
    )


__all__ = ["get_options_schema"]
