"""Null Notifier implementation for automated or headless environments."""

from __future__ import annotations

from textile.core.loom.authorize.notifier.protocol import Notifier


class Null(Notifier):
    """Silent notification sink for automated or headless environments."""

    def notify_challenge(
        self, code: str, strand_name: str, reason: str | None = None
    ) -> None:
        pass


__all__ = [
    "Null",
]
