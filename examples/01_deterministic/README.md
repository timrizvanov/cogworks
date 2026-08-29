# Deterministic demo

This demo runs the `apps/meta-loop` manifests through `InProcessRuntime`. Its
components generate and score three manifest-shaped candidates with plain
Python. It does not resolve or invoke a model client.

From the repository root:

```bash
pip install -e .
python3 examples/01_deterministic/run.py
```

The run exits successfully after selecting candidate 3 with a score of `1.00`.