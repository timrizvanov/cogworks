# Agentic Orchestration — V.01 Pattern

A **framework-agnostic, plug-and-play** agentic orchestration pattern. Assemble
an agent workflow by *adding and removing components* through declarative
manifests — the runtime never changes. Runs standalone (in-process) or on
**LangGraph** as one runtime, chosen at bind time.

- **Version:** V.01
- **Contracts:** `metadata/v5`
- **Runtime:** In-process (default) · LangGraph Adapter (optional)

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
apps/app-template/            # copy this folder to make a new app
  agents/agent.yaml           # agent component definition
  runtimes/langgraph.yaml     # optional LangGraph binding
  schemas/input.schema.json   # input contract
  schemas/output.schema.json  # output contract
  tools/tool.yaml             # tool component definition
  app.yaml                    # slot fills + runtime + settings
  graph.py                    # component impls + LangGraph graph factory
apps/meta-loop/               # deterministic manifest-mutation harness example
docs/component-api.md         # the single component contract (read this)
patterns/
  skeleton-pattern/           # minimal reusable skeleton
  best-of-n-pattern/          # sample, score, select, finalize
  retry-with-critique-pattern/# retry after critique, or finalize
  self-consistency-pattern/   # independent samples aggregated to consensus
src/agent_pattern_runtime/    # the runtime (framework-agnostic core)
  loader.py                   # read/merge manifests
  model_provider.py           # model manifest normalization and lazy clients
  tool_registry.py            # register/lookup components (plug points + traces)
  engine.py                   # manifests -> neutral Plan (+ CLI)
  execution.py                # default in-process executor
  langgraph_runtime.py        # optional LangGraph adapter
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
agent-pattern --input "hello pattern"

# Provide full initial state as JSON (drives selector routing):
agent-pattern --state '{"input":"skip","route":"finalize"}'

# Run on the LangGraph adapter (auto-falls back to in-process if not installed):
agent-pattern --runtime langgraph --input "via adapter"

# Inspect the compiled plan without executing:
agent-pattern --assemble-only

# Or run the app's LangGraph graph factory directly:
python apps/app-template/graph.py
```

CLI flags: `--app` (default `apps/app-template`), `--pattern`
(default `patterns/skeleton-pattern`), `--input`, `--state`, `--runtime`,
`--assemble-only`.

## Build a new app (plug-and-play)

1. Copy `apps/app-template/` to `apps/<your-app>/`.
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

These patterns demonstrate the intended swap: select a different
`pattern.yaml` and `workflow.yaml` while continuing to use the same neutral
plan and runtime implementations.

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
- the deterministic meta-loop harness that patches manifests per iteration
  (`apps/meta-loop/`),
- a working **CLI** (`agent-pattern`).

To target another framework (e.g. AWS AgentCore), add a sibling adapter that
consumes the same neutral `Plan` and reuses `conditions.evaluate`; the core,
manifests, and components stay unchanged.
