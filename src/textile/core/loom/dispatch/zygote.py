"""
textile.core.loom.dispatch.zygote - Per-Yarn warm Zygote process pool and IPC client.

Manages warm Python interpreter processes that fork sandboxed strand workers
on demand for 4ms latency.
"""

from __future__ import annotations

import asyncio
import contextlib
import socket
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import orjson
import platformdirs
import structlog

MIN_VERSION_PARTS: int = 2

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class ZygoteRequest:
    """Payload descriptor for dispatching a strand on a warm Zygote."""

    yarn_name: str
    python_bin: Path
    yarn_path: Path
    strand_name: str
    clean_args: dict[str, Any]
    timeout: float = 30.0
    site_packages: Path | None = None
    settings: dict[str, Any] | None = None


def resolve_python_version(yarn_dir: Path) -> str:
    """Extract major.minor Python version from .venv/pyvenv.cfg or fallback to
    default."""
    cfg_file = yarn_dir / ".venv" / "pyvenv.cfg"
    if cfg_file.is_file():
        with contextlib.suppress(OSError):
            for line in cfg_file.read_text(encoding="utf-8").splitlines():
                k, _, v = line.partition("=")
                k_clean = k.strip().lower()
                if k_clean in ("version_info", "version"):
                    parts = v.strip().split(".")
                    if len(parts) >= MIN_VERSION_PARTS:
                        return f"{parts[0]}.{parts[1]}"
    return "3.15"


def resolve_site_packages(yarn_dir: Path, py_version: str) -> Path | None:
    """Resolve site-packages directory inside yarn virtual environment."""
    candidate = yarn_dir / ".venv" / "lib" / f"python{py_version}" / "site-packages"
    return candidate if candidate.is_dir() else None


