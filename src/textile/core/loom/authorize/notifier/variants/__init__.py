"""
textile.core.loom.authorize.notifier.variants - Notifier implementations.
"""

from __future__ import annotations

from textile.core.loom.authorize.notifier.variants.memory import Memory
from textile.core.loom.authorize.notifier.variants.null import Null
from textile.core.loom.authorize.notifier.variants.osd import DesktopOSD

__all__ = [
    "DesktopOSD",
    "Memory",
    "Null",
]
