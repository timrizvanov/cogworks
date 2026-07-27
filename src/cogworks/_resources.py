"""Helpers for safely accessing bundled directory resources."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from importlib.resources import files

try:  # Python 3.11+: the canonical location.
    from importlib.resources.abc import Traversable
except ModuleNotFoundError:  # Python 3.10: only available under importlib.abc.
    from importlib.abc import Traversable
from pathlib import Path, PureWindowsPath
from shutil import copyfileobj
from tempfile import TemporaryDirectory


def validate_resource_name(name: str, *, kind: str) -> str:
    """Validate a single bundled-resource directory name."""
    if not isinstance(name, str):
        raise TypeError(f"{kind} name must be a string")
    if (
        not name
        or name in {".", ".."}
        or "/" in name
        or "\\" in name
        or Path(name).is_absolute()
        or PureWindowsPath(name).is_absolute()
    ):
        raise ValueError(f"invalid bundled {kind} name: {name!r}")
    return name


def _copy_directory(source: Traversable, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    for child in source.iterdir():
        target = destination / child.name
        if child.is_dir():
            _copy_directory(child, target)
        elif child.is_file():
            with child.open("rb") as source_file, target.open("wb") as target_file:
                copyfileobj(source_file, target_file)


@contextmanager
def materialize_directory(
    package: str, name: str, *, kind: str
) -> Iterator[Path]:
    """Yield a concrete path for a bundled directory for the context lifetime."""
    name = validate_resource_name(name, kind=kind)
    resource = files(package).joinpath(name)
    if not resource.is_dir():
        raise FileNotFoundError(f"bundled {kind} does not exist: {name!r}")

    if isinstance(resource, Path):
        yield resource
        return

    with TemporaryDirectory(prefix=f"cogworks-{kind}-") as temporary_dir:
        destination = Path(temporary_dir) / name
        _copy_directory(resource, destination)
        yield destination
