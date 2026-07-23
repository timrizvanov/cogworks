"""Tests for ReAct contract parsing."""

from __future__ import annotations

import pytest

from agent_pattern_react.contracts import (
    Action,
    FinalAnswer,
    parse_planner_output,
)
from agent_pattern_react.errors import MalformedActionError


def test_parse_action_from_dict():
    step = parse_planner_output({"action": {"tool": "calc.add", "arguments": {"a": 1, "b": 2}}})
    assert isinstance(step, Action)
    assert step.tool == "calc.add"
    assert step.arguments == {"a": 1, "b": 2}


def test_parse_final_answer_from_dict():
    step = parse_planner_output({"final_answer": "done"})
    assert isinstance(step, FinalAnswer)
    assert step.content == "done"


def test_parse_action_from_json_string():
    step = parse_planner_output('{"action": {"tool": "text.echo", "arguments": {"text": "hi"}}}')
    assert isinstance(step, Action)
    assert step.tool == "text.echo"


def test_parse_strips_code_fence():
    fenced = '```json\n{"final_answer": "wrapped"}\n```'
    step = parse_planner_output(fenced)
    assert isinstance(step, FinalAnswer)
    assert step.content == "wrapped"


def test_action_defaults_empty_arguments():
    step = parse_planner_output({"action": {"tool": "text.echo"}})
    assert isinstance(step, Action)
    assert step.arguments == {}


def test_final_answer_non_string_is_serialized():
    step = parse_planner_output({"final_answer": {"value": 42}})
    assert isinstance(step, FinalAnswer)
    assert "42" in step.content


@pytest.mark.parametrize(
    "bad",
    [
        "not json at all",
        "{}",
        '{"action": {"arguments": {}}}',  # missing tool
        '{"action": {"tool": ""}}',  # empty tool
        '{"action": {"tool": "x", "arguments": []}}',  # arguments not object
        "[1, 2, 3]",  # not an object
    ],
)
def test_malformed_output_raises(bad):
    with pytest.raises(MalformedActionError):
        parse_planner_output(bad)
