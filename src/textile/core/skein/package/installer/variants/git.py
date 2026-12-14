"""
textile.core.skein.package.installer.variants.git - Dulwich Git package installer.
"""

from __future__ import annotations

import asyncio
import contextlib
import shutil
import tomllib
import uuid
from pathlib import Path

import dulwich.errors
import dulwich.refs
import dulwich.repo as dulwich_repo
from dulwich import porcelain

from textile.core.skein.package.installer.protocol import PackageInstaller
from textile.core.skein.package.models import InstallResult, UpdateResult
from textile.core.skein.package.provisioner import Provisioner, UvProvisioner
from textile.core.skein.package.verifier import (
    ManifestVerifier,
    NeedleManifestVerifier,
)

DULWICH_ERRORS = (
    dulwich.errors.CommitError,
    dulwich.errors.GitProtocolError,
    dulwich.errors.HangupException,
    dulwich.errors.HookError,
    dulwich.errors.NotGitRepository,
    dulwich.errors.RefFormatError,
    dulwich.errors.SendPackError,
)

GIT_AND_FS_ERRORS = (*DULWICH_ERRORS, OSError, RuntimeError, ValueError)


def resolve_yarn_name(
    repo_url: str, explicit_name: str | None = None, yarn_dir: Path | None = None
) -> str:
    """Determine canonical yarn name from explicit override, pyproject.toml, or repo
    URL."""
    if explicit_name:
        return explicit_name.strip()

    if yarn_dir and (yarn_dir / "pyproject.toml").is_file():
        with (
            contextlib.suppress(*GIT_AND_FS_ERRORS),
            (yarn_dir / "pyproject.toml").open("rb") as f,
        ):
            data = tomllib.load(f)
            proj_name = data.get("project", {}).get("name")
            if proj_name:
                return str(proj_name).removeprefix("textile-yarn-")

    return (
        repo_url
        .rstrip("/")
        .split("/")[-1]
        .removesuffix(".git")
        .removeprefix("textile-yarn-")
    )


def _checkout_ref(repo: dulwich_repo.Repo, ref: str) -> None:
    """Reset repository HEAD to specified branch, tag, or commit ref."""
    ref_bytes = dulwich.refs.Ref(ref.encode())
    with contextlib.suppress(*GIT_AND_FS_ERRORS):
        all_refs = repo.get_refs()
        if ref_bytes in all_refs:
            porcelain.reset(repo, "hard", ref_bytes)
        else:
            peeled = repo.get_peeled(ref_bytes)
            target = peeled or ref_bytes
            porcelain.reset(repo, "hard", target)


