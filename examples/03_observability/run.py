#!/usr/bin/env python3
"""03 · Observability — export cogworks' per-node trace to OpenTelemetry.

cogworks' core exposes a single observability seam: an optional `on_node`
callback on `InProcessRuntime` that fires once per executed node with that
node's trace record. This example turns each of those records into an
OpenTelemetry span — with zero changes to the core and no dependency added to
it. The OTel packages live in the `[otel-example]` extra.

It runs fully offline (no API key): it drives the bundled ReAct example app and
exports one span per node to an in-memory span store, then prints the count so
you can see spans == executed nodes.

Run from the repository root:

    pip install -e ".[otel-example]"
    python3 examples/03_observability/run.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

# The repo root holds apps/; this example is two levels below it.
_ROOT = Path(__file__).resolve().parents[2]

try:
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )
except ImportError:
    print(
        "This example needs the OpenTelemetry SDK. Install it with:\n"
        '    pip install -e ".[otel-example]"',
        file=sys.stderr,
    )
    raise SystemExit(1) from None

from cogworks.engine import assemble
from cogworks.execution import InProcessRuntime
from cogworks.patterns import get_pattern_dir


def _make_exporter() -> tuple[Any, InMemorySpanExporter]:
    """Wire an OTel tracer that records spans into an in-memory store."""
    provider = TracerProvider()
    memory = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(memory))
    tracer = provider.get_tracer("cogworks.example.observability")
    return tracer, memory


def _span_from_record(tracer: Any) -> Any:
    """Return an `on_node` callback that emits one OTel span per node record."""

    def on_node(record: dict[str, Any]) -> None:
        # A single, self-contained span per node. In a real system you would
        # keep a parent span open for the whole run and nest these under it.
        with tracer.start_as_current_span(f"node:{record['node']}") as span:
            span.set_attribute("cogworks.node", record["node"])
            span.set_attribute("cogworks.component", record["component"])
            span.set_attribute("cogworks.kind", record["kind"])
            failure = record.get("failure")
            span.set_attribute("cogworks.failed", failure is not None)

    return on_node


def main() -> int:
    tracer, memory = _make_exporter()

    # Reuse the bundled ReAct example app so the Plan and node count are real.
    app_dir = _ROOT / "apps" / "react-agent-example"
    sys.path.insert(0, str(app_dir))
    import importlib

    react = importlib.import_module("graph")
    registry = react.build_registry()
    with get_pattern_dir("react-agent-pattern") as pattern_dir:
        plan = assemble(str(app_dir), str(pattern_dir), registry=registry)
    sys.path.pop(0)

    runtime = InProcessRuntime(plan, registry, on_node=_span_from_record(tracer))
    final = runtime.run({"input": "add 2 and 3 then multiply by 4"}, {})

    spans = memory.get_finished_spans()

    print(f"answer          : {final.get('result')}")
    print(f"exported spans  : {len(spans)}")
    print("span names      : " + ", ".join(s.name for s in spans))

    if not spans:
        print("ERROR: no spans were exported", file=sys.stderr)
        return 1
    print(f"\nOK — {len(spans)} spans exported, one per executed node.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
