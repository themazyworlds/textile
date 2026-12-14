"""
TOTP Secret Store Protocol - 2FA Secret persistence and retrieval contract.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

__all__ = [
    "SecretStore",
]


@runtime_checkable
class SecretStore(Protocol):
    """Contract for storing and retrieving 2FA TOTP RFC 6238 secrets."""

    def get_secret(self) -> str:
        """Retrieve the existing base32 secret or generate and persist a new one."""
        ...

    def set_secret(self, secret: str) -> None:
        """Persist a base32 secret into the backing store."""
        ...
