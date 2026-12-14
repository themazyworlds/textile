"""Shared pytest fixtures for Textile's pure-DI test suite."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
from collections.abc import AsyncIterator, Generator
from pathlib import Path
from typing import Any

import orjson
import platformdirs
import pyotp
import pytest

from textile.core.loom.authorize import TOTP, Auto, Null
from textile.core.loom.cord import MemoryStreamBus
from textile.core.loom.dispatch import Runner
from textile.core.settings import Memory as MemorySettings
from textile.core.skein.compiler import Default as SkeinCompiler


class DirectRunner(Runner):
    """In-memory Runner test double executing callable strand handlers directly."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def execute(
        self,
        strand: Any,
        yarn: Any,
        args: dict[str, Any],
        *,
        timeout: float | None = None,
        workspace_writable: bool | None = None,
    ) -> Any:
        _ = (yarn, timeout, workspace_writable)
        clean_args = args
        self.calls.append((str(strand.get("name", "")), clean_args))
        handler = strand.get("handler")
        if callable(handler):
            res = (
                handler(clean_args)
                if inspect.signature(handler).parameters
                else handler()
            )
            if inspect.iscoroutine(res):
                res = await res
            return str(res)
        return "mock_executed"

    def close(self) -> None:
        pass


@pytest.fixture(autouse=True)
def isolate_user_dirs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[None]:
    """Ensure no test ever reads or writes live ~/.config or ~/.local/state
    directories."""
    test_config_dir = tmp_path / ".config" / "textile"
    test_state_dir = tmp_path / ".local" / "state" / "textile"
    test_config_dir.mkdir(parents=True, exist_ok=True)
    test_state_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(
        platformdirs, "user_config_dir", lambda *a, **k: str(test_config_dir)
    )
    monkeypatch.setattr(
        platformdirs, "user_state_dir", lambda *a, **k: str(test_state_dir)
    )
    yield


@pytest.fixture
def memory_settings() -> MemorySettings:
    return MemorySettings()


@pytest.fixture
def compiler(memory_settings: MemorySettings) -> SkeinCompiler:
    return SkeinCompiler(settings_store=memory_settings)


@pytest.fixture
def totp_authorizer() -> TOTP:
    return TOTP(secret=pyotp.random_base32(), notifier=Null())


@pytest.fixture
def auto_authorizer() -> Auto:
    return Auto()


@pytest.fixture
def stream_bus() -> MemoryStreamBus:
    return MemoryStreamBus()


@pytest.fixture
def direct_runner() -> DirectRunner:
    return DirectRunner()


class SocketTestClient:
    """Minimal NDJSON Unix socket client helper for daemon tests."""

    def __init__(self, socket_path: Path, timeout: float = 5.0) -> None:
        self.socket_path = socket_path
        self.timeout = timeout
        self._req_id = 0

    async def request(self, action: str, params: dict[str, Any] | None = None) -> Any:
        self._req_id += 1
        reader, writer = await asyncio.wait_for(
            asyncio.open_unix_connection(str(self.socket_path)), timeout=self.timeout
        )
        try:
            payload = {"id": self._req_id, "action": action, "params": params or {}}
            writer.write(orjson.dumps(payload) + b"\n")
            await writer.drain()
            line = await asyncio.wait_for(reader.readline(), timeout=self.timeout)
            res = orjson.loads(line)
            if not res.get("success"):
                raise RuntimeError(str(res.get("error", "Daemon error")))
            return res.get("data")
        finally:
            writer.close()
            with contextlib.suppress(OSError):
                await writer.wait_closed()

    async def subscribe(
        self,
        *,
        yarns: list[str] | None = None,
        min_level: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        self._req_id += 1
        reader, writer = await asyncio.wait_for(
            asyncio.open_unix_connection(str(self.socket_path)), timeout=self.timeout
        )
        try:
            payload = {
                "id": self._req_id,
                "action": "stream.subscribe",
                "params": {"yarns": yarns or [], "min_level": min_level},
            }
            writer.write(orjson.dumps(payload) + b"\n")
            await writer.drain()
            _ = await asyncio.wait_for(reader.readline(), timeout=self.timeout)
            while line := await reader.readline():
                frame = orjson.loads(line)
                if isinstance(frame, dict) and isinstance(frame.get("data"), dict):
                    yield frame["data"]
        finally:
            writer.close()
            with contextlib.suppress(OSError):
                await writer.wait_closed()
