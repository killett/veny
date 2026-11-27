"""The scanner's treatment of relative imports.

A relative import names code in the importing file's own package, never a
distribution. These tests pin where it is looked for, what is recorded for
it, and that the scan follows it. The checks against a real interpreter are
in tests/test_local_module_rules.py; the measurements behind both are in
docs/superpowers/specs/2026-11-26-relative-imports-design.md.
"""

import importlib.machinery
import os
from pathlib import Path

import pytest

from veny.analysis.imports import _relative_target

EXT_SUFFIX = importlib.machinery.EXTENSION_SUFFIXES[0]


def _tree(root: Path, *relative: str) -> None:
    """Create empty files under root, with the folders they need."""
    for name in relative:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")


def test_a_relative_import_is_looked_for_in_the_importing_files_own_folder(
    tmp_path: Path,
) -> None:
    """`from .zzx import y` reads zzx.py beside the file that says it.

    Behaviour under test: _relative_target for one dot and a plain module.

    Concrete bug this catches: treating a package's __init__.py differently
    from its other modules, or looking one folder up, where the package
    itself sits. For pkg/mod.py and for pkg/__init__.py alike the package is
    pkg, so the answer is pkg/zzx.py. A zzx.py one folder up is there to be
    wrongly found.
    """
    _tree(tmp_path, "pkg/__init__.py", "pkg/mod.py", "pkg/zzx.py", "zzx.py")
    expected = tmp_path / "pkg" / "zzx.py"

    assert _relative_target(tmp_path / "pkg" / "mod.py", 1, "zzx") == expected
    assert _relative_target(tmp_path / "pkg" / "__init__.py", 1, "zzx") == expected


@pytest.mark.parametrize(("level", "folder"), [(1, "a/b/c"), (2, "a/b"), (3, "a")])
def test_each_further_dot_climbs_one_folder(
    tmp_path: Path, level: int, folder: str
) -> None:
    """`from ..zzx import y` is looked for one folder up, `from ...zzx` two.

    Behaviour under test: how _relative_target turns the number of dots into
    a folder.

    Concrete bug this catches: ignoring the level, or an off-by-one in the
    climb. A zzx.py sits at every depth, so each wrong climb returns a
    different file and none returns None.
    """
    _tree(tmp_path, "a/zzx.py", "a/b/zzx.py", "a/b/c/zzx.py", "a/b/c/mod.py")

    found = _relative_target(tmp_path / "a" / "b" / "c" / "mod.py", level, "zzx")

    assert found == tmp_path / folder / "zzx.py"


def test_a_relative_import_of_a_package_gives_the_packages_folder(
    tmp_path: Path,
) -> None:
    """`from .zzsub import y` with zzsub/__init__.py gives the folder zzsub.

    Behaviour under test: _relative_target's answer for a regular package.

    Concrete bug this catches: answering with zzsub/__init__.py. The scan
    reads a package through its folder, so that the modules directly inside
    it are read too; handed the file, it would read __init__.py alone.
    """
    _tree(tmp_path, "pkg/mod.py", "pkg/zzsub/__init__.py")

    found = _relative_target(tmp_path / "pkg" / "mod.py", 1, "zzsub")

    assert found == tmp_path / "pkg" / "zzsub"


def test_a_package_wins_over_a_module_of_the_same_name(tmp_path: Path) -> None:
    """With zzx/__init__.py and zzx.py in one folder, the package is the target.

    Behaviour under test: the order of _relative_target's two lookups.

    Concrete bug this catches: trying the module first. Python imports the
    package, so veny would read a file the run never executes and miss the
    imports of the one it does.

    Expected value: taken from Python's own finder for that folder, not
    assumed. importlib.machinery.FileFinder is what the import system uses to
    choose between the two.
    """
    _tree(tmp_path, "pkg/mod.py", "pkg/zzx/__init__.py", "pkg/zzx.py")
    finder = importlib.machinery.FileFinder(
        os.fspath(tmp_path / "pkg"),
        (importlib.machinery.SourceFileLoader, importlib.machinery.SOURCE_SUFFIXES),
    )
    spec = finder.find_spec("zzx")
    assert spec is not None and spec.origin is not None
    pythons_choice = Path(spec.origin)
    assert pythons_choice == tmp_path / "pkg" / "zzx" / "__init__.py"

    found = _relative_target(tmp_path / "pkg" / "mod.py", 1, "zzx")

    assert found == pythons_choice.parent


@pytest.mark.parametrize(
    "files",
    [(f"pkg/zzx{EXT_SUFFIX}",), ("pkg/zzx.pyc",), ("pkg/zzx/helpers.py",), ()],
    ids=["extension-module", "bytecode-only", "folder-without-init", "absent"],
)
def test_a_relative_target_with_no_source_to_read_is_none(
    tmp_path: Path, files: tuple[str, ...]
) -> None:
    """A compiled module, a folder without __init__.py and a missing name give None.

    Behaviour under test: what _relative_target refuses to return.

    Concrete bug this catches: returning anything that shares the name. The
    scan would then try to parse an extension module, or report a folder
    with no __init__.py as an unreadable package. None means "the user's
    own, or simply absent; either way there is nothing to read and nothing
    to install", which is what a relative import always means.
    """
    _tree(tmp_path, "pkg/mod.py", *files)

    assert _relative_target(tmp_path / "pkg" / "mod.py", 1, "zzx") is None
