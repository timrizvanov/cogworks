# Examples

Runnable apps built **on** cogworks. Each imports the published core
(`import cogworks`) and adds nothing back to it — the core stays
framework-agnostic and zero-dependency. Example-only dependencies (a model
client, OpenTelemetry, a web framework) live in named optional extras in
`pyproject.toml`, so installing the core never pulls them in.

Run each example from the repository root.

| Example | What it shows | Needs a key? | Extra |
|---|---|---|---|
| [`01_offline_walkthrough/`](01_offline_walkthrough/) | The Plan IR, a ReAct loop, and a meta-loop optimizer — the same neutral Plan on the same runtime, fully offline. | No | `.[demo]` |
| [`02_real_model_react/`](02_real_model_react/) | The same ReAct Plan driven by a real LLM, plus an offline eval harness that scores cases and proves malformed-output recovery. | Optional | none (offline); a provider key for the live run |
| [`03_observability/`](03_observability/) | Exporting cogworks' per-node trace to OpenTelemetry via the core `on_node` hook. | No | `.[otel-example]` |
| [`04_deployed_service/`](04_deployed_service/) | A minimal HTTP service that assembles and runs a Plan per request, with a `/metrics` endpoint and a Dockerfile. | No | `.[service-example]` |

## The one interface these examples rely on

The core exposes a single observability seam — an optional `on_node(record)`
callback on `InProcessRuntime` that fires once per executed node with that
node's trace record. Everything else here (model calls, span export, HTTP) is
built entirely in the example, not in the core.
