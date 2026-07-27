"""model_provider.py — optional model-client resolution behind component contract.

This module keeps model-provider concerns out of runtime adapters and execution
plumbing. Components can resolve declarative model bindings (from manifests) to
provider clients and invoke them while staying within the standard
`(state, config) -> patch` contract.

No provider SDK is required for the in-process runtime. SDK-backed clients are
resolved lazily; if a provider SDK or credentials are missing, resolution
degrades gracefully to a deterministic local client.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ModelSpec:
    """Normalized model declaration from manifest/config."""

    provider: str
    name: str
    params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ModelResult:
    """Provider invocation result normalized for component use."""

    text: str
    usage: dict[str, Any] = field(default_factory=dict)


class ModelClient(Protocol):
    """Provider-independent model client contract."""

    spec: ModelSpec

    def generate(self, *, system_prompt: str, user_input: str) -> ModelResult:
        ...


def normalize_model_spec(raw: dict[str, Any] | None) -> ModelSpec:
    """Normalize model declaration to ModelSpec.

    Accepts both the new `params` key and legacy `parameters` for backwards
    compatibility.
    """
    raw = raw or {}
    provider = str(raw.get("provider") or "mock").strip() or "mock"
    name = str(raw.get("name") or "mock-default").strip() or "mock-default"

    params = raw.get("params")
    if params is None:
        params = raw.get("parameters")
    if not isinstance(params, dict):
        params = {}

    return ModelSpec(provider=provider.lower(), name=name, params=params)


class _MockClient:
    def __init__(self, spec: ModelSpec) -> None:
        self.spec = spec

    def generate(self, *, system_prompt: str, user_input: str) -> ModelResult:
        text = f"[{self.spec.provider}:{self.spec.name}] {user_input}".strip()
        usage = {
            "provider": self.spec.provider,
            "model": self.spec.name,
            "prompt_tokens": len(system_prompt.split()),
            "completion_tokens": len(text.split()),
            "total_tokens": len(system_prompt.split()) + len(text.split()),
        }
        return ModelResult(text=text, usage=usage)


class _UnavailableClient(_MockClient):
    def __init__(self, spec: ModelSpec, reason: str) -> None:
        super().__init__(spec)
        self._reason = reason

    def generate(self, *, system_prompt: str, user_input: str) -> ModelResult:
        result = super().generate(system_prompt=system_prompt, user_input=user_input)
        usage = dict(result.usage)
        usage["degraded"] = True
        usage["reason"] = self._reason
        return ModelResult(text=result.text, usage=usage)


class _OpenAIClient:
    def __init__(self, spec: ModelSpec, client: Any) -> None:
        self.spec = spec
        self._client = client

    def generate(self, *, system_prompt: str, user_input: str) -> ModelResult:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_input},
        ]
        options: dict[str, Any] = {"model": self.spec.name, "messages": messages}
        options.update(self.spec.params)

        response = self._client.chat.completions.create(**options)
        text = response.choices[0].message.content or ""
        usage_obj = getattr(response, "usage", None)
        usage = {
            "provider": self.spec.provider,
            "model": self.spec.name,
            "prompt_tokens": getattr(usage_obj, "prompt_tokens", None),
            "completion_tokens": getattr(usage_obj, "completion_tokens", None),
            "total_tokens": getattr(usage_obj, "total_tokens", None),
        }
        return ModelResult(text=text, usage=usage)


def resolve_model_client(raw: dict[str, Any] | None) -> ModelClient:
    """Resolve declarative model config to a provider client.

    Resolution is best-effort: provider SDKs are optional and resolved lazily.
    Missing SDKs or credentials produce a deterministic degraded client.
    """
    spec = normalize_model_spec(raw)

    if spec.provider == "openai":
        try:
            from openai import OpenAI
        except ImportError:
            return _UnavailableClient(spec, "openai-sdk-missing")

        if not os.getenv("OPENAI_API_KEY"):
            return _UnavailableClient(spec, "openai-api-key-missing")

        try:
            return _OpenAIClient(spec, OpenAI())
        except Exception as exc:  # noqa: BLE001  # pragma: no cover - defensive fallback
            return _UnavailableClient(spec, f"openai-init-failed:{exc}")

    # Unknown providers degrade to deterministic local behavior.
    return _MockClient(spec)
