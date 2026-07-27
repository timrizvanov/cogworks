#!/usr/bin/env python3
"""02 · Offline eval harness for the ReAct loop.

Runs a handful of cases through the *same* neutral Plan the live model uses, but
with a deterministic `ScriptedProvider` standing in for the model — so it needs
no API key and always produces the same result. Each scripted output is parsed
through the real contract parser, so this exercises the genuine parse / route /
recover path, not a shortcut.

Two things it proves:
  1. The ReAct loop reaches the correct final answer for representative tasks.
  2. When the "model" returns malformed output, the loop *recovers* (records a
     structured error and re-plans) instead of crashing.

Run from the repository root (no key needed):

    python3 examples/02_real_model_react/eval.py

Exit code is 0 only if every case passes.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))

from provider import ScriptedProvider

from cogworks.engine import assemble
from cogworks.execution import InProcessRuntime
from cogworks.patterns import get_pattern_dir
from cogworks_react.planner import react_planner

# --- canned raw "model" outputs --------------------------------------------
# The sample task is "add 2 and 3 then multiply by 4": add(2,3) -> mul(5,4) -> 20.
ADD = '{"action": {"tool": "calc.add", "arguments": {"a": 2, "b": 3}}}'
MUL = '{"action": {"tool": "calc.mul", "arguments": {"a": 5, "b": 4}}}'
FINAL_20 = '{"final_answer": "The result is 20.0."}'
FENCED_ADD = '```json\n' + ADD + '\n```'  # models love fences; parser strips them
MALFORMED = "here you go: {oops not json at all}"  # -> MalformedActionError -> recover
ECHO = '{"action": {"tool": "text.echo", "arguments": {"text": "hi"}}}'
FINAL_HI = '{"final_answer": "hi"}'


@dataclass
class Case:
    name: str
    task: str
    outputs: list[str]
    expect_in_answer: str
    expect_recovery: bool = False


CASES: list[Case] = [
    Case("arithmetic", "add 2 and 3 then multiply by 4",
         [ADD, MUL, FINAL_20], "20"),
    Case("fenced_json", "add 2 and 3 then multiply by 4",
         [FENCED_ADD, MUL, FINAL_20], "20"),
    Case("echo_then_final", "echo hi",
         [ECHO, FINAL_HI], "hi"),
    Case("malformed_recovers", "add 2 and 3 then multiply by 4",
         [MALFORMED, ADD, MUL, FINAL_20], "20", expect_recovery=True),
]


def _build(plan_fn: Callable[..., Any]):
    """Assemble the ReAct app with `react.planner` bound to `plan_fn`."""
    app_dir = _ROOT / "apps" / "react-agent-example"
    sys.path.insert(0, str(app_dir))
    import importlib

    react = importlib.import_module("graph")
    registry = react.build_registry()

    def planner(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
        return react_planner(state, {**config, "plan_fn": plan_fn})

    registry.register("react.planner", planner, metadata={"react": "planner"})
    with get_pattern_dir("react-agent-pattern") as pattern_dir:
        plan = assemble(str(app_dir), str(pattern_dir), registry=registry)
    sys.path.pop(0)
    return plan, registry


def _run_case(case: Case) -> tuple[bool, str]:
    plan, registry = _build(ScriptedProvider(case.outputs))
    final = InProcessRuntime(plan, registry).run({"input": case.task}, {})
    answer = str(final.get("result", ""))
    errors = final.get("errors", [])

    if case.expect_in_answer not in answer:
        return False, f"answer {answer!r} missing {case.expect_in_answer!r}"
    if case.expect_recovery and not errors:
        return False, "expected a recorded error (malformed output) but found none"
    if case.expect_recovery:
        return True, f"recovered after {len(errors)} error(s); answer={answer!r}"
    return True, f"answer={answer!r}"


def main() -> int:
    passed = 0
    for case in CASES:
        ok, detail = _run_case(case)
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {case.name:20s} {detail}")
        passed += ok

    total = len(CASES)
    print(f"\n{passed}/{total} passed")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
