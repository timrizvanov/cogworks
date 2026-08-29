"""builtins.py — default components the runtime provides out of the box.

These fill the `pattern.*` slot defaults so a pattern is runnable even before an
app supplies its own agents/orchestration/tools. Every one follows the standard component
contract: (state, config) -> state patch. Apps override any of these by binding
the same slot to their own component id in app.yaml.

They are framework-agnostic (no runtime imports), so they behave identically on
the in-process executor and any adapter (LangGraph, AgentCore, ...).
"""

from __future__ import annotations

from typing import Any

from .tool_registry import ToolRegistry


def default_selector(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Set `route` from existing state or the stage's `default_route` config.

    This drives the pattern's conditional edges. Apps replace this with their
    own routing logic (e.g. an LLM router) by overriding the `selector` slot.
    """
    route = state.get("route") or config.get("default_route", "task")
    return {"route": route}


def passthrough(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """A no-op task placeholder. Useful for wiring/testing a skeleton."""
    return {}


def default_evaluator(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Emit a minimal structured metric distinct from schema validity."""
    candidate = str(state.get("draft") or state.get("result") or "")
    non_empty = 1.0 if candidate.strip() else 0.0
    metric = {
        "overall": non_empty,
        "dimensions": {"non_empty": non_empty},
        "passed": non_empty >= 0.5,
    }
    return {"score": metric}


def default_finalize(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Produce `result` from the best available field in state.

    Precedence: an explicit `result`, then `draft`, then `input`. Apps override
    the `finalize` slot to shape output to their output.schema.json.
    """
    result = state.get("result") or state.get("draft") or state.get("input", "")
    return {"result": result}


#: Built-in ids -> callables. These are registered as defaults during assembly
#: and only used when an app has not already registered the same id.
DEFAULTS = {
    "pattern.selector": default_selector,
    "pattern.task": passthrough,
    "pattern.evaluator": default_evaluator,
    "pattern.finalize": default_finalize,
}


def register_defaults(registry: ToolRegistry) -> None:
    """Register built-in `pattern.*` defaults, without overriding app components."""
    for component_id, fn in DEFAULTS.items():
        if not registry.has(component_id):
            registry.register(component_id, fn, metadata={"builtin": True})
