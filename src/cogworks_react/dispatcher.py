"""dispatcher.py — the "Act" step: run the planner-selected tool.

This is the one genuinely ReAct-specific capability the neutral runtime lacks:
*model-directed* dispatch. Ordinary stages bind to a fixed component id; here
the planner chooses the tool id at runtime (`state.pending_action`) and the
dispatcher resolves it from the registry, validates arguments, runs it, and
records an Observation.

The dispatcher is created as a closure over a ToolRegistry so it stays a plain
`(state, config) -> patch` component and needs no special runtime support:

    dispatch = make_dispatcher(registry, allowed=["search.web", "calc.add"])
    registry.register("react.dispatch", dispatch)

Tools invoked here follow the *same* component contract as everything else:
`(state, config) -> patch`. Their patch is captured as the observation content,
and the tool receives the action arguments under `config["arguments"]`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from cogworks.tool_registry import ToolRegistry

from . import state as react_state
from .contracts import Action, Observation
from .errors import ToolArgumentError, ToolExecutionError, UnknownToolError


def make_dispatcher(
    registry: ToolRegistry,
    *,
    allowed: Iterable[str] | None = None,
) -> Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]:
    """Build a dispatcher component bound to `registry`.

    Args:
        registry: where tool ids are resolved.
        allowed: optional allow-list of tool ids the planner may call. When set,
            any other id is rejected as UnknownToolError (a safety boundary).
    """
    allow_set = set(allowed) if allowed is not None else None

    def dispatch(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
        pending = state.get("pending_action")
        if not pending:
            # Nothing to do (e.g. planner produced a malformed step). Route back
            # to the planner to try again.
            return {"route": react_state.ROUTE_ACT}

        action = Action(tool=pending.get("tool", ""), arguments=pending.get("arguments", {}))

        try:
            _check_allowed(action.tool, allow_set)
            component = _resolve(registry, action.tool)
            _validate_arguments(registry, action)
            raw = component(state, {**config, "arguments": action.arguments}) or {}
            # The registry wrapper catches tool exceptions and surfaces them as
            # an `_error` patch instead of raising, so detect that here.
            if isinstance(raw, dict) and raw.get("_error"):
                err_info = raw["_error"]
                raise ToolExecutionError(
                    str(err_info.get("message", "tool failed")),
                    payload={"tool": action.tool, "type": err_info.get("type")},
                )
            observation = Observation(tool=action.tool, content=_strip_internal(raw), ok=True)
        except (UnknownToolError, ToolArgumentError) as exc:
            observation = Observation(
                tool=action.tool, content=None, ok=False, error=exc.message
            )
            patch = react_state.record_observation(state, observation)
            patch["errors"] = react_state.record_error(state, exc.to_dict())
            patch["pending_action"] = None
            patch["route"] = react_state.ROUTE_ACT
            return patch
        except Exception as exc:  # noqa: BLE001  # tool raised (or surfaced an _error patch)
            err = (
                exc
                if isinstance(exc, ToolExecutionError)
                else ToolExecutionError(str(exc), payload={"tool": action.tool})
            )
            observation = Observation(
                tool=action.tool, content=None, ok=False, error=err.message
            )
            patch = react_state.record_observation(state, observation)
            patch["errors"] = react_state.record_error(state, err.to_dict())
            patch["pending_action"] = None
            patch["route"] = react_state.ROUTE_ACT
            return patch

        patch = react_state.record_observation(state, observation)
        patch["pending_action"] = None
        patch["route"] = react_state.ROUTE_ACT
        return patch

    return dispatch


def _strip_internal(patch: dict[str, Any]) -> dict[str, Any]:
    """Drop runtime-internal keys (trace/error/route) from observation content."""
    if not isinstance(patch, dict):
        return patch
    return {
        k: v
        for k, v in patch.items()
        if k not in ("_trace", "_error", "route", "pending_action")
    }


def _check_allowed(tool_id: str, allow_set: set[str] | None) -> None:
    if allow_set is not None and tool_id not in allow_set:
        raise UnknownToolError(
            f"tool '{tool_id}' is not in the allow-list", payload=sorted(allow_set)
        )


def _resolve(registry: ToolRegistry, tool_id: str):
    if not registry.has(tool_id):
        raise UnknownToolError(
            f"tool '{tool_id}' is not registered", payload=registry.ids()
        )
    return registry.get(tool_id)


def _validate_arguments(registry: ToolRegistry, action: Action) -> None:
    """Validate action arguments against the tool manifest's `arguments` schema.

    Only a lightweight check is performed (type=object + required keys), which
    is enough to catch the common malformed-call cases without pulling in a full
    JSON Schema validator. Tools with no schema are accepted as-is.
    """
    manifest = registry.metadata(action.tool)
    schema = manifest.get("arguments") if isinstance(manifest, dict) else None
    if not isinstance(schema, dict):
        return

    if schema.get("type") == "object" and not isinstance(action.arguments, dict):
        raise ToolArgumentError(
            f"arguments for '{action.tool}' must be an object", payload=action.arguments
        )

    required = schema.get("required")
    if isinstance(required, list):
        missing = [key for key in required if key not in action.arguments]
        if missing:
            raise ToolArgumentError(
                f"tool '{action.tool}' missing required arguments: {missing}",
                payload=action.arguments,
            )
