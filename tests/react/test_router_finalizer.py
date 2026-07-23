"""Tests for the ReAct router (loop guard) and finalizer."""

from __future__ import annotations

from agent_pattern_react.router import react_router
from agent_pattern_react.finalizer import react_finalizer


def test_router_preserves_act_under_cap():
    patch = react_router({"iteration": 1}, {"max_iterations": 6})
    assert patch["route"] == "act"


def test_router_respects_planner_finish():
    patch = react_router({"route": "finish", "final_answer": "done"}, {})
    assert patch["route"] == "finish"


def test_router_forces_finish_at_cap():
    state = {"iteration": 6, "observations": [{"content": {"sum": 5}}]}
    patch = react_router(state, {"max_iterations": 6})

    assert patch["route"] == "finish"
    assert "final_answer" in patch
    assert patch["errors"][-1]["type"] == "iteration_limit"


def test_finalizer_promotes_final_answer_to_result():
    state = {"final_answer": "42", "iteration": 3, "observations": [{}], "errors": []}
    patch = react_finalizer(state, {})

    assert patch["result"] == "42"
    assert patch["react"]["iterations"] == 3
    assert patch["react"]["observations"] == 1


def test_finalizer_falls_back_to_last_observation():
    state = {"observations": [{"content": {"sum": 9}}], "iteration": 2}
    patch = react_finalizer(state, {})
    assert patch["result"] == {"sum": 9}
