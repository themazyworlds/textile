"""
textile.core.skein.package - Yarn Package Lifecycle and Distribution Subsystem.
"""

from __future__ import annotations

from textile.core.skein.package.installer import (
    GitInstaller,
    PackageInstaller,
)
from textile.core.skein.package.models import (
    InstalledPackage,
    InstallResult,
    UninstallResult,
    UpdateResult,
)
from textile.core.skein.package.protocol import PackageManager
from textile.core.skein.package.provisioner import (
    Provisioner,
    UvProvisioner,
)
from textile.core.skein.package.variants.default import (
    DefaultPackageManager,
)
from textile.core.skein.package.verifier import (
    ManifestVerifier,
    NeedleManifestVerifier,
)

__all__ = [
    "DefaultPackageManager",
    "GitInstaller",
    "InstallResult",
    "InstalledPackage",
    "ManifestVerifier",
    "NeedleManifestVerifier",
    "PackageInstaller",
    "PackageManager",
    "Provisioner",
    "UninstallResult",
    "UpdateResult",
    "UvProvisioner",
]
