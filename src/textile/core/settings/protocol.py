"""
textile.core.settings.protocol - Contract for engine and yarn settings persistence.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from textile.core.loom.settings import LoomSettings
from textile.core.skein.settings import SkeinSettings


@runtime_checkable
class Settings(LoomSettings, SkeinSettings, Protocol):
    """Unified contract for managing Textile engine and yarn settings."""


__all__ = [
    "Settings",
]
