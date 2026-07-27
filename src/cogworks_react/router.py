"""router.py — the loop guard between planning and finishing.

Routing in this framework is data-driven: components set `state.route` and the
pattern's `conditional_edges` branch on it (exactly like retry-with-critique).
The planner already sets `route` to 'act' or 'finish'. This router adds the one
policy the planner cannot express on its own: a hard iteration cap so a model
that never emits a final answer still terminates.

Bind it to the pattern's `selector` slot (it sits between the dispatcher and the
next planner turn). It is a no-op when under the cap and forces `finish` when
the cap is hit, writing a synthesized final answer so the finalizer always has
something to return.
"""

from __future__ import annotations

from typing import Any

from . import state as react_state

#: Default maximum planner turns before the loop is forced to finish.
DEFAULT_MAX_ITERATIONS = 6


def react_router(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Enforce the iteration cap; otherwise preserve the planner's route."""
    # If the planner already decided to finish, respect it.
    if state.get("route") == react_state.ROUTE_FINISH or state.get("final_answer"):
        return {"route": react_state.ROUTE_FINISH}

    max_iterations = int(
        config.get("max_iterations")
        or config.get("_component", {}).get("manifest", {}).get("max_iterations")
        or DEFAULT_MAX_ITERATIONS
    )
    iteration = int(state.get("iteration", 0))

    if iteration >= max_iterations:
        patch = {
            "route": react_state.ROUTE_FINISH,
            "final_answer": _fallback_answer(state),
            "pending_action": None,
        }
        patch["errors"] = react_state.record_error(
            state,
            {
                "type": "iteration_limit",
                "message": f"stopped after {iteration} iterations (max {max_iterations})",
                "payload": None,
            },
        )
        return patch

    return {"route": react_state.ROUTE_ACT}


def _fallback_answer(state: dict[str, Any]) -> str:
    """Best-effort answer when the loop is force-stopped."""
    observations = state.get("observations") or []
    if observations:
        last = observations[-1]
        return f"Stopped without a final answer. Last observation: {last.get('content')}"
    return "Stopped without a final answer."
