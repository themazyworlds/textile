"""Unit and socket integration tests for Textile @cord scheduling and live NDJSON stream
push."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests.conftest import SocketTestClient
from textile.core.loom.cord import (
    AsyncioScheduler,
    CordRunner,
    CordSignal,
    MemoryStreamBus,
    StreamFilter,
)
from textile.core.skein.compiler import Default as SkeinCompiler
from textile.daemon.router import RequestRouter, RouterServices
from textile.daemon.server import TextileDaemon


class MockCordRunner(CordRunner):
    """In-memory CordRunner test double simulating isolated subprocess execution."""

    def __init__(self, handler: Any = None) -> None:
        self._handler = handler
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def run_cord(
        self,
        cord: dict[str, Any],
        state: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        self.calls.append((str(cord["name"]), state.copy()))
        if self._handler is not None:
            return self._handler(cord, state.copy())
        next_state = state.copy()
        next_state["count"] = next_state.get("count", 0) + 1
        return (
            [
                {
                    "topic": "battery.low",
                    "level": "warn",
                    "message": f"Battery check #{next_state['count']}",
                    "data": {"percent": 19},
                }
            ],
            next_state,
        )


def _compile_cord_catalog(schedule: float = 1.0, cooldown: float | None = None) -> Any:
    mock_yarn = {
        "name": "sensors",
        "layer": 50,
        "location": "/tmp/sensors/yarn.py",
        "strands": [],
        "cords": [
            {
                "name": "check_battery",
                "description": "Monitor battery threshold",
                "schedule": schedule,
                "cooldown": cooldown,
                "read": [],
                "write": [],
                "net": False,
                "timeout": 5.0,
            }
        ],
    }
    return SkeinCompiler().compile([mock_yarn])


def test_skein_compiler_indexes_cords() -> None:
    catalog = _compile_cord_catalog()
    cords = catalog.get_all_cords()
    assert len(cords) == 1
    assert cords[0]["canonical_name"] == "sensors.check_battery"
    assert catalog.get_cord("sensors.check_battery") is not None
    assert catalog.get_cord("check_battery") is not None
    assert catalog.get_cord("missing") is None


@pytest.mark.asyncio
async def test_memory_stream_bus_replay_filter_and_live() -> None:
    bus = MemoryStreamBus(max_history=10)
    bus.publish(
        CordSignal(
            yarn="sensors",
            cord="check_battery",
            topic="battery.low",
            level="warn",
            message="19%",
        )
    )
    bus.publish(
        CordSignal(
            yarn="journal",
            cord="watch_err",
            topic="journal.info",
            level="info",
            message="ok",
        )
    )

    warn_filter = StreamFilter(min_level="warn")
    assert len(bus.recent(limit=10, stream_filter=warn_filter)) == 1

    received: list[CordSignal] = []

    async def _consumer() -> None:
        async for sig in bus.subscribe(stream_filter=warn_filter, replay=10):
            received.append(sig)
            if len(received) >= 2:
                break

    task = asyncio.create_task(_consumer())
    await asyncio.sleep(0.02)
    # Info signal should be filtered out; error signal should pass
    bus.publish(
        CordSignal(
            yarn="sensors",
            cord="check_battery",
            topic="battery.ok",
            level="info",
            message="ignored",
        )
    )
    bus.publish(
        CordSignal(
            yarn="sensors",
            cord="check_battery",
            topic="battery.crit",
            level="error",
            message="5%",
        )
    )
    await asyncio.wait_for(task, timeout=2.0)

    assert [s.topic for s in received] == ["battery.low", "battery.crit"]


@pytest.mark.asyncio
async def test_asyncio_scheduler_state_and_cooldown() -> None:
    catalog = _compile_cord_catalog(schedule=60.0, cooldown=300.0)
    bus = MemoryStreamBus()
    runner = MockCordRunner()
    scheduler = AsyncioScheduler(
        catalog_provider=catalog, stream_bus=bus, runner=runner
    )

    # First trigger emits signal and persists state["count"] = 1
    first = await scheduler.trigger("sensors.check_battery")
    assert len(first) == 1
    assert first[0].topic == "battery.low"

    # Second immediate trigger runs with state["count"] == 1, but cooldown suppresses duplicate emit
    second = await scheduler.trigger("check_battery")
    assert len(second) == 0
    assert runner.calls[1][1]["count"] == 1

    statuses = scheduler.list_cords()
    assert len(statuses) == 1
    assert statuses[0]["run_count"] == 2
    assert statuses[0]["emit_count"] == 1


@pytest.mark.asyncio
async def test_daemon_socket_stream_subscribe_and_cord_rpcs() -> None:
    catalog = _compile_cord_catalog(schedule=60.0)
    bus = MemoryStreamBus()
    runner = MockCordRunner()
    scheduler = AsyncioScheduler(
        catalog_provider=lambda: catalog, stream_bus=bus, runner=runner
    )
    router = RequestRouter(
        catalog=catalog,
        services=RouterServices(stream_bus=bus, cord_scheduler=scheduler),
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        sock_path = Path(tmpdir) / "textile.sock"
        pid_path = Path(tmpdir) / "textile.pid"
        daemon = TextileDaemon(
            router=router, socket_path=sock_path, pid_file_path=pid_path
        )
        await daemon.start()
        try:
            client = SocketTestClient(socket_path=sock_path, timeout=3.0)

            cords = await client.request("cords.list")
            assert len(cords) == 1
            assert cords[0]["canonical_name"] == "sensors.check_battery"

            pushed: list[dict[str, Any]] = []

            async def _listen() -> None:
                async for item in client.subscribe(yarns=["sensors"], min_level="warn"):
                    pushed.append(item)
                    break

            sub_task = asyncio.create_task(_listen())
            await asyncio.sleep(0.05)

            triggered = await client.request(
                "cords.trigger", {"name": "sensors.check_battery"}
            )
            assert len(triggered) == 1
            await asyncio.wait_for(sub_task, timeout=2.0)

            assert pushed[0]["topic"] == "battery.low"
            assert pushed[0]["data"] == {"percent": 19}

            recent = await client.request("cords.recent", {"limit": 5})
            assert len(recent) == 1
            assert recent[0]["cord"] == "check_battery"
        finally:
            await daemon.stop()


@given(
    signals=st.lists(
        st.tuples(
            st.sampled_from(["sensors", "journal", "net"]),
            st.sampled_from(["battery.low", "journal.info", "net.down"]),
            st.sampled_from(["debug", "info", "warn", "error"]),
        ),
        max_size=5,
    ),
    min_level=st.sampled_from([None, "debug", "info", "warn", "error"]),
    limit=st.integers(min_value=-2, max_value=10),
    max_history=st.integers(min_value=1, max_value=8),
)
def test_stream_filter_and_memory_bus_invariants(
    signals: list[tuple[str, str, str]],
    min_level: str | None,
    limit: int,
    max_history: int,
) -> None:
    bus = MemoryStreamBus(max_history=max_history)
    for y, t, lvl in signals:
        bus.publish(CordSignal(yarn=y, cord="c", topic=t, level=lvl, message="msg"))

    stream_filter = StreamFilter(min_level=min_level)
    results = bus.recent(limit=limit, stream_filter=stream_filter)
    assert len(results) <= min(max(limit, 0), max_history)
    assert all(stream_filter.matches(sig) for sig in results)
