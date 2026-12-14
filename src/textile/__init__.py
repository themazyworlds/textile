"""Textile • Sovereign AI Subsystem & Desktop Intelligence Engine."""

from __future__ import annotations

from textile.core.loom import Loom
from textile.core.skein import DEFAULT_LAYER, Skein, StrandCollisionError

__version__ = "0.1.0"

__all__ = [
    "DEFAULT_LAYER",
    "Loom",
    "Skein",
    "StrandCollisionError",
    "__version__",
]
