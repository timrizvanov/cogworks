# 02 · Real-model ReAct + offline eval

The bundled walkthrough runs the ReAct loop with a deterministic "brain" so it
works with no API key. This example shows the **same neutral Plan and runtime**
driven by a real LLM: the model is bound as the planner's `plan_fn`, nothing
else changes. It also ships an **offline eval harness** that exercises the exact
same parse/route/recover path deterministically, including malformed-output
recovery.

- `provider.py`: planner brains: `openai_plan_fn` (calls OpenAI directly),
  `make_gateway_plan_fn(alias)` (routes through a LiteLLM/OpenAI-compatible
  gateway on a capability alias), and `ScriptedProvider` (replays canned raw
  outputs offline). All three parse through the core's `parse_planner_output`.
- `run.py`: the live run. **Env-gated**: prefers the gateway when
  `COGWORKS_GATEWAY_BASE_URL` is set, else a direct OpenAI run when
  `OPENAI_API_KEY` is set, else prints a skip line and exits 0.
- `litellm.config.yaml`: maps capability aliases `fast` -> a local Ollama model
  and `reasoning` -> a cheap Bedrock model (Amazon Nova Micro), for the gateway
  mode below.
- `eval.py`: the offline harness. No key required.

## Run

From the repository root.

Offline eval (deterministic, no key):

```bash
python3 examples/02_real_model_react/eval.py
```

Live model, direct OpenAI (optional):

```bash
export OPENAI_API_KEY=...
pip install openai
python3 examples/02_real_model_react/run.py
```

Gateway mode — one LiteLLM proxy fronting a local model + a cheap Bedrock model
(optional). The **same neutral Plan** is run twice, once per capability alias,
and each run prints which alias served it — the model gateway is a component,
not the framework.

```bash
# 1) Start the gateway (own terminal). fast -> Ollama, reasoning -> Bedrock.
pip install "litellm[proxy]" && pip install -e ".[gateway]"
ollama pull qwen2.5                   # for the `fast` alias (a ~7B model follows
                                      # the JSON contract reliably)
export AWS_PROFILE=... AWS_REGION=us-east-1   # for the `reasoning` (Bedrock) alias
litellm --config examples/02_real_model_react/litellm.config.yaml --port 4000

# 2) Point the example at the proxy and run it.
export COGWORKS_GATEWAY_BASE_URL=http://localhost:4000
python3 examples/02_real_model_react/run.py
```

The app requests logical aliases (`fast`, `reasoning`); the proxy resolves each
to a concrete deployment, so graph code never names a vendor model id.

## Expected outcome

`eval.py` prints one line per case and a summary, exiting 0 only if all pass:

```
[PASS] arithmetic           answer='The result is 20.0.'
[PASS] fenced_json          answer='The result is 20.0.'
[PASS] echo_then_final      answer='hi'
[PASS] malformed_recovers   recovered after 1 error(s); answer='The result is 20.0.'

4/4 passed
```

The `malformed_recovers` case feeds the loop invalid model output first; the
planner records a structured `MalformedActionError` and re-plans, and the run
still reaches the correct answer, proving recovery rather than a crash.

`run.py` reaches an answer containing `20` for the sample task. In gateway mode
it prints one line per alias, e.g.:

```
task    : add 2 and 3 then multiply by 4
gateway : http://localhost:4000
[gateway:fast] answer='20' iterations=3 errors=0
[gateway:reasoning] answer='20' iterations=3 errors=0
```

(`fast` is the local Ollama model, `reasoning` is Amazon Nova Micro on Bedrock —
the same neutral Plan, two different upstreams, selected only by capability
alias.)

With neither `COGWORKS_GATEWAY_BASE_URL` nor `OPENAI_API_KEY` set it prints a
`skipped (no model)` line and exits 0.

## Why this matters

Non-determinism (including malformed model output) is handled at the boundary
by the core's contract parser and the planner's recovery path, not by ad-hoc
`try/except` scattered through app code. Swapping the real model for a scripted
one is a one-line `plan_fn` change, which is what makes the loop testable
offline.
