#!/usr/bin/env python3
"""02 · Real-model ReAct — the same Plan, driven by a live LLM.

This runs the bundled ReAct example app's neutral Plan, but swaps the
deterministic demo brain for a real OpenAI model. The orchestration, the Plan,
and the runtime are unchanged — only the `plan_fn` bound to the planner differs.
That is the point of the pattern: the model is a component, not the framework.

It is **env-gated**: with no `OPENAI_API_KEY` it prints a skip line and exits 0,
so it is safe to run anywhere. For a deterministic, fully offline check of the
same loop (including malformed-output recovery), run `eval.py` instead.

Run from the repository root:

    export OPENAI_API_KEY=...        # optional; omit to skip
    pip install openai               # only needed for the live run
    python3 examples/02_real_model_react/run.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))

from provider import has_openai_key, openai_plan_fn

from cogworks.engine import assemble
from cogworks.execution import InProcessRuntime
from cogworks.patterns import get_pattern_dir
from cogworks_react.planner import react_planner

TASK = "add 2 and 3 then multiply by 4"


def _build(plan_fn: Any):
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


def main() -> int:
    if not has_openai_key():
        print("skipped (no key): set OPENAI_API_KEY to run the live model.")
        print("For an offline, deterministic check, run: "
              "python3 examples/02_real_model_react/eval.py")
        return 0

    plan, registry = _build(openai_plan_fn)
    final = InProcessRuntime(plan, registry).run({"input": TASK}, {})

    meta = final.get("react", {})
    print(f"task    : {TASK}")
    print(f"answer  : {final.get('result')}")
    print(f"iterations={meta.get('iterations')} errors={len(final.get('errors', []))}")
    # The task is deterministic arithmetic; a correct run mentions 20.
    return 0 if "20" in str(final.get("result", "")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
