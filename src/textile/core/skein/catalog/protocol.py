"""
Skein Catalog Protocol - Symbol table and capability resolution contract.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

__all__ = [
    "Catalog",
]


@runtime_checkable
class Catalog(Protocol):
    """Contract for precompiled symbol table and capability resolution."""

    def resolve(self, name: str) -> dict[str, Any] | None:
        """Resolve target strand bound to its canonical providing yarn in O(1)."""
        ...

    def get_strand(self, name: str) -> dict[str, Any] | None:
        """Resolve a strand dictionary by name."""
        ...

    def get_yarn_for_strand(self, strand_name: str) -> dict[str, Any] | None:
        """Resolve the providing yarn dictionary for a given strand name."""
        ...

    def get_yarn(self, name: str) -> dict[str, Any] | None:
        """Resolve an active or installed yarn by name."""
        ...

    def get_all_strands(self) -> list[dict[str, Any]]:
        """Return all active and available strands."""
        ...

    def get_all_cords(self) -> list[dict[str, Any]]:
        """Return all active scheduled cords."""
        ...

    def get_cord(self, name: str) -> dict[str, Any] | None:
        """Resolve a cord dictionary by canonical ('yarn.cord') or unique short name."""
        ...

    def get_all_yarns(self) -> dict[str, dict[str, Any]]:
        """Return dictionary mapping of all discovered yarns."""
        ...

    def get_active_yarns(self) -> dict[str, dict[str, Any]]:
        """Return dictionary mapping of active yarns."""
        ...

    def get_yarn_tree(self, is_enabled: Any = None) -> dict[str, list[dict[str, Any]]]:
        """Return hierarchical yarn tree grouped by layer."""
        ...

    def get_override_status(
        self,
        strand: dict[str, Any],
        yarn: dict[str, Any],
    ) -> tuple[bool, str | None, str | None]:
        """Return (is_overridden, active_provider_yarn_name, capability_name)."""
        ...
