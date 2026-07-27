# 04 · Deployed service

A minimal HTTP service that serves a cogworks Plan: it assembles the bundled
ReAct example once at startup and runs it per request. This is a **teaching
example of how you'd serve a Plan** — it makes no claims about production
traffic, scale, or uptime. It runs fully offline (the bundled app uses a
deterministic brain, no API key).

FastAPI and uvicorn live in the `[service-example]` extra; the cogworks core
does not depend on them.

## Endpoints

- `POST /run` — body `{"input": "..."}` → `{"result": ..., "iterations": ..., "errors": ...}`
- `GET /metrics` — a tiny plaintext request counter (swap for `prometheus-client` in a real service)

## Run

From the repository root:

```bash
pip install -e ".[service-example]"
uvicorn app:app --app-dir examples/04_deployed_service --port 8000
```

Then, in another shell:

```bash
curl -s -H "Content-Type: application/json" \
     localhost:8000/run -d @examples/04_deployed_service/sample_request.json
curl -s localhost:8000/metrics
```

## Expected outcome

`/run` returns HTTP 200 with the Plan's final state, e.g.:

```json
{"result": "The result is 20.0.", "iterations": 3, "errors": 0}
```

`/metrics` returns HTTP 200 with a line like `cogworks_requests_served 1`.

## Container

```bash
docker build -f examples/04_deployed_service/Dockerfile -t cogworks-service .
docker run -p 8000:8000 cogworks-service
```

## Note on scope

This exists to show the shape of serving a neutral Plan (assemble once, run per
request, expose a health/metrics surface). Real deployments would add auth,
input validation, request limits, structured logging/tracing (see
`examples/03_observability/`), and a proper metrics exporter.
