"""Standard Dispatcher Strategy.

Executes in-memory handlers directly and dispatches external yarn strands to their
dedicated virtualenv via warm Zygotes or out-of-process `needle run`.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import orjson
import structlog

from textile.core.loom.context import TaskContext
from textile.core.loom.dispatch.protocol import Dispatcher
from textile.core.loom.dispatch.zygote import (
    ZygotePool,
    ZygoteRequest,
    resolve_python_version,
    resolve_site_packages,
)
from textile.core.loom.state import TaskState

if TYPE_CHECKING:
    from textile.core.loom.settings import LoomSettings

logger = structlog.get_logger(__name__)


def format_handler_result(res: Any) -> str:
    """Format handler return value into standard protocol string."""
    if res is None:
        return "Success"
    if isinstance(res, (dict, list)):
        return orjson.dumps(res).decode("utf-8")
    return str(res)


class Standard(Dispatcher):
    """Executes strands via direct in-process call or isolated out-of-process venv."""

    def __init__(
        self,
        runner: Any = None,
        zygote_pool: ZygotePool | None = None,
        settings: LoomSettings | None = None,
        *,
        default_timeout: float | None = None,
        max_timeout: float | None = None,
    ) -> None:
        self.runner = runner
        self.zygote_pool = zygote_pool or ZygotePool()
        self.settings = settings

        loom_cfg = settings.load_loom_config() if settings is not None else {}
        audit_cfg = loom_cfg.get("audit", {})

        self.default_timeout: float = (
            default_timeout if default_timeout is not None else 30.0
        )
        self.max_timeout: float | None = max_timeout
        self.audit_enabled: bool = bool(audit_cfg.get("enabled", False))
        self.audit_log_path: str = str(audit_cfg.get("log_path", ""))

    def _record_audit(
        self,
        strand_name: str,
        yarn_name: str,
        res_str: str,
        start_time: float,
    ) -> None:
        if not self.audit_enabled or not self.audit_log_path:
            return
        with contextlib.suppress(OSError):
            p = Path(self.audit_log_path).expanduser().resolve()
            p.parent.mkdir(parents=True, exist_ok=True)
            entry = {
                "timestamp": datetime.now(UTC).isoformat(),
                "strand": strand_name,
                "yarn": yarn_name,
                "duration_ms": round((time.time() - start_time) * 1000, 2),
                "success": not res_str.startswith("Error:"),
            }
            with p.open("ab") as f:
                f.write(orjson.dumps(entry) + b"\n")

    async def _dispatch_subprocess(
        self,
        python_bin: Path,
        loc: Path,
        strand_name: str,
        ctx: TaskContext,
        timeout: float,
    ) -> str:
        proc = await asyncio.create_subprocess_exec(
            str(python_bin),
            "-m",
            "needle",
            "run",
            strand_name,
            str(loc),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            proc.communicate(input=orjson.dumps(ctx.clean_args)),
            timeout=timeout,
        )
        if stderr_bytes:
            stderr_text = stderr_bytes.decode(errors="replace").strip()
            if stderr_text and proc.returncode == 0:
                logger.debug(
                    "needle.subprocess.log", strand=strand_name, message=stderr_text
                )
        if proc.returncode != 0:
            err_decoded = stderr_bytes.decode(errors="replace").strip()
            err_msg = err_decoded or f"Process exited with code {proc.returncode}"
            return f"Error: {err_msg}"
        return stdout_bytes.decode(errors="replace").strip()

    async def _dispatch_location(
        self,
        location: str,
        strand_name: str,
        ctx: TaskContext,
        timeout: float,
    ) -> str:
        loc = Path(location).resolve()
        yarn_dir = loc.parent if loc.is_file() else loc
        python_bin = yarn_dir / ".venv" / "bin" / "python"
        if not python_bin.is_file():
            raise FileNotFoundError(
                f"Yarn virtualenv not found at '{python_bin}'. "
                f"Run 'uv sync' in '{yarn_dir}'."
            )
        yarn_name = str(ctx.strand.get("yarn_name", yarn_dir.name))
        py_version = resolve_python_version(yarn_dir)
        site_packages = resolve_site_packages(yarn_dir, py_version)
        yarn_settings = ctx.strand.get("yarn_settings") or {}
        try:
            logger.debug(
                "textile.loom.dispatch.initiated",
                strand=strand_name,
                yarn=yarn_name,
                strategy="zygote",
            )
            return await self.zygote_pool.dispatch(
                ZygoteRequest(
                    yarn_name=yarn_name,
                    python_bin=python_bin,
                    yarn_path=loc,
                    strand_name=strand_name,
                    site_packages=site_packages,
                    clean_args=ctx.clean_args,
                    timeout=timeout,
                    settings=yarn_settings,
                )
            )
        except (OSError, RuntimeError, TimeoutError) as err:
            logger.warning(
                "textile.loom.dispatch.subprocess.fallback",
                strand=strand_name,
                yarn=yarn_name,
                reason=str(err),
            )
            return await self._dispatch_subprocess(
                python_bin, loc, strand_name, ctx, timeout
            )

    async def dispatch(self, ctx: TaskContext) -> str:
        if not ctx.strand:
            ctx.transition(TaskState.FAILED, "NEEDLE", "Missing strand for execution")
            return "Error: Missing strand execution context"

        strand_name = str(ctx.strand.get("name", ctx.strand_name))
        yarn_name = str(ctx.strand.get("yarn_name", "unknown"))
        strand_timeout = ctx.strand.get("timeout")
        timeout = (
            float(strand_timeout)
            if strand_timeout is not None
            else self.default_timeout
        )
        if self.max_timeout is not None and self.max_timeout > 0:
            timeout = min(timeout, self.max_timeout)
        location = ctx.strand.get("location")
        start_time = time.time()

        ctx.transition(
            TaskState.RUNNING, "NEEDLE", f"Executing handler on '{yarn_name}'"
        )

        try:
            if self.runner is not None and hasattr(self.runner, "execute"):
                res = await self.runner.execute(
                    ctx.strand,
                    None,
                    ctx.clean_args,
                    timeout=timeout,
                    workspace_writable=ctx.workspace_writable,
                )
                res_str = str(res)
            elif callable(ctx.strand.get("handler")):
                handler = ctx.strand["handler"]
                res = handler(**ctx.clean_args) if ctx.clean_args else handler()
                if inspect.iscoroutine(res):
                    res = await asyncio.wait_for(res, timeout=timeout)
                res_str = format_handler_result(res)
            elif location:
                res_str = await self._dispatch_location(
                    location, strand_name, ctx, timeout
                )
            else:
                res_str = (
                    f"Error: No execution handler or location for strand "
                    f"'{strand_name}'"
                )

            if res_str.startswith("Error: "):
                ctx.transition(TaskState.FAILED, "NEEDLE", f"Failed: {res_str[7:]}")
            else:
                ctx.transition(
                    TaskState.COMPLETED, "NEEDLE", "Handler completed successfully"
                )
            self._record_audit(strand_name, yarn_name, res_str, start_time)
            return res_str
        except (
            OSError,
            RuntimeError,
            ValueError,
            TypeError,
            KeyError,
            TimeoutError,
        ) as e:
            ctx.transition(TaskState.FAILED, "NEEDLE", f"Execution error: {e}")
            res_str = f"Error executing strand '{strand_name}': {e}"
            self._record_audit(strand_name, yarn_name, res_str, start_time)
            return res_str


__all__ = [
    "Standard",
    "format_handler_result",
]
