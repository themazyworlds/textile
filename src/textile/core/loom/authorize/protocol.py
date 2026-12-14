"""Loom Stage 3: Security & 2FA Authorizer Protocol."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

__all__ = ["Authorizer"]


@runtime_checkable
class Authorizer(Protocol):
    """Contract for evaluating authorization and security policy for strand
    execution."""

    def authorize(
        self,
        strand: dict[str, Any],
        otp: str | None = None,
    ) -> tuple[bool, str | None]:
        """Evaluate strand execution authorization.

        Returns (is_authorized, error_reason).
        """
        ...

    def is_workspace_writable(self, strand: dict[str, Any]) -> bool:
        """Determine if strand requires writable workspace filesystem."""
        ...
