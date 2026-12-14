"""
textile.core.skein.package.variants.default - Default Yarn package manager variant.
"""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import TYPE_CHECKING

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

if TYPE_CHECKING:
    from textile.core.skein.settings import SkeinSettings


class DefaultPackageManager(PackageManager):
    """Default implementation orchestrating package distribution and search path
    discovery."""

    def __init__(
        self,
        settings: SkeinSettings,
        installer: PackageInstaller | None = None,
    ) -> None:
        self.settings = settings
        self.installer: PackageInstaller = installer or GitInstaller()

    @property
    def search_paths(self) -> list[Path]:
        """Return search paths for yarns ordered by priority."""
        cfg = self.settings.load_skein_config()
        paths: list[Path] = []
        for p in cfg.get("search_paths", []):
            path_obj = Path(p).expanduser().resolve()
            if path_obj not in paths:
                paths.append(path_obj)
        return paths

    @property
    def primary_install_dir(self) -> Path:
        """Return default filesystem destination for new yarn installations."""
        return self.search_paths[0]

    async def install(
        self,
        repo_url: str,
        name: str | None = None,
        ref: str | None = None,
        target_dir: Path | None = None,
    ) -> InstallResult:
        """Install a Yarn package from a source into a yarn search directory."""
        dest = target_dir or self.primary_install_dir
        return await self.installer.install(
            source=repo_url,
            target_dir=dest,
            name=name,
            ref=ref,
        )

    async def uninstall(
        self,
        yarn_name: str,
    ) -> UninstallResult:
        """Remove an installed Yarn package."""
        clean_name = yarn_name.strip().removeprefix("textile-yarn-")
        for base_path in self.search_paths:
            candidate = base_path / clean_name
            if candidate.is_dir():
                try:
                    await asyncio.to_thread(shutil.rmtree, candidate)
                    return UninstallResult(success=True, yarn_name=clean_name)
                except OSError as e:
                    return UninstallResult(
                        success=False, yarn_name=clean_name, error=str(e)
                    )

        return UninstallResult(
            success=False,
            yarn_name=clean_name,
            error=f"Yarn '{clean_name}' was not found in any search path.",
        )

    async def _update_single_yarn(
        self, yarn_name: str, ref: str | None = None
    ) -> UpdateResult:
        clean_name = yarn_name.strip().removeprefix("textile-yarn-")
        for base_path in self.search_paths:
            candidate = base_path / clean_name
            if candidate.is_dir():
                return await self.installer.update(candidate, clean_name, ref=ref)

        return UpdateResult(
            success=False,
            yarn_name=clean_name,
            error=f"Yarn '{clean_name}' was not found in any search path.",
        )

    async def _update_all_yarns(self, ref: str | None = None) -> list[UpdateResult]:
        results: list[UpdateResult] = []
        for base_path in self.search_paths:
            if not base_path.is_dir():
                continue
            for entry in base_path.iterdir():
                if (
                    entry.is_dir()
                    and not entry.name.startswith((".", "_"))
                    and (entry / ".git").is_dir()
                ):
                    res = await self.installer.update(entry, entry.name, ref=ref)
                    results.append(res)
        return results

    async def update(
        self,
        yarn_name: str | None = None,
        ref: str | None = None,
    ) -> list[UpdateResult]:
        """Update one or all installed Git-managed Yarn packages."""
        if yarn_name:
            res = await self._update_single_yarn(yarn_name, ref)
            return [res]

        return await self._update_all_yarns(ref)

    async def list_installed(self) -> list[InstalledPackage]:
        """List all Yarn packages found across configured search paths."""
        packages: list[InstalledPackage] = []
        disabled_yarns = self.settings.load_disabled_yarns()
        seen_names: set[str] = set()

        for base_path in self.search_paths:
            if not base_path.is_dir():
                continue
            for entry in base_path.iterdir():
                if entry.name.startswith((".", "_")):
                    continue
                resolved = entry.resolve()
                if not resolved.is_dir():
                    continue

                yarn_name = resolved.name
                if yarn_name in seen_names:
                    continue
                seen_names.add(yarn_name)

                commit_sha, branch = self.installer.get_metadata(resolved)
                packages.append(
                    InstalledPackage(
                        yarn_name=yarn_name,
                        path=resolved,
                        commit_sha=commit_sha,
                        branch=branch,
                        is_enabled=(yarn_name not in disabled_yarns),
                    )
                )

        packages.sort(key=lambda p: p.yarn_name)
        return packages


__all__ = [
    "PackageManager",
]
