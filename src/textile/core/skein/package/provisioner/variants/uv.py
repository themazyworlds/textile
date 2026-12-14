"""
textile.core.skein.package.provisioner.variants.uv - Uv-based virtualenv provisioner.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from textile.core.skein.package.provisioner.protocol import Provisioner


class UvProvisioner(Provisioner):
    """Provisions isolated Python environments and installs yarn dependencies using
    uv."""

    def __init__(self, uv_binary_path: str | None = None) -> None:
        self._uv_bin = uv_binary_path or shutil.which("uv")

    def provision(self, yarn_dir: Path, timeout: float = 120.0) -> None:
        """Sync Yarn dependencies into isolated .venv using uv."""
        if not self._uv_bin:
            raise RuntimeError(
                "The 'uv' package manager executable was not found on system PATH."
            )

        res = subprocess.run(
            [self._uv_bin, "sync", "--directory", str(yarn_dir)],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if res.returncode != 0:
            err = res.stderr.strip() or res.stdout.strip()
            raise RuntimeError(f"Failed to sync yarn environment via uv: {err}")


__all__ = [
    "UvProvisioner",
]
