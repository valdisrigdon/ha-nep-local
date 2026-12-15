"""
Runtime data types for nep_local.

Access pattern: entry.runtime_data.coordinator / entry.runtime_data.listener / entry.runtime_data.bdnz
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.loader import Integration

    from .api import BroadcastListener, UploadListener
    from .coordinator import BdnzCoordinator, NepLocalDataUpdateCoordinator


type NepLocalConfigEntry = ConfigEntry[NepLocalData]


@dataclass
class NepLocalData:
    """Runtime data stored on the config entry after a successful setup."""

    coordinator: NepLocalDataUpdateCoordinator
    integration: Integration
    listener: UploadListener | None = None
    bdnz: BdnzCoordinator | None = None
    """The BDNZ-WIFI coordinator, when listening for the export limiter's broadcast is on."""
    bdnz_listener: BroadcastListener | None = None
