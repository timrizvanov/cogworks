"""state.py — the ReAct state conventions on the shared state dict.

The runtime's state is a plain dict shared by every component. ReAct just
agrees on a few well-known keys so its planner/dispatcher/router/finalizer can
hand off to each other. Keeping these as helpers (not a subclass) means the
state stays a normal dict that the neutral runtime and any adapter can carry.

Well-known keys
---------------
    input           str            the original user task (from input.schema)
    messages        list[dict]     running ReAct transcript (thought/action/obs)
    pending_action  dict | None    the Action the dispatcher should run next
    observations    list[dict]     every Observation produced so far
    final_answer    str | None     set once the planner is done
    iteration       int            planner turns taken (loop guard)
    route           str            'act' | 'finish' — drives conditional edges
    errors          list[dict]     structured ReActError records

Routes are intentionally the *only* control signal the pattern's conditional
edges read, mirroring how `retry-with-critique` uses `state.route`.
"""

from __future__ import annotations

from typing import Any

from .contracts import Action, FinalAnswer, Observation

#: Route the dispatcher/tools path.
ROUTE_ACT = "act"
#: Route the finalizer/terminal path.
ROUTE_FINISH = "finish"


def init_state(state: dict[str, Any]) -> dict[str, Any]:
    """Return a patch that seeds the ReAct keys without clobbering existing ones."""
    patch: dict[str, Any] = {}
    if "messages" not in state:
        patch["messages"] = []
    if "observations" not in state:
        patch["observations"] = []
    if "errors" not in state:
        patch["errors"] = []
    if "iteration" not in state:
        patch["iteration"] = 0
    return patch


def record_thought(state: dict[str, Any], thought: str) -> list[dict[str, Any]]:
    """Return an updated messages list with a planner 'thought' appended."""
    messages = list(state.get("messages", []))
    if thought:
        messages.append({"role": "assistant", "kind": "thought", "content": thought})
    return messages


def record_action(messages: list[dict[str, Any]], action: Action) -> list[dict[str, Any]]:
    """Append an action entry to a messages list (returns a new list)."""
    out = list(messages)
    out.append({"role": "assistant", "kind": "action", "content": action.to_dict()})
    return out


def record_observation(
    state: dict[str, Any], observation: Observation
) -> dict[str, Any]:
    """Return a patch appending an Observation to both messages and observations."""
    messages = list(state.get("messages", []))
    messages.append(
        {"role": "tool", "kind": "observation", "content": observation.to_dict()}
    )
    observations = list(state.get("observations", []))
    observations.append(observation.to_dict())
    return {"messages": messages, "observations": observations}


def record_final(state: dict[str, Any], answer: FinalAnswer) -> dict[str, Any]:
    """Return a patch recording a FinalAnswer and routing to finish."""
    messages = list(state.get("messages", []))
    messages.append(
        {"role": "assistant", "kind": "final", "content": answer.content}
    )
    return {
        "messages": messages,
        "final_answer": answer.content,
        "route": ROUTE_FINISH,
        "pending_action": None,
    }


def record_error(state: dict[str, Any], error: dict[str, Any]) -> list[dict[str, Any]]:
    """Return an updated errors list with a structured error appended."""
    errors = list(state.get("errors", []))
    errors.append(error)
    return errors
