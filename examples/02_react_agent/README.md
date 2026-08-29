# ReAct agent demo

This demo assembles `apps/react-agent` entirely from manifests. The planner
uses the local Ollama model declared in `agents/planner.yaml`; dispatcher,
router, finalizer, tool permissions, and iteration limits are also manifest
configured.

Install the OpenAI-compatible client and terminal renderer, then pull the
declared model:

```bash
pip install -e ".[gateway,demo]"
ollama pull qwen2.5-coder:7b
ollama serve
```

Keep `ollama serve` running in its own terminal, then run:

```bash
make demo-ollama-live
```

The command streams every planner, dispatcher, selector, and finalizer step,
including tool actions, observations, and routes. The result contains `20` for
the sample arithmetic task. The planner manifest's `demo_chain_v1` strategy
provides a deterministic fallback when Ollama or its client is unavailable.