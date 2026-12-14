"""Unit tests for Yarn compilation, schema validation, crash recovery, and capability
overrides."""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from textile.core.loom import Loom, create_pipeline
from textile.core.loom.authorize import TOTP
from textile.core.loom.dispatch import Standard
from textile.core.settings import Memory as MemorySettings
from textile.core.skein import Skein, StrandCollisionError
from textile.core.skein.compiler import Default as SkeinCompiler

SAMPLE_PYDANTIC_SCHEMA = {
    "properties": {
        "message": {"type": "string", "description": "Message string"},
        "priority": {
            "type": "string",
            "enum": ["low", "high"],
            "description": "Priority",
        },
    },
    "required": ["message"],
}


def make_dummy_yarn() -> dict[str, Any]:
    schema = SAMPLE_PYDANTIC_SCHEMA
    return {
        "name": "dummy",
        "layer": 50,
        "strands": [
            {
                "name": "normal_tool",
                "description": "Normal tool",
                "handler": lambda **args: "normal_ok",
                "yarn_name": "dummy",
            },
            {
                "name": "isolated_tool",
                "description": "Isolated tool",
                "confirm": True,
                "handler": lambda x="", **args: f"isolated_{x}",
                "yarn_name": "dummy",
            },
            {
                "name": "crashing_tool",
                "description": "Crashing tool",
                "confirm": True,
                "handler": lambda **args: "crash",
                "yarn_name": "dummy",
            },
            {
                "name": "typed_tool",
                "description": "Typed tool",
                "handler": lambda count=0, mode="fast", **args: "typed_ok",
                "parameters": {
                    "count": {"type": "integer", "description": "Count"},
                    "mode": {
                        "type": "string",
                        "enum": ["fast", "slow"],
                        "description": "Mode",
                    },
                },
                "required": ["count"],
                "yarn_name": "dummy",
            },
            {
                "name": "pydantic_tool",
                "description": "Pydantic tool",
                "handler": lambda message="", priority="low", **args: (
                    f"pydantic_{message}_{priority}"
                ),
                "parameters": schema.get("properties", {}),
                "required": schema.get("required", []),
                "yarn_name": "dummy",
            },
        ],
    }


def make_low_cap_yarn() -> dict[str, Any]:
    return {
        "name": "low_cap_yarn",
        "layer": 10,
        "strands": [
            {
                "name": "low_app",
                "description": "Low App",
                "handler": lambda **args: "low_out",
                "capability": "test.launcher",
                "yarn_name": "low_cap_yarn",
            }
        ],
    }


def make_high_cap_yarn() -> dict[str, Any]:
    return {
        "name": "high_cap_yarn",
        "layer": 100,
        "strands": [
            {
                "name": "high_app",
                "description": "High App",
                "handler": lambda **args: "high_out",
                "capability": "test.launcher",
                "yarn_name": "high_cap_yarn",
            }
        ],
    }


@pytest.fixture
def dummy_catalog(compiler: SkeinCompiler):
    return compiler.compile([make_dummy_yarn()])


def test_yarns_loaded(dummy_catalog, memory_settings: MemorySettings) -> None:
    skein = Skein(settings_store=memory_settings, catalog=dummy_catalog)
    assert len(dummy_catalog.get_active_yarns()) > 0
    assert len(dummy_catalog.get_all_strands()) > 0
    assert skein.is_enabled("dummy")


@pytest.mark.asyncio
async def test_process_isolation_and_crash_recovery(
    dummy_catalog,
    totp_authorizer: TOTP,
) -> None:
    prod_loom = Loom(create_pipeline(authorizer=totp_authorizer, dispatcher=Standard()))

    normal_target = dummy_catalog.resolve("normal_tool")
    assert normal_target is not None
    assert await prod_loom.execute(normal_target) == "normal_ok"

    otp_code = totp_authorizer.get_current_code()
    isolated_target = dummy_catalog.resolve("isolated_tool")
    assert isolated_target is not None
    assert (
        await prod_loom.execute(isolated_target, args={"x": "val"}, otp=otp_code)
        == "isolated_val"
    )

    totp_authorizer.clear()
    crash_otp = totp_authorizer.get_current_code()

    class MockCrashRunner:
        async def execute(self, *args: Any, **kwargs: Any) -> str:
            return "Error: Process exited with code 11 (Worker process crashed abruptly. Host process preserved.)"

    crash_loom = Loom(
        create_pipeline(
            authorizer=totp_authorizer, dispatcher=Standard(runner=MockCrashRunner())
        )
    )
    crashing_target = dummy_catalog.resolve("crashing_tool")
    assert crashing_target is not None
    crash_res = await crash_loom.execute(crashing_target, otp=crash_otp)
    assert "crashed" in crash_res
    assert "Host process preserved" in crash_res


