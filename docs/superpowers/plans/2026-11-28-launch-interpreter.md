# Which Python Runs the Script Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers-extended-cc:subagent-driven-development (recommended) or superpowers-extended-cc:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** veny launches the user's script under the interpreter it checked the script against, on the two paths where it builds no environment of its own.

**Architecture:** One private function in `pipeline.py`, `_activated_python()`, turns `VIRTUAL_ENV` into an interpreter, or into `None` with a warning when the variable names no interpreter. `pipeline.run` calls it once and uses the answer for the package check and for both no-build launches; with nothing activated, the first launch uses the target interpreter that `environment.venv_build_interpreter` already resolves. `sys.executable` disappears from every launch.

**Tech Stack:** Python 3.12+, pytest, emmykit (`ek.safe_is_dir`, `ek.safe_is_file`, `ek.find_python`), uv (real-run tests and the live check), pixi for every command.

**Spec:** `docs/superpowers/specs/2026-11-28-launch-interpreter-design.md` (approved 2026-11-28). Read it first: its "Measurements" table is what this plan has to make true.

## Global Constraints

- **Branch:** all work is on `launch-interpreter`. Never merge, push, bump the version or release; those are the owner's.
- **Scope:** only which interpreter launches the script. No change to how imports are scanned, classified, resolved, installed or cached.
- **Exact names and strings** (tests and the live check match them character for character):
  - the function: `_activated_python` in `src/veny/pipeline.py`, returning `Path | None`;
  - the warning: `VIRTUAL_ENV names %s, which has no Python interpreter in it. Ignoring it.` (one `logging.warning`, the folder as its one argument);
  - the test helpers: `_target_python` and `_an_activated_environment` in `tests/test_cli_entry_point.py`.
- **Run every command from the repository root, `/workspace`.** pixi sets `PYTHONPATH=src`, a relative path, so from any other folder veny cannot be imported.
- **Edit repository files only with the Edit and Write tools.** Never `git stash`, never `git checkout -- <path>`, never `git checkout <sha>` to look at another commit. To undo a mutation, edit the text back.
- **Red, then green.** Run each new or changed test and see it fail for the reason the step names before writing the code that makes it pass. Use the `test-design` skill when touching a test. Every test docstring keeps the three statements the existing tests carry: the behaviour under test, a concrete bug it catches, and where the expected value comes from.
- **Gates before every commit**, with these results unless a step says otherwise:
  - `pixi run pytest -q` ends with the count the task states;
  - `pixi run ruff check .` prints `All checks passed!`;
  - `pixi run ruff format --check .` reports nothing to reformat;
  - `pixi run mypy .` ends `Found 22 errors in 6 files` (the standing ceiling; this plan adds none);
  - `pixi run pre-commit run --all-files` fails on the `mypy` hook only.
- **Commits:** Conventional Commits, imperative mood, each ending with the trailer `Co-Authored-By: Claude <noreply@anthropic.com>`. A hook refuses a commit while any native task is `in_progress`; mark the task done, or keep it pending, before committing.
- **Counts in this plan were measured**, by building the whole change once in a scratch worktree on 2026-11-28. If a count you see differs, stop and find out why before going on.

**User decisions (already made):**

- 2026-11-28, decision A: "activated first". An activated environment's Python launches the script on both no-build paths.
- 2026-11-28, decision B: a `VIRTUAL_ENV` that names no interpreter is ignored, with a warning.
- 2026-08-23 (earlier ruling, still binding): `VIRTUAL_ENV` alone says whether the user is in an environment.

## File Map

| File | Change | Task |
|---|---|---|
| `tests/test_launch_interpreter.py` | new: four tests that run veny for real | 1, 4 |
| `tests/conftest.py` | the suite's fixture also removes `VIRTUAL_ENV` | 2 |
| `tests/test_activated_python.py` | new: unit tests of `_activated_python` | 3 |
| `src/veny/pipeline.py` | `_activated_python`; the two launches | 3, 4 |
| `src/veny/environment.py` | one paragraph in a docstring | 4 |
| `tests/test_cli_entry_point.py` | two helpers, six tests changed, four added | 4 |
| `scripts/launch_shapes.py` | new: the live check under a real tool install | 5 |
| `pyproject.toml` | one ruff per-file entry for that script | 5 |
| `README.md`, `PROGRESS.md`, the design doc | what the user sees; the records | 6 |

---

### Task 1: Real-run tests, as four expected failures

**Goal:** Four tests that run veny as a real subprocess pin which environment the script runs in, each marked a strict expected failure until Task 4 fixes the code.

**Files:**
- Create: `tests/test_launch_interpreter.py`

**Acceptance Criteria:**
- [ ] `pixi run pytest -q tests/test_launch_interpreter.py` ends `4 xfailed`.
- [ ] `pixi run pytest -q --runxfail tests/test_launch_interpreter.py` ends `4 failed`, each for the reason Step 2 lists.
- [ ] No file under `src/` changes.
- [ ] `pixi run pytest -q` ends `622 passed, 5 xfailed`.

**Verify:** `pixi run pytest -q tests/test_launch_interpreter.py` → `4 xfailed`

**Steps:**

- [ ] **Step 1: Write the tests**

Each test builds its own second interpreter with the standard library's `venv`, so nothing here needs the network. The expected value is always a folder the test created, never something veny reports.

Create `tests/test_launch_interpreter.py` with exactly this content:

```python
"""Which Python runs the script, tested by running veny for real.

Each test puts a second interpreter in front of veny, runs veny as a
subprocess on a script that prints the environment it is running in, and
compares that with the environment the test built. The expected value never
comes from veny: it is the folder the test created. Nothing here needs PyPI.
The second interpreters come from the standard library's venv module, and the
one package a script needs is a file the test drops into an environment.

The design is docs/superpowers/specs/2026-11-28-launch-interpreter-design.md.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "src"

# What the script under test prints: the environment it is really running in.
# realpath on both sides, because a temporary folder is reached through a
# symlink on macOS and the two spellings must agree.
WHERE_AM_I = "import os\nimport sys\n\nprint(os.path.realpath(sys.prefix))\n"


# Removed by Task 4 of docs/superpowers/plans/2026-11-28-launch-interpreter.md,
# which makes all four pass. strict, so that the task cannot forget to.
NOT_YET = pytest.mark.xfail(
    strict=True,
    reason="veny still launches its own interpreter on the two no-build paths",
)


def _an_environment(folder: Path) -> Path:
    """Build a virtual environment without pip and return its folder."""
    subprocess.run(
        [sys.executable, "-m", "venv", "--without-pip", os.fspath(folder)],
        check=True,
        timeout=120,
    )
    return folder


def _site_packages(environment: Path) -> Path:
    """Ask an environment's own interpreter where its packages live."""
    result = subprocess.run(
        [
            os.fspath(environment / "bin" / "python"),
            "-c",
            "import sysconfig; print(sysconfig.get_path('purelib'))",
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return Path(result.stdout.strip())


@pytest.fixture(scope="module")
def environments(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """Two environments that are neither veny's own nor each other.

    Returns:
        `target`, which a test puts first on PATH so that it is the python3
        veny classifies against, and `activated`, which a test names in
        VIRTUAL_ENV. Only `activated` holds the module `zzonlyhere`.
    """
    root = tmp_path_factory.mktemp("environments")
    target = _an_environment(root / "target")
    activated = _an_environment(root / "activated")
    (_site_packages(activated) / "zzonlyhere.py").write_text("X = 1\n")
    return target, activated


def _run_veny(
    tmp_path: Path, source: str, *, path_head: Path, virtual_env: Path | None
) -> tuple[subprocess.CompletedProcess[str], str]:
    """Run veny for real on a script holding `source`.

    Args:
        tmp_path: Where the script and veny's own cache folder go.
        source: The script's text.
        path_head: The folder put first on PATH, so its python3 is the one
            veny finds.
        virtual_env: What VIRTUAL_ENV names, or None to leave it unset.

    Returns:
        The finished process, and its whole output for assertion messages.
    """
    script = tmp_path / "proj" / "where.py"
    script.parent.mkdir()
    script.write_text(source)
    home = tmp_path / "home"
    home.mkdir()
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"PYTHONPATH", "PYTHONSAFEPATH", "VIRTUAL_ENV"}
    }
    env["PYTHONPATH"] = os.fspath(SRC)
    env["HOME"] = os.fspath(home)
    env["PATH"] = os.pathsep.join([os.fspath(path_head), env.get("PATH", "")])
    if virtual_env is not None:
        env["VIRTUAL_ENV"] = os.fspath(virtual_env)
    result = subprocess.run(
        [sys.executable, "-m", "veny", "--offline", os.fspath(script)],
        cwd=script.parent,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=180,
    )
    return result, result.stdout + result.stderr


@NOT_YET
def test_a_script_that_needs_nothing_runs_under_python3_from_path(
    tmp_path: Path, environments: tuple[Path, Path]
) -> None:
    """With nothing to install and nothing activated, python3 from PATH runs it.

    Behaviour under test: path 1 of the design, in the shape a tool install
    gives -- the python3 veny classifies against is not the interpreter veny
    itself runs on.

    Concrete bug this catches: launching sys.executable, as veny did through
    0.2.5. The script then runs in veny's own environment, on a Python the
    user did not choose, and dies whenever that Python's standard library
    lacks a module python3 has.

    Expected value obtained by construction: the test built `target` and put
    it first on PATH, so its folder is the only right answer.
    """
    target, _ = environments

    result, output = _run_veny(
        tmp_path, WHERE_AM_I, path_head=target / "bin", virtual_env=None
    )

    assert result.returncode == 0, output
    assert os.path.realpath(target) in result.stdout.splitlines(), output


@NOT_YET
def test_a_script_runs_in_the_activated_environment_that_has_its_package(
    tmp_path: Path, environments: tuple[Path, Path]
) -> None:
    """A package only the activated environment has is found, and used, there.

    Behaviour under test: path 2 of the design. The script imports a module
    that exists nowhere but in the activated environment, and python3 on
    PATH is a third interpreter, so veny's own, the target and the activated
    one are three different environments.

    Concrete bug this catches: checking the activated environment and then
    launching another interpreter. veny reports nothing wrong and the script
    dies with ModuleNotFoundError, which is what 0.2.5 does under a tool
    install for every script that needs a package.

    Expected value obtained by construction: `activated` is the only
    environment holding zzonlyhere, so the script can only have printed that
    folder if it ran there.
    """
    target, activated = environments

    result, output = _run_veny(
        tmp_path,
        "import zzonlyhere\n" + WHERE_AM_I,
        path_head=target / "bin",
        virtual_env=activated,
    )

    assert result.returncode == 0, output
    assert os.path.realpath(activated) in result.stdout.splitlines(), output


@NOT_YET
def test_an_activated_environment_runs_the_script_even_when_path_names_another(
    tmp_path: Path, environments: tuple[Path, Path]
) -> None:
    """VIRTUAL_ENV, not PATH, says which environment runs the script.

    Behaviour under test: "activated first", the owner's decision A. The
    script needs nothing installed, python3 on PATH is one environment, and
    VIRTUAL_ENV names another.

    Concrete bug this catches: giving path 1 its own rule ("launch the
    target") while path 2 launches the activated environment. The two paths
    then disagree about which Python an activated environment means, and a
    script moves between interpreters when it gains or loses an import.

    Expected value obtained by construction: the test names `activated` in
    VIRTUAL_ENV and puts `target` on PATH, so the two answers are different
    folders and only `activated` is right.
    """
    target, activated = environments

    result, output = _run_veny(
        tmp_path, WHERE_AM_I, path_head=target / "bin", virtual_env=activated
    )

    assert result.returncode == 0, output
    assert os.path.realpath(activated) in result.stdout.splitlines(), output


@NOT_YET
def test_a_virtual_env_that_is_gone_is_ignored_with_a_warning(
    tmp_path: Path, environments: tuple[Path, Path]
) -> None:
    """A VIRTUAL_ENV left pointing at a deleted folder does not decide anything.

    Behaviour under test: the owner's decision B. The variable names a folder
    that does not exist, so the run carries on as if it were unset.

    Concrete bug this catches: trusting the variable. veny would hand
    subprocess a python that is not there, and the run would end in a
    FileNotFoundError traceback where 0.2.5 ran the script.

    Expected values obtained by construction and from the design: `target` is
    first on PATH, and the warning's wording is the design's, Part 1.
    """
    target, _ = environments
    gone = tmp_path / "gone"

    result, output = _run_veny(
        tmp_path, WHERE_AM_I, path_head=target / "bin", virtual_env=gone
    )

    assert result.returncode == 0, output
    assert os.path.realpath(target) in result.stdout.splitlines(), output
    assert (
        f"VIRTUAL_ENV names {gone}, which has no Python interpreter in it. "
        "Ignoring it." in output
    )
```

