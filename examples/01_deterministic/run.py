"""Run the deterministic manifest-candidate demo without a model client."""

from __future__ import annotations

from math import isclose
from pathlib import Path

from cogworks.engine import assemble_with_registry
from cogworks.execution import InProcessRuntime
from cogworks.loader import get_app_pattern_name
from cogworks.patterns import get_pattern_dir

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    app_dir = ROOT / "apps" / "meta-loop"
    with get_pattern_dir(get_app_pattern_name(app_dir)) as pattern_dir:
        plan, registry = assemble_with_registry(str(app_dir), str(pattern_dir))

    final = InProcessRuntime(plan, registry).run({"input": "optimize"}, {})
    scores = [item["score"] for item in final.get("score_history", [])]

    print(f"result: {final.get('result')}")
    print("scores: " + ", ".join(f"{score:.2f}" for score in scores))

    winner = final.get("winner", {})
    score = float(winner.get("score", 0.0))
    return 0 if winner.get("iteration") == 3 and isclose(score, 1.0) else 1


if __name__ == "__main__":
    raise SystemExit(main())