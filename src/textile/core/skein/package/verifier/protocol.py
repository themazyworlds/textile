"""
textile.core.skein.package.verifier.protocol - Contract for manifest verification.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable


@runtime_checkable
class ManifestVerifier(Protocol):
    """Contract for verifying yarn manifests and extracting declared strands."""

    def verify(
        self,
        yarn_dir: Path,
        yarn_name: str | None = None,
        timeout: float = 15.0,
    ) -> list[str]:
        """Probe the yarn inside its virtual environment and return strand names."""
        ...


__all__ = [
    "ManifestVerifier",
]
