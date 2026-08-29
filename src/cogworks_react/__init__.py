"""cogworks_react — an optional ReAct layer over the neutral runtime.

The core `cogworks` runtime is methodology-neutral: it knows about plans,
components, routes, and registries, but nothing about ReAct. This package adds
the ReAct-specific pieces *on top*, using only the public runtime surface
(components, the registry, the model provider, and conditional edges). Nothing
here is imported by the core runtime, so the framework stays agnostic.

What it provides
----------------
    contracts   Action / Observation / FinalAnswer + planner-output parsing
    state       well-known state keys + record helpers (thought/action/obs)
    planner     the "Reason" component (model- or function-driven)
    dispatcher  the "Act" component (model-directed tool dispatch)
    router      the loop guard (iteration cap -> forced finish)
    finalizer   the terminal component (final_answer -> result)
    errors      structured ReActError family

Wiring it up
------------
Bind the components to a ReAct pattern's slots (see
`patterns/react-agent-pattern/`). `register_react_components` is a one-call
helper that registers everything, including a registry-bound dispatcher:

    from cogworks_react import register_react_components
    register_react_components(registry, allowed=["search.web", "calc.add"])

Then the pattern's `planner`, `dispatch`, `selector`, and `finalize` slots
resolve to `react.planner`, `react.dispatch`, `react.router`, and
`react.finalize`.
"""

from __future__ import annotations

from collections.abc import Iterable

from cogworks.tool_registry import ToolRegistry

from . import state
from .contracts import Action, FinalAnswer, Observation, parse_planner_output
from .dispatcher import make_dispatcher
from .errors import (
    MalformedActionError,
    ReActError,
    ToolArgumentError,
    ToolExecutionError,
    UnknownToolError,
)
from .finalizer import react_finalizer
from .planner import react_planner
from .router import react_router

__version__ = "5.0.0"

#: Stable component ids the ReAct pattern binds to.
PLANNER_ID = "react.planner"
DISPATCH_ID = "react.dispatch"
ROUTER_ID = "react.router"
FINALIZE_ID = "react.finalize"


def register_react_components(
    registry: ToolRegistry,
    *,
    allowed: Iterable[str] | None = None,
    calculator_alias: dict[str, str] | None = None,
    exclude: Iterable[str] = (),
) -> ToolRegistry:
    """Register the ReAct components (planner, dispatcher, router, finalizer).

    The dispatcher is bound to `registry` so it can resolve tool ids the planner
    selects at runtime. `allowed`, if given, restricts which tool ids may be
    called (a safety boundary).

    `exclude` skips pre-registering the listed ids here, so assembly's own
    `load_from_manifests` registers them from their agents/orchestration/tools
    manifests
    instead — the only way a component's manifest (e.g. a planner's `model:`
    binding) reaches it, since a code-registered id keeps its registration-time
    metadata even once the manifest is loaded.
    """
    if PLANNER_ID not in exclude:
        registry.register(PLANNER_ID, react_planner, metadata={"react": "planner"})
    if DISPATCH_ID not in exclude:
        registry.register(
            DISPATCH_ID,
            make_dispatcher(registry, allowed=allowed, calculator_alias=calculator_alias),
            metadata={"react": "dispatcher"},
        )
    if ROUTER_ID not in exclude:
        registry.register(ROUTER_ID, react_router, metadata={"react": "router"})
    if FINALIZE_ID not in exclude:
        registry.register(FINALIZE_ID, react_finalizer, metadata={"react": "finalizer"})
    return registry


__all__ = [
    "DISPATCH_ID",
    "FINALIZE_ID",
    "PLANNER_ID",
    "ROUTER_ID",
    "Action",
    "FinalAnswer",
    "MalformedActionError",
    "Observation",
    "ReActError",
    "ToolArgumentError",
    "ToolExecutionError",
    "UnknownToolError",
    "__version__",
    "make_dispatcher",
    "parse_planner_output",
    "react_finalizer",
    "react_planner",
    "react_router",
    "register_react_components",
    "state",
]
