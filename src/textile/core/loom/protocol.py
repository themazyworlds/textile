"""
Loom Protocol - Strand execution pipeline contract.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

__all__ = ["LoomEngine"]


@runtime_checkable
class LoomEngine(Protocol):
    """Contract for strand execution pipeline, validation, authorization, and
    dispatch."""

    async def execute(
        self,
        strand_info: dict[str, Any],
        args: dict[str, Any] | None = None,
        otp: str | None = None,
    ) -> str:
        """Execute a resolved capability target dictionary asynchronously through the
        pipeline."""
        ...
