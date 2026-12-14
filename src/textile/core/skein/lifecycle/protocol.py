"""
Yarn Lifecycle Protocol - Hook dispatch and sync contract.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

__all__ = [
    "Lifecycle",
]


@runtime_checkable
class Lifecycle(Protocol):
    """Contract for synchronizing lifecycle state changes across yarn transitions."""

    def sync(
        self,
        current_active: dict[str, dict[str, Any]],
        new_active: dict[str, dict[str, Any]],
        all_yarns: dict[str, dict[str, Any]],
    ) -> None:
        """Synchronize activation hooks between current and new active yarn states."""
        ...
