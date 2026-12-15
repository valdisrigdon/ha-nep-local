"""Constants for nep_local."""

from logging import Logger, getLogger

from .api.protocol import InverterModel

LOGGER: Logger = getLogger(__package__)

DOMAIN = "nep_local"
MANUFACTURER = "Northern Electric Power (NEP)"

CONF_INVERTER_MODEL = "inverter_model"
CONF_LISTEN_PORT = "listen_port"
CONF_FORWARD_UPSTREAM = "forward_upstream"
CONF_UPSTREAM_HOST = "upstream_host"
CONF_LISTEN_BDNZ = "listen_bdnz"

# Models whose uploads go to /i.php; the configured one sets the scales of its power and energy fields. The option
# stores the lowercase name, as selector options must be lowercase to be translated.
IPHP_MODELS = (InverterModel.BDM_400, InverterModel.BDM_800)
DEFAULT_INVERTER_MODEL = InverterModel.BDM_400
DEFAULT_FORWARD_UPSTREAM = False
# Off by default: most sites have no BDNZ-WIFI export limiter, and listening takes UDP port 8900.
DEFAULT_LISTEN_BDNZ = False
# The port the inverter posts to; the listener only opens it when Home Assistant's own web server does not.
INVERTER_PORT = 80
