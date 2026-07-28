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


# Params that configure the client/transport rather than the completion call.
# They are stripped from the per-request options before hitting the API.
_CLIENT_ONLY_PARAMS = frozenset({"base_url", "api_key"})


class _OpenAIClient:
    """OpenAI-compatible chat client.

    Works for the OpenAI API directly and for any OpenAI-compatible endpoint
    (e.g. a LiteLLM proxy) when the underlying client is constructed with a
    ``base_url``. ``spec.name`` is the model or capability alias handed to the
    endpoint verbatim.
    """

    def __init__(self, spec: ModelSpec, client: Any) -> None:
        self.spec = spec
        self._client = client

    def generate(self, *, system_prompt: str, user_input: str) -> ModelResult:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_input},
        ]
        options: dict[str, Any] = {"model": self.spec.name, "messages": messages}
        # Forward only completion params; client-only keys (base_url/api_key)
        # configure the transport, not the request.
        options.update({k: v for k, v in self.spec.params.items() if k not in _CLIENT_ONLY_PARAMS})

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

    if spec.provider in ("gateway", "litellm"):
        return _resolve_gateway_client(spec)

    # Unknown providers degrade to deterministic local behavior.
    return _MockClient(spec)


def _resolve_gateway_client(spec: ModelSpec) -> ModelClient:
    """Resolve a `gateway`/`litellm` model to an OpenAI-compatible proxy client.

    A single OpenAI-compatible endpoint (e.g. a privately deployed LiteLLM
    proxy) fronts many non-OpenAI upstreams. ``spec.name`` is the logical model
    or capability alias (e.g. ``fast``, ``reasoning``) the proxy routes on.

    Config precedence (highest first):
      - ``base_url`` / ``api_key`` from ``spec.params``,
      - env ``COGWORKS_GATEWAY_BASE_URL`` / ``COGWORKS_GATEWAY_API_KEY``,
      - env ``OPENAI_BASE_URL`` / ``OPENAI_API_KEY``.

    A dummy key is used when none is supplied, since local proxies often accept
    unauthenticated calls. Resolution degrades gracefully (never raises).
    """
    base_url = (
        spec.params.get("base_url")
        or os.getenv("COGWORKS_GATEWAY_BASE_URL")
        or os.getenv("OPENAI_BASE_URL")
    )
    if not base_url:
        return _UnavailableClient(spec, "gateway-base-url-missing")

    try:
        from openai import OpenAI
    except ImportError:
        return _UnavailableClient(spec, "openai-sdk-missing")

    api_key = (
        spec.params.get("api_key")
        or os.getenv("COGWORKS_GATEWAY_API_KEY")
        or os.getenv("OPENAI_API_KEY")
        or "sk-no-key-required"  # local proxies commonly ignore the key
    )

    try:
        return _OpenAIClient(spec, OpenAI(base_url=str(base_url), api_key=str(api_key)))
    except Exception as exc:  # noqa: BLE001  # pragma: no cover - defensive fallback
        return _UnavailableClient(spec, f"gateway-init-failed:{exc}")
