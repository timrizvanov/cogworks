"""engine.py — resolve a loaded pattern into an executable plan.

The engine is the framework-agnostic heart of the runtime. It:

  1. takes a LoadedPattern (from loader.py) and a ToolRegistry,
  2. resolves each workflow stage to a bound component + routing rule,
  3. produces a `Plan` (nodes + edges + entry/exit) that any runtime can run.

The Plan is a neutral intermediate representation. The in-process executor
(execution.py) and the LangGraph adapter (langgraph_runtime.py) both consume
the same Plan, which is what makes the pattern framework-agnostic.

STUB: plan-building shape is defined; edge/selector resolution is a TODO.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from typing import Any

from .loader import LoadedPattern, load_app, validate
from .tool_registry import ToolRegistry


@dataclass
class Node:
    """A single stage bound to a component id."""

    id: str
    component_id: str
    kind: str = "task"  # task | evaluator | selector | terminal
    config: dict[str, Any] = field(default_factory=dict)


@dataclass
class Edge:
    """A directed edge. `condition` is None for unconditional edges."""

    source: str
    target: str
    condition: str | None = None


@dataclass
class Plan:
    """Neutral, runtime-independent execution plan."""

    entry: str = ""
    nodes: dict[str, Node] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)
    terminals: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


def build_plan(loaded: LoadedPattern, registry: ToolRegistry) -> Plan:
    """Compile manifests + registry into a neutral Plan.

    TODO(scaffold): fully resolve:
      - workflow.stages -> Node(kind=task|selector|terminal)
      - workflow.edges + pattern.conditional_edges -> Edge(condition=...)
      - selector stages -> dynamic routing functions
      - app.yaml slot fills -> per-node config
    """
    plan = Plan(metadata={"contracts_version": loaded.pattern.get("contracts_version")})

    # app.yaml slot fills override the workflow's default component per stage id,
    # so the same skeleton runs different concrete agents/tools per app.
    fills: dict[str, Any] = loaded.app.get("fills", {})

    for stage in loaded.workflow.get("stages", []):
        stage_id = stage["id"]
        component_id = fills.get(stage_id, stage.get("component", stage_id))
        stage_config = stage.get("config", {})
        trace_config = {
            "_trace_node": stage_id,
            "_trace_component": component_id,
            "_trace_kind": stage.get("kind", "task"),
        }
        node = Node(
            id=stage_id,
            component_id=component_id,
            kind=stage.get("kind", "task"),
            config={**trace_config, **stage_config},
        )
        plan.nodes[node.id] = node
        if node.kind == "terminal":
            plan.terminals.append(node.id)

    plan.entry = loaded.workflow.get("entry", next(iter(plan.nodes), ""))

    # 1) Unconditional/static edges from workflow.yaml.
    for edge in loaded.workflow.get("edges", []):
        plan.edges.append(
            Edge(source=edge["from"], target=edge["to"], condition=edge.get("when"))
        )

    # 2) Conditional (dynamic-routing) edges from the pattern skeleton. Each
    #    `conditional_edges[*].branches[*]` becomes a conditioned Edge. This is
    #    the reusable routing shape that selector stages drive.
    for routing in loaded.pattern.get("conditional_edges", []):
        source = routing["from"]
        for branch in routing.get("branches", []):
            plan.edges.append(
                Edge(source=source, target=branch["to"], condition=branch.get("when"))
            )

    return plan


def assemble_with_registry(
    app_dir: str, pattern_dir: str, registry: ToolRegistry | None = None
) -> tuple[Plan, ToolRegistry]:
    """load -> validate -> register components -> build plan, returning both.

    Returns the Plan *and* the populated registry so callers (like the CLI) can
    execute it on a runtime without re-loading components.
    """
    loaded = load_app(app_dir, pattern_dir)
    errors = validate(loaded)
    if errors:
        raise ValueError("Manifest validation failed:\n  - " + "\n  - ".join(errors))

    registry = registry or ToolRegistry()
    # Load both agent and tool components; code-registered ids win over manifest
    # entrypoints (skip_existing=True), so graph.py registrations are respected.
    # File-path entrypoints resolve relative to the app dir. Import failures are
    # collected (not raised) so assembly stays resilient — unresolved ids simply
    # run as stub-trace nodes on the in-process runtime.
    from pathlib import Path

    base = Path(app_dir).resolve()
    registry.load_from_manifests(loaded.agents, base_dir=base)
    registry.load_from_manifests(loaded.tools, base_dir=base)

    # Provide built-in `pattern.*` defaults (selector/finalize/passthrough) for
    # any slot not already supplied by app code or manifests. This makes a
    # pattern runnable out of the box; apps override by binding their own ids.
    from .builtins import register_defaults

    register_defaults(registry)
    return build_plan(loaded, registry), registry


def assemble(app_dir: str, pattern_dir: str, registry: ToolRegistry | None = None) -> Plan:
    """Top-level convenience: load -> validate -> register tools -> build plan."""
    plan, _ = assemble_with_registry(app_dir, pattern_dir, registry)
    return plan


def run(
    app_dir: str,
    pattern_dir: str,
    state: dict[str, Any],
    *,
    runtime: str = "inprocess",
    config: dict[str, Any] | None = None,
    registry: ToolRegistry | None = None,
) -> dict[str, Any]:
    """Assemble and execute a pattern on the chosen runtime.

    Args:
        runtime: "inprocess" (default, no deps) or "langgraph" (optional adapter;
            falls back to in-process if LangGraph is not installed).

    Returns:
        The final state dict.
    """
    plan, registry = assemble_with_registry(app_dir, pattern_dir, registry)

    if runtime == "langgraph":
        from .langgraph_runtime import LangGraphRuntime, is_available

        if is_available():
            app = LangGraphRuntime(plan, registry).compile()
            return app.invoke(dict(state))
        # Transparent fallback keeps the pattern runnable without LangGraph.

    from .execution import InProcessRuntime

    return InProcessRuntime(plan, registry).run(dict(state), config or {})


def main(argv: list[str] | None = None) -> int:
    """CLI entry point (see pyproject [project.scripts])."""
    import json
    from contextlib import ExitStack

    parser = argparse.ArgumentParser(prog="cogworks", description=__doc__)
    parser.add_argument(
        "--app",
        default=None,
        help="app manifest folder (defaults to the bundled starter app)",
    )
    parser.add_argument(
        "--pattern",
        default=None,
        help="pattern folder (defaults to the bundled skeleton pattern)",
    )
    parser.add_argument(
        "--runtime",
        choices=["inprocess", "langgraph"],
        default="inprocess",
        help="which runtime to execute the plan on",
    )
    parser.add_argument(
        "--input",
        default=None,
        help="initial 'input' string for the run (shortcut for --state).",
    )
    parser.add_argument(
        "--state",
        default=None,
        help="initial state as a JSON object string (overrides --input).",
    )
    parser.add_argument(
        "--assemble-only",
        action="store_true",
        help="assemble and print the plan without executing.",
    )
    args = parser.parse_args(argv)

    # Resolve app/pattern folders. An omitted argument falls back to a bundled
    # package resource; an explicit argument is treated as a filesystem path.
    # Bundled resources are materialized inside an ExitStack whose contexts stay
    # open through assembly/execution (dynamic imports read from these paths).
    with ExitStack() as stack:
        if args.app is not None:
            app_dir = args.app
        else:
            from .apps import get_app_template_dir

            app_dir = str(stack.enter_context(get_app_template_dir()))

        if args.pattern is not None:
            pattern_dir = args.pattern
        else:
            from .patterns import get_pattern_dir

            pattern_dir = str(stack.enter_context(get_pattern_dir("skeleton-pattern")))

        if args.assemble_only:
            plan = assemble(app_dir, pattern_dir)
            print(f"Assembled plan: entry={plan.entry!r}, nodes={list(plan.nodes)}")
            for edge in plan.edges:
                cond = f"  when: {edge.condition}" if edge.condition else ""
                print(f"  edge: {edge.source} -> {edge.target}{cond}")
            return 0

        if args.state:
            state = json.loads(args.state)
        else:
            state = {"input": args.input if args.input is not None else "hello pattern"}

        final = run(app_dir, pattern_dir, state, runtime=args.runtime)

    print(json.dumps(final, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
