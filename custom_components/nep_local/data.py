"""
Runtime data types for nep_local.

Access pattern: entry.runtime_data.coordinator / entry.runtime_data.listener
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.loader import Integration

    from .api import UploadListener
    from .coordinator import NepLocalDataUpdateCoordinator


type NepLocalConfigEntry = ConfigEntry[NepLocalData]


@dataclass
class NepLocalData:
    """Runtime data stored on the config entry after a successful setup."""

    coordinator: NepLocalDataUpdateCoordinator
    integration: Integration
    listener: UploadListener | None = None
