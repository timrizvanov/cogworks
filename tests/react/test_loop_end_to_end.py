"""End-to-end ReAct loop tests over the assembled pattern."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from cogworks.engine import assemble_with_registry
from cogworks.execution import InProcessRuntime
from cogworks.patterns import get_pattern_dir

_ROOT = Path(__file__).resolve().parents[2]
_APP_DIR = _ROOT / "apps" / "react-agent"
_PATTERN_NAME = "react-agent-pattern"


def _load_graph_module():
    spec = importlib.util.spec_from_file_location(
        "react_example_graph", _APP_DIR / "graph.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_inprocess_loop_reaches_final_answer():
    graph = _load_graph_module()
    registry = graph.build_registry()
    with get_pattern_dir(_PATTERN_NAME) as pattern_dir:
        plan, registry = assemble_with_registry(str(_APP_DIR), str(pattern_dir), registry)

    final = InProcessRuntime(plan, registry).run(
        {"input": "add 2 and 3 then multiply by 4"}, {}
    )

    assert "20" in str(final["result"])
    assert final["react"]["iterations"] == 3
    assert final["react"]["errors"] == 0


def test_loop_records_action_and_observation_messages():
    graph = _load_graph_module()
    registry = graph.build_registry()

    # Keep this assertion deterministic and independent of live model behavior.
    from cogworks_react.contracts import Action, FinalAnswer
    from cogworks_react.planner import react_planner

    def action_then_finish(state, config):
        observations = state.get("observations", [])
        if not observations:
            return Action(tool="text.echo", arguments={"text": "hello"})
        return FinalAnswer(content="done")

    registry.register(
        "react.planner",
        lambda s, c: react_planner(s, {**c, "plan_fn": action_then_finish}),
        metadata={"react": "planner"},
    )

    with get_pattern_dir(_PATTERN_NAME) as pattern_dir:
        plan, registry = assemble_with_registry(str(_APP_DIR), str(pattern_dir), registry)

    final = InProcessRuntime(plan, registry).run({"input": "compute"}, {})

    kinds = [m.get("kind") for m in final["messages"]]
    assert "action" in kinds
    assert "observation" in kinds
    assert "final" in kinds


def test_iteration_cap_forces_termination():
    """A planner that never finishes still terminates at the cap."""
    from cogworks.tool_registry import ToolRegistry
    from cogworks_react import register_react_components
    from cogworks_react.contracts import Action
    from cogworks_react.planner import react_planner

    registry = ToolRegistry()
    register_react_components(registry, allowed=["text.echo"])

    def never_finish(state, config):
        return Action(tool="text.echo", arguments={"text": "again"})

    registry.register("react.planner", lambda s, c: react_planner(s, {**c, "plan_fn": never_finish}))
    registry.register("text.echo", lambda s, c: {"echo": c.get("arguments", {}).get("text")})

    with get_pattern_dir(_PATTERN_NAME) as pattern_dir:
        plan, registry = assemble_with_registry(str(_APP_DIR), str(pattern_dir), registry)
    final = InProcessRuntime(plan, registry, max_steps=100).run({"input": "loop"}, {})

    assert final["route"] == "finish"
    assert final["final_answer"]
    assert any(e["type"] == "iteration_limit" for e in final["errors"])


def test_langgraph_loop_matches_inprocess_if_available():
    from cogworks.langgraph_runtime import is_available

    if not is_available():
        pytest.skip("langgraph not installed")

    from cogworks.langgraph_runtime import LangGraphRuntime

    graph = _load_graph_module()
    registry = graph.build_registry()
    with get_pattern_dir(_PATTERN_NAME) as pattern_dir:
        plan, registry = assemble_with_registry(str(_APP_DIR), str(pattern_dir), registry)

    app = LangGraphRuntime(plan, registry).compile()
    final = app.invoke({"input": "add 2 and 3 then multiply by 4"})

    assert "20" in str(final["result"])
