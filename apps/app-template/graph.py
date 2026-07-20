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
from agent_pattern_runtime.model_provider import resolve_model_client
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
    """Task stage (agent) using declarative model binding from agent manifest."""
    manifest = config.get("_component", {}).get("manifest", {})
    prompt = str(config.get("prompt") or manifest.get("prompt") or "")
    strategy = manifest.get("strategy") if isinstance(manifest.get("strategy"), dict) else {}
    output_prefix = str(config.get("output_prefix") or strategy.get("output_prefix") or "")
    model_decl = config.get("model") or manifest.get("model") or {}
    user_input = str(state.get("input", ""))

    client = resolve_model_client(model_decl)
    result = client.generate(system_prompt=prompt, user_input=user_input)
    draft = f"{output_prefix}{result.text}"

    return {
        "draft": draft,
        "model": {
            "provider": client.spec.provider,
            "name": client.spec.name,
        },
        "usage": result.usage,
    }


def template_tool(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Finalize stage (tool). STUB: promote draft to the final result."""
    result = state.get("draft", state.get("input", ""))
    patch: dict[str, Any] = {"result": result}
    if "score" in state:
        patch["score"] = state["score"]
    return patch


def template_evaluator(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Evaluator stage producing a structured optimization metric."""
    manifest = config.get("_component", {}).get("manifest", {})
    strategy = manifest.get("strategy") if isinstance(manifest.get("strategy"), dict) else {}
    candidate = str(state.get("draft") or state.get("result") or "")
    mode = str(config.get("mode") or strategy.get("mode") or "non_empty")
    threshold = float(config.get("pass_threshold") or strategy.get("pass_threshold") or 0.5)

    if mode == "non_empty":
        non_empty = 1.0 if candidate.strip() else 0.0
    else:
        non_empty = 0.0

    metric = {
        "overall": non_empty,
        "dimensions": {"non_empty": non_empty},
        "passed": non_empty >= threshold,
    }
    return {"score": metric}


def build_registry() -> ToolRegistry:
    """Return an app-local registry; manifests provide component bindings."""
    return ToolRegistry()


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
