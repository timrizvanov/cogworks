# cogworks — V.01

[![tests](https://github.com/timrizvanov/cogworks/actions/workflows/tests.yml/badge.svg)](https://github.com/timrizvanov/cogworks/actions/workflows/tests.yml)

**cogworks** is a **framework-agnostic, plug-and-play** agentic orchestration
pattern. Assemble an agent workflow by *adding and removing components* (cogs)
through declarative manifests — the runtime never changes.

## Why this matters

Reusable agent workflows for teams that want **runtime choice** and
**inspectable plans**. You compose an agent by filling declarative slots, not
by rewriting orchestration. The same neutral Plan runs **in-process** (zero
deps) or on **LangGraph** — chosen at bind time, not baked into your code.
Today's runtimes: **in-process (default) + LangGraph adapter (optional)**.

## Quickstart (60 seconds)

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
bound to each stage differ, which is the whole point of the pattern. Output uses
[`rich`](https://github.com/Textualize/rich); with the base install
(`pip install -e .`) `python3 demo.py` still runs in plain text.

Inspect a Plan without running it (prints entry node, nodes, and each edge with
its routing condition):

```bash
cogworks --app apps/react-agent-example \
         --pattern src/cogworks/patterns/react-agent-pattern \
         --assemble-only
```

## Enterprise signals (already in the repo)

- **Contracts:** input/output JSON Schema per app (`schemas/`), validated at assemble time.
- **Deterministic fallback:** LangGraph runtime transparently falls back to in-process when the dep is absent.
- **Traceability:** every stage carries `_trace_*` config; unbound stages emit structured trace records.
- **Runtime isolation:** one neutral `Plan` consumed by two runtimes; app code never imports an orchestrator.
- **Iteration caps:** ReAct router enforces a hard `max_iterations` loop guard.
- **Conservative provider resolution:** model clients resolve lazily; assembly stays resilient to import failures.

- **Version:** V.01 · **Contracts:** `metadata/v5` · **Runtime:** In-process (default) · LangGraph Adapter (optional)

## What makes it reusable

The same manifest fields are filled in for every app. The reusable shape comes
from the pattern's **workflow stages**, **selector stages**, **schemas**, and
**conditional edge mappings**. Those fields live in `app.yaml`,
`pattern.yaml`, and `workflow.yaml` — so to build a new agent you fill slots,
you don't rewrite orchestration.

```
pattern.yaml   → the reusable skeleton (slots + routing shape)
workflow.yaml  → the stage graph for that pattern
app.yaml       → the concrete app that fills the pattern's slots
agents/tools/  → the components that get bound to stages
schemas/       → input/output JSON Schema contracts
```

## Project structure

```
apps/meta-loop/               # deterministic manifest-mutation harness example
apps/react-agent-example/     # ReAct loop example (planner + tools)
docs/component-api.md         # the single component contract (read this)
src/cogworks/                 # the runtime (framework-agnostic core)
  apps/app-template/          # bundled starter app (copy it to make a new app)
    agents/agent.yaml         # agent component definition
    runtimes/langgraph.yaml   # optional LangGraph binding
    schemas/input.schema.json # input contract
    schemas/output.schema.json# output contract
    tools/tool.yaml           # tool component definition
    app.yaml                  # slot fills + runtime + settings
    graph.py                  # component impls + LangGraph graph factory
  patterns/                   # bundled reusable patterns (package resources)
    skeleton-pattern/         # minimal reusable skeleton
    best-of-n-pattern/        # sample, score, select, finalize
    retry-with-critique-pattern/# retry after critique, or finalize
    self-consistency-pattern/ # independent samples aggregated to consensus
    react-agent-pattern/      # reason -> act -> observe loop
  loader.py                   # read/merge manifests
  model_provider.py           # model manifest normalization and lazy clients
  tool_registry.py            # register/lookup components (plug points + traces)
  engine.py                   # manifests -> neutral Plan (+ CLI)
  execution.py                # default in-process executor
  langgraph_runtime.py        # optional LangGraph adapter
src/cogworks_react/           # OPTIONAL ReAct layer (built on the neutral core)
  contracts.py                # Action / Observation / FinalAnswer + parsing
  state.py                    # ReAct state keys + record helpers
  planner.py                  # the "reason" component
  dispatcher.py               # the "act" component (model-directed dispatch)
  router.py                   # loop guard (iteration cap)
  finalizer.py                # terminal component (final_answer -> result)
  errors.py                   # structured ReAct error family
tests/react/                  # ReAct unit + end-to-end tests
langgraph.json                # LangGraph CLI config
pyproject.toml / requirements.txt
```

### Why `langgraph.json` sits at the repository root

`langgraph.json` is **not** part of the framework-agnostic core, and its
presence at the root is not a sign that the pattern is tied to LangGraph. It is
the **deployment descriptor required by the LangGraph CLI / LangGraph Platform**
(`langgraph dev`, `langgraph build`, LangGraph Cloud). Like `pyproject.toml`,
`package.json`, or a `Dockerfile`, that tool discovers its config by looking in
the project root, so the file has to live there — it is a tool-mandated entry
point, not architecture.

It stays deliberately thin: it only declares which graph to expose, its
dependencies, env file, and Python version, and it delegates all real
orchestration to the app's `graph.py` factory. The pattern remains
runtime-neutral:

- The **framework-agnostic core** (`engine.py`, `execution.py`, the neutral
  `Plan`) never imports LangGraph.
- The **LangGraph binding** you edit lives with each app under
  `runtimes/langgraph.yaml`, not at the root.
- LangGraph is an **optional extra** in `pyproject.toml`; the engine runs fully
  without it.

The convention is therefore: each runtime's *tool-mandated* entry file lives at
the root because that runtime's tooling demands it, while each runtime's
*pattern-side binding* lives under `apps/<app>/runtimes/<runtime>.yaml`. When
another runtime is added (e.g. AWS AgentCore), its own root descriptor would sit
alongside `langgraph.json` under the same rule.

## Architecture at a glance

```
manifests ──▶ loader ──▶ engine ──▶  Plan  ──┬──▶ InProcessRuntime  (no deps)
                           ▲                  └──▶ LangGraphRuntime   (optional)
                           │
                     ToolRegistry  ◀── components (agents / tools / selectors)
```

The **Plan** is a neutral intermediate representation. Both runtimes consume
it, which keeps the pattern framework-agnostic.

## Quick start

```bash
pip install -e .              # core only (in-process runtime)
pip install -e ".[langgraph]" # add the optional LangGraph adapter

# Run the template app end to end (in-process runtime):
cogworks --input "hello pattern"

# Provide full initial state as JSON (drives selector routing):
cogworks --state '{"input":"skip","route":"finalize"}'

# Run on the LangGraph adapter (auto-falls back to in-process if not installed):
cogworks --runtime langgraph --input "via adapter"

# Inspect the compiled plan without executing:
cogworks --assemble-only

# Or run the bundled starter app's LangGraph graph factory directly:
python src/cogworks/apps/app-template/graph.py
```

CLI flags: `--app`, `--pattern`, `--input`, `--state`, `--runtime`,
`--assemble-only`. When `--app`/`--pattern` are omitted, the CLI uses the
bundled starter app and skeleton pattern shipped inside the installed package
(no source checkout required); passing either flag treats it as a filesystem
path. Bundled patterns and apps are also available programmatically via
`cogworks.patterns.get_pattern_dir(name)` and
`cogworks.apps.get_app_dir(name)` / `get_app_template_dir()`, each a context
manager yielding a real directory for the duration of the `with` block.

## Build a new app (plug-and-play)

1. Copy the bundled starter app to `apps/<your-app>/`. From a source checkout
   copy `src/cogworks/apps/app-template/`; from an installed package, materialize
   it with the bundled API:

   ```python
   import shutil
   from cogworks.apps import get_app_template_dir

   with get_app_template_dir() as template:
       shutil.copytree(template, "apps/<your-app>")
   ```
2. Edit `app.yaml` → point each slot in `fills` at your component ids.
3. Add/adjust components under `agents/` and `tools/` and implement them in
   `graph.py`.
4. Update `schemas/` to describe your input/output contracts.
5. (Optional) add a declarative `model:` block to an agent manifest.
6. (Optional) add evaluator strategy metadata to an evaluator manifest.
7. (Optional) tweak `runtimes/langgraph.yaml`, or drop it to run in-process.

See [`docs/component-api.md`](docs/component-api.md) for the one contract every
component follows.

### Model provider manifests

An agent manifest can declare a `model:` block with `provider`, `name`, and
`params` (or the legacy `parameters` spelling). The runtime normalizes that
configuration to a `ModelSpec` and resolves a `ModelClient` lazily.

The only real backend implemented today is `openai`, and it is used only when
the `openai` SDK and `OPENAI_API_KEY` are available. Otherwise the runtime
degrades deterministically to `_MockClient` or `_UnavailableClient`, annotating
usage with `degraded` and `reason`. Unknown providers also use the mock path.
This allows the in-process runtime to run without an SDK or API key. Provider
names such as Anthropic and Bedrock are not real backends at this stage.

### Evaluator strategy and scoring contracts

Evaluator manifests can declare a `strategy` block with `mode`,
`pass_threshold`, and a `dimensions` list. This metadata is separate from JSON
Schema validation and is available for evaluator implementations to consume; it
is not a built-in general-purpose strategy engine.

The template evaluator uses the built-in `pattern.evaluator` default
(`default_evaluator`) when the app does not override the `evaluator` slot. That
default evaluates non-empty candidate text and emits:

```json
{
  "overall": 1,
  "dimensions": { "non_empty": 1 },
  "passed": true
}
```

The concrete score values reflect whether the candidate is non-empty. An app can
replace this component with an evaluator that interprets its declared strategy
and dimensions differently.

### Execution tracing

The engine stamps each planned stage configuration with `_trace_node`,
`_trace_component`, and `_trace_kind`. The component registry wraps every call
and appends a structured event to `state["_trace"]`. Events contain the node id,
component kind, and inputs and outputs with `_trace*` keys excluded.

Both the in-process and LangGraph runtimes retain the same trace shape and merge
events across the run. They also record stub trace events for unregistered
components. Inspect the returned state to observe or debug a run; there is no
documented CLI flag that prints `_trace` directly.

## Included search patterns

The repository includes sibling patterns that use the same runtime and the same
`conditional_edges` routing shape as `skeleton-pattern`. The difference is the
pattern manifest and the components that fill its slots, not the executor.

- **`best-of-n-pattern`** samples `N` candidates through `task`, scores them
  through `evaluator`, and uses `selector` to route `sample` back to `task` or
  `finalize` to `finalize`, based on `state.route`.
- **`retry-with-critique-pattern`** has the same shape, but the evaluator slot
  is named `critique` and determines whether the workflow retries or finalizes.
- **`self-consistency-pattern`** has the same routing form and aggregates
  independent reasoning samples toward a consensus in `finalize`.
- **`react-agent-pattern`** loops `planner → dispatch → selector → planner`,
  where the planner emits a tool call (act) or a final answer (finish). It is
  documented in its own section below because it uses the optional
  `cogworks_react` layer.

These patterns demonstrate the intended swap: select a different
`pattern.yaml` and `workflow.yaml` while continuing to use the same neutral
plan and runtime implementations.

## ReAct agents (optional layer)

The core runtime is **methodology-neutral**: it knows plans, components, routes,
and registries — not ReAct. ReAct ("Reason + Act") is added as an **optional
layer**, `cogworks_react`, that is built only on the public runtime surface
(components, the registry, the model provider, and `conditional_edges`). Nothing
in the core imports it, so the framework stays agnostic while ReAct becomes a
plug-in you opt into.

### The loop

```
            ┌───────── act ─────────┐
            ▼                       │
  planner ──(act)──▶ dispatch ──▶ selector ──(act)──▶ planner
     │                               │
  (finish)                        (finish, cap reached)
     └──────────────▶ finalize ◀──────┘
```

1. **planner** (reason) reads the task + running scratchpad and emits the next
   step as JSON: either `{"action": {"tool": ..., "arguments": {...}}}` or
   `{"final_answer": "..."}`.
2. **dispatch** (act) resolves the planner-selected tool id from the registry at
   runtime, validates its arguments, runs it, and records an `Observation`.
3. **selector** (`react.router`) is the loop guard: it enforces an iteration cap
   so a model that never finishes still terminates.
4. **finalize** promotes `final_answer` to the app's `result` contract.

Routing is data-driven exactly like `retry-with-critique`: components set
`state.route` to `act` or `finish`, and the pattern's `conditional_edges` branch
on it.

### ReAct state contract

The planner, dispatcher, router, and finalizer coordinate over well-known keys
on the shared state dict:

| key              | meaning                                             |
| ---------------- | --------------------------------------------------- |
| `input`          | the original user task                              |
| `messages`       | running transcript (thought / action / observation) |
| `pending_action` | the `Action` the dispatcher should run next         |
| `observations`   | every `Observation` produced so far                 |
| `final_answer`   | set once the planner is done                        |
| `iteration`      | planner turns taken (loop guard)                    |
| `route`          | `act` \| `finish` — drives the conditional edges     |
| `errors`         | structured `ReActError` records                     |

### Run the example

```bash
pip install -e .                       # the ReAct layer ships with the core
python apps/react-agent-example/graph.py
# -> The result is 20.0.
#    iterations: 3

# Or via the CLI, pointing at the ReAct app + pattern:
cogworks \
  --app apps/react-agent-example \
  --pattern patterns/react-agent-pattern \
  --input "add 2 and 3 then multiply by 4"
```

The example ships a deterministic `demo_plan` "brain" so it runs the same way
with **no model or API key**. In production you delete `demo_plan` and let the
model return the JSON contract — the planner already parses it (including
```json fenced output).

### Build your own ReAct agent

1. Copy `apps/react-agent-example/` to `apps/<your-app>/`.
2. Register your tools and the ReAct components in `graph.py`:

   ```python
   from cogworks_react import register_react_components

   registry = ToolRegistry()
   register_react_components(registry, allowed=["search.web", "calc.add"])
   registry.register("search.web", my_search_tool)
   ```

   `register_react_components` binds `react.planner`, `react.dispatch`,
   `react.router`, and `react.finalize`, wiring the dispatcher to your registry
   and (optionally) an allow-list of callable tool ids.
3. Add a `tools/<tool>.yaml` manifest per tool with an `arguments` schema (the
   dispatcher validates `type: object` + `required` before invoking).
4. Point the agent manifest's `model:` block at your provider. With no SDK/key
   the planner degrades to the deterministic mock client, so keep a `plan_fn`
   for offline/tests or provide real model output in production.
5. Swap the planner: replace `react.planner` with your own component (a
   different prompt, a native tool-calling model, or a rule-based brain) — the
   rest of the loop is unchanged.

See [`docs/component-api.md`](docs/component-api.md) for the exact planner,
dispatcher, router, and finalizer contracts and their state patches.

## Meta-loop harness example

`apps/meta-loop/` runs the `best-of-n-pattern` as a deterministic,
self-optimizing-harness example. On each iteration,
`meta_construct_run_rewrite` in `graph.py` produces a candidate manifest patch.
The patch rotates `fills` for the task, evaluator, and finalize component ids;
sets per-stage `stage_configs` such as `output_prefix`; and provides a
`prompt_manifests` override with a fresh prompt and strategy for that iteration.

`apps/meta-loop/app.yaml` configures the loop through `max_iterations`,
`candidate_task_ids`, `candidate_evaluator_ids`, `candidate_finalize_ids`, and
`prompt_seed`. The example demonstrates that prompts and strategies can be
mutated through manifests at runtime, rather than only through static slot-fill
configuration. Its candidate selection is scripted and deterministic (rotation
plus an iteration counter), not LLM-driven meta-reasoning.

## Status

The pattern is **runnable end to end** on the in-process runtime and via the
LangGraph adapter (with transparent fallback). Implemented:

- manifest **loading + validation** (`loader.py`),
- component **registration** from code and from manifest entrypoints — dotted
  `module:fn` or file-relative `graph.py:fn` (`tool_registry.py`),
- declarative **model normalization** and lazy clients with deterministic
  degraded behavior when no supported backend is available (`model_provider.py`),
- **plan building** with `app.yaml` slot-fill overrides, per-stage trace
  metadata, and pattern `conditional_edges` (`engine.py`),
- safe **conditional-edge evaluation** shared by every runtime (`conditions.py`),
- the **in-process executor** (`execution.py`) and the **LangGraph adapter**
  `compile()` (`langgraph_runtime.py`),
- structured per-component **execution traces** in returned state (`_trace`),
- built-in `pattern.*` **defaults**, including the default non-empty evaluator,
  so a skeleton runs before an app adds its own components (`builtins.py`),
- sibling search patterns for best-of-n, critique-based retry, and
  self-consistency (`patterns/`),
- an optional **ReAct layer** (`src/cogworks_react/`) with a reusable
  pattern (`patterns/react-agent-pattern/`), a runnable example
  (`apps/react-agent-example/`), and tests (`tests/react/`), built only on the
  neutral core so the runtime stays methodology-agnostic,
- the deterministic meta-loop harness that patches manifests per iteration
  (`apps/meta-loop/`),
- a working **CLI** (`cogworks`).

To target another framework (e.g. AWS AgentCore), add a sibling adapter that
consumes the same neutral `Plan` and reuses `conditions.evaluate`; the core,
manifests, and components stay unchanged.
