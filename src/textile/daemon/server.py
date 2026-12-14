"""
Textile Daemon - Unix Domain Socket Server.
Hosts primary request/response RPC Unix domain socket (NDJSON).
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
from pathlib import Path
from typing import Any

import orjson
import structlog

from textile.core.loom import Loom
from textile.core.loom.cord import StreamFilter
from textile.core.settings import File
from textile.core.skein import Memory, Skein, discover_yarns
from textile.core.skein.compiler import Default as DefaultCompiler
from textile.daemon.paths import get_pid_file_path, get_primary_socket_path
from textile.daemon.protocol import Daemon, Router
from textile.daemon.requests import StreamSubscribeRequest
from textile.daemon.router import RequestRouter, RouterServices
from textile.logging import setup_logging

logger = structlog.get_logger(__name__)


class TextileDaemon(Daemon):
    """Core Textile Daemon managing Unix domain socket server for RPC queries."""

    def __init__(
        self,
        router: Router,
        socket_path: Path | None = None,
        pid_file_path: Path | None = None,
        *,
        primary_socket_path: Path | None = None,
    ) -> None:
        self.router = router
        self.socket_path = (
            socket_path or primary_socket_path or get_primary_socket_path()
        )
        self.primary_socket_path = self.socket_path
        self.pid_file_path = pid_file_path or get_pid_file_path()

        status_setter = getattr(router, "set_status_provider", None)
        if callable(status_setter):
            status_setter(self.get_daemon_status)

        self._server: asyncio.Server | None = None
        self._running: bool = False
        self._shutdown_event: asyncio.Event = asyncio.Event()
        self._client_tasks: set[asyncio.Task[None]] = set()

    def get_daemon_status(self) -> dict[str, Any]:
        """Return runtime status snapshot of the daemon."""
        return {
            "running": self._running,
            "pid": os.getpid(),
            "primary_socket": str(self.socket_path),
        }

    @property
    def is_running(self) -> bool:
        """Return True if daemon socket server is actively listening."""
        return self._running

    async def _clean_stale_socket(self, socket_path: Path) -> None:
        """Verify if an existing socket is stale, unlinking it if no process is
        listening."""
        if not socket_path.exists():
            return

        try:
            _, writer = await asyncio.wait_for(
                asyncio.open_unix_connection(str(socket_path)),
                timeout=0.3,
            )
            writer.close()
            await writer.wait_closed()
            raise RuntimeError(
                f"Another Textile daemon is actively running at '{socket_path}'."
            )
        except ConnectionRefusedError, FileNotFoundError, TimeoutError:
            with contextlib.suppress(OSError):
                socket_path.unlink(missing_ok=True)

    def _write_pid_file(self) -> None:
        """Write current daemon process ID to filesystem lock file."""
        self.pid_file_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.pid_file_path.write_text(str(os.getpid()), encoding="utf-8")

    def _remove_pid_file(self) -> None:
        """Unlink daemon process ID lock file."""
        with contextlib.suppress(OSError):
            self.pid_file_path.unlink(missing_ok=True)

    async def _handle_client(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        """Handle incoming RPC client connections on Unix domain socket (NDJSON
        framing)."""
        current_task = asyncio.current_task()
        if current_task is not None:
            self._client_tasks.add(current_task)
        try:
            while self._running:
                line = await reader.readline()
                if not line:
                    break

                stripped = line.strip()
                if not stripped:
                    continue

                payload, parse_err = self._parse_json_object(stripped)
                if parse_err is not None:
                    response = parse_err
                elif (
                    payload is not None and payload.get("action") == "stream.subscribe"
                ):
                    await self._handle_stream_subscribe(reader, writer, payload)
                    break
                elif payload is not None:
                    response = await self.router.dispatch(payload)
                else:
                    continue

                writer.write(orjson.dumps(response) + b"\n")
                await writer.drain()
        except (
            ConnectionResetError,
            BrokenPipeError,
            TimeoutError,
            asyncio.CancelledError,
        ):
            pass
        finally:
            if current_task is not None:
                self._client_tasks.discard(current_task)
            with contextlib.suppress(OSError):
                writer.close()
                await writer.wait_closed()

    def _parse_json_object(
        self,
        raw_payload: bytes | str,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """Parse raw NDJSON line into (payload_dict, error_response_dict)."""
        try:
            payload = orjson.loads(raw_payload)
        except orjson.JSONDecodeError as err:
            return None, {
                "success": False,
                "error": f"Invalid JSON payload: {err}",
            }

        if not isinstance(payload, dict):
            return None, {
                "success": False,
                "error": "Request payload must be a JSON object",
            }
        return payload, None

    async def _handle_stream_subscribe(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        payload: dict[str, Any],
    ) -> None:
        """Switch socket connection to NDJSON push mode streaming CordSignals."""
        req_id = payload.get("id")
        stream_bus = getattr(self.router, "stream_bus", None)
        if stream_bus is None:
            err_ack = {
                "id": req_id,
                "success": False,
                "error": "Stream bus is not configured on this daemon",
            }
            writer.write(orjson.dumps(err_ack) + b"\n")
            await writer.drain()
            return

        params = dict(payload.get("params") or {})
        for k, v in payload.items():
            if k not in ("id", "action", "params"):
                params.setdefault(k, v)

        try:
            req = StreamSubscribeRequest.from_params(params)
        except (TypeError, ValueError) as err:
            err_ack = {"id": req_id, "success": False, "error": str(err)}
            writer.write(orjson.dumps(err_ack) + b"\n")
            await writer.drain()
            return

        ack = {"id": req_id, "success": True, "streaming": True}
        writer.write(orjson.dumps(ack) + b"\n")
        await writer.drain()

        stream_filter = StreamFilter(
            topics=req.topics,
            yarns=req.yarns,
            min_level=req.min_level,
        )
        sub_iter = stream_bus.subscribe(stream_filter=stream_filter, replay=req.replay)
        eof_task = asyncio.create_task(reader.read(1))
        shutdown_task = asyncio.create_task(self._shutdown_event.wait())
        try:
            while self._running:
                next_task = asyncio.create_task(anext(sub_iter))
                done, _ = await asyncio.wait(
                    {next_task, eof_task, shutdown_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if next_task not in done:
                    next_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await next_task
                    break
                try:
                    cord_signal = next_task.result()
                except StopAsyncIteration:
                    break
                frame = {"event": "cord.signal", "data": cord_signal.to_dict()}
                writer.write(orjson.dumps(frame) + b"\n")
                await writer.drain()
        finally:
            for task in (eof_task, shutdown_task):
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, OSError):
                    await task
            with contextlib.suppress(Exception):
                await sub_iter.aclose()

    async def _dispatch_raw_request(self, raw_payload: bytes | str) -> dict[str, Any]:
        """Parse NDJSON payload and dispatch to router."""
        payload, parse_err = self._parse_json_object(raw_payload)
        if parse_err is not None:
            return parse_err
        if payload is None:
            return {"success": False, "error": "Empty request payload"}
        return await self.router.dispatch(payload)

    async def start(self) -> None:
        """Start Unix domain socket server and listen for client connections."""
        if self._running:
            return

        await self._clean_stale_socket(self.socket_path)
        self.socket_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)

        self._server = await asyncio.start_unix_server(
            self._handle_client,
            path=str(self.socket_path),
        )

        with contextlib.suppress(OSError):
            self.socket_path.chmod(0o600)

        self._write_pid_file()
        self._running = True
        self._shutdown_event.clear()

        scheduler = getattr(self.router, "cord_scheduler", None)
        if scheduler is not None:
            scheduler.start()

    async def stop(self) -> None:
        """Stop Unix domain socket server and clean up socket and PID files."""
        if not self._running:
            return

        self._running = False
        self._shutdown_event.set()

        scheduler = getattr(self.router, "cord_scheduler", None)
        if scheduler is not None:
            with contextlib.suppress(Exception):
                await scheduler.stop()

        if self._server:
            self._server.close()
            for task in list(self._client_tasks):
                task.cancel()
            if self._client_tasks:
                await asyncio.gather(*list(self._client_tasks), return_exceptions=True)
            with contextlib.suppress(Exception):
                await self._server.wait_closed()
            self._server = None

        with contextlib.suppress(OSError):
            self.socket_path.unlink(missing_ok=True)

        with contextlib.suppress(Exception):
            loom = getattr(self.router, "loom", None)
            dispatcher = getattr(loom, "dispatcher", None)
            if dispatcher and hasattr(dispatcher, "zygote_pool"):
                dispatcher.zygote_pool.shutdown()

        self._remove_pid_file()

    def reload(self) -> dict[str, Any]:
        """Reload daemon catalog and refresh workers."""
        if hasattr(self.router, "reload"):
            return self.router.reload()
        return {"success": False, "error": "Router does not support reload"}

    async def serve_forever(self) -> None:
        """Run daemon until SIGINT, SIGTERM, or stop() is triggered."""
        loop = asyncio.get_running_loop()

        def _handle_signal() -> None:
            self._shutdown_event.set()

        def _handle_reload() -> None:
            self.reload()

        for sig in (signal.SIGINT, signal.SIGTERM):
            with contextlib.suppress(NotImplementedError, RuntimeError, ValueError):
                loop.add_signal_handler(sig, _handle_signal)

        with contextlib.suppress(NotImplementedError, RuntimeError, ValueError):
            loop.add_signal_handler(signal.SIGHUP, _handle_reload)

        await self.start()
        try:
            await self._shutdown_event.wait()
        finally:
            await self.stop()


def main() -> None:
    """Run daemon entry point from command line."""
    setup_logging()
    settings_store = File()
    skein = Skein(settings_store=settings_store, catalog=Memory.empty())
    loom = Loom(settings=settings_store)
    discovered = discover_yarns(search_paths=skein.get_search_paths())
    compiler = DefaultCompiler(settings_store=settings_store)
    catalog = compiler.compile(discovered.values(), all_yarns=discovered)
    skein.set_catalog(catalog)
    router = RequestRouter(
        catalog=catalog,
        skein=skein,
        loom=loom,
        services=RouterServices(settings_store=settings_store, compiler=compiler),
    )
    daemon = TextileDaemon(router=router)

    logger.info(
        "daemon_starting",
        socket_path=str(daemon.socket_path),
        pid_file=str(daemon.pid_file_path),
    )
    print("Starting Textile Daemon...")
    print(f"  Socket:   {daemon.socket_path}")
    print(f"  PID file: {daemon.pid_file_path}")
    try:
        asyncio.run(daemon.serve_forever())
    except KeyboardInterrupt:
        pass
    finally:
        logger.info("daemon_stopped")
        print("\nTextile Daemon stopped cleanly.")


if __name__ == "__main__":
    main()


__all__ = ["Daemon", "TextileDaemon", "main"]
