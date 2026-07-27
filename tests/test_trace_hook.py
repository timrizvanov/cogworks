"""Tests for the InProcessRuntime `on_node` observability hook.

The hook is the single seam examples use to export per-node traces (e.g. to
OpenTelemetry) without the core taking on any dependency. It must fire exactly
once per executed node, in execution order, with that node's trace record —
for both registered components and unregistered (stub) ones.
"""

from __future__ import annotations

from cogworks import CONTRACTS_VERSION
from cogworks.engine import build_plan
from cogworks.execution import InProcessRuntime
from cogworks.loader import LoadedPattern
from cogworks.tool_registry import ToolRegistry


def _linear_loaded() -> LoadedPattern:
    """A minimal two-stage linear pattern: task -> terminal."""
    return LoadedPattern(
        pattern={"contracts_version": CONTRACTS_VERSION, "conditional_edges": []},
        workflow={
            "entry": "task",
            "stages": [
                {"id": "task", "kind": "task", "component": "c.task"},
                {"id": "finalize", "kind": "terminal", "component": "c.finalize"},
            ],
            "edges": [{"from": "task", "to": "finalize"}],
        },
        app={"fills": {}},
    )


def test_on_node_fires_once_per_node_registered_components():
    registry = ToolRegistry()
    registry.register("c.task", lambda state, config: {"stepped": True})
    registry.register("c.finalize", lambda state, config: {"result": "done"})
    plan = build_plan(_linear_loaded(), registry)

    seen: list[dict] = []
    InProcessRuntime(plan, registry, on_node=seen.append).run({"input": "x"}, {})

    # One record per executed node, in order.
    assert [r["node"] for r in seen] == ["task", "finalize"]
    assert all(r["failure"] is None for r in seen)
    assert seen[0]["component"] == "c.task"
    assert seen[1]["kind"] == "terminal"


def test_on_node_fires_for_stub_missing_component():
    registry = ToolRegistry()  # nothing registered -> both nodes hit the stub path
    plan = build_plan(_linear_loaded(), registry)

    seen: list[dict] = []
    final = InProcessRuntime(plan, registry, on_node=seen.append).run({"input": "x"}, {})

    assert [r["node"] for r in seen] == ["task", "finalize"]
    # Stub records carry the MissingComponent failure and are also appended to
    # the in-state trace, unchanged from prior behavior.
    assert all(r["failure"]["type"] == "MissingComponent" for r in seen)
    assert [r["node"] for r in final["_trace"]] == ["task", "finalize"]


def test_no_hook_is_a_no_op():
    registry = ToolRegistry()
    registry.register("c.task", lambda state, config: {})
    registry.register("c.finalize", lambda state, config: {"result": "ok"})
    plan = build_plan(_linear_loaded(), registry)

    # Must run cleanly with no callback supplied.
    final = InProcessRuntime(plan, registry).run({"input": "x"}, {})
    assert final["result"] == "ok"
