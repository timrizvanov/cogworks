"""langgraph_runtime.py — OPTIONAL adapter that compiles a Plan onto LangGraph.

This module is the only place that knows about LangGraph. It imports lazily so
that the core runtime never depends on it. If `langgraph` is not installed,
`is_available()` returns False and the engine transparently falls back to the
in-process executor (execution.py).

    from cogworks.langgraph_runtime import LangGraphRuntime, is_available

    if is_available():
        runtime = LangGraphRuntime(plan, registry)
        app = runtime.compile()
        app.invoke(initial_state)

compile() maps the neutral Plan onto a LangGraph StateGraph (nodes, edges,
and conditional routing).
"""

from __future__ import annotations

from typing import Any

from .conditions import evaluate
from .engine import Plan
from .tool_registry import ToolRegistry


def is_available() -> bool:
    """True if the optional langgraph dependency is importable."""
    try:
        import langgraph  # noqa: F401
    except ImportError:
        return False
    return True


class LangGraphRuntime:
    """Adapter: neutral Plan -> LangGraph StateGraph.

    The adapter maps our vocabulary onto LangGraph's:
        Node(kind=task)     -> add_node(component)
        Node(kind=selector) -> add_conditional_edges(router)
        Node(kind=terminal) -> edge to END
        plan.entry          -> set_entry_point
    """

    def __init__(self, plan: Plan, registry: ToolRegistry) -> None:
        if not is_available():
            raise RuntimeError(
                "LangGraph is not installed. Install with `pip install .[langgraph]` "
                "or use the in-process runtime (execution.InProcessRuntime)."
            )
        self.plan = plan
        self.registry = registry

    def _outgoing(self, node_id: str):
        """Edges whose source is `node_id`, in declaration order."""
        return [e for e in self.plan.edges if e.source == node_id]

    def _router_for(self, node_id: str):
        """Build a LangGraph routing function for a node with conditional edges.

        Returns callable(state) -> next node id (or "__end__"). Uses the shared
        condition evaluator so routing matches the in-process runtime exactly.
        """
        edges = self._outgoing(node_id)

        def _route(state: dict[str, Any]) -> str:
            fallback: str | None = None
            for edge in edges:
                if edge.condition is None:
                    fallback = fallback or edge.target
                    continue
                if evaluate(edge.condition, state):
                    return edge.target
            return fallback or "__end__"

        return _route

    def _node_callable(self, node):
        """Wrap a registered component to match in-process state semantics.

        The in-process executor keeps one shared state dict and applies each
        component's patch with ``state.update(patch)``, so accumulated keys
        (``iteration``, ``observations``, ``messages``) persist across steps.

        LangGraph, with a plain ``StateGraph(dict)`` schema and no per-key
        reducers, commits only the exact keys a node returns and drops the
        rest — which silently loses the loop's accumulated state and makes a
        ReAct loop run forever. To preserve identical behavior we merge the
        component's patch onto the incoming state and return the whole dict, so
        every channel carries forward exactly as in-process.
        """
        if self.registry.has(node.component_id):
            component = self.registry.get(node.component_id)
            config = dict(node.config)

            def _run(state: dict[str, Any]) -> dict[str, Any]:
                merged = dict(state)
                patch = component(state, config) or {}
                merged.update(patch)
                return merged

            return _run

        # Unregistered component: no-op that records a stub trace.
        def _stub(state: dict[str, Any]) -> dict[str, Any]:
            merged = dict(state)
            trace = list(state.get("_trace", []))
            clean_state = {k: v for k, v in state.items() if k != "_trace"}
            trace.append(
                {
                    "node": node.id,
                    "component": node.component_id,
                    "kind": node.kind,
                    "inputs": {"state": clean_state, "config": dict(node.config)},
                    "outputs": {},
                    "tokens": {},
                    "latency_ms": 0.0,
                    "failure": {"type": "MissingComponent", "message": "stub"},
                }
            )
            merged["_trace"] = trace
            return merged

        return _stub

    def compile(self):
        """Compile the neutral Plan into a runnable LangGraph app.

        Mapping:
            Node                 -> add_node(component)
            unconditional edge   -> add_edge(source, target)
            branching edges      -> add_conditional_edges(source, router)
            terminal node        -> add_edge(node, END)
            plan.entry           -> set_entry_point
        """
        from langgraph.graph import END, StateGraph

        graph = StateGraph(dict)

        for node in self.plan.nodes.values():
            graph.add_node(node.id, self._node_callable(node))

        # Group edges by source to decide static vs. conditional wiring.
        by_source: dict[str, list] = {}
        for edge in self.plan.edges:
            by_source.setdefault(edge.source, []).append(edge)

        for source, edges in by_source.items():
            has_condition = any(e.condition is not None for e in edges)
            if has_condition or len(edges) > 1:
                targets = {e.target: e.target for e in edges}
                targets["__end__"] = END
                graph.add_conditional_edges(source, self._router_for(source), targets)
            else:
                graph.add_edge(source, edges[0].target)

        for terminal in self.plan.terminals:
            graph.add_edge(terminal, END)

        if self.plan.entry:
            graph.set_entry_point(self.plan.entry)

        return graph.compile()
