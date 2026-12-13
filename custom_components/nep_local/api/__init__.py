"""
API package for nep_local.

Exception hierarchy:
    NepLocalApiClientError (base)
    ├── NepLocalApiClientCommunicationError (network/timeout)
    │   └── NepLocalApiClientRateLimitError (429, carries retry_after)
    └── NepLocalApiClientAuthenticationError (401/403)

The coordinator maps them onto ConfigEntryAuthFailed and UpdateFailed; nothing else
in the integration imports this package.
"""

from .client import (
    FAN_SPEEDS,
    NepLocalApiClient,
    NepLocalApiClientAuthenticationError,
    NepLocalApiClientCommunicationError,
    NepLocalApiClientError,
    NepLocalApiClientRateLimitError,
)

__all__ = [
    "FAN_SPEEDS",
    "NepLocalApiClient",
    "NepLocalApiClientAuthenticationError",
    "NepLocalApiClientCommunicationError",
    "NepLocalApiClientError",
    "NepLocalApiClientRateLimitError",
]
