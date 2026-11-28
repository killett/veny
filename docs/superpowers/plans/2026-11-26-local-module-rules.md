# Local modules by Python's rules — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers-extended-cc:subagent-driven-development (recommended) or superpowers-extended-cc:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** veny skips installing a package for a name only when Python itself
would import that name from the user's own files, or when the interpreter
already provides it, however veny was started and whatever files an older
veny left behind.

**Architecture:** The pickle cache and the recursive walk of veny's own
`sys.path` are deleted. `PYTHONPATH` folders are handed to the scanner as
extra "hint" folders, which it already searches top-level only. The helper
interpreters veny starts with `python -c` (four, not the two this plan first
counted) get `PYTHONSAFEPATH=1`, so
the launch directory is no longer on their path, and the scanner learns to
recognise a folder without `__init__.py` so that such folders keep working.
Two log messages make the decisions visible. A differential test file runs
real veny against real Python and is written first.

**Tech Stack:** Python 3.12+, uv (>=0.9), pytest, pixi, ruff, mypy.

**Spec:** `docs/superpowers/specs/2026-11-26-local-module-rules-design.md`
— read it first. It holds the eight measured layouts ("rows"), the decision,
and the "Not fixed here" list this plan must not drift into fixing.

## Global Constraints

- **Branch:** `local-module-rules`, off `main` @ `13fb979`. It already carries
  the spec and this plan. Do not merge, push, bump the version or release:
  those are the owner's steps.
- **Edit repository files only with the Edit and Write tools.** Never change a
  tracked file with a shell command (`sed -i`, a heredoc, a Python one-liner).
  The owner uses `/rewind`, which cannot undo shell edits. Shell commands are
  for running things and for `git`.
- **Red/green TDD.** Every new test is run and seen to fail for the reason
  this plan states before the code that fixes it is written. A test that
  passes on today's code by design (a guard) is shown to bite by a mutation
  instead; each such case is spelled out in its task.
- **Mutations** are made with the Edit tool and undone with the Edit tool,
  then confirmed gone with `git diff -- <file>`. Never `git stash`, never
  `git checkout -- <path>`, never an investigative `git checkout <sha>`.
  Never test a copy of `src/` through `PYTHONPATH`: pixi activation
  overwrites it and silently tests the real source.
- **Strict expected failures.** Task 1 marks each differential case that
  today's veny gets wrong with `_not_yet("Task N")`, a strict `xfail`. The
  task that fixes a case removes that one line. A strict `xfail` that starts
  passing fails the suite, so a fix cannot land with its mark left on.
