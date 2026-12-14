"""Unit tests for Per-Yarn Zygote pool and dispatch."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest

from textile.core.loom.dispatch.zygote import (
    ZygotePool,
    ZygoteRequest,
    resolve_python_version,
    resolve_site_packages,
)


@pytest.fixture
def zygote_pool(tmp_path: Path) -> Generator[ZygotePool]:
    pool = ZygotePool(base_dir=tmp_path / "zygotes")
    yield pool
    pool.shutdown()


def test_resolve_python_version_default(tmp_path: Path) -> None:
    assert resolve_python_version(tmp_path / "missing") == "3.15"


def test_resolve_python_version_from_cfg(tmp_path: Path) -> None:
    venv_dir = tmp_path / "dummy_yarn" / ".venv"
    venv_dir.mkdir(parents=True)
    (venv_dir / "pyvenv.cfg").write_text("version_info = 3.14.2\n", encoding="utf-8")

    assert resolve_python_version(tmp_path / "dummy_yarn") == "3.14"


def test_resolve_site_packages(tmp_path: Path) -> None:
    dummy_yarn = tmp_path / "dummy_yarn_site"
    site_pkg = dummy_yarn / ".venv" / "lib" / "python3.15" / "site-packages"
    site_pkg.mkdir(parents=True)

    resolved = resolve_site_packages(dummy_yarn, "3.15")
    assert resolved == site_pkg


@pytest.mark.asyncio
async def test_zygote_dispatch_hello_world(zygote_pool: ZygotePool) -> None:
    yarn_dir = Path(__file__).resolve().parents[3] / "textile-yarns" / "yarns" / "hello"
    python_bin = yarn_dir / ".venv" / "bin" / "python"
    if not python_bin.is_file():
        pytest.skip("Hello yarn venv not found")

    py_version = resolve_python_version(yarn_dir)
    site_packages = resolve_site_packages(yarn_dir, py_version)

    res = await zygote_pool.dispatch(
        ZygoteRequest(
            yarn_name="hello",
            python_bin=python_bin,
            yarn_path=yarn_dir / "hello.py",
            strand_name="hello_world",
            site_packages=site_packages,
            clean_args={},
            timeout=5.0,
        )
    )
    assert res == "hello world"
