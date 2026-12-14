"""In-Memory Notifier implementation for unit testing verification."""

from __future__ import annotations

from typing import Any

from textile.core.loom.authorize.notifier.protocol import Notifier


class Memory(Notifier):
    """In-memory notification sink for unit testing verification."""

    def __init__(self) -> None:
        self.notifications: list[dict[str, Any]] = []

    def notify_challenge(
        self, code: str, strand_name: str, reason: str | None = None
    ) -> None:
        self.notifications.append({
            "code": code,
            "strand_name": strand_name,
            "reason": reason,
        })


__all__ = [
    "Memory",
]
