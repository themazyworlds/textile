"""
textile.core.skein.package.verifier.variants.needle - Needle-based manifest verifier.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import orjson

from textile.core.skein.package.verifier.protocol import ManifestVerifier


class NeedleManifestVerifier(ManifestVerifier):
    """Probes yarn capability manifest via out-of-process Needle CLI invocation."""

    def verify(
        self,
        yarn_dir: Path,
        yarn_name: str | None = None,
        timeout: float = 15.0,
    ) -> list[str]:
        """Execute python -m needle manifest inside yarn's .venv and return declared
        strands."""
        python_bin = yarn_dir / ".venv" / "bin" / "python"
        if not python_bin.is_file():
            raise RuntimeError(
                f"Virtual environment python binary not found: {python_bin}"
            )

        cmd = [str(python_bin), "-m", "needle", "manifest"]
        if yarn_name:
            target_file = yarn_dir / f"{yarn_name}.py"
            if target_file.is_file():
                cmd.append(str(target_file))

        res = subprocess.run(
            cmd,
            cwd=str(yarn_dir),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if res.returncode != 0:
            err = res.stderr.strip() or res.stdout.strip()
            raise RuntimeError(
                f"Yarn manifest probe failed with exit code {res.returncode}: {err}"
            )

        try:
            data = orjson.loads(res.stdout)
        except orjson.JSONDecodeError as e:
            raise RuntimeError(
                f"Failed to parse JSON manifest output from yarn: {e}"
            ) from e

        if not isinstance(data, dict):
            raise RuntimeError("Yarn manifest did not return a valid JSON object.")

        raw_strands: list[Any] = data.get("strands", [])
        strands: list[str] = []
        for s in raw_strands:
            if isinstance(s, dict) and "name" in s:
                strands.append(str(s["name"]))
            elif isinstance(s, str):
                strands.append(s)

        return strands


__all__ = [
    "NeedleManifestVerifier",
]
