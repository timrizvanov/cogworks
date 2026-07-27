#!/usr/bin/env python3
"""demo.py — a self-contained, runnable proof of cogworks.

Runs two real agent workflows end to end, fully offline (no API key), and for
each one shows:

  1. the assembled Plan (nodes + conditional edges) — the inspectable IR,
  2. the live run (ReAct: reason -> act -> observe; meta-loop: sample -> score),
  3. the final result.

The two workflows:
  - ReAct agent  — a reason->act->observe loop with a tool-calling brain that
                   actually solves "add 2 and 3 then multiply by 4".
  - Meta-loop    — a non-ReAct optimizer that samples candidate configs, scores
                   them, and keeps the best.

Both use the same neutral Plan shape and the same runtime — only the components
bound to the stages differ. That is the whole point of the pattern.

Rendering uses `rich` when available (pip install -e ".[demo]"); it falls back
to plain text otherwise, so the demo always runs.

Usage:
    python3 demo.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from cogworks.engine import assemble
from cogworks.execution import InProcessRuntime
from cogworks.patterns import get_pattern_dir

# This example lives at examples/01_offline_walkthrough/; the repo root (which
# holds apps/) is two levels up.
_ROOT = Path(__file__).resolve().parents[2]

# --- rich, optional ---------------------------------------------------------
try:
    from rich.console import Console, Group
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text
    from rich.tree import Tree

    _RICH = True
    _console = Console()
except ImportError:  # graceful fallback — the demo still runs plain.
    _RICH = False
    _console = None


# --- rendering helpers ------------------------------------------------------

def _out(*args: Any) -> None:
    if _RICH:
        _console.print(*args)
    else:
        print(*[a if isinstance(a, str) else str(a) for a in args])


def _rule(title: str, style: str = "cyan") -> None:
    if _RICH:
        _console.rule(f"[bold {style}]{title}", style=style)
    else:
        print(f"\n== {title} ==")


def _plan_view(plan: Any) -> Any:
    """A table of the plan's nodes and routed edges."""
    if not _RICH:
        lines = [f"entry: {plan.entry}", f"nodes: {', '.join(plan.nodes)}"]
        for e in plan.edges:
            cond = f"  when {e.condition}" if e.condition else ""
            lines.append(f"  {e.source} -> {e.target}{cond}")
        return "\n".join(lines)

    kinds = {"task": "green", "selector": "yellow", "evaluator": "magenta", "terminal": "red"}
    nodes = Table.grid(padding=(0, 2))
    nodes.add_column(style="bold")
    nodes.add_column()
    for nid, node in plan.nodes.items():
        color = kinds.get(node.kind, "white")
        marker = "→ " if nid == plan.entry else "  "
        nodes.add_row(f"{marker}{nid}", f"[{color}]{node.kind}[/]  [dim]{node.component_id}[/]")

    edges = Table.grid(padding=(0, 2))
    edges.add_column(style="dim")
    for e in plan.edges:
        cond = f"  [dim italic]when {e.condition}[/]" if e.condition else ""
        edges.add_row(f"{e.source} → {e.target}{cond}")

    return Group(
        Text("Nodes", style="bold underline"),
        nodes,
        Text("\nRouting", style="bold underline"),
        edges,
    )


def _assemble(app_dir: Path, pattern_name: str, build_registry: Any):
    registry = build_registry()
    with get_pattern_dir(pattern_name) as pattern_dir:
        plan = assemble(str(app_dir), str(pattern_dir), registry=registry)
    return plan, registry


# --- ReAct demo -------------------------------------------------------------

def _react_transcript(messages: list[dict[str, Any]]) -> Any:
    """Render the ReAct transcript as a step-by-step tree."""
    if not _RICH:
        out = []
        for m in messages:
            out.append(f"  {m.get('kind')}: {m.get('content')}")
        return "\n".join(out)

    tree = Tree("[bold]ReAct loop[/]", guide_style="dim")
    turn = 0
    for m in messages:
        kind = m.get("kind")
        content = m.get("content")
        if kind == "action":
            turn += 1
            tool = content.get("tool")
            args = content.get("arguments", {})
            arg_str = ", ".join(f"{k}={v}" for k, v in args.items())
            branch = tree.add(f"[bold cyan]turn {turn}[/]")
            branch.add(f"[yellow]● act[/]     {tool}([dim]{arg_str}[/])")
        elif kind == "observation":
            obs = content
            payload = obs.get("content", obs)
            branch = tree.children[-1] if tree.children else None
            (branch or tree).add(f"[green]○ observe[/] [dim]{payload}[/]")
        elif kind == "final":
            tree.add(f"[bold green]✔ final[/]   {content}")
    return tree


