# Component API

Every pluggable piece in this pattern — agents, tools, selectors, finalizers —
shares **one contract**. That single contract is what lets you add and remove
components without touching the runtime.

## The component contract

A component is any callable with this signature:

```python
def component(state: dict, config: dict) -> dict:
    """Return a *state patch* (a partial dict merged into the run state)."""
    ...
```

- `state` — the current run state. On the first node it satisfies
  `schemas/input.schema.json`; by the terminal node it should satisfy
  `schemas/output.schema.json`.
- `config` — merged run configuration: `app.yaml -> settings` plus the stage's
  own `config` block.
- **return value** — a dict that is merged (`state.update(patch)`) into the
  state. Return `{}` or `None` to make no change.

Components must be side-effect-light and deterministic given `(state, config)`
where possible, so they behave the same on the in-process and LangGraph
runtimes.

## Component kinds

| Kind       | Slot/stage `kind` | Role                                            |
|------------|-------------------|-------------------------------------------------|
| `task`     | `task`            | Do work (an agent or tool).                     |
| `evaluator`| `evaluator`       | Emit structured optimization metrics.           |
| `selector` | `selector`        | Choose the next branch (dynamic routing).       |
| `terminal` | `terminal`        | Final stage; its output is the run result.      |

`agent` and `tool` are both *task* components at runtime — the distinction is
declarative (for prompts, model bindings, tool exposure), not structural.

## Registering a component

Components are looked up by a **stable string id** in the `ToolRegistry`.

```python
from agent_pattern_runtime.tool_registry import ToolRegistry

registry = ToolRegistry()

@registry.tool("search.web", category="retrieval")
def web_search(state, config):
    return {"docs": ["..."]}

# or imperatively:
registry.register("search.web", web_search)
```

Re-registering the same id **hot-swaps** the component — the basis of
plug-and-play.

## How ids connect to manifests

```
workflow.yaml   stage.component: pattern.task     ─┐
app.yaml        fills.task:      agent.template     ├─ all resolve to ids in
agents/*.yaml   id:              agent.template     │  the ToolRegistry
tools/*.yaml    id:              tool.template     ─┘
```

The engine resolves each stage's bound id against the registry to get the
callable. If an id is not registered, the in-process runtime records a `stub`
trace entry instead of failing (scaffold behavior).

## Adding a new component (plug)

1. Implement the callable in your app's `graph.py` (or any importable module).
2. Add a manifest under `agents/` or `tools/` with a unique `id` and
   `entrypoint`.
3. Register the id (`registry.register("my.id", my_fn)`), or rely on
   `ToolRegistry.load_from_manifests` once entrypoint-loading is implemented.
4. Reference the id from a workflow stage and/or an `app.yaml` slot fill.

## Removing a component (unplug)

Delete its stage from `workflow.yaml` (and its `fills` entry from `app.yaml`).
The manifest and code can stay in the repo unused, or be deleted. The runtime
is unaffected.

## The neutral Plan

The engine compiles manifests into a runtime-independent `Plan`
(`nodes`, `edges`, `entry`, `terminals`). Both runtimes consume the same Plan:

- `execution.InProcessRuntime` — pure Python, no external deps.
- `langgraph_runtime.LangGraphRuntime` — optional; compiles the Plan onto a
  LangGraph `StateGraph`.

This is why the pattern is **framework-agnostic**: components and manifests
never mention a specific orchestration framework.
