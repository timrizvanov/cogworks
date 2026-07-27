"""graph.py — the app's component implementations + graph factory.

This file is where an app's *real* logic lives. It provides:

  - component callables referenced by agents/*.yaml and tools/*.yaml
    (each has the contract: (state, config) -> state patch), and
  - `build_graph()`, the factory LangGraph's CLI loads (see ../../langgraph.json).

This file is the template you replace per app. The pattern/runtime never needs
editing — you only change manifests and this file.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from cogworks.engine import assemble
from cogworks.model_provider import resolve_model_client
from cogworks.patterns import get_pattern_dir
from cogworks.tool_registry import ToolRegistry

# Resolve the app dir relative to this file so the app is location-independent.
# The pattern ships as a bundled resource, resolved lazily in build_graph().
_APP_DIR = Path(__file__).parent


# --- Components -------------------------------------------------------------

def pattern_selector(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Selector stage: decide the next route (falls back to default_route)."""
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
    """Finalize stage (tool): promote the draft to the final result."""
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
    # assemble() reads all manifests eagerly, so the bundled pattern context only
    # needs to stay open for the duration of assembly.
    with get_pattern_dir("skeleton-pattern") as pattern_dir:
        plan = assemble(str(_APP_DIR), str(pattern_dir), registry=registry)

    from cogworks.langgraph_runtime import LangGraphRuntime, is_available

    if is_available():
        return LangGraphRuntime(plan, registry).compile()

    # Fallback: return a tiny object exposing an .invoke() like a compiled app.
    from cogworks.execution import InProcessRuntime

    runtime = InProcessRuntime(plan, registry)

    class _App:
        def invoke(self, state: dict[str, Any], config: dict[str, Any] | None = None):
            return runtime.run(dict(state), config or {})

    return _App()


if __name__ == "__main__":
    app = build_graph()
    print(app.invoke({"input": "hello pattern"}))
