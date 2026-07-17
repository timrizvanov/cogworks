"""tool_registry.py — the plug-and-play registry for components.

Components (tools *and* agents are both "callables with a contract") are
registered by id. The engine resolves stage bindings against this registry, so
adding a new capability is literally: write a component + register its id.

    registry = ToolRegistry()

    @registry.tool("search.web")
    def web_search(state, config): ...

    registry.get("search.web")  # -> callable

STUB: registration + lookup are real; discovery from manifests is a TODO.
"""

from __future__ import annotations

import importlib
import importlib.util
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Protocol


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
        self._components[component_id] = fn
        self._metadata[component_id] = metadata or {}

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
        manifest's id. Manifests without an entrypoint only contribute metadata
        (the id is expected to be registered by code, e.g. in graph.py).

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
            except (ImportError, ValueError, TypeError) as exc:
                if strict:
                    raise
                errors.append(f"{component_id}: {exc}")
                continue
            self.register(component_id, fn, metadata=manifest)
        return errors
