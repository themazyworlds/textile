"""Keyring Secret Store Strategy.

Stores and retrieves RFC 6238 base32 secret using the system keyring.
"""

from __future__ import annotations

import contextlib

import keyring
import pyotp

from textile.core.loom.authorize.secret.protocol import SecretStore


class Keyring(SecretStore):
    """Persists and resolves TOTP secrets via the system keyring."""

    def __init__(
        self, service_name: str = "textile", username: str = "totp_secret"
    ) -> None:
        self.service_name = service_name
        self.username = username

    def get_secret(self) -> str:
        """Retrieve existing base32 secret from system keyring or generate and persist a
        new one."""
        with contextlib.suppress(Exception):
            secret = keyring.get_password(self.service_name, self.username)
            if secret and secret.strip():
                return secret.strip()

        new_secret = pyotp.random_base32()
        with contextlib.suppress(Exception):
            keyring.set_password(self.service_name, self.username, new_secret)
        return new_secret

    def set_secret(self, secret: str) -> None:
        """Persist base32 secret to system keyring."""
        keyring.set_password(self.service_name, self.username, secret)


__all__ = [
    "Keyring",
]
