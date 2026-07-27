# 03 · Observability (OpenTelemetry)

Export cogworks' per-node trace to [OpenTelemetry](https://opentelemetry.io/)
using the core's single observability seam — the `on_node` callback on
`InProcessRuntime`. It fires once per executed node with that node's trace
record; this example turns each record into an OTel span.

The core takes on **no** dependency for this: the OpenTelemetry packages live
in the `[otel-example]` extra, and the wiring lives entirely in this example.

## Run

From the repository root (fully offline, no API key):

```bash
pip install -e ".[otel-example]"
python3 examples/03_observability/run.py
```

It drives the bundled ReAct example app and exports spans to an in-memory
store, then prints the count.

## Expected outcome

The run prints the ReAct answer (`The result is 20.0.`) and a line like:

```
exported spans  : 8
span names      : node:planner, node:dispatch, node:selector, node:planner, ...
OK — 8 spans exported, one per executed node.
```

One span is emitted for every node the runtime executes — including the nodes
the ReAct loop revisits on each iteration — so **exported spans == executed
nodes**. Swap `InMemorySpanExporter` for an OTLP
exporter to send these to a real backend (Jaeger, Tempo, etc.); nothing about
the core or the Plan changes.

## The seam

```python
def on_node(record: dict) -> None:
    with tracer.start_as_current_span(f"node:{record['node']}") as span:
        span.set_attribute("cogworks.component", record["component"])
        span.set_attribute("cogworks.kind", record["kind"])

InProcessRuntime(plan, registry, on_node=on_node).run(state, {})
```

That is the whole integration surface.
