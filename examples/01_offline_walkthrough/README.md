# 01 · Offline walkthrough

A self-contained tour of cogworks that runs **fully offline (no API key)**. For
two workflows it prints the assembled Plan, a live run, and the result:

- **ReAct agent** — a reason → act → observe loop that solves
  `add 2 and 3 then multiply by 4`, reaching `20.0` in 3 iterations with 0
  errors.
- **Meta-loop** — a non-ReAct optimizer that samples candidate configs and
  scores them on a rising bar, keeping the best.

Both use the **same neutral Plan and the same runtime**; only the bound
components differ. That is the whole point of the pattern.

## Run

From the repository root:

```bash
make demo          # installs the demo extra (rich) and runs this walkthrough
# or, directly:
pip install -e ".[demo]"
python3 examples/01_offline_walkthrough/demo.py
```

Output uses [`rich`](https://github.com/Textualize/rich) when available and
falls back to plain text otherwise, so it always runs.

## Expected outcome

The ReAct section ends with `✔ The result is 20.0` (3 iterations, 0 errors) and
the meta-loop section shows candidate scores rising to `1.00 ★`. The process
exits 0.
