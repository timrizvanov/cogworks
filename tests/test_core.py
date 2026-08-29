"""Direct unit tests for the framework-agnostic core.

These exercise engine.build_plan, conditions.evaluate, loader.validate, and the
InProcessRuntime directly (not through a bundled app), so the neutral IR and its
routing/validation semantics are pinned independently of any pattern.
"""

from __future__ import annotations

import pytest

from cogworks import CONTRACTS_VERSION, engine
from cogworks.conditions import ConditionError, evaluate
from cogworks.engine import Edge, Plan, build_plan, plan_to_dot, plan_to_mermaid
from cogworks.execution import InProcessRuntime
from cogworks.loader import LoadedPattern, get_app_pattern_name, validate
from cogworks.tool_registry import ToolRegistry

# --- engine.build_plan ------------------------------------------------------

def _tiny_loaded() -> LoadedPattern:
    """A minimal three-stage pattern: task -> selector -> terminal."""
    return LoadedPattern(
        pattern={
            "contracts_version": CONTRACTS_VERSION,
            "conditional_edges": [
                {
                    "from": "selector",
                    "branches": [
                        {"to": "task", "when": "state.route == 'again'"},
                        {"to": "finalize", "when": None},
                    ],
                }
            ],
        },
        workflow={
            "entry": "task",
            "stages": [
                {"id": "task", "kind": "task", "component": "c.task"},
                {"id": "selector", "kind": "selector", "component": "c.selector"},
                {"id": "finalize", "kind": "terminal", "component": "c.finalize"},
            ],
            "edges": [
                {"from": "task", "to": "selector"},
            ],
        },
        app={"fills": {"finalize": "c.finalize"}},
    )


def test_build_plan_nodes_edges_terminals_entry():
    plan = build_plan(_tiny_loaded(), ToolRegistry())

    assert plan.entry == "task"
    assert set(plan.nodes) == {"task", "selector", "finalize"}
    assert plan.nodes["selector"].kind == "selector"
    assert plan.terminals == ["finalize"]
    assert plan.metadata["contracts_version"] == CONTRACTS_VERSION

    # workflow edge (unconditional) + two conditional edges from the pattern.
    assert Edge(source="task", target="selector", condition=None) in plan.edges
    conditional = [e for e in plan.edges if e.source == "selector"]
    assert len(conditional) == 2
    assert conditional[0].condition == "state.route == 'again'"
    assert conditional[1].condition is None  # default fallthrough


def test_build_plan_app_fill_overrides_stage_component():
    loaded = _tiny_loaded()
    loaded.app["fills"]["task"] = "app.custom_task"
    plan = build_plan(loaded, ToolRegistry())
    assert plan.nodes["task"].component_id == "app.custom_task"


def test_build_plan_uses_app_runtime_by_default():
    loaded = _tiny_loaded()
    loaded.app["runtime"] = "langgraph"

    plan = build_plan(loaded, ToolRegistry())

    assert plan.metadata["runtime"] == "langgraph"


def test_get_app_pattern_name_reads_app_manifest(tmp_path):
    (tmp_path / "app.yaml").write_text("pattern: react-agent-pattern\n", encoding="utf-8")

    assert get_app_pattern_name(tmp_path) == "react-agent-pattern"


def test_build_plan_merges_app_settings_with_stage_precedence():
    loaded = _tiny_loaded()
    loaded.app["settings"] = {"temperature": 0.2, "max_iterations": 4}
    loaded.workflow["stages"][1]["config"] = {"temperature": 0.0}

    plan = build_plan(loaded, ToolRegistry())

    assert plan.nodes["selector"].config["temperature"] == 0.0
    assert plan.nodes["selector"].config["max_iterations"] == 4
    assert plan.nodes["task"].config["temperature"] == 0.2


def test_run_uses_runtime_declared_by_app(monkeypatch):
    plan = Plan(metadata={"runtime": "langgraph"})
    registry = ToolRegistry()

    monkeypatch.setattr(
        engine,
        "assemble_with_registry",
        lambda app_dir, pattern_dir, registry=None: (plan, registry or ToolRegistry()),
    )

    class FakeApp:
        def invoke(self, state):
            return {**state, "runtime": "langgraph"}

    class FakeLangGraphRuntime:
        def __init__(self, compiled_plan, compiled_registry):
            assert compiled_plan is plan
            assert compiled_registry is registry

        def compile(self):
            return FakeApp()

    from cogworks import langgraph_runtime

    monkeypatch.setattr(langgraph_runtime, "is_available", lambda: True)
    monkeypatch.setattr(langgraph_runtime, "LangGraphRuntime", FakeLangGraphRuntime)

    assert engine.run("app", "pattern", {"input": "x"}, registry=registry)["runtime"] == "langgraph"


def test_load_from_manifests_constructs_registry_bound_factory():
    registry = ToolRegistry()
    errors = registry.load_from_manifests(
        {
            "react.dispatch": {
                "entrypoint": "cogworks_react.dispatcher:make_dispatcher",
                "factory": {"allowed": ["calc.add"]},
            }
        }
    )

    assert errors == []
    assert registry.has("react.dispatch")


# --- plan visualization -----------------------------------------------------

def test_plan_to_mermaid_reflects_shape_and_conditions():
    plan = build_plan(_tiny_loaded(), ToolRegistry())
    mermaid = plan_to_mermaid(plan)
    assert mermaid.startswith("flowchart TD")
    assert f"_start(( )) --> {plan.entry}" in mermaid
    assert "selector{" in mermaid  # selector -> decision diamond
    assert "finalize([" in mermaid  # terminal -> stadium
    assert "|\"state.route == 'again'\"|" in mermaid  # conditional edge label


