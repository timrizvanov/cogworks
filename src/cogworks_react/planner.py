"""planner.py — the reasoning step of the ReAct loop (a runtime component).

The planner is a standard component: (state, config) -> state patch. It:

  1. builds a prompt from the task + the running transcript (scratchpad) +
     the available tools,
  2. asks the resolved model client to produce the next step,
  3. parses that into an Action or FinalAnswer,
  4. writes the result onto state (`pending_action` + route=act, or a
     `final_answer` + route=finish).

It reuses the runtime's `resolve_model_client`, so it works with a real
provider *or* the deterministic mock client with no code change. The mock
returns the user input verbatim, so the example app ships a tiny deterministic
"planner brain" (see the example app) that the mock text can be routed through;
in production the model itself returns the JSON contract.

Bind this to the pattern's `planner` slot.
"""

from __future__ import annotations

from typing import Any

from cogworks.model_provider import resolve_model_client

from . import state as react_state
from .contracts import Action, FinalAnswer, parse_planner_output
from .errors import MalformedActionError

#: Default instruction appended to the app prompt so the model knows the
#: exact JSON contract the parser expects.
CONTRACT_INSTRUCTIONS = (
    "You are a ReAct agent. On each turn reply with a single JSON object.\n"
    'To call a tool: {"action": {"tool": "<id>", "arguments": {...}}}.\n'
    'When you can answer: {"final_answer": "<text>"}.\n'
    "Reply with JSON only — no prose, no code fences."
)


def build_scratchpad(state: dict[str, Any]) -> str:
    """Render the running transcript into a compact scratchpad string."""
    lines: list[str] = []
    for msg in state.get("messages", []):
        kind = msg.get("kind")
        content = msg.get("content")
        if kind == "thought":
            lines.append(f"Thought: {content}")
        elif kind == "action":
            lines.append(f"Action: {content}")
        elif kind == "observation":
            lines.append(f"Observation: {content}")
        elif kind == "final":
            lines.append(f"Final: {content}")
    return "\n".join(lines)


def _tools_block(state: dict[str, Any], config: dict[str, Any]) -> str:
    """Describe available tools to the model."""
    manifest = config.get("_component", {}).get("manifest", {})
    tools = (
        state.get("available_tools")
        or config.get("available_tools")
        or manifest.get("tools")
        or []
    )
    if not tools:
        return "Available tools: (none)"
    rendered = []
    for tool in tools:
        if isinstance(tool, dict):
            rendered.append(f"- {tool.get('id')}: {tool.get('description', '')}")
        else:
            rendered.append(f"- {tool}")
    return "Available tools:\n" + "\n".join(rendered)


def react_planner(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Planner component: emit the next Action or FinalAnswer.

    A `plan_fn(state, config) -> Action | FinalAnswer` may be supplied in config
    to override model-based planning (used by tests and deterministic demos).
    Otherwise the resolved model client is prompted and its text parsed.
    """
    patch = react_state.init_state(state)
    working = {**state, **patch}
    working["iteration"] = int(working.get("iteration", 0)) + 1
    patch["iteration"] = working["iteration"]

    plan_fn = config.get("plan_fn")

    try:
        if callable(plan_fn):
            step = plan_fn(working, config)
        else:
            step = _plan_with_model(working, config)
    except MalformedActionError as exc:
        fallback_step = _fallback_step(working, config)
        if fallback_step is not None:
            step = fallback_step
        else:
            patch["errors"] = react_state.record_error(working, exc.to_dict())
            # Give the loop a chance to recover: stay on the act route with no
            # pending action so the router can decide (usually re-plan).
            patch["pending_action"] = None
            patch["route"] = react_state.ROUTE_ACT
            return patch
    except Exception:
        fallback_step = None if callable(plan_fn) else _fallback_step(working, config)
        if fallback_step is None:
            raise
        step = fallback_step

    if isinstance(step, FinalAnswer):
        patch.update(react_state.record_final(working, step))
        return patch

    if isinstance(step, Action):
        messages = react_state.record_action(working.get("messages", []), step)
        patch["messages"] = messages
        patch["pending_action"] = step.to_dict()
        patch["route"] = react_state.ROUTE_ACT
        return patch

    # Defensive: an override returned something unexpected.
    patch["errors"] = react_state.record_error(
        working,
        MalformedActionError(
            f"plan_fn returned {type(step).__name__}, expected Action|FinalAnswer"
        ).to_dict(),
    )
    patch["route"] = react_state.ROUTE_ACT
    patch["pending_action"] = None
    return patch


def _plan_with_model(state: dict[str, Any], config: dict[str, Any]) -> Action | FinalAnswer:
    """Prompt the resolved model client and parse its output."""
    manifest = config.get("_component", {}).get("manifest", {})
    app_prompt = str(config.get("prompt") or manifest.get("prompt") or "")
    model_decl = config.get("model") or manifest.get("model") or {}

    system_prompt = "\n\n".join(part for part in (app_prompt, CONTRACT_INSTRUCTIONS) if part)
    user_input = "\n\n".join(
        part
        for part in (
            f"Task: {state.get('input', '')}",
            _tools_block(state, config),
            f"Scratchpad:\n{build_scratchpad(state)}" if state.get("messages") else "",
        )
        if part
    )

    client = resolve_model_client(model_decl)
    result = client.generate(system_prompt=system_prompt, user_input=user_input)
    return parse_planner_output(result.text)


def _fallback_step(state: dict[str, Any], config: dict[str, Any]) -> Action | FinalAnswer | None:
    """Optional deterministic fallback selected via planner manifest strategy."""
    manifest = config.get("_component", {}).get("manifest", {})
    strategy = manifest.get("strategy") if isinstance(manifest.get("strategy"), dict) else {}
    mode = str(strategy.get("fallback") or "").strip().lower()

    if mode != "demo_chain_v1":
        return None

    observations = state.get("observations", [])
    if not observations:
        return Action(tool="calc.add", arguments={"a": 2, "b": 3})

    if len(observations) == 1:
        first = observations[0].get("content", {})
        total = first.get("sum", 0)
        return Action(tool="calc.mul", arguments={"a": total, "b": 4})

    last = observations[-1].get("content", {})
    product = last.get("product")
    return FinalAnswer(content=f"The result is {product}.")
