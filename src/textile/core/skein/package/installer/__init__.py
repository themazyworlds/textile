"""
textile.core.skein.package.installer - Package installation subsystem.
"""

from textile.core.skein.package.installer.protocol import PackageInstaller
from textile.core.skein.package.installer.variants.git import GitInstaller

__all__ = [
    "GitInstaller",
    "PackageInstaller",
]
