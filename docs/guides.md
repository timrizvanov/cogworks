# cogworks guides and internals

Everything a contributor or serious evaluator needs beyond the
[project README](../README.md). For the single component contract, see
[`component-api.md`](component-api.md).

## Contents

- [CLI reference](#cli-reference)
- [Build a new app](#build-a-new-app)
- [Model provider manifests](#model-provider-manifests)
- [Evaluator strategy and scoring](#evaluator-strategy-and-scoring)
- [Execution tracing](#execution-tracing)
- [Included search patterns](#included-search-patterns)
- [ReAct agents (optional layer)](#react-agents-optional-layer)
- [Build your own ReAct agent](#build-your-own-react-agent)
- [Deterministic demo internals](#deterministic-demo-internals)
- [Why `langgraph.json` sits at the repository root](#why-langgraphjson-sits-at-the-repository-root)
- [Module implementation checklist](#module-implementation-checklist)

## CLI reference

```bash
pip install -e .              # base package: PyYAML + in-process runtime
pip install -e ".[langgraph]" # add the optional LangGraph adapter

# Run the template app end to end (in-process runtime):
cogworks --input "hello pattern"

# Provide full initial state as JSON (drives selector routing):
cogworks --state '{"input":"skip","route":"finalize"}'

# Run on the LangGraph adapter (auto-falls back to in-process if not installed):
cogworks --runtime langgraph --input "via adapter"

# Inspect the compiled plan without executing:
cogworks --assemble-only

# Render the assembled plan as a graph (Mermaid or Graphviz DOT):
cogworks --visualize mermaid
cogworks --visualize dot

# Run, and print the per-node trace as JSON to stderr:
cogworks --input "hello" --trace-json

# Stream step-by-step progress while running (one line per executed node):
cogworks --input "hello" --trace-live --output text

# Suppress final stdout output entirely (only stderr step lines when --trace-live):
cogworks --input "hello" --trace-live --output none

```

CLI flags: `--app`, `--pattern`, `--input`, `--state`, `--runtime`,
`--assemble-only`, `--visualize {mermaid,dot}`, `--trace-json`, `--trace-live`,
`--output {json,result,text,none}`. The CLI uses
the `runtime` declared in `app.yaml` unless `--runtime` overrides it. When
`--trace-live` is present, execution uses `InProcessRuntime` because the live
callback is an in-process API. The CLI reports this override on stderr. When
`--app` is omitted, the CLI uses the bundled starter app. When `--pattern` is
omitted, the CLI resolves the pattern id from the selected app's `app.yaml`.
An explicit `--pattern` is treated as a filesystem path. Bundled patterns and
apps are also available programmatically via
`cogworks.patterns.get_pattern_dir(name)` and
`cogworks.apps.get_app_dir(name)` / `get_app_template_dir()`, each a context
manager yielding a real directory for the duration of the `with` block.

## Build a new app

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
3. Add/adjust components under `agents/`, `orchestration/`, and `tools/` and implement them in
   `graph.py`.
4. Put settings shared by stages under `app.yaml -> settings`. A stage's
  `config` block overrides the same app setting for that stage.
5. Update `schemas/` to describe your input/output contracts.
6. (Optional) add a declarative `model:` block to an agent manifest.
7. (Optional) add evaluator strategy metadata to an evaluator manifest.
8. (Optional) update `runtimes/langgraph.yaml`, or set `runtime: inprocess` in
  `app.yaml`.

See [`component-api.md`](component-api.md) for the one contract every component
follows.

## Model provider manifests

An agent manifest can declare a `model:` block with `provider`, `name`, and
`params` (or the legacy `parameters` spelling). The runtime normalizes that
configuration to a `ModelSpec` and resolves a `ModelClient` lazily.

Two provider paths are implemented today:

- `openai` uses the `openai` SDK and `OPENAI_API_KEY`.
- `gateway` (alias `litellm`) sends OpenAI-compatible requests to a configured
  endpoint. This can be a local Ollama `/v1` endpoint or a privately deployed
  [LiteLLM proxy](https://docs.litellm.ai/docs/routing) that fronts several
  upstreams. With LiteLLM, `name` can be a capability alias such as `fast` or
  `reasoning`. The client reads its `base_url` from
  `params.base_url`, else `COGWORKS_GATEWAY_BASE_URL`, else `OPENAI_BASE_URL`;
  and its key from `params.api_key`, else `COGWORKS_GATEWAY_API_KEY`, else
  `OPENAI_API_KEY` (falling back to a dummy key, since local proxies often
  ignore it). Requires the optional `openai` SDK: `pip install -e ".[gateway]"`.

A direct Ollama binding looks like this:

```yaml
model:
  provider: gateway
  name: qwen2.5-coder:7b
  params:
    base_url: http://localhost:11434/v1
    temperature: 0
```

For LiteLLM, set the base URL to the proxy and use a configured capability
alias as `name`.

When a provider SDK, key, or gateway base URL is missing, resolution uses
`_MockClient` or `_UnavailableClient` and annotates
usage with `degraded` and `reason` (e.g. `gateway-base-url-missing`,
`openai-sdk-missing`). Unknown providers use the mock path. A planner manifest
can declare its own recovery policy. The bundled ReAct app uses
`strategy.fallback: demo_chain_v1` for malformed responses and provider
invocation failures.

Run the manifest-driven local model demo with `make demo-ollama-live`. The
`make demo-react` target is an alias. Its source and direct command are in
[`examples/02_react_agent`](../examples/02_react_agent/).

## Evaluator strategy and scoring

Evaluator manifests can declare a `strategy` block with `mode`,
`pass_threshold`, and a `dimensions` list. Evaluator implementations consume
this metadata. The built-in evaluator implements the `non_empty` strategy.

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

## Execution tracing

The engine stamps each planned stage configuration with `_trace_node`,
`_trace_component`, and `_trace_kind`. The component registry wraps every call
and appends a structured event to `state["_trace"]`. Events contain the node id,
component kind, and inputs and outputs with `_trace*` keys excluded.

Both the in-process and LangGraph runtimes retain the same trace shape and merge
events across the run. They also record stub trace events for unregistered
components. `--trace-json` prints the completed trace to stderr.
`--trace-live` streams node summaries while forcing execution through the
in-process runtime. Library users can pass `on_node` to `InProcessRuntime` or
to `cogworks.engine.run` when using the in-process runtime.

## Included search patterns

The repository includes sibling patterns that use the same runtime and the same
`conditional_edges` routing shape as `skeleton-pattern`. The pattern manifest
and the components that fill its slots differ; the executor stays the same.

- **`best-of-n-pattern`** samples `N` candidates through `task`, scores them
  through `evaluator`, and uses `selector` to route `sample` back to `task` or
  `finalize` to `finalize`, based on `state.route`.
- **`react-agent-pattern`** loops `planner → dispatch → selector → planner`,
  where the planner emits a tool call (act) or a final answer (finish). It uses
  the optional `cogworks_react` layer described below.

These patterns demonstrate the intended swap: select a different `pattern.yaml`
and `workflow.yaml`, compile them to the shared neutral Plan representation, and
use the same runtime implementations.

## ReAct agents (optional layer)

The core runtime is **methodology-neutral**: it knows plans, components,
routes, and registries. ReAct ("Reason + Act") is added as an **optional
layer**, `cogworks_react`, built only on the public runtime surface
(components, the registry, the model provider, and `conditional_edges`), which
keeps the core framework-agnostic while ReAct stays a plug-in you opt into.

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

Routing is data-driven: components set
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
| `route`          | `act` \| `finish` - drives the conditional edges     |
| `errors`         | structured `ReActError` records                     |

### Run the example

```bash
pip install -e ".[gateway]"             # includes the OpenAI-compatible client
ollama pull qwen2.5-coder:7b
ollama serve                            # keep this running in another terminal

# The app manifest selects react-agent-pattern:
cogworks \
  --app apps/react-agent \
  --input "add 2 and 3 then multiply by 4"
```

The example is manifest-first: planner, dispatcher, router, and finalizer are
all declared in manifests. The planner manifest also enables
`strategy.fallback: demo_chain_v1`, so malformed model output and local model
connection failures run a deterministic two-step arithmetic chain.

## Build your own ReAct agent

1. Copy `apps/react-agent/` to `apps/<your-app>/`.
2. Implement your tool functions in `graph.py`, and point tool manifests at
  those entrypoints (for example `entrypoint: graph.py:my_tool`).
3. Configure the loop in manifests:
   - `agents/planner.yaml`: `entrypoint`, `prompt`, `tools`, `model`, optional
     `strategy`.
   - `orchestration/dispatch.yaml`: dispatcher factory plus `allowed` tool ids.
   - `orchestration/router.yaml` and `orchestration/finalize.yaml`: loop guard
     and terminal shaping.
4. Keep `build_registry()` empty (or minimal) so assembly loads components from
   manifests.
5. Run via CLI:

  ```bash
  cogworks \
    --app apps/<your-app> \
    --input "your task"
  ```

See [`component-api.md`](component-api.md) for the exact planner, dispatcher,
router, and finalizer contracts and their state patches.

## Deterministic demo internals

`apps/meta-loop/` runs the `best-of-n-pattern` as a deterministic manifest
candidate and scoring example. On each iteration,
`meta_construct_run_rewrite` in `graph.py` produces a candidate manifest patch.
The patch rotates `fills` for the task, evaluator, and finalize component ids;
sets per-stage `stage_configs` such as `output_prefix`; and provides a
`prompt_manifests` override with a fresh prompt and strategy for that iteration.

`apps/meta-loop/app.yaml` configures the loop through `max_iterations`,
`candidate_task_ids`, `candidate_evaluator_ids`, `candidate_finalize_ids`, and
`prompt_seed`. The example demonstrates that prompts and strategies can be
represented as candidate data during a run. Its candidate selection and score
are scripted from the iteration counter. The example records and ranks candidate
patches; it does not reassemble or execute each candidate as a new Plan.

## Why `langgraph.json` sits at the repository root

`langgraph.json` sits outside the framework-agnostic core; its presence at the
root reflects a tooling requirement rather than a dependency on LangGraph. It
is the **deployment descriptor required by the LangGraph CLI / LangGraph
Platform** (`langgraph dev`, `langgraph build`, LangGraph Cloud). Like
`pyproject.toml`, `package.json`, or a `Dockerfile`, that tool discovers its
config by looking in the project root, so the file lives there as a
tool-mandated entry point.

It stays deliberately thin: it only declares which graph to expose, its
dependencies, env file, and Python 3.12 version, and it delegates all real
orchestration to the app's `graph.py` factory. The pattern remains
runtime-neutral:

- The **framework-agnostic core** (`engine.py`, `execution.py`, the neutral
  `Plan`) stays independent of LangGraph.
- The **LangGraph binding** you edit lives with each app under
  `runtimes/langgraph.yaml`.
- LangGraph is an **optional extra** in `pyproject.toml`, and the engine runs
  fully on its own.

The convention is therefore: each runtime's *tool-mandated* entry file lives at
the root because that runtime's tooling demands it, while each runtime's
*pattern-side binding* lives under `apps/<app>/runtimes/<runtime>.yaml`. When
another runtime is added (e.g. AWS AgentCore), its own root descriptor would sit
alongside `langgraph.json` under the same rule.

## Module implementation checklist

This is a module-by-module map of what is built and where it lives - use it
when reading or extending the source, alongside the README's higher-level
overview. The pattern is **runnable end to end** on the in-process runtime and
via the LangGraph adapter (with transparent fallback):

- manifest **loading + validation** (`loader.py`),
- component **registration** from code and from manifest entrypoints - dotted
  `module:fn` or file-relative `graph.py:fn` (`tool_registry.py`),
- declarative **model normalization** and lazy clients (`openai` and a
  `gateway`/`litellm` OpenAI-compatible proxy provider) with deterministic
  degraded behavior when no supported backend is available (`model_provider.py`),
- **plan building** with `app.yaml` slot-fill overrides, per-stage trace
  metadata, app settings, stage-config precedence, and pattern
  `conditional_edges` (`engine.py`),
- safe **conditional-edge evaluation** shared by every runtime (`conditions.py`),
- the **in-process executor** (`execution.py`) and the **LangGraph adapter**
  `compile()` (`langgraph_runtime.py`),
- structured per-component **execution traces** in returned state (`_trace`),
- built-in `pattern.*` **defaults**, including the default non-empty evaluator,
  so a skeleton runs before an app adds its own components (`builtins.py`),
- reusable skeleton, best-of-n, and ReAct patterns (`patterns/`),
- an optional **ReAct layer** (`src/cogworks_react/`) with a reusable
  pattern (`src/cogworks/patterns/react-agent-pattern/`), a reusable app
  (`apps/react-agent/`), and tests (`tests/react/`), built only on the
  neutral core so the runtime stays methodology-agnostic,
- the deterministic meta-loop demo that records candidate manifest patches
  (`apps/meta-loop/` and `examples/01_deterministic/`),
- a working **CLI** (`cogworks`).

Assembly verifies manifest presence, contract-version compatibility, required
slot fills, fill targets, and schema document shape. Applications perform
runtime validation of state instances against their JSON Schemas when needed.

To target another framework (e.g. AWS AgentCore), add a sibling adapter that
consumes the same neutral `Plan` and reuses `conditions.evaluate`; the core,
manifests, and components stay unchanged.
