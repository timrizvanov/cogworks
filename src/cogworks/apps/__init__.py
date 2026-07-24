"""Access bundled Cogworks application resources."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from cogworks._resources import materialize_directory


@contextmanager
def get_app_dir(name: str) -> Iterator[Path]:
    """Yield a filesystem directory for a bundled application.

    The returned path is valid only for the duration of the context.
    """

    with materialize_directory("cogworks.apps", name, kind="application") as app_dir:
        yield app_dir


@contextmanager
def get_app_template_dir() -> Iterator[Path]:
    """Yield the bundled starter application directory."""

    with get_app_dir("app-template") as app_dir:
        yield app_dir


__all__ = ["get_app_dir", "get_app_template_dir"]
