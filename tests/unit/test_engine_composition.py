"""Engine composition & dependency injection tests verifying swappable protocol
implementations."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pyotp
import pytest

from tests.conftest import DirectRunner
from textile.core.loom import Loom, LoomEngine, create_pipeline
from textile.core.loom.authorize import TOTP, Auto, Notifier, SecretStore
from textile.core.loom.context import TaskContext
from textile.core.loom.dispatch import Dispatcher, Runner, Standard
from textile.core.loom.validate import NoOp, Schema
from textile.core.settings import File, Settings, TextileSettings
from textile.core.settings import Memory as MemorySettings
from textile.core.skein import Memory as CatalogMemory
from textile.core.skein import Skein, SkeinMesh
from textile.core.skein.compiler import Default as DefaultCompiler


def _make_compute_yarn() -> dict[str, Any]:
    return {
        "name": "mock_compute",
        "layer": 50,
        "description": "Mock computational yarn",
        "strands": [
            {
                "name": "compute_square",
                "description": "Computes square of n",
                "handler": lambda args: str(int(args.get("n", 0)) ** 2),
                "parameters": {
                    "n": {"type": "integer", "description": "Input integer"}
                },
                "required": ["n"],
                "yarn_name": "mock_compute",
            }
        ],
    }


def test_protocol_conformance(memory_settings: MemorySettings) -> None:
    skein = Skein(settings_store=memory_settings, catalog=CatalogMemory.empty())
    loom = Loom()
    assert isinstance(skein, SkeinMesh)
    assert isinstance(loom, LoomEngine)


@pytest.mark.asyncio
async def test_isolated_engine_strand_execution(direct_runner: DirectRunner) -> None:
    catalog = DefaultCompiler().compile([_make_compute_yarn()])
    loom = Loom(create_pipeline(dispatcher=Standard(direct_runner)))

    target = catalog.resolve("compute_square")
    assert target is not None
    assert await loom.execute(target, args={"n": 7}) == "49"


@pytest.mark.asyncio
async def test_swappable_runner_injection() -> None:
    mock_runner = MagicMock(spec=Runner)
    mock_runner.execute = AsyncMock(return_value="mocked_runner_output")

    catalog = DefaultCompiler().compile([_make_compute_yarn()])
    loom = Loom(
        create_pipeline(
            validator=Schema(),
            authorizer=Auto(),
            dispatcher=Standard(mock_runner),
        )
    )
    target = catalog.resolve("compute_square")
    assert target is not None
    assert await loom.execute(target, args={"n": 3}) == "mocked_runner_output"
    mock_runner.execute.assert_called_once()


@pytest.mark.asyncio
async def test_loom_isolated_with_mock_strand(direct_runner: DirectRunner) -> None:
    mock_strand = {
        "name": "mock_pure_strand",
        "description": "Pure mock strand",
        "handler": lambda args: f"mock_res_{args.get('x', 0)}",
        "yarn_name": "mock_yarn",
    }
    loom = Loom(
        create_pipeline(
            validator=Schema(), authorizer=Auto(), dispatcher=Standard(direct_runner)
        )
    )
    assert await loom.execute(mock_strand, args={"x": 42}) == "mock_res_42"


def test_skein_isolated_with_memory_store() -> None:
    store = MemorySettings(
        initial_disabled={"disabled_dummy"},
        initial_settings={"mock_compute": {"threads": 4}},
    )
    assert isinstance(store, Settings)
    skein = Skein(settings_store=store, catalog=CatalogMemory.empty())

    assert not skein.is_enabled("disabled_dummy")
    assert skein.settings_store.load_settings().get("mock_compute") == {"threads": 4}

    catalog = DefaultCompiler().compile([_make_compute_yarn()])
    assert len(catalog.get_all_strands()) == 1


@pytest.mark.asyncio
async def test_loom_with_auto_authorizer_bypasses_2fa(
    direct_runner: DirectRunner,
) -> None:
    mutate_strand = {
        "name": "dangerous_action",
        "description": "Mutate action",
        "confirm": True,
        "handler": lambda: "action_done",
        "yarn_name": "test_yarn",
    }

    loom_strict = Loom(
        create_pipeline(
            validator=Schema(),
            authorizer=TOTP(notifier=MagicMock(spec=Notifier)),
            dispatcher=Standard(direct_runner),
        )
    )
    strict_res = await loom_strict.execute(mutate_strand)
    assert "Confirmation is required for 'dangerous_action'" in strict_res

    loom_auto = Loom(
        create_pipeline(
            validator=Schema(), authorizer=Auto(), dispatcher=Standard(direct_runner)
        )
    )
    assert await loom_auto.execute(mutate_strand) == "action_done"


@pytest.mark.asyncio
async def test_loom_with_noop_validator(direct_runner: DirectRunner) -> None:
    strand = {
        "name": "test_validator_strand",
        "description": "Testing validator",
        "parameters": {"count": {"type": "integer"}},
        "required": ["count"],
        "handler": lambda args: f"count_{args['count']}",
        "yarn_name": "test_yarn",
    }
    loom = Loom(
        create_pipeline(
            validator=NoOp(), authorizer=Auto(), dispatcher=Standard(direct_runner)
        )
    )
    assert (
        await loom.execute(strand, args={"count": "unvalidated_raw_string"})
        == "count_unvalidated_raw_string"
    )


@pytest.mark.asyncio
async def test_loom_with_swapped_dispatcher() -> None:
    strand = {
        "name": "test_dispatch_strand",
        "description": "Testing dispatcher",
        "handler": lambda: "default_output",
        "yarn_name": "test_yarn",
    }

    class CustomMockDispatcher(Dispatcher):
        async def dispatch(self, ctx: TaskContext) -> str:
            return f"custom_dispatched_{ctx.strand_name}"

    loom = Loom(
        create_pipeline(
            validator=Schema(), authorizer=Auto(), dispatcher=CustomMockDispatcher()
        )
    )
    assert await loom.execute(strand) == "custom_dispatched_test_dispatch_strand"


def test_authorizer_with_confirm_flag() -> None:
    authorizer = TOTP(notifier=MagicMock(spec=Notifier))

    passed, msg = authorizer.authorize({
        "name": "read_secret",
        "description": "Read",
        "confirm": True,
    })
    assert not passed
    assert "2FA Confirmation Required" in str(msg)

    passed, msg = authorizer.authorize({
        "name": "write_file",
        "description": "Write",
        "confirm": False,
    })
    assert passed
    assert msg is None


def test_skein_with_injected_compiler_and_catalog() -> None:
    test_strand = {
        "name": "di_strand",
        "description": "DI test",
        "yarn_name": "mock_compute",
    }
    catalog = CatalogMemory(
        _strands={"di_strand": test_strand},
        _yarns={"mock_compute": _make_compute_yarn()},
        _capabilities={},
        _overrides={},
    )
    store = MemorySettings()
    skein = Skein(settings_store=store, catalog=catalog)

    assert skein.settings_store is store
    assert skein.is_enabled("mock_compute")
    skein.disable_yarn("mock_compute")
    assert not skein.is_enabled("mock_compute")
    skein.enable_yarn("mock_compute")
    assert skein.is_enabled("mock_compute")

    resolved = catalog.resolve("di_strand")
    assert resolved is not None
    assert resolved["name"] == "di_strand"
    assert resolved["yarn_name"] == "mock_compute"


def test_totp_secret_store_injection() -> None:
    expected_token = pyotp.random_base32()

    class MockSecretStore(SecretStore):
        def __init__(self, token: str) -> None:
            self.token = token

        def get_secret(self) -> str:
            return self.token

        def set_secret(self, secret: str) -> None:
            self.token = secret

    store = MockSecretStore(expected_token)
    assert isinstance(store, SecretStore)

    authorizer = TOTP(notifier=MagicMock(spec=Notifier), secret_store=store)
    assert authorizer.secret == expected_token


def test_file_settings_store_skein_and_loom(tmp_path: Path) -> None:
    store = File(config_dir=tmp_path)
    assert isinstance(store, Settings)
    assert (tmp_path / "textile.toml").exists()

    skein_cfg = store.load_skein_config()
    assert skein_cfg["disabled_yarns"] == []
    assert skein_cfg["auto_reload_on_change"] is True

    loom_cfg = store.load_loom_config()
    assert loom_cfg["security"]["require_totp_for_all_mutations"] is False
    assert loom_cfg["dispatch"]["zygote_idle_timeout_seconds"] == 300.0

    skein_cfg["search_paths"] = ["/custom/yarns"]
    skein_cfg["layer_overrides"] = {"my_yarn": 80}
    store.save_skein_config(skein_cfg)
    assert store.load_skein_config()["search_paths"] == ["/custom/yarns"]
    assert store.load_skein_config()["layer_overrides"] == {"my_yarn": 80}

    loom_cfg["security"]["require_totp_for_all_mutations"] = True
    loom_cfg["dispatch"]["max_concurrent_workers"] = 32
    store.save_loom_config(loom_cfg)
    assert (
        store.load_loom_config()["security"]["require_totp_for_all_mutations"] is True
    )
    assert store.load_loom_config()["dispatch"]["max_concurrent_workers"] == 32

    store.save_settings({"sample_yarn": {"key": "val"}})
    assert (tmp_path / "yarns.toml").exists()
    assert store.load_settings()["sample_yarn"]["key"] == "val"


def test_textile_settings_pydantic_toml(tmp_path: Path) -> None:
    toml_file = tmp_path / "textile.toml"
    toml_file.write_text(
        '[skein]\ndisabled_yarns = ["yarn_x"]\nauto_reload_on_change = false\n\n'
        "[loom.security]\nrequire_totp_for_all_mutations = true\n",
        encoding="utf-8",
    )
    settings = TextileSettings.from_toml(toml_file)
    assert settings.skein.disabled_yarns == ["yarn_x"]
    assert not settings.skein.auto_reload_on_change
    assert settings.loom.security.require_totp_for_all_mutations


def test_skein_compiler_layer_overrides_and_routes() -> None:
    store = MemorySettings(
        initial_skein={
            "layer_overrides": {"yarn_low": 99},
            "capability_routes": {"system.info": "custom_info"},
        }
    )
    yarn_high = {
        "name": "yarn_high",
        "layer": 80,
        "strands": [
            {
                "name": "default_info",
                "capability": "system.info",
                "description": "Default info",
                "yarn_name": "yarn_high",
            }
        ],
    }
    yarn_low = {
        "name": "yarn_low",
        "layer": 10,
        "strands": [
            {
                "name": "custom_info",
                "capability": "system.info",
                "description": "Custom info",
                "yarn_name": "yarn_low",
            }
        ],
    }

    resolved = (
        DefaultCompiler(settings_store=store)
        .compile([yarn_high, yarn_low])
        .resolve("system.info")
    )
    assert resolved is not None
    assert resolved["name"] == "custom_info"
    assert resolved["yarn_name"] == "yarn_low"


@pytest.mark.asyncio
async def test_loom_settings_mutation_totp_and_strand_timeout() -> None:
    store = MemorySettings(
        initial_loom={"security": {"require_totp_for_all_mutations": True}}
    )

    mock_runner = MagicMock(spec=Runner)
    mock_runner.execute = AsyncMock(return_value="executed_successfully")

    dispatcher = Standard(runner=mock_runner, settings=store)
    authorizer = TOTP(notifier=MagicMock(spec=Notifier), settings=store)
    pipeline = create_pipeline(
        validator=Schema(), authorizer=authorizer, dispatcher=dispatcher, settings=store
    )
    loom = Loom(pipeline=pipeline, dispatcher=dispatcher, settings=store)

    mutating_strand = {
        "name": "write_config",
        "description": "Writes config",
        "write": ["/tmp/test.conf"],
        "confirm": False,
        "yarn_name": "core",
        "timeout": 100.0,
    }
    res = await loom.execute(mutating_strand)
    assert "Confirmation is required for 'write_config'" in res

    ctx = TaskContext.from_dict({
        "name": "read_action",
        "description": "Read",
        "yarn_name": "core",
        "timeout": 45.0,
    })
    await dispatcher.dispatch(ctx)
    assert mock_runner.execute.call_args[1].get("timeout") == 45.0


def test_skein_yarn_validation_on_enable_disable() -> None:
    store = MemorySettings()
    yarn = {
        "name": "hello",
        "layer": 50,
        "strands": [
            {
                "name": "hello_world",
                "description": "Hello world strand",
                "yarn_name": "hello",
            }
        ],
    }
    catalog = DefaultCompiler().compile([yarn])
    skein = Skein(settings_store=store, catalog=catalog)

    skein.disable_yarn("hello")
    assert not skein.is_enabled("hello")
    skein.enable_yarn("hello")
    assert skein.is_enabled("hello")

    with pytest.raises(ValueError, match="Yarn 'nonexistent_yarn' not found"):
        skein.disable_yarn("nonexistent_yarn")

    with pytest.raises(
        ValueError, match="'hello_world' is a strand on yarn 'hello', not a yarn name"
    ):
        skein.disable_yarn("hello_world")
