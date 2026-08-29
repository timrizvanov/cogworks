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


def _error_patch(
    state: dict[str, Any],
    action: Action,
    error: UnknownToolError | ToolArgumentError | ToolExecutionError,
) -> dict[str, Any]:
    observation = Observation(tool=action.tool, content=None, ok=False, error=error.message)
    patch = react_state.record_observation(state, observation)
    patch["errors"] = react_state.record_error(state, error.to_dict())
    patch["pending_action"] = None
    patch["route"] = react_state.ROUTE_ACT
    return patch


def _execute_action(
    registry: ToolRegistry,
    allow_set: set[str] | None,
    action: Action,
    state: dict[str, Any],
    config: dict[str, Any],
) -> Observation:
    _check_allowed(action.tool, allow_set)
    component = _resolve(registry, action.tool)
    _validate_arguments(registry, action)
    raw = component(state, {**config, "arguments": action.arguments}) or {}
    if isinstance(raw, dict) and raw.get("_error"):
        err_info = raw["_error"]
        raise ToolExecutionError(
            str(err_info.get("message", "tool failed")),
            payload={"tool": action.tool, "type": err_info.get("type")},
        )
    return Observation(tool=action.tool, content=_strip_internal(raw), ok=True)


def make_dispatcher(
    registry: ToolRegistry,
    *,
    allowed: Iterable[str] | None = None,
    calculator_alias: dict[str, str] | None = None,
) -> Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]:
    """Build a dispatcher component bound to `registry`.

    Args:
        registry: where tool ids are resolved.
        allowed: optional allow-list of tool ids the planner may call. When set,
            any other id is rejected as UnknownToolError (a safety boundary).
        calculator_alias: optional mapping of calculator operations to concrete
            tool ids, e.g. {"add": "calc.add", "multiply": "calc.mul"}.
    """
    allow_set = set(allowed) if allowed is not None else None
    alias_map = {
        str(operation).strip().lower(): str(tool_id)
        for operation, tool_id in (calculator_alias or {}).items()
        if str(operation).strip() and str(tool_id).strip()
    }

    def dispatch(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
        pending = state.get("pending_action")
        if not pending:
            # Nothing to do (e.g. planner produced a malformed step). Route back
            # to the planner to try again.
            return {"route": react_state.ROUTE_ACT}

        action = Action(tool=pending.get("tool", ""), arguments=pending.get("arguments", {}))
        action = _normalize_action(action, alias_map)

        try:
            observation = _execute_action(registry, allow_set, action, state, config)
        except (UnknownToolError, ToolArgumentError) as exc:
            return _error_patch(state, action, exc)
        except Exception as exc:  # noqa: BLE001  # tool raised (or surfaced an _error patch)
            err = (
                exc
                if isinstance(exc, ToolExecutionError)
                else ToolExecutionError(str(exc), payload={"tool": action.tool})
            )
            return _error_patch(state, action, err)

        patch = react_state.record_observation(state, observation)
        patch["pending_action"] = None
        patch["route"] = react_state.ROUTE_ACT
        return patch

    return dispatch


def _normalize_action(action: Action, alias_map: dict[str, str]) -> Action:
    """Map generic planner actions to concrete tool ids when configured.

    Example supported shape:
      {"tool": "calculator", "arguments": {"operation": "add", "numbers": [2, 3]}}
        -> Action(tool="calc.add", arguments={"a": 2, "b": 3})
    """
    if action.tool != "calculator" or not alias_map:
        return action

    operation = action.arguments.get("operation")
    if not isinstance(operation, str):
        return action

    mapped_tool = alias_map.get(operation.strip().lower())
    if not mapped_tool:
        return action

    arguments = dict(action.arguments)
    numbers = arguments.get("numbers")
    if isinstance(numbers, list) and len(numbers) >= 2:
        arguments = {"a": numbers[0], "b": numbers[1]}
    elif "a" in arguments and "b" in arguments:
        arguments = {"a": arguments["a"], "b": arguments["b"]}

    return Action(tool=mapped_tool, arguments=arguments)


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
