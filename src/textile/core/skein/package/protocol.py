"""
textile.core.skein.package.protocol - Contract for Yarn package manager.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from textile.core.skein.package.models import (
    InstalledPackage,
    InstallResult,
    UninstallResult,
    UpdateResult,
)

if TYPE_CHECKING:
    from textile.core.skein.package.installer.protocol import PackageInstaller
    from textile.core.skein.settings import SkeinSettings


@runtime_checkable
class PackageManager(Protocol):
    """Contract for installing, uninstalling, updating, and querying Yarn packages."""

    settings: SkeinSettings
    installer: PackageInstaller

    @property
    def search_paths(self) -> list[Path]:
        """Return search paths for yarns ordered by priority."""
        ...

    @property
    def primary_install_dir(self) -> Path:
        """Return default filesystem destination for new yarn installations."""
        ...

    async def install(
        self,
        repo_url: str,
        name: str | None = None,
        ref: str | None = None,
        target_dir: Path | None = None,
    ) -> InstallResult:
        """Install a Yarn package from a source into a yarn search directory."""
        ...

    async def uninstall(
        self,
        yarn_name: str,
    ) -> UninstallResult:
        """Remove an installed Yarn package."""
        ...

    async def update(
        self,
        yarn_name: str | None = None,
        ref: str | None = None,
    ) -> list[UpdateResult]:
        """Update one or all installed Yarn packages."""
        ...

    async def list_installed(self) -> list[InstalledPackage]:
        """List all Yarn packages found across configured search paths."""
        ...


__all__ = [
    "PackageManager",
]
