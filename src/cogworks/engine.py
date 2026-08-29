"""engine.py — resolve a loaded pattern into an executable plan.

The engine is the framework-agnostic heart of the runtime. It:

  1. takes a LoadedPattern (from loader.py) and a ToolRegistry,
  2. resolves each workflow stage to a bound component + routing rule,
  3. produces a `Plan` (nodes + edges + entry/exit) that any runtime can run.

The Plan is a neutral intermediate representation. The in-process executor
(execution.py) and the LangGraph adapter (langgraph_runtime.py) both consume
the same Plan, which is what makes the pattern framework-agnostic.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .loader import LoadedPattern, get_app_pattern_name, load_app, validate
from .tool_registry import ToolRegistry

OnNode = Callable[[dict[str, Any]], None]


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

    Resolves workflow.stages into typed Nodes (task/selector/terminal),
    workflow.edges plus pattern.conditional_edges into conditional Edges,
    selector stages into dynamic routing, and app.yaml slot fills into
    per-node config.
    """
    plan = Plan(
        metadata={
            "contracts_version": loaded.pattern.get("contracts_version"),
            "runtime": loaded.app.get("runtime", "inprocess"),
        }
    )

    # app.yaml slot fills override the workflow's default component per stage id,
    # so the same skeleton runs different concrete agents/tools per app.
    fills: dict[str, Any] = loaded.app.get("fills", {})
    app_settings = loaded.app.get("settings", {})
    if not isinstance(app_settings, dict):
        app_settings = {}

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
            config={**app_settings, **trace_config, **stage_config},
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


def _node_shape(node: Node) -> tuple[str, str]:
    """Mermaid open/close brackets for a node, chosen by its kind."""
    if node.kind == "selector":
        return "{", "}"  # decision diamond
    if node.kind == "terminal":
        return "([", "])"  # stadium/terminal
    return "[", "]"  # task/default rectangle


def plan_to_mermaid(plan: Plan) -> str:
    """Render a Plan as a Mermaid flowchart (entry, nodes, and routed edges).

    Node shape encodes kind (diamond=selector, stadium=terminal, box=task) and
    each conditional edge is labeled with its routing expression, so the diagram
    reflects exactly what the runtimes will do.
    """
    lines = ["flowchart TD"]
    for node in plan.nodes.values():
        open_b, close_b = _node_shape(node)
        label = f"{node.id}<br/><small>{node.component_id}</small>"
        lines.append(f'    {node.id}{open_b}"{label}"{close_b}')
    if plan.entry:
        lines.append(f"    _start(( )) --> {plan.entry}")
    for edge in plan.edges:
        if edge.condition:
            lines.append(f'    {edge.source} -->|"{edge.condition}"| {edge.target}')
        else:
            lines.append(f"    {edge.source} --> {edge.target}")
    return "\n".join(lines)


def plan_to_dot(plan: Plan) -> str:
    """Render a Plan as Graphviz DOT (same information as the Mermaid view)."""
    shapes = {"selector": "diamond", "terminal": "doubleoctagon"}
    lines = ["digraph plan {", "    rankdir=TB;", '    node [fontname="monospace"];']
    for node in plan.nodes.values():
        shape = shapes.get(node.kind, "box")
        lines.append(
            f'    "{node.id}" [shape={shape}, label="{node.id}\\n{node.component_id}"];'
        )
    if plan.entry:
        lines.append('    "_start" [shape=point];')
        lines.append(f'    "_start" -> "{plan.entry}";')
    for edge in plan.edges:
        label = f' [label="{edge.condition}"]' if edge.condition else ""
        lines.append(f'    "{edge.source}" -> "{edge.target}"{label};')
    lines.append("}")
    return "\n".join(lines)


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
    # Load agent, orchestration, and tool components; code-registered ids win
    # over manifest entrypoints (skip_existing=True), so graph.py registrations
    # are respected.
    # File-path entrypoints resolve relative to the app dir. Import failures are
    # collected (not raised) so assembly stays resilient — unresolved ids simply
    # run as stub-trace nodes on the in-process runtime.
    from pathlib import Path

    base = Path(app_dir).resolve()
    registry.load_from_manifests(loaded.agents, base_dir=base)
    registry.load_from_manifests(loaded.orchestration, base_dir=base)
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
    runtime: str | None = None,
    config: dict[str, Any] | None = None,
    registry: ToolRegistry | None = None,
    on_node: OnNode | None = None,
) -> dict[str, Any]:
    """Assemble and execute a pattern on the chosen runtime.

    Args:
        runtime: "inprocess" (default, no deps) or "langgraph" (optional adapter;
            falls back to in-process if LangGraph is not installed).

    Returns:
        The final state dict.
    """
    plan, registry = assemble_with_registry(app_dir, pattern_dir, registry)
    selected_runtime = runtime or plan.metadata.get("runtime", "inprocess")

    if selected_runtime == "langgraph":
        from .langgraph_runtime import LangGraphRuntime, is_available

        if is_available():
            app = LangGraphRuntime(plan, registry).compile()
            return app.invoke(dict(state))
        # Transparent fallback keeps the pattern runnable without LangGraph.

    from .execution import InProcessRuntime

    return InProcessRuntime(plan, registry, on_node=on_node).run(dict(state), config or {})


