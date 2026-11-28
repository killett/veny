"""Which PYTHONPATH folders veny treats as holding the user's own modules."""

import os
import sys
from pathlib import Path

import pytest

from veny.analysis import custom_modules

from .test_state_values import a_settings as _a_settings


def _roots(cwd: Path, pythonpath: str | None, **settings: object) -> list[Path]:
    """Call pythonpath_roots with a Settings rooted at cwd and one variable.

    Args:
        cwd: The directory the run was started from.
        pythonpath: PYTHONPATH's value, or None to leave it unset.
        **settings: Settings fields to override.

    Returns:
        What pythonpath_roots returned.
    """
    environ = {} if pythonpath is None else {"PYTHONPATH": pythonpath}
    return custom_modules.pythonpath_roots(
        _a_settings(cwd=cwd, stay_out_list=(), **settings), environ
    )


@pytest.mark.parametrize("pythonpath", [None, ""], ids=["unset", "empty"])
def test_no_pythonpath_means_no_folders(tmp_path: Path, pythonpath: str | None) -> None:
    """An unset or empty PYTHONPATH adds nothing, exactly as it adds nothing for Python.

    Concrete bug this catches: `"".split(os.pathsep)` is `[""]`, and an empty
    entry means the launch directory. Without the early return, every run
    with no PYTHONPATH would treat the launch directory as a folder of the
    user's modules -- the leak the design removes from the import check,
    reintroduced through the scanner.
    """
    assert _roots(tmp_path, pythonpath) == []


def test_folders_come_back_in_order_and_once_each(tmp_path: Path) -> None:
    """Existing folders are returned in PYTHONPATH order, without repeats.

    Concrete bugs this catches: returning a set loses the order Python
    searches in; keeping a repeated entry scans the same folder twice;
    keeping a missing folder or a plain file hands the scanner a root that
    cannot hold a module.
    """
    first = tmp_path / "first"
    second = tmp_path / "second"
    third = tmp_path / "third"
    for folder in (first, second, third):
        folder.mkdir()
    (tmp_path / "a_file").write_text("")
    value = os.pathsep.join(
        os.fspath(entry)
        for entry in (
            second,
            third,
            first,
            tmp_path / "missing",
            second,
            tmp_path / "a_file",
        )
    )

    # Three folders in an order that is neither alphabetical nor its reverse:
    # with two, a set would come back in this order half the time.
    assert _roots(tmp_path / "elsewhere", value) == [second, third, first]


def test_a_relative_entry_is_resolved_against_the_runs_directory(
    tmp_path: Path,
) -> None:
    """A relative entry means a folder under the run's cwd, not the process's.

    Concrete bug this catches: `Path(entry).resolve()` resolves against the
    process's working directory. cli.main fixes the run's directory once, in
    Settings.cwd, and every stage must agree on it. The suite's autouse
    fixture gives the process a different working directory from tmp_path, so
    the two answers differ here.
    """
    run_dir = tmp_path / "run"
    (run_dir / "src").mkdir(parents=True)

    assert _roots(run_dir, "src") == [run_dir / "src"]
    assert not (Path.cwd() / "src").exists()


def test_an_empty_entry_means_the_runs_directory(tmp_path: Path) -> None:
    """A leading separator adds the launch directory, as it does for Python.

    Expected value measured with CPython 3.13: `PYTHONPATH=:/x python -c
    "import sys; print(sys.path)"` lists the current directory before /x.

    Concrete bug this catches: dropping empty entries. A user whose shell
    builds PYTHONPATH as `$PYTHONPATH:/x` from an unset variable can import
    modules from the launch directory; veny must recognise them as theirs.
    """
    other = tmp_path / "other"
    other.mkdir()
    run_dir = tmp_path / "run"
    run_dir.mkdir()

    assert _roots(run_dir, os.pathsep + os.fspath(other)) == [run_dir, other]


def test_a_folder_of_installed_packages_is_left_to_the_import_check(
    tmp_path: Path,
) -> None:
    """A PYTHONPATH entry that looks like site-packages, or is stayed out of, is not a root.

    Concrete bug this catches: scanning such a folder as the user's source.
    A cluster module system that puts numpy's site-packages on PYTHONPATH
    would have veny parse numpy's files and chase their imports, when the
    import check already answers "numpy is available" in one step.
    """
    site_packages = tmp_path / "env" / "lib" / "python3.12" / "site-packages"
    kept_out = tmp_path / "keepout" / "modules"
    mine = tmp_path / "mine"
    for folder in (site_packages, kept_out, mine):
        folder.mkdir(parents=True)
    value = os.pathsep.join(os.fspath(f) for f in (site_packages, kept_out, mine))

    roots = custom_modules.pythonpath_roots(
        _a_settings(cwd=tmp_path, stay_out_list=("keepout",)), {"PYTHONPATH": value}
    )

    assert roots == [mine]


def test_only_folders_under_the_run_directory_when_told_not_to_look_above(
    tmp_path: Path,
) -> None:
    """search_above_this_dir=False keeps only folders inside the run's directory.

    Concrete bug this catches: ignoring the setting, which the walk this
    function replaced honoured for every sys.path entry.
    """
    run_dir = tmp_path / "run"
    inside = run_dir / "inside"
    outside = tmp_path / "outside"
    inside.mkdir(parents=True)
    outside.mkdir()
    value = os.pathsep.join([os.fspath(outside), os.fspath(inside)])

    assert _roots(run_dir, value, search_above_this_dir=False) == [inside]
    assert _roots(run_dir, value, search_above_this_dir=True) == [outside, inside]


def test_venys_own_sys_path_is_not_consulted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A folder on veny's sys.path, but not on PYTHONPATH, is not a root.

    Concrete bug this catches: reading sys.path, as the walk this function
    replaced did. veny's own sys.path holds its launcher's folder (or the
    launch directory under `python -m veny`), neither of which the script
    will have on its path, so a module found there is not importable by it.
    """
    on_sys_path = tmp_path / "on_sys_path"
    on_sys_path.mkdir()
    (on_sys_path / "stray.py").write_text("")
    monkeypatch.setattr(sys, "path", [os.fspath(on_sys_path), *sys.path])

    assert _roots(tmp_path, None) == []


def test_an_entry_that_cannot_be_resolved_is_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A PYTHONPATH entry that is a symlink loop is left out, and the rest still count.

    Behaviour under test: what pythonpath_roots does when resolving an entry
    raises.

    Concrete bug this catches: letting the error out. Before Python 3.13,
    Path.resolve() raises RuntimeError on a symlink loop. Nothing above this
    function catches it, so one bad entry in a shell profile would end every
    veny run with a traceback, where Python itself just ignores the entry.

    The error is injected because this interpreter may be 3.13 or later,
    where a real loop no longer raises.
    """
    good = tmp_path / "good"
    good.mkdir()
    real_resolve = Path.resolve

    def resolve(self: Path, *args: object, **kwargs: object) -> Path:
        if self.name == "loop":
            raise RuntimeError(f"Symlink loop from {self}")
        return real_resolve(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "resolve", resolve)
    value = os.pathsep.join([os.fspath(tmp_path / "loop"), os.fspath(good)])

    assert _roots(tmp_path, value) == [good]
