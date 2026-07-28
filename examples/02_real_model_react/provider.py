"""provider.py — planner brains for the real-model ReAct example.

The ReAct planner accepts a `plan_fn(state, config) -> Action | FinalAnswer`.
This module supplies two of them:

  - `openai_plan_fn`  — prompts a real OpenAI chat model and parses its text
                        through the same `parse_planner_output` contract the
                        core ships. Only imported/used when a key is present.
  - `ScriptedProvider` — a deterministic, offline fake that returns canned raw
                        model outputs (JSON strings) in order. Used by the eval
                        harness so the loop runs with no key and we can inject a
                        malformed response to prove recovery.

Both go through `parse_planner_output`, so the parsing/recovery path is exactly
the one a real model exercises.
"""

from __future__ import annotations

import os
from typing import Any

from cogworks_react.contracts import Action, FinalAnswer, parse_planner_output
from cogworks_react.planner import CONTRACT_INSTRUCTIONS, build_scratchpad


def _prompt(state: dict[str, Any]) -> str:
    """Compose the planner prompt from the task and running scratchpad."""
    task = state.get("input", "")
    tools = state.get("available_tools") or ["calc.add", "calc.mul", "text.echo"]
    tool_lines = "\n".join(f"- {t}" for t in tools)
    scratchpad = build_scratchpad(state) or "(no steps yet)"
    return (
        f"{CONTRACT_INSTRUCTIONS}\n\n"
        f"Task: {task}\n\n"
        f"Available tools:\n{tool_lines}\n\n"
        f"Transcript so far:\n{scratchpad}\n\n"
        "Reply with the next JSON object."
    )


def has_openai_key() -> bool:
    return bool(os.environ.get("OPENAI_API_KEY"))


def gateway_base_url() -> str | None:
    """The LiteLLM/OpenAI-compatible proxy base URL, if the demo is configured."""
    return os.environ.get("COGWORKS_GATEWAY_BASE_URL")


def make_gateway_plan_fn(alias: str):
    """Build a `plan_fn` that routes through the LiteLLM gateway on `alias`.

    One OpenAI-compatible endpoint (the proxy) fronts many upstreams; `alias`
    (e.g. `fast` -> local Ollama, `reasoning` -> Bedrock) is the logical model
    the proxy routes on. The base URL and key come from the gateway env vars.
    """

    def gateway_plan_fn(state: dict[str, Any], config: dict[str, Any]) -> Action | FinalAnswer:
        from openai import OpenAI  # imported lazily so the core/tests never need it

        base_url = gateway_base_url()
        api_key = os.environ.get("COGWORKS_GATEWAY_API_KEY") or "sk-no-key-required"
        client = OpenAI(base_url=base_url, api_key=api_key)
        resp = client.chat.completions.create(
            model=alias,
            messages=[{"role": "user", "content": _prompt(state)}],
            temperature=0,
        )
        raw = resp.choices[0].message.content or ""
        return parse_planner_output(raw)

    return gateway_plan_fn


def openai_plan_fn(state: dict[str, Any], config: dict[str, Any]) -> Action | FinalAnswer:
    """A `plan_fn` that calls a real OpenAI chat model and parses its reply.

    Raises at import/call time if the `openai` package or key is missing; the
    caller (`run.py`) guards with `has_openai_key()` first.
    """
    from openai import OpenAI  # imported lazily so the core/tests never need it

    client = OpenAI()
    model = config.get("model") or os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": _prompt(state)}],
        temperature=0,
    )
    raw = resp.choices[0].message.content or ""
    # Same parser a scripted/fake reply uses — malformed output raises
    # MalformedActionError, which the planner turns into a recoverable error.
    return parse_planner_output(raw)


class ScriptedProvider:
    """A deterministic offline planner brain that replays canned raw outputs.

    Give it a list of raw model strings (JSON, optionally malformed). Each call
    pops the next one and parses it through the real contract parser, so a
    malformed entry raises MalformedActionError exactly as a bad model reply
    would — letting the loop's recovery path run for real, offline.
    """

    def __init__(self, raw_outputs: list[str]) -> None:
        self._outputs = list(raw_outputs)
        self._i = 0

    def __call__(self, state: dict[str, Any], config: dict[str, Any]) -> Action | FinalAnswer:
        raw = self._outputs[min(self._i, len(self._outputs) - 1)]
        self._i += 1
        return parse_planner_output(raw)
