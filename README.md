# Cogworks

Cogworks turns a YAML description of an agent workflow into a readable
Plan you can inspect, print and visualise before anything runs. It is a
frozen reference implementation of the inspectable-plan pattern: no new
features are planned for the runtime.

The Plan is a neutral, human-readable intermediate representation of the
workflow. It can be printed, visualised as Mermaid or DOT, and checked at
load time before a model call happens.

That separate, readable Plan is the point. You can inspect, review and
version-control exactly what will execute, in the same way you would review
a deployment manifest, before anything runs.

## Quickstart

Requires Python 3.12 or newer. PyYAML is the only required dependency.

```bash
pip install -e .
python3 examples/01_deterministic/run.py
```

The deterministic demo runs the meta-loop app with plain Python components,
no model and no API key, and exits after selecting candidate 3 with a
score of `1.00`.

Inspect a Plan without running it (prints the entry node, nodes, and each
edge with its routing condition):

```bash
cogworks --app apps/react-agent --assemble-only
```

Visualise the same Plan as Mermaid (or `--visualize dot` for Graphviz):

```bash
cogworks --app apps/react-agent --visualize mermaid
```

Run the ReAct demo with live tracing. It needs the gateway and demo
extras. With a local Ollama model it runs against the model; without one it
falls back to a deterministic demo chain and still returns `20.0` for the
sample task, which was verified on this VM. (The live-model path was not
run here.)

```bash
pip install -e ".[gateway,demo]"
ollama pull qwen2.5-coder:7b
ollama serve                 # keep this running in another terminal
make demo-ollama-live
```

## How it runs

The Plan runs in-process with no orchestration-framework dependency, or on
LangGraph, chosen at bind time. The condition evaluator is shared by both
runtimes, so a workflow routes the same either way.

- **Manifests:** declarative YAML → loader → engine → Plan (IR)
- **Validation:** manifests are validated at load time (required files,
  contracts version, slot fills, and schema documents), and each app
  carries JSON Schema contracts for its input and output state
- **Visualisation:** Plan printable as Mermaid or DOT
- **Models:** LiteLLM / OpenAI-compatible `gateway` model provider,
  configured by manifest or environment, with keys read from environment
  variables
- **Dependencies:** PyYAML is the only required dependency. Python 3.12+.

Bundled patterns: `skeleton`, `react-agent`, `best-of-n`. One deterministic
demo and one ReAct demo ship with the repo.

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

## Observability

Every run produces structured per-node tracing. `--trace-json` records
inputs, outputs, token usage, latency and failures for each node, so a run
can be inspected after the fact node by node:

```bash
cogworks --app apps/meta-loop --input "hello" --trace-json
```

```json
[
  {
    "node": "selector",
    "component": "selector.meta",
    "kind": "selector",
    "inputs": { "state": { "input": "hello" }, "config": { "max_iterations": 3 } },
    "outputs": { "route": "sample" },
    "tokens": {},
    "latency_ms": 0.003,
    "failure": null
  }
]
```

The same record shape is produced by both runtimes, so routing decisions,
timings and failures are visible without an executor-specific tracer.

## Scope

What cogworks does:

- Compiles YAML manifests into an inspectable, validatable Plan
- Runs that Plan in-process or on LangGraph
- Traces each node with structured JSON output

Out of scope:

- Managed memory
- A full eval harness
- Deployment or hosting
- Guardrails
- A human-in-the-loop UI

## Who it is for

- People learning the inspectable-plan pattern hands-on
- Regulated teams (healthcare, finance) that need a human-readable,
  version-controlled, auditable workflow definition before execution

## Status

Cogworks is a frozen reference implementation. The production agent work
lives in a separate repo, `aws-agent-core`, built on Strands and Bedrock
AgentCore. Cogworks shows the thinking behind it.

The only additions worth considering in future: restoring the
OpenTelemetry export (it used to ship as an example, exporting the
per-node trace as spans), or a Plan → AgentCore compiler, and only if a
concrete use for one of them shows up.

## Tests

CI runs the suite on Python 3.12 with `ruff`, plus a base-install job
that proves the core runs with no orchestration framework installed.
Verified on a clean checkout, 4 Dec 2026: **106 passed, 2 skipped**.

```bash
pip install -e ".[dev]"
pytest -q
```

## Licence

MIT. See [LICENSE](LICENSE).
