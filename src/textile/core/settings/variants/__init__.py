"""
textile.core.settings.variants - Concrete settings store implementations.
"""

from __future__ import annotations

from textile.core.settings.variants.file import (
    File,
    dumps_toml,
    generate_documented_toml,
)
from textile.core.settings.variants.memory import Memory

__all__ = [
    "File",
    "Memory",
    "dumps_toml",
    "generate_documented_toml",
]
