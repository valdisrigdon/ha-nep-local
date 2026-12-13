"""
Runtime data types for nep_local.

Access pattern: entry.runtime_data.client / entry.runtime_data.coordinator
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.loader import Integration

    from .api import NepLocalApiClient
    from .coordinator import NepLocalDataUpdateCoordinator


type NepLocalConfigEntry = ConfigEntry[NepLocalData]


@dataclass
class NepLocalData:
    """Runtime data stored on the config entry after a successful setup."""

    client: NepLocalApiClient
    coordinator: NepLocalDataUpdateCoordinator
    integration: Integration
