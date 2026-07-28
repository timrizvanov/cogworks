"""Unit tests for model_provider — including the gateway/LiteLLM provider.

These are fully offline and never import the `openai` SDK: the gateway path is
exercised by monkeypatching a fake OpenAI-compatible client into the module, so
the seam is verified in CI without network access or credentials. Degradation
paths (missing SDK / missing base_url) are asserted too, proving assembly stays
resilient when the optional SDK or config is absent.
"""

from __future__ import annotations

import sys
import types
from typing import Any, ClassVar

import pytest

from cogworks.model_provider import (
    ModelSpec,
    _MockClient,
    _OpenAIClient,
    _UnavailableClient,
    normalize_model_spec,
    resolve_model_client,
)

# --- normalize_model_spec ---------------------------------------------------


def test_normalize_defaults_to_mock() -> None:
    spec = normalize_model_spec(None)
    assert spec == ModelSpec(provider="mock", name="mock-default", params={})


def test_normalize_lowercases_provider_and_accepts_gateway_alias() -> None:
    spec = normalize_model_spec({"provider": "LiteLLM", "name": "fast"})
    assert spec.provider == "litellm"
    assert spec.name == "fast"


def test_normalize_accepts_legacy_parameters_key() -> None:
    spec = normalize_model_spec({"provider": "gateway", "name": "x", "parameters": {"temperature": 0}})
    assert spec.params == {"temperature": 0}


# --- fake OpenAI-compatible client (no SDK, no network) ---------------------


class _FakeMessage:
    def __init__(self, content: str) -> None:
        self.content = content


class _FakeChoice:
    def __init__(self, content: str) -> None:
        self.message = _FakeMessage(content)


class _FakeUsage:
    prompt_tokens = 5
    completion_tokens = 7
    total_tokens = 12


class _FakeResponse:
    def __init__(self, content: str) -> None:
        self.choices = [_FakeChoice(content)]
        self.usage = _FakeUsage()


class _FakeCompletions:
    def __init__(self, sink: dict[str, Any]) -> None:
        self._sink = sink

    def create(self, **options: Any) -> _FakeResponse:
        self._sink.update(options)
        return _FakeResponse("routed-answer")


class _FakeChat:
    def __init__(self, sink: dict[str, Any]) -> None:
        self.completions = _FakeCompletions(sink)


class _FakeOpenAI:
    """Stands in for openai.OpenAI; records constructor + request kwargs."""

    last_init: ClassVar[dict[str, Any]] = {}

    def __init__(self, **kwargs: Any) -> None:
        type(self).last_init = dict(kwargs)
        self._sink: dict[str, Any] = {}
        self.chat = _FakeChat(self._sink)

    @property
    def request_options(self) -> dict[str, Any]:
        return self._sink


def _install_fake_openai(monkeypatch: pytest.MonkeyPatch) -> type[_FakeOpenAI]:
    """Make `from openai import OpenAI` resolve to the fake, no real SDK needed."""
    _FakeOpenAI.last_init = {}
    fake_module = types.ModuleType("openai")
    fake_module.OpenAI = _FakeOpenAI  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "openai", fake_module)
    return _FakeOpenAI


# --- gateway resolution -----------------------------------------------------


def test_gateway_uses_base_url_from_params(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _install_fake_openai(monkeypatch)
    monkeypatch.delenv("COGWORKS_GATEWAY_BASE_URL", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)

    client = resolve_model_client(
        {"provider": "gateway", "name": "reasoning", "params": {"base_url": "http://proxy:4000"}}
    )
    assert isinstance(client, _OpenAIClient)
    assert fake.last_init["base_url"] == "http://proxy:4000"


def test_gateway_reads_env_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _install_fake_openai(monkeypatch)
    monkeypatch.setenv("COGWORKS_GATEWAY_BASE_URL", "http://env-proxy:4000")

    client = resolve_model_client({"provider": "litellm", "name": "fast"})
    assert isinstance(client, _OpenAIClient)
    assert fake.last_init["base_url"] == "http://env-proxy:4000"


def test_gateway_forwards_alias_and_completion_params_only(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake_openai(monkeypatch)
    monkeypatch.setenv("COGWORKS_GATEWAY_BASE_URL", "http://proxy:4000")

    client = resolve_model_client(
        {
            "provider": "gateway",
            "name": "fast",
            "params": {"base_url": "http://proxy:4000", "api_key": "sekret", "temperature": 0.2},
        }
    )
    result = client.generate(system_prompt="sys", user_input="hi")

    # The alias is the model; client-only params never reach the request.
    opts = client._client.request_options  # type: ignore[attr-defined]
    assert opts["model"] == "fast"
    assert opts["temperature"] == 0.2
    assert "base_url" not in opts and "api_key" not in opts
    assert [m["role"] for m in opts["messages"]] == ["system", "user"]

    # Usage is normalized to the standard shape the trace layer expects.
    assert result.text == "routed-answer"
    assert result.usage["provider"] == "gateway"
    assert result.usage["model"] == "fast"
    assert result.usage["total_tokens"] == 12


def test_gateway_defaults_api_key_for_local_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _install_fake_openai(monkeypatch)
    monkeypatch.setenv("COGWORKS_GATEWAY_BASE_URL", "http://proxy:4000")
    monkeypatch.delenv("COGWORKS_GATEWAY_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    resolve_model_client({"provider": "gateway", "name": "fast"})
    assert fake.last_init["api_key"] == "sk-no-key-required"


# --- gateway degradation ----------------------------------------------------


def test_gateway_without_base_url_degrades(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COGWORKS_GATEWAY_BASE_URL", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)

    client = resolve_model_client({"provider": "gateway", "name": "fast"})
    assert isinstance(client, _UnavailableClient)
    result = client.generate(system_prompt="", user_input="ping")
    assert result.usage["degraded"] is True
    assert result.usage["reason"] == "gateway-base-url-missing"


def test_gateway_without_sdk_degrades(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COGWORKS_GATEWAY_BASE_URL", "http://proxy:4000")
    # Force `import openai` to fail even if the SDK happens to be installed.
    monkeypatch.setitem(sys.modules, "openai", None)

    client = resolve_model_client({"provider": "gateway", "name": "fast"})
    assert isinstance(client, _UnavailableClient)
    assert client.generate(system_prompt="", user_input="p").usage["reason"] == "openai-sdk-missing"


def test_unknown_provider_still_degrades_to_mock() -> None:
    client = resolve_model_client({"provider": "acme", "name": "x"})
    assert isinstance(client, _MockClient)
    assert not isinstance(client, _UnavailableClient)
