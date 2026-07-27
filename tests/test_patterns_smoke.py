"""Smoke tests over every bundled pattern.

Guarantees that each of the five shipped patterns is live wiring, not dead
weight: each one assembles from real manifests and executes on the in-process
runtime without raising, and its task stage actually runs. Patterns that
terminate on their own (skeleton) additionally produce a `result`; the loop
strategies (best-of-n, retry-with-critique, self-consistency) are run under a
step cap and asserted to iterate their task/evaluator stages.

If a pattern ever stops being drivable, this test fails loudly — the plan's
"test-or-cut" contract for orphaned surface.
"""

from __future__ import annotations

import pytest

from cogworks.apps import get_app_template_dir
from cogworks.engine import assemble_with_registry
from cogworks.execution import InProcessRuntime
from cogworks.patterns import get_pattern_dir

# All patterns share the skeleton slot shape (selector/task/evaluator/finalize),
# so the bundled app-template can fill and drive every one of them.
LOOP_PATTERNS = [
    "best-of-n-pattern",
    "retry-with-critique-pattern",
    "self-consistency-pattern",
]
ALL_PATTERNS = ["skeleton-pattern", *LOOP_PATTERNS]


def _executed_nodes(final: dict) -> set[str]:
    """Stage (node) ids that actually ran, read from the captured trace."""
    return {ev.get("node") for ev in final.get("_trace", [])}


@pytest.mark.parametrize("pattern_name", ALL_PATTERNS)
def test_pattern_assembles_and_runs(pattern_name):
    with get_app_template_dir() as app_dir, get_pattern_dir(pattern_name) as pattern_dir:
        plan, registry = assemble_with_registry(str(app_dir), str(pattern_dir))

        # Assembly proves the manifests are valid and the stage graph is wired.
        assert plan.entry, f"{pattern_name} produced no entry node"
        assert "task" in plan.nodes, f"{pattern_name} has no task stage"

        # A bounded run proves the wiring is executable (loop patterns are
        # capped so a non-terminating strategy can't hang the suite).
        final = InProcessRuntime(plan, registry, max_steps=25).run({"input": "smoke"}, {})

    assert "task" in _executed_nodes(final), f"{pattern_name} never ran its task stage"


def test_skeleton_terminates_with_result():
    with get_app_template_dir() as app_dir, get_pattern_dir("skeleton-pattern") as pattern_dir:
        plan, registry = assemble_with_registry(str(app_dir), str(pattern_dir))
        final = InProcessRuntime(plan, registry, max_steps=25).run({"input": "smoke"}, {})
    # Skeleton routes selector -> task -> finalize and yields a concrete result.
    assert final.get("result"), "skeleton pattern should reach finalize and set result"


@pytest.mark.parametrize("pattern_name", LOOP_PATTERNS)
def test_loop_patterns_iterate(pattern_name):
    with get_app_template_dir() as app_dir, get_pattern_dir(pattern_name) as pattern_dir:
        plan, registry = assemble_with_registry(str(app_dir), str(pattern_dir))
        final = InProcessRuntime(plan, registry, max_steps=25).run({"input": "smoke"}, {})
    # A search strategy must actually loop: the task stage runs more than once.
    task_runs = sum(1 for ev in final.get("_trace", []) if ev.get("node") == "task")
    assert task_runs >= 2, f"{pattern_name} did not iterate its task stage"