- **The gate before every commit**, run from `/workspace`:
  - `pixi run python -m ruff check .` → `All checks passed!`
  - `pixi run python -m ruff format --check .` → `… files already formatted`.
    If it names a file this plan created or changed, run
    `pixi run python -m ruff format <that file>` and nothing wider.
  - `pixi run python -m pytest -q` → the counts the task states.
  - `pixi run python -m pytest -q --cov` → the same counts (the owner's rule).
  - `pixi run python -m mypy .` → `Found 23 errors in 6 files` or fewer.
  - `pixi run pre-commit run --all-files` → every hook passes **except
    `mypy`**, which is the same whole-repo run and cannot pass on the 23
    existing errors. Do not run `pre-commit install`.
- **Baseline** on this branch: `501 passed`, mypy 23, ruff and format clean.
  Expected after each task: Task 1 `509 passed, 9 xfailed`; Task 2
  `517 passed, 9 xfailed`; Task 3 `516 passed, 6 xfailed`; Task 4
  `522 passed, 5 xfailed`; Task 5 `531 passed, 1 xfailed`; Task 6
  `536 passed, 1 xfailed`. The one that remains is row 8, which the spec
  leaves unfixed. (Tasks 5 and 6 amended during execution: Task 5 first said
  529 and Task 6 534. Task 5 gained two tests when its fix was widened from
  two helper interpreters to four; see "Execution amendments" at the end.)
- **The differential tests are real runs.** Each case starts a real
  interpreter and a real veny, which builds a throwaway venv with uv. They
  need `python3` and uv from the pixi environment, so run them through
  `pixi run`. The file adds about ten seconds to the suite.
- **A lone failure with "timed out" in its output** in a test that starts an
  interpreter is host load (`docs/hygiene-notes.md`). Re-run it.
- **Do not edit** `scripts/differential_*.py` or `scripts/wiring_sweep_*.py`.
  They are records of closed phases, pinned to old commits, and name
  `dict_of_custom_modules` on purpose.
- **Out of scope**, each recorded in the spec's "Not fixed here": reading more
  spellings of `sys.path` lines, running a script when PyPI has no package
  for a name, scanning the modules inside a folder without `__init__.py`,
  and row 8. If a step seems to need one of these, stop and ask.
- **Commits:** Conventional Commits, imperative mood, one per task, tests and
  code together, each message ending with
  `Co-Authored-By: Claude <noreply@anthropic.com>`.
- **PROGRESS.md after every task** (the project's durability rule). Its
  **Next action** paragraph starts `**Next action:** **Task 1 of` when this
  plan is committed. Each task's last step changes the number; Task 6
  rewrites the opening.

**User decisions (already made):**

- Part 2 of the spec is in: "1. in." (2026-11-26).
- `--rc` is removed outright, not kept as a flag that does nothing: "2. remove
  it."
- Leftover pickles are ignored silently, with no log line: "3. ignore them
  silently."
- Row 8, the stray file inside a package, is left for a follow-up: "4. leave
  it."
- The smaller scope was approved with "yes": no reading of further `sys.path`
  spellings, and veny still refuses a script when PyPI has no package for a
  name.
- The owner has converted every script that began with
  `import univ_defs_sys_path_script` to `import emmykit as ek`.

---

## File structure

| File | Change | Responsibility after this plan |
|---|---|---|
| `tests/test_local_module_rules.py` | create (Task 1) | Differential tests: real veny against real Python, one name per layout. |
| `tests/test_pythonpath_roots.py` | create (Task 2) | Unit tests of `pythonpath_roots`. |
| `src/veny/analysis/custom_modules.py` | add (Task 2), then replace (Task 3) | `is_standard_path` and `pythonpath_roots`. No cache, no walk. |
| `src/veny/pipeline.py` | Task 3, Task 6 | Seeds the scan with the `PYTHONPATH` folders; the report lists the user's own modules. |
| `src/veny/cli.py` | Task 3 | `--rc` gone. |
| `src/veny/analysis/scan_state.py` | Task 3 | Docstring only. |
| `src/veny/analysis/imports.py` | Task 4, Task 6 | `process_import` recognises a folder without `__init__.py`; `SysPathVisitor` records statements it cannot read. |
| `src/veny/analysis/scan.py` | Task 4, Task 6 | No error for a bare folder; a warning per unreadable `sys.path` statement. |
| `src/veny/helper_env.py` | create (Task 5, fix round) | `helper_environ`, the environment for every helper interpreter. |
| `src/veny/alias_index.py`, `src/veny/stdlib_index.py` | Task 5 | Their interpreter probes run with `helper_environ`. |
| `src/veny/verify.py`, `src/veny/cache_search.py` | Task 5 | The import check and the installed-versions probe run with `helper_environ`. |
| Existing tests, `README.md`, `PROGRESS.md` | as each task lists | |

---

### Task 1: Differential tests against the interpreter

**Goal:** A test file that builds fifteen layouts, asks a real interpreter
and a real veny run about one name in each, and requires the two answers to
agree, with every case today's veny gets wrong marked as a strict expected
failure that names the task which fixes it.

**Files:**
- Create: `tests/test_local_module_rules.py`
- Modify: `PROGRESS.md` — **Next action**, `Task 1 of` → `Task 2 of`

**Acceptance Criteria:**
- [ ] `pixi run python -m pytest tests/test_local_module_rules.py -q -rxX`
  ends with `8 passed, 9 xfailed`.
- [ ] With `--runxfail` the same file ends with `9 failed, 8 passed`, and each
  failure is the one Step 3's table lists.
- [ ] The full suite ends with `509 passed, 9 xfailed`.
- [ ] No file under `src/` is changed.

**Verify:** `pixi run python -m pytest tests/test_local_module_rules.py -q -rxX` → `8 passed, 9 xfailed`

**Steps:**

- [ ] **Step 1: Create the test file**

Write `tests/test_local_module_rules.py` with exactly this content:

```python
"""veny's "nothing to install for this name" verdict, checked against Python itself.

Every layout below is built in a temporary directory and judged twice. A real
interpreter is asked whether its import system finds the name inside the
layout. A real veny run, started the way a user starts it, is asked whether it
would install a package for the name. The two answers must agree: veny may
skip an install only for a name Python really finds in the user's own files.

Nothing is stubbed. The layouts differ in exactly the things that have fooled
veny before -- a stale cache file, a file that merely shares a name, the
directory veny happens to be started from -- so a fake of any of them would
only prove the fake. See
docs/superpowers/specs/2026-11-26-local-module-rules-design.md for the
measurements each row comes from.
"""

import ast
import dataclasses
import json
import os
import pickle
import re
import subprocess
import sys
from pathlib import Path

import emmykit as ek
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "src"

# What a console-script launcher amounts to: a file in a folder of its own
# that imports veny and calls main(). Python puts that folder, not the
# directory veny was started from, first on veny's own sys.path.
LAUNCHER = "import sys\n\nfrom veny.cli import main\n\nsys.exit(main())\n"

# Appended to a layout's prelude and run by a real interpreter from a file
# beside the script, so sys.path is what the script itself would see.
ORACLE = """
import importlib.util
import json
import os

ROOT = os.path.realpath({root!r})


def _inside(path):
    return os.path.realpath(path).startswith(ROOT + os.sep)


def _holds_python(folder):
    for _, _, files in os.walk(folder):
        if any(name.endswith(".py") for name in files):
            return True
    return False


spec = importlib.util.find_spec({name!r})
if spec is None:
    found = False
elif spec.origin not in (None, "namespace"):
    found = _inside(spec.origin)
else:
    # A folder without __init__.py: Python accepts any directory as a
    # namespace package, so it only counts when it holds Python files.
    found = any(
        _inside(folder) and _holds_python(folder)
        for folder in spec.submodule_search_locations or []
    )
print(json.dumps(found))
"""


@dataclasses.dataclass(frozen=True)
class Layout:
    """One arrangement of files and how veny is started in it.

    Text in `files` and `prelude` may contain `{root}`, which is replaced by
    the layout's absolute path.

    Attributes:
        files: Path relative to the layout root -> the file's text.
        script: The script veny is asked to run, relative to the root.
        statement: The import statement the script ends with.
        name: The top-level name whose verdict is compared.
        python_finds_it: Whether Python finds `name` in the layout. Pinned by
            hand and checked against the interpreter, so a broken oracle
            cannot quietly agree with a broken veny.
        launch_dir: The directory veny is started from, relative to the root.
        prelude: Lines the script runs before the import statement.
        pythonpath: PYTHONPATH folders, relative to the root.
        old_pickle: Name -> path relative to the root, written into the
            launch directory as a custom-module pickle from an older veny.
        must_not_appear: Files, relative to the root, that only exist if
            something executed a file it had no business executing.
    """

    files: dict[str, str]
    script: str
    statement: str
    name: str
    python_finds_it: bool
    launch_dir: str
    prelude: tuple[str, ...] = ()
    pythonpath: tuple[str, ...] = ()
    old_pickle: dict[str, str] = dataclasses.field(default_factory=dict)
    must_not_appear: tuple[str, ...] = ()


def _build(layout: Layout, root: Path) -> Path:
    """Write the layout under root and return the script's path."""
    for relative, text in layout.files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text.replace("{root}", os.fspath(root)))
    launch_dir = root / layout.launch_dir
    launch_dir.mkdir(parents=True, exist_ok=True)
    if layout.old_pickle:
        # The name an older veny gave its cache: host name, then a timestamp.
        cache = launch_dir / (
            f".veny_custom_modules_{ek.COMPUTER_NAME}_20250301-101500.pkl"
        )
        cache.write_bytes(
            pickle.dumps({k: root / v for k, v in layout.old_pickle.items()})
        )
    script = root / layout.script
    script.parent.mkdir(parents=True, exist_ok=True)
    lines = [line.replace("{root}", os.fspath(root)) for line in layout.prelude]
    script.write_text("\n".join([*lines, layout.statement]) + "\n")
    return script


def _environment(layout: Layout, root: Path, *extra_pythonpath: Path) -> dict[str, str]:
    """The child's environment: this layout's PYTHONPATH and nothing inherited."""
    entries = [*extra_pythonpath, *(root / entry for entry in layout.pythonpath)]
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"PYTHONPATH", "PYTHONSAFEPATH"}
    }
    if entries:
        env["PYTHONPATH"] = os.pathsep.join(os.fspath(entry) for entry in entries)
    return env


def _python_finds_it(layout: Layout, root: Path, script: Path) -> bool:
    """Ask a real interpreter whether it finds the name inside the layout."""
    oracle = script.parent / "veny_test_oracle.py"
    lines = [line.replace("{root}", os.fspath(root)) for line in layout.prelude]
    oracle.write_text(
        "\n".join(lines) + ORACLE.format(root=os.fspath(root), name=layout.name)
    )
    try:
        result = subprocess.run(
            [sys.executable, os.fspath(oracle)],
            cwd=root / layout.launch_dir,
            env=_environment(layout, root),
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
    finally:
        oracle.unlink()
    return bool(json.loads(result.stdout))


def _veny_skips_the_install(
    layout: Layout, root: Path, script: Path, home: Path, how: str
) -> tuple[bool, str]:
    """Run veny for real and report whether it would install nothing for the name.

    Returns:
        The verdict, and veny's output for the assertion message.
    """
    if how == "command":
        launcher = home / "bin" / "veny"
        launcher.parent.mkdir(parents=True, exist_ok=True)
        launcher.write_text(LAUNCHER)
        command = [sys.executable, os.fspath(launcher)]
    else:
        command = [sys.executable, "-m", "veny"]
    env = _environment(layout, root, SRC)
    env["HOME"] = os.fspath(home)
    # veny builds its probe environment on the first python3 on PATH; make
    # that the interpreter running this test.
    env["PATH"] = os.pathsep.join(
        [os.fspath(Path(sys.executable).parent), env.get("PATH", "")]
    )
    result = subprocess.run(
        [*command, "--justprint", "--offline", os.fspath(script)],
        cwd=root / layout.launch_dir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    output = result.stdout + result.stderr
    match = re.search(r"Uninstalled imports: (\[.*\])", output)
    assert match is not None, output
    return layout.name not in ast.literal_eval(match.group(1)), output


BESIDE_THE_SCRIPT = Layout(
    files={"proj/zzbeside.py": "X = 1\n"},
    script="proj/run.py",
    statement="import zzbeside",
    name="zzbeside",
    python_finds_it=True,
    launch_dir="proj",
)
PACKAGE_BESIDE_THE_SCRIPT = Layout(
    files={"proj/zzpkg/__init__.py": "X = 1\n"},
    script="proj/run.py",
    statement="import zzpkg",
    name="zzpkg",
    python_finds_it=True,
    launch_dir="proj",
)
BARE_FOLDER_BESIDE_THE_SCRIPT = Layout(
    files={"proj/zzns/mod.py": "X = 1\n"},
    script="proj/run.py",
    statement="from zzns import mod",
    name="zzns",
    python_finds_it=True,
    launch_dir="proj",
)
BARE_FOLDER_STARTED_ELSEWHERE = dataclasses.replace(
    BARE_FOLDER_BESIDE_THE_SCRIPT, launch_dir="elsewhere"
)
TOP_OF_A_PYTHONPATH_FOLDER = Layout(
    files={"pp/zzpp.py": "X = 1\n"},
    script="proj/run.py",
    statement="import zzpp",
    name="zzpp",
    python_finds_it=True,
    launch_dir="proj",
    pythonpath=("pp",),
)
QUOTED_PATH_IN_THE_SCRIPT = Layout(
    files={"lib/zzlib.py": "X = 1\n"},
    script="proj/run.py",
    prelude=("import sys", 'sys.path.append("{root}/lib")'),
    statement="import zzlib",
    name="zzlib",
    python_finds_it=True,
    launch_dir="proj",
)
QUOTED_PATH_IN_A_HELPER = Layout(
    files={
        "lib/zzhelped.py": "X = 1\n",
        "proj/setpath.py": 'import sys\n\nsys.path.append("{root}/lib")\n',
    },
    script="proj/run.py",
    prelude=("import setpath",),
    statement="import zzhelped",
    name="zzhelped",
    python_finds_it=True,
    launch_dir="proj",
)
OLD_PICKLE_NAMES_A_STRAY = Layout(
    files={"oldstuff/zzpickled.py": "# unrelated\n"},
    script="proj/run.py",
    statement="import zzpickled",
    name="zzpickled",
    python_finds_it=False,
    launch_dir="proj",
    old_pickle={"zzpickled": "oldstuff/zzpickled.py"},
)
STRAY_BELOW_A_PYTHONPATH_FOLDER = Layout(
    files={"pp/deep/older/zzdeep.py": "# unrelated\n"},
    script="proj/run.py",
    statement="import zzdeep",
    name="zzdeep",
    python_finds_it=False,
    launch_dir="proj",
    pythonpath=("pp",),
)
STRAY_BELOW_THE_LAUNCH_DIRECTORY = Layout(
    files={"proj/sub/old/zzbelow.py": "# unrelated\n"},
    script="proj/run.py",
    statement="import zzbelow",
    name="zzbelow",
    python_finds_it=False,
    launch_dir="proj",
)
STRAY_IN_THE_LAUNCH_DIRECTORY = Layout(
    files={"launch/zzstray.py": "# unrelated\n"},
    script="scripts/run.py",
    statement="import zzstray",
    name="zzstray",
    python_finds_it=False,
    launch_dir="launch",
)
DATA_FOLDER_BESIDE_THE_SCRIPT = Layout(
    files={"proj/zzdata/notes.txt": "not python\n"},
    script="proj/run.py",
    statement="import zzdata",
    name="zzdata",
    python_finds_it=False,
    launch_dir="proj",
)
LAUNCH_DIRECTORY_FILE_WITH_A_SIDE_EFFECT = Layout(
    files={"launch/zzside.py": 'open("EXECUTED.txt", "w").write("x")\n'},
    script="scripts/run.py",
    statement="import zzside",
    name="zzside",
    python_finds_it=False,
    launch_dir="launch",
    must_not_appear=("launch/EXECUTED.txt",),
)
LAUNCH_DIRECTORY_FILE_NAMED_JSON = Layout(
    files={"launch/json.py": 'open("JSON_EXECUTED.txt", "w").write("x")\n'},
    script="scripts/run.py",
    statement="import zzwanted",
    name="zzwanted",
    python_finds_it=False,
    launch_dir="launch",
    must_not_appear=("launch/JSON_EXECUTED.txt",),
)
SIBLING_INSIDE_A_PACKAGE = Layout(
    files={
        "proj/pkg/__init__.py": "",
        "proj/pkg/mod.py": "import zzsibling\n",
        "proj/pkg/zzsibling.py": "# unrelated\n",
    },
    script="proj/run.py",
    statement="import pkg.mod",
    name="zzsibling",
    python_finds_it=False,
    launch_dir="proj",
)


def _not_yet(task: str) -> pytest.MarkDecorator:
    """Mark a row that today's veny gets wrong and a named task fixes."""
    return pytest.mark.xfail(strict=True, reason=f"fixed by {task}")


CASES = [
    pytest.param(BESIDE_THE_SCRIPT, "command", id="beside-the-script"),
    pytest.param(PACKAGE_BESIDE_THE_SCRIPT, "command", id="package-beside-the-script"),
    pytest.param(
        BARE_FOLDER_BESIDE_THE_SCRIPT, "command", id="bare-folder-beside-the-script"
    ),
    pytest.param(
        BARE_FOLDER_STARTED_ELSEWHERE,
        "command",
        id="bare-folder-started-elsewhere",
        marks=_not_yet("Task 4"),
    ),
    pytest.param(TOP_OF_A_PYTHONPATH_FOLDER, "command", id="top-of-pythonpath"),
    pytest.param(TOP_OF_A_PYTHONPATH_FOLDER, "module", id="top-of-pythonpath-m"),
    pytest.param(QUOTED_PATH_IN_THE_SCRIPT, "command", id="quoted-path-in-script"),
    pytest.param(QUOTED_PATH_IN_A_HELPER, "command", id="quoted-path-in-helper"),
    pytest.param(
        OLD_PICKLE_NAMES_A_STRAY,
        "command",
        id="row1-old-pickle",
        marks=_not_yet("Task 3"),
    ),
    pytest.param(
        STRAY_BELOW_A_PYTHONPATH_FOLDER,
        "command",
        id="row2-stray-below-pythonpath",
        marks=_not_yet("Task 3"),
    ),
    pytest.param(
        STRAY_BELOW_THE_LAUNCH_DIRECTORY,
        "module",
        id="row3-stray-below-launch-dir-m",
        marks=_not_yet("Task 3"),
    ),
    pytest.param(
        STRAY_BELOW_THE_LAUNCH_DIRECTORY, "command", id="row3-control-command"
    ),
    pytest.param(
        STRAY_IN_THE_LAUNCH_DIRECTORY,
        "command",
        id="row4-stray-in-launch-dir",
        marks=_not_yet("Task 5"),
    ),
    pytest.param(
        DATA_FOLDER_BESIDE_THE_SCRIPT,
        "command",
        id="row5-data-folder",
        marks=_not_yet("Task 5"),
    ),
    pytest.param(
        LAUNCH_DIRECTORY_FILE_WITH_A_SIDE_EFFECT,
        "command",
        id="row6-side-effect",
        marks=_not_yet("Task 5"),
    ),
    pytest.param(
        LAUNCH_DIRECTORY_FILE_NAMED_JSON,
        "command",
        id="row7-json-py",
        marks=_not_yet("Task 5"),
    ),
    pytest.param(
        SIBLING_INSIDE_A_PACKAGE,
        "command",
        id="row8-sibling-inside-a-package",
        marks=pytest.mark.xfail(
            strict=True,
            reason="not fixed: the design's 'Not fixed here' item 1",
        ),
    ),
]


@pytest.mark.parametrize(("layout", "how"), CASES)
def test_veny_skips_an_install_only_for_a_name_python_finds_in_the_layout(
    layout: Layout, how: str, tmp_path: Path
) -> None:
    """veny's verdict on one name must match the interpreter's.

    Behaviour under test: the whole decision that a name needs no package --
    the scan for the user's own modules and the check for what is already
    importable -- in a real run started as the `veny` command or as
    `python -m veny`.

    Concrete bugs this catches: trusting a cache file an older veny left
    behind; treating a file or folder as the user's module because it shares
    a name, wherever it sits; letting the directory veny is started from
    answer "is it installed?"; and executing a file from that directory while
    working the answer out. Each makes veny skip an install the script needs,
    and the script then dies on its first import.

    Expected values: `python_finds_it` is pinned by hand per layout and then
    checked against importlib.util.find_spec in a real interpreter, so the
    expectation never comes from veny's own code.
    """
    root = tmp_path / "layout"
    script = _build(layout, root)

    python_finds_it = _python_finds_it(layout, root, script)
    assert python_finds_it is layout.python_finds_it

    skipped, output = _veny_skips_the_install(
        layout, root, script, tmp_path / "home", how
    )

    assert skipped is python_finds_it, output
    for relative in layout.must_not_appear:
        assert not (root / relative).exists(), f"{relative} was executed\n{output}"
```

- [ ] **Step 2: Run it**

Run: `pixi run python -m pytest tests/test_local_module_rules.py -q -rxX`
Expected: `8 passed, 9 xfailed`. Eight of the nine `XFAIL` lines read
`fixed by Task 3`, `Task 4` or `Task 5`; the ninth reads `not fixed: the
design's 'Not fixed here' item 1`. No `XPASS`.

- [ ] **Step 3: See that each expected failure fails for its own reason**

An `xfail` hides *why* a test failed, so look once.

Run: `pixi run python -m pytest tests/test_local_module_rules.py -q --runxfail`
Expected: `9 failed, 8 passed`, with these assertion lines:

| Case id | The failing assertion shows |
|---|---|
| `bare-folder-started-elsewhere` | `assert False is True` (veny would install; Python finds the folder) |
| `row1-old-pickle` | `assert True is False` |
| `row2-stray-below-pythonpath` | `assert True is False` |
| `row3-stray-below-launch-dir-m` | `assert True is False` |
| `row4-stray-in-launch-dir` | `assert True is False` |
| `row5-data-folder` | `assert True is False` |
| `row6-side-effect` | `assert True is False` |
| `row7-json-py` | `launch/JSON_EXECUTED.txt was executed` |
| `row8-sibling-inside-a-package` | `assert True is False` |

`True is False` means veny skips the install and Python does not find the
name. If any case fails differently (a missing `Uninstalled imports:` line,
an oracle error), stop: the harness is wrong, not veny.

- [ ] **Step 4: Run the gate**

Run every command in "The gate before every commit".
Expected: `509 passed, 9 xfailed`; ruff and format clean; mypy 23.

- [ ] **Step 5: Update PROGRESS.md and commit**

In `PROGRESS.md`, change `**Next action:** **Task 1 of` to
`**Next action:** **Task 2 of`.

```bash
git add tests/test_local_module_rules.py PROGRESS.md
git commit -F - <<'EOF'
test: compare veny's local-module verdict with the interpreter's

Seventeen real runs over fifteen layouts. The eight cases veny gets wrong
today are strict expected failures naming the task that fixes each; one
more names the gap the design leaves open.

Co-Authored-By: Claude <noreply@anthropic.com>
EOF
```

---

### Task 2: `pythonpath_roots`

**Goal:** A function that returns the `PYTHONPATH` folders which may hold the
user's own modules, read from an environment mapping and resolved the way
Python resolves them, without touching veny's own `sys.path`.

**Files:**
- Create: `tests/test_pythonpath_roots.py`
- Modify: `src/veny/analysis/custom_modules.py` — one import, and one new
  function after `is_standard_path`. Nothing else in the file changes yet.
- Modify: `PROGRESS.md` — **Next action**, `Task 2 of` → `Task 3 of`

**Acceptance Criteria:**
- [ ] `tests/test_pythonpath_roots.py` has eight tests, all failing before the
  function exists with `AttributeError: module 'veny.analysis.custom_modules'
  has no attribute 'pythonpath_roots'`, and all passing after.
- [ ] `dict_of_custom_modules` and every existing test are untouched.
- [ ] The full suite ends with `517 passed, 9 xfailed`.

**Verify:** `pixi run python -m pytest tests/test_pythonpath_roots.py -q` → `8 passed`

**Steps:**

- [ ] **Step 1: Write the failing tests**

Write `tests/test_pythonpath_roots.py` with exactly this content:

```python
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
    first.mkdir()
    second.mkdir()
    (tmp_path / "a_file").write_text("")
    value = os.pathsep.join(
        os.fspath(entry)
        for entry in (second, first, tmp_path / "missing", second, tmp_path / "a_file")
    )

    assert _roots(tmp_path / "elsewhere", value) == [second, first]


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
```

- [ ] **Step 2: Run them and see them fail**

Run: `pixi run python -m pytest tests/test_pythonpath_roots.py -q`
Expected: `8 failed`, each with `AttributeError: module
'veny.analysis.custom_modules' has no attribute 'pythonpath_roots'`.

- [ ] **Step 3: Add the function**

In `src/veny/analysis/custom_modules.py`, change the imports:

```python
import sys
from functools import lru_cache
```

to:

```python
import sys
from collections.abc import Mapping
from functools import lru_cache
```

Then insert the function between `is_standard_path` and
`only_search_here_filename_boolean`. Replace:

```python
    return False


def only_search_here_filename_boolean(
```

with:

```python
    return False


def pythonpath_roots(settings: Settings, environ: Mapping[str, str]) -> list[Path]:
    """Return the PYTHONPATH folders that may hold the user's own modules.

    Python puts every PYTHONPATH entry on the script's sys.path, so a module
    at the top level of one of them is importable by the script. The scanner
    looks there the same way it looks in a folder the script adds itself:
    top level only.

    This replaced a recursive walk of veny's own sys.path and the pickle that
    cached it (through 0.2.4). That walk mapped every .py file at any depth
    to its bare name, so a stray `yaml.py` anywhere below a walked folder made
    veny skip installing PyYAML; and veny's own sys.path is not the
    script's. Nothing here reads veny's sys.path or any file an older veny
    left behind.

    Args:
        settings: The run's invariants; reads cwd, stay_out_list and
            search_above_this_dir.
        environ: The environment the script will inherit.

    Returns:
        Existing directories in PYTHONPATH order, each once. A relative entry
        is resolved against settings.cwd and an empty entry means settings.cwd
        itself, as Python treats them. Entries is_standard_path rejects are
        left out: a PYTHONPATH that points at a site-packages folder provides
        installed packages, which the import check answers for, not source to
        scan. With search_above_this_dir off, folders outside settings.cwd are
        left out too.
    """
    value = environ.get("PYTHONPATH", "")
    if not value:
        return []  # Unset and empty both mean "nothing", as they do to Python.
    roots: list[Path] = []
    for entry in value.split(os.pathsep):
        root = (settings.cwd / entry).resolve()
        if root in roots or not ek.safe_is_dir(root):
            continue
        if is_standard_path(settings, root):
            continue
        if not settings.search_above_this_dir and not root.is_relative_to(settings.cwd):
            continue
        roots.append(root)
    return roots


def only_search_here_filename_boolean(
```

`settings.cwd / entry` does all three jobs: an absolute entry replaces the
left side, a relative one is joined to it, and an empty one leaves it as it
is.

- [ ] **Step 4: Run them and see them pass**

Run: `pixi run python -m pytest tests/test_pythonpath_roots.py -q`
Expected: `8 passed`.

- [ ] **Step 5: Show the empty-value guard bites**

`test_no_pythonpath_means_no_folders` is the test most likely to pass for the
wrong reason. With the Edit tool, delete these two lines from
`pythonpath_roots`:

```python
    if not value:
        return []  # Unset and empty both mean "nothing", as they do to Python.
```

Run: `pixi run python -m pytest tests/test_pythonpath_roots.py -q`
Expected: `3 failed, 5 passed`. Both parametrised cases of
`test_no_pythonpath_means_no_folders` fail because the result is a list
holding the temporary directory, and so does
`test_venys_own_sys_path_is_not_consulted`, which also passes no
`PYTHONPATH`. (Corrected during execution, 2026-11-26: this plan first said
`2 failed, 6 passed`, a count that had been reasoned and never run.)

Put the two lines back with the Edit tool. Run `git diff --
src/veny/analysis/custom_modules.py` and confirm it shows only the import and
the function of Step 3. Re-run the file: `8 passed`.

- [ ] **Step 6: Run the gate**

Expected: `517 passed, 9 xfailed`; ruff and format clean; mypy 23.

- [ ] **Step 7: Update PROGRESS.md and commit**

Change `**Next action:** **Task 2 of` to `**Next action:** **Task 3 of`.

```bash
git add tests/test_pythonpath_roots.py src/veny/analysis/custom_modules.py PROGRESS.md
git commit -F - <<'EOF'
feat: find the PYTHONPATH folders that may hold the user's modules

pythonpath_roots reads an environment mapping, resolves entries as Python
does, and leaves out folders of installed packages. Nothing calls it yet.

Co-Authored-By: Claude <noreply@anthropic.com>
EOF
```

---

### Task 3: Replace the cache and the tree search

**Goal:** A run seeds its scan from `pythonpath_roots` instead of the pickle
cache and the recursive walk, both of which are deleted along with `--rc`, so
rows 1 to 3 of the spec pass.

**Files:**
- Modify: `src/veny/analysis/custom_modules.py` — replaced whole
- Modify: `src/veny/pipeline.py` — the `ImportScan(...)` construction in `run`
  (around lines 811-822) and two docstrings (around lines 122-126 and 271)
- Modify: `src/veny/cli.py` — `--no-cache` help (around line 111), the `--rc`
  argument (around lines 133-137)
- Modify: `src/veny/analysis/scan_state.py` — the `sys_path_hints` line of
  the docstring
- Test: `tests/test_local_module_rules.py` — three `marks=` lines removed
- Test: `tests/test_cli_entry_point.py`, `tests/test_wiring_4a.py`,
  `tests/test_wiring_4b.py`, `tests/test_state_values.py`,
  `tests/test_import_discovery.py`, `tests/conftest.py`,
  `tests/test_suite_isolation.py`
- Modify: `README.md` — the structure listing and "Upgrading from the alias
  install"
- Modify: `PROGRESS.md` — **Next action**, `Task 3 of` → `Task 4 of`

**Acceptance Criteria:**
- [ ] With the tests edited and the source untouched, exactly the eight tests
  in Step 3's table fail, each for the reason listed.
- [ ] After the source change the full suite ends with
  `516 passed, 6 xfailed`.
- [ ] `rg -n 'dict_of_custom_modules|use_cache|import pickle|pickle[.]' src/veny`
  prints nothing.
- [ ] `rg -n '"--rc"' src/veny` prints nothing, and `veny --rc` is rejected by
  argparse with status 2.
- [ ] `--blank-slate` still deletes leftover `.pkl` files: the filter in
  `pipeline.blank_slate` is unchanged.

**Verify:** `pixi run python -m pytest -q` → `516 passed, 6 xfailed`

**Steps:**

- [ ] **Step 1: Unmark rows 1 to 3**

In `tests/test_local_module_rules.py`, delete the line
`        marks=_not_yet("Task 3"),` from the three `pytest.param(...)` entries
whose ids are `row1-old-pickle`, `row2-stray-below-pythonpath` and
`row3-stray-below-launch-dir-m`. Leave each entry's other three lines and its
trailing commas as they are.

- [ ] **Step 2: Move the existing tests to the new call**

Seven test files stub or exercise `dict_of_custom_modules`. Make these edits.

**`tests/test_cli_entry_point.py`**

Remove the unused import. Change:

```python
import os
import pickle
import subprocess
```

to:

```python
import os
import subprocess
```

Replace the captured real function. Change:

```python
# Captured before any test can monkeypatch it, so a test that needs the real
# custom-module discovery (rather than the stub _drive_main installs) can put
# it back. Phase 3d left the Settings handed to this function unpinned
# precisely because nothing ever ran the real one.
_REAL_DICT_OF_CUSTOM_MODULES = custom_modules.dict_of_custom_modules
```

to:

```python
# Captured before any test can monkeypatch it, so a test that needs the real
# PYTHONPATH lookup (rather than the stub _drive_main installs) can put it
# back.
_REAL_PYTHONPATH_ROOTS = custom_modules.pythonpath_roots
```

Extend the retired-flag test. Change:

```python
    [["--alias", "veny"], ["--manual"]],
    ids=["alias", "manual"],
)
def test_retired_alias_flags_are_rejected(argv_tail, monkeypatch):
    # Catches: a half-applied deletion that leaves the flags registered on the
    # parser while the functions behind them are gone -- an AttributeError at
    # the moment the flag is typed, rather than a clean argparse rejection.
```

to:

```python
    [["--alias", "veny"], ["--manual"], ["--rc"]],
    ids=["alias", "manual", "rc"],
)
def test_retired_flags_are_rejected(argv_tail, monkeypatch):
    # Catches: a half-applied deletion that leaves the flags registered on the
    # parser while the functions behind them are gone -- an AttributeError at
    # the moment the flag is typed, rather than a clean argparse rejection.
    # --rc refreshed the custom-module cache, which no longer exists; accepting
    # it silently would tell a user their stale-cache problem had been handled.
```

Rename the stub in both places it appears (in `_drive_main`, and in the test
near the end of the file that sets `ek.find_python` to `lambda: None`).
Change, twice:

```python
        custom_modules, "dict_of_custom_modules", lambda settings, use_cache: {}
```

to:

```python
        custom_modules, "pythonpath_roots", lambda settings, environ: []
```

Delete the helper `_run_with_the_real_custom_module_scan` and the test
`test_main_lets_the_custom_module_scan_explain_an_empty_cache`: everything
from the line `def _run_with_the_real_custom_module_scan(monkeypatch,
tmp_path, workdir, argv):` up to, but not including, the line
`def _a_cache_hit(monkeypatch, tmp_path, argv, script_args=()):`. In their
place put this test, followed by two blank lines:

```python
def test_main_seeds_the_scan_with_this_runs_pythonpath_folders(monkeypatch, tmp_path):
    """The scan must start from this run's PYTHONPATH folders, resolved in this run's directory.

    Behaviour under test: the one call that joins PYTHONPATH to the scan,
    `ImportScan(sys_path_hints=set(pythonpath_roots(settings, os.environ)))`,
    with the real pythonpath_roots. Every other test that drives the run
    stubs that function out.

    Concrete bugs this catches: a bare `ImportScan()` loses the folders, so a
    module at the top of a PYTHONPATH folder is sent to PyPI as if it were a
    package; a Settings with the wrong `cwd` resolves the relative entry
    against some other directory and finds nothing; an environment other than
    the process's own (an empty mapping, say) sees no PYTHONPATH at all.

    Expected value: the entry is relative on purpose. Only this run's working
    directory turns "pp" into the folder created below.
    """
    workdir = tmp_path / "work"
    (workdir / "pp").mkdir(parents=True)
    _drive_main(
        monkeypatch, tmp_path, ["--justprint"], uninstalled=set(), all_imports={"os"}
    )
    monkeypatch.setattr(custom_modules, "pythonpath_roots", _REAL_PYTHONPATH_ROOTS)
    monkeypatch.chdir(workdir)
    monkeypatch.setenv("PYTHONPATH", "pp")
    stubbed_list_packages = pipeline.list_packages
    scans = []

    def keep_the_scan(settings, scan, target, **kwargs):
        scans.append(scan)
        return stubbed_list_packages(settings, scan, target, **kwargs)

    monkeypatch.setattr(pipeline, "list_packages", keep_the_scan)

    cli.main()

    assert [scan.sys_path_hints for scan in scans] == [{(workdir / "pp").resolve()}]
```

**`tests/test_wiring_4a.py`**

`pytest` is no longer used once the parametrised test below is gone. Change:

```python
import emmykit as ek
import pytest
```

to:

```python
import emmykit as ek
```

Replace the two recording stubs with one. Change:

```python
def _recording_walk(seen: list[Any]) -> Any:
    """A dict_of_custom_modules stub that records the Settings it was given."""

    def walk(settings: Any, **kwargs: Any) -> dict[str, Any]:
        seen.append(settings)
        return {}

    return walk


def _recording_use_cache(seen: list[Any]) -> Any:
    """A dict_of_custom_modules stub that records the use_cache it was given."""

    def walk(settings: Any, *, use_cache: bool) -> dict[str, Any]:
        seen.append(use_cache)
        return {}

    return walk
```

to:

```python
def _recording_roots(seen: list[Any]) -> Any:
    """A pythonpath_roots stub that records the Settings it was given."""

    def roots(settings: Any, environ: Any) -> list[Path]:
        seen.append(settings)
        return []

    return roots
```

In `_a_run`, change:

```python
    monkeypatch.setattr(
        custom_modules, "dict_of_custom_modules", lambda settings, **kwargs: {}
    )
    return script
```

to:

```python
    monkeypatch.setattr(
        custom_modules, "pythonpath_roots", lambda settings, environ: []
    )
    return script
```

In `test_the_run_hands_list_packages_the_scan_it_seeded`, change:

```python
    Behaviour under test: the call site that joins the custom-module walk to
    the scan.

    Concrete bug this catches: a fresh ImportScan here throws away the
    custom-module dict dict_of_custom_modules just built, so every local
    module looks like a PyPI package and veny tries to pip install the user's
    own files. A fresh alias index loses the run's resolutions. Measured by
    substitution 2026-08-21: scan, aliases, args and is_stdlib could each be
    replaced with a default and the suite stayed green.
    """
    _a_run(monkeypatch, tmp_path)
    monkeypatch.setattr(
        custom_modules,
        "dict_of_custom_modules",
        lambda settings, **kwargs: {"seeded_module": tmp_path / "seeded_module.py"},
    )
```

to:

```python
    Behaviour under test: the call site that joins the PYTHONPATH lookup to
    the scan.

    Concrete bug this catches: a fresh ImportScan here throws away the
    folders pythonpath_roots just found, so a module at the top of a
    PYTHONPATH folder looks like a PyPI package and veny tries to pip install
    the user's own file. A fresh alias index loses the run's resolutions.
    Measured by substitution 2026-08-21: scan, aliases, args and is_stdlib
    could each be replaced with a default and the suite stayed green.
    """
    _a_run(monkeypatch, tmp_path)
    monkeypatch.setattr(
        custom_modules,
        "pythonpath_roots",
        lambda settings, environ: [tmp_path / "seeded_folder"],
    )
```

and, in the same test, change:

```python
    # The seeded scan, not a fresh one: the custom-module dict is in it.
    assert call["scan"].custom_modules == {
        "seeded_module": tmp_path / "seeded_module.py"
    }
```

to:

```python
    # The seeded scan, not a fresh one: the PYTHONPATH folder is in it.
    assert call["scan"].sys_path_hints == {tmp_path / "seeded_folder"}
```

In `test_cli_builds_the_settings_from_the_shipped_defaults`, change:

```python
    Concrete bug this catches: an empty stay_out_list makes the custom-module
    walk descend into every cached venv under ~/veny and report each package
    it finds as an import of the user's project; an empty known_bad_imports
```

to:

```python
    Concrete bug this catches: an empty stay_out_list lets a PYTHONPATH entry
    inside a cached venv under ~/veny be scanned as the user's own source, so
    every package in it is read as a module of the user's project; an empty
    known_bad_imports
```

and change:

```python
    monkeypatch.setattr(
        custom_modules,
        "dict_of_custom_modules",
        _recording_walk(seen),
    )
```

to:

```python
    monkeypatch.setattr(
        custom_modules,
        "pythonpath_roots",
        _recording_roots(seen),
    )
```

Delete two whole tests: `test_either_refresh_flag_turns_the_custom_module_
cache_off`, including its decorator `@pytest.mark.parametrize("flag", ["rc",
"no_cache"])`, and `test_the_custom_module_cache_is_on_when_neither_flag_is_
given`. The expression they pinned no longer exists. Afterwards the test
`test_the_saved_record_carries_the_venv_the_run_actually_used` follows
directly after the `_probe_venv` test that ends `assert seen ==
["the-runs-own-python"]`. Their successors are the `rc` case added above, the
seeding test added above, and differential rows 1 to 3.

**`tests/test_state_values.py`**

In `test_the_run_builds_exactly_one_settings`, change:

```python
    """One Settings object must serve the custom-module walk and the scan.
```

to:

```python
    """One Settings object must serve the PYTHONPATH lookup and the scan.
```

and change:

```python
    def record_walk(settings: object, **kwargs: object) -> dict[str, Path]:
        seen.append(settings)
        return {}

    monkeypatch.setattr(custom_modules, "dict_of_custom_modules", record_walk)
```

to:

```python
    def record_roots(settings: object, environ: object) -> list[Path]:
        seen.append(settings)
        return []

    monkeypatch.setattr(custom_modules, "pythonpath_roots", record_roots)
```

**`tests/test_wiring_4b.py`**

Change:

```python
        custom_modules, "dict_of_custom_modules", lambda settings, **kwargs: {}
```

to:

```python
        custom_modules, "pythonpath_roots", lambda settings, environ: []
```

**`tests/test_import_discovery.py`**

Delete the whole test `test_a_pickle_of_string_paths_loads_as_paths`,
including its `@pytest.mark.parametrize("timestamp", ...)` decorator: from the
decorator's first line up to, but not including, `def _scan(script: Path,
custom_modules: dict[str, Path]) -> ImportScan:`. Its successor is
differential row 1.

Three imports are then unused. Change:

```python
import os
import pickle
import sys
from pathlib import Path

import emmykit as ek
import pytest

from veny import alias_index, cli, pipeline, state, stdlib_index
from veny import settings as settings_module
from veny.analysis import custom_modules
from veny.analysis.scan_state import ImportScan
```

to:

```python
import os
import sys
from pathlib import Path

import pytest

from veny import alias_index, cli, pipeline, state, stdlib_index
from veny import settings as settings_module
from veny.analysis.scan_state import ImportScan
```

In `_scan`'s docstring, change:

```python
        custom_modules: Local module name to file path, as the run would
                        supply -- the seeding the scanner reads to tell a
                        local module from a PyPI package.
```

to:

```python
        custom_modules: Local module name to file path, already known
                        before the scan starts.
```

In `test_a_prepopulated_custom_module_outside_the_script_dir_is_recognized`,
change:

```python
    """scan.custom_modules is seeded before the scan is ever reached.

    dict_of_custom_modules() populates scan.custom_modules before
    list_packages() reaches find_imports_in_script -- the scanner must see
    that prior state from its very first call. faraway.py lives outside the
```

to:

```python
    """An entry already in scan.custom_modules is honoured from the first call.

    The collector writes such entries itself when a script loads a module by
    path (importlib.util.spec_from_file_location), so the scanner must see
    prior state from its very first call. faraway.py lives outside the
```

In `test_the_scan_list_packages_is_handed_is_the_one_it_fills` (added during
execution, 2026-11-26: this plan first missed this docstring), change:

```python
    Concrete bug this catches: constructing a fresh ImportScan inside
    list_packages instead of threading the seeded one through. The scanner
    resolves a local import by looking the name up in scan.custom_modules,
    which dict_of_custom_modules filled before list_packages was ever
    reached; an empty dict makes every local module look like a PyPI package,
    so veny tries to pip install the user's own file. Expected values
    obtained by construction: one local helper, one real import.
```

to:

```python
    Concrete bug this catches: constructing a fresh ImportScan inside
    list_packages instead of threading the seeded one through. The run seeds
    the scan before list_packages is ever reached -- with the PYTHONPATH
    folders the scanner searches for local modules -- and a fresh one drops
    that seeding, so a local module looks like a PyPI package and veny tries
    to pip install the user's own file. Expected values obtained by
    construction: one local helper, one real import.
```

**`tests/conftest.py`**

Change:

```python
    veny keeps its state under Path.home() / "veny" -- venvs, the alias cache,
    the user's module_aliases.toml -- and dict_of_custom_modules writes its
    pickle into the working directory. Any test that drives a run without
```

to:

```python
    veny keeps its state under Path.home() / "veny" -- venvs, the alias cache,
    the user's module_aliases.toml -- and its logging writes a logs/ folder
    into the working directory. Any test that drives a run without
```

**`tests/test_suite_isolation.py`**

Change:

```python
    A bug that would make this fail: dict_of_custom_modules writes its
    .veny_custom_modules_*.pkl into the process's working directory, so a
    test that drives a run from the repository root leaves one there.
```

to:

```python
    A bug that would make this fail: veny's logging writes
    logs/.veny-log-* under the process's working directory, so a test that
    drives a run from the repository root leaves files there.
```

- [ ] **Step 3: Run the edited tests and see the right eight fail**

The source is still unchanged, so `dict_of_custom_modules` still runs for
real in every driven test. This run is slow (about 30 seconds).

Run:

```bash
pixi run python -m pytest -q tests/test_cli_entry_point.py \
  tests/test_wiring_4a.py tests/test_wiring_4b.py \
  tests/test_state_values.py tests/test_local_module_rules.py
```

Expected: `8 failed`, and exactly these:

| Test | Fails with |
|---|---|
| `test_retired_flags_are_rejected[rc]` | `Failed: DID NOT RAISE SystemExit` |
| `test_main_seeds_the_scan_with_this_runs_pythonpath_folders` | `assert [set()] == [{PosixPath('…/work/pp')}]` |
| `test_the_run_hands_list_packages_the_scan_it_seeded` | `assert set() == {PosixPath('…/seeded_folder')}` |
| `test_cli_builds_the_settings_from_the_shipped_defaults` | `assert 0 == 1` (the stub was never called) |
| `test_the_run_builds_exactly_one_settings` | `assert 1 == 2` |
| `…[row1-old-pickle]` | `assert True is False` |
| `…[row2-stray-below-pythonpath]` | `assert True is False` |
| `…[row3-stray-below-launch-dir-m]` | `assert True is False` |

- [ ] **Step 4: Replace `custom_modules.py`**

Write `src/veny/analysis/custom_modules.py` with exactly this content. It
keeps `is_standard_path` and `pythonpath_roots` unchanged and drops
everything else.

```python
"""Find the folders, beyond a script's own, that hold the user's modules."""

import os
from collections.abc import Mapping
from pathlib import Path

import emmykit as ek

from ..settings import Settings

STANDARD_LIB_PATHS: tuple[Path, ...] = (
    Path("/") / "usr" / "lib",
    Path("/") / "usr" / "local" / "lib",
    Path("/") / "usr" / "lib64",
    Path("/") / "usr" / "local" / "lib64",
)

STANDARD_LIB_NAMES: tuple[str, ...] = ("lib", "lib64")


def is_standard_path(settings: Settings, path: str | os.PathLike[str]) -> bool:
    """Check if the given path is a standard system path or part of a virtual environment."""
    p = ek.ensure_path(path)
    # Check if path is inside standard system paths
    for std_path in STANDARD_LIB_PATHS:
        if p.is_relative_to(std_path):  # Python 3.9+
            return True
    # Check if path contains anything in stay_out_list
    p_str = os.fspath(p)
    if any(s in p_str for s in settings.stay_out_list):
        return True
    # Check for Virtualenv-style paths:
    # .../lib/python*/site-packages or .../lib64/python*/site-packages
    if "site-packages" in p_str:
        parts = p.parts
        for i in range(len(parts) - 1):
            comp = parts[i]
            if comp in STANDARD_LIB_NAMES:
                nxt = parts[i + 1]
                if nxt.startswith("python"):  # also matches "python"
                    return True
    return False


def pythonpath_roots(settings: Settings, environ: Mapping[str, str]) -> list[Path]:
    """Return the PYTHONPATH folders that may hold the user's own modules.

    Python puts every PYTHONPATH entry on the script's sys.path, so a module
    at the top level of one of them is importable by the script. The scanner
    looks there the same way it looks in a folder the script adds itself:
    top level only.

    This replaced a recursive walk of veny's own sys.path and the pickle that
    cached it (through 0.2.4). That walk mapped every .py file at any depth
    to its bare name, so a stray `yaml.py` anywhere below a walked folder made
    veny skip installing PyYAML; and veny's own sys.path is not the
    script's. Nothing here reads veny's sys.path or any file an older veny
    left behind.

    Args:
        settings: The run's invariants; reads cwd, stay_out_list and
            search_above_this_dir.
        environ: The environment the script will inherit.

    Returns:
        Existing directories in PYTHONPATH order, each once. A relative entry
        is resolved against settings.cwd and an empty entry means settings.cwd
        itself, as Python treats them. Entries is_standard_path rejects are
        left out: a PYTHONPATH that points at a site-packages folder provides
        installed packages, which the import check answers for, not source to
        scan. With search_above_this_dir off, folders outside settings.cwd are
        left out too.
    """
    value = environ.get("PYTHONPATH", "")
    if not value:
        return []  # Unset and empty both mean "nothing", as they do to Python.
    roots: list[Path] = []
    for entry in value.split(os.pathsep):
        root = (settings.cwd / entry).resolve()
        if root in roots or not ek.safe_is_dir(root):
            continue
        if is_standard_path(settings, root):
            continue
        if not settings.search_above_this_dir and not root.is_relative_to(settings.cwd):
            continue
        roots.append(root)
    return roots
```

- [ ] **Step 5: Seed the scan from it**

In `src/veny/pipeline.py`, in `run`, replace:

```python
    time1 = dt.datetime.now()
    scan = ImportScan(
        custom_modules=custom_modules.dict_of_custom_modules(
            settings,
            use_cache=not getattr(args, "rc", False)
            and not getattr(args, "no_cache", False),
        )
    )
    time2 = dt.datetime.now()
    elapsed_time = time2 - time1
    if not settings.rawlog:
        logging.info("dict_of_custom_modules() took %s", elapsed_time)

```

with:

```python
    # The folders, beyond the script's own, whose top level Python will search
    # for this script. They join whatever folders the script adds itself.
    scan = ImportScan(
        sys_path_hints=set(custom_modules.pythonpath_roots(settings, os.environ))
    )

```

The two `"Elapsed time: %s"` lines that follow stay. A test pins them.

In the same file, in `find_imports_in_script`'s docstring, replace:

```python
    Seeding is why the scan is passed in rather than built here.
    dict_of_custom_modules() fills scan.custom_modules before list_packages
    ever reaches this function, and the scanner reads that dict to tell a
    local module from a PyPI package -- an empty one makes every local module
    look like a package veny should pip install.
```

with:

```python
    Seeding is why the scan is passed in rather than built here. `run` puts
    the PYTHONPATH folders into scan.sys_path_hints before list_packages ever
    reaches this function, and the scanner looks at the top of each one to
    tell a local module from a PyPI package -- lose them and a module on
    PYTHONPATH looks like a package veny should pip install.
```

and in `list_packages`'s docstring replace:

```python
        scan: The accumulator, already seeded with the custom-module dict.
```

with:

```python
        scan: The accumulator, already seeded with the PYTHONPATH folders.
```

In `src/veny/analysis/scan_state.py`, replace:

```python
        sys_path_hints:        Directories the script adds to sys.path.
```

with:

```python
        sys_path_hints:        Folders whose top level Python searches for the
                               script: PYTHONPATH's, and those the script adds
                               to sys.path.
```

- [ ] **Step 6: Remove `--rc`**

In `src/veny/cli.py`, replace:

```python
        help="Don't search the cache. Instead, create a new virtual environment. Also, refresh the custom modules cache.",
```

with:

```python
        help="Don't search the cache. Instead, create a new virtual environment.",
```

and delete this whole argument:

```python
    parser.add_argument(
        "--rc",
        action="store_true",
        help="Refresh the custom modules cache.",
    )
```

Leave `--blank-slate`'s help alone. It still deletes leftover `.pkl` files,
and says so.

- [ ] **Step 7: Run the same tests and see them pass**

Run the command from Step 3.
Expected: `0 failed`, and `6 xfailed` in the differential file. The run is
fast again.

- [ ] **Step 8: Update the README**

In `README.md`, in the structure listing, replace:

```
        custom_modules.py # Finds the local modules a script imports that are
                          # not on PyPI.
```

with:

```
        custom_modules.py # Finds the PYTHONPATH folders that may hold the
                          # user's own modules.
```

and in "Upgrading from the alias install", replace:

```
then refresh the current shell's command lookup with `hash -r` (bash) or
`rehash` (zsh), or just open a new terminal.
```

with:

```
then refresh the current shell's command lookup with `hash -r` (bash) or
`rehash` (zsh), or just open a new terminal.

Those versions also left `.veny_custom_modules_*.pkl` files in the directories
they were run from. From 0.2.5 veny never reads them, and they are safe to
delete. In 0.2.4 and earlier a leftover file could make veny skip installing a
package, so delete them before the first run of those versions.
```

- [ ] **Step 9: Check nothing still names the old code, then run the gate**

Run: `rg -n 'dict_of_custom_modules|use_cache|import pickle|pickle[.]' src/veny`
Expected: no output. (Corrected during execution, 2026-11-26: this plan
first searched for the bare word `pickle`, which the `pythonpath_roots`
docstring it mandates contains. The check is for code that reads or writes a
pickle.)

Run: `rg -n 'dict_of_custom_modules|use_cache' tests`
Expected: no output.

Run the gate. Expected: `516 passed, 6 xfailed`; ruff and format clean; mypy
23.

- [ ] **Step 10: Update PROGRESS.md and commit**

Change `**Next action:** **Task 3 of` to `**Next action:** **Task 4 of`.

```bash
git add src/veny/analysis/custom_modules.py src/veny/pipeline.py \
  src/veny/cli.py src/veny/analysis/scan_state.py tests README.md PROGRESS.md
git commit -F - <<'EOF'
fix: stop a stale cache or a deep stray file from hiding an install

veny no longer reads or writes a custom-module pickle and no longer walks
its own sys.path. A name is the user's own only at the top level of the
script's folder, a PYTHONPATH folder, or a folder the script adds. --rc is
removed. Differential rows 1 to 3 pass.

Co-Authored-By: Claude <noreply@anthropic.com>
EOF
```

---

### Task 4: Folders without `__init__.py`

**Goal:** The scanner treats a folder with no `__init__.py` as the user's own
package when the folder holds Python source, wherever veny is started from,
so that Task 5 can close the leak that makes such folders work today.

**Files:**
- Modify: `src/veny/analysis/imports.py` — two helpers before
  `process_import`, and two new branches inside it
- Modify: `src/veny/analysis/scan.py` — the second pass in
  `find_imports_in_script` (around lines 366-374)
- Test: `tests/test_import_discovery.py` — five tests appended
- Test: `tests/test_local_module_rules.py` — one `marks=` line removed
- Modify: `PROGRESS.md` — **Next action**, `Task 4 of` → `Task 5 of`

**Acceptance Criteria:**
- [ ] Before the change, four of the five new tests fail with
  `assert {'zzns'} == set()` and the differential case
  `bare-folder-started-elsewhere` fails with `assert False is True`.
- [ ] After the change all pass, and the full suite ends with
  `522 passed, 5 xfailed`.
- [ ] `test_a_folder_that_holds_no_python_is_not_the_users_package` fails
  when `_is_source_folder` is mutated to accept any directory.
- [ ] No ERROR is logged for a folder without `__init__.py`.

**Verify:** `pixi run python -m pytest -q` → `522 passed, 5 xfailed`

**Steps:**

- [ ] **Step 1: Unmark the case and write the failing tests**

In `tests/test_local_module_rules.py`, delete the line
`        marks=_not_yet("Task 4"),` from the entry whose id is
`bare-folder-started-elsewhere`.

Append these five tests to the end of `tests/test_import_discovery.py`:

```python


def test_a_folder_without_init_that_holds_python_is_the_users_package(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """`from zzns import mod` is the user's own when zzns/ holds mod.py.

    Behaviour under test: process_import's lookup beside the importing file,
    for a folder with no __init__.py.

    Concrete bug this catches: requiring __init__.py. Python 3 imports such a
    folder as a namespace package, so the script runs under plain Python;
    veny would send `zzns` to PyPI and either refuse to run or install an
    unrelated package of that name, which then shadows the folder.

    The ERROR assertion pins the second pass: it looks the folder up again,
    finds no single file to analyze, and must not report that as a fault.
    """
    project = tmp_path / "proj"
    (project / "zzns").mkdir(parents=True)
    (project / "zzns" / "mod.py").write_text("X = 1\n")
    script = project / "s.py"
    script.write_text("from zzns import mod\n\nprint(mod.X)\n")

    with caplog.at_level(logging.ERROR):
        scan = _scan(script, {})

    assert scan.all_imports == set()
    assert scan.custom_modules == {"zzns": project / "zzns"}
    assert scan.loaded_custom_modules == {"zzns"}
    assert scan.subfolders == ["zzns"]
    assert caplog.text == ""


def test_a_folder_that_holds_no_python_is_not_the_users_package(
    tmp_path: Path,
) -> None:
    """A data folder that shares a package's name must not stop the install.

    Behaviour under test: the evidence process_import demands before it
    treats a bare folder as the user's package.

    Concrete bug this catches: accepting any directory, as Python's own
    namespace-package rule does. A folder called `yaml/` full of .yml files
    beside the script would make veny skip PyYAML, and the script would get
    an empty namespace module with no `safe_load`.
    """
    project = tmp_path / "proj"
    (project / "zzdata").mkdir(parents=True)
    (project / "zzdata" / "notes.txt").write_text("not python\n")
    script = project / "s.py"
    script.write_text("import zzdata\n\nprint(zzdata)\n")

    scan = _scan(script, {})

    assert scan.all_imports == {"zzdata"}
    assert scan.custom_modules == {}
    assert scan.subfolders == []


def test_python_source_deep_inside_a_bare_folder_still_counts(
    tmp_path: Path,
) -> None:
    """`from zzns.sub.deep import mod` works when only the innermost folder holds a file.

    Concrete bug this catches: looking for Python source only directly inside
    the folder. Nested namespace folders are how a source tree without any
    __init__.py is laid out, and the top one then holds only folders.
    """
    project = tmp_path / "proj"
    (project / "zzns" / "sub" / "deep").mkdir(parents=True)
    (project / "zzns" / "sub" / "deep" / "mod.py").write_text("X = 1\n")
    script = project / "s.py"
    script.write_text("from zzns.sub.deep import mod\n\nprint(mod.X)\n")

    scan = _scan(script, {})

    assert scan.all_imports == set()
    assert scan.loaded_custom_modules == {"zzns"}


def test_a_bare_folder_at_the_top_of_a_hint_folder_is_the_users_package(
    tmp_path: Path,
) -> None:
    """The same rule applies in a folder the script, or PYTHONPATH, adds.

    Behaviour under test: process_import's lookup at the top of each
    sys_path_hints folder, which is where PYTHONPATH folders arrive.

    Concrete bug this catches: adding the bare-folder rule beside the
    importing file only. A namespace folder at the top of a PYTHONPATH folder
    is importable by the script and would be sent to PyPI.
    """
    hinted = tmp_path / "hinted"
    (hinted / "zzns").mkdir(parents=True)
    (hinted / "zzns" / "mod.py").write_text("X = 1\n")
    project = tmp_path / "proj"
    project.mkdir()
    script = project / "s.py"
    script.write_text("from zzns import mod\n\nprint(mod.X)\n")
    scan = ImportScan(sys_path_hints={hinted})

    pipeline.find_imports_in_script(
        _a_settings(cwd=project, rawlog=True),
        scan,
        script,
        is_stdlib=stdlib_index.for_running_interpreter().__contains__,
    )

    assert scan.all_imports == set()
    assert scan.custom_modules == {"zzns": hinted / "zzns"}


def test_modules_inside_a_bare_folder_are_not_scanned_for_their_imports(
    tmp_path: Path,
) -> None:
    """Recognising a bare folder does not read the files inside it.

    Behaviour under test: a deliberate limit, recorded in the design's "Not
    fixed here" list. A package with __init__.py has every module in it
    scanned; a bare folder has none.

    Concrete bug this catches: enqueueing every .py file in the folder. A
    folder of loose scripts would have each script's imports installed, and
    one name PyPI does not have, in a script the run never touches, would
    make veny refuse to run at all.
    """
    project = tmp_path / "proj"
    (project / "zzns").mkdir(parents=True)
    (project / "zzns" / "mod.py").write_text("import numpy\n")
    (project / "zzns" / "unrelated.py").write_text("import not_on_pypi_at_all\n")
    script = project / "s.py"
    script.write_text("from zzns import mod\n\nprint(mod)\n")

    scan = _scan(script, {})

    assert scan.all_imports == set()
```

- [ ] **Step 2: Run them and see them fail**

Run:

```bash
pixi run python -m pytest -q tests/test_import_discovery.py \
  tests/test_local_module_rules.py
```

Expected: `5 failed`.

- Four of the new tests fail with `AssertionError: assert {'zzns'} == set()`:
  the folder is not recognised, so `zzns` is listed as an import to install.
  `test_modules_inside_a_bare_folder_are_not_scanned_for_their_imports` is
  one of the four. It fails for that reason today, and after the change it
  pins that the files inside are not read.
- `[bare-folder-started-elsewhere]` fails with `assert False is True`.
- `test_a_folder_that_holds_no_python_is_not_the_users_package` passes
  already. It is a guard, and Step 5 shows it bites.

- [ ] **Step 3: Recognise the folder**

In `src/veny/analysis/imports.py`, add two helpers before `process_import`.
Replace:

```python
def process_import(
    scan: ImportScan,
```

with:

```python
def _holds_python_source(folder: Path) -> bool:
    """Report whether a Python source file sits anywhere inside a folder.

    Args:
        folder: The directory to look in.

    Returns:
        True as soon as one file with a Python extension is found, at any
        depth. An unreadable folder counts as holding none.
    """
    for _root, _dirs, files in os.walk(folder, onerror=lambda error: None):
        if any(name.casefold().endswith(ek.PYTHON_EXTENSIONS) for name in files):
            return True
    return False


def _is_source_folder(folder: Path) -> bool:
    """Report whether a folder with no __init__.py is still the user's package.

    Python imports any directory as a namespace package, so being a directory
    proves nothing: a data folder that happens to be called `yaml` would
    otherwise stop PyYAML from being installed. Holding Python source is the
    evidence that the folder is meant to be imported.

    Args:
        folder: The candidate, already resolved.

    Returns:
        True if it is a directory holding Python source.
    """
    return ek.safe_is_dir(folder) and _holds_python_source(folder)


def process_import(
    scan: ImportScan,
```

Inside `process_import`, after the package check beside the importing file,
replace:

```python
        scan.subfolders.append(module_path_str)
        if logging.getLogger().isEnabledFor(logging.DEBUG):
            logging.debug("Added subfolder: %s", module_path_str)
        return True

    # Check if this module is in the custom_modules dictionary.
```

with:

```python
        scan.subfolders.append(module_path_str)
        if logging.getLogger().isEnabledFor(logging.DEBUG):
            logging.debug("Added subfolder: %s", module_path_str)
        return True

    # Check if the import is a folder without __init__.py that holds source.
    if module_path_str not in scan.subfolders and _is_source_folder(potential_dir_path):
        scan.custom_modules[module_name] = potential_dir_path
        scan.loaded_custom_modules.add(module_name)
        scan.subfolders.append(module_path_str)
        if logging.getLogger().isEnabledFor(logging.DEBUG):
            logging.debug(
                "Resolved local folder without __init__.py to: %s", potential_dir_path
            )
        return True

    # Check if this module is in the custom_modules dictionary.
```

and, in the loop over `scan.sys_path_hints`, replace:

```python
                logging.debug(
                    "Resolved via sys.path hint (package): %s → %s", module_name, pkg
                )
            return True
```

with:

```python
                logging.debug(
                    "Resolved via sys.path hint (package): %s → %s", module_name, pkg
                )
            return True

        # Look for a folder without __init__.py that holds source
        if _is_source_folder(pkg):
            scan.custom_modules[module_name] = pkg
            scan.loaded_custom_modules.add(module_name)
            if logging.getLogger().isEnabledFor(logging.DEBUG):
                logging.debug(
                    "Resolved via sys.path hint (folder): %s → %s", module_name, pkg
                )
            return True
```

In `src/veny/analysis/scan.py`, in the second pass of
`find_imports_in_script`, replace:

```python
                module_file = _module_file(module_file_path)
                if module_file is None:
                    logging.error(
```

with:

```python
                module_file = _module_file(module_file_path)
                if module_file is None and ek.safe_is_dir(module_file_path):
                    # A folder without __init__.py: recognised as the user's,
                    # but there is no single file to analyze, and its modules
                    # are deliberately not scanned (see process_import).
                    continue
                if module_file is None:
                    logging.error(
```

- [ ] **Step 4: Run them and see them pass**

Run the command from Step 2.
Expected: `0 failed`, `5 xfailed`.

- [ ] **Step 5: Show the guard test bites**

With the Edit tool, in `_is_source_folder` change:

```python
    return ek.safe_is_dir(folder) and _holds_python_source(folder)
```

to:

```python
    return ek.safe_is_dir(folder)
```

Run: `pixi run python -m pytest -q tests/test_import_discovery.py`
Expected: `1 failed`:
`test_a_folder_that_holds_no_python_is_not_the_users_package`, with
`AssertionError: assert set() == {'zzdata'}`.

Change the line back with the Edit tool, confirm with `git diff --
src/veny/analysis/imports.py` that only Step 3's changes remain, and re-run:
`0 failed`.

- [ ] **Step 6: Run the gate**

Expected: `522 passed, 5 xfailed`; ruff and format clean; mypy 23.

- [ ] **Step 7: Update PROGRESS.md and commit**

Change `**Next action:** **Task 4 of` to `**Next action:** **Task 5 of`.

```bash
git add src/veny/analysis/imports.py src/veny/analysis/scan.py \
  tests/test_import_discovery.py tests/test_local_module_rules.py PROGRESS.md
git commit -F - <<'EOF'
feat: recognise a folder without __init__.py as the user's package

Only when it holds Python source: a data folder that shares a package's
name must not hide an install. Its modules are not scanned. This is what
lets the next change take the launch directory away from the import check
without breaking such folders.

Co-Authored-By: Claude <noreply@anthropic.com>
EOF
```

---

### Task 5: Helper interpreters stop seeing the launch directory

> **As executed (2026-11-26):** the steps below name two helper sites and put
> `helper_environ` in `alias_index.py`. Review found two more sites, so a fix
> round moved the function to `src/veny/helper_env.py` and applied it at all
> four. The suite ended at `531 passed, 1 xfailed`. See "Execution
> amendments" at the end of this plan.

**Goal:** The import check and the interpreter probe run with
`PYTHONSAFEPATH=1`, so a file or folder in the directory veny is started from
can no longer answer "is it installed?" or be executed, and rows 4 to 7 of
the spec pass.

**Files:**
- Modify: `src/veny/alias_index.py` — new `helper_environ` before
  `_running_tag` (around line 484); `probe_interpreter`'s `subprocess.run`
  call (around line 526)
- Modify: `src/veny/verify.py` — `run_import_check_in_venv`'s
  `subprocess.run` call (around line 358)
- Test: `tests/test_alias_index.py` — `import os`, and two tests appended
- Test: `tests/test_verify.py` — one test appended
- Test: `tests/test_local_module_rules.py` — four `marks=` lines removed
- Modify: `PROGRESS.md` — **Next action**, `Task 5 of` → `Task 6 of`

**Acceptance Criteria:**
- [ ] Before the change: the helper test fails with `AttributeError: module
  'veny.alias_index' has no attribute 'helper_environ'`; the import-check
  test fails with `assert True is False`; the probe test fails with
  `assert None == '<major.minor>'`; differential rows 4 to 7 fail.
- [ ] After the change all pass, and the full suite ends with
  `529 passed, 1 xfailed`.
- [ ] `os.environ` never gains `PYTHONSAFEPATH`: the user's script is
  launched exactly as before.
- [ ] `run_script` in `pipeline.py` is unchanged.

**Verify:** `pixi run python -m pytest -q` → `529 passed, 1 xfailed`

**Steps:**

- [ ] **Step 1: Unmark rows 4 to 7 and write the failing tests**

In `tests/test_local_module_rules.py`, delete the line
`        marks=_not_yet("Task 5"),` from the four entries whose ids are
`row4-stray-in-launch-dir`, `row5-data-folder`, `row6-side-effect` and
`row7-json-py`.

In `tests/test_alias_index.py`, change the first imports from:

```python
import json
import subprocess
import sys
```

to:

```python
import json
import os
import subprocess
import sys
```

and append these two tests to the end of that file:

```python


def test_the_helper_environment_adds_safe_path_to_a_copy(monkeypatch):
    """helper_environ returns the environment plus PYTHONSAFEPATH, and changes nothing.

    Concrete bugs this catches: returning only the one variable, which strips
    PATH and HOME from the helper and stops it starting at all; and setting
    the variable on os.environ itself. The user's script inherits veny's
    environment, and with PYTHONSAFEPATH set Python would leave the script's
    own folder off sys.path, so the script could no longer import the module
    sitting next to it.
    """
    monkeypatch.setenv("VENY_TEST_MARK", "kept")
    monkeypatch.delenv("PYTHONSAFEPATH", raising=False)

    env = alias_index.helper_environ()

    assert env["PYTHONSAFEPATH"] == "1"
    assert env["VENY_TEST_MARK"] == "kept"
    assert "PYTHONSAFEPATH" not in os.environ


def test_the_interpreter_probe_does_not_run_a_file_from_the_current_directory(
    tmp_path, monkeypatch
):
    """A `json.py` in the current directory must not be what the probe imports.

    Behaviour under test: the environment probe_interpreter gives the
    interpreter it starts. Live, for the same reason as the import check's
    test: only a real Python builds the sys.path that goes wrong.

    Concrete bug this catches: starting the probe with the inherited
    environment. The probe's own `import json` then loads the user's file,
    executing it, and the probe fails -- so veny loses the interpreter's
    version tag and its list of installed distributions for the whole run.

    Expected value: the running interpreter's own major.minor.
    """
    (tmp_path / "json.py").write_text("open('EXECUTED.txt', 'w').write('x')\n")
    monkeypatch.chdir(tmp_path)

    tag, _ = alias_index.probe_interpreter(sys.executable)

    assert tag == f"{sys.version_info.major}.{sys.version_info.minor}"
    assert not (tmp_path / "EXECUTED.txt").exists()
```

Append this test to the end of `tests/test_verify.py`:

```python


def test_the_import_check_does_not_see_the_directory_it_is_run_from(
    tmp_path, monkeypatch
):
    """A module that exists only in the current directory is not importable to the check.

    Behaviour under test: the environment run_import_check_in_venv gives the
    interpreter it starts. Live, because the fault is in how a real Python
    builds sys.path for `-c`.

    Concrete bug this catches: starting the check with the inherited
    environment. Python then puts the current directory first on sys.path, so
    a stray `yaml.py` in the directory veny was started from makes the check
    report PyYAML as installed, veny skips the install, and the script dies
    on its first import. The marker pins the second half of the same bug: the
    stray file is not merely found, it is executed.

    Expected values: the second call is the control. The same module on
    PYTHONPATH must still import, so a check that fails everything cannot
    pass this test.
    """
    (tmp_path / "venytest_only_here.py").write_text(
        "open('EXECUTED.txt', 'w').write('x')\n"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PYTHONPATH", raising=False)

    imported, output = verify.run_import_check_in_venv(
        sys.executable, [["venytest_only_here"]]
    )

    assert imported is False
    assert "Failed packages: venytest_only_here" in output
    assert not (tmp_path / "EXECUTED.txt").exists()

    monkeypatch.setenv("PYTHONPATH", os.fspath(tmp_path))
    imported_from_pythonpath, _ = verify.run_import_check_in_venv(
        sys.executable, [["venytest_only_here"]]
    )
    assert imported_from_pythonpath is True
```

- [ ] **Step 2: Run them and see them fail**

Run:

```bash
pixi run python -m pytest -q tests/test_alias_index.py tests/test_verify.py \
  tests/test_local_module_rules.py
```

Expected: `7 failed`:

| Test | Fails with |
|---|---|
| `test_the_helper_environment_adds_safe_path_to_a_copy` | `AttributeError: module 'veny.alias_index' has no attribute 'helper_environ'` |
| `test_the_interpreter_probe_does_not_run_a_file_from_the_current_directory` | `assert None == '3.13'` (or this interpreter's own version) |
| `test_the_import_check_does_not_see_the_directory_it_is_run_from` | `assert True is False` |
| `…[row4-stray-in-launch-dir]` | `assert True is False` |
| `…[row5-data-folder]` | `assert True is False` |
| `…[row6-side-effect]` | `assert True is False` |
| `…[row7-json-py]` | `launch/JSON_EXECUTED.txt was executed` |

- [ ] **Step 3: Add `helper_environ` and use it in the probe**

In `src/veny/alias_index.py`, replace:

```python
def _running_tag() -> str:
```

with:

```python
def helper_environ() -> dict[str, str]:
    """Build the environment for a helper interpreter veny starts with `-c`.

    For `python -c`, Python puts the current directory first on sys.path. A
    helper that imports anything would then find a file or folder in the
    directory veny was started from: a stray `yaml.py` there made the import
    check report PyYAML as installed, and a `json.py` there was executed by
    the interpreter probe. PYTHONSAFEPATH=1 (Python 3.11+) stops that and
    still honours PYTHONPATH, as the real run does.

    A variable, not the `-P` flag: an interpreter older than 3.11 ignores the
    variable but rejects the flag, and the activated-virtualenv branch can
    hand veny such an interpreter.

    A copy, never a change to os.environ: the user's script inherits veny's
    environment, and with this variable set it would lose its own folder
    from sys.path.

    Returns:
        A copy of the current environment with PYTHONSAFEPATH set to "1".
    """
    return {**os.environ, "PYTHONSAFEPATH": "1"}


def _running_tag() -> str:
```

and in `probe_interpreter` replace:

```python
        result = subprocess.run(  # noqa: S603
            command, capture_output=True, text=True, check=False, timeout=timeout
        )
```

with:

```python
        result = subprocess.run(  # noqa: S603
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
            env=helper_environ(),
        )
```

- [ ] **Step 4: Use it in the import check**

In `src/veny/verify.py`, in `run_import_check_in_venv`, replace:

```python
    result = subprocess.run(the_command, capture_output=True, text=True, check=False)
```

with:

```python
    result = subprocess.run(
        the_command,
        capture_output=True,
        text=True,
        check=False,
        env=alias_index.helper_environ(),
    )
```

`verify.py` already imports `alias_index`, so no import changes and the
layering test is unaffected. Every caller of the import check goes through
this one function: the probe venv, the cached-venv check and the check after
a build.

- [ ] **Step 5: Run them and see them pass**

Run the command from Step 2.
Expected: `0 failed`, `1 xfailed` (row 8).

- [ ] **Step 6: Run the gate**

Expected: `529 passed, 1 xfailed`; ruff and format clean; mypy 23.

- [ ] **Step 7: Update PROGRESS.md and commit**

Change `**Next action:** **Task 5 of` to `**Next action:** **Task 6 of`.

```bash
git add src/veny/alias_index.py src/veny/verify.py tests/test_alias_index.py \
  tests/test_verify.py tests/test_local_module_rules.py PROGRESS.md
git commit -F - <<'EOF'
fix: keep the launch directory off the helper interpreters' path

The import check and the interpreter probe both ran `python -c`, which
puts the current directory first on sys.path. A stray file or a data
folder there made a package look installed, and any matching file was
executed during analysis. Both now run with PYTHONSAFEPATH=1 in a copy of
the environment. Differential rows 4 to 7 pass.

Co-Authored-By: Claude <noreply@anthropic.com>
EOF
```

---

### Task 6: Say what was decided

**Goal:** veny warns, with file and line, about each `sys.path` statement it
cannot turn into a folder, and its end-of-run report lists every name it
treated as the user's own with the file or folder that decided it.

**Files:**
- Modify: `src/veny/analysis/imports.py` — `SysPathVisitor` (lines 21-60 of
  the file as Task 4 left it), plus a new `_is_sys_path` helper above it
- Modify: `src/veny/analysis/scan.py` — `_analyze_module`, after
  `spv.visit(tree)`
- Modify: `src/veny/pipeline.py` — `report`
- Test: `tests/test_imports.py` — one helper and three tests appended
- Test: `tests/test_import_discovery.py` — one import, two tests appended
- Modify: `PROGRESS.md` — **Next action** rewritten, and the "Local modules by
  Python's rules" entry

**Acceptance Criteria:**
- [ ] Before the change: the three visitor tests fail with `AttributeError:
  'SysPathVisitor' object has no attribute 'unreadable'`; the scan test fails
  with `assert [] == [...]`; the report test fails on its first assertion.
- [ ] After the change all pass, and the full suite ends with
  `536 passed, 1 xfailed`.
- [ ] `test_statements_that_add_no_unknown_folder_are_not_recorded` fails when
  `if path is None:` is mutated to `if not path:`.
- [ ] The warning is emitted under `--rawlog` too; the report line is not.

**Verify:** `pixi run python -m pytest -q` → `536 passed, 1 xfailed`

**Steps:**

- [ ] **Step 1: Write the failing tests**

Append to the end of `tests/test_imports.py`:

```python


def _visit(source: str) -> SysPathVisitor:
    """Run the sys.path visitor over a module's source.

    Args:
        source: The module's text.

    Returns:
        The visitor, after it has walked the whole module.
    """
    tree = ast.parse(source)
    visitor = SysPathVisitor(collect_pathlib_aliases(tree))
    visitor.visit(tree)
    return visitor


def test_a_path_line_that_cannot_be_read_is_recorded_with_its_line_and_text() -> None:
    """An `append` whose argument cannot be evaluated is reported, not dropped.

    Concrete bug this catches: the silent drop this visitor had before. A
    module in a folder added through `__file__` was then sent to PyPI with no
    word about why, and the user had nothing to connect the refusal to the
    line that caused it.
    """
    visitor = _visit(
        "import os\n"
        "import sys\n"
        'sys.path.append("/opt/readable")\n'
        "sys.path.insert(0, os.path.dirname(__file__))\n"
    )

    assert visitor.paths == {"/opt/readable"}
    assert visitor.unreadable == [(4, "sys.path.insert(0, os.path.dirname(__file__))")]


def test_extend_plus_equals_and_an_unreadable_assignment_are_recorded() -> None:
    """Every spelling that adds to sys.path without being interpreted is reported.

    Concrete bug this catches: reporting only `append` and `insert`. `extend`
    and `+=` are not interpreted at all, so their folders are invisible to
    veny in exactly the same way and deserve the same warning.
    """
    visitor = _visit(
        "import sys\n"
        'sys.path.extend(["/opt/a"])\n'
        'sys.path += ["/opt/b"]\n'
        "sys.path = compute()\n"
    )

    assert visitor.paths == set()
    assert visitor.unreadable == [
        (2, "sys.path.extend(['/opt/a'])"),
        (3, "sys.path += ['/opt/b']"),
        (4, "sys.path = compute()"),
    ]


def test_statements_that_add_no_unknown_folder_are_not_recorded() -> None:
    """A readable list, an empty string and a removal are none of them unreadable.

    Concrete bug this catches: treating "not added to paths" as "could not
    be read". `sys.path.insert(0, "")` evaluates fine and has always been
    skipped; `sys.path.remove(...)` adds nothing. A warning on either would
    be noise, and noise is what teaches a user to ignore the real one.
    """
    visitor = _visit(
        "import sys\n"
        'sys.path = ["/opt/a", "/opt/b"]\n'
        'sys.path.insert(0, "")\n'
        'sys.path.remove("/opt/a")\n'
    )

    assert visitor.paths == {"/opt/a", "/opt/b"}
    assert visitor.unreadable == []
```

In `tests/test_import_discovery.py`, change:

```python
from .test_state_values import a_settings as _a_settings
```

to:

```python
from .test_state_values import a_requirements as _a_requirements
from .test_state_values import a_settings as _a_settings
```

and append to the end of that file:

```python


def test_the_scan_warns_about_a_path_line_it_cannot_read(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A sys.path line veny cannot read is named, with its file and line.

    Behaviour under test: what _analyze_module does with the visitor's
    unreadable statements, in the script and in a helper module it imports.

    Concrete bug this catches: recording them and never saying so. The user
    then sees only "Could not find a package that provides the import", with
    nothing to tie it to the line that hid the module. The helper's line pins
    that the warning is raised for every file the first pass reads, not only
    the script. rawlog=True pins that it is a warning, not commentary.
    """
    project = tmp_path / "proj"
    project.mkdir()
    helper = project / "setpath.py"
    helper.write_text("import sys\n\nsys.path.extend(['/nowhere'])\n")
    script = project / "s.py"
    script.write_text(
        "import os\n"
        "import sys\n\n"
        "import setpath\n\n"
        "sys.path.insert(0, os.path.dirname(__file__))\n"
        f"sys.path.append({str(tmp_path)!r})\n"
    )

    with caplog.at_level(logging.WARNING):
        _scan(script, {})

    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings == [
        f"Cannot read the folder added to sys.path at {script}:6 "
        "(sys.path.insert(0, os.path.dirname(__file__))). A module in that "
        "folder will not be recognised as your own.",
        f"Cannot read the folder added to sys.path at {helper}:3 "
        "(sys.path.extend(['/nowhere'])). A module in that folder will not be "
        "recognised as your own.",
    ]


def test_report_names_every_module_treated_as_the_users_with_its_path(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The report lists each name veny decided is the user's own, and why.

    Behaviour under test: the line pipeline.report writes from
    scan.custom_modules.

    Concrete bug this catches: leaving that decision invisible. When a stray
    file makes veny skip an install, this line is the only place the file's
    path appears at the normal log level, so it is what lets a user see that
    `yaml` was taken to be /somewhere/yaml.py. rawlog=True must silence it,
    like the rest of the report; an empty map must print nothing.
    """
    scan = ImportScan(
        custom_modules={"zzns": tmp_path / "zzns", "helper": tmp_path / "helper.py"}
    )
    expected = (
        "Your own modules (nothing is installed for these): "
        f"{{'helper': '{tmp_path / 'helper.py'}', 'zzns': '{tmp_path / 'zzns'}'}}"
    )

    with caplog.at_level(logging.INFO):
        pipeline.report(_a_settings(rawlog=False), scan, _a_requirements())
    assert expected in caplog.text

    caplog.clear()
    with caplog.at_level(logging.INFO):
        pipeline.report(_a_settings(rawlog=True), scan, _a_requirements())
        pipeline.report(_a_settings(rawlog=False), ImportScan(), _a_requirements())
    assert "Your own modules" not in caplog.text
```

- [ ] **Step 2: Run them and see them fail**

Run: `pixi run python -m pytest -q tests/test_imports.py tests/test_import_discovery.py`
Expected: `5 failed`:

| Test | Fails with |
|---|---|
| the three new tests in `tests/test_imports.py` | `AttributeError: 'SysPathVisitor' object has no attribute 'unreadable'` |
| `test_the_scan_warns_about_a_path_line_it_cannot_read` | `AssertionError: assert [] == ['Cannot read…as your own.', …]` |
| `test_report_names_every_module_treated_as_the_users_with_its_path` | `assert "Your own modules (nothing is installed for these): {…}" in ''` |

- [ ] **Step 3: Record what the visitor cannot read**

In `src/veny/analysis/imports.py`, replace the whole of `SysPathVisitor`,
from `class SysPathVisitor(ast.NodeVisitor):` through the last line of its
`visit_Call` method (`        self.generic_visit(node)`, just before
`def _holds_python_source(`), with:

```python
def _is_sys_path(node: ast.AST) -> bool:
    """Report whether an expression is spelled `sys.path`.

    Args:
        node: The expression to test.

    Returns:
        True for the attribute `path` of the name `sys`.
    """
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "sys"
        and node.attr == "path"
    )


class SysPathVisitor(ast.NodeVisitor):
    """Visitor class to extract sys.path modifications.

    Attributes:
        paths:      The folders a module adds to sys.path, where the statement
                    could be read.
        unreadable: The line number and source text of each statement that
                    adds to sys.path in a way this visitor cannot turn into a
                    folder. The scan reports these, because a module in such
                    a folder will not be recognised as the user's own.
    """

    def __init__(self, pathlib_aliases: set[str] | None = None) -> None:
        """Initialize the sys.path visitor."""
        self.paths = set()
        self.unreadable: list[tuple[int, str]] = []
        self._aliases = pathlib_aliases or set()

    def visit_Assign(self, node: ast.Assign) -> None:
        """Visit an assignment statement and check if it's modifying sys.path."""
        if node.targets and _is_sys_path(node.targets[0]):
            paths = safe_eval(ast.unparse(node.value), pathlib_aliases=self._aliases)
            if isinstance(paths, list):
                for path in paths:
                    self.paths.add(path)
            else:
                self.unreadable.append((node.lineno, ast.unparse(node)))
        self.generic_visit(node)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        """Record `sys.path += ...`, which this visitor does not interpret."""
        if _is_sys_path(node.target):
            self.unreadable.append((node.lineno, ast.unparse(node)))
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        """Visit a function call and check if it's modifying sys.path."""
        if isinstance(node.func, ast.Attribute) and _is_sys_path(node.func.value):
            if node.func.attr in {"append", "insert"}:
                # None is safe_eval's "could not evaluate". An empty string
                # evaluated fine and is skipped, as it always has been.
                path = (
                    safe_eval(ast.unparse(node.args[-1]), pathlib_aliases=self._aliases)
                    if node.args
                    else None
                )
                if path is None:
                    self.unreadable.append((node.lineno, ast.unparse(node)))
                elif path:
                    self.paths.add(path)
            elif node.func.attr == "extend":
                self.unreadable.append((node.lineno, ast.unparse(node)))
        self.generic_visit(node)
```

What is read is unchanged: the same `append`, `insert` and list assignment as
before. Only the bookkeeping of what was *not* read is new. `self.paths =
set()` keeps its missing annotation on purpose; it is one of the 23 mypy
errors and not this task's to fix.

- [ ] **Step 4: Warn about it**

In `src/veny/analysis/scan.py`, in `_analyze_module`, replace:

```python
        spv = SysPathVisitor(aliases)
        spv.visit(tree)
        base_dir = module_path.parent
```

with:

```python
        spv = SysPathVisitor(aliases)
        spv.visit(tree)
        for lineno, source in spv.unreadable:
            # Not gated on rawlog: like the collector's warnings about dynamic
            # imports it cannot resolve, this says veny's picture of the
            # script is incomplete, which is not commentary.
            logging.warning(
                "Cannot read the folder added to sys.path at %s:%d (%s). A "
                "module in that folder will not be recognised as your own.",
                module_path,
                lineno,
                source,
            )
        base_dir = module_path.parent
```

- [ ] **Step 5: List the user's own modules in the report**

In `src/veny/pipeline.py`, in `report`, replace:

```python
        if scan.subfolders:
            logging.info("Imported subfolders: %s", scan.subfolders)
```

with:

```python
        if scan.subfolders:
            logging.info("Imported subfolders: %s", scan.subfolders)
        if scan.custom_modules:
            # The one place every name veny decided is the user's own appears
            # with the file or folder that decided it. A wrong entry here is
            # why a package was not installed.
            logging.info(
                "Your own modules (nothing is installed for these): %s",
                {
                    name: os.fspath(path)
                    for name, path in sorted(scan.custom_modules.items())
                },
            )
```

and in the same function's docstring replace:

```python
        scan: What the scan found; reads samedir_files and subfolders.
```

with:

```python
        scan: What the scan found; reads samedir_files, subfolders and
            custom_modules.
```

This is where the spec's "INFO line for a custom module" lives. The
classification line `Checking import … YES - custom module` is printed only
for a name that was handed to classification and resolved later, so most of
the user's modules never reach it (measured while planning; the spec records
it).

- [ ] **Step 6: Run them and see them pass**

Run the command from Step 2.
Expected: `0 failed`.

- [ ] **Step 7: Show the noise guard bites**

With the Edit tool, in `SysPathVisitor.visit_Call` change:

```python
                if path is None:
```

to:

```python
                if not path:
```

Run: `pixi run python -m pytest -q tests/test_imports.py`
Expected: `1 failed`:
`test_statements_that_add_no_unknown_folder_are_not_recorded`, with
`assert [(3, "sys.path.insert(0, '')")] == []`.

Change the line back with the Edit tool, confirm with `git diff --
src/veny/analysis/imports.py` that only Step 3's changes remain, and re-run:
`0 failed`.

- [ ] **Step 8: Run the gate**

Expected: `536 passed, 1 xfailed`; ruff and format clean; mypy 23.

- [ ] **Step 9: Close out PROGRESS.md and commit**

In `PROGRESS.md`, replace the opening of the **Next action** paragraph:

```
**Next action:** **Task 6 of
`docs/superpowers/plans/2026-11-26-local-module-rules.md`** (design approved
2026-11-26; branch `local-module-rules`; see "Local modules by Python's
rules" below). The
```

with:

```
**Next action:** **the owner decides whether to merge `local-module-rules`
and release it as 0.2.5.** All six tasks of
`docs/superpowers/plans/2026-11-26-local-module-rules.md` are complete on
that branch, unmerged and unreleased (see "Local modules by Python's rules"
below). The
```

In the same file, change the heading

```
### Local modules by Python's rules (2026-11-26): planned, not yet implemented
```

to

```
### Local modules by Python's rules (2026-11-26): implemented on branch `local-module-rules`, not merged or released
```

and replace the bullet that begins `- Plan:` with:

```
- Plan: `docs/superpowers/plans/2026-11-26-local-module-rules.md`, all six
  tasks complete. The suite is 501 → 536 passed, with one strict expected
  failure left: differential row 8, the stray file inside a package, which
  the design leaves for a follow-up. mypy stays at its 23-error ceiling.
- Release: not done. `README.md` already says "from 0.2.5"; the bump, tag and
  release follow `RELEASING.md` when the owner asks.
```

```bash
git add src/veny/analysis/imports.py src/veny/analysis/scan.py \
  src/veny/pipeline.py tests/test_imports.py tests/test_import_discovery.py \
  PROGRESS.md
git commit -F - <<'EOF'
feat: say which path lines were not read and which modules are the user's

A warning names each sys.path statement veny cannot turn into a folder,
with its file and line. The end-of-run report lists every name treated as
the user's own with the file or folder that decided it, so a wrong
decision is visible in the log that precedes the failure it causes.

Co-Authored-By: Claude <noreply@anthropic.com>
EOF
```

---

## Execution amendments

Corrections made while the plan was being executed, 2026-11-26. Each was a
defect in this plan or in the spec, found by an implementer or a reviewer.
The task text above carries a note at each place.

1. **Task 2, Step 5.** The empty-`PYTHONPATH` mutation fails three tests, not
   two. `test_venys_own_sys_path_is_not_consulted` also passes no
   `PYTHONPATH`. The count had been reasoned and never run.
2. **Task 3, the `pickle` check.** The acceptance check searched `src/veny`
   for the bare word `pickle`, which the `pythonpath_roots` docstring this
   plan mandates contains. It now searches for `import pickle|pickle[.]`.
3. **Task 3, a missed docstring.** The docstring of
   `test_the_scan_list_packages_is_handed_is_the_one_it_fills` still named
   `dict_of_custom_modules`. Its rewording was added to Task 3's edits.
4. **Task 5, four helper interpreters.** The spec and this plan counted two
   `python -c` sites. There are four: the import check (`verify.py`), the
   distribution probe (`alias_index.py`), the standard-library probe
   (`stdlib_index.for_interpreter`) and the installed-versions probe
   (`cache_search.installed_state_in_venv`). Task 5's review reproduced a
   stray `json.py` in the launch directory being executed by the last two. A
   fix round (`11dc5ce`) moved `helper_environ` to a new bottom-layer module,
   `src/veny/helper_env.py`, because `stdlib_index` may not import its layer
   peer `alias_index`, and applied it at all four sites with one live test
   each. The suite counts for Tasks 5 and 6 rose by two.
5. **Task 6, Step 2.** The report test's red run fails against the existing
   `Uninstalled imports: []` log line, not against an empty string.
6. **The whole-branch review and its fix wave (`912d060`).** The review
   measured four layouts that worked on `main` and failed on the branch, and
   one new way for an unrelated folder to hide an install. Task 4's lookup
   was rewritten: the path folders became an ordered list led by the
   script's own folder; source is looked for everywhere before compiled or
   sourceless modules, and a folder without `__init__.py` comes last and
   counts only for a sub-module an import reaches for directly inside it.
   The preflight ruling that Task 4's two branches should stay as written
   was reversed. The suite ended at `558 passed, 1 xfailed` and mypy at 22.
7. **Still open.** The fix wave's own review found one regression it
   introduced (a relative import of a sub-folder without `__init__.py`) and
   seven minor limits. They are listed in the design's "Not fixed here",
   items 10 to 16. The process allows one fix wave, so they were recorded
   and put to the owner instead of being fixed in a second wave.
