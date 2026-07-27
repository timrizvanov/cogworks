.PHONY: install demo test

install:
	pip install -e .

# One command: a ReAct agent + a non-ReAct optimizer, each with Plan, result,
# and trace, rendered with rich. Runs fully offline (no API key).
demo:
	pip install -e ".[demo]" -q
	python3 examples/01_offline_walkthrough/demo.py

test:
	pytest -q
