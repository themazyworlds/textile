"""No-Op Validator Strategy.

Bypasses validation and returns input arguments unmodified.
"""

from __future__ import annotations

from typing import Any

from textile.core.loom.validate.protocol import Validator


class NoOp(Validator):
    """Bypass validator returning input arguments unmodified."""

    def validate(
        self,
        strand: dict[str, Any],
        args: dict[str, Any],
    ) -> tuple[str | None, dict[str, Any]]:
        _ = strand
        return None, args.copy()


__all__ = [
    "NoOp",
]
