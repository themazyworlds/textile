"""Auto Authorizer Strategy.

Grants all requests without 2FA gating (ideal for tests and automated pipelines).
"""

from __future__ import annotations

from typing import Any

from textile.core.loom.authorize.protocol import Authorizer


class Auto(Authorizer):
    """Authorizer strategy that grants all requests without 2FA gating."""

    def authorize(
        self,
        strand: dict[str, Any],
        otp: str | None = None,
    ) -> tuple[bool, str | None]:
        _ = (strand, otp)
        return True, None

    def is_workspace_writable(self, strand: dict[str, Any]) -> bool:
        return bool(strand.get("write"))


__all__ = [
    "Auto",
]
