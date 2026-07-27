# cogworks — V.01

[![tests](https://github.com/timrizvanov/cogworks/actions/workflows/tests.yml/badge.svg)](https://github.com/timrizvanov/cogworks/actions/workflows/tests.yml)

**cogworks** is a **framework-agnostic, plug-and-play** agentic orchestration
pattern. You assemble an agent workflow by *adding and removing components*
(cogs) through declarative manifests — the runtime never changes. The same
neutral Plan runs **in-process** (zero deps) or on **LangGraph**, chosen at bind
time, not baked into your code.

## Why this matters

Teams building agents keep rewriting orchestration to switch frameworks or
inspect what an agent will do. cogworks removes both problems: compose by
filling declarative slots, get an **inspectable Plan** you can print before you
run it, and pick the **runtime at bind time**. Build a new agent by filling
slots — you don't touch the executor.

## Quickstart

```bash
make demo          # installs the demo extra (rich) and runs demo.py
```

`make demo` runs **two real agent workflows end to end, fully offline (no API
key)** and renders, for each, the assembled Plan, a live run, and the result:

- **ReAct agent** — a reason→act→observe loop shown as a step tree:
  `calc.add(2, 3) → 5`, `calc.mul(5, 4) → 20`, then ✔ **The result is 20.0**
  in 3 iterations, 0 errors.
- **Meta-loop** — a non-ReAct optimizer that samples candidate configs and
  scores them on a rising bar (0.60 → 0.80 → 1.00★), keeping the best.

Both run the **same neutral Plan and the same runtime** — only the components
bound to each stage differ, which is the whole point. Output uses
[`rich`](https://github.com/Textualize/rich); with the base install
(`pip install -e .`) `python3 demo.py` still runs in plain text.

Inspect a Plan without running it (prints entry node, nodes, and each edge with
its routing condition):

```bash
cogworks --app apps/react-agent-example \
         --pattern src/cogworks/patterns/react-agent-pattern \
         --assemble-only
```

Full CLI, app-authoring, and per-component reference live in
[`docs/guides.md`](docs/guides.md) and [`docs/component-api.md`](docs/component-api.md).

## Enterprise signals

- **Contracts:** input/output JSON Schema per app (`schemas/`), validated at assemble time.
- **Deterministic fallback:** LangGraph runtime transparently falls back to in-process when the dep is absent.
- **Traceability:** every stage carries `_trace_*` config; unbound stages emit structured trace records.
- **Runtime isolation:** one neutral `Plan` consumed by two runtimes; app code never imports an orchestrator.
- **Iteration caps:** the ReAct router enforces a hard `max_iterations` loop guard.
- **Conservative provider resolution:** model clients resolve lazily; assembly stays resilient to import failures.

**Version:** V.01 · **Contracts:** `metadata/v5` · **Runtime:** in-process (default) · LangGraph adapter (optional)

## Architecture at a glance

```
manifests ──▶ loader ──▶ engine ──▶  Plan  ──┬──▶ InProcessRuntime  (no deps)
                           ▲                  └──▶ LangGraphRuntime   (optional)
                           │
                     ToolRegistry  ◀── components (agents / tools / selectors)
```

The **Plan** is a neutral intermediate representation. Both runtimes consume it,
which is what keeps the pattern framework-agnostic. You build a new agent by
filling the pattern's slots across three manifests — `pattern.yaml` (the
reusable skeleton and routing shape), `workflow.yaml` (the stage graph), and
`app.yaml` (the concrete slot fills) — plus the components under `agents/` and
`tools/` and the `schemas/` contracts. No orchestration code changes.

## Project structure

```
apps/react-agent-example/     # ReAct loop example (planner + tools)
apps/meta-loop/               # deterministic manifest-mutation harness example
src/cogworks/                 # framework-agnostic core (loader, engine, runtimes)
  apps/app-template/          # bundled starter app (copy it to make a new app)
  patterns/                   # bundled reusable patterns (skeleton, best-of-n, …)
src/cogworks_react/           # OPTIONAL ReAct layer, built on the neutral core
docs/component-api.md         # the single component contract
docs/guides.md                # CLI, app-authoring, ReAct + meta-loop internals
langgraph.json                # LangGraph CLI deployment descriptor (tool-mandated)
tests/                        # unit + end-to-end tests
```

## Patterns, ReAct, and the meta-loop

The core ships several sibling **patterns** (best-of-n, retry-with-critique,
self-consistency, and a ReAct loop) that share the same runtime and
`conditional_edges` routing shape — you swap the pattern, not the executor. An
optional **ReAct layer** (`cogworks_react`) adds a reason→act→observe loop built
only on the public runtime surface, and the **meta-loop** example shows manifest
mutation at runtime. Their contracts, build steps, and internals are in
[`docs/guides.md`](docs/guides.md); the per-component contract is in
[`docs/component-api.md`](docs/component-api.md).
