# 02 · Real-model ReAct + offline eval

The bundled walkthrough runs the ReAct loop with a deterministic "brain" so it
works with no API key. This example shows the **same neutral Plan and runtime**
driven by a real LLM — the model is bound as the planner's `plan_fn`, nothing
else changes. It also ships an **offline eval harness** that exercises the exact
same parse/route/recover path deterministically, including malformed-output
recovery.

- `provider.py` — two planner brains: `openai_plan_fn` (calls a real model and
  parses its reply through the core's `parse_planner_output`) and
  `ScriptedProvider` (replays canned raw outputs offline through the *same*
  parser).
- `run.py` — the live run. **Env-gated**: with no `OPENAI_API_KEY` it prints a
  skip line and exits 0.
- `eval.py` — the offline harness. No key required.

## Run

From the repository root.

Offline eval (deterministic, no key):

```bash
python3 examples/02_real_model_react/eval.py
```

Live model (optional):

```bash
export OPENAI_API_KEY=...
pip install openai
python3 examples/02_real_model_react/run.py
```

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
still reaches the correct answer — proving recovery rather than a crash.

`run.py` with a key reaches an answer containing `20` for the sample task; with
no key it prints `skipped (no key)` and exits 0.

## Why this matters

Non-determinism (including malformed model output) is handled at the boundary
by the core's contract parser and the planner's recovery path — not by ad-hoc
`try/except` scattered through app code. Swapping the real model for a scripted
one is a one-line `plan_fn` change, which is what makes the loop testable
offline.
