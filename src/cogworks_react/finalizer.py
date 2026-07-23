"""finalizer.py — the terminal step: shape the ReAct result into output.

Runs once the loop routes to 'finish'. It promotes `final_answer` to `result`
(the field the app's output.schema.json expects) and surfaces a compact summary
of the run for observability. Bind it to the pattern's `finalize` slot.
"""

from __future__ import annotations

from typing import Any


def react_finalizer(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Produce the final `result` plus a small ReAct summary."""
    answer = state.get("final_answer")
    if answer is None:
        # Nothing declared a final answer; fall back to the last observation.
        observations = state.get("observations") or []
        answer = (
            observations[-1].get("content")
            if observations
            else state.get("input", "")
        )

    return {
        "result": answer,
        "react": {
            "iterations": int(state.get("iteration", 0)),
            "observations": len(state.get("observations") or []),
            "errors": len(state.get("errors") or []),
        },
    }
