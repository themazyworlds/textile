"""
Skein Compiler Protocol - Active yarn compilation contract.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Protocol, runtime_checkable

from textile.core.skein.catalog.protocol import Catalog

__all__ = [
    "Compiler",
]


@runtime_checkable
class Compiler(Protocol):
    """Contract for compiling a collection of active yarn dictionaries into a symbol
    catalog."""

    def compile(
        self,
        active_yarns: Iterable[dict[str, Any]],
        all_yarns: dict[str, dict[str, Any]] | None = None,
    ) -> Catalog:
        """Compile yarn dictionaries into a resolved catalog."""
        ...
