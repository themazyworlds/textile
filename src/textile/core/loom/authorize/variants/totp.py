"""TOTP Authorizer Strategy.

Evaluates capability tier policy and challenges/verifies RFC 6238 2FA visual tokens.
"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pyotp

from textile.core.loom.authorize.notifier import DesktopOSD, Notifier
from textile.core.loom.authorize.protocol import Authorizer
from textile.core.loom.authorize.secret import Keyring, SecretStore

if TYPE_CHECKING:
    from textile.core.loom.settings import LoomSettings


class TOTP(Authorizer):
    """Authorizer strategy that challenges critical strands with RFC 6238 TOTP
    tokens."""

    def __init__(
        self,
        secret: str | None = None,
        secret_store: SecretStore | None = None,
        notifier: Notifier | None = None,
        settings: LoomSettings | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self.secret_store: SecretStore = secret_store or Keyring()
        self.secret: str = secret or self.secret_store.get_secret()
        self.uri: str = pyotp.totp.TOTP(self.secret).provisioning_uri(
            name="Textile Desktop", issuer_name="Textile"
        )
        self._last_used_timestep: int = 0
        self.notifier: Notifier = notifier or DesktopOSD()
        self.settings = settings

        loom_cfg = settings.load_loom_config() if settings is not None else {}
        sec_cfg = loom_cfg.get("security", {})
        self.drift_window: int = int(sec_cfg.get("totp_drift_window", 1))
        self.require_all_mutations: bool = bool(
            sec_cfg.get("require_totp_for_all_mutations", False)
        )

    def get_current_code(self) -> str:
        """Generate current 6-digit TOTP code."""
        return pyotp.totp.TOTP(self.secret).now()

    def verify_and_consume(self, otp: str) -> bool:
        """Validates 6-digit TOTP code against local secret, preventing token replays
        across drift windows."""
        clean_code = otp.replace(" ", "").replace("-", "").strip()
        if not clean_code:
            return False

        totp = pyotp.totp.TOTP(self.secret)
        now = time.time()
        base_step = int(now / 30)

        with self._lock:
            last_step = self._last_used_timestep

            for window in range(-self.drift_window, self.drift_window + 1):
                step = base_step + window
                step_time = datetime.fromtimestamp(step * 30, tz=UTC)
                if totp.verify(clean_code, for_time=step_time):
                    if step <= last_step:
                        return False
                    self._last_used_timestep = step
                    return True

        return False

    def authorize(
        self,
        strand: dict[str, Any],
        otp: str | None = None,
    ) -> tuple[bool, str | None]:
        needs_totp = bool(strand.get("confirm", False))
        if not needs_totp and self.require_all_mutations and bool(strand.get("write")):
            needs_totp = True

        if not needs_totp:
            return True, None

        s_name = str(strand.get("name", ""))
        s_reason = strand.get("reason")

        if otp:
            if self.verify_and_consume(otp):
                return True, None
            return (
                False,
                f"Invalid or expired 2FA code for strand '{s_name}'.",
            )

        code = self.get_current_code()
        self.notifier.notify_challenge(code, s_name, reason=s_reason)

        return (
            False,
            (
                f"2FA Confirmation Required for '{s_name}'. "
                "Pass current 6-digit Authenticator code via otp='<6_digit_code>'."
            ),
        )

    def clear(self) -> None:
        """Reset consumed timestep tracker (primarily for testing resets)."""
        with self._lock:
            self._last_used_timestep = 0

    def is_workspace_writable(self, strand: dict[str, Any]) -> bool:
        return bool(strand.get("write"))


__all__ = [
    "TOTP",
]
