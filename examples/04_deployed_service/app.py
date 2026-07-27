#!/usr/bin/env python3
"""04 · A minimal HTTP service that serves a cogworks Plan.

This shows *how you would serve a Plan over HTTP*: assemble the bundled ReAct
example once at startup, then run it per request. It is a teaching example, not
a production deployment — there are no claims here about scale, traffic, or
uptime. It runs fully offline (the bundled app uses a deterministic brain).

Endpoints:
  POST /run      body {"input": "..."}  -> {"result": ..., "iterations": ...}
  GET  /metrics  -> a tiny plaintext counter of requests served

FastAPI/uvicorn live in the `[service-example]` extra; the cogworks core does
not depend on them.

Run from the repository root:

    pip install -e ".[service-example]"
    uvicorn app:app --app-dir examples/04_deployed_service --port 8000
    # then: curl -s localhost:8000/run -d @examples/04_deployed_service/sample_request.json
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from cogworks.engine import assemble
from cogworks.execution import InProcessRuntime
from cogworks.patterns import get_pattern_dir

_ROOT = Path(__file__).resolve().parents[2]


def _build_runtime() -> InProcessRuntime:
    """Assemble the bundled ReAct example Plan once, at startup."""
    app_dir = _ROOT / "apps" / "react-agent-example"
    sys.path.insert(0, str(app_dir))
    import importlib

    react = importlib.import_module("graph")
    registry = react.build_registry()
    with get_pattern_dir("react-agent-pattern") as pattern_dir:
        plan = assemble(str(app_dir), str(pattern_dir), registry=registry)
    sys.path.pop(0)
    return InProcessRuntime(plan, registry)


app = FastAPI(title="cogworks service example")
_runtime = _build_runtime()
_requests_served = 0


class RunRequest(BaseModel):
    input: str


@app.post("/run")
def run(req: RunRequest) -> dict[str, Any]:
    """Run the Plan for one input and return the final result + a little metadata."""
    global _requests_served
    _requests_served += 1
    final = _runtime.run({"input": req.input}, {})
    return {
        "result": final.get("result"),
        "iterations": final.get("react", {}).get("iterations"),
        "errors": len(final.get("errors", [])),
    }


@app.get("/metrics", response_class=PlainTextResponse)
def metrics() -> str:
    """A tiny plaintext metric. Swap for prometheus-client in a real service."""
    return f"cogworks_requests_served {_requests_served}\n"
