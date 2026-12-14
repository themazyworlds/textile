"""
textile.core.skein.package.verifier - Manifest verification subsystem.
"""

from textile.core.skein.package.verifier.protocol import ManifestVerifier
from textile.core.skein.package.verifier.variants.needle import NeedleManifestVerifier

__all__ = [
    "ManifestVerifier",
    "NeedleManifestVerifier",
]
