PYTHON ?= python3
COGWORKS = $(PYTHON) -m cogworks.engine

.PHONY: install demo demo-deterministic demo-react demo-ollama-live ollama-live test

install:
	$(PYTHON) -m pip install -e .

demo: demo-deterministic demo-ollama-live

demo-deterministic:
	$(PYTHON) -m pip install -e . -q --no-warn-script-location
	$(PYTHON) examples/01_deterministic/run.py

demo-react: demo-ollama-live

demo-ollama-live:
	$(PYTHON) -m pip install -e ".[gateway,demo]" -q --no-warn-script-location
	$(COGWORKS) --app apps/react-agent --trace-live --output text --input "add 2 and 3 then multiply by 4"

ollama-live: demo-ollama-live

test:
	$(PYTHON) -m pytest -q
