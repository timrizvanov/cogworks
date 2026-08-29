"""graph.py — the ReAct example app entrypoint and local tool implementations.

This module is intentionally manifest-first:

    - component wiring is declared in app/agent/orchestration/tool manifests,
    - `build_registry()` returns an empty registry (assembly loads manifests),
    - this file only provides Python callables referenced by manifest entrypoints
        (the domain tools) and the `build_graph()` factory LangGraph loads.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from cogworks.engine import assemble
from cogworks.loader import get_app_pattern_name
from cogworks.patterns import get_pattern_dir
from cogworks.tool_registry import ToolRegistry

_APP_DIR = Path(__file__).parent


# --- Domain tools (standard component contract) -----------------------------
# Tools receive the planner-selected arguments under config["arguments"].

def calc_add(_state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Return the sum of two numbers."""
    args = config.get("arguments", {})
    return {"sum": float(args["a"]) + float(args["b"])}


def calc_mul(_state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Return the product of two numbers."""
    args = config.get("arguments", {})
    return {"product": float(args["a"]) * float(args["b"])}


def text_echo(_state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Echo the given text back."""
    args = config.get("arguments", {})
    return {"echo": str(args["text"])}


# --- Registry + graph factory -----------------------------------------------

def build_registry() -> ToolRegistry:
    """Return an empty registry; assembly loads all components from manifests."""
    return ToolRegistry()


def build_graph():
    """Entry point for LangGraph CLI (see langgraph.json)."""
    registry = build_registry()
    pattern_name = get_app_pattern_name(_APP_DIR)
    with get_pattern_dir(pattern_name) as pattern_dir:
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
