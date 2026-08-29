"""Tests for the ReAct planner component."""

from __future__ import annotations

from cogworks_react.contracts import Action, FinalAnswer
from cogworks_react.planner import _tools_block, react_planner


def test_tools_block_uses_manifest_tools_by_default():
    config = {
        "_component": {
            "manifest": {"tools": ["calc.add", "calc.mul"]}
        }
    }

    assert _tools_block({}, config) == "Available tools:\n- calc.add\n- calc.mul"


def test_planner_emits_action_and_routes_act():
    def plan_fn(state, config):
        return Action(tool="calc.add", arguments={"a": 1, "b": 2})

    patch = react_planner({"input": "add"}, {"plan_fn": plan_fn})

    assert patch["route"] == "act"
    assert patch["pending_action"] == {"tool": "calc.add", "arguments": {"a": 1, "b": 2}}
    assert patch["iteration"] == 1


def test_planner_emits_final_answer_and_routes_finish():
    def plan_fn(state, config):
        return FinalAnswer(content="answer")

    patch = react_planner({"input": "q"}, {"plan_fn": plan_fn})

    assert patch["route"] == "finish"
    assert patch["final_answer"] == "answer"
    assert patch["pending_action"] is None


def test_planner_increments_iteration():
    def plan_fn(state, config):
        return FinalAnswer(content="x")

    patch = react_planner({"input": "q", "iteration": 4}, {"plan_fn": plan_fn})
    assert patch["iteration"] == 5


def test_planner_malformed_model_output_records_error():
    # No plan_fn -> uses model client. The mock returns the user input verbatim,
    # which is not valid JSON, so the planner records a malformed_action error
    # and stays on the act route instead of crashing.
    patch = react_planner({"input": "hello"}, {})

    assert patch["route"] == "act"
    assert patch["pending_action"] is None
    assert patch["errors"][-1]["type"] == "malformed_action"


def test_planner_manifest_fallback_handles_model_connection_failure(monkeypatch):
    class FailingClient:
        def generate(self, *, system_prompt, user_input):
            raise ConnectionError("local model unavailable")

    monkeypatch.setattr(
        "cogworks_react.planner.resolve_model_client",
        lambda model: FailingClient(),
    )
    config = {
        "_component": {
            "manifest": {"strategy": {"fallback": "demo_chain_v1"}}
        }
    }

    patch = react_planner({"input": "add 2 and 3"}, config)

    assert patch["route"] == "act"
    assert patch["pending_action"] == {
        "tool": "calc.add",
        "arguments": {"a": 2, "b": 3},
    }


def test_planner_bad_plan_fn_return_records_error():
    def plan_fn(state, config):
        return "not a step"

    patch = react_planner({"input": "q"}, {"plan_fn": plan_fn})
    assert patch["errors"][-1]["type"] == "malformed_action"
    assert patch["route"] == "act"
