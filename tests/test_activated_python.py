"""pipeline._activated_python: which interpreter the user activated, if any.

The function is the one place that turns VIRTUAL_ENV into an interpreter.
These tests build the folders VIRTUAL_ENV names and compare the answer with
the path the test itself created; none of them runs an interpreter.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from pathlib import Path

import pytest

from veny import pipeline

IGNORED = "VIRTUAL_ENV names %s, which has no Python interpreter in it. Ignoring it."


def _an_interpreter_file(environment: Path) -> Path:
    """Put a file where an environment keeps its interpreter, and return it."""
    python = environment / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("")
    return python


def test_names_the_interpreter_inside_the_activated_environment(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An activated environment answers with its own bin/python, and says nothing.

    Behaviour under test: the ordinary case, VIRTUAL_ENV naming a real
    environment.

    Concrete bug this catches: answering None for a usable environment, which
    would send every run from inside an activated environment to veny's own
    cache; or answering with some other path under the folder, which
    subprocess could not run.

    Expected value obtained by construction: the test created the file at
    <environment>/bin/python, where a virtual environment keeps it.
    """
    python = _an_interpreter_file(tmp_path / "activated")
    monkeypatch.setenv("VIRTUAL_ENV", os.fspath(tmp_path / "activated"))

    with caplog.at_level(logging.WARNING):
        answer = pipeline._activated_python()

    assert answer == python
    assert caplog.records == []


def test_is_none_and_silent_when_nothing_is_activated(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """With VIRTUAL_ENV unset there is no activated interpreter and no warning.

    Behaviour under test: the commonest run of all, by a user who never
    activates anything.

    Concrete bug this catches: warning whenever the answer is None. Every run
    outside a virtual environment would then print a warning about a variable
    the user never set.

    Expected value: None, by the function's contract; an empty log, because
    there is nothing wrong to report.
    """
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)

    with caplog.at_level(logging.WARNING):
        answer = pipeline._activated_python()

    assert answer is None
    assert caplog.records == []


def _a_missing_folder(root: Path) -> Path:
    """A path nothing exists at."""
    return root / "gone"


def _a_folder_without_an_interpreter(root: Path) -> Path:
    """A folder that exists and holds no bin/python."""
    folder = root / "empty"
    folder.mkdir()
    return folder


def _a_file_not_a_folder(root: Path) -> Path:
    """A plain file where a folder was expected."""
    file = root / "a-file"
    file.write_text("")
    return file


def _a_dangling_interpreter_link(root: Path) -> Path:
    """An environment whose bin/python links to a base interpreter that is gone."""
    folder = root / "orphaned"
    (folder / "bin").mkdir(parents=True)
    (folder / "bin" / "python").symlink_to(root / "uninstalled-python")
    return folder


@pytest.mark.parametrize(
    "build",
    [
        _a_missing_folder,
        _a_folder_without_an_interpreter,
        _a_file_not_a_folder,
        _a_dangling_interpreter_link,
    ],
)
def test_a_virtual_env_with_no_interpreter_is_not_an_activated_environment(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    build: Callable[[Path], Path],
) -> None:
    """A VIRTUAL_ENV that names no interpreter reads as None, with one warning.

    Behaviour under test: the owner's decision B, for the four ways the
    variable can name nothing usable -- the folder was deleted, the folder is
    not an environment, the path is a file, or the base Python the
    environment linked to was uninstalled.

    Concrete bug this catches: returning the path anyway. The run would hand
    subprocess an interpreter that is not there and end in a traceback
    (FileNotFoundError from emmykit's ensure_dir for the first shape, as
    0.2.5 does; from subprocess for the others). A second bug this catches:
    returning None without saying why, so the user never learns that the
    environment they think they are in was ignored.

    Expected values: None, and the warning's wording from the design, Part 1.
    """
    declared = build(tmp_path)
    monkeypatch.setenv("VIRTUAL_ENV", os.fspath(declared))

    with caplog.at_level(logging.WARNING):
        answer = pipeline._activated_python()

    assert answer is None
    assert [record.getMessage() for record in caplog.records] == [IGNORED % declared]
    assert caplog.records[0].levelno == logging.WARNING


def test_keeps_the_environments_own_link_to_its_interpreter(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The answer is the environment's bin/python itself, not what it links to.

    Behaviour under test: a real virtual environment's bin/python is a
    symlink to the base interpreter.

    Concrete bug this catches: resolving the link. Python finds an
    environment's packages from the path it was started by, so launching the
    resolved base interpreter runs the script outside the environment, and
    it dies on the first package only the environment has.

    Expected value obtained by construction: the link the test created.
    """
    base = tmp_path / "base" / "python3"
    base.parent.mkdir()
    base.write_text("")
    link = tmp_path / "activated" / "bin" / "python"
    link.parent.mkdir(parents=True)
    link.symlink_to(base)
    monkeypatch.setenv("VIRTUAL_ENV", os.fspath(tmp_path / "activated"))

    assert pipeline._activated_python() == link
