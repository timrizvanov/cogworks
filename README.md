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
docs/component-api.md         # the single component contract (read this)
patterns/skeleton-pattern/
  pattern.yaml                # reusable skeleton
  workflow.yaml               # stage graph
src/agent_pattern_runtime/    # the runtime (framework-agnostic core)
  loader.py                   # read/merge manifests
  tool_registry.py            # register/lookup components (plug points)
  engine.py                   # manifests -> neutral Plan (+ CLI)
  execution.py                # default in-process executor
  langgraph_runtime.py        # optional LangGraph adapter
langgraph.json                # LangGraph CLI config
pyproject.toml / requirements.txt
```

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
5. (Optional) tweak `runtimes/langgraph.yaml`, or drop it to run in-process.

See [`docs/component-api.md`](docs/component-api.md) for the one contract every
component follows.

## Status

The pattern is **runnable end to end** on the in-process runtime and via the
LangGraph adapter (with transparent fallback). Implemented:

- manifest **loading + validation** (`loader.py`),
- component **registration** from code and from manifest entrypoints — dotted
  `module:fn` or file-relative `graph.py:fn` (`tool_registry.py`),
- **plan building** with `app.yaml` slot-fill overrides and pattern
  `conditional_edges` (`engine.py`),
- safe **conditional-edge evaluation** shared by every runtime (`conditions.py`),
- the **in-process executor** (`execution.py`) and the **LangGraph adapter**
  `compile()` (`langgraph_runtime.py`),
- built-in `pattern.*` **defaults** so a skeleton runs before an app adds its
  own components (`builtins.py`),
- a working **CLI** (`agent-pattern`).

To target another framework (e.g. AWS AgentCore), add a sibling adapter that
consumes the same neutral `Plan` and reuses `conditions.evaluate`; the core,
manifests, and components stay unchanged.