def demo_react() -> None:
    sys.path.insert(0, str(_ROOT / "apps" / "react-agent-example"))
    import importlib

    react = importlib.import_module("graph")
    task = "add 2 and 3 then multiply by 4"

    plan, registry = _assemble(_ROOT / "apps" / "react-agent-example", "react-agent-pattern",
                               react.build_registry)

    _rule("ReAct agent · Plan", "cyan")
    _out(_plan_view(plan))

    final = InProcessRuntime(plan, registry).run({"input": task}, {})

    _rule("ReAct agent · run", "cyan")
    _out(_react_transcript(final.get("messages", [])))

    meta = final.get("react", {})
    answer = final.get("result")
    if _RICH:
        body = Group(
            Text.assemble(("task    ", "bold"), (task, "")),
            Text.assemble(("answer  ", "bold"), (str(answer), "bold green")),
            Text(
                f"iterations={meta.get('iterations')}  "
                f"observations={meta.get('observations')}  errors={meta.get('errors')}",
                style="dim",
            ),
        )
        _console.print(Panel(body, title="[bold green]result", border_style="green", expand=False))
    else:
        print(f"\nresult: {answer}  (iterations={meta.get('iterations')})")
    sys.path.pop(0)


# --- Meta-loop demo ---------------------------------------------------------

def _scores_view(trace: list[dict[str, Any]]) -> Any:
    """Render each evaluated candidate and its score as a bar."""
    rows = []
    for step in trace:
        if step.get("kind") != "evaluator":
            continue
        score = (step.get("outputs") or {}).get("score", {})
        rows.append(float(score.get("overall", 0.0)))

    if not _RICH:
        return "\n".join(f"  candidate {i+1}: score {s:.2f}" for i, s in enumerate(rows))

    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold")
    table.add_column()
    table.add_column(style="bold green")
    best = max(rows) if rows else 0.0
    for i, s in enumerate(rows, start=1):
        filled = round(s * 20)
        bar = "█" * filled + "░" * (20 - filled)
        color = "green" if s == best else "yellow"
        star = " ★" if s == best else ""
        table.add_row(f"candidate {i}", f"[{color}]{bar}[/]", f"{s:.2f}{star}")
    return table


def demo_meta_loop() -> None:
    sys.path.insert(0, str(_ROOT / "apps" / "meta-loop"))
    import importlib

    meta_mod = importlib.import_module("graph")
    plan, registry = _assemble(_ROOT / "apps" / "meta-loop", "best-of-n-pattern",
                               meta_mod.build_registry)

    _rule("Meta-loop (non-ReAct) · Plan", "magenta")
    _out(_plan_view(plan))

    final = InProcessRuntime(plan, registry).run(
        {"input": "optimize", "prompt_seed": "improve the plan"}, {}
    )

    _rule("Meta-loop · run", "magenta")
    _out(_scores_view(final.get("_trace", [])))

    winner = final.get("winner", {})
    if _RICH:
        body = Group(
            Text.assemble(("outcome  ", "bold"), (str(final.get("result")), "bold green")),
            Text(
                f"candidates={len(final.get('candidates', []))}  "
                f"winning iteration={winner.get('iteration')}",
                style="dim",
            ),
        )
        _console.print(Panel(body, title="[bold green]result", border_style="green", expand=False))
    else:
        print(f"\n{final.get('result')}  (candidates={len(final.get('candidates', []))})")
    sys.path.pop(0)


def main() -> int:
    if _RICH:
        _console.print(
            Panel(
                Text.assemble(
                    ("cogworks\n", "bold white"),
                    ("two agent workflows · one neutral Plan · one runtime · no API key",
                     "dim"),
                ),
                border_style="cyan",
                expand=False,
            )
        )
    else:
        print("cogworks demo — two agent workflows, one neutral Plan, no API key.")

    demo_react()
    demo_meta_loop()

    _rule("same runtime, same Plan IR — only the bound components differ", "green")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
