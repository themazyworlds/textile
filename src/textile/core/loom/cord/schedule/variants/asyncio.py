"""
Textile Loom Cord Asyncio Scheduler.

Periodic timer loop, state store, and cooldown gate.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import orjson
import structlog

from textile.core.loom.cord.schedule.protocol import CordRunner, CordStatus, Scheduler
from textile.core.loom.cord.schedule.runner import SubprocessCordRunner
from textile.core.loom.cord.stream.protocol import CordSignal, StreamBus
from textile.core.skein.catalog.protocol import Catalog

logger = structlog.get_logger(__name__)


class Asyncio(Scheduler):
    """Asyncio-based periodic scheduler for Yarn @cord checks."""

    def __init__(
        self,
        catalog_provider: Catalog | Callable[[], Catalog],
        stream_bus: StreamBus,
        runner: CordRunner | None = None,
    ) -> None:
        self._catalog_provider = catalog_provider
        self._stream_bus = stream_bus
        self._runner: CordRunner = runner or SubprocessCordRunner()

        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._schedules: dict[str, float] = {}
        self._states: dict[str, dict[str, Any]] = {}
        self._last_emit: dict[tuple[str, str], float] = {}
        self._statuses: dict[str, CordStatus] = {}
        self._running: bool = False

    def _get_catalog(self) -> Catalog:
        if callable(self._catalog_provider):
            return self._catalog_provider()
        return self._catalog_provider

    def start(self) -> None:
        """Start periodic scheduling tasks for all registered cords."""
        if self._running:
            return
        self._running = True
        self.reload()

    async def stop(self) -> None:
        """Cancel and await all running cord scheduler tasks."""
        self._running = False
        tasks = list(self._tasks.values())
        self._tasks.clear()
        self._schedules.clear()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def reload(self) -> None:
        """Reconcile active cord tasks against current catalog."""
        catalog = self._get_catalog()
        active_cords = {
            str(c.get("canonical_name") or f"{c.get('yarn_name', '')}.{c['name']}"): c
            for c in catalog.get_all_cords()
        }

        for key in list(self._tasks.keys()):
            cord = active_cords.get(key)
            if cord is None or self._schedules.get(key) != float(
                cord.get("schedule", 30.0)
            ):
                task = self._tasks.pop(key)
                self._schedules.pop(key, None)
                task.cancel()
                if cord is None:
                    self._statuses.pop(key, None)
                    self._states.pop(key, None)

        for key, cord in active_cords.items():
            interval = float(cord.get("schedule", 30.0))
            if key not in self._statuses:
                raw_cd = cord.get("cooldown")
                self._statuses[key] = CordStatus(
                    canonical_name=key,
                    yarn=str(cord.get("yarn_name", "")),
                    cord=str(cord["name"]),
                    schedule=interval,
                    cooldown=float(raw_cd) if raw_cd is not None else None,
                )
            if self._running and key not in self._tasks:
                self._schedules[key] = interval
                self._tasks[key] = asyncio.create_task(self._cord_loop(key, cord))

    def list_cords(self) -> list[dict[str, Any]]:
        """Return runtime status dictionaries for all registered cords."""
        return [status.to_dict() for status in self._statuses.values()]

    async def trigger(self, name: str) -> list[CordSignal]:
        """Execute a registered cord immediately by canonical or short name."""
        cord = self._get_catalog().get_cord(name)
        if cord is None:
            raise KeyError(f"Unknown cord '{name}'")
        key = str(
            cord.get("canonical_name") or f"{cord.get('yarn_name', '')}.{cord['name']}"
        )
        return await self._execute_and_publish(key, cord)

    async def _cord_loop(self, key: str, cord: dict[str, Any]) -> None:
        interval = float(cord.get("schedule", 30.0))
        try:
            while self._running:
                await asyncio.sleep(interval)
                if not self._running:
                    break
                try:
                    await self._execute_and_publish(key, cord)
                except (
                    FileNotFoundError,
                    OSError,
                    RuntimeError,
                    TimeoutError,
                    TypeError,
                    ValueError,
                    orjson.JSONDecodeError,
                ) as err:
                    logger.warning(
                        "textile.loom.cord.failed",
                        cord=key,
                        error=str(err),
                    )
        except asyncio.CancelledError:
            pass

    async def _execute_and_publish(
        self, key: str, cord: dict[str, Any]
    ) -> list[CordSignal]:
        yarn_name = str(cord.get("yarn_name", ""))
        cord_name = str(cord["name"])
        status = self._statuses.setdefault(
            key,
            CordStatus(
                canonical_name=key,
                yarn=yarn_name,
                cord=cord_name,
                schedule=float(cord.get("schedule", 30.0)),
                cooldown=float(cord["cooldown"])
                if cord.get("cooldown") is not None
                else None,
            ),
        )
        current_state = self._states.setdefault(key, {})
        logger.debug("textile.loom.cord.triggered", cord=key, yarn=yarn_name)

        try:
            raw_events, updated_state = await self._runner.run_cord(cord, current_state)
        except (
            FileNotFoundError,
            OSError,
            RuntimeError,
            TimeoutError,
            TypeError,
            ValueError,
            orjson.JSONDecodeError,
        ) as err:
            status.last_run_at = datetime.now(UTC).isoformat()
            status.last_error = str(err)
            status.run_count += 1
            raise

        self._states[key] = updated_state
        status.last_run_at = datetime.now(UTC).isoformat()
        status.last_error = None
        status.run_count += 1

        emitted: list[CordSignal] = []
        cooldown = status.cooldown
        now_mono = time.monotonic()

        for item in raw_events:
            topic = str(item.get("topic") or cord_name)
            if cooldown is not None:
                last_ts = self._last_emit.get((key, topic))
                if last_ts is not None and (now_mono - last_ts) < cooldown:
                    continue
                self._last_emit[(key, topic)] = now_mono

            signal = CordSignal(
                yarn=yarn_name,
                cord=cord_name,
                topic=topic,
                level=str(item.get("level") or "info").lower(),
                message=str(item.get("message") or ""),
                data=item.get("data"),
            )
            self._stream_bus.publish(signal)
            emitted.append(signal)
            status.emit_count += 1
            logger.info(
                "textile.loom.cord.emitted",
                cord=key,
                topic=signal.topic,
                level=signal.level,
            )

        return emitted


__all__ = ["Asyncio"]
