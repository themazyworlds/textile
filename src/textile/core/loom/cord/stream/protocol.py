"""
Textile Loom Cord Stream Protocol - Signal DTOs, filters, and StreamBus contract.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable
from uuid import uuid4

LEVEL_ORDER: dict[str, int] = {
    "debug": 10,
    "info": 20,
    "warn": 30,
    "warning": 30,
    "error": 40,
    "critical": 50,
}

__all__ = [
    "LEVEL_ORDER",
    "CordSignal",
    "StreamBus",
    "StreamFilter",
]


@dataclass(frozen=True, slots=True)
class CordSignal:
    """Immutable signal emitted by a scheduled @cord execution."""

    yarn: str
    cord: str
    topic: str
    message: str
    level: str = "info"
    data: Any = None
    event_id: str = field(default_factory=lambda: uuid4().hex[:12])
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        """Serialize signal to JSON-ready dictionary."""
        return {
            "event_id": self.event_id,
            "timestamp": self.timestamp,
            "yarn": self.yarn,
            "cord": self.cord,
            "topic": self.topic,
            "level": self.level,
            "message": self.message,
            "data": self.data,
        }


@dataclass(frozen=True, slots=True)
class StreamFilter:
    """Subscription filter applied to StreamBus replay and live push frames."""

    topics: tuple[str, ...] = ()
    yarns: tuple[str, ...] = ()
    min_level: str | None = None

    def matches(self, signal: CordSignal) -> bool:
        """Return True when signal satisfies all configured filter predicates."""
        if self.yarns and signal.yarn not in self.yarns:
            return False
        if self.topics and signal.topic not in self.topics:
            return False
        if self.min_level is not None:
            min_rank = LEVEL_ORDER.get(self.min_level.lower(), 0)
            sig_rank = LEVEL_ORDER.get(signal.level.lower(), 20)
            if sig_rank < min_rank:
                return False
        return True


@runtime_checkable
class StreamBus(Protocol):
    """Contract for publishing and streaming CordSignals to socket subscribers."""

    def publish(self, signal: CordSignal) -> None:
        """Publish a CordSignal to ring buffer and all matching active subscribers."""
        ...

    def recent(
        self,
        limit: int = 50,
        stream_filter: StreamFilter | None = None,
    ) -> list[CordSignal]:
        """Return up to `limit` most recent buffered signals matching
        `stream_filter`."""
        ...

    def subscribe(
        self,
        stream_filter: StreamFilter | None = None,
        replay: int = 0,
    ) -> AsyncIterator[CordSignal]:
        """Yield replayed matching signals followed by live signals until cancelled."""
        ...
