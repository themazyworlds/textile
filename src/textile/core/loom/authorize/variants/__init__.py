"""
textile.core.loom.authorize.variants - Authorizer strategies.
"""

from __future__ import annotations

from textile.core.loom.authorize.variants.auto import Auto
from textile.core.loom.authorize.variants.totp import TOTP

__all__ = [
    "TOTP",
    "Auto",
]
