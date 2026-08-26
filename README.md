# cogworks - 0.0.2

[![tests](https://github.com/timrizvanov/cogworks/actions/workflows/tests.yml/badge.svg)](https://github.com/timrizvanov/cogworks/actions/workflows/tests.yml)

**cogworks** is a **framework-agnostic, plug-and-play** agentic orchestration
pattern. You assemble an agent workflow by *adding and removing components*
(cogs) through declarative manifests, while the runtime itself stays fixed. The
same neutral Plan runs **in-process** (zero deps) or on **LangGraph**, chosen at
bind time rather than fixed in your code.

> **The proof:** one neutral Plan yields the **same final state on both
> runtimes** - asserted by a cross-runtime equivalence test in CI. 92 tests,
> `ruff`-clean, **zero required dependencies** for the core.

## Why this matters

Teams building agents keep rewriting orchestration to switch frameworks or
inspect what an agent will do. cogworks removes both problems: compose by
filling declarative slots, get an **inspectable Plan** you can print before you
run it, and pick the **runtime at bind time**. Build a new agent by filling
slots; the executor stays the same.

## Quickstart

```bash
make demo          # installs the demo extra (rich) and runs the offline walkthrough
```

`make demo` runs **two real agent workflows end to end, fully offline (no API
key)** and renders, for each, the assembled Plan, a live run, and the result:

- **ReAct agent** - a reason→act→observe loop shown as a step tree:
  `calc.add(2, 3) → 5`, `calc.mul(5, 4) → 20`, then ✔ **The result is 20.0**
  in 3 iterations, 0 errors.
- **Meta-loop** - a non-ReAct optimizer that samples candidate configs and
  scores them on a rising bar (0.60 → 0.80 → 1.00★), keeping the best.

Both run the **same neutral Plan and the same runtime** - only the components
bound to each stage differ, which is the whole point. Output uses
[`rich`](https://github.com/Textualize/rich); with the base install
(`pip install -e .`) `python3 examples/01_offline_walkthrough/demo.py` still
runs in plain text.

More runnable examples - a real-model ReAct loop with an offline eval harness,
an OpenTelemetry trace exporter, and a minimal HTTP service - live under
[`examples/`](examples/). They are apps built *on* cogworks; the core stays
zero-dependency and independent of them.

Inspect a Plan without running it (prints entry node, nodes, and each edge with
its routing condition):

```bash
cogworks --app apps/react-agent \
         --pattern src/cogworks/patterns/react-agent-pattern \
         --assemble-only
```

Full CLI, app-authoring, and per-component reference live in
[`docs/guides.md`](docs/guides.md) and [`docs/component-api.md`](docs/component-api.md).

## Engineering guarantees

- **Contracts:** input/output JSON Schema per app (`schemas/`), validated at assemble time.
- **Deterministic fallback:** LangGraph runtime transparently falls back to in-process when the dep is absent.
- **Traceability:** every stage carries `_trace_*` config; unbound stages emit structured trace records.
- **Runtime isolation:** one neutral `Plan` consumed by two runtimes, keeping app code decoupled from any orchestrator.
- **Iteration caps:** the ReAct router enforces a hard `max_iterations` loop guard.
- **Conservative provider resolution:** model clients resolve lazily; assembly stays resilient to import failures. Provider-agnostic access via an optional `gateway`/`litellm` provider puts local and cloud models (e.g. Ollama + Bedrock) behind one OpenAI-compatible endpoint.

**Version:** 5.0.0 (package release) · **Contracts:** `metadata/v5` (manifest schema version - a separate axis from the package version) · **Runtime:** in-process (default) · LangGraph adapter (optional)

## Architecture at a glance

```
manifests ──▶ loader ──▶ engine ──▶  Plan  ──┬──▶ InProcessRuntime  (no deps)
                           ▲                  └──▶ LangGraphRuntime   (optional)
                           │
                     ToolRegistry  ◀── components (agents / tools / selectors)
```

The **Plan** is a neutral intermediate representation. Both runtimes consume it,
which is what keeps the pattern framework-agnostic. You build a new agent by
filling the pattern's slots across three manifests - `pattern.yaml` (the
reusable skeleton and routing shape), `workflow.yaml` (the stage graph), and
`app.yaml` (the concrete slot fills) - plus the components under `agents/` and
`tools/` and the `schemas/` contracts, with the orchestration code staying
fixed throughout.

### The Plan, visualized

`cogworks --visualize mermaid` renders the assembled Plan straight from its
entry/nodes/edges - diamonds are selectors, stadiums are terminals, and each
conditional edge carries its routing expression. This is the ReAct agent from
the demo above, so what you see is exactly what the runtime will execute - note
the `act`/`finish` routing and the loop back-edge from the router to the planner:

```mermaid
flowchart TD
    planner["planner<br/><small>react.planner</small>"]
    dispatch["dispatch<br/><small>react.dispatch</small>"]
    selector{"selector<br/><small>react.router</small>"}
    finalize(["finalize<br/><small>react.finalize</small>"])
    _start(( )) --> planner
    dispatch --> selector
    planner -->|"state.route == 'finish'"| finalize
    planner -->|"state.route == 'act'"| dispatch
    selector -->|"state.route == 'finish'"| finalize
    selector -->|"state.route == 'act'"| planner
```

Use `--visualize dot` for Graphviz output instead.

## Observability

Every run captures a structured, per-node trace: inputs, outputs, token usage,
latency, and any failure - recorded identically on both runtimes (unregistered
components emit a `MissingComponent` stub record, so gaps stay visible in the
trace).
Surface it with `cogworks --input "hello" --trace-json` (trace goes to stderr,
the final state to stdout):

```json
[
  {
    "node": "selector",
    "component": "pattern.selector",
    "kind": "selector",
    "inputs": { "state": { "input": "hello" }, "config": { "default_route": "task" } },
    "outputs": { "route": "task" },
    "tokens": {},
    "latency_ms": 0.003,
    "failure": null
  }
]
```

Because the trace is part of the neutral state, the same records appear whether
you run in-process or on LangGraph - routing decisions, timings, and failures
are inspectable without attaching a framework-specific tracer.

## cogworks and LangGraph

LangGraph is a capable executor, and cogworks compiles onto it (`--runtime
langgraph`). What cogworks adds is a **neutral Plan** in the middle:

- **Swap runtimes at bind time.** The same Plan runs in-process (zero deps) or
  on LangGraph, chosen when you bind the app. Adding a third runtime
  (AgentCore, …) means writing a new adapter.
- **Inspect before you run.** `--visualize` and `--assemble-only` print the
  exact graph and routing conditions from the IR, so you review what an agent
  *will* do before executing it.
- **Compose by manifest.** New agents are slot fills across
  `pattern`/`workflow`/`app` manifests, and the executor stays the same.

## Project structure

```
apps/react-agent/             # reusable ReAct app (planner + tools)
apps/meta-loop/               # deterministic manifest-mutation harness example
examples/                     # standalone apps built ON cogworks (see examples/README.md)
src/cogworks/                 # framework-agnostic core (loader, engine, runtimes)
  apps/app-template/          # bundled starter app (copy it to make a new app)
  patterns/                   # bundled reusable patterns (skeleton, best-of-n, …)
src/cogworks_react/           # OPTIONAL ReAct layer, built on the neutral core
docs/component-api.md         # the single component contract
docs/guides.md                # CLI, app-authoring, ReAct + meta-loop internals
langgraph.json                # LangGraph CLI deployment descriptor (tool-mandated)
tests/                        # unit + end-to-end tests
```

## Learn more

The offline walkthrough (`make demo`) runs a ReAct agent and the meta-loop; the
core also ships sibling patterns (best-of-n, retry-with-critique,
self-consistency) that swap the pattern, not the executor. Contracts, build
steps, and internals are in
[`docs/guides.md`](docs/guides.md), and the per-component contract is in
[`docs/component-api.md`](docs/component-api.md). Release notes live in
[`CHANGELOG.md`](CHANGELOG.md); the project is [MIT](LICENSE) licensed.
