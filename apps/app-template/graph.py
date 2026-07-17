"""graph.py — the app's component implementations + graph factory.

This file is where an app's *real* logic lives. It provides:

  - component callables referenced by agents/*.yaml and tools/*.yaml
    (each has the contract: (state, config) -> state patch), and
  - `build_graph()`, the factory LangGraph's CLI loads (see ../../langgraph.json).

Everything here is a STUB you replace per app. The pattern/runtime never needs
editing — you only change manifests and this file.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_pattern_runtime.engine import assemble
from agent_pattern_runtime.tool_registry import ToolRegistry

# Resolve folders relative to this file so the app is location-independent.
_APP_DIR = Path(__file__).parent
_PATTERN_DIR = _APP_DIR.parents[1] / "patterns" / "skeleton-pattern"


# --- Components -------------------------------------------------------------

def pattern_selector(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Selector stage: decide the next route. STUB: uses default_route."""
    route = state.get("route") or config.get("default_route", "task")
    return {"route": route}


def template_agent(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Task stage (agent). STUB: echo the input as a draft result."""
    draft = f"[template-agent] processed: {state.get('input', '')}"
    return {"draft": draft}


def template_tool(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Finalize stage (tool). STUB: promote draft to the final result."""
    return {"result": state.get("draft", state.get("input", ""))}


def build_registry() -> ToolRegistry:
    """Register this app's components under the ids used in the manifests."""
    registry = ToolRegistry()
    registry.register("pattern.selector", pattern_selector)
    registry.register("pattern.task", template_agent)
    registry.register("agent.template", template_agent)
    registry.register("pattern.finalize", template_tool)
    registry.register("tool.template", template_tool)
    return registry


# --- Graph factory ----------------------------------------------------------

def build_graph():
    """Entry point for LangGraph CLI (langgraph.json -> build_graph).

    Assembles the neutral Plan, then compiles it onto LangGraph if available.
    Falls back to the in-process runtime otherwise.
    """
    registry = build_registry()
    plan = assemble(str(_APP_DIR), str(_PATTERN_DIR), registry=registry)

    from agent_pattern_runtime.langgraph_runtime import LangGraphRuntime, is_available

    if is_available():
        return LangGraphRuntime(plan, registry).compile()

    # Fallback: return a tiny object exposing an .invoke() like a compiled app.
    from agent_pattern_runtime.execution import InProcessRuntime

    runtime = InProcessRuntime(plan, registry)

    class _App:
        def invoke(self, state: dict[str, Any], config: dict[str, Any] | None = None):
            return runtime.run(dict(state), config or {})

    return _App()


if __name__ == "__main__":
    app = build_graph()
    print(app.invoke({"input": "hello pattern"}))