- [ ] **Step 2: See all four fail for the right reason**

Run: `pixi run pytest -q --runxfail tests/test_launch_interpreter.py`

Expected: `4 failed`. Read each failure; the reasons must be these:

| Test | Fails on | Because today's veny |
|---|---|---|
| `test_a_script_that_needs_nothing_runs_under_python3_from_path` | the `os.path.realpath(target) in ...` assertion | printed its own environment's folder instead |
| `test_a_script_runs_in_the_activated_environment_that_has_its_package` | `assert 1 == 0` on the return code | launched its own interpreter, which has no `zzonlyhere` (`ModuleNotFoundError` in the output) |
| `test_an_activated_environment_runs_the_script_even_when_path_names_another` | the `os.path.realpath(activated) in ...` assertion | printed its own environment's folder instead |
| `test_a_virtual_env_that_is_gone_is_ignored_with_a_warning` | the `os.path.realpath(target) in ...` assertion | printed its own environment's folder, and gave no warning |

A failure for any other reason (a venv that could not be built, a timeout, an import error in veny) is a broken test, not a red one. Fix it before going on.

- [ ] **Step 3: See the marks hold**

Run: `pixi run pytest -q tests/test_launch_interpreter.py`
Expected: `4 xfailed`

Run: `pixi run pytest -q`
Expected: `622 passed, 5 xfailed`

- [ ] **Step 4: Run the gates and commit**

```bash
pixi run ruff check .
pixi run ruff format --check .
pixi run mypy .
pixi run pre-commit run --all-files
git add tests/test_launch_interpreter.py
git commit -m "test: pin which Python runs the script, as four expected failures

Co-Authored-By: Claude <noreply@anthropic.com>"
```

---

### Task 2: The suite does not inherit an activated environment

**Goal:** The suite's autouse fixture removes `VIRTUAL_ENV`, so the tests behave the same whether or not the developer running them has an environment activated.

**Files:**
- Modify: `tests/conftest.py` (the one fixture in it)

**Acceptance Criteria:**
- [ ] Before the change, `VIRTUAL_ENV="$PWD/.pixi/envs/default" pixi run pytest -q` ends `25 failed, 597 passed, 5 xfailed`.
- [ ] After it, the same command ends `622 passed, 5 xfailed`.
- [ ] `pixi run pytest -q`, with no variable set, still ends `622 passed, 5 xfailed`.

**Verify:** `VIRTUAL_ENV="$PWD/.pixi/envs/default" pixi run pytest -q` → `622 passed, 5 xfailed`

**Steps:**

Why this task exists: the path that runs a script in an activated environment reads `VIRTUAL_ENV`, and after Task 4 the "nothing to install" path reads it too. The suite isolates `HOME` and the working directory for every test but not this variable, so a developer who runs the tests from inside an activated environment gets failures that have nothing to do with their change. The design did not list this; it was found while planning and is recorded there under "Amendments made while planning".

No new test function is added. A test asserting "the variable is unset" passes on every machine where nobody set it, which is nearly all of them, so it could not fail where it matters. The command below is the test: it sets the variable for the whole suite.

- [ ] **Step 1: See the suite fail when started inside an activated environment**

Run: `VIRTUAL_ENV="$PWD/.pixi/envs/default" pixi run pytest -q`
Expected: `25 failed, 597 passed, 5 xfailed`

The failures are tests that drive a run with a missing import and expect the cache search; with the variable set, veny takes the activated-environment branch instead.

- [ ] **Step 2: Remove the variable in the fixture**

In `tests/conftest.py`, replace the whole fixture (from `@pytest.fixture(autouse=True)` to the end of the file) with:

```python
@pytest.fixture(autouse=True)
def _isolate_home_and_working_directory(tmp_path_factory, monkeypatch):
    """Give every test a throwaway HOME and working directory, and no activation.

    veny keeps its state under Path.home() / "veny" -- venvs, the alias cache,
    the user's module_aliases.toml -- and its logging writes a logs/ folder
    into the working directory. Any test that drives a run without
    isolating both would read and write the developer's real state and leave
    files in the repository. A test that sets its own HOME or cwd still does;
    monkeypatch applies the later setting.

    Separate directories, not tmp_path itself, so a test's own tmp_path holds
    only what that test put there.

    VIRTUAL_ENV is removed as well. veny runs the script in an activated
    environment when there is one, so a suite started from inside a
    developer's own activated environment would otherwise take that branch in
    every test that drives a run. A test that wants an activated environment
    sets the variable itself.
    """
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    monkeypatch.setenv("HOME", os.fspath(tmp_path_factory.mktemp("home")))
    monkeypatch.chdir(tmp_path_factory.mktemp("cwd"))
```

The fixture keeps its name. Tests that set `VIRTUAL_ENV` themselves run after it, so their setting wins.

- [ ] **Step 3: See both runs pass**

Run: `VIRTUAL_ENV="$PWD/.pixi/envs/default" pixi run pytest -q`
Expected: `622 passed, 5 xfailed`

Run: `pixi run pytest -q`
Expected: `622 passed, 5 xfailed`

- [ ] **Step 4: Run the gates and commit**

```bash
pixi run ruff check .
pixi run ruff format --check .
pixi run mypy .
pixi run pre-commit run --all-files
git add tests/conftest.py
git commit -m "test: keep an activated environment out of the suite

Co-Authored-By: Claude <noreply@anthropic.com>"
```

---

### Task 3: One function names the activated interpreter

**Goal:** `pipeline._activated_python()` returns the activated environment's interpreter, or `None` (with one warning) when `VIRTUAL_ENV` names no interpreter. Nothing calls it yet; Task 4 does.

**Files:**
- Create: `tests/test_activated_python.py`
- Modify: `src/veny/pipeline.py` (one import; one new function placed directly above `run_script`)

