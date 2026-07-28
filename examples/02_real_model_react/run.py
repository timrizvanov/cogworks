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

Gateway mode (LiteLLM proxy fronting a local model + a cheap Bedrock model):
when `COGWORKS_GATEWAY_BASE_URL` is set, the same Plan is run twice — once via
the `fast` alias (local, e.g. Ollama) and once via `reasoning` (e.g. Bedrock) —
and each run prints which capability alias served it. See this example's README
for the `litellm.config.yaml` and startup recipe.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))

from provider import (
    gateway_base_url,
    has_openai_key,
    make_gateway_plan_fn,
    openai_plan_fn,
)

from cogworks.engine import assemble
from cogworks.execution import InProcessRuntime
from cogworks.patterns import get_pattern_dir
from cogworks_react.planner import react_planner

TASK = "add 2 and 3 then multiply by 4"


def _build(plan_fn: Any):
    """Assemble the ReAct app with `react.planner` bound to `plan_fn`."""
    app_dir = _ROOT / "apps" / "react-agent"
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


# Capability aliases the LiteLLM proxy routes on. See litellm.config.yaml.
GATEWAY_ALIASES = ("fast", "reasoning")


def _run_once(plan_fn: Any, label: str) -> int:
    """Assemble + run the Plan with `plan_fn`, print the outcome, return 0/1."""
    plan, registry = _build(plan_fn)
    final = InProcessRuntime(plan, registry).run({"input": TASK}, {})
    meta = final.get("react", {})
    print(f"[{label}] answer={final.get('result')!r} "
          f"iterations={meta.get('iterations')} errors={len(final.get('errors', []))}")
    # The task is deterministic arithmetic; a correct run mentions 20.
    return 0 if "20" in str(final.get("result", "")) else 1


def _run_gateway() -> int:
    """Run the same Plan once per capability alias through the LiteLLM gateway."""
    print(f"task    : {TASK}")
    print(f"gateway : {gateway_base_url()}")
    rc = 0
    for alias in GATEWAY_ALIASES:
        rc |= _run_once(make_gateway_plan_fn(alias), f"gateway:{alias}")
    return rc


def main() -> int:
    if gateway_base_url():
        return _run_gateway()

    if not has_openai_key():
        print("skipped (no model): set COGWORKS_GATEWAY_BASE_URL for the LiteLLM")
        print("gateway demo, or OPENAI_API_KEY for a direct OpenAI run.")
        print("For an offline, deterministic check, run: "
              "python3 examples/02_real_model_react/eval.py")
        return 0

    print(f"task    : {TASK}")
    return _run_once(openai_plan_fn, "openai")


if __name__ == "__main__":
    raise SystemExit(main())
