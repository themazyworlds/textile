"""
textile.core.skein.package.models - Data models for Yarn package management lifecycle.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True, slots=True)
class InstallResult:
    """Outcome of a Yarn package installation attempt."""

    success: bool
    yarn_name: str
    install_path: Path | None = None
    commit_sha: str | None = None
    strands: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass(frozen=True, slots=True)
class UninstallResult:
    """Outcome of a Yarn package uninstallation attempt."""

    success: bool
    yarn_name: str
    error: str | None = None


@dataclass(frozen=True, slots=True)
class UpdateResult:
    """Outcome of a Yarn package update attempt."""

    success: bool
    yarn_name: str
    previous_commit: str | None = None
    new_commit: str | None = None
    updated: bool = False
    strands: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass(frozen=True, slots=True)
class InstalledPackage:
    """Representation of an installed Yarn package on disk."""

    yarn_name: str
    path: Path
    commit_sha: str | None = None
    branch: str | None = None
    strands: list[str] = field(default_factory=list)
    is_enabled: bool = True


__all__ = [
    "InstallResult",
    "InstalledPackage",
    "UninstallResult",
    "UpdateResult",
]
