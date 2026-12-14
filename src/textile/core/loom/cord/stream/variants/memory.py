"""
Textile Loom Cord Stream.

In-memory ring buffer and asyncio.Queue fanout implementation.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import AsyncIterator

from textile.core.loom.cord.stream.protocol import CordSignal, StreamBus, StreamFilter

DEFAULT_HISTORY_LIMIT: int = 200
DEFAULT_SUBSCRIBER_QUEUE_SIZE: int = 256


class Memory(StreamBus):
    """In-memory StreamBus with bounded history ring buffer and non-blocking subscriber
    fanout."""

    def __init__(
        self,
        max_history: int = DEFAULT_HISTORY_LIMIT,
        subscriber_queue_size: int = DEFAULT_SUBSCRIBER_QUEUE_SIZE,
    ) -> None:
        self._history: deque[CordSignal] = deque(maxlen=max_history)
        self._queue_size = subscriber_queue_size
        self._subscribers: dict[
            int, tuple[asyncio.Queue[CordSignal], StreamFilter | None]
        ] = {}
        self._next_sub_id: int = 0

    def publish(self, signal: CordSignal) -> None:
        """Store signal in ring buffer and push to all matching subscriber queues."""
        self._history.append(signal)
        for queue, stream_filter in list(self._subscribers.values()):
            if stream_filter is not None and not stream_filter.matches(signal):
                continue
            if queue.full():
                # Drop oldest buffered frame so a slow consumer never stalls the daemon.
                queue.get_nowait()
            queue.put_nowait(signal)

    def recent(
        self,
        limit: int = 50,
        stream_filter: StreamFilter | None = None,
    ) -> list[CordSignal]:
        """Return up to `limit` most recent matching signals in chronological order."""
        if limit <= 0:
            return []
        items = list(self._history)
        if stream_filter is not None:
            items = [s for s in items if stream_filter.matches(s)]
        return items[-limit:]

    async def subscribe(
        self,
        stream_filter: StreamFilter | None = None,
        replay: int = 0,
    ) -> AsyncIterator[CordSignal]:
        """Register subscriber queue, yield optional replay frames, then stream live
        signals."""
        sub_id = self._next_sub_id
        self._next_sub_id += 1
        queue: asyncio.Queue[CordSignal] = asyncio.Queue(maxsize=self._queue_size)

        replay_items = (
            self.recent(limit=replay, stream_filter=stream_filter) if replay > 0 else []
        )
        self._subscribers[sub_id] = (queue, stream_filter)
        try:
            for item in replay_items:
                yield item
            while True:
                signal = await queue.get()
                yield signal
        finally:
            self._subscribers.pop(sub_id, None)


__all__ = ["Memory"]
