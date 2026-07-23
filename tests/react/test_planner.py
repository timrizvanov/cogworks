"""Tests for the ReAct planner component."""

from __future__ import annotations

from agent_pattern_react.contracts import Action, FinalAnswer
from agent_pattern_react.planner import react_planner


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


def test_planner_bad_plan_fn_return_records_error():
    def plan_fn(state, config):
        return "not a step"

    patch = react_planner({"input": "q"}, {"plan_fn": plan_fn})
    assert patch["errors"][-1]["type"] == "malformed_action"
    assert patch["route"] == "act"
