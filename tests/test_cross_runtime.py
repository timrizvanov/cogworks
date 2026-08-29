"""Cross-runtime equivalence: the same neutral Plan on two runtimes.

This is the test that turns "framework-agnostic" from a claim into a proof. It
assembles the react-agent app once, then runs the identical Plan on the
in-process executor and (when installed) on the LangGraph adapter, and asserts
the two final states are identical after stripping nondeterministic keys.

The LangGraph leg is skipped when the optional dependency is absent, so the
suite stays green on a base install; CI installs `.[langgraph]` so this leg
actually runs there.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any

import pytest

from cogworks.engine import assemble_with_registry
from cogworks.execution import InProcessRuntime
from cogworks.langgraph_runtime import LangGraphRuntime, is_available
from cogworks.patterns import get_pattern_dir

_ROOT = Path(__file__).resolve().parents[1]
_APP_DIR = _ROOT / "apps" / "react-agent"
_TASK = "add 2 and 3 then multiply by 4"

# Keys whose values are timing/environment-dependent and must be ignored when
# comparing final states between runtimes.
_NONDETERMINISTIC = {"_trace"}


def _load_react_graph():
    """Import the react-agent graph module (provides build_registry)."""
    if str(_APP_DIR) not in sys.path:
        sys.path.insert(0, str(_APP_DIR))
    return importlib.import_module("graph")


def _normalize(state: dict[str, Any]) -> dict[str, Any]:
    """Drop nondeterministic keys so two runtimes can be compared for equality."""
    return {k: v for k, v in state.items() if k not in _NONDETERMINISTIC}


@pytest.fixture
def react_graph():
    return _load_react_graph()


def test_inprocess_baseline_produces_answer(react_graph):
    with get_pattern_dir("react-agent-pattern") as pattern_dir:
        plan, registry = assemble_with_registry(
            str(_APP_DIR),
            str(pattern_dir),
            registry=react_graph.build_registry(),
        )
    final = InProcessRuntime(plan, registry).run({"input": _TASK}, {})
    # The ReAct agent solves (2 + 3) * 4 = 20.
    assert "20" in str(final.get("result"))


@pytest.mark.skipif(not is_available(), reason="langgraph not installed")
def test_inprocess_and_langgraph_agree(react_graph):
    with get_pattern_dir("react-agent-pattern") as pattern_dir:
        app_dir = str(_APP_DIR)
        pattern = str(pattern_dir)

        # Assemble the SAME neutral Plan shape for each runtime, with a fresh
        # registry each time (components are stateless but registries are not
        # meant to be shared across runs).
        plan_ip, registry_ip = assemble_with_registry(
            app_dir,
            pattern,
            registry=react_graph.build_registry(),
        )
        ip_final = InProcessRuntime(plan_ip, registry_ip).run(
            {"input": _TASK}, {}
        )

        plan_lg, registry_lg = assemble_with_registry(
            app_dir,
            pattern,
            registry=react_graph.build_registry(),
        )
        lg_app = LangGraphRuntime(plan_lg, registry_lg).compile()
        lg_final = lg_app.invoke({"input": _TASK})

    assert _normalize(ip_final) == _normalize(lg_final)
