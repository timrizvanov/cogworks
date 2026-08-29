# cogworks 5.0.0

[![Test workflow status](https://github.com/timrizvanov/cogworks/actions/workflows/tests.yml/badge.svg)](https://github.com/timrizvanov/cogworks/actions/workflows/tests.yml)

**cogworks** is a **framework-agnostic, plug-and-play** agentic orchestration
pattern. You assemble an agent workflow by *adding and removing components*
(cogs) through declarative manifests, while the runtime itself stays fixed. The
same neutral Plan runs **in-process** without an orchestration framework or on
**LangGraph**, chosen at bind time rather than fixed in your code.

> **The proof:** CI assembles the ReAct manifests for both runtimes and compares
> their final states after excluding timing-dependent trace data. A second CI
> job exercises the base installation without LangGraph. PyYAML is the only
> required package dependency; orchestration frameworks and model SDKs are
> optional extras.

## Why this matters

Teams building agents keep rewriting orchestration to switch frameworks or
inspect what an agent will do. cogworks removes both problems: compose by
filling declarative slots, get an **inspectable Plan** you can print before you
run it, and pick the **runtime at bind time**. Build a new agent by filling
slots; the executor stays the same.

## Quickstart

```bash
make demo
```

`make demo` runs both maintained demos:

- `make demo-deterministic` runs the meta-loop with plain Python components. It
  does not resolve or invoke a model client.
- `make demo-ollama-live` runs the manifest-driven ReAct app with live node,
  action, observation, and routing output. `make demo-react` is an alias.

Both demos assemble their apps from manifests through the public Cogworks API.
See [`examples/`](examples/) for their direct commands.

Run the ReAct app from its manifests:

```bash
cogworks --app apps/react-agent \
         --input "add 2 and 3 then multiply by 4"
```

The planner manifest points directly to Ollama's OpenAI-compatible endpoint.
Run the local model with live node tracing:

```bash
ollama pull qwen2.5-coder:7b
ollama serve                 # keep this running in another terminal
make demo-ollama-live
```

`strategy.fallback: demo_chain_v1` in `agents/planner.yaml` supplies the
arithmetic demo chain when the provider SDK or local endpoint is unavailable,
or when the model response does not satisfy the JSON action contract.

Inspect a Plan without running it (prints entry node, nodes, and each edge with
its routing condition):

```bash
cogworks --app apps/react-agent \
         --assemble-only
```

Full CLI, app-authoring, and per-component reference live in
[`docs/guides.md`](docs/guides.md) and [`docs/component-api.md`](docs/component-api.md).

## Engineering behavior

- **Contracts:** each app carries input and output JSON Schema documents. Assembly
  checks that these documents are JSON objects and validates the pattern
  `contracts_version`. Applications own validation of state instances against
  those schemas.
- **Runtime selection:** `app.yaml` selects a runtime and `--runtime` overrides
  it. A requested LangGraph runtime falls back to in-process when LangGraph is
  unavailable. `--trace-live` always uses the in-process runtime so it can emit
  node callbacks as execution happens.
- **Traceability:** every stage carries `_trace_*` config. Registered and
  unresolved components emit structured trace records.
- **Runtime isolation:** both executors consume the neutral `Plan`, keeping
  application components independent of executor APIs.
- **Iteration caps:** the ReAct router enforces a hard `max_iterations` loop
  guard.
- **Provider resolution:** model clients resolve lazily. The optional
  `gateway` provider supports direct Ollama access and OpenAI-compatible
  gateways such as LiteLLM.

**Package:** 5.0.0 · **Contracts:** `metadata/v5` · **Python:** 3.12 or newer ·
**Bundled app runtime:** LangGraph when installed, with in-process fallback

## Architecture at a glance

```
manifests ──▶ loader ──▶ engine ──▶  Plan  ──┬──▶ InProcessRuntime
                           ▲                  └──▶ LangGraphRuntime   (optional)
                           │
                     ToolRegistry  ◀── components (agents / tools / selectors)
```

The **Plan** is a neutral intermediate representation consumed by both
runtimes. You build a new agent by
filling the pattern's slots across three manifests - `pattern.yaml` (the
reusable skeleton and routing shape), `workflow.yaml` (the stage graph), and
`app.yaml` (the concrete slot fills) - plus the components under `agents/` and
`orchestration/`, the tools under `tools/`, and the contracts under `schemas/`.
App-level `settings` flow into every stage, and stage-level `config` values take
precedence for that stage.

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

Every run captures a structured per-node trace with inputs, outputs, token
usage, latency, and failures. Both runtimes retain the same record shape.
Unregistered components emit a `MissingComponent` record so unresolved
bindings remain visible.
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

Because the trace is part of the neutral state, both runtimes expose routing
decisions, timings, and failures without requiring an executor-specific tracer.
Timing values can differ between runs.

## cogworks and LangGraph

LangGraph is a capable executor, and cogworks compiles onto it (`--runtime
langgraph`). What cogworks adds is a **neutral Plan** in the middle:

- **Swap runtimes at bind time.** The same Plan runs in-process without an
  orchestration framework or on LangGraph. Adding a third runtime
  (AgentCore, …) means writing a new adapter.
- **Inspect before you run.** `--visualize` and `--assemble-only` print the
  exact graph and routing conditions from the IR, so you review what an agent
  *will* do before executing it.
- **Compose by manifest.** New agents are slot fills across
  `pattern`/`workflow`/`app` manifests, and the executor stays the same.

## Project structure

```
apps/react-agent/             # reusable ReAct app (planner + tools)
apps/meta-loop/               # deterministic manifest-candidate scoring example
examples/                     # two runnable demos
src/cogworks/                 # framework-agnostic core (loader, engine, runtimes)
  apps/app-template/          # bundled starter app (copy it to make a new app)
  patterns/                   # skeleton, best-of-n, and ReAct patterns
src/cogworks_react/           # OPTIONAL ReAct layer, built on the neutral core
docs/component-api.md         # the single component contract
docs/guides.md                # CLI, app-authoring, and demo internals
langgraph.json                # LangGraph CLI deployment descriptor (tool-mandated)
tests/                        # unit + end-to-end tests
```

## Learn more

The repository keeps a deterministic demo and a ReAct demo. Contracts, build
steps, and internals are in
[`docs/guides.md`](docs/guides.md), and the per-component contract is in
[`docs/component-api.md`](docs/component-api.md). Release notes live in
[`CHANGELOG.md`](CHANGELOG.md); the project is [MIT](LICENSE) licensed.
