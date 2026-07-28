"""graph.py — the ReAct example app: domain tools + a deterministic brain.

This app shows the ReAct loop end to end using the reusable
`cogworks_react` components. It provides:

  - three tiny domain tools (calc.add, calc.mul, text.echo) the planner may call,
  - a deterministic `demo_plan` "brain" so the example runs the same way with no
    model/API key (in production the model returns the JSON contract instead),
  - `build_registry()` that registers the ReAct components + the tools, and
  - `build_graph()`, the factory LangGraph's CLI loads.

Only this file and the manifests change per app; the runtime and the ReAct
package are never edited.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from cogworks.engine import assemble
from cogworks.patterns import get_pattern_dir
from cogworks.tool_registry import ToolRegistry

from cogworks_react import (
    Action,
    FinalAnswer,
    register_react_components,
)
from cogworks_react.planner import react_planner

_APP_DIR = Path(__file__).parent
#: The bundled pattern this example builds on, resolved lazily in build_graph().
_PATTERN_NAME = "react-agent-pattern"

#: The tool ids this app exposes to the planner.
ALLOWED_TOOLS = ["calc.add", "calc.mul", "text.echo"]


# --- Domain tools (standard component contract) -----------------------------
# Tools receive the planner-selected arguments under config["arguments"].

def calc_add(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Return the sum of two numbers."""
    args = config.get("arguments", {})
    return {"sum": float(args["a"]) + float(args["b"])}


def calc_mul(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Return the product of two numbers."""
    args = config.get("arguments", {})
    return {"product": float(args["a"]) * float(args["b"])}


def text_echo(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Echo the given text back."""
    args = config.get("arguments", {})
    return {"echo": str(args["text"])}


def dispatch_stub(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Fallback dispatch entrypoint (never used once graph.py registers the real one).

    Present only so the manifest entrypoint resolves during validation. The real,
    registry-bound dispatcher is registered in `build_registry`.
    """
    return {"route": "act"}


# --- Deterministic planner brain (demo only) --------------------------------

def demo_plan(state: dict[str, Any], config: dict[str, Any]) -> Action | FinalAnswer:
    """A tiny rule-based planner so the example is deterministic without a model.

    Behavior for the sample task "add 2 and 3 then multiply by 4":
      turn 1 -> add(2, 3)
      turn 2 -> mul(<sum>, 4)
      turn 3 -> final answer with the product

    In a real app you delete this and let the model return the JSON contract;
    the planner already knows how to parse that.
    """
    observations = state.get("observations", [])

    if not observations:
        return Action(tool="calc.add", arguments={"a": 2, "b": 3})

    if len(observations) == 1:
        first = observations[0].get("content", {})
        total = first.get("sum", 0)
        return Action(tool="calc.mul", arguments={"a": total, "b": 4})

    last = observations[-1].get("content", {})
    product = last.get("product")
    return FinalAnswer(content=f"The result is {product}.")


def demo_planner(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Planner bound with the deterministic brain (used by this example)."""
    return react_planner(state, {**config, "plan_fn": demo_plan})


# --- Registry + graph factory -----------------------------------------------

def build_registry() -> ToolRegistry:
    """Register the ReAct components and the app's domain tools.

    Code registration wins over manifest entrypoints (assembly uses
    skip_existing=True), so the registry-bound dispatcher and the demo planner
    below are the ones actually run.
    """
    registry = ToolRegistry()

    # ReAct planner/dispatcher/router/finalizer, with a tool allow-list.
    register_react_components(registry, allowed=ALLOWED_TOOLS)

    # Override the planner id with the deterministic demo variant.
    registry.register("react.planner", demo_planner, metadata={"react": "planner"})

    # Domain tools.
    registry.register("calc.add", calc_add, metadata={"kind": "tool"})
    registry.register("calc.mul", calc_mul, metadata={"kind": "tool"})
    registry.register("text.echo", text_echo, metadata={"kind": "tool"})

    return registry


def build_graph():
    """Entry point for LangGraph CLI (see langgraph.json)."""
    registry = build_registry()
    with get_pattern_dir(_PATTERN_NAME) as pattern_dir:
        plan = assemble(str(_APP_DIR), str(pattern_dir), registry=registry)

    from cogworks.langgraph_runtime import LangGraphRuntime, is_available

    if is_available():
        return LangGraphRuntime(plan, registry).compile()

    from cogworks.execution import InProcessRuntime

    runtime = InProcessRuntime(plan, registry)

    class _App:
        def invoke(self, state: dict[str, Any], config: dict[str, Any] | None = None):
            return runtime.run(dict(state), config or {})

    return _App()


if __name__ == "__main__":
    app = build_graph()
    final = app.invoke({"input": "add 2 and 3 then multiply by 4"})
    print(final.get("result"))
    print("iterations:", final.get("react", {}).get("iterations"))
