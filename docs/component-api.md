# Component API

Every pluggable piece in this pattern, including agents, tools, selectors, and
finalizers,
shares **one contract**. That single contract lets you add and remove
components while the runtime stays fixed.

> For the CLI, app-authoring steps, model/evaluator/tracing details, and ReAct +
> meta-loop internals, see [`guides.md`](guides.md).

## The component contract

A component is any callable with this signature:

```python
def component(state: dict, config: dict) -> dict:
    """Return a *state patch* (a partial dict merged into the run state)."""
    ...
```

- `state` - the current run state. On the first node it satisfies
  `schemas/input.schema.json`; by the terminal node it should satisfy
  `schemas/output.schema.json`.
- `config` - merged configuration. Precedence from lowest to highest is
  call-time run config, `app.yaml -> settings`, trace metadata, then the stage's
  `config` block.
- **return value** - a dict that is merged (`state.update(patch)`) into the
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

`agent` and `tool` are both *task* components at runtime. The distinction is
declarative (for prompts, model bindings, tool exposure), not structural.

## Registering a component

Assembly loads component entrypoints from manifests and registers each callable
under its stable string id:

```yaml
id: search.web
name: Web Search
kind: tool
entrypoint: graph.py:web_search
```

File entrypoints resolve relative to the app directory. Dotted Python
entrypoints such as `package.module:function` are also supported.

Programmatic registration remains available for tests, temporary overrides,
and hot-swapping:

```python
from cogworks.tool_registry import ToolRegistry

registry = ToolRegistry()

@registry.tool("search.web", category="retrieval")
def web_search(state, config):
    return {"docs": ["..."]}

# or imperatively:
registry.register("search.web", web_search)
```

Re-registering the same id **hot-swaps** the component. This is the basis of
plug-and-play.

## How ids connect to manifests

```
workflow.yaml       stage.component: pattern.task
app.yaml            fills.task:      agent.template
agents/*.yaml       id:              agent.template
orchestration/*.yaml id:             control.router
tools/*.yaml        id:              tool.template
              │
              ▼
            ToolRegistry ids
```

The engine resolves each stage's bound id against the registry to get the
callable. If an id is not registered, the in-process runtime records a `stub`
trace entry and keeps running (scaffold behavior).

## Adding a new component (plug)

1. Implement the callable in your app's `graph.py` or another importable module.
2. Add a manifest under `agents/` or `tools/` with a unique `id` and
   `entrypoint`.
3. Reference the id from a workflow stage or an `app.yaml` slot fill.

`assemble_with_registry` loads manifests from `agents/`, `orchestration/`, and
`tools/` before it builds the Plan. Programmatic registration is only needed
when an application intentionally overrides that assembly path.

## Removing a component (unplug)

Delete its stage from `workflow.yaml` (and its `fills` entry from `app.yaml`).
The manifest and code can stay in the repo unused, or be deleted. The runtime
is unaffected.

## The neutral Plan

The engine compiles manifests into a runtime-independent `Plan`
(`nodes`, `edges`, `entry`, `terminals`). Both runtimes consume the same Plan:

- `execution.InProcessRuntime` - pure Python, no external deps.
- `langgraph_runtime.LangGraphRuntime` - optional; compiles the Plan onto a
  LangGraph `StateGraph`.

This keeps components and manifests focused on ids and contracts. Runtime
adapters consume the resulting Plan.

## ReAct components (`cogworks_react`)

