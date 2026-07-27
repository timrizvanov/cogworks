# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions track the
package release (a separate axis from the manifest `contracts_version`).

## [5.0.0]

### Added
- Framework-agnostic core: manifests → loader → engine → neutral `Plan`,
  consumed by an in-process runtime (zero deps) and an optional LangGraph adapter.
- Safe, `eval`-free condition evaluator shared by both runtimes, so routing is
  identical across frameworks.
- Cross-runtime equivalence test asserting the in-process and LangGraph runtimes
  produce the same final state from one Plan.
- `cogworks --visualize {mermaid,dot}` - render the assembled Plan as a Mermaid
  flowchart or Graphviz DOT graph straight from the IR.
- `cogworks --trace-json` - surface the structured per-node trace (inputs,
  outputs, token usage, latency, failures) captured on every run.
- Direct unit tests for the neutral core (`build_plan`, `conditions.evaluate`,
  `loader.validate`, `InProcessRuntime`) and a smoke test across all bundled
  patterns.
- Bundled patterns: skeleton, react-agent, best-of-n, retry-with-critique,
  self-consistency.
- `InProcessRuntime(on_node=...)` - an optional, zero-dependency callback fired
  once per executed node with its trace record; the seam for exporting traces.
- `examples/` - standalone apps built on the core: an offline walkthrough, a
  real-model ReAct loop with an offline eval harness, an OpenTelemetry trace
  exporter, and a minimal HTTP service. Example deps live in optional extras
  (`otel-example`, `service-example`), never in the core.
- MIT `LICENSE`.

### Changed
- Reconciled version identity to `5.0.0` (package) with `metadata/v5` as the
  manifest contracts version - two deliberately separate axes.
- Module docstrings now describe implemented behavior (removed stale
  "STUB/TODO" scaffolding notes).

### Fixed
- Exception-chaining lint across the core; `ruff check src/` is clean.
