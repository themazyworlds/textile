"""
Textile Loom Cord Subprocess Runner - One-shot Landlock-sandboxed @cord executor.
"""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path
from typing import Any

import orjson

from textile.core.loom.cord.schedule.protocol import CordRunner


class SubprocessCordRunner(CordRunner):
    """Executes @cord checks as one-shot isolated .venv subprocesses (0 MB idle RAM)."""

    async def run_cord(
        self,
        cord: dict[str, Any],
        state: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Invoke `python -m needle cord <name> <location>` with state over stdin."""
        location = cord.get("location")
        if not location:
            raise ValueError(f"Cord '{cord.get('name')}' is missing yarn location")

        loc_path = Path(str(location)).resolve()
        yarn_dir = loc_path.parent if loc_path.is_file() else loc_path
        python_bin = yarn_dir / ".venv" / "bin" / "python"
        if not python_bin.is_file():
            raise FileNotFoundError(
                f"Isolated venv python not found for cord '{cord.get('name')}' "
                f"at '{python_bin}'"
            )

        cord_name = str(cord["name"])
        timeout = float(cord.get("timeout", 10.0))

        proc = await asyncio.create_subprocess_exec(
            str(python_bin),
            "-m",
            "needle",
            "cord",
            cord_name,
            str(loc_path),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(yarn_dir),
        )

        stdin_bytes = orjson.dumps({"state": state})
        try:
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(input=stdin_bytes), timeout=timeout
            )
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
            raise TimeoutError(
                f"Cord '{cord_name}' timed out after {timeout}s"
            ) from None

        if proc.returncode != 0:
            err_msg = stderr.decode(errors="replace").strip()
            raise RuntimeError(
                err_msg or f"Cord '{cord_name}' exited with code {proc.returncode}"
            )

        raw_out = stdout.strip()
        if not raw_out:
            return [], state

        payload = orjson.loads(raw_out)
        if not isinstance(payload, dict):
            raise TypeError(f"Cord '{cord_name}' returned non-object JSON payload")

        raw_events = payload.get("events") or []
        if not isinstance(raw_events, list):
            raise TypeError(f"Cord '{cord_name}' returned invalid events list")

        next_state = payload.get("state")
        updated_state = (
            dict(next_state) if isinstance(next_state, dict) else state.copy()
        )
        return [dict(e) for e in raw_events if isinstance(e, dict)], updated_state


__all__ = ["SubprocessCordRunner"]
