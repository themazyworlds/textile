"""
Textile Loom Cord Schedule Protocol - CordRunner, CordStatus, and Scheduler contracts.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from textile.core.loom.cord.stream.protocol import CordSignal

__all__ = [
    "CordRunner",
    "CordStatus",
    "Scheduler",
]


@dataclass(slots=True)
class CordStatus:
    """Runtime status snapshot for a scheduled cord."""

    canonical_name: str
    yarn: str
    cord: str
    schedule: float
    cooldown: float | None = None
    last_run_at: str | None = None
    last_error: str | None = None
    run_count: int = 0
    emit_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Serialize status to JSON-ready dictionary."""
        return {
            "canonical_name": self.canonical_name,
            "yarn": self.yarn,
            "cord": self.cord,
            "schedule": self.schedule,
            "cooldown": self.cooldown,
            "last_run_at": self.last_run_at,
            "last_error": self.last_error,
            "run_count": self.run_count,
            "emit_count": self.emit_count,
        }


@runtime_checkable
class CordRunner(Protocol):
    """Contract for executing a single @cord check in its isolated yarn environment."""

    async def run_cord(
        self,
        cord: dict[str, Any],
        state: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Execute cord with state and return (raw_events, updated_state)."""
        ...


@runtime_checkable
class Scheduler(Protocol):
    """Contract for periodic @cord lifecycle scheduling and manual triggering."""

    def start(self) -> None:
        """Start background scheduling tasks for all active cords."""
        ...

    async def stop(self) -> None:
        """Cancel and await all scheduled cord tasks."""
        ...

    def reload(self) -> None:
        """Reconcile scheduled tasks against current catalog."""
        ...

    def list_cords(self) -> list[dict[str, Any]]:
        """Return runtime status for all registered cords."""
        ...

    async def trigger(self, name: str) -> list[CordSignal]:
        """Execute a registered cord immediately and publish any emitted signals."""
        ...