class ZygotePool:
    """Manages warm per-yarn Zygote worker processes for ultra-low latency execution."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self._base_dir = base_dir or (
            Path(platformdirs.user_runtime_dir("textile")) / "zygotes"
        )
        self._procs: dict[str, asyncio.subprocess.Process] = {}
        self._drain_tasks: dict[str, asyncio.Task[None]] = {}

    def get_socket_path(self, yarn_name: str) -> Path:
        """Return canonical Unix domain socket path for given yarn."""
        clean_name = yarn_name.replace("/", "_").replace(".", "_")
        return self._base_dir / f"zygote_{clean_name}.sock"

    async def _drain_stderr(self, yarn_name: str, stream: asyncio.StreamReader) -> None:
        """Asynchronously drain child process stderr and route through structured
        logger."""
        try:
            while line := await stream.readline():
                raw = line.decode(errors="replace").strip()
                if not raw:
                    continue
                try:
                    payload = orjson.loads(raw)
                    if isinstance(payload, dict) and "event" in payload:
                        evt = str(payload.pop("event"))
                        lvl = str(payload.pop("level", "info")).lower()
                        payload.pop("yarn", None)
                        payload.pop("strand", None)
                        log_fn = getattr(logger, lvl, logger.info)
                        log_fn(evt, **payload)
                        continue
                except (
                    orjson.JSONDecodeError,
                    TypeError,
                    KeyError,
                    ValueError,
                    UnicodeDecodeError,
                ):
                    pass
                logger.info("needle.log", yarn=yarn_name, message=raw)
        except asyncio.CancelledError, OSError:
            pass

    async def ensure_zygote(
        self, yarn_name: str, python_bin: Path, yarn_dir: Path
    ) -> Path:
        """Ensure a warm Zygote process is listening on Unix socket for specified
        yarn."""
        sock_path = self.get_socket_path(yarn_name)
        if self._is_socket_alive(sock_path):
            return sock_path

        self._base_dir.mkdir(parents=True, exist_ok=True)
        sock_path.unlink(missing_ok=True)

        logger.info(
            "textile.loom.dispatch.zygote.spawning",
            yarn=yarn_name,
            socket=str(sock_path),
        )
        proc = await asyncio.create_subprocess_exec(
            str(python_bin),
            "-m",
            "needle",
            "zygote",
            "--socket",
            str(sock_path),
            cwd=str(yarn_dir),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        self._procs[yarn_name] = proc
        if proc.stderr is not None:
            task = asyncio.create_task(self._drain_stderr(yarn_name, proc.stderr))
            self._drain_tasks[yarn_name] = task

        # Wait up to 1.5s for socket to become active
        for _ in range(30):
            await asyncio.sleep(0.05)
            if self._is_socket_alive(sock_path):
                return sock_path
            if proc.returncode is not None:
                raise RuntimeError(
                    f"Zygote process for yarn '{yarn_name}' failed to boot "
                    f"(exit code {proc.returncode})"
                )

        raise TimeoutError(
            f"Zygote for yarn '{yarn_name}' timed out binding socket {sock_path}"
        )

    def _is_socket_alive(self, sock_path: Path) -> bool:
        """Check if socket exists and accepts connections."""
        if not sock_path.is_socket():
            return False

        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            try:
                s.settimeout(0.1)
                s.connect(str(sock_path))
                return True
            except OSError:
                return False

    async def dispatch(self, request: ZygoteRequest) -> str:
        """Send execution payload to warm Zygote over Unix domain socket."""
        start_time = time.perf_counter()
        yarn_dir = (
            request.yarn_path.parent
            if request.yarn_path.is_file()
            else request.yarn_path
        )
        sock_path = await self.ensure_zygote(
            request.yarn_name, request.python_bin, yarn_dir
        )

        reader, writer = await asyncio.wait_for(
            asyncio.open_unix_connection(str(sock_path)),
            timeout=2.0,
        )

        req_payload = {
            "yarn_path": str(request.yarn_path),
            "strand_name": request.strand_name,
            "site_packages": (
                str(request.site_packages) if request.site_packages else ""
            ),
            "args": request.clean_args,
            "settings": request.settings or {},
        }

        try:
            writer.write(orjson.dumps(req_payload) + b"\n")
            await writer.drain()

            raw_line = await asyncio.wait_for(
                reader.readline(), timeout=request.timeout
            )
            elapsed_ms = (time.perf_counter() - start_time) * 1000.0
            if not raw_line:
                logger.error(
                    "textile.loom.dispatch.zygote.empty_response",
                    yarn=request.yarn_name,
                    duration_ms=round(elapsed_ms, 3),
                )
                return "Error: Empty response received from Zygote"

            resp = orjson.loads(raw_line)
            if "error" in resp:
                logger.warning(
                    "textile.loom.dispatch.zygote.failed",
                    yarn=request.yarn_name,
                    error=resp["error"],
                    duration_ms=round(elapsed_ms, 3),
                )
                return f"Error: {resp['error']}"
            logger.debug(
                "textile.loom.dispatch.zygote.completed",
                yarn=request.yarn_name,
                duration_ms=round(elapsed_ms, 3),
            )
            return str(resp.get("result", ""))
        finally:
            with contextlib.suppress(OSError):
                writer.close()
                await writer.wait_closed()

    def shutdown_yarn(self, yarn_name: str) -> None:
        """Terminate warm Zygote process for a specific yarn."""
        task = self._drain_tasks.pop(yarn_name, None)
        if task:
            task.cancel()
        proc = self._procs.pop(yarn_name, None)
        if proc:
            with contextlib.suppress(OSError, ProcessLookupError):
                proc.terminate()
        sock = self.get_socket_path(yarn_name)
        sock.unlink(missing_ok=True)

    def shutdown(self) -> None:
        """Terminate all warm Zygote processes and clean up socket files."""
        for yarn_name in list(self._procs.keys()):
            self.shutdown_yarn(yarn_name)


__all__ = [
    "ZygotePool",
    "ZygoteRequest",
    "resolve_python_version",
    "resolve_site_packages",
]