The optional `cogworks_react` layer adds ReAct ("Reason + Act") on top of
the neutral core. Its four components follow the **same** `(state, config) ->
patch` contract as everything else - they just agree on a small set of
well-known state keys (see the ReAct state contract in
[`guides.md`](guides.md#react-state-contract)). The core
stays independent of this package.

For programmatic assembly, register them with one helper:

```python
from cogworks_react import register_react_components

register_react_components(registry, allowed=["search.web", "calc.add"])
# binds: react.planner, react.dispatch, react.router, react.finalize
```

`allowed` is an optional safety boundary: the dispatcher rejects any tool id the
planner selects that is not in the list.

### `react.planner` - the "reason" step

```python
def react_planner(state: dict, config: dict) -> dict: ...
```

- Reads `state["input"]` and the `messages` scratchpad. Tool descriptions come
  from `state["available_tools"]`, `config["available_tools"]`, or the planner
  manifest's `tools` list, in that precedence order.
- Produces the next step by either calling a supplied
  `config["plan_fn"](state, config) -> Action | FinalAnswer`, or prompting the
  model resolved from the agent manifest's `model:` block and parsing its text.
  A `model.provider: gateway` (alias `litellm`) block routes that call to an
  OpenAI-compatible endpoint. The endpoint can be Ollama directly or a gateway
  such as LiteLLM. With a gateway, `name` can be a capability alias such as
  `fast` or `reasoning`. See
  [`guides.md`](guides.md#model-provider-manifests).
- **Patch on an action:** `{"pending_action": {...}, "route": "act", "messages": [...], "iteration": n}`.
- **Patch on a final answer:** `{"final_answer": "...", "route": "finish", "pending_action": None, "messages": [...]}`.
- **Patch on malformed output:** records a `malformed_action` entry in
  `errors`, clears `pending_action`, and stays on `route="act"` so the loop
  keeps running and can recover on the next turn.

The model contract the planner parses uses one of these JSON objects:

```json
{"action": {"tool": "<id>", "arguments": {}}}
```

```json
{"final_answer": "<text>"}
```

`parse_planner_output` tolerates JSON fences, extracts a contract object from
mixed model text, and coerces non-string final answers to JSON.

When the planner manifest sets `strategy.fallback: demo_chain_v1`, malformed
output and provider invocation failures use the deterministic arithmetic demo
chain. This strategy is specific to the bundled demonstration app.

### `react.dispatch` - the "act" step

Created as a closure over the registry (which is why `register_react_components`
needs the registry), so it can resolve the **planner-selected** tool id at
runtime:

```python
from cogworks_react import make_dispatcher
dispatch = make_dispatcher(registry, allowed=["search.web"])
```

- Reads `state["pending_action"]`; if absent, returns `{"route": "act"}`.
- Resolves the tool id, checks the allow-list, and **validates arguments**
  against the tool manifest's `arguments` schema (lightweight: `type: object` +
  `required` keys).
- Invokes the tool with the action arguments under `config["arguments"]`.
- **Patch:** appends an `Observation` to `messages` and `observations`, clears
  `pending_action`, and sets `route="act"`.
- **On failure** (unknown tool, bad arguments, or a tool that raised) it records
  a failed `Observation` plus a structured entry in `errors` and still routes
  back to the planner, so failures surface as recorded data while the loop
  keeps running.

Tools invoked here are ordinary components. The registry wrapper catches tool
exceptions and surfaces them as an `_error` patch; the dispatcher detects that
and converts it into a `tool_execution_error`.

### `react.router` - the loop guard (selector slot)

```python
def react_router(state: dict, config: dict) -> dict: ...
```

- If the planner already set `route="finish"` (or `final_answer` is present), it
  passes `finish` through.
- Otherwise it compares `state["iteration"]` against `max_iterations` (from
  `config` or the manifest, default 6). Under the cap it returns
  `{"route": "act"}`; at the cap it forces `{"route": "finish", ...}` with a
  synthesized `final_answer` and an `iteration_limit` error, guaranteeing
  termination.

### `react.finalize` - the terminal step

```python
def react_finalizer(state: dict, config: dict) -> dict: ...
```

- Promotes `final_answer` to `result` (the app's `output.schema.json` field),
  falling back to the last observation if no answer was declared.
- Attaches a `react` summary: `{"iterations": n, "observations": n, "errors": n}`.

### ReAct data types and errors

`cogworks_react.contracts` defines the only ReAct-specific data shapes:

- `Action(tool: str, arguments: dict)`
- `Observation(tool: str, content, ok: bool, error: str | None)`
- `FinalAnswer(content: str)`

`cogworks_react.errors` defines a structured failure family, all
subclassing `ReActError` and serializable via `.to_dict()`:

| error                 | `code`                | raised when                            |
| --------------------- | --------------------- | -------------------------------------- |
| `MalformedActionError`| `malformed_action`    | planner output isn't a valid step      |
| `UnknownToolError`    | `unknown_tool`        | tool unregistered / not allow-listed   |
| `ToolArgumentError`   | `tool_argument_error` | arguments fail the tool's schema       |
| `ToolExecutionError`  | `tool_execution_error`| the tool raised while running          |

### Extending / swapping ReAct components

Because every piece is a registry id, you customize by changing its manifest
entrypoint or slot fill:

- **Different reasoning:** point `react.planner` at a new planner and declare
  its prompt and model in the agent manifest. The example app enables a
  deterministic fallback through planner manifest strategy
  (`strategy.fallback: demo_chain_v1`) for offline resilience.
- **Different dispatch policy:** update the dispatch manifest factory with a
  tighter allow-list or a different dispatcher entrypoint.
- **Different loop policy:** point the router manifest at a component that
  enforces token budgets, wall-clock caps, or convergence checks.
- **Different output shaping:** point the finalizer manifest at a component
  that matches a richer `output.schema.json`.

The ReAct **pattern** (bundled as `cogworks/patterns/react-agent-pattern/`) and
its `conditional_edges` are unchanged by these swaps. Only the bound
component ids change.
