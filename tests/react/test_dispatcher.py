"""Tests for the ReAct dispatcher (model-directed tool dispatch)."""

from __future__ import annotations

from cogworks.tool_registry import ToolRegistry
from cogworks_react.dispatcher import make_dispatcher


def _registry_with_add() -> ToolRegistry:
    registry = ToolRegistry()

    def calc_add(state, config):
        args = config.get("arguments", {})
        return {"sum": args["a"] + args["b"]}

    registry.register(
        "calc.add",
        calc_add,
        metadata={
            "arguments": {
                "type": "object",
                "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
                "required": ["a", "b"],
            }
        },
    )
    return registry


def test_dispatch_runs_known_tool_and_records_observation():
    registry = _registry_with_add()
    dispatch = make_dispatcher(registry)
    state = {"pending_action": {"tool": "calc.add", "arguments": {"a": 2, "b": 3}}}

    patch = dispatch(state, {})

    assert patch["route"] == "act"
    assert patch["pending_action"] is None
    obs = patch["observations"][-1]
    assert obs["ok"] is True
    assert obs["content"]["sum"] == 5


def test_dispatch_unknown_tool_records_error_observation():
    registry = _registry_with_add()
    dispatch = make_dispatcher(registry)
    state = {"pending_action": {"tool": "does.not.exist", "arguments": {}}}

    patch = dispatch(state, {})

    obs = patch["observations"][-1]
    assert obs["ok"] is False
    assert patch["errors"][-1]["type"] == "unknown_tool"
    assert patch["route"] == "act"


def test_dispatch_allow_list_blocks_disallowed_tool():
    registry = _registry_with_add()
    dispatch = make_dispatcher(registry, allowed=["text.echo"])
    state = {"pending_action": {"tool": "calc.add", "arguments": {"a": 1, "b": 1}}}

    patch = dispatch(state, {})

    assert patch["observations"][-1]["ok"] is False
    assert patch["errors"][-1]["type"] == "unknown_tool"


def test_dispatch_missing_required_argument_errors():
    registry = _registry_with_add()
    dispatch = make_dispatcher(registry)
    state = {"pending_action": {"tool": "calc.add", "arguments": {"a": 1}}}

    patch = dispatch(state, {})

    assert patch["observations"][-1]["ok"] is False
    assert patch["errors"][-1]["type"] == "tool_argument_error"


def test_dispatch_tool_exception_becomes_execution_error():
    registry = ToolRegistry()

    def boom(state, config):
        raise RuntimeError("kaboom")

    registry.register("boom", boom)
    dispatch = make_dispatcher(registry)
    state = {"pending_action": {"tool": "boom", "arguments": {}}}

    patch = dispatch(state, {})

    assert patch["observations"][-1]["ok"] is False
    assert patch["errors"][-1]["type"] == "tool_execution_error"


def test_dispatch_no_pending_action_routes_back_to_act():
    registry = _registry_with_add()
    dispatch = make_dispatcher(registry)

    patch = dispatch({}, {})

    assert patch == {"route": "act"}


def test_dispatch_calculator_alias_maps_and_runs_tool():
    registry = _registry_with_add()
    dispatch = make_dispatcher(
        registry,
        allowed=["calc.add"],
        calculator_alias={"add": "calc.add"},
    )
    state = {
        "pending_action": {
            "tool": "calculator",
            "arguments": {"operation": "add", "numbers": [2, 3]},
        }
    }

    patch = dispatch(state, {})

    obs = patch["observations"][-1]
    assert obs["ok"] is True
    assert obs["tool"] == "calc.add"
    assert obs["content"]["sum"] == 5


def test_dispatch_calculator_alias_unknown_operation_stays_rejected():
    registry = _registry_with_add()
    dispatch = make_dispatcher(
        registry,
        allowed=["calc.add"],
        calculator_alias={"add": "calc.add"},
    )
    state = {
        "pending_action": {
            "tool": "calculator",
            "arguments": {"operation": "divide", "numbers": [8, 2]},
        }
    }

    patch = dispatch(state, {})

    obs = patch["observations"][-1]
    assert obs["ok"] is False
    assert patch["errors"][-1]["type"] == "unknown_tool"
