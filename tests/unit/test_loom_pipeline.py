"""Unit tests for Textile Loom FSM, Middleware Pipeline, and execution."""

from typing import Any, cast

import pytest
from hypothesis import given
from hypothesis import strategies as st

from textile.core.loom import Loom
from textile.core.loom.context import TaskContext, build_pipeline
from textile.core.loom.state import ALLOWED_TRANSITIONS, TaskState
from textile.core.loom.validate import Schema
from textile.core.skein.compiler import Default as SkeinCompiler


def test_task_state_enum_and_transitions():
    assert TaskState.PENDING == "PENDING"
    assert TaskState.RESOLVED == "RESOLVED"
    assert TaskState.VALIDATING == "VALIDATING"
    assert TaskState.VALIDATED == "VALIDATED"
    assert TaskState.CHALLENGED == "CHALLENGED"
    assert TaskState.AUTHORIZED == "AUTHORIZED"
    assert TaskState.RUNNING == "RUNNING"
    assert TaskState.COMPLETED == "COMPLETED"
    assert TaskState.FAILED == "FAILED"
    assert TaskState.CANCELLED == "CANCELLED"

    assert TaskState.RESOLVED in ALLOWED_TRANSITIONS[TaskState.PENDING]
    assert TaskState.FAILED in ALLOWED_TRANSITIONS[TaskState.PENDING]
    assert TaskState.COMPLETED in ALLOWED_TRANSITIONS[TaskState.RUNNING]


def test_task_context_transition_rules():
    ctx = TaskContext(strand_name="test_strand", args={})
    ctx.state = TaskState.PENDING

    # Valid transition PENDING -> RESOLVED
    assert ctx.transition(TaskState.RESOLVED, "SKEIN", "Resolved target") is True
    assert ctx.state == TaskState.RESOLVED

    # Invalid transition RESOLVED -> COMPLETED (must go through VALIDATING/VALIDATED/etc)
    assert ctx.transition(TaskState.COMPLETED) is False
    assert ctx.state == TaskState.RESOLVED
    assert ctx.error is not None
    assert "Illegal FSM transition" in ctx.error


@pytest.mark.asyncio
async def test_build_pipeline_interceptor_chain():
    executed_order: list[str] = []

    def interceptor_a(next_fn):
        async def _handle(ctx: TaskContext) -> str:
            executed_order.append("A_in")
            res = await next_fn(ctx)
            executed_order.append("A_out")
            return res

        return _handle

    def interceptor_b(next_fn):
        async def _handle(ctx: TaskContext) -> str:
            executed_order.append("B_in")
            res = await next_fn(ctx)
            executed_order.append("B_out")
            return res

        return _handle

    async def terminal_handler(ctx: TaskContext) -> str:
        executed_order.append("TERMINAL")
        return "terminal_result"

    pipeline = build_pipeline([interceptor_a, interceptor_b], terminal_handler)
    ctx = TaskContext(strand_name="sample", args={})
    result = await pipeline(ctx)

    assert result == "terminal_result"
    assert executed_order == ["A_in", "B_in", "TERMINAL", "B_out", "A_out"]


@pytest.mark.asyncio
async def test_loom_execution_with_dict():
    mock_strand = {
        "name": "run_it",
        "description": "Strand for execution test",
        "handler": lambda val: f"echo: {val}",
        "parameters": {"val": {"type": "string"}},
        "yarn_name": "core",
    }
    mock_yarn = {
        "name": "core",
        "layer": 50,
        "strands": [mock_strand],
    }
    catalog = SkeinCompiler().compile([mock_yarn])
    loom = Loom()

    resolved = catalog.resolve("run_it")
    assert resolved is not None
    result = await loom.execute(resolved, args={"val": "cyber"})
    assert result == "echo: cyber"


@pytest.mark.asyncio
async def test_loom_execution_type_safety():
    loom = Loom()
    with pytest.raises(TypeError, match="expects a dictionary"):
        await loom.execute(cast(Any, "nonexistent_strand_xyz"))


@pytest.mark.asyncio
async def test_loom_execute_sync_handler_in_process():
    from textile.core.loom import create_pipeline
    from textile.core.loom.dispatch import Standard

    def sync_handler(x: str = "") -> str:
        return f"sync_done_{x}"

    yarn = {
        "name": "sync_yarn",
        "layer": 50,
        "strands": [
            {
                "name": "sync_strand",
                "description": "Sync",
                "handler": sync_handler,
                "yarn_name": "sync_yarn",
            }
        ],
    }

    catalog = SkeinCompiler().compile([yarn])
    loom = Loom(create_pipeline(dispatcher=Standard()))
    target = catalog.resolve("sync_strand")
    assert target is not None
    res = await loom.execute(target, args={"x": "ok"})
    assert res == "sync_done_ok"


@given(
    p_type=st.sampled_from(["integer", "number", "boolean", "string"]),
    raw_value=st.one_of(
        st.none(),
        st.booleans(),
        st.integers(),
        st.floats(),
        st.text(),
        st.lists(st.integers(), max_size=3),
    ),
)
def test_schema_validator_handles_arbitrary_values_without_crashing(
    p_type: str,
    raw_value: Any,
) -> None:
    strand = {
        "name": "fuzz_strand",
        "parameters": {"x": {"type": p_type}},
        "required": [],
    }
    err, coerced = Schema().validate(strand, {"x": raw_value})
    assert err is None or err.startswith("Validation Hint:")
    assert isinstance(coerced, dict)


@given(blank=st.text(alphabet=" \t\n\r", max_size=10))
def test_schema_validator_rejects_blank_required_strings(blank: str) -> None:
    strand = {
        "name": "fuzz_required_strand",
        "parameters": {"target": {"type": "string"}},
        "required": ["target"],
    }
    err, _ = Schema().validate(strand, {"target": blank})
    assert err is not None
    assert err.startswith("Validation Hint:")


@given(raw_float=st.floats())
def test_schema_validator_integer_coercion_handles_arbitrary_floats(
    raw_float: float,
) -> None:
    strand = {
        "name": "fuzz_int_strand",
        "parameters": {"count": {"type": "integer"}},
        "required": [],
    }
    err, coerced = Schema().validate(strand, {"count": raw_float})
    assert err is None or err.startswith("Validation Hint:")
    assert isinstance(coerced, dict)


@given(
    from_state=st.sampled_from(list(TaskState)),
    to_state=st.sampled_from(list(TaskState)),
)
def test_task_context_transition_exhaustive_fsm(
    from_state: TaskState, to_state: TaskState
) -> None:
    ctx = TaskContext(strand={"name": "fsm_fuzz"}, state=from_state)
    ok = ctx.transition(to_state, subsystem="LOOM", log_msg="fuzz")
    expected_ok = to_state in ALLOWED_TRANSITIONS[from_state]
    assert ok is expected_ok
    if expected_ok:
        assert ctx.state == to_state
        assert ctx.error is None
    else:
        assert ctx.state == from_state
        assert ctx.error is not None
