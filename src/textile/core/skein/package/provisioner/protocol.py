"""
textile.core.skein.package.provisioner.protocol - Contract for environment provisioning.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable


@runtime_checkable
class Provisioner(Protocol):
    """Contract for provisioning isolated Python virtual environments for yarns."""

    def provision(self, yarn_dir: Path, timeout: float = 120.0) -> None:
        """Create isolated environment and install dependencies."""
        ...


__all__ = [
    "Provisioner",
]
