"""
tests.unit.test_package_manager - Unit tests for Yarn package management protocols, variants, and engine.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from textile.core.settings.variants.memory import Memory as MemorySettings
from textile.core.skein.package import (
    DefaultPackageManager,
    GitInstaller,
    InstalledPackage,
    InstallResult,
    ManifestVerifier,
    NeedleManifestVerifier,
    PackageInstaller,
    PackageManager,
    Provisioner,
    UninstallResult,
    UpdateResult,
    UvProvisioner,
)


class DummyCustomInstaller(PackageInstaller):
    """Custom installer variant demonstrating protocol swappability."""

    def __init__(self) -> None:
        self.installed_sources: list[str] = []

    async def install(
        self,
        source: str,
        target_dir: Path,
        name: str | None = None,
        ref: str | None = None,
    ) -> InstallResult:
        _ = ref
        self.installed_sources.append(source)
        pkg_name = name or "dummy_pkg"
        install_dir = target_dir / pkg_name
        install_dir.mkdir(parents=True, exist_ok=True)
        return InstallResult(
            success=True,
            yarn_name=pkg_name,
            install_path=install_dir,
            commit_sha="custom123456",
            strands=["custom.strand"],
        )

    async def update(
        self,
        yarn_dir: Path,
        yarn_name: str,
        ref: str | None = None,
    ) -> UpdateResult:
        _ = (yarn_dir, ref)
        return UpdateResult(
            success=True,
            yarn_name=yarn_name,
            previous_commit="1111",
            new_commit="2222",
            updated=True,
            strands=["custom.strand"],
        )

    def get_metadata(self, yarn_dir: Path) -> tuple[str | None, str | None]:
        _ = yarn_dir
        return "custom123456", "main"


@pytest.fixture
def yarns_dir(tmp_path: Path) -> Path:
    d = tmp_path / "yarns"
    d.mkdir(parents=True, exist_ok=True)
    return d


@pytest.fixture
def custom_installer() -> DummyCustomInstaller:
    return DummyCustomInstaller()


@pytest.fixture
def package_manager(
    yarns_dir: Path, custom_installer: DummyCustomInstaller
) -> DefaultPackageManager:
    settings = MemorySettings(
        initial_skein={
            "search_paths": [str(yarns_dir)],
            "disabled_yarns": ["disabled_pkg"],
        }
    )
    return DefaultPackageManager(settings=settings, installer=custom_installer)


def test_protocol_conformance(
    package_manager: DefaultPackageManager,
    custom_installer: DummyCustomInstaller,
    yarns_dir: Path,
) -> None:
    assert isinstance(package_manager, PackageManager)
    assert isinstance(custom_installer, PackageInstaller)
    assert isinstance(GitInstaller(), PackageInstaller)
    assert isinstance(UvProvisioner(), Provisioner)
    assert isinstance(NeedleManifestVerifier(), ManifestVerifier)

    assert package_manager.search_paths == [yarns_dir]
    assert package_manager.primary_install_dir == yarns_dir


@pytest.mark.asyncio
async def test_swapped_installer_execution(
    package_manager: DefaultPackageManager,
    custom_installer: DummyCustomInstaller,
) -> None:
    res: InstallResult = await package_manager.install(
        repo_url="https://example.com/custom-yarn.git",
        name="my_custom_yarn",
    )
    assert res.success
    assert res.yarn_name == "my_custom_yarn"
    assert res.commit_sha == "custom123456"
    assert "https://example.com/custom-yarn.git" in custom_installer.installed_sources


@pytest.mark.asyncio
async def test_list_installed(
    package_manager: DefaultPackageManager,
    yarns_dir: Path,
) -> None:
    (yarns_dir / "pkg_one").mkdir()
    (yarns_dir / "disabled_pkg").mkdir()

    installed: list[InstalledPackage] = await package_manager.list_installed()
    names = [p.yarn_name for p in installed]
    assert "pkg_one" in names
    assert "disabled_pkg" in names

    one = next(p for p in installed if p.yarn_name == "pkg_one")
    disabled = next(p for p in installed if p.yarn_name == "disabled_pkg")
    assert one.is_enabled
    assert not disabled.is_enabled
    assert one.commit_sha == "custom123456"
    assert one.branch == "main"


@pytest.mark.asyncio
async def test_uninstall_success(
    package_manager: DefaultPackageManager,
    yarns_dir: Path,
) -> None:
    target = yarns_dir / "test_yarn"
    target.mkdir()
    assert target.is_dir()

    res: UninstallResult = await package_manager.uninstall("test_yarn")
    assert res.success
    assert res.yarn_name == "test_yarn"
    assert not target.exists()


@pytest.mark.asyncio
async def test_uninstall_not_found(package_manager: DefaultPackageManager) -> None:
    res: UninstallResult = await package_manager.uninstall("nonexistent")
    assert not res.success
    assert "not found" in str(res.error)


@pytest.mark.asyncio
async def test_update_single_yarn(
    package_manager: DefaultPackageManager,
    yarns_dir: Path,
) -> None:
    (yarns_dir / "target_pkg").mkdir()

    results: list[UpdateResult] = await package_manager.update(yarn_name="target_pkg")
    assert len(results) == 1
    assert results[0].updated
    assert results[0].new_commit == "2222"