class GitInstaller(PackageInstaller):
    """Git-based package installer using Dulwich for clone, pull, and commit pinning."""

    def __init__(
        self,
        provisioner: Provisioner | None = None,
        verifier: ManifestVerifier | None = None,
    ) -> None:
        self.provisioner: Provisioner = provisioner or UvProvisioner()
        self.verifier: ManifestVerifier = verifier or NeedleManifestVerifier()

    def get_metadata(self, yarn_dir: Path) -> tuple[str | None, str | None]:
        """Extract commit SHA and active branch from a local Git repository."""
        git_dir = yarn_dir / ".git"
        if not git_dir.exists():
            return None, None

        try:
            repo = dulwich_repo.Repo(str(yarn_dir))
            head = repo.head()
            commit_sha = head.decode("ascii") if isinstance(head, bytes) else str(head)
            sym = repo.refs.get_symrefs().get(dulwich.refs.Ref(b"HEAD"))
            branch = sym.decode("utf-8").removeprefix("refs/heads/") if sym else None
            return commit_sha, branch
        except GIT_AND_FS_ERRORS:
            return None, None

    def _clone_repo(
        self,
        repo_url: str,
        destination: Path,
        ref: str | None = None,
    ) -> tuple[str | None, str | None]:
        """Clone remote repository into destination directory using Dulwich."""
        branch_arg = ref.encode("utf-8") if ref else None
        repo = porcelain.clone(repo_url, str(destination), branch=branch_arg)

        if ref:
            _checkout_ref(repo, ref)

        head = repo.head()
        commit_sha = head.decode("ascii") if isinstance(head, bytes) else str(head)
        sym = repo.refs.get_symrefs().get(dulwich.refs.Ref(b"HEAD"))
        branch = sym.decode("utf-8").removeprefix("refs/heads/") if sym else None
        return commit_sha, branch

    def _pull_repo(
        self, yarn_dir: Path, ref: str | None = None
    ) -> tuple[str | None, str | None, bool]:
        """Pull latest changes from remote Git repository using Dulwich."""
        repo = dulwich_repo.Repo(str(yarn_dir))
        head_before = repo.head()
        prev_sha = (
            head_before.decode("ascii")
            if isinstance(head_before, bytes)
            else str(head_before)
        )

        porcelain.pull(repo)

        if ref:
            _checkout_ref(repo, ref)

        head_after = repo.head()
        new_sha = (
            head_after.decode("ascii")
            if isinstance(head_after, bytes)
            else str(head_after)
        )
        changed = prev_sha != new_sha
        return prev_sha, new_sha, changed

    def _sync_install(
        self,
        source: str,
        target_dir: Path,
        name: str | None = None,
        ref: str | None = None,
    ) -> InstallResult:
        target_dir.mkdir(parents=True, exist_ok=True)
        stage_id = uuid.uuid4().hex[:8]
        staging_path = target_dir / f".tmp_pkg_{stage_id}"
        committed = False

        try:
            commit_sha, _ = self._clone_repo(source, staging_path, ref=ref)
            yarn_name = resolve_yarn_name(
                source, explicit_name=name, yarn_dir=staging_path
            )
            final_path = target_dir / yarn_name

            if final_path.exists():
                return InstallResult(
                    success=False,
                    yarn_name=yarn_name,
                    error=f"A yarn named '{yarn_name}' already exists at {final_path}.",
                )

            self.provisioner.provision(staging_path)
            strands = self.verifier.verify(staging_path, yarn_name=yarn_name)

            staging_path.rename(final_path)
            committed = True

            return InstallResult(
                success=True,
                yarn_name=yarn_name,
                install_path=final_path,
                commit_sha=commit_sha,
                strands=strands,
            )
        except GIT_AND_FS_ERRORS as exc:
            return InstallResult(
                success=False,
                yarn_name=name or source,
                error=str(exc),
            )
        finally:
            if not committed and staging_path.exists():
                shutil.rmtree(staging_path, ignore_errors=True)

    def _sync_update(
        self,
        yarn_dir: Path,
        yarn_name: str,
        ref: str | None = None,
    ) -> UpdateResult:
        if not (yarn_dir / ".git").is_dir():
            return UpdateResult(
                success=False,
                yarn_name=yarn_name,
                error=f"Yarn at {yarn_dir} is not managed by a Git repository.",
            )

        try:
            prev_sha, new_sha, changed = self._pull_repo(yarn_dir, ref=ref)
            if changed:
                self.provisioner.provision(yarn_dir)

            strands = self.verifier.verify(yarn_dir, yarn_name=yarn_name)

            return UpdateResult(
                success=True,
                yarn_name=yarn_name,
                previous_commit=prev_sha,
                new_commit=new_sha,
                updated=changed,
                strands=strands,
            )
        except GIT_AND_FS_ERRORS as exc:
            return UpdateResult(
                success=False,
                yarn_name=yarn_name,
                error=str(exc),
            )

    async def install(
        self,
        source: str,
        target_dir: Path,
        name: str | None = None,
        ref: str | None = None,
    ) -> InstallResult:
        """Fetch, provision, and verify a yarn package into target_dir."""
        return await asyncio.to_thread(
            self._sync_install, source, target_dir, name, ref
        )

    async def update(
        self,
        yarn_dir: Path,
        yarn_name: str,
        ref: str | None = None,
    ) -> UpdateResult:
        """Pull updates, re-provision environment, and re-verify manifest."""
        return await asyncio.to_thread(self._sync_update, yarn_dir, yarn_name, ref)


__all__ = [
    "DULWICH_ERRORS",
    "GIT_AND_FS_ERRORS",
    "GitInstaller",
    "resolve_yarn_name",
]
