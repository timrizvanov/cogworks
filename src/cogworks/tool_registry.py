"""tool_registry.py — the plug-and-play registry for components.

Components (tools *and* agents are both "callables with a contract") are
registered by id. The engine resolves stage bindings against this registry, so
adding a new capability is literally: write a component + register its id.

    registry = ToolRegistry()

    @registry.tool("search.web")
    def web_search(state, config): ...

    registry.get("search.web")  # -> callable

Registration, lookup, and discovery of components from manifests are all
supported here.
"""

from __future__ import annotations

import importlib
import importlib.util
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


class Component(Protocol):
    """A runnable component: takes a state dict + config, returns a state patch."""

    def __call__(self, state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
        ...


@dataclass
class ToolRegistry:
    """Holds component callables keyed by a stable string id."""

    _components: dict[str, Component] = field(default_factory=dict)
    _metadata: dict[str, dict[str, Any]] = field(default_factory=dict)

    def register(
        self,
        component_id: str,
        fn: Component,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Register a component under an id. Re-registering overrides (hot-swap)."""
        meta = metadata or {}
        self._metadata[component_id] = meta
        self._components[component_id] = self._bind_component(component_id, fn, meta)

    def tool(self, component_id: str, **metadata: Any) -> Callable[[Component], Component]:
        """Decorator form of `register`."""

        def _wrap(fn: Component) -> Component:
            self.register(component_id, fn, metadata=metadata)
            return fn

        return _wrap

    def get(self, component_id: str) -> Component:
        if component_id not in self._components:
            raise KeyError(
                f"Component '{component_id}' is not registered. "
                f"Known: {sorted(self._components)}"
            )
        return self._components[component_id]

    def has(self, component_id: str) -> bool:
        return component_id in self._components

    def ids(self) -> list[str]:
        return sorted(self._components)

    def metadata(self, component_id: str) -> dict[str, Any]:
        """Return manifest/registration metadata for a component id."""
        return dict(self._metadata.get(component_id, {}))

    def _build_factory_component(self, fn: Callable, factory_args: Any) -> Component:
        """Create a registry-aware component from declarative factory arguments."""
        if not isinstance(factory_args, dict):
            raise TypeError("factory must be an object")
        component = fn(self, **factory_args)
        if not callable(component):
            raise TypeError("factory entrypoint did not return a callable")
        return component

    @staticmethod
    def _bind_component(
        component_id: str,
        fn: Component,
        manifest: dict[str, Any],
    ) -> Component:
        """Wrap a component with manifest context + structured trace capture."""

        def _clean_state(state: dict[str, Any]) -> dict[str, Any]:
            return {k: v for k, v in state.items() if k != "_trace"}

        def _token_summary(patch: dict[str, Any]) -> dict[str, Any]:
            usage = patch.get("usage")
            if not isinstance(usage, dict):
                return {}
            return {
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "total_tokens": usage.get("total_tokens"),
            }

        def _merge_trace(
            state: dict[str, Any],
            patch: dict[str, Any] | None,
            event: dict[str, Any],
        ) -> dict[str, Any]:
            merged = dict(patch or {})
            existing_trace = list(state.get("_trace", []))
            component_trace = merged.get("_trace", [])
            if not isinstance(component_trace, list):
                component_trace = []
            merged["_trace"] = existing_trace + component_trace + [event]
            return merged

        def _wrapped(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
            started = time.perf_counter()
            merged = dict(config)
            component_ctx = dict(merged.get("_component", {}))
            component_ctx.setdefault("manifest", manifest)
            merged["_component"] = component_ctx
            node_id = merged.get("_trace_node") or component_id
            node_kind = merged.get("_trace_kind")
            config_view = {
                k: v
                for k, v in merged.items()
                if not k.startswith("_trace") and k != "_component"
            }

            try:
                patch = fn(state, merged) or {}
                latency_ms = round((time.perf_counter() - started) * 1000.0, 3)
                event = {
                    "node": node_id,
                    "component": component_id,
                    "kind": node_kind,
                    "inputs": {"state": _clean_state(state), "config": config_view},
                    "outputs": {k: v for k, v in patch.items() if k != "_trace"},
                    "tokens": _token_summary(patch),
                    "latency_ms": latency_ms,
                    "failure": None,
                }
                return _merge_trace(state, patch, event)
            except Exception as exc:  # noqa: BLE001  # pragma: no cover - defensive
                latency_ms = round((time.perf_counter() - started) * 1000.0, 3)
                event = {
                    "node": node_id,
                    "component": component_id,
                    "kind": node_kind,
                    "inputs": {"state": _clean_state(state), "config": config_view},
                    "outputs": {},
                    "tokens": {},
                    "latency_ms": latency_ms,
                    "failure": {
                        "type": exc.__class__.__name__,
                        "message": str(exc),
                    },
                }
                return _merge_trace(
                    state,
                    {"_error": {"type": exc.__class__.__name__, "message": str(exc)}},
                    event,
                )

        return _wrapped

    @staticmethod
    def _import_entrypoint(entrypoint: str, base_dir: Path | None = None) -> Component:
        """Resolve an entrypoint string into a callable.

        Two forms are supported so apps don't have to be installed packages:
          - dotted module:  "pkg.module:function"
          - file path:      "relative/or/abs/graph.py:function"
                            (relative paths resolve against `base_dir`)
        """
        if ":" not in entrypoint:
            raise ValueError(
                f"Invalid entrypoint {entrypoint!r}; expected 'target:function'."
            )
        target, _, attr = entrypoint.rpartition(":")

        if target.endswith(".py") or "/" in target or "\\" in target:
            path = Path(target)
            if not path.is_absolute() and base_dir is not None:
                path = (base_dir / path).resolve()
            if not path.exists():
                raise ImportError(f"Entrypoint file not found: {path}")
            spec = importlib.util.spec_from_file_location(path.stem, path)
            if spec is None or spec.loader is None:
                raise ImportError(f"Cannot load module from {path}")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        else:
            module = importlib.import_module(target)

        try:
            fn = getattr(module, attr)
        except AttributeError as exc:
            raise ImportError(
                f"Entrypoint {entrypoint!r}: '{attr}' not found in target."
            ) from exc
        if not callable(fn):
            raise TypeError(f"Entrypoint {entrypoint!r} is not callable.")
        return fn

    def load_from_manifests(
        self,
        manifests: dict[str, dict[str, Any]],
        *,
        base_dir: Path | None = None,
        skip_existing: bool = True,
        strict: bool = False,
    ) -> list[str]:
        """Register components declared in agents/*.yaml or tools/*.yaml.

        Each manifest's `entrypoint` is imported and registered under the
        manifest's id. A `factory` mapping invokes the entrypoint with this
        registry and the mapping's keyword arguments before registration.
        Manifests without an entrypoint only contribute metadata (the id is
        expected to be registered by code, e.g. in graph.py).

        Args:
            manifests: id -> manifest dict.
            base_dir: base for resolving file-path entrypoints.
            skip_existing: if True, code registrations win over manifests.
            strict: if True, a failed import raises; otherwise it is collected
                and returned so callers can decide (assembly stays resilient).

        Returns:
            List of human-readable load errors (empty when all resolved).
        """
        errors: list[str] = []
        for component_id, manifest in manifests.items():
            self._metadata.setdefault(component_id, manifest)
            if skip_existing and component_id in self._components:
                continue
            entrypoint = manifest.get("entrypoint")
            if not entrypoint:
                continue
            try:
                fn = self._import_entrypoint(entrypoint, base_dir=base_dir)
                factory_args = manifest.get("factory")
                if factory_args is not None:
                    fn = self._build_factory_component(fn, factory_args)
            except (ImportError, ValueError, TypeError) as exc:
                if strict:
                    raise
                errors.append(f"{component_id}: {exc}")
                continue
            self.register(component_id, fn, metadata=manifest)
        return errors
