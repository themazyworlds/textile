"""Loom Stage 2: Argument Validation Protocol."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

__all__ = ["Validator"]


@runtime_checkable
class Validator(Protocol):
    """Contract for validating and coercing strand arguments against schema."""

    def validate(
        self,
        strand: dict[str, Any],
        args: dict[str, Any],
    ) -> tuple[str | None, dict[str, Any]]:
        """Validate and coerce arguments.

        Returns (error_message, coerced_arguments).
        """
        ...
