"""loader.py — read and merge the manifests that describe a pattern.

The loader is the *only* component that touches the filesystem. It turns a set
of declarative files into plain Python dicts that the rest of the runtime
consumes. This keeps the engine and executors free of I/O concerns.

Manifest layers (lowest to highest precedence):

    pattern.yaml   -> the reusable skeleton (stages, routing shape, edges)
    workflow.yaml  -> the stage graph for that pattern
    app.yaml       -> the concrete app that *fills in* the pattern's slots
    agents/*.yaml  -> agent component definitions
    orchestration/*.yaml -> control-flow component definitions
    tools/*.yaml   -> tool component definitions
    runtimes/*.yaml-> runtime binding (e.g. langgraph)
    schemas/*.json -> input/output JSON Schemas (contracts)

Parsing, layered merge, and contract validation are all performed here.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

YAML_SUFFIXES = (".yaml", ".yml")

try:
    import yaml
except ImportError as exc:  # pragma: no cover - guidance for setup
    raise ImportError(
        "PyYAML is required for the loader. Install with `pip install pyyaml`."
    ) from exc


@dataclass
class LoadedPattern:
    """Everything needed to assemble a pattern, as plain data."""

    pattern: dict[str, Any] = field(default_factory=dict)
    workflow: dict[str, Any] = field(default_factory=dict)
    app: dict[str, Any] = field(default_factory=dict)
    agents: dict[str, dict[str, Any]] = field(default_factory=dict)
    orchestration: dict[str, dict[str, Any]] = field(default_factory=dict)
    tools: dict[str, dict[str, Any]] = field(default_factory=dict)
    runtimes: dict[str, dict[str, Any]] = field(default_factory=dict)
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _read_dir(path: Path, suffix: str) -> dict[str, dict[str, Any]]:
    """Read every *.suffix file in a folder, keyed by its declared `id` or filename."""
    out: dict[str, dict[str, Any]] = {}
    if not path.is_dir():
        return out
    for f in sorted(path.glob(f"*{suffix}")):
        data = _read_yaml(f) if suffix in YAML_SUFFIXES else _read_json(f)
        key = data.get("id") or f.stem
        out[key] = data
    return out


def get_app_pattern_name(app_dir: str | Path) -> str:
    """Return the non-empty pattern id declared by an app manifest."""
    app_manifest = _read_yaml(Path(app_dir) / "app.yaml")
    pattern = app_manifest.get("pattern")
    if not isinstance(pattern, str) or not pattern.strip():
        raise ValueError("app.yaml must define a non-empty 'pattern' string")
    return pattern.strip()


def load_app(app_dir: str | Path, pattern_dir: str | Path) -> LoadedPattern:
    """Load an app manifest folder plus its referenced pattern folder.

    Args:
        app_dir: e.g. apps/app-template
        pattern_dir: e.g. patterns/skeleton-pattern

    Returns:
        LoadedPattern with all layers parsed into dicts.
    """
    app_dir = Path(app_dir)
    pattern_dir = Path(pattern_dir)

    return LoadedPattern(
        pattern=_read_yaml(pattern_dir / "pattern.yaml"),
        workflow=_read_yaml(pattern_dir / "workflow.yaml"),
        app=_read_yaml(app_dir / "app.yaml"),
        agents=_read_dir(app_dir / "agents", YAML_SUFFIXES[0]),
        orchestration=_read_dir(app_dir / "orchestration", YAML_SUFFIXES[0]),
        tools=_read_dir(app_dir / "tools", YAML_SUFFIXES[0]),
        runtimes=_read_dir(app_dir / "runtimes", YAML_SUFFIXES[0]),
        input_schema=_read_json(app_dir / "schemas" / "input.schema.json"),
        output_schema=_read_json(app_dir / "schemas" / "output.schema.json"),
    )


def _validate_required_manifests(loaded: LoadedPattern, errors: list[str]) -> bool:
    if not loaded.pattern:
        errors.append("pattern.yaml is missing or empty")
    if not loaded.app:
        errors.append("app.yaml is missing or empty")
    return not errors


def _validate_contracts_version(loaded: LoadedPattern, errors: list[str]) -> None:
    from . import CONTRACTS_VERSION

    declared = loaded.pattern.get("contracts_version")
    if declared and declared != CONTRACTS_VERSION:
        errors.append(
            f"contracts_version mismatch: pattern declares {declared!r}, "
            f"runtime supports {CONTRACTS_VERSION!r}"
        )


def _validate_required_slots(loaded: LoadedPattern, errors: list[str]) -> None:
    fills: dict[str, Any] = loaded.app.get("fills", {})
    for slot in loaded.pattern.get("slots", []):
        slot_id = slot.get("id")
        if slot.get("required") and slot_id not in fills:
            errors.append(f"required slot {slot_id!r} is not filled in app.yaml")


def _validate_fill_targets(loaded: LoadedPattern, errors: list[str]) -> None:
    fills: dict[str, Any] = loaded.app.get("fills", {})
    known_components = set(loaded.agents) | set(loaded.orchestration) | set(loaded.tools)
    for slot_id, component_id in fills.items():
        if component_id in known_components:
            continue
        if isinstance(component_id, str) and component_id.startswith("pattern."):
            continue
        errors.append(
            f"slot {slot_id!r} is filled with {component_id!r}, "
            "which is not a defined agent/orchestration/tool or a pattern.* default"
        )


def _validate_schemas(loaded: LoadedPattern, errors: list[str]) -> None:
    for name, schema in (("input", loaded.input_schema), ("output", loaded.output_schema)):
        if schema and not isinstance(schema, dict):
            errors.append(f"{name} schema is not a JSON object")


def validate(loaded: LoadedPattern) -> list[str]:
    """Return a list of human-readable validation errors (empty == valid).

    Checks (framework-agnostic — these never mention a runtime):
      - required manifests are present,
      - pattern.contracts_version matches the runtime CONTRACTS_VERSION,
      - every required pattern slot is filled by app.yaml,
    - every app slot fill points at a defined agent/orchestration/tool component,
      - input/output schemas look like JSON Schema objects.
    """
    errors: list[str] = []

    if not _validate_required_manifests(loaded, errors):
        # Nothing else can be checked reliably without these two.
        return errors

    _validate_contracts_version(loaded, errors)
    _validate_required_slots(loaded, errors)
    _validate_fill_targets(loaded, errors)
    _validate_schemas(loaded, errors)

    return errors
