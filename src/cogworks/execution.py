"""execution.py — the default, framework-agnostic in-process executor.

This runs a Plan (from engine.py) with plain Python: no external orchestration
framework required. It exists so the pattern is usable *before* you opt into
LangGraph, and so tests can run without heavy dependencies.

The executor walks nodes starting at `plan.entry`, applies each bound
component's state patch, and follows the first matching edge. Selector nodes
choose the next branch via a conditional edge.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .conditions import evaluate
from .engine import Plan
from .tool_registry import ToolRegistry

# A per-node observability callback. It receives the trace record for each node
# as it finishes executing. This is the single seam examples use to export
# traces (e.g. to OpenTelemetry) without the core taking on any dependency.
OnNode = Callable[[dict[str, Any]], None]


class InProcessRuntime:
    """A minimal state-machine executor for a Plan."""

    def __init__(
        self,
        plan: Plan,
        registry: ToolRegistry,
        max_steps: int = 100,
        on_node: OnNode | None = None,
    ) -> None:
        self.plan = plan
        self.registry = registry
        self.max_steps = max_steps
        # Optional observability hook, invoked once per executed node with that
        # node's trace record. Zero-dependency: the core never inspects it.
        self.on_node = on_node

    def _next_node(self, current: str, state: dict[str, Any]) -> str | None:
        """Return the id of the next node, or None to stop.

        Conditional edges are evaluated in declaration order; the first edge
        whose condition is truthy wins. An unconditional edge (condition is
        None) always matches and acts as the default/fallthrough.
        """
        fallback: str | None = None
        for edge in self.plan.edges:
            if edge.source != current:
                continue
            if edge.condition is None:
                # Remember as default, but let conditional edges take priority
                # if they were declared before it.
                if fallback is None:
                    fallback = edge.target
                continue
            if evaluate(edge.condition, state):
                return edge.target
        return fallback

    def run(self, state: dict[str, Any], config: dict[str, Any] | None = None) -> dict[str, Any]:
        """Execute the plan and return the final state.

        Args:
            state: initial state (should satisfy input.schema.json).
            config: per-run configuration passed to every component.
        """
        config = config or {}
        current: str | None = self.plan.entry
        steps = 0

        while current is not None and steps < self.max_steps:
            steps += 1
            node = self.plan.nodes.get(current)
            if node is None:
                raise KeyError(f"Plan references unknown node '{current}'")

            if self.registry.has(node.component_id):
                component = self.registry.get(node.component_id)
                patch = component(state, {**config, **node.config})
                if patch:
                    state.update(patch)
                record: dict[str, Any] = {
                    "node": node.id,
                    "component": node.component_id,
                    "kind": node.kind,
                    "failure": None,
                }
            else:
                # Scaffold behavior: record that we would have run this node.
                clean_state = {k: v for k, v in state.items() if k != "_trace"}
                record = {
                    "node": node.id,
                    "component": node.component_id,
                    "kind": node.kind,
                    "inputs": {"state": clean_state, "config": dict(node.config)},
                    "outputs": {},
                    "tokens": {},
                    "latency_ms": 0.0,
                    "failure": {"type": "MissingComponent", "message": "stub"},
                }
                state.setdefault("_trace", []).append(record)

            if self.on_node is not None:
                self.on_node(record)

            if current in self.plan.terminals:
                break
            current = self._next_node(current, state)

        return state
