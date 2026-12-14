"""Unit & Socket Integration tests for Textile Daemon, RequestRouter, and
UnixSocketClient."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any, cast

import orjson
import pytest
import pytest_asyncio
from hypothesis import given
from hypothesis import strategies as st

from tests.conftest import SocketTestClient
from textile.core.loom import Loom
from textile.core.settings import Memory as MemorySettings
from textile.core.skein import Skein
from textile.core.skein.compiler import Default as SkeinCompiler
from textile.core.skein.package import InstallResult, UninstallResult, UpdateResult
from textile.core.skein.package.installer.protocol import PackageInstaller
from textile.core.skein.package.models import InstalledPackage
from textile.core.skein.package.protocol import PackageManager
from textile.daemon.paths import (
    get_pid_file_path,
    get_primary_socket_path,
    get_runtime_dir,
)
from textile.daemon.protocol import Client, Daemon, Router
from textile.daemon.router import RequestRouter, RouterServices
from textile.daemon.server import TextileDaemon


@pytest.fixture
def core_yarn() -> dict[str, Any]:
    return {
        "name": "core",
        "layer": 50,
        "version": "1.0.0",
        "strands": [
            {
                "name": "textile_get_state",
                "description": "Return core daemon state",
                "handler": lambda: {"status": "healthy"},
                "net": False,
                "write": [],
                "read": [],
                "parameters": {},
                "yarn_name": "core",
            }
        ],
    }


@pytest.fixture
def socket_paths(tmp_path: Path) -> tuple[Path, Path]:
    return tmp_path / "textile.sock", tmp_path / "textile.pid"


@pytest.fixture
def router(core_yarn: dict[str, Any], memory_settings: MemorySettings) -> RequestRouter:
    compiler = SkeinCompiler(settings_store=memory_settings)
    catalog = compiler.compile([core_yarn], all_yarns={"core": core_yarn})
    skein = Skein(settings_store=memory_settings, catalog=catalog)
    return RequestRouter(
        catalog=catalog,
        skein=skein,
        loom=Loom(),
        services=RouterServices(settings_store=memory_settings, compiler=compiler),
    )


@pytest_asyncio.fixture
async def running_daemon(
    router: RequestRouter,
    socket_paths: tuple[Path, Path],
) -> AsyncGenerator[tuple[TextileDaemon, Path, RequestRouter]]:
    sock_path, pid_path = socket_paths
    daemon = TextileDaemon(router=router, socket_path=sock_path, pid_file_path=pid_path)
    await daemon.start()
    try:
        yield daemon, sock_path, router
    finally:
        if daemon.is_running:
            await daemon.stop()


def test_default_paths_resolution() -> None:
    r_dir = get_runtime_dir()
    assert r_dir.exists()
    assert str(get_primary_socket_path()).endswith("textile.sock")
    assert str(get_pid_file_path()).endswith("textile.pid")


def test_protocol_conformance(
    router: RequestRouter, socket_paths: tuple[Path, Path]
) -> None:
    sock_path, pid_path = socket_paths
    daemon = TextileDaemon(router=router, socket_path=sock_path, pid_file_path=pid_path)
    assert isinstance(daemon, Daemon)
    assert isinstance(daemon.router, Router)
    assert isinstance(SocketTestClient(socket_path=sock_path), Client)


@pytest.mark.asyncio
async def test_client_request(
    running_daemon: tuple[TextileDaemon, Path, RequestRouter],
) -> None:
    _, sock_path, _ = running_daemon
    client = SocketTestClient(socket_path=sock_path)
    assert await client.request("ping") == "pong"


@pytest.mark.asyncio
async def test_swappable_router_injection(socket_paths: tuple[Path, Path]) -> None:
    sock_path, pid_path = socket_paths

    class MockRouter(Router):
        async def dispatch(self, payload: dict[str, Any]) -> dict[str, Any]:
            return {"id": payload.get("id"), "success": True, "data": "custom_routed"}

        def reload(self) -> dict[str, Any]:
            return {"reloaded": True}

    daemon = TextileDaemon(
        router=MockRouter(), socket_path=sock_path, pid_file_path=pid_path
    )
    await daemon.start()
    try:
        reader, writer = await asyncio.open_unix_connection(str(sock_path))
        try:
            writer.write(b'{"id": 99, "action": "custom"}\n')
            await writer.drain()
            res = orjson.loads(await reader.readline())
            assert res["id"] == 99
            assert res["data"] == "custom_routed"
        finally:
            writer.close()
            await writer.wait_closed()
    finally:
        await daemon.stop()


@pytest.mark.asyncio
async def test_daemon_lifecycle(
    router: RequestRouter, socket_paths: tuple[Path, Path]
) -> None:
    sock_path, pid_path = socket_paths
    daemon = TextileDaemon(router=router, socket_path=sock_path, pid_file_path=pid_path)
    assert not daemon.is_running

    await daemon.start()
    assert daemon.is_running
    assert sock_path.exists()
    assert pid_path.exists()
    assert int(pid_path.read_text(encoding="utf-8").strip()) > 0

    await daemon.stop()
    assert not daemon.is_running
    assert not sock_path.exists()
    assert not pid_path.exists()


@pytest.mark.asyncio
async def test_primary_socket_ping_status_and_invalid_json(
    running_daemon: tuple[TextileDaemon, Path, RequestRouter],
) -> None:
    _, sock_path, _ = running_daemon
    reader, writer = await asyncio.open_unix_connection(str(sock_path))
    try:
        writer.write(b'{"id": 42, "action": "ping"}\n')
        await writer.drain()
        res = orjson.loads(await reader.readline())
        assert res["id"] == 42
        assert res["success"]
        assert res["data"] == "pong"

        writer.write(b'{"id": 43, "action": "daemon.status"}\n')
        await writer.drain()
        res2 = orjson.loads(await reader.readline())
        assert res2["id"] == 43
        assert res2["success"]
        assert res2["data"]["running"] is True
        assert res2["data"]["primary_socket"] == str(sock_path)

        writer.write(b"not-a-valid-json\n")
        await writer.drain()
        err_res = orjson.loads(await reader.readline())
        assert not err_res["success"]
        assert "Invalid JSON" in err_res["error"]
    finally:
        writer.close()
        await writer.wait_closed()


@pytest.mark.asyncio
async def test_stale_socket_cleanup(
    router: RequestRouter, socket_paths: tuple[Path, Path]
) -> None:
    sock_path, pid_path = socket_paths
    sock_path.touch()
    assert sock_path.exists()

    daemon = TextileDaemon(router=router, socket_path=sock_path, pid_file_path=pid_path)
    await daemon.start()
    try:
        assert daemon.is_running
        assert sock_path.exists()
        _, writer = await asyncio.open_unix_connection(str(sock_path))
        writer.close()
        await writer.wait_closed()
    finally:
        await daemon.stop()


@pytest.mark.asyncio
async def test_multiple_daemon_collision_fails(
    running_daemon: tuple[TextileDaemon, Path, RequestRouter],
    socket_paths: tuple[Path, Path],
) -> None:
    _, _, router = running_daemon
    sock_path, pid_path = socket_paths
    daemon2 = TextileDaemon(
        router=router, socket_path=sock_path, pid_file_path=pid_path
    )
    with pytest.raises(
        RuntimeError, match="Another Textile daemon is actively running"
    ):
        await daemon2.start()


async def _query(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter, req: dict[str, Any]
) -> dict[str, Any]:
    writer.write(orjson.dumps(req) + b"\n")
    await writer.drain()
    return orjson.loads(await reader.readline())


@pytest.mark.asyncio
async def test_rpc_router_strands_and_execution(
    running_daemon: tuple[TextileDaemon, Path, RequestRouter],
) -> None:
    _, sock_path, _ = running_daemon
    reader, writer = await asyncio.open_unix_connection(str(sock_path))
    try:
        res = await _query(reader, writer, {"id": 1, "action": "strands.count"})
        assert res["success"]
        assert res["data"]["total"] > 0

        res = await _query(reader, writer, {"id": 2, "action": "strands.list"})
        assert res["success"]
        assert isinstance(res["data"], list)

        res = await _query(
            reader,
            writer,
            {"id": 3, "action": "strands.get", "name": "textile_get_state"},
        )
        assert res["success"]
        assert res["data"]["name"] == "textile_get_state"

        res = await _query(
            reader,
            writer,
            {
                "id": 4,
                "action": "strands.call",
                "name": "textile_get_state",
                "args": {},
            },
        )
        assert res["success"]
        assert res["data"]["success"]
        assert res["data"]["data"]["status"] == "healthy"
    finally:
        writer.close()
        await writer.wait_closed()


@pytest.mark.asyncio
async def test_rpc_router_yarns_security_and_validation(
    running_daemon: tuple[TextileDaemon, Path, RequestRouter],
) -> None:
    _, sock_path, _ = running_daemon
    reader, writer = await asyncio.open_unix_connection(str(sock_path))
    try:
        res = await _query(reader, writer, {"action": "yarns.count"})
        assert res["success"]
        assert res["data"]["total"] > 0

        res = await _query(reader, writer, {"action": "yarns.list"})
        assert res["success"]
        assert any(y["name"] == "core" for y in res["data"])

        res = await _query(reader, writer, {"action": "yarns.get", "name": "core"})
        assert res["success"]
        assert res["data"]["name"] == "core"

        res = await _query(reader, writer, {"action": "system.status"})
        assert res["success"]
        assert "strands" in res["data"]
        assert "yarns" in res["data"]

        code_res = await _query(reader, writer, {"action": "security.totp_code"})
        assert code_res["success"]
        code = code_res["data"]["code"]
        assert len(code) == 6

        policy_res = await _query(
            reader,
            writer,
            {"action": "security.check_policy", "strand_name": "textile_get_state"},
        )
        assert policy_res["success"]
        assert policy_res["data"]["allowed"]

        verify_res = await _query(
            reader, writer, {"action": "security.verify_totp", "code": code}
        )
        assert verify_res["success"]
        assert verify_res["data"]["valid"]

        skein_get = await _query(reader, writer, {"action": "skein.settings.get"})
        assert skein_get["success"]
        assert "disabled_yarns" in skein_get["data"]

        skein_set = await _query(
            reader,
            writer,
            {
                "action": "skein.settings.set",
                "config": {"search_paths": ["/tmp/extra_yarns"]},
            },
        )
        assert skein_set["success"]
        assert skein_set["data"]["config"]["search_paths"] == ["/tmp/extra_yarns"]

        loom_get = await _query(reader, writer, {"action": "loom.settings.get"})
        assert loom_get["success"]
        assert "security" in loom_get["data"]

        loom_set = await _query(
            reader,
            writer,
            {
                "action": "loom.settings.set",
                "config": {"security": {"require_totp_for_all_mutations": True}},
            },
        )
        assert loom_set["success"]
        assert (
            loom_set["data"]["config"]["security"]["require_totp_for_all_mutations"]
            is True
        )

        err_get = await _query(reader, writer, {"action": "strands.get"})
        assert not err_get["success"]
        assert "Missing required parameter 'name'" in err_get["error"]

        err_call = await _query(reader, writer, {"action": "strands.call"})
        assert not err_call["success"]
        assert "Missing required parameter 'name' or 'strand'" in err_call["error"]

        err_settings = await _query(
            reader,
            writer,
            {"action": "yarns.settings.set", "name": "core", "settings": "not_a_dict"},
        )
        assert not err_settings["success"]
        assert "Parameter 'settings' must be a dictionary" in err_settings["error"]

        err_totp = await _query(reader, writer, {"action": "security.verify_totp"})
        assert not err_totp["success"]
        assert "Missing required parameter 'code'" in err_totp["error"]

        err_policy = await _query(reader, writer, {"action": "security.check_policy"})
        assert not err_policy["success"]
        assert "Missing required parameter 'strand_name'" in err_policy["error"]
    finally:
        writer.close()
        await writer.wait_closed()


@pytest.mark.asyncio
async def test_yarn_disable_and_enable_evicts_strands(
    running_daemon: tuple[TextileDaemon, Path, RequestRouter],
) -> None:
    _, sock_path, _ = running_daemon
    reader, writer = await asyncio.open_unix_connection(str(sock_path))
    try:
        call1 = await _query(
            reader, writer, {"action": "strands.call", "name": "textile_get_state"}
        )
        assert call1["success"]
        assert call1["data"]["success"]

        dis_res = await _query(
            reader, writer, {"action": "yarns.disable", "name": "core"}
        )
        assert dis_res["success"]
        assert not dis_res["data"]["enabled"]

        call2 = await _query(
            reader, writer, {"action": "strands.call", "name": "textile_get_state"}
        )
        assert not call2["data"]["success"]
        assert "not found or no provider yarn is enabled" in call2["data"]["error"]

        en_res = await _query(
            reader, writer, {"action": "yarns.enable", "name": "core"}
        )
        assert en_res["success"]
        assert en_res["data"]["enabled"]

        call3 = await _query(
            reader, writer, {"action": "strands.call", "name": "textile_get_state"}
        )
        assert call3["success"]
        assert call3["data"]["success"]
    finally:
        writer.close()
        await writer.wait_closed()


class _StubPackageManager(PackageManager):
    """In-memory PackageManager test double for RPC router tests."""

    def __init__(self, settings: MemorySettings) -> None:
        self.settings = settings
        self.installer: PackageInstaller = cast(PackageInstaller, None)

    @property
    def search_paths(self) -> list[Path]:
        return []

    @property
    def primary_install_dir(self) -> Path:
        return Path()

    async def install(
        self,
        repo_url: str,
        name: str | None = None,
        ref: str | None = None,
        target_dir: Path | None = None,
    ) -> InstallResult:
        _ = (repo_url, ref, target_dir)
        return InstallResult(
            success=True,
            yarn_name=name or "test_pkg",
            install_path=Path("/tmp/test_pkg"),
            commit_sha="123456",
            strands=["strand_1"],
        )

    async def uninstall(self, yarn_name: str) -> UninstallResult:
        return UninstallResult(success=True, yarn_name=yarn_name)

    async def update(
        self,
        yarn_name: str | None = None,
        ref: str | None = None,
    ) -> list[UpdateResult]:
        _ = ref
        return [
            UpdateResult(success=True, yarn_name=yarn_name or "test_pkg", updated=True)
        ]

    async def list_installed(self) -> list[InstalledPackage]:
        return []


@pytest.mark.asyncio
async def test_yarns_package_manager_actions(
    core_yarn: dict[str, Any],
    memory_settings: MemorySettings,
    socket_paths: tuple[Path, Path],
) -> None:
    compiler = SkeinCompiler(settings_store=memory_settings)
    catalog = compiler.compile([core_yarn], all_yarns={"core": core_yarn})
    skein = Skein(settings_store=memory_settings, catalog=catalog)
    custom_router = RequestRouter(
        catalog=catalog,
        skein=skein,
        loom=Loom(),
        services=RouterServices(
            settings_store=memory_settings,
            compiler=compiler,
            package_manager=_StubPackageManager(memory_settings),
        ),
    )
    sock_path, pid_path = socket_paths
    daemon = TextileDaemon(
        router=custom_router, socket_path=sock_path, pid_file_path=pid_path
    )
    await daemon.start()
    try:
        reader, writer = await asyncio.open_unix_connection(str(sock_path))
        try:
            list_res = await _query(reader, writer, {"action": "yarns.list_installed"})
            assert list_res["success"]
            assert isinstance(list_res["data"], list)

            inst_res = await _query(
                reader,
                writer,
                {
                    "action": "yarns.install",
                    "params": {
                        "repo_url": "https://github.com/example/pkg.git",
                        "name": "test_pkg",
                    },
                },
            )
            assert inst_res["success"]
            assert inst_res["data"]["success"]
            assert inst_res["data"]["yarn_name"] == "test_pkg"

            up_res = await _query(
                reader,
                writer,
                {"action": "yarns.update", "params": {"name": "test_pkg"}},
            )
            assert up_res["success"]
            assert len(up_res["data"]["results"]) == 1
            assert up_res["data"]["results"][0]["updated"]

            uninst_res = await _query(
                reader,
                writer,
                {"action": "yarns.uninstall", "params": {"name": "test_pkg"}},
            )
            assert uninst_res["success"]
            assert uninst_res["data"]["success"]
        finally:
            writer.close()
            await writer.wait_closed()
    finally:
        await daemon.stop()


@given(
    action=st.text(max_size=30).filter(
        lambda s: not s.startswith(("daemon.", "strands.", "yarns.", "cords."))
    ),
    params=st.dictionaries(
        st.text(max_size=10),
        st.one_of(st.none(), st.integers(), st.text(max_size=20)),
        max_size=4,
    ),
)
def test_router_rejects_arbitrary_unknown_actions(
    action: str, params: dict[str, Any]
) -> None:
    settings = MemorySettings()
    compiler = SkeinCompiler(settings_store=settings)
    catalog = compiler.compile([], all_yarns={})
    skein = Skein(settings_store=settings, catalog=catalog)
    custom_router = RequestRouter(
        catalog=catalog,
        skein=skein,
        loom=Loom(),
        services=RouterServices(settings_store=settings, compiler=compiler),
    )
    res = asyncio.run(custom_router.dispatch({"action": action, "params": params}))
    assert res["success"] is False
    assert "error" in res
