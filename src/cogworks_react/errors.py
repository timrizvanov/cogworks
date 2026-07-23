"""errors.py — structured ReAct failure types.

ReAct runs are long-lived loops driven by imperfect model output, so failures
are *expected* and must be handled as data, not crashes. Each error carries
enough context for the router to record it on state and let the planner recover
on the next turn (or for the finalizer to surface it cleanly).

All errors subclass ReActError so callers can catch the whole family.
"""

from __future__ import annotations

from typing import Any


class ReActError(Exception):
    """Base class for all ReAct-specific failures."""

    #: Short, stable code used when serializing the error onto state.
    code = "react_error"

    def __init__(self, message: str, *, payload: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.payload = payload

    def to_dict(self) -> dict[str, Any]:
        return {"type": self.code, "message": self.message, "payload": self.payload}


class MalformedActionError(ReActError):
    """The planner produced output that is not a valid Action/FinalAnswer."""

    code = "malformed_action"


class UnknownToolError(ReActError):
    """The planner asked for a tool that is not registered/allowed."""

    code = "unknown_tool"


class ToolArgumentError(ReActError):
    """A tool was called with arguments that fail its schema."""

    code = "tool_argument_error"


class ToolExecutionError(ReActError):
    """A tool raised while running."""

    code = "tool_execution_error"
