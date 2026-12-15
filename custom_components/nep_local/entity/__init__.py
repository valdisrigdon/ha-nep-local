"""
Entity package for nep_local.

Architecture:
    All platform entities inherit from (PlatformEntity, NepLocalEntity).
    MRO order matters — platform-specific class first, then the integration base.
    Each entity belongs to one inverter, identified by its serial number in hexadecimal, and reads that inverter's
    reading from coordinator.data.
    Unique IDs follow the pattern: {serial}_{description.key}

See entity/base.py for the NepLocalEntity base class, and for the BDNZ-WIFI export limiter's device identifier.
"""

from .base import BDNZ_IDENTIFIER_PREFIX, NepLocalEntity, async_link_inverter_to_bdnz, bdnz_identifier, device_info

__all__ = [
    "BDNZ_IDENTIFIER_PREFIX",
    "NepLocalEntity",
    "async_link_inverter_to_bdnz",
    "bdnz_identifier",
    "device_info",
]
