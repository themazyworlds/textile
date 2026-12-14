"""
textile.core.skein.package.installer.protocol - Contract for package installation.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from textile.core.skein.package.models import InstallResult, UpdateResult


@runtime_checkable
class PackageInstaller(Protocol):
    """Contract for cloning/downloading, updating, and querying package metadata."""

    async def install(
        self,
        source: str,
        target_dir: Path,
        name: str | None = None,
        ref: str | None = None,
    ) -> InstallResult:
        """Fetch, provision, and verify a yarn package into target_dir."""
        ...

    async def update(
        self,
        yarn_dir: Path,
        yarn_name: str,
        ref: str | None = None,
    ) -> UpdateResult:
        """Pull updates, re-provision environment, and re-verify manifest."""
        ...

    def get_metadata(
        self,
        yarn_dir: Path,
    ) -> tuple[str | None, str | None]:
        """Return (commit_sha, branch_or_ref) for an installed package."""
        ...


__all__ = [
    "PackageInstaller",
]
