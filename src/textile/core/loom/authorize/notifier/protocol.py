"""Notifier Protocol for 2FA and Security Challenges."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

__all__ = ["Notifier"]


@runtime_checkable
class Notifier(Protocol):
    """Contract for delivering interactive confirmation and 2FA challenge prompts."""

    def notify_challenge(
        self, code: str, strand_name: str, reason: str | None = None
    ) -> None:
        """Deliver visual challenge code to the desktop or notification bus."""
        ...
