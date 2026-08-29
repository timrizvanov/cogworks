"""contracts.py — the structured Thought/Action/Observation vocabulary of ReAct.

ReAct ("Reason + Act") is a loop: a planner emits either an *action* (a tool
call to run) or a *final answer* (it is done). Running an action produces an
*observation*, which is fed back to the planner on the next turn.

These dataclasses are the only ReAct-specific data shapes. Everything else in
this package reads/writes them on the shared state dict, so the methodology-
neutral runtime never has to know they exist.

    Action(tool="search.web", arguments={"query": "..."})
    Observation(tool="search.web", content="...", ok=True)
    FinalAnswer(content="...")

`parse_planner_output` turns a model's text (JSON) into one of these, which is
what lets a plain text model drive a ReAct loop without native tool-calling.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from .errors import MalformedActionError


@dataclass(frozen=True)
class Action:
    """A tool the planner wants to run, with its arguments."""

    tool: str
    arguments: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"tool": self.tool, "arguments": dict(self.arguments)}


@dataclass(frozen=True)
class Observation:
    """The result of running an Action, fed back to the planner."""

    tool: str
    content: Any
    ok: bool = True
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "content": self.content,
            "ok": self.ok,
            "error": self.error,
        }


@dataclass(frozen=True)
class FinalAnswer:
    """The planner is done; `content` is the answer to return."""

    content: str

    def to_dict(self) -> dict[str, Any]:
        return {"content": self.content}


def parse_planner_output(raw: str | dict[str, Any]) -> Action | FinalAnswer:
    """Parse a planner's output into an Action or a FinalAnswer.

    Accepts either an already-decoded dict or a JSON string (optionally wrapped
    in a ```json fence, which models love to add). The contract is:

        {"action": {"tool": "...", "arguments": {...}}}   -> Action
        {"final_answer": "..."}                            -> FinalAnswer

    Raises MalformedActionError on anything else so the router can turn it into
    a structured error rather than crashing the run.
    """
    data = _coerce_to_dict(raw)

    if "final_answer" in data:
        answer = data["final_answer"]
        if not isinstance(answer, str):
            answer = json.dumps(answer)
        return FinalAnswer(content=answer)

    if "action" in data:
        action = data["action"]
        if not isinstance(action, dict) or "tool" not in action:
            raise MalformedActionError(
                "action must be an object with a 'tool' field", payload=action
            )
        tool = action["tool"]
        if not isinstance(tool, str) or not tool.strip():
            raise MalformedActionError("action.tool must be a non-empty string", payload=action)
        arguments = action.get("arguments", {})
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            raise MalformedActionError(
                "action.arguments must be an object", payload=action
            )
        return Action(tool=tool.strip(), arguments=arguments)

    raise MalformedActionError(
        "planner output must contain 'action' or 'final_answer'", payload=data
    )


def _coerce_to_dict(raw: str | dict[str, Any]) -> dict[str, Any]:
    """Best-effort decode of raw planner output into a dict."""
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        raise MalformedActionError(
            f"planner output must be a string or dict, got {type(raw).__name__}",
            payload=raw,
        )

    text = raw.strip()
    # Strip a ```json ... ``` (or bare ``` ... ```) fence if present.
    if text.startswith("```"):
        text = text.split("\n", 1)[-1] if "\n" in text else text[3:]
        text = text.removesuffix("```")
        text = text.strip()
        if text.startswith("json"):
            text = text[4:].strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        data = _extract_embedded_json_object(text)
        if data is None:
            raise MalformedActionError(
                f"planner output is not valid JSON: {exc}", payload=raw
            ) from exc

    if not isinstance(data, dict):
        raise MalformedActionError(
            "planner output JSON must be an object", payload=data
        )
    return data


def _extract_embedded_json_object(text: str) -> dict[str, Any] | None:
    """Best-effort extraction of the last JSON object embedded in free text."""
    decoder = json.JSONDecoder()
    last_obj: dict[str, Any] | None = None
    last_contract_obj: dict[str, Any] | None = None

    for i, ch in enumerate(text):
        if ch != "{":
            continue
        try:
            obj, _ = decoder.raw_decode(text[i:])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            last_obj = obj
            if "action" in obj or "final_answer" in obj:
                last_contract_obj = obj

    return last_contract_obj or last_obj
