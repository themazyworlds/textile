"""
Skein Protocol - Capability registration, status, and settings contract.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol, runtime_checkable

__all__ = [
    "SkeinMesh",
]


@runtime_checkable
class SkeinMesh(Protocol):
    """Contract for yarn enabling/disabling, capability routing, and configuration."""

    def is_enabled(self, yarn_name: str) -> bool:
        """Check if a yarn is currently enabled."""
        ...

    def enable_yarn(self, yarn_name: str) -> None:
        """Enable a yarn and persist the setting."""
        ...

    def disable_yarn(self, yarn_name: str) -> None:
        """Disable a yarn and persist the setting."""
        ...

    def get_config(self) -> dict[str, Any]:
        """Return active Skein capability and registry configuration."""
        ...

    def get_search_paths(self) -> list[Path]:
        """Return combined standard and custom search paths for yarns."""
        ...

    def get_layer_overrides(self) -> dict[str, int]:
        """Return configured layer priority overrides."""
        ...

    def get_capability_routes(self) -> dict[str, str]:
        """Return explicit capability routing rules."""
        ...
