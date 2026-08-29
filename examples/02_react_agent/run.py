"""Run the manifest-driven ReAct agent with its local Ollama binding."""

from __future__ import annotations

from pathlib import Path

from cogworks.engine import run
from cogworks.loader import get_app_pattern_name
from cogworks.patterns import get_pattern_dir

ROOT = Path(__file__).resolve().parents[2]
TASK = "add 2 and 3 then multiply by 4"


def main() -> int:
    app_dir = ROOT / "apps" / "react-agent"
    with get_pattern_dir(get_app_pattern_name(app_dir)) as pattern_dir:
        final = run(str(app_dir), str(pattern_dir), {"input": TASK})

    summary = final.get("react", {})
    result = final.get("result")
    print(f"result: {result}")
    print(
        f"iterations: {summary.get('iterations')}, "
        f"observations: {summary.get('observations')}, "
        f"errors: {summary.get('errors')}"
    )
    return 0 if "20" in str(result) else 1


if __name__ == "__main__":
    raise SystemExit(main())