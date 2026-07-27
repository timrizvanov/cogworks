"""Tests for bundled-resource access APIs."""

from __future__ import annotations

from pathlib import Path

import pytest

from cogworks._resources import materialize_directory, validate_resource_name
from cogworks.apps import get_app_dir, get_app_template_dir
from cogworks.patterns import get_pattern_dir

BUNDLED_PATTERNS = [
    "best-of-n-pattern",
    "react-agent-pattern",
    "retry-with-critique-pattern",
    "self-consistency-pattern",
    "skeleton-pattern",
]


# --- validate_resource_name -------------------------------------------------

@pytest.mark.parametrize("name", ["skeleton-pattern", "app-template", "a"])
def test_valid_names_pass(name):
    assert validate_resource_name(name, kind="pattern") == name


def test_non_string_name_raises_type_error():
    with pytest.raises(TypeError):
        validate_resource_name(123, kind="pattern")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "name",
    [
        "",
        ".",
        "..",
        "a/b",
        "a\\b",
        "/abs",
        "C:\\abs",
        "../escape",
        "nested/../escape",
    ],
)
def test_invalid_names_raise_value_error(name):
    with pytest.raises(ValueError):
        validate_resource_name(name, kind="pattern")


# --- get_pattern_dir --------------------------------------------------------

@pytest.mark.parametrize("name", BUNDLED_PATTERNS)
def test_get_pattern_dir_yields_existing_dir(name):
    with get_pattern_dir(name) as pattern_dir:
        assert pattern_dir.is_dir()
        assert (pattern_dir / "pattern.yaml").is_file()
        assert (pattern_dir / "workflow.yaml").is_file()


def test_get_pattern_dir_missing_raises_file_not_found():
    with pytest.raises(FileNotFoundError), get_pattern_dir("does-not-exist"):
        pass


def test_get_pattern_dir_rejects_traversal():
    with pytest.raises(ValueError), get_pattern_dir("../secrets"):
        pass


# --- get_app_dir / get_app_template_dir -------------------------------------

def test_get_app_template_dir_has_expected_files():
    with get_app_template_dir() as app_dir:
        assert app_dir.is_dir()
        assert (app_dir / "app.yaml").is_file()
        assert (app_dir / "graph.py").is_file()
        assert (app_dir / "schemas" / "input.schema.json").is_file()
        assert (app_dir / "schemas" / "output.schema.json").is_file()


def test_get_app_dir_missing_raises_file_not_found():
    with pytest.raises(FileNotFoundError), get_app_dir("no-such-app"):
        pass


# --- materialization semantics ----------------------------------------------

def test_materialized_path_is_valid_within_context():
    with materialize_directory("cogworks.patterns", "skeleton-pattern", kind="pattern") as path:
        assert isinstance(path, Path)
        assert path.is_dir()


def test_non_filesystem_copy_produces_temp_dir(tmp_path, monkeypatch):
    """Simulate a non-filesystem resource so the copy branch is exercised."""
    import cogworks._resources as resources

    # Build a fake source directory on disk, then wrap it in a Traversable that
    # is NOT a pathlib.Path, forcing materialize_directory into the copy branch.
    source = tmp_path / "fake-pattern"
    (source / "sub").mkdir(parents=True)
    (source / "pattern.yaml").write_text("id: fake\n", encoding="utf-8")
    (source / "sub" / "workflow.yaml").write_text("stages: []\n", encoding="utf-8")

    class FakeTraversable:
        def __init__(self, real: Path):
            self._real = real

        def joinpath(self, name):
            return FakeTraversable(self._real / name)

        def is_dir(self):
            return self._real.is_dir()

        def is_file(self):
            return self._real.is_file()

        def iterdir(self):
            for child in self._real.iterdir():
                yield FakeTraversable(child)

        def open(self, mode="r", *args, **kwargs):
            return self._real.open(mode, *args, **kwargs)

        @property
        def name(self):
            return self._real.name

    def fake_files(_package):
        return FakeTraversable(tmp_path)

    monkeypatch.setattr(resources, "files", fake_files)

    with resources.materialize_directory("pkg", "fake-pattern", kind="pattern") as path:
        assert isinstance(path, Path)
        # A temp copy, not the original source tree.
        assert path != source
        assert (path / "pattern.yaml").read_text(encoding="utf-8") == "id: fake\n"
        assert (path / "sub" / "workflow.yaml").is_file()
        materialized = path

    # Temp dir is cleaned up once the context exits.
    assert not materialized.exists()