def _build_rich_console():
    try:
        from rich.console import Console as RichConsole
    except ImportError:  # pragma: no cover - optional dependency path
        return None
    return RichConsole(file=sys.stderr, force_terminal=True, soft_wrap=True)


def _format_args(arguments: dict[str, Any]) -> str:
    if not arguments:
        return ""
    return ", ".join(f"{k}={v}" for k, v in arguments.items())


def _extract_action(record: dict[str, Any], outputs: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    pending = outputs.get("pending_action")
    if isinstance(pending, dict) and pending.get("tool"):
        return str(pending["tool"]), dict(pending.get("arguments") or {})

    inputs = record.get("inputs")
    state_in = inputs.get("state") if isinstance(inputs, dict) else None
    pending = state_in.get("pending_action") if isinstance(state_in, dict) else None
    if isinstance(pending, dict) and pending.get("tool"):
        return str(pending["tool"]), dict(pending.get("arguments") or {})
    return None


def _extract_observation(outputs: dict[str, Any]) -> dict[str, Any] | None:
    observations = outputs.get("observations")
    if not isinstance(observations, list) or not observations:
        return None
    last = observations[-1]
    return last if isinstance(last, dict) else None


@dataclass
class _TraceView:
    idx: int
    node: str
    component: str
    kind: str
    status: str
    failure_detail: str | None
    action: tuple[str, dict[str, Any]] | None
    observation: dict[str, Any] | None
    route: str | None


def _trace_view(record: dict[str, Any], idx: int) -> _TraceView:
    outputs = record.get("outputs")
    outputs = outputs if isinstance(outputs, dict) else {}
    failure = record.get("failure")
    detail = None
    if isinstance(failure, dict):
        detail = str(failure.get("message") or failure.get("type") or failure)
    elif failure:
        detail = str(failure)

    route = outputs.get("route")
    return _TraceView(
        idx=idx,
        node=str(record.get("node", "?")),
        component=str(record.get("component", "?")),
        kind=str(record.get("kind") or "task"),
        status="ERROR" if failure else "OK",
        failure_detail=detail,
        action=_extract_action(record, outputs),
        observation=_extract_observation(outputs),
        route=route if isinstance(route, str) else None,
    )


class _LiveTracePrinter:
    def __init__(self, console: Any | None) -> None:
        self.console = console
        self.step = 0

    def __call__(self, record: dict[str, Any]) -> None:
        self.step += 1
        view = _trace_view(record, self.step)
        if self.console is None:
            self._print_plain(view)
            return
        self._print_rich(view)

    @staticmethod
    def _plain_summary(view: _TraceView) -> str:
        line = (
            f"[{view.idx:02d}] {view.node} ({view.kind}) "
            f"-> {view.component} [{view.status}]"
        )
        if view.failure_detail:
            line += f" {view.failure_detail}"
        return line

    @staticmethod
    def _plain_observation(observation: dict[str, Any]) -> str:
        tool = observation.get("tool", "?")
        ok = bool(observation.get("ok", False))
        content = observation.get("content") if ok else observation.get("error")
        result_status = "OK" if ok else "ERROR"
        return f"{tool} -> {content} [{result_status}]"

    def _print_plain(self, view: _TraceView) -> None:
        print(self._plain_summary(view), file=sys.stderr, flush=True)
        if view.action is not None:
            tool, arguments = view.action
            print(f"     act: {tool}({_format_args(arguments)})", file=sys.stderr, flush=True)
        if view.observation is not None:
            print(
                f"     observe: {self._plain_observation(view.observation)}",
                file=sys.stderr,
                flush=True,
            )
        if view.route is not None:
            print(f"     route: {view.route}", file=sys.stderr, flush=True)

    def _print_rich(self, view: _TraceView) -> None:
        status_style = "bold red" if view.status == "ERROR" else "bold green"
        line = (
            f"[dim][{view.idx:02d}][/dim] "
            f"[bold cyan]{view.node}[/bold cyan] "
            f"[magenta]({view.kind})[/magenta] "
            f"[dim]->[/dim] "
            f"[white]{view.component}[/white] "
            f"[{status_style}][{view.status}][/{status_style}]"
        )
        if view.failure_detail:
            line += f" [red]{view.failure_detail}[/red]"
        self.console.print(line, highlight=False, soft_wrap=True)
        self._print_rich_details(view)

    def _print_rich_details(self, view: _TraceView) -> None:
        if view.action is not None:
            tool, arguments = view.action
            self.console.print(
                f"     [dim]act[/dim]: [yellow]{tool}[/yellow]({_format_args(arguments)})",
                highlight=False,
                soft_wrap=True,
            )
        if view.observation is not None:
            tool = view.observation.get("tool", "?")
            ok = bool(view.observation.get("ok", False))
            content = view.observation.get("content") if ok else view.observation.get("error")
            result_status = "[bold green][OK][/bold green]" if ok else "[bold red][ERROR][/bold red]"
            self.console.print(
                f"     [dim]observe[/dim]: [yellow]{tool}[/yellow] -> {content} {result_status}",
                highlight=False,
                soft_wrap=True,
            )
        if view.route is not None:
            self.console.print(
                f"     [dim]route[/dim]: [cyan]{view.route}[/cyan]",
                highlight=False,
                soft_wrap=True,
            )


def _make_live_trace_printer() -> OnNode:
    """Return a compact stderr printer for per-node progress."""
    return _LiveTracePrinter(_build_rich_console())


def _build_parser() -> argparse.ArgumentParser:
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
        default=None,
        help="which runtime to execute the plan on (defaults to app.yaml)",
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
    parser.add_argument(
        "--visualize",
        choices=["mermaid", "dot"],
        default=None,
        help="assemble and emit the plan as a Mermaid or Graphviz DOT graph, then exit.",
    )
    parser.add_argument(
        "--trace-json",
        action="store_true",
        help="after running, print the captured per-node trace as JSON to stderr.",
    )
    parser.add_argument(
        "--trace-live",
        action="store_true",
        help="stream one line per executed node to stderr while running.",
    )
    parser.add_argument(
        "--output",
        choices=["json", "result", "text", "none"],
        default="json",
        help=(
            "stdout format: full final state JSON ('json'), compact result JSON "
            "('result'), plain result text ('text'), or no stdout output ('none')."
        ),
    )
    return parser


def _resolve_app_pattern_paths(args: argparse.Namespace, stack: Any) -> tuple[str, str]:
    if args.app is not None:
        app_dir = args.app
    else:
        from .apps import get_app_template_dir

        app_dir = str(stack.enter_context(get_app_template_dir()))

    if args.pattern is not None:
        pattern_dir = args.pattern
    else:
        from .patterns import get_pattern_dir

        pattern_name = get_app_pattern_name(app_dir)
        pattern_dir = str(stack.enter_context(get_pattern_dir(pattern_name)))

    return app_dir, pattern_dir


def _print_assembled_plan(plan: Plan) -> None:
    print(f"Assembled plan: entry={plan.entry!r}, nodes={list(plan.nodes)}")
    for edge in plan.edges:
        cond = f"  when: {edge.condition}" if edge.condition else ""
        print(f"  edge: {edge.source} -> {edge.target}{cond}")


def _initial_state(args: argparse.Namespace) -> dict[str, Any]:
    if args.state:
        return json.loads(args.state)
    return {"input": args.input if args.input is not None else "hello pattern"}


def _execute_with_live_trace(
    args: argparse.Namespace,
    app_dir: str,
    pattern_dir: str,
    state: dict[str, Any],
) -> dict[str, Any]:
    plan, registry = assemble_with_registry(app_dir, pattern_dir)
    selected_runtime = args.runtime or plan.metadata.get("runtime", "inprocess")
    if selected_runtime != "inprocess":
        print(
            "note: --trace-live runs on inprocess runtime for live callbacks "
            f"(requested runtime={selected_runtime})",
            file=sys.stderr,
        )

    from .execution import InProcessRuntime

    return InProcessRuntime(
        plan,
        registry,
        on_node=_make_live_trace_printer(),
    ).run(state, {})


def _emit_output(final: dict[str, Any], mode: str) -> None:
    if mode == "none":
        return
    if mode == "text":
        result_text = final.get("result")
        print("" if result_text is None else str(result_text))
        return
    if mode == "result":
        print(json.dumps({"result": final.get("result")}, indent=2, default=str))
        return
    print(json.dumps(final, indent=2, default=str))


def main(argv: list[str] | None = None) -> int:
    """CLI entry point (see pyproject [project.scripts])."""
    from contextlib import ExitStack

    args = _build_parser().parse_args(argv)

    try:
        with ExitStack() as stack:
            app_dir, pattern_dir = _resolve_app_pattern_paths(args, stack)

            if args.visualize:
                plan = assemble(app_dir, pattern_dir)
                print(plan_to_mermaid(plan) if args.visualize == "mermaid" else plan_to_dot(plan))
                return 0

            if args.assemble_only:
                _print_assembled_plan(assemble(app_dir, pattern_dir))
                return 0

            state = _initial_state(args)
            if args.trace_live:
                final = _execute_with_live_trace(args, app_dir, pattern_dir, state)
            else:
                final = run(app_dir, pattern_dir, state, runtime=args.runtime)

        if args.trace_json:
            trace = final.get("_trace", [])
            print(json.dumps(trace, indent=2, default=str), file=sys.stderr)

        _emit_output(final, args.output)
        return 0
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
