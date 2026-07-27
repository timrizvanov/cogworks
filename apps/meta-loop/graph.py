from __future__ import annotations

from pathlib import Path
from typing import Any

from cogworks.engine import assemble
from cogworks.patterns import get_pattern_dir
from cogworks.tool_registry import ToolRegistry

_APP_DIR = Path(__file__).parent
#: The bundled pattern this example builds on, resolved lazily in build_graph().
_PATTERN_NAME = "best-of-n-pattern"


def _settings(config: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    max_iterations = int(state.get("max_iterations") or config.get("max_iterations") or 3)
    return {
        "max_iterations": max_iterations,
        "candidate_task_ids": list(config.get("candidate_task_ids") or ["agent.template"]),
        "candidate_evaluator_ids": list(config.get("candidate_evaluator_ids") or ["evaluator.template"]),
        "candidate_finalize_ids": list(config.get("candidate_finalize_ids") or ["tool.template"]),
        "prompt_seed": str(state.get("prompt_seed") or config.get("prompt_seed") or ""),
    }


def meta_selector(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    settings = _settings(config, state)
    iteration = int(state.get("iteration", 0))
    route = "sample" if iteration < settings["max_iterations"] else "finalize"
    return {"route": route}


def meta_construct_run_rewrite(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    settings = _settings(config, state)
    iteration = int(state.get("iteration", 0)) + 1

    task_id = settings["candidate_task_ids"][(iteration - 1) % len(settings["candidate_task_ids"])]
    evaluator_id = settings["candidate_evaluator_ids"][(iteration - 1) % len(settings["candidate_evaluator_ids"])]
    finalize_id = settings["candidate_finalize_ids"][(iteration - 1) % len(settings["candidate_finalize_ids"])]

    prompt = f"{settings['prompt_seed']} Variant {iteration}."
    stage_prefix = f"[candidate-{iteration}] "

    candidate = {
        "iteration": iteration,
        "fills": {
            "task": task_id,
            "evaluator": evaluator_id,
            "finalize": finalize_id,
            "selector": "pattern.selector",
        },
        "stage_configs": {
            "task": {"output_prefix": stage_prefix},
            "evaluator": {"pass_threshold": 0.6},
        },
        "prompt_manifests": {
            task_id: {
                "prompt": prompt,
                "strategy": {"output_prefix": stage_prefix},
            }
        },
    }

    candidates = list(state.get("candidates", []))
    candidates.append(candidate)

    return {
        "iteration": iteration,
        "candidate": candidate,
        "candidates": candidates,
        "draft": f"candidate-{iteration}",
    }


def meta_evaluator(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    candidate = dict(state.get("candidate") or {})
    iteration = int(candidate.get("iteration") or state.get("iteration") or 1)

    # Deterministic score: later iterations improve slightly.
    base = 0.4
    increment = 0.2
    overall = min(1.0, base + (iteration * increment))

    metric = {
        "overall": overall,
        "dimensions": {
            "iteration_bonus": min(1.0, iteration * increment),
            "has_prompt_manifest": 1.0 if candidate.get("prompt_manifests") else 0.0,
        },
        "passed": overall >= float(config.get("pass_threshold", 0.6)),
    }

    scored_candidate = dict(candidate)
    scored_candidate["score"] = metric["overall"]

    best = dict(state.get("winner") or {})
    if not best or float(scored_candidate["score"]) >= float(best.get("score", -1.0)):
        best = scored_candidate

    history = list(state.get("score_history", []))
    history.append({"iteration": iteration, "score": metric["overall"]})

    return {
        "score": metric,
        "winner": best,
        "score_history": history,
    }


def meta_finalize(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    winner = dict(state.get("winner") or {})
    result = f"optimizer-finished: kept iteration {winner.get('iteration', 'n/a')}"
    return {"winner": winner, "result": result}


def build_registry() -> ToolRegistry:
    return ToolRegistry()


def build_graph():
    registry = build_registry()
    with get_pattern_dir(_PATTERN_NAME) as pattern_dir:
        plan = assemble(str(_APP_DIR), str(pattern_dir), registry=registry)

    from cogworks.langgraph_runtime import LangGraphRuntime, is_available

    if is_available():
        return LangGraphRuntime(plan, registry).compile()

    from cogworks.execution import InProcessRuntime

    runtime = InProcessRuntime(plan, registry)

    class _App:
        def invoke(self, state: dict[str, Any], config: dict[str, Any] | None = None):
            return runtime.run(dict(state), config or {})

    return _App()


if __name__ == "__main__":
    app = build_graph()
    print(app.invoke({"input": "optimize"}))
