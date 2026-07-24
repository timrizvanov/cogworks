"""Access bundled Cogworks pattern resources."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from cogworks._resources import materialize_directory


@contextmanager
def get_pattern_dir(name: str) -> Iterator[Path]:
    """Yield a filesystem directory for a bundled pattern.

    The returned path is valid only for the duration of the context.
    """

    with materialize_directory("cogworks.patterns", name, kind="pattern") as pattern_dir:
        yield pattern_dir


__all__ = ["get_pattern_dir"]