**Acceptance Criteria:**
- [ ] `pixi run pytest -q tests/test_activated_python.py` ends `7 passed`.
- [ ] Before the function exists, the same command ends `7 failed`, every one with `AttributeError: module 'veny.pipeline' has no attribute '_activated_python'`.
- [ ] Each of the six mutations in Step 5 makes the tests named beside it fail, and the file is restored after each.
- [ ] `pixi run pytest -q` ends `629 passed, 5 xfailed`.

**Verify:** `pixi run pytest -q tests/test_activated_python.py` → `7 passed`

**Steps:**

- [ ] **Step 1: Write the failing tests**

Create `tests/test_activated_python.py` with exactly this content:

```python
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
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `pixi run pytest -q tests/test_activated_python.py`
Expected: `7 failed`, every one with `AttributeError: module 'veny.pipeline' has no attribute '_activated_python'`.

- [ ] **Step 3: Write the function**

In `src/veny/pipeline.py`, add one import. Replace:

```python
from collections.abc import Callable, Iterator, Mapping

import emmykit as ek
```

with:

```python
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

import emmykit as ek
```

Then put this function directly above `def run_script(`, with two blank lines before and after it:

```python
def _activated_python() -> Path | None:
    """Return the interpreter of the environment the user activated, if any.

    The one place that turns VIRTUAL_ENV into an interpreter, so the
    interpreter the package check asks and the interpreter the script is
    launched with cannot differ.

    A VIRTUAL_ENV that names no interpreter is not an activated environment:
    the folder was deleted, or never was a virtual environment, or its link to
    a base Python is dangling. That gets one warning and reads as None, so the
    run carries on as if nothing were activated instead of handing subprocess
    a python that is not there.

    Returns:
        The activated environment's python, unresolved -- it is a symlink, and
        Python finds the environment from the path it was started by -- or
        None when nothing usable is activated.
    """
    declared = last_used.active_virtualenv_dir()
    if declared is None:
        return None
    if ek.safe_is_dir(declared):
        python = environment.venv_python_for(declared)
        if ek.safe_is_file(python):
            return python
    logging.warning(
        "VIRTUAL_ENV names %s, which has no Python interpreter in it. Ignoring it.",
        declared,
    )
    return None
```

`ek.safe_is_dir` comes first because `environment.venv_python_for` raises `FileNotFoundError` for a folder that does not exist. `ek.safe_is_file` follows symlinks, so a dangling link reads as no interpreter.

- [ ] **Step 4: Run the tests to see them pass**

Run: `pixi run pytest -q tests/test_activated_python.py`
Expected: `7 passed`

- [ ] **Step 5: Prove the tests can fail (mutations)**

Make each change below to `_activated_python` with the Edit tool, run `pixi run pytest -q tests/test_activated_python.py`, confirm the named tests fail, and edit the text back before the next one. All six were measured.

| # | Mutation | Tests that must fail |
|---|---|---|
| M1 | drop the `if ek.safe_is_file(python):` check and return `python` whenever the folder exists | the `_a_folder_without_an_interpreter` and `_a_dangling_interpreter_link` cases (2 failed) |
| M2 | drop the `if ek.safe_is_dir(declared):` check | the `_a_missing_folder` and `_a_file_not_a_folder` cases (2 failed) |
| M3 | `return python.resolve()` | `test_keeps_the_environments_own_link_to_its_interpreter` (1 failed) |
| M4 | delete the `logging.warning(...)` call | all four parametrized cases (4 failed) |
| M5 | add `logging.warning("nothing activated")` before the first `return None` | `test_is_none_and_silent_when_nothing_is_activated` (1 failed) |
| M6 | `logging.info` instead of `logging.warning` | all four parametrized cases (4 failed) |

After the last one, `git diff --stat src/veny/pipeline.py` must show the same 33 added lines as before Step 5.

- [ ] **Step 6: Run the gates and commit**

Run: `pixi run pytest -q`
Expected: `629 passed, 5 xfailed`

```bash
pixi run ruff check .
pixi run ruff format --check .
pixi run mypy .
pixi run pre-commit run --all-files
git add tests/test_activated_python.py src/veny/pipeline.py
git commit -m "feat: name the activated interpreter in one place

Co-Authored-By: Claude <noreply@anthropic.com>"
```

---

### Task 4: The two launches use the checked interpreter

**Goal:** `pipeline.run` launches an activated environment's Python on both no-build paths, and the target interpreter on the first path when nothing is activated; the four real-run tests of Task 1 pass and lose their marks.

**Files:**
- Modify: `tests/test_cli_entry_point.py` (two helpers added, `_drive_main` changed, six tests changed, four tests added)
- Modify: `src/veny/pipeline.py` (`run`: the two no-build branches; `import sys` removed)
- Modify: `src/veny/environment.py` (`venv_build_interpreter`'s docstring, one paragraph)
- Modify: `tests/test_launch_interpreter.py` (the `NOT_YET` mark and its four uses removed)

**Acceptance Criteria:**
- [ ] With the test changes made and the source untouched, `pixi run pytest -q tests/test_cli_entry_point.py` ends `7 failed, 45 passed`, the seven being the tests Step 2 lists.
- [ ] With the source changed, the same command ends `52 passed`.
- [ ] `pixi run pytest -q tests/test_launch_interpreter.py` ends `4 passed`, and the file no longer contains `NOT_YET` or `xfail`.
- [ ] `rg -n "sys\.executable" src/veny/pipeline.py` finds two lines, both comments.
- [ ] Each of the five mutations in Step 7 makes the tests named beside it fail, and the file is restored after each.
- [ ] `pixi run pytest -q` ends `637 passed, 1 xfailed`.

**Verify:** `pixi run pytest -q tests/test_cli_entry_point.py tests/test_launch_interpreter.py` → `56 passed`

**Steps:**

- [ ] **Step 1: Change the tests**

All edits in this step are in `tests/test_cli_entry_point.py`. Nine edits, E1 to E9.

**E1.** Directly above `def _drive_main(`, add two helpers:

```python
def _target_python(tmp_path):
    """Where _drive_main puts the python3 a run classifies against."""
    return tmp_path / "target" / "bin" / "python3"


def _an_activated_environment(monkeypatch, tmp_path, name="activated"):
    """Activate an environment that holds an interpreter, and return its folder.

    The interpreter is an empty file. Nothing in these tests runs it, but veny
    ignores a VIRTUAL_ENV that names no interpreter at all.
    """
    active = tmp_path / name
    python = active / "bin" / "python"
    python.parent.mkdir(parents=True, exist_ok=True)
    python.write_text("")
    monkeypatch.setenv("VIRTUAL_ENV", os.fspath(active))
    return active
```

**E2.** In `_drive_main`, the docstring's `Returns:` section ends with these lines:

```python
        handed subprocess.run, as strings. The second is what lets a branch
        test tell "ran under sys.executable" apart from "ran under the
        venv's interpreter"; the old stub discarded its arguments, so no test
        could see which interpreter ran the script.
    """
```

Replace them with:

```python
        handed subprocess.run, as strings. The second is what lets a branch
        test tell which interpreter ran the script; the old stub discarded
        its arguments, so no test could see it.

    The run's target interpreter -- the python3 veny classifies against -- is
    a file this helper creates at _target_python(tmp_path). It is not the
    interpreter running the tests, so a launch under the target can be told
    from a launch under sys.executable on any machine.
    """
```

In the same function, replace this line:

```python
    monkeypatch.setattr(ek, "find_python", lambda: "python3")
```

with:

```python
    target_python = _target_python(tmp_path)
    target_python.parent.mkdir(parents=True, exist_ok=True)
    target_python.write_text("")
    target_python.chmod(0o755)
    monkeypatch.setattr(ek, "find_python", lambda: os.fspath(target_python))
```

The file is made executable because `environment.venv_build_interpreter` resolves the target with `shutil.which`, which only accepts an executable file.

**E3.** In `test_main_checks_the_surrounding_virtualenv_against_this_runs_imports`, replace:

```python
    active = tmp_path / "activated-venv"
    active.mkdir()
    monkeypatch.setenv("VIRTUAL_ENV", os.fspath(active))
    _drive_main(
```

with:

```python
    active = _an_activated_environment(monkeypatch, tmp_path, "activated-venv")
    _drive_main(
```

**E4.** In `test_main_checks_the_virtualenv_it_is_running_inside`, replace:

```python
    active = tmp_path / "activated"
    active.mkdir()
    monkeypatch.setenv("VIRTUAL_ENV", os.fspath(active))
    captured, launched = _drive_main(
```

with:

```python
    active = _an_activated_environment(monkeypatch, tmp_path)
    captured, launched = _drive_main(
```

**E5.** In the helper `_an_active_virtualenv_that_satisfies_the_run`, replace:

```python
    active = tmp_path / "activated"
    active.mkdir(exist_ok=True)
    monkeypatch.setenv("VIRTUAL_ENV", os.fspath(active))
    _, launched = _drive_main(
```

with:

```python
    _an_activated_environment(monkeypatch, tmp_path)
    _, launched = _drive_main(
```

**E6.** Replace the whole function `test_main_runs_the_script_under_the_running_interpreter_when_nothing_is_missing` (from its `def` line to its last `assert`) with the five functions below. The first is that test, renamed and pinned to the target; the other four are new.

```python
def test_main_runs_the_script_under_the_target_interpreter_when_nothing_is_missing(
    monkeypatch, tmp_path
):
    """With no uninstalled imports and nothing activated, the target runs the script.

    Behaviour under test: the first of main()'s four branches, with no
    environment activated. The target interpreter is the python3 the imports
    were classified against.

    Concrete bug this catches: launching sys.executable, as veny did through
    0.2.5. Under `uv tool install veny` that is veny's own private
    interpreter, so the script ran on a Python the user did not choose and
    died whenever that Python's standard library lacked a module python3
    has. A second bug this catches: routing this branch through a venv
    interpreter, which the cached-venv branch below legitimately does, and
    crashing on a venv_python that is None.

    Expected value obtained by construction: _drive_main creates the target
    interpreter at _target_python(tmp_path), a file that is not the
    interpreter running this test.
    """
    captured, launched = _drive_main(
        monkeypatch, tmp_path, ["--rawlog"], uninstalled=set(), all_imports={"os"}
    )

    status = cli.main()

    assert status == 0
    assert launched == [
        [os.fspath(_target_python(tmp_path)), os.fspath(tmp_path / "script.py")]
    ]


def test_main_runs_the_script_under_its_own_interpreter_when_path_has_no_python3(
    monkeypatch, tmp_path
):
    """With no suitable python3 on PATH, veny's own interpreter is the target.

    Behaviour under test: the fallback. emmykit finds no Python of 3.12 or
    later on PATH, so imports were classified against the interpreter veny
    runs on, and that interpreter launches the script.

    Concrete bug this catches: handing run_script the empty string that
    stands for "no target" at this boundary. subprocess would be asked to
    execute "" and the run would end in a traceback on every machine whose
    PATH has no recent python3 -- a cron job's PATH, typically.

    Expected value obtained from venv_build_interpreter's contract, which
    tests/test_venv_naming.py pins on its own: "" resolves to sys.executable.
    """
    captured, launched = _drive_main(
        monkeypatch, tmp_path, ["--rawlog"], uninstalled=set(), all_imports={"os"}
    )
    monkeypatch.setattr(ek, "find_python", lambda: None)

    status = cli.main()

    assert status == 0
    assert launched == [[sys.executable, os.fspath(tmp_path / "script.py")]]


def test_an_activated_environment_runs_a_script_that_needs_nothing(
    monkeypatch, tmp_path
):
    """With an environment activated, its python runs even a script that needs nothing.

    Behaviour under test: "activated first", the owner's decision A, on the
    first branch.

    Concrete bug this catches: launching the target on this branch while the
    activated-environment branch launches the activated python. A script
    would then move from one interpreter to another the day it gains its
    first third-party import.

    Expected value obtained by construction: the activated environment's
    bin/python, which _an_activated_environment creates and which is a
    different file from the target _drive_main creates.
    """
    active = _an_activated_environment(monkeypatch, tmp_path)
    captured, launched = _drive_main(
        monkeypatch, tmp_path, ["--rawlog"], uninstalled=set(), all_imports={"os"}
    )

    status = cli.main()

    assert status == 0
    assert launched == [
        [os.fspath(active / "bin" / "python"), os.fspath(tmp_path / "script.py")]
    ]


def test_a_stale_virtual_env_leaves_a_script_that_needs_nothing_to_the_target(
    monkeypatch, tmp_path, caplog
):
    """A VIRTUAL_ENV naming a deleted folder does not decide which python runs.

    Behaviour under test: the owner's decision B, on the first branch.

    Concrete bug this catches: launching <deleted folder>/bin/python.
    subprocess raises FileNotFoundError and a run that 0.2.5 completed ends
    in a traceback. A second bug this catches: ignoring the variable in
    silence, so the user never learns the environment they believe they are
    in was not used.

    Expected values: the target by construction, as in the tests above; the
    warning's wording from the design, Part 1, exactly once.
    """
    gone = tmp_path / "gone"
    monkeypatch.setenv("VIRTUAL_ENV", os.fspath(gone))
    captured, launched = _drive_main(
        monkeypatch, tmp_path, [], uninstalled=set(), all_imports={"os"}
    )

    with caplog.at_level(logging.WARNING):
        status = cli.main()

    assert status == 0
    assert launched == [
        [os.fspath(_target_python(tmp_path)), os.fspath(tmp_path / "script.py")]
    ]
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings == [
        f"VIRTUAL_ENV names {gone}, which has no Python interpreter in it. Ignoring it."
    ]


def test_a_stale_virtual_env_sends_a_run_with_a_missing_import_to_the_cache(
    monkeypatch, tmp_path
):
    """A VIRTUAL_ENV naming a deleted folder does not block the cache search.

    Behaviour under test: the owner's decision B, when the script needs a
    package.

    Concrete bug this catches: taking the activated-environment branch for a
    folder that is gone. 0.2.5 does, and ends in a FileNotFoundError
    traceback from emmykit's ensure_dir; a guard that only swallowed the
    error would instead tell the user to deactivate an environment that does
    not exist. Either way the cache search is never reached.

    Expected value: one call to the cache search, the same thing
    test_main_ignores_venys_own_virtualenv_and_goes_to_the_cache pins for a
    run with nothing activated; and no package check at all, because there is
    no environment to check.
    """
    monkeypatch.setenv("VIRTUAL_ENV", os.fspath(tmp_path / "gone"))
    _drive_main(
        monkeypatch,
        tmp_path,
        [],
        uninstalled={cli.ResolvedImport(import_name="thing", pip_name="thing-pkg")},
        all_imports={"thing"},
    )
    searched: list[object] = []
    checked: list[object] = []

    def search_spy(args, **kwargs):
        searched.append(args)
        return None

    def check_spy(venv_python, **kwargs):
        checked.append(venv_python)
        return False

    monkeypatch.setattr(cache_search, "find_match_dir_in_cache", search_spy)
    monkeypatch.setattr(verify, "check_packages_in_venv", check_spy)
    # A cache miss would otherwise fall through to a real setup_virtualenv,
    # which shells out to uv. The stub is the one the test named above uses.
    monkeypatch.setattr(
        pipeline,
        "setup_virtualenv",
        lambda settings, target, requirements, **kwargs: (requirements, None, False),
    )

    cli.main()

    assert len(searched) == 1
    assert checked == []
```

**E7.** In `test_a_satisfied_surrounding_virtualenv_runs_the_script_under_it`, replace everything from the docstring line that begins `    Concrete bug this catches:` to the end of the function with:

```python
    Concrete bug this catches: launching sys.executable, as veny did through
    0.2.5. The package check had just passed against the activated
    environment, and the script was then run by veny's own interpreter,
    which under `uv tool install veny` has none of those packages -- so every
    script that needed one died with ModuleNotFoundError after veny reported
    nothing wrong. A second bug this catches: launching the venv veny would
    have built (or None), on the one branch where no environment was acquired
    at all. Expected value obtained by construction: the activated
    environment's bin/python, the same file the package check is handed.
    """
    launched = _an_active_virtualenv_that_satisfies_the_run(monkeypatch, tmp_path, [])

    status = cli.main()

    assert status == 0
    assert launched == [
        [
            os.fspath(tmp_path / "activated" / "bin" / "python"),
            os.fspath(tmp_path / "script.py"),
        ]
    ]
```

**E8.** In `test_every_launch_announces_the_command_it_is_about_to_run`, replace the blocks numbered 2 and 3 (from the comment `# 2. Nothing to install: the bare interpreter launch.` to the second `assert f"Running command: {sys.executable} {script}" in caplog.text`) with:

```python
    # 2. Nothing to install: the target interpreter launch.
    caplog.clear()
    _drive_main(monkeypatch, tmp_path, [], uninstalled=set(), all_imports={"os"})
    with caplog.at_level(logging.INFO):
        cli.main()
    assert f"Running command: {_target_python(tmp_path)} {script}" in caplog.text

    # 3. The activated virtualenv satisfied the run.
    caplog.clear()
    _an_active_virtualenv_that_satisfies_the_run(monkeypatch, tmp_path, [])
    with caplog.at_level(logging.INFO):
        cli.main()
    assert (
        f"Running command: {tmp_path / 'activated' / 'bin' / 'python'} {script}"
        in caplog.text
    )
```

**E9.** In `test_every_launch_path_passes_the_scripts_own_arguments_through`, replace the two assertions that read `assert launched == [[sys.executable, script, "--epochs", "50"]]`, and the three lines between them, with:

```python
    assert launched == [[os.fspath(_target_python(tmp_path)), script, "--epochs", "50"]]

    launched = _an_active_virtualenv_that_satisfies_the_run(
        monkeypatch, tmp_path, [], script_args=passed
    )
    cli.main()
    assert launched == [
        [
            os.fspath(tmp_path / "activated" / "bin" / "python"),
            script,
            "--epochs",
            "50",
        ]
    ]
```

After the nine edits, `pixi run ruff format --check tests/test_cli_entry_point.py` must report nothing to reformat. The code above is already in ruff's format; if ruff disagrees, an edit was mistyped.

- [ ] **Step 2: Run the tests to see them fail**

Run: `pixi run pytest -q tests/test_cli_entry_point.py`
Expected: `7 failed, 45 passed`. The seven:

- `test_main_runs_the_script_under_the_target_interpreter_when_nothing_is_missing`
- `test_an_activated_environment_runs_a_script_that_needs_nothing`
- `test_a_stale_virtual_env_leaves_a_script_that_needs_nothing_to_the_target`
- `test_a_stale_virtual_env_sends_a_run_with_a_missing_import_to_the_cache`
- `test_every_launch_announces_the_command_it_is_about_to_run`
- `test_every_launch_path_passes_the_scripts_own_arguments_through`
- `test_a_satisfied_surrounding_virtualenv_runs_the_script_under_it`

`test_main_runs_the_script_under_its_own_interpreter_when_path_has_no_python3` passes already and must: today's code launches `sys.executable` everywhere, which is the right answer in that one shape. It is there to keep the fallback true once the launch goes through `venv_build_interpreter`; mutation W2 in Step 7 is what shows it can fail.

- [ ] **Step 3: Change the two launches**

All edits in this step are in `src/veny/pipeline.py`, inside `run`.

Replace:

```python
    if not requirements.uninstalled:
        if not settings.rawlog:
            logging.info("All required packages are already installed.")
        start_raw_time = dt.datetime.now()
        script_exit_code = run_script(
            sys.executable,
            target.python_script,
```

with:

```python
    # The script runs under the interpreter veny checked it against. An
    # activated environment is the user's own statement of where to run, so
    # its python serves both branches that build nothing. With none
    # activated, the first branch launches the target interpreter, the one
    # the imports were classified against. Through 0.2.5 both branches
    # launched sys.executable, which under `uv tool install veny` is veny's
    # own private interpreter: not the Python the user chose, and without the
    # packages an activated environment holds.
    activated_python = _activated_python()
    if not requirements.uninstalled:
        if not settings.rawlog:
            logging.info("All required packages are already installed.")
        start_raw_time = dt.datetime.now()
        script_exit_code = run_script(
            activated_python
            or environment.venv_build_interpreter(target.python_command),
            target.python_script,
```

Replace:

```python
    elif (active_venv := last_used.active_virtualenv_dir()) is not None:
```

with:

```python
    elif activated_python is not None:
```

Replace:

```python
        if verify.check_packages_in_venv(
            environment.venv_python_for(active_venv),
            uninstalled=set(requirements.uninstalled),
```

with:

```python
        if verify.check_packages_in_venv(
            activated_python,
            uninstalled=set(requirements.uninstalled),
```

Replace:

```python
            script_exit_code = run_script(
                sys.executable,
                target.python_script,
```

with:

```python
            script_exit_code = run_script(
                activated_python,
                target.python_script,
```

Nothing in the file uses `sys` any more. At the top of the file, replace:

```python
import subprocess
import sys
import tempfile
```

with:

```python
import subprocess
import tempfile
```

- [ ] **Step 4: Say so in `venv_build_interpreter`'s docstring**

In `src/veny/environment.py`, in the docstring of `venv_build_interpreter`, replace:

```python
    from PATH (emmykit returns None, spelled "" at this str-typed boundary),
    and only then does the running interpreter serve.

```

with:

```python
    from PATH (emmykit returns None, spelled "" at this str-typed boundary),
    and only then does the running interpreter serve.

    The same interpreter launches a script that needs no environment built
    when none is activated (the first branch of pipeline.run), and for the
    same reason: it is the Python the script was classified against.

```

The function is not renamed; the design's "Not fixed here", item 4, says why.

- [ ] **Step 5: Run the tests to see them pass**

Run: `pixi run pytest -q tests/test_cli_entry_point.py`
Expected: `52 passed`

Run: `pixi run pytest -q tests/test_launch_interpreter.py`
Expected: `4 failed`. This is the strict mark doing its job: the four tests now pass, and a strict expected failure that passes is reported as a failure.

- [ ] **Step 6: Remove the marks from the real-run tests**

In `tests/test_launch_interpreter.py`, delete this block, together with the two blank lines that follow it:

```python
# Removed by Task 4 of docs/superpowers/plans/2026-11-28-launch-interpreter.md,
# which makes all four pass. strict, so that the task cannot forget to.
NOT_YET = pytest.mark.xfail(
    strict=True,
    reason="veny still launches its own interpreter on the two no-build paths",
)
```

and delete each of the four `@NOT_YET` lines.

Run: `pixi run pytest -q tests/test_launch_interpreter.py`
Expected: `4 passed`

Run: `rg -n "NOT_YET|xfail" tests/test_launch_interpreter.py`
Expected: no output.

- [ ] **Step 7: Prove the tests can fail (mutations)**

Make each change below in `run` with the Edit tool, run `pixi run pytest -q tests/test_cli_entry_point.py tests/test_launch_interpreter.py`, confirm the named tests fail, and edit the text back before the next one. All five were measured.

| # | Mutation | Tests that must fail |
|---|---|---|
| W1 | first branch: launch `environment.venv_build_interpreter(target.python_command)` alone, without `activated_python or` | `test_an_activated_environment_runs_a_script_that_needs_nothing`, `test_an_activated_environment_runs_the_script_even_when_path_names_another` |
| W2 | first branch: `activated_python or target.python_command` | `test_main_runs_the_script_under_its_own_interpreter_when_path_has_no_python3` |
| W3 | second branch: launch `environment.venv_build_interpreter(target.python_command)` instead of `activated_python` | `test_every_launch_announces_the_command_it_is_about_to_run`, `test_every_launch_path_passes_the_scripts_own_arguments_through`, `test_a_satisfied_surrounding_virtualenv_runs_the_script_under_it`, `test_a_script_runs_in_the_activated_environment_that_has_its_package` |
| W4 | second branch: check `environment.venv_build_interpreter(target.python_command)` instead of `activated_python` | `test_main_checks_the_surrounding_virtualenv_against_this_runs_imports`, `test_main_checks_the_virtualenv_it_is_running_inside`, `test_a_script_runs_in_the_activated_environment_that_has_its_package` |
| W5 | `elif last_used.active_virtualenv_dir() is not None:` instead of `elif activated_python is not None:` | `test_a_stale_virtual_env_sends_a_run_with_a_missing_import_to_the_cache` |

After the last one, run the two files once more unmutated.
Expected: `56 passed`

- [ ] **Step 8: Run the gates and commit**

Run: `pixi run pytest -q`
Expected: `637 passed, 1 xfailed` (the one left is row 8 of the local-module rules, which this plan does not touch).

Run: `rg -n "sys\.executable" src/veny/pipeline.py`
Expected: two lines, both inside comments.

```bash
pixi run ruff check .
pixi run ruff format --check .
pixi run mypy .
pixi run pre-commit run --all-files
git add tests/test_cli_entry_point.py tests/test_launch_interpreter.py src/veny/pipeline.py src/veny/environment.py
git commit -m "fix: run the script under the interpreter veny checked it against

Co-Authored-By: Claude <noreply@anthropic.com>"
```

---

### Task 5: The live check under a real tool install

**Goal:** A committed script, `scripts/launch_shapes.py`, installs veny 0.2.5 and this branch's wheel as uv tools, runs seventeen shapes through both, and ends `32 of 32 outcomes as expected` with exit status 0.

> **USER-ORDERED GATE — NON-SKIPPABLE.** This task was requested by the user in the current conversation. It MUST NOT be closed by walking around it, by declaring it "verified inline", or by substituting a cheaper check. Close only after every item in `acceptanceCriteria` has been re-validated independently, with output captured.

**Files:**
- Create: `scripts/launch_shapes.py`
- Modify: `pyproject.toml` (one entry under `[tool.ruff.lint.per-file-ignores]`)

**Acceptance Criteria:**
- [ ] `pixi run python scripts/launch_shapes.py --candidate dist/candidate/veny-0.2.5-py3-none-any.whl` exits 0 and its last line begins `32 of 32 outcomes as expected.`
- [ ] Its output has an `[ok]` line for `baseline` and for `candidate` in every shape except 13 and 16, which have one `source tree` line each: 32 `[ok]` lines, no `WRONG`.
- [ ] The whole output of that run is in the task's report.
- [ ] `pixi run ruff check .` prints `All checks passed!` and `pixi run mypy .` ends `Found 22 errors in 6 files`.
- [ ] `pixi run pytest -q` still ends `637 passed, 1 xfailed`.

**Verify:** `pixi run python scripts/launch_shapes.py --candidate dist/candidate/veny-0.2.5-py3-none-any.whl` → last line `32 of 32 outcomes as expected. Output kept in <folder>.`, exit status 0

**Steps:**

Why a script and not a test: under `uv tool install veny` three interpreters are in play, veny's own private one, `python3` on `PATH`, and an activated environment's. The real-run tests of Task 1 use a second and a third interpreter but run veny from source, so veny's own is the one running pytest. Only a real tool install shows the shape users have, and it needs the network. `scripts/smoke-install.sh` is the precedent: a release-time check that is not part of `pixi run test`.

The record this work started from asked for exactly this: a live run from a tool install, with the package present in the activated environment and absent from veny's own. Shape 4 is that run.

- [ ] **Step 1: Write the script**

Create `scripts/launch_shapes.py` with exactly this content:

```python
#!/usr/bin/env python3
"""Check, under a real tool install, which Python veny runs a script with.

veny decides what a script needs against one interpreter and must launch it
under that same interpreter. Under `uv tool install veny` three interpreters
are in play -- veny's own private one, python3 on PATH, and an activated
environment's -- and only a real tool install shows all three apart. The
suite's own tests (tests/test_launch_interpreter.py) cover the rule with a
second interpreter; this script covers the install shape itself, in the
sixteen shapes of docs/superpowers/specs/2026-11-28-launch-interpreter-design.md
and one more.

It installs two venys as uv tools into a scratch folder -- a baseline from
PyPI and a candidate wheel -- runs every shape through both, and compares what
happened with what is expected of each. It exits 0 only if every outcome is
the expected one, the baseline's included: a baseline that behaves
unexpectedly means the scratch setup is not what this script assumes.

Needs the network (uv fetches the baseline, PyYAML, and any Python it lacks)
and builds real environments, so it is NOT part of `pixi run test`. Run it
before publishing a change to which interpreter launches the script:

    pixi run build
    pixi run python scripts/launch_shapes.py --candidate dist/veny-<version>-py3-none-any.whl

Run it with a Python 3.13 that is not managed by uv (the pixi environment's
is): shape 3 needs a 3.13 that is a different install from veny's own.
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import uv

REPO_ROOT = Path(__file__).resolve().parent.parent
UV = uv.find_uv_bin()

# What is on PATH behind the folder a shape puts first. Deliberately not the
# caller's PATH: a python3 of 3.12 or later found there would become the
# target in shape 8, which needs PATH to offer none.
SYSTEM_PATH = "/usr/bin:/bin"

# veny's own interpreter under the tool install, and the version shape 3
# needs a second install of.
TOOL_PYTHON = "3.13"

WHERE_AM_I = 'import os\nimport sys\n\nprint("ran in", os.path.realpath(sys.prefix))\n'
SCRIPTS = {
    "needs_nothing.py": WHERE_AM_I,
    # Standard library in 3.12, removed in 3.13.
    "needs_cgi.py": "import cgi\n" + WHERE_AM_I,
    "needs_yaml.py": "import yaml\n" + WHERE_AM_I,
    # Standard library in 3.11, removed in 3.12.
    "needs_distutils.py": "import distutils\n" + WHERE_AM_I,
}

STALE_WARNING = "which has no Python interpreter in it. Ignoring it."


@dataclasses.dataclass(frozen=True)
class Shape:
    """One way of running veny, and what each veny is expected to do in it.

    Attributes:
        number: The row number in the design's table; 17 is the extra one.
        label: What the shape is, in a few words.
        script: Which of SCRIPTS is run.
        path_head: The environment whose bin folder leads PATH, by name.
        activated: The environment VIRTUAL_ENV names, by name, or None.
        baseline: The outcome expected of veny 0.2.5, or None when the shape
            is not run through it.
        candidate: The outcome expected of the candidate.
        from_source: True runs the working tree with `python -m veny`
            instead of an installed tool (the development shape).
    """

    number: int
    label: str
    script: str
    path_head: str
    activated: str | None
    baseline: str | None
    candidate: str
    from_source: bool = False


SHAPES = (
    Shape(
        1,
        "python3 is 3.12; needs nothing",
        "needs_nothing.py",
        "t312",
        None,
        "runs in own",
        "runs in t312",
    ),
    Shape(
        2,
        "python3 is 3.12; import cgi",
        "needs_cgi.py",
        "t312",
        None,
        "dies: no cgi",
        "runs in t312",
    ),
    Shape(
        3,
        "python3 is another 3.13 install; needs nothing",
        "needs_nothing.py",
        "t313",
        None,
        "runs in own",
        "runs in t313",
    ),
    Shape(
        4,
        "activated 3.12 environment has PyYAML; import yaml",
        "needs_yaml.py",
        "act",
        "act",
        "dies: no yaml",
        "runs in act",
    ),
    Shape(
        5,
        "activated 3.12 environment; needs nothing",
        "needs_nothing.py",
        "act",
        "act",
        "runs in own",
        "runs in act",
    ),
    Shape(
        6,
        "activated environment lacks PyYAML; import yaml",
        "needs_yaml.py",
        "act_bare",
        "act_bare",
        "told to deactivate",
        "told to deactivate",
    ),
    Shape(
        7,
        "nothing activated; import yaml",
        "needs_yaml.py",
        "t312",
        None,
        "runs in cache",
        "runs in cache",
    ),
    Shape(
        8,
        "no python3 of 3.12 or later on PATH; needs nothing",
        "needs_nothing.py",
        "t311",
        None,
        "runs in own",
        "runs in own",
    ),
    Shape(
        9,
        "activated 3.11 environment has PyYAML; import yaml",
        "needs_yaml.py",
        "act311",
        "act311",
        "dies: no yaml",
        "runs in act311",
    ),
    Shape(
        10,
        "activated 3.11 environment; needs nothing",
        "needs_nothing.py",
        "act311",
        "act311",
        "runs in own",
        "runs in act311",
    ),
    Shape(
        11,
        "VIRTUAL_ENV set, PATH not led by it; import yaml",
        "needs_yaml.py",
        "t312",
        "act",
        "dies: no yaml",
        "runs in act",
    ),
    Shape(
        12,
        "VIRTUAL_ENV set, PATH not led by it; needs nothing",
        "needs_nothing.py",
        "t312",
        "act",
        "runs in own",
        "runs in act",
    ),
    Shape(
        13,
        "development shape; needs nothing",
        "needs_nothing.py",
        "runner",
        None,
        None,
        "runs in runner",
        from_source=True,
    ),
    Shape(
        14,
        "VIRTUAL_ENV names a folder that is gone; needs nothing",
        "needs_nothing.py",
        "t312",
        "gone",
        "runs in own",
        "runs in t312, with the warning",
    ),
    Shape(
        15,
        "VIRTUAL_ENV names a folder that is gone; import yaml",
        "needs_yaml.py",
        "t312",
        "gone",
        "traceback: FileNotFoundError",
        "runs in cache, with the warning",
    ),
    Shape(
        16,
        "development shape; activated 3.12 environment has PyYAML; import yaml",
        "needs_yaml.py",
        "act",
        "act",
        None,
        "runs in act",
        from_source=True,
    ),
    Shape(
        17,
        "activated 3.11 environment; import distutils",
        "needs_distutils.py",
        "act311",
        "act311",
        "dies: no distutils",
        "runs in act311",
    ),
)


def _uv(*arguments: str, env: dict[str, str] | None = None) -> None:
    """Run uv quietly and stop the script if it fails.

    Args:
        *arguments: uv's own arguments.
        env: Variables to add to the caller's environment for this call.
    """
    full_env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"PYTHONPATH", "VIRTUAL_ENV"}
    }
    full_env.update(env or {})
    subprocess.run([UV, "--quiet", *arguments], check=True, env=full_env)


def build(scratch: Path, baseline: str, candidate: Path) -> dict[str, Path]:
    """Build every environment the shapes need, and install both venys.

    Args:
        scratch: An empty folder to build in.
        baseline: What to install as the baseline, as uv spells it.
        candidate: The wheel to install as the candidate.

    Returns:
        Each environment's folder by the name the shapes use, plus
        `own:baseline` and `own:candidate`, each veny's own environment.
    """
    places = {
        "t312": scratch / "t312",
        "t313": scratch / "t313",
        "t311": scratch / "t311",
        "act": scratch / "act",
        "act_bare": scratch / "act_bare",
        "act311": scratch / "act311",
        "gone": scratch / "gone",
        "runner": Path(sys.prefix),
    }
    _uv("venv", "--python", "3.12", os.fspath(places["t312"]))
    _uv("venv", "--python", sys.executable, os.fspath(places["t313"]))
    _uv("venv", "--python", "3.11", os.fspath(places["t311"]))
    _uv("venv", "--python", "3.12", os.fspath(places["act"]))
    _uv("venv", "--python", "3.12", os.fspath(places["act_bare"]))
    _uv("venv", "--python", "3.11", os.fspath(places["act311"]))
    for name in ("act", "act311"):
        python = os.fspath(places[name] / "bin" / "python")
        _uv("pip", "install", "--python", python, "pyyaml")
    for name, what in (("baseline", baseline), ("candidate", os.fspath(candidate))):
        tools = scratch / "tools" / name
        _uv(
            "tool",
            "install",
            "--python",
            TOOL_PYTHON,
            "--python-preference",
            "only-managed",
            what,
            env={
                "UV_TOOL_DIR": os.fspath(tools),
                "UV_TOOL_BIN_DIR": os.fspath(scratch / "toolbin" / name),
            },
        )
        places[f"own:{name}"] = tools / "veny"
        # A project folder each. veny keeps a script's last-used record
        # beside the script, so in a shared folder the second veny would be
        # handed the environment the first one built.
        project = scratch / f"proj-{name}"
        project.mkdir()
        for filename, source in SCRIPTS.items():
            (project / filename).write_text(source)
    return places


def outcome(output: str, places: dict[str, Path], own: Path, home: Path) -> str:
    """Say in a few words what one run did.

    Args:
        output: Everything the run printed.
        places: The environments by name, from build().
        own: The environment of the veny that was run.
        home: The HOME the run was given; veny's cache is under it.

    Returns:
        "runs in <name>", with ", with the warning" appended when veny said
        it was ignoring VIRTUAL_ENV; or "dies: no <module>"; or "traceback:
        FileNotFoundError"; or "told to deactivate"; or "unrecognised".
    """
    ran = re.search(r"^ran in (.+)$", output, re.MULTILINE)
    if ran is not None:
        prefix = Path(ran.group(1))
        name = "somewhere else"
        if prefix == Path(os.path.realpath(own)):
            name = "own"
        elif Path(os.path.realpath(home / "veny")) in prefix.parents:
            name = "cache"
        # A named environment wins over "own": in the development shape the
        # two are the same folder, and the shape expects the name.
        for place_name, place in places.items():
            if ":" not in place_name and prefix == Path(os.path.realpath(place)):
                name = place_name
        warned = ", with the warning" if STALE_WARNING in output else ""
        return f"runs in {name}{warned}"
    died = re.search(r"^ModuleNotFoundError: No module named '([^']+)'$", output, re.M)
    if died is not None:
        return f"dies: no {died.group(1)}"
    if "FileNotFoundError" in output:
        return "traceback: FileNotFoundError"
    if "Please deactivate the current virtual environment" in output:
        return "told to deactivate"
    return "unrecognised"


def run_shape(
    shape: Shape, which: str, scratch: Path, places: dict[str, Path], uv_cache: str
) -> str:
    """Run one shape through one veny and name the outcome.

    Args:
        shape: The shape to run.
        which: "baseline" or "candidate".
        scratch: The folder build() built in.
        places: The environments by name, from build().
        uv_cache: uv's real cache folder. HOME is redirected for the run, so
            uv has to be told where it is.

    Returns:
        The outcome, as outcome() words it.
    """
    home = scratch / f"home-{which}"
    home.mkdir(exist_ok=True)
    head = places[shape.path_head] / "bin"
    env = {
        "HOME": os.fspath(home),
        "PATH": f"{head}:{SYSTEM_PATH}",
        "UV_CACHE_DIR": uv_cache,
    }
    if shape.activated is not None:
        env["VIRTUAL_ENV"] = os.fspath(places[shape.activated])
    if shape.from_source:
        command = [sys.executable, "-m", "veny"]
        env["PYTHONPATH"] = os.fspath(REPO_ROOT / "src")
        own = Path(sys.prefix)
    else:
        command = [os.fspath(scratch / "toolbin" / which / "veny")]
        own = places[f"own:{which}"]
    done = subprocess.run(
        [*command, shape.script],
        cwd=scratch / f"proj-{which}",
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )
    output = done.stdout + done.stderr
    (scratch / f"shape-{shape.number:02d}-{which}.txt").write_text(output)
    return outcome(output, places, own, home)


def main() -> int:
    """Build the scratch setup, run every shape, print the table.

    Returns:
        0 if every outcome was the expected one, 1 otherwise.
    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument(
        "--candidate",
        type=Path,
        required=True,
        help="the wheel to check, e.g. dist/veny-0.2.6-py3-none-any.whl",
    )
    parser.add_argument(
        "--baseline",
        default="veny==0.2.5",
        help="what to install as the baseline (default: %(default)s)",
    )
    parser.add_argument(
        "--scratch",
        type=Path,
        default=None,
        help="an empty or missing folder to build in (default: a new temporary one)",
    )
    args = parser.parse_args()
    if f"{sys.version_info[0]}.{sys.version_info[1]}" != TOOL_PYTHON:
        print(f"Run this with a Python {TOOL_PYTHON}; shape 3 needs one.")
        return 1
    if shutil.which("python3.12", path=SYSTEM_PATH) is not None:
        print(f"python3.12 is in {SYSTEM_PATH}, so shape 8 cannot be set up here.")
        return 1
    candidate = args.candidate.resolve()
    if not candidate.is_file():
        print(f"No wheel at {candidate}.")
        return 1
    scratch = args.scratch or Path(tempfile.mkdtemp(prefix="veny-launch-shapes-"))
    scratch.mkdir(parents=True, exist_ok=True)
    scratch = scratch.resolve()
    if any(scratch.iterdir()):
        print(f"{scratch} is not empty.")
        return 1

    print(f"Building in {scratch} ...")
    places = build(scratch, args.baseline, candidate)
    for which in ("baseline", "candidate"):
        version = subprocess.run(
            [os.fspath(scratch / "toolbin" / which / "veny"), "--version"],
            capture_output=True,
            text=True,
            check=True,
            env={"HOME": os.fspath(scratch), "PATH": SYSTEM_PATH},
        ).stdout.strip()
        print(f"{which}: {version}, in {places[f'own:{which}']}")

    uv_cache = subprocess.run(
        [UV, "cache", "dir"], capture_output=True, text=True, check=True
    ).stdout.strip()
    wrong = 0
    total = 0
    for shape in SHAPES:
        print(f"[{shape.number}] {shape.label}")
        for which, expected in (
            ("baseline", shape.baseline),
            ("candidate", shape.candidate),
        ):
            if expected is None:
                continue
            got = run_shape(shape, which, scratch, places, uv_cache)
            total += 1
            verdict = "ok" if got == expected else f"WRONG, expected: {expected}"
            wrong += got != expected
            name = "source tree" if shape.from_source else which
            print(f"    {name}: {got} [{verdict}]")
    print(f"{total - wrong} of {total} outcomes as expected. Output kept in {scratch}.")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 2: See ruff object to the subprocess calls, then allow them**

Run: `pixi run ruff check scripts/launch_shapes.py`
Expected: `Found 4 errors.`, all four `S603`.

The script exists to run uv and veny, so the rule is switched off for this one file, the way `pyproject.toml` already does for the modules whose purpose is a subprocess. In `pyproject.toml`, under `[tool.ruff.lint.per-file-ignores]`, replace:

```toml
"scripts/differential_4c.py" = ["ANN401", "S606"]
```

with:

```toml
"scripts/differential_4c.py" = ["ANN401", "S606"]
# launch_shapes.py installs veny as a uv tool and runs it, in seventeen
# shapes: running uv and veny is the whole of what it does. Every command is
# built from fixed strings and from paths the script itself created. It
# carries no asserts, so S101 stays enforced here.
"scripts/launch_shapes.py" = ["S603"]
```

Run: `pixi run ruff check .`
Expected: `All checks passed!`

- [ ] **Step 3: Build the candidate wheel from this branch**

Run: `pixi run python -m build --wheel --outdir dist/candidate`
Expected: `Successfully built veny-0.2.5-py3-none-any.whl`

The version is still 0.2.5 because the bump belongs to the release, not to this plan. `dist/` is ignored by git. The wheel goes in its own folder so it cannot be taken for the released 0.2.5 wheel, which has the same file name.

Check that the wheel holds this branch's code and not an older build:

Run: `pixi run python -c "import zipfile; print(zipfile.ZipFile('dist/candidate/veny-0.2.5-py3-none-any.whl').read('veny/pipeline.py').decode().count('def _activated_python'))"`
Expected: `1`

- [ ] **Step 4: Run the live check**

Run: `pixi run python scripts/launch_shapes.py --candidate dist/candidate/veny-0.2.5-py3-none-any.whl`

It needs the network and takes a minute or two. Expected output, with the scratch folder's real path where `<scratch>` stands:

```text
Building in <scratch> ...
baseline: veny 0.2.5, in <scratch>/tools/baseline/veny
candidate: veny 0.2.5, in <scratch>/tools/candidate/veny
[1] python3 is 3.12; needs nothing
    baseline: runs in own [ok]
    candidate: runs in t312 [ok]
[2] python3 is 3.12; import cgi
    baseline: dies: no cgi [ok]
    candidate: runs in t312 [ok]
[3] python3 is another 3.13 install; needs nothing
    baseline: runs in own [ok]
    candidate: runs in t313 [ok]
[4] activated 3.12 environment has PyYAML; import yaml
    baseline: dies: no yaml [ok]
    candidate: runs in act [ok]
[5] activated 3.12 environment; needs nothing
    baseline: runs in own [ok]
    candidate: runs in act [ok]
[6] activated environment lacks PyYAML; import yaml
    baseline: told to deactivate [ok]
    candidate: told to deactivate [ok]
[7] nothing activated; import yaml
    baseline: runs in cache [ok]
    candidate: runs in cache [ok]
[8] no python3 of 3.12 or later on PATH; needs nothing
    baseline: runs in own [ok]
    candidate: runs in own [ok]
[9] activated 3.11 environment has PyYAML; import yaml
    baseline: dies: no yaml [ok]
    candidate: runs in act311 [ok]
[10] activated 3.11 environment; needs nothing
    baseline: runs in own [ok]
    candidate: runs in act311 [ok]
[11] VIRTUAL_ENV set, PATH not led by it; import yaml
    baseline: dies: no yaml [ok]
    candidate: runs in act [ok]
[12] VIRTUAL_ENV set, PATH not led by it; needs nothing
    baseline: runs in own [ok]
    candidate: runs in act [ok]
[13] development shape; needs nothing
    source tree: runs in runner [ok]
[14] VIRTUAL_ENV names a folder that is gone; needs nothing
    baseline: runs in own [ok]
    candidate: runs in t312, with the warning [ok]
[15] VIRTUAL_ENV names a folder that is gone; import yaml
    baseline: traceback: FileNotFoundError [ok]
    candidate: runs in cache, with the warning [ok]
[16] development shape; activated 3.12 environment has PyYAML; import yaml
    source tree: runs in act [ok]
[17] activated 3.11 environment; import distutils
    baseline: dies: no distutils [ok]
    candidate: runs in act311 [ok]
32 of 32 outcomes as expected. Output kept in <scratch>.
```

Then run `echo $?` at once.
Expected: `0`

Copy the whole output into the task's report.

If any line says `WRONG`, stop. Do not change the expected outcomes in the script to match. Each run's full output is in `<scratch>/shape-NN-<which>.txt`; read the one that is wrong and report what it shows. A wrong `baseline` line means the scratch setup is not what the script assumes (a different Python on this machine, a newer uv) and is a finding about the script. A wrong `candidate` line is a finding about Task 4.

The script was seen to report `WRONG` while this plan was written: an earlier version ran both venys in one project folder and ended `30 of 32`, because veny keeps a script's last-used record beside the script and the candidate was handed the baseline's cached environment. The per-veny project folders in `build` are the fix.

- [ ] **Step 5: Run the gates and commit**

Run: `pixi run pytest -q`
Expected: `637 passed, 1 xfailed`

```bash
pixi run ruff check .
pixi run ruff format --check .
pixi run mypy .
pixi run pre-commit run --all-files
git add scripts/launch_shapes.py pyproject.toml
git commit -m "test: add a live check of the launch interpreter under a real tool install

Co-Authored-By: Claude <noreply@anthropic.com>"
```

---

### Task 6: What the user reads, and the records

**Goal:** `README.md` says which Python runs the script, and `PROGRESS.md` and the design doc say the work is implemented and what the live check showed.

**Files:**
- Modify: `README.md` (one new subsection under "Quick usage")
- Modify: `PROGRESS.md` (Next action; the "Which Python runs the script" block; two Gotchas; one Deferred item)
- Modify: `docs/superpowers/specs/2026-11-28-launch-interpreter-design.md` (the Status paragraph)

**Acceptance Criteria:**
- [ ] `README.md` has a `### Which Python runs the script` subsection between "Quick usage" and "Virtual environment cache", with the text in Step 1.
- [ ] `PROGRESS.md`'s Next action names the merge and the 0.2.6 release as the owner's decision, and no line in it says the plan is unexecuted or the work unimplemented.
- [ ] `rg -n "not yet executed|Nothing is implemented" PROGRESS.md docs/superpowers/specs/2026-11-28-launch-interpreter-design.md` prints nothing.
- [ ] No file under `src/` or `tests/` changes.
- [ ] `pixi run pytest -q` still ends `637 passed, 1 xfailed`.

**Verify:** `rg -n "not yet executed|Nothing is implemented" PROGRESS.md docs/superpowers/specs/2026-11-28-launch-interpreter-design.md` → no output

**Steps:**

- [ ] **Step 1: README**

In `README.md`, replace:

```markdown
`--help` for the full flag set (`--no-cache`, `--latest`,
`--reqs`, and others).

## Virtual environment cache
```

with:

```markdown
`--help` for the full flag set (`--no-cache`, `--latest`,
`--reqs`, and others).

### Which Python runs the script

- If you have activated a virtual environment (`VIRTUAL_ENV` is set) and it
  has every package the script needs, the script runs in that environment.
  If it lacks one, veny stops and asks you to deactivate it.
- Otherwise, if the script needs packages, it runs in a cached or newly
  built environment made from `python3` on your `PATH`.
- Otherwise it runs directly under `python3` from your `PATH`.

`python3` here is the first of `python3` and `python3.12` on `PATH` that is
Python 3.12 or later. Only when there is none does veny use the interpreter
it runs on itself. A `VIRTUAL_ENV` that names a folder with no Python in it
is ignored, with a warning.

## Virtual environment cache
```

- [ ] **Step 2: PROGRESS.md, Next action**

In `PROGRESS.md`, replace the paragraph that begins `**Next action:** **execute the plan` (the whole paragraph, up to the blank line after `off `main` at `b1befce`.`) with:

```markdown
**Next action:** **the owner decides on merging `launch-interpreter` and on
releasing 0.2.6** (`RELEASING.md`). All six tasks of
`docs/superpowers/plans/2026-11-28-launch-interpreter.md` are done on that
branch. veny now launches the script under the interpreter it checked it
against: an activated environment's Python when one is activated, otherwise
`python3` from `PATH`. A `VIRTUAL_ENV` that names no interpreter is ignored,
with a warning. The live check under a real tool install
(`scripts/launch_shapes.py`) ended `32 of 32 outcomes as expected`. Nothing
is merged, pushed or released.
```

- [ ] **Step 3: PROGRESS.md, the work's own block**

Replace the heading:

```markdown
### Which Python runs the script (2026-11-28): design approved, plan written, not yet executed
```

with:

```markdown
### Which Python runs the script (2026-11-28): implemented on branch `launch-interpreter`, not merged or released
```

In that block, replace:

```markdown
- Branch: `launch-interpreter`, off `main` at `b1befce`. It holds the
  design, the plan and nothing else.
- Plan: `docs/superpowers/plans/2026-11-28-launch-interpreter.md`, six
  tasks, none started. Task state is in the `.tasks.json` beside it.
```

with:

```markdown
- Branch: `launch-interpreter`, off `main` at `b1befce`. It holds the
  design, the plan and the plan's six tasks.
- Plan: `docs/superpowers/plans/2026-11-28-launch-interpreter.md`, all six
  tasks complete. The suite is 622 → 637 passed, with the one expected
  failure it already had (row 8 of the local-module rules); mypy is at 22.
- Live check: `scripts/launch_shapes.py` installs veny 0.2.5 and the
  branch's wheel as uv tools and runs seventeen shapes through both. It
  ended `32 of 32 outcomes as expected`. It needs the network and is not
  part of `pixi run test`.
- Release: not done. This would ship as 0.2.6; the bump, tag and release
  follow `RELEASING.md` when the owner asks. Run `scripts/launch_shapes.py`
  against the release wheel first.
```

- [ ] **Step 4: PROGRESS.md, two Gotchas and one Deferred item**

Add these two bullets as the last entries of the `## Gotchas` section, directly above the `## Deferred items` heading, with one blank line between the last bullet and the heading:

```markdown
- **veny keeps a script's last-used record beside the script, so two venys
  run on one script folder share an environment** (found 2026-11-28,
  planning the launch-interpreter work). A harness that ran 0.2.5 and a
  candidate build on the same scratch folder, each with its own `HOME`, saw
  the second "use existing virtual environment" from the first one's cache.
  That is the record working as designed, but it makes a side-by-side
  measurement lie. Give each veny under comparison its own copy of the
  script folder; `scripts/launch_shapes.py` does.
- **`/usr/local/bin/python3` in this container is a wrapper script, not an
  interpreter** (found 2026-11-28). Run from `/workspace` it gave the pixi
  environment's 3.13.14; run from a scratch folder it gave the system
  3.11.2. A measurement that puts `/usr/local/bin` on `PATH` and runs from a
  scratch folder therefore has a `python3` below veny's 3.12 floor, and veny
  falls back to its own interpreter. Put a real interpreter's folder first
  on `PATH` instead.
```

Add this bullet in the `## Deferred items` section, directly above the bullet that begins `- **What the local-module rules work leaves wrong**`:

```markdown
- **What the launch-interpreter work leaves wrong** (2026-11-28) is listed
  once, in the design's "Not fixed here"
  (`docs/superpowers/specs/2026-11-28-launch-interpreter-design.md`, five
  items). The one a user can meet is item 1: when an activated environment's
  Python is not the target interpreter, imports are still classified
  against the target. **No owner assigned.**
```

- [ ] **Step 5: The design doc's status**

In `docs/superpowers/specs/2026-11-28-launch-interpreter-design.md`, replace:

```markdown
decisions" at the end. Writing the plan amended three points, listed under
"Amendments made while planning". Nothing is implemented yet. Everything in
"Measurements" was run, on veny 0.2.5 from PyPI and on two scratch
prototypes.
```

with:

```markdown
decisions" at the end. Writing the plan amended three points, listed under
"Amendments made while planning". Implemented on branch `launch-interpreter`
by `docs/superpowers/plans/2026-11-28-launch-interpreter.md`; the live check
that plan adds ended `32 of 32 outcomes as expected`. Everything in
"Measurements" was run, on veny 0.2.5 from PyPI and on two scratch
prototypes.
```

- [ ] **Step 6: Check, run the gates and commit**

Run: `rg -n "not yet executed|Nothing is implemented" PROGRESS.md docs/superpowers/specs/2026-11-28-launch-interpreter-design.md`
Expected: no output.

Run: `pixi run pytest -q`
Expected: `637 passed, 1 xfailed`

```bash
pixi run ruff check .
pixi run ruff format --check .
pixi run pre-commit run --all-files
git add README.md PROGRESS.md docs/superpowers/specs/2026-11-28-launch-interpreter-design.md
git commit -m "docs: record the launch-interpreter work and say which Python runs the script

Co-Authored-By: Claude <noreply@anthropic.com>"
```

---

## What this plan leaves alone

- The version number, the tag and the release. This would ship as 0.2.6, when the owner asks.
- Merging or pushing `launch-interpreter`.
- Everything in the design's "Not fixed here".
- The scratch folder `.superpowers/scratch/2026-11-28-launch-interpreter/`, which holds the measuring script and prototypes from the design stage. `scripts/launch_shapes.py` replaces it for future runs; nothing in this plan reads it.

## Execution amendments

1. **Task 1's `NOT_YET` mark gained `raises=AssertionError`** (Task 1's fix
   round, `b2f5b72`). As written in Task 1, the strict mark took any
   exception for the expected failure, so a venv that failed to build, a
   timeout or a missing interpreter would have read as `4 xfailed`, though
   Task 1's Step 2 calls such a failure a broken test. All four red failures
   were `AssertionError`. Task 4's Step 6 then deleted a seven-line block, not
   the six lines it shows.
2. **Commit trailers name the model that made each commit** (`Claude Haiku
   5.5`, `Claude Sonnet 5.5`, `Claude Opus 5.5`), not the
   `Co-Authored-By: Claude <noreply@anthropic.com>` the Global Constraints
   give. The harness's attribution line changed after the plan was written.

