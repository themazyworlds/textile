"""
Textile Skein Catalog - Immutable in-memory symbol table.

Provides capability resolution indexing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from textile.core.skein.catalog.protocol import Catalog


@dataclass(frozen=True, slots=True)
class Memory(Catalog):
    """Precompiled immutable symbol table mapping strands, capabilities, and yarns."""

    _strands: dict[str, dict[str, Any]] = field(default_factory=dict)
    _cords: dict[str, dict[str, Any]] = field(default_factory=dict)
    _yarns: dict[str, dict[str, Any]] = field(default_factory=dict)
    _active_yarns: dict[str, dict[str, Any]] = field(default_factory=dict)
    _capabilities: dict[str, dict[str, Any]] = field(default_factory=dict)
    _overrides: dict[str, tuple[str, str]] = field(default_factory=dict)

    @classmethod
    def empty(cls) -> Memory:
        """Create an empty catalog."""
        return cls(
            _strands={},
            _cords={},
            _yarns={},
            _active_yarns={},
            _capabilities={},
            _overrides={},
        )

    def resolve(self, name: str) -> dict[str, Any] | None:
        """Resolve target strand by direct name or capability in O(1)."""
        return self._strands.get(name) or self._capabilities.get(name)

    def get_strand(self, name: str) -> dict[str, Any] | None:
        """Resolve a strand dictionary by name."""
        return self._strands.get(name)

    def get_yarn_for_strand(self, strand_name: str) -> dict[str, Any] | None:
        """Resolve the providing yarn dictionary for a given strand name."""
        strand_dict = self.resolve(strand_name)
        if not strand_dict:
            return None
        yarn_name = strand_dict.get("yarn_name")
        return self._yarns.get(yarn_name) if yarn_name else None

    def get_yarn(self, name: str) -> dict[str, Any] | None:
        """Resolve an active or installed yarn by name."""
        return self._yarns.get(name)

    def get_all_strands(self) -> list[dict[str, Any]]:
        """Return all active and available strands."""
        return list(self._strands.values())

    def get_all_cords(self) -> list[dict[str, Any]]:
        """Return all active scheduled cords."""
        return list(self._cords.values())

    def get_cord(self, name: str) -> dict[str, Any] | None:
        """Resolve a cord dictionary by canonical ('yarn.cord') or unique short name."""
        if name in self._cords:
            return self._cords[name]
        matches = [c for c in self._cords.values() if c.get("name") == name]
        return matches[0] if len(matches) == 1 else None

    def get_all_yarns(self) -> dict[str, dict[str, Any]]:
        """Return dictionary mapping of all discovered yarns."""
        return self._yarns.copy()

    def get_active_yarns(self) -> dict[str, dict[str, Any]]:
        """Return dictionary mapping of active yarns."""
        return (self._active_yarns or self._yarns).copy()

    def get_yarn_tree(self, is_enabled: Any = None) -> dict[str, list[dict[str, Any]]]:
        """Return hierarchical yarn tree grouped by layer."""
        tree: dict[str, list[dict[str, Any]]] = {}
        for yarn_name, yarn in self._yarns.items():
            if callable(is_enabled):
                enabled = is_enabled(yarn_name)
            elif self._active_yarns:
                enabled = yarn_name in self._active_yarns
            else:
                enabled = True
            layer_key = str(yarn.get("layer", 50))
            raw_strands = yarn.get("strands") or []
            strands_list = [
                s.get("name") if isinstance(s, dict) else str(s) for s in raw_strands
            ]
            tree.setdefault(layer_key, []).append({
                "name": yarn_name,
                "enabled": enabled,
                "strands": strands_list,
            })
        return tree

    def get_override_status(
        self,
        strand: dict[str, Any],
        yarn: dict[str, Any],
    ) -> tuple[bool, str | None, str | None]:
        """Return (is_overridden, active_provider_yarn_name, capability_name)."""
        s_name = str(strand.get("name", ""))
        cap = strand.get("capability")
        if s_name in self._overrides:
            active_yarn, _ = self._overrides[s_name]
            return (active_yarn != yarn.get("name"), active_yarn, cap)
        return (False, None, cap)

    @property
    def overrides(self) -> dict[str, tuple[str, str]]:
        return self._overrides.copy()


__all__ = [
    "Memory",
]