def test_plan_to_dot_is_valid_digraph():
    plan = build_plan(_tiny_loaded(), ToolRegistry())
    dot = plan_to_dot(plan)
    assert dot.startswith("digraph plan {")
    assert dot.rstrip().endswith("}")
    assert 'shape=diamond' in dot  # selector
    assert '"task" -> "selector"' in dot


# --- conditions.evaluate ----------------------------------------------------

@pytest.mark.parametrize(
    ("expr", "state", "expected"),
    [
        ("state.route == 'task'", {"route": "task"}, True),
        ("state.score >= 0.5", {"score": 0.8}, True),
        ("state.score >= 0.5", {"score": 0.2}, False),
        ("state.a == 1 and state.b == 2", {"a": 1, "b": 2}, True),
        ("state.a == 1 and state.b == 2", {"a": 1, "b": 9}, False),
        ("state.a == 1 or state.b == 2", {"a": 0, "b": 2}, True),
        ("not state.done", {"done": False}, True),
        ("state.route in ['task', 'act']", {"route": "act"}, True),
        ("state.route in ['task', 'act']", {"route": "end"}, False),
    ],
)
def test_evaluate_expressions(expr, state, expected):
    assert evaluate(expr, state) is expected


def test_evaluate_empty_expression_is_true():
    assert evaluate("", {}) is True
    assert evaluate("   ", {}) is True


def test_evaluate_missing_key_is_falsey():
    # Missing keys resolve to None; a None comparison is falsey, not an error.
    assert evaluate("state.missing == 'x'", {}) is False
    assert evaluate("not state.missing", {}) is True


def test_evaluate_rejects_disallowed_syntax():
    with pytest.raises(ConditionError):
        evaluate("__import__('os')", {})


# --- loader.validate --------------------------------------------------------

def test_validate_contracts_version_mismatch():
    loaded = LoadedPattern(
        pattern={"contracts_version": "metadata/v4"},
        app={"fills": {}},
    )
    errors = validate(loaded)
    assert any("contracts_version mismatch" in e for e in errors)


def test_validate_unfilled_required_slot():
    loaded = LoadedPattern(
        pattern={
            "contracts_version": CONTRACTS_VERSION,
            "slots": [{"id": "planner", "required": True}],
        },
        app={"fills": {}},
    )
    errors = validate(loaded)
    assert any("required slot 'planner' is not filled" in e for e in errors)


def test_validate_unknown_fill_target():
    loaded = LoadedPattern(
        pattern={"contracts_version": CONTRACTS_VERSION, "slots": []},
        app={"fills": {"planner": "does.not.exist"}},
    )
    errors = validate(loaded)
    assert any("not a defined agent/orchestration/tool" in e for e in errors)


def test_validate_accepts_pattern_default_and_known_component():
    loaded = LoadedPattern(
        pattern={"contracts_version": CONTRACTS_VERSION, "slots": []},
        app={"fills": {"selector": "pattern.selector", "task": "c.task"}},
        tools={"c.task": {"id": "c.task"}},
    )
    assert validate(loaded) == []


def test_validate_accepts_orchestration_component():
    loaded = LoadedPattern(
        pattern={"contracts_version": CONTRACTS_VERSION, "slots": []},
        app={"fills": {"router": "c.router"}},
        orchestration={"c.router": {"id": "c.router"}},
    )

    assert validate(loaded) == []


# --- execution.InProcessRuntime ---------------------------------------------

def _routing_registry() -> ToolRegistry:
    reg = ToolRegistry()

    @reg.tool("c.task")
    def _task(state, config):
        return {"count": state.get("count", 0) + 1}

    @reg.tool("c.selector")
    def _selector(state, config):
        # Loop back once, then finish.
        return {"route": "again" if state.get("count", 0) < 2 else "done"}

    @reg.tool("c.finalize")
    def _finalize(state, config):
        return {"result": f"done@{state.get('count')}"}

    return reg


def test_inprocess_runs_and_routes_through_loop():
    loaded = _tiny_loaded()
    plan = build_plan(loaded, _routing_registry())
    final = InProcessRuntime(plan, _routing_registry()).run({"input": "x"}, {})
    assert final["result"] == "done@2"
    assert final["count"] == 2


def test_inprocess_max_steps_guard():
    # A selector that always loops back would run forever without the guard.
    reg = ToolRegistry()
    reg.register("c.task", lambda s, c: {"count": s.get("count", 0) + 1})
    reg.register("c.selector", lambda s, c: {"route": "again"})
    reg.register("c.finalize", lambda s, c: {"result": "unreachable"})

    plan = build_plan(_tiny_loaded(), reg)
    final = InProcessRuntime(plan, reg, max_steps=5).run({"input": "x"}, {})
    # The guard stops the run; the terminal finalize is never reached.
    assert "result" not in final
    assert final["count"] >= 1


def test_inprocess_missing_component_records_stub_trace():
    # No components registered -> every node emits a MissingComponent stub trace.
    plan = build_plan(_tiny_loaded(), ToolRegistry())
    final = InProcessRuntime(plan, ToolRegistry()).run({"input": "x"}, {})
    trace = final.get("_trace", [])
    assert trace, "expected stub-trace records for unregistered components"
    assert all(ev["failure"]["type"] == "MissingComponent" for ev in trace)