@pytest.mark.asyncio
async def test_strict_parameter_validation(dummy_catalog) -> None:
    loom = Loom()
    typed_target = dummy_catalog.resolve("typed_tool")
    assert typed_target is not None

    missing_res = await loom.execute(typed_target)
    assert "Validation Hint" in missing_res
    assert "missing in action" in missing_res

    enum_res = await loom.execute(
        typed_target, args={"count": 5, "mode": "invalid_mode"}
    )
    assert "Validation Hint" in enum_res
    assert "Available options" in enum_res

    valid_res = await loom.execute(typed_target, args={"count": 5, "mode": "fast"})
    assert valid_res == "typed_ok"


@pytest.mark.asyncio
async def test_pydantic_schema_validation(dummy_catalog) -> None:
    loom = Loom()
    pydantic_target = dummy_catalog.resolve("pydantic_tool")
    assert pydantic_target is not None

    res = await loom.execute(pydantic_target)
    assert "Validation Hint" in res
    assert "missing in action" in res

    res2 = await loom.execute(
        pydantic_target, args={"message": "hello", "priority": "invalid"}
    )
    assert "Validation Hint" in res2
    assert "Available options" in res2

    res3 = await loom.execute(
        pydantic_target, args={"message": "hello", "priority": "high"}
    )
    assert res3 == "pydantic_hello_high"


@pytest.mark.asyncio
async def test_capability_based_overrides(compiler: SkeinCompiler) -> None:
    p_low = make_low_cap_yarn()
    p_high = make_high_cap_yarn()
    catalog = compiler.compile([p_low, p_high])
    loom = Loom()

    low_strand = p_low["strands"][0]
    high_strand = p_high["strands"][0]

    is_over, active_p, cap = catalog.get_override_status(low_strand, p_low)
    assert is_over
    assert active_p == "high_cap_yarn"
    assert cap == "test.launcher"

    is_over_high, _, _ = catalog.get_override_status(high_strand, p_high)
    assert not is_over_high

    target = catalog.resolve("low_app")
    assert target is not None
    assert await loom.execute(target) == "high_out"


def test_name_collision_without_capability_raises(compiler: SkeinCompiler) -> None:
    pa = {
        "name": "nocap_a",
        "layer": 10,
        "strands": [{"name": "same_name", "description": "Same A"}],
    }
    pb = {
        "name": "nocap_b",
        "layer": 100,
        "strands": [{"name": "same_name", "description": "Same B"}],
    }
    with pytest.raises(StrandCollisionError):
        compiler.compile([pa, pb])


@given(
    layer_a=st.integers(min_value=1, max_value=200),
    layer_b=st.integers(min_value=1, max_value=200),
)
def test_capability_override_arbitrary_layers(layer_a: int, layer_b: int) -> None:
    assume(layer_a != layer_b)
    yarn_a = {
        "name": "yarn_a",
        "layer": layer_a,
        "strands": [{"name": "cap_a", "description": "A", "capability": "test.cap"}],
    }
    yarn_b = {
        "name": "yarn_b",
        "layer": layer_b,
        "strands": [{"name": "cap_b", "description": "B", "capability": "test.cap"}],
    }
    catalog = SkeinCompiler(settings_store=MemorySettings()).compile([yarn_a, yarn_b])
    expected_winner = "yarn_a" if layer_a > layer_b else "yarn_b"
    resolved = catalog.resolve("cap_a")
    assert resolved is not None
    assert resolved["yarn_name"] == expected_winner
