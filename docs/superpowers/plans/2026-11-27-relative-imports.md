# Relative imports by Python's rules — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers-extended-cc:subagent-driven-development (recommended) or superpowers-extended-cc:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** veny resolves a relative import against the importing file's own
package and never asks PyPI for it, and resolves an absolute import only
against the folders Python searches.

**Architecture:** The AST collector reads the import level. A relative import
is resolved where it is read, by a new pure function, and recorded under the
module key of its target (the resolved path of the file), in the same sets
that hold top-level import names. The call graph and the reachability pass
carry a key exactly as they carry a name; the scan queues what the key maps
to instead of looking a name up. `process_import` loses its two lookups
beside the importing file, and the two "beside the script" lists are filled
when the scan finishes. Differential tests against a real interpreter are
written first.

**Tech Stack:** Python 3.12+, pytest, pixi, ruff, mypy, uv (the differential
tests build throwaway venvs).

**Spec:** `docs/superpowers/specs/2026-11-26-relative-imports-design.md` —
read it first. It holds the eight measured layouts ("rows"), the decision,
"Not fixed here", and three amendments made while this plan was written.
`docs/superpowers/specs/2026-11-26-local-module-rules-design.md` is the
earlier design this one follows; its items 1 and 10 are what this plan
closes.

## Global Constraints

- **Branch:** `local-module-rules`. It already carries both specs and this
  plan. Do not merge, push, bump the version or release: those are the
  owner's steps.
- **Edit repository files only with the Edit and Write tools.** Never change
  a tracked file with a shell command (`sed -i`, a heredoc, a Python
  one-liner). The owner uses `/rewind`, which cannot undo shell edits. Shell
  commands are for running things and for `git`.
- **Red/green TDD**, following the `test-design` skill. Every new test is run
  and seen to fail for the reason this plan states before the code that
  fixes it is written. A few tests pass on today's code by design (guards);
  each is named in its task, with the mutation that shows it bites.
- **Mutations** are made with the Edit tool and undone with the Edit tool,
  after the task's commit, and confirmed gone with `git status --short`
  (empty). Never `git stash`, never `git checkout -- <path>`, never an
  investigative `git checkout <sha>`. Never test a copy of `src/`: pixi
  activation overwrites `PYTHONPATH`, and pytest's own `pythonpath = ["src"]`
  in `pyproject.toml` puts the real source first as well.
- **Strict expected failures.** Task 1 marks each differential case today's
  veny gets wrong with `_not_yet("Task N")`, a strict `xfail`. The task that
  fixes a case deletes that one line. A strict `xfail` that starts passing
  fails the suite, so a fix cannot land with its mark left on.
- **The gate before every commit**, run from `/workspace`:
  - `pixi run python -m ruff check .` → `All checks passed!`
  - `pixi run python -m ruff format --check .` → `… files already formatted`.
    If it names a file this plan created or changed, run
    `pixi run python -m ruff format <that file>` and nothing wider.
  - `pixi run python -m pytest -q` → the counts the task states.
  - `pixi run python -m pytest -q --cov` → the same counts (the owner's rule).
  - `pixi run python -m mypy .` → `Found 22 errors in 6 files` or fewer.
  - `pixi run pre-commit run --all-files` → every hook passes **except
    `mypy`**, which is the same whole-repo run and cannot pass on the 22
    existing errors. Do not run `pre-commit install`.
- **Baseline** on this branch: `558 passed, 1 xfailed`, mypy 22, ruff and
  format clean. Expected after each task: Task 1 `559 passed, 8 xfailed`;
  Task 2 `569 passed, 8 xfailed`; Task 3 `600 passed, 2 xfailed`; Task 4
  `606 passed`; Task 5 `606 passed`.
- **The differential tests are real runs.** Each case starts a real
  interpreter and a real veny, which builds a throwaway venv with uv. They
  need `python3` and uv from the pixi environment, so run them through
  `pixi run`. They never go online (`--offline`), and every made-up module
  name starts with `zz` so that no index could have it.
- **A lone failure with "timed out" in its output** in a test that starts an
  interpreter is host load (`docs/hygiene-notes.md`). Re-run it.
- **An empty `__init__.py` makes the scan log "Could not read file"**
  (recorded in `PROGRESS.md`, not this plan's to fix). The new tests give
  every package an `__init__.py` holding `X = 1`.
- **Names this plan fixes.** `_relative_target`, `_attribute_of`,
  `_record_import`, `_relative_key`, `_visit_relative_import`,
  `ImportScan.relative_targets`, `_record_what_sits_beside_the_script`. Use
  them exactly; later tasks and the tests refer to them.
- **Out of scope**, each recorded in the spec's "Not fixed here" or in
  `PROGRESS.md`'s Deferred items: following a dotted import below its first
  component (`import pkg.sub.mod`, `from .a.b import c`); reading the modules
  inside a folder without `__init__.py`; a relative import Python itself
  refuses; the guard that leaves a file's import of its own name unresolved;
  items 11 to 16 of the earlier spec. If a step seems to need one of these,
  stop and ask.
- **Do not edit** `scripts/differential_*.py` or `scripts/wiring_sweep_*.py`.
  They are records of closed phases, pinned to old commits.
- **Commits:** Conventional Commits, imperative mood, one per task, tests and
  code together, each message ending with
  `Co-Authored-By: Claude <noreply@anthropic.com>`.
- **PROGRESS.md after every task** (the project's durability rule). Its
  **Next action** paragraph starts `**Next action:** **Task 1 of` when this
  plan is committed. Each task's last step changes the number; Task 5
  rewrites the opening.
- **Scratch** (ledger, briefs, review notes) goes in the gitignored
  `.superpowers/sdd/2026-11-27-relative-imports/`.

**User decisions (already made):**

- The relative-import regression is fixed the full way, by telling relative
  imports from absolute ones in the scanner: "do 2" (2026-11-26).
- The design is approved as drafted: "approved" (2026-11-27).
- A dotted absolute import is not followed into a sub-package by this work.
  The draft recommended recording it, the owner approved the draft without
  choosing otherwise, and it is a deferred item in `PROGRESS.md`.

---

## How this plan was checked

Every code block below was built and run before it was written here, in a
scratch worktree of this branch, and then replayed task by task on a second
fresh worktree. The counts in each step ("21 failed, 14 passed") are from
that replay, not estimates. The mutation tables are likewise results: each
mutation was applied to the finished code and the tests named beside it
failed.

That does not replace the red/green steps. An implementer still runs each
test and sees it fail first. If a count differs from the one stated, stop
and find out why before going on; do not adjust the plan to match.

## File structure

| File | Change | Responsibility after this plan |
|---|---|---|
| `tests/test_local_module_rules.py` | Task 1; marks removed in Tasks 3 and 4 | Differential tests. A second group of layouts is judged by a real run of the script. |
| `tests/test_relative_imports.py` | create (Task 2), extend (Task 3) | Unit tests: where a relative import is looked for, what is recorded for it, and that the scan and the call graph follow it. |
| `src/veny/analysis/imports.py` | Tasks 2, 3, 4 | `_relative_target`; the collector tells relative from absolute; `process_import` resolves absolute names against the path folders only. |
| `src/veny/analysis/scan_state.py` | Tasks 3, 4 | `ImportScan.relative_targets`; docstrings. |
| `src/veny/analysis/call_graph.py` | Task 3 | A base class named by its module's key. |
| `src/veny/analysis/scan.py` | Tasks 3, 4 | Both passes queue a relative import's target by its key; the "beside the script" lists are filled at the end. |
| `tests/test_import_discovery.py` | Task 4 | Four tests of absolute-import resolution. |
| Both specs, `PROGRESS.md` | Task 5, and **Next action** in every task | |

No file under `src/veny/` outside `analysis/` changes. `pipeline.report`
prints `scan.custom_modules` as "Your own modules"; relative imports stop
being entered there, which is the whole of the spec's Part 3 for that line.

---

### Task 1: Differential rows for relative imports

**Goal:** `tests/test_local_module_rules.py` holds the spec's eight rows and
the keep-working layout, each checked against a real interpreter, with the
seven cases today's veny gets wrong marked as strict expected failures.

**Files:**
- Modify: `tests/test_local_module_rules.py`
- Modify: `PROGRESS.md` — **Next action**, `Task 1 of` → `Task 2 of`

**Acceptance Criteria:**
- [ ] The file has a second test,
  `test_veny_would_install_exactly_what_a_real_run_of_the_script_dies_for`,
  with seven cases, and the first test has one new case,
  `relative-compiled-sibling`.
- [ ] Run with `--runxfail`, eight cases fail, each with the assertion this
  task lists for it.
- [ ] Run normally, the file ends `23 passed, 8 xfailed`.
- [ ] No file under `src/` changes.
- [ ] The full suite ends `559 passed, 8 xfailed`.

**Verify:** `pixi run python -m pytest -q tests/test_local_module_rules.py` → `23 passed, 8 xfailed`

**Steps:**

- [ ] **Step 1: Read the spec and the test file**

Read `docs/superpowers/specs/2026-11-26-relative-imports-design.md` in full,
then `tests/test_local_module_rules.py`. The existing test asks a real
interpreter one question per layout: does `importlib.util.find_spec` find
this name? Most new rows need a different question, because `find_spec`
imports the parent package to answer and the new layouts' packages import
modules that do not exist. The new question is: what does a real run of the
script die for?

- [ ] **Step 2: Say so in the module docstring**

In `tests/test_local_module_rules.py`, replace

```python
only prove the fake. See
docs/superpowers/specs/2026-11-26-local-module-rules-design.md for the
measurements each row comes from.
"""
```

with

```python
only prove the fake. See
docs/superpowers/specs/2026-11-26-local-module-rules-design.md for the
measurements each row comes from.

A second group of layouts is about relative imports, and about where an
absolute import inside a package may be looked for. Those are judged by
running the script itself under plain Python: the package the run dies for
is exactly what veny must offer to install. See
docs/superpowers/specs/2026-11-26-relative-imports-design.md.
"""
```

- [ ] **Step 3: Let the `find_spec` oracle ask as a relative import asks**

One row, the compiled sibling, cannot be run: the test's extension module is
an empty file. It stays with `find_spec`, asked the way a relative import
inside the package asks.

In `ORACLE`, replace

```python
ROOT = os.path.realpath({root!r})
SUBNAMES = {subnames!r}
```

with

```python
ROOT = os.path.realpath({root!r})
SUBNAMES = {subnames!r}
WITHIN = {within!r}
```

and replace

```python
spec = importlib.util.find_spec({name!r})
```

with

```python
if WITHIN:
    # The way a relative import inside that package looks the name up.
    spec = importlib.util.find_spec("." + {name!r}, WITHIN)
else:
    spec = importlib.util.find_spec({name!r})
```

In `Layout`'s docstring, after the `must_install` entry, add

```python
        within: A package of the layout. When set, the interpreter is asked
            for `name` the way a relative import inside that package asks:
            find_spec("." + name, within).
```

and after the field `must_install: tuple[str, ...] = ()` add the field

```python
    within: str = ""
```

In `_python_finds_it`, the `ORACLE.format(...)` call gains one argument:

```python
            subnames=_reached_inside(layout.statement, layout.name),
            within=layout.within,
```

- [ ] **Step 4: Add the real-run oracle**

Between `_python_finds_it` and `_veny_would_install`, add

```python
def _python_dies_for(layout: Layout, root: Path, script: Path) -> str | None:
    """Run the script under plain Python and name the module the run dies for.

    Returns:
        The name in the ModuleNotFoundError that ends the run, or None when
        the script runs to the end.
    """
    result = subprocess.run(
        [sys.executable, os.fspath(script)],
        cwd=root / layout.launch_dir,
        env=_environment(layout, root),
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    if result.returncode == 0:
        return None
    match = re.search(
        r"^ModuleNotFoundError: No module named '([^']+)'$",
        result.stderr,
        re.MULTILINE,
    )
    assert match is not None, result.stderr
    return match.group(1)
```

- [ ] **Step 5: Add the layouts and the mark helper**

Directly after the `SIBLING_INSIDE_A_PACKAGE = Layout(...)` definition and
before `CASES = [`, add

```python
RELATIVE_COMPILED_SIBLING = Layout(
    files={
        "proj/pkg/__init__.py": "X = 1\n",
        "proj/pkg/mod.py": "from .zzcore import f\n",
        f"proj/pkg/zzcore{EXT_SUFFIX}": "",
    },
    script="proj/run.py",
    statement="import pkg.mod",
    name="zzcore",
    python_finds_it=True,
    launch_dir="proj",
    within="pkg",
)

# Layouts judged by a real run of the script. Each needs at most one package
# that is not there, so the run dies for exactly the name veny must list.
RELATIVE_BARE_FOLDER = Layout(
    files={
        "proj/pkg/__init__.py": "X = 1\n",
        "proj/pkg/mod.py": "from .zzsub import helpers\n",
        "proj/pkg/zzsub/helpers.py": "X = 1\n",
    },
    script="proj/run.py",
    statement="import pkg.mod",
    name="zzsub",
    python_finds_it=True,
    launch_dir="proj",
)
RELATIVE_TWO_DOTS = Layout(
    files={
        "proj/pkg/__init__.py": "from .sub import mod\n",
        "proj/pkg/sub/__init__.py": "X = 1\n",
        "proj/pkg/sub/mod.py": "from ..zzup import y\n",
        "proj/pkg/zzup.py": "import zzupdep\n\ny = 1\n",
    },
    script="proj/run.py",
    statement="import pkg",
    name="zzup",
    python_finds_it=True,
    launch_dir="proj",
)
RELATIVE_NAME_IS_NOT_A_TOP_LEVEL_ONE = Layout(
    files={
        "proj/pkg/__init__.py": "X = 1\n",
        "proj/pkg/mod.py": "from .zzdist import y\n",
        "proj/pkg/zzdist.py": "y = 1\n",
    },
    script="proj/run.py",
    prelude=("import pkg.mod",),
    statement="import zzdist",
    name="zzdist",
    python_finds_it=False,
    launch_dir="proj",
)
RELATIVE_SUB_PACKAGE = Layout(
    files={
        "proj/pkg/__init__.py": "from . import zzsubpkg\n",
        "proj/pkg/zzsubpkg/__init__.py": "import zzsubdep\n",
    },
    script="proj/run.py",
    statement="import pkg",
    name="zzsubpkg",
    python_finds_it=True,
    launch_dir="proj",
)
RELATIVE_IMPORT_IN_A_CALLED_FUNCTION = Layout(
    files={
        "proj/pkg/__init__.py": "from .zzmod import g\n\ng()\n",
        "proj/pkg/zzmod.py": "def g():\n    from .zzsubpkg import h\n",
        "proj/pkg/zzsubpkg/__init__.py": "import zzlazydep\n\nh = 1\n",
    },
    script="proj/run.py",
    statement="import pkg",
    name="zzsubpkg",
    python_finds_it=True,
    launch_dir="proj",
)
SCRIPT_FOLDER_BEATS_A_HELPERS_SIBLING = Layout(
    files={
        "proj/zzx.py": "import zzfroma\n",
        "pp/helper.py": "import zzx\n",
        "pp/zzx.py": "import zzfromb\n",
    },
    script="proj/run.py",
    statement="import helper",
    name="zzx",
    python_finds_it=True,
    launch_dir="proj",
    pythonpath=("pp",),
)
CALL_THROUGH_A_RELATIVE_NAME = Layout(
    files={
        "proj/pkg/__init__.py": "from .zzmod import g\n\ng()\n",
        "proj/pkg/zzmod.py": (
            "def g():\n    import zzfn\n\n\ndef unused():\n    import zzunused\n"
        ),
    },
    script="proj/run.py",
    statement="import pkg",
    name="zzmod",
    python_finds_it=True,
    launch_dir="proj",
)


def _not_yet(task: str) -> pytest.MarkDecorator:
    """Mark a case today's veny gets wrong; the named task removes the mark."""
    return pytest.mark.xfail(
        strict=True, raises=AssertionError, reason=f"fixed by {task}"
    )
```

- [ ] **Step 6: Give row 8 its task, and add the compiled sibling**

At the end of `CASES`, replace

```python
        id="row8-sibling-inside-a-package",
        marks=pytest.mark.xfail(
            strict=True,
            raises=AssertionError,
            reason="not fixed: the design's 'Not fixed here' item 1",
        ),
    ),
]
```

with

```python
        id="row8-sibling-inside-a-package",
        marks=_not_yet("Task 4"),
    ),
    pytest.param(
        RELATIVE_COMPILED_SIBLING,
        "command",
        id="relative-compiled-sibling",
        marks=_not_yet("Task 3"),
    ),
]
```

- [ ] **Step 7: Add the cases judged by a real run, and their test**

Append to the end of the file

```python
RUN_CASES = [
    pytest.param(
        RELATIVE_BARE_FOLDER,
        None,
        id="relative-bare-folder",
        marks=_not_yet("Task 3"),
    ),
    pytest.param(
        RELATIVE_TWO_DOTS,
        "zzupdep",
        id="relative-two-dots",
        marks=_not_yet("Task 3"),
    ),
    pytest.param(
        RELATIVE_NAME_IS_NOT_A_TOP_LEVEL_ONE,
        "zzdist",
        id="relative-name-is-not-a-top-level-one",
        marks=_not_yet("Task 3"),
    ),
    pytest.param(
        RELATIVE_SUB_PACKAGE,
        "zzsubdep",
        id="relative-sub-package",
        marks=_not_yet("Task 3"),
    ),
    pytest.param(
        RELATIVE_IMPORT_IN_A_CALLED_FUNCTION,
        "zzlazydep",
        id="relative-import-in-a-called-function",
        marks=_not_yet("Task 3"),
    ),
    pytest.param(
        SCRIPT_FOLDER_BEATS_A_HELPERS_SIBLING,
        "zzfroma",
        id="script-folder-beats-a-helpers-sibling",
        marks=_not_yet("Task 4"),
    ),
    pytest.param(
        CALL_THROUGH_A_RELATIVE_NAME, "zzfn", id="call-through-a-relative-name"
    ),
]


@pytest.mark.parametrize(("layout", "dies_for"), RUN_CASES)
def test_veny_would_install_exactly_what_a_real_run_of_the_script_dies_for(
    layout: Layout, dies_for: str | None, tmp_path: Path
) -> None:
    """veny's list of packages to install must be what plain Python proves is missing.

    Behaviour under test: the scan's treatment of relative imports, and of
    absolute imports made from inside a package or from a helper on
    PYTHONPATH, in a real run started as the `veny` command.

    Concrete bugs this catches: sending a relative import to PyPI under its
    bare name; letting a relative import's name, or a file that merely sits
    beside the importing module, satisfy an absolute import Python cannot
    resolve; never reading a sub-package reached only through a relative
    import; and reading a namesake Python would not import, then installing
    for it. Each ends with the script dead on an import after veny reported
    success, or with a package installed that nothing needs.

    Expected values: `dies_for` is pinned by hand per layout and checked
    against a real run of the script under this interpreter, which either
    finishes or stops at ModuleNotFoundError. Every layout is short of at
    most one package, so veny's list must be exactly that one name, or empty.
    `python_finds_it` is checked against the same run: the run dies for
    `name` itself only when Python cannot find it.
    """
    root = tmp_path / "layout"
    script = _build(layout, root)

    assert _python_dies_for(layout, root, script) == dies_for
    assert layout.python_finds_it is (dies_for != layout.name)

    would_install, output = _veny_would_install(
        layout, root, script, tmp_path / "home", "command"
    )

    assert would_install == ([] if dies_for is None else [dies_for]), output
```

- [ ] **Step 8: See each marked case fail for its own reason**

Run: `pixi run python -m pytest -q tests/test_local_module_rules.py --runxfail`

Expected: `8 failed, 23 passed`. Each failure's last assertion line:

| Case | Assertion |
|---|---|
| `row8-sibling-inside-a-package` | `assert ('zzsibling' not in []) is False` |
| `relative-compiled-sibling` | `assert ('zzcore' not in ['zzcore']) is True` |
| `relative-bare-folder` | `assert ['zzsub'] == []` |
| `relative-two-dots` | `assert ['zzup', 'zzupdep'] == ['zzupdep']` |
| `relative-name-is-not-a-top-level-one` | `assert [] == ['zzdist']` |
| `relative-sub-package` | `assert [] == ['zzsubdep']` |
| `relative-import-in-a-called-function` | `assert ['zzsubpkg'] == ['zzlazydep']` |
| `script-folder-beats-a-helpers-sibling` | `assert ['zzfroma', 'zzfromb'] == ['zzfroma']` |

In every one the two interpreter assertions passed first: the failure is
veny's answer, not the layout. If a case fails on
`assert _python_dies_for(...) == dies_for` or on `python_finds_it`, the
layout is wrong; stop and fix the layout.

`call-through-a-relative-name` passes. It is a guard: today's veny follows a
call through `from .zzmod import g` only because the bare name happens to
resolve beside the importing file, and Task 3 must not lose that. Task 3's
mutation step shows the guard bites.

- [ ] **Step 9: Run the file as the suite runs it**

Run: `pixi run python -m pytest -q tests/test_local_module_rules.py`

Expected: `23 passed, 8 xfailed`

- [ ] **Step 10: Gate, PROGRESS.md, commit**

Run the gate from Global Constraints. Expected suite: `559 passed, 8 xfailed`.

In `PROGRESS.md`, **Next action**: change `Task 1 of` to `Task 2 of`.

```bash
git add tests/test_local_module_rules.py PROGRESS.md
git commit -m "test: add differential rows for relative imports

Seven of the eight new cases are strict expected failures until the
scanner tells a relative import from an absolute one.

Co-Authored-By: Claude <noreply@anthropic.com>"
```

(Amended during execution: this message first said "nine new cases". See
"Execution amendments", 1.)

---

### Task 2: `_relative_target`

**Goal:** A pure function that says which file or package folder a relative
import reads, given the importing file, the number of dots and the first
name after them.

**Files:**
- Create: `tests/test_relative_imports.py`
- Modify: `src/veny/analysis/imports.py` — one new function, directly above
  `process_import`. Nothing calls it yet.
- Modify: `PROGRESS.md` — **Next action**, `Task 2 of` → `Task 3 of`

**Acceptance Criteria:**
- [ ] `tests/test_relative_imports.py` has five tests (ten cases). Before the
  function exists the file fails to import with `ImportError: cannot import
  name '_relative_target'`; after, `10 passed`.
- [ ] The three mutations in Step 6 each fail the tests listed for them.
- [ ] The full suite ends `569 passed, 8 xfailed`.

**Verify:** `pixi run python -m pytest -q tests/test_relative_imports.py` → `10 passed`

**Steps:**

- [ ] **Step 1: Write the failing tests**

Create `tests/test_relative_imports.py`:

```python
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
```

- [ ] **Step 2: Run the tests and see them fail**

Run: `pixi run python -m pytest -q tests/test_relative_imports.py`

Expected: `1 error`, with
`ImportError: cannot import name '_relative_target' from 'veny.analysis.imports'`.

- [ ] **Step 3: Write the function**

In `src/veny/analysis/imports.py`, directly above `def process_import(`, add

```python
def _relative_target(importing_file: Path, level: int, name: str) -> Path | None:
    """Find the source a relative import reads.

    Python resolves `from .name import x` against the package the importing
    file belongs to, which is the folder the file sits in, and climbs one
    folder for each further dot. Within that folder a package wins over a
    module of the same name.

    Args:
        importing_file: The file that holds the import statement.
        level: The number of leading dots; 1 is the file's own package.
        name: The first name after the dots.

    Returns:
        The package's folder when it has an __init__.py, else the module's
        file; None when there is neither. A compiled module and a folder
        without __init__.py are still the user's own code, but hold nothing
        for the scan to read.
    """
    folder = importing_file.parent
    for _ in range(level - 1):
        folder = folder.parent
    package = folder / name
    if ek.safe_is_file(package / "__init__.py"):
        return package
    module = folder / f"{name}.py"
    return module if ek.safe_is_file(module) else None
```

The folder is climbed as written, without resolving symbolic links first.
Python finds a package's modules through the folder the package was found
in, so a module that is a link to a file elsewhere still belongs to the
folder it is listed in.

- [ ] **Step 4: Run the tests and see them pass**

Run: `pixi run python -m pytest -q tests/test_relative_imports.py`

Expected: `10 passed`

- [ ] **Step 5: Gate, PROGRESS.md, commit**

Run the gate from Global Constraints. Expected suite: `569 passed, 8 xfailed`.

In `PROGRESS.md`, **Next action**: change `Task 2 of` to `Task 3 of`.

```bash
git add tests/test_relative_imports.py src/veny/analysis/imports.py PROGRESS.md
git commit -m "feat: find the file or package a relative import reads

_relative_target resolves against the importing file's own folder, one
folder up per further dot, a package before a module. Nothing calls it
yet.

Co-Authored-By: Claude <noreply@anthropic.com>"
```

- [ ] **Step 6: Show the tests bite**

Make each change below to `_relative_target` with the Edit tool, run
`pixi run python -m pytest -q tests/test_relative_imports.py`, and undo it
with the Edit tool before the next.

| Mutation | Expected | Tests that fail |
|---|---|---|
| `range(level - 1)` → `range(level)` | `6 failed, 4 passed` | `…looked_for_in_the_importing_files_own_folder`, all three `…climbs_one_folder`, `…gives_the_packages_folder`, `…wins_over_a_module_of_the_same_name` |
| Try the module first: move the two `module` lines above the `package` test, and end with `return package if ek.safe_is_file(package / "__init__.py") else None` | `1 failed, 9 passed` | `test_a_package_wins_over_a_module_of_the_same_name` |
| `ek.safe_is_file(package / "__init__.py")` → `ek.safe_is_dir(package)` | `1 failed, 9 passed` | `test_a_relative_target_with_no_source_to_read_is_none[folder-without-init]` |

Then `git status --short` must print nothing.

---

### Task 3: Record and follow relative imports

**Goal:** The collector resolves every relative import against the file that
holds it and records the target's module key; the scan reads the target; the
call graph follows calls through the names the import binds. A relative
import never becomes a name veny looks up.

**Files:**
- Modify: `tests/test_relative_imports.py` — new helpers, fifteen new tests
- Modify: `src/veny/analysis/scan_state.py` — one field, two docstring entries
- Modify: `src/veny/analysis/imports.py` — module docstring, `_attribute_of`,
  `visit_ImportFrom`, three new collector methods, two one-line changes
- Modify: `src/veny/analysis/call_graph.py` — one branch, one docstring
- Modify: `src/veny/analysis/scan.py` — two lookups, one docstring line
- Modify: `tests/test_local_module_rules.py` — six `_not_yet("Task 3")` lines
  deleted
- Modify: `PROGRESS.md` — **Next action**, `Task 3 of` → `Task 4 of`

**Acceptance Criteria:**
- [ ] Before the code changes, `tests/test_relative_imports.py` ends
  `21 failed, 14 passed`; after, `35 passed`.
- [ ] `scan.custom_modules` never holds a name that came from a relative
  import (pinned by three of the new tests).
- [ ] The six differential cases marked `_not_yet("Task 3")` pass with their
  marks deleted; the two marked `_not_yet("Task 4")` still fail as expected.
- [ ] The sixteen mutations in Step 12 each fail the test named for them.
- [ ] The full suite ends `600 passed, 2 xfailed`; mypy stays at 22.

**Verify:** `pixi run python -m pytest -q tests/test_relative_imports.py tests/test_local_module_rules.py` → `64 passed, 2 xfailed`

**How it fits together** (read before the steps):

- A module's imports live in `ModuleInfo.top_level_imports` and, per
  function, in `FunctionInfo.imports_in_function`. Both are sets of strings.
  Until now every string was a top-level name such as `numpy`.
- After this task a relative import puts a different kind of string there:
  the **module key** of the file it resolves to. A module key is what the
  call graph already uses to name a module: `os.fspath(path.resolve())`, and
  for a package the path of its `__init__.py`.
- `ImportScan.relative_targets` maps each such key to what the scan must
  queue for it: the module's file, or the package's folder. A string is a
  relative import exactly when it is a key of that map.
- Because keys travel in the same sets as names, the reachability pass
  (`collect_used_imports`) needs no change: a relative import inside a
  function surfaces only when the function is reachable, like any other.
- The collector also ties each name a relative import binds to the key, in
  its `aliases` map, using the call graph's separator `_SEP` (`"::"`):
  `from .zzmod import g` binds `g` to `"<key>::g"`, and `from . import zzmod`
  binds `zzmod` to `"<key>::"`, the module itself. `split_function_name`
  already splits on `_SEP` first, so a call through either reaches the
  target's functions.
- A key must never reach `process_import`. A key is an absolute path;
  `process_import` would turn it into a glob pattern and crash.

**Steps:**

- [ ] **Step 1: Add the test helpers**

In `tests/test_relative_imports.py`, replace

```python
import pytest

from veny.analysis.imports import _relative_target

EXT_SUFFIX = importlib.machinery.EXTENSION_SUFFIXES[0]


def _tree(root: Path, *relative: str) -> None:
    """Create empty files under root, with the folders they need."""
    for name in relative:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")
```

with

```python
import pytest

from veny import pipeline, stdlib_index
from veny.analysis.imports import _relative_target
from veny.analysis.scan_state import ImportScan

from .module_analysis import analyze as _analyze
from .test_state_values import a_settings as _a_settings

EXT_SUFFIX = importlib.machinery.EXTENSION_SUFFIXES[0]


def _write(root: Path, files: dict[str, str]) -> None:
    """Write files under root, with the folders they need."""
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def _tree(root: Path, *relative: str) -> None:
    """Create empty files under root, with the folders they need."""
    _write(root, dict.fromkeys(relative, ""))


def _key(path: Path) -> str:
    """The module key the scan gives a file: its resolved path, as a string."""
    return os.fspath(path.resolve())


def _scan(script: Path) -> ImportScan:
    """Scan one script the way a run does, and return what the scan found."""
    scan = ImportScan()
    pipeline.find_imports_in_script(
        _a_settings(cwd=script.parent, rawlog=True),
        scan,
        script,
        is_stdlib=stdlib_index.for_running_interpreter().__contains__,
    )
    return scan
```

`_analyze(source, folder, scan)` is the existing helper in
`tests/module_analysis.py`: it writes `source` to `folder/mod.py` and
analyzes it the way the scan does, so a relative import in `source` is
relative to `folder`.

- [ ] **Step 2: Write the collector tests**

Append to `tests/test_relative_imports.py`:

```python
def test_a_relative_import_is_recorded_under_its_targets_key_not_its_name(
    tmp_path: Path,
) -> None:
    """`from .zzmod import g` is recorded as the file zzmod.py, never as "zzmod".

    Behaviour under test: what the collector writes for a relative import at
    the top level of a module.

    Concrete bug this catches: recording the bare name, as an absolute
    `from zzmod import g` is recorded. The name then goes through the lookup
    for top-level modules: it is sent to PyPI when nothing matches, it marks
    `import zzmod` elsewhere as the user's own when something does, and its
    sub-name is taken as evidence that a top-level folder called zzmod is a
    package. The last three assertions pin those three leaks shut.
    """
    _tree(tmp_path, "zzmod.py")
    target = tmp_path / "zzmod.py"
    scan = ImportScan()

    key, modules_info = _analyze("from .zzmod import g\n", tmp_path, scan)

    assert modules_info[key].top_level_imports == {_key(target)}
    assert scan.relative_targets == {_key(target): target}
    assert scan.custom_modules == {}
    assert scan.submodule_names == {}


def test_a_relative_import_inside_a_function_belongs_to_that_function(
    tmp_path: Path,
) -> None:
    """A relative import in a function body is that function's, not the module's.

    Behaviour under test: where the collector files a relative import it
    finds inside a function.

    Concrete bug this catches: filing it at the top level. The scan would
    then read the target, and install what it imports, even when nothing
    ever calls the function.
    """
    _tree(tmp_path, "zzmod.py")
    source = "def go():\n    from .zzmod import g\n    return g\n"

    key, modules_info = _analyze(source, tmp_path)

    info = modules_info[key]
    assert info.top_level_imports == set()
    assert info.functions["go"].imports_in_function == {_key(tmp_path / "zzmod.py")}


def test_each_name_of_a_bare_relative_import_is_resolved_on_its_own(
    tmp_path: Path,
) -> None:
    """`from . import zza, zzgone, zzb` reads zza.py and the package zzb.

    Behaviour under test: the collector's handling of a relative import with
    no module name, where every imported name may itself be a module.

    Concrete bug this catches: dropping the statement, which is what the
    collector did while it kept only top-level names; and stopping at the
    first name that is not a module. zzgone is an attribute of the package,
    or a typo: it has no file, so it contributes nothing, and it sits in
    the middle so that the name after it must still be read.

    Expected values: a module's key is its own file; a package's key is its
    __init__.py, and what the scan queues for it is the package's folder.
    """
    _tree(tmp_path, "zza.py", "zzb/__init__.py")
    scan = ImportScan()

    key, modules_info = _analyze("from . import zza, zzgone, zzb\n", tmp_path, scan)

    module_key = _key(tmp_path / "zza.py")
    package_key = _key(tmp_path / "zzb" / "__init__.py")
    assert modules_info[key].top_level_imports == {module_key, package_key}
    assert scan.relative_targets == {
        module_key: tmp_path / "zza.py",
        package_key: tmp_path / "zzb",
    }


@pytest.mark.parametrize(
    "statement",
    ["from ..zzup import y", "from .. import zzup"],
    ids=["named-module", "bare"],
)
def test_the_number_of_dots_reaches_the_lookup(tmp_path: Path, statement: str) -> None:
    """A two-dot import in pkg/sub/ is recorded as pkg/zzup.py, in either spelling.

    Behaviour under test: that the collector hands the statement's level to
    the lookup, on both of its paths.

    Concrete bug this catches: resolving every relative import with one dot.
    zzup.py exists only one folder up, so a one-dot lookup finds nothing and
    the import, with everything zzup.py itself imports, is silently lost.
    """
    _tree(tmp_path, "pkg/zzup.py", "pkg/sub/__init__.py")

    key, modules_info = _analyze(f"{statement}\n", tmp_path / "pkg" / "sub")

    assert modules_info[key].top_level_imports == {_key(tmp_path / "pkg" / "zzup.py")}


def test_a_dotted_relative_import_is_recorded_as_its_first_component(
    tmp_path: Path,
) -> None:
    """`from .zzpkg.inner import z` is recorded as the package zzpkg.

    Behaviour under test: which part of a dotted relative name the collector
    resolves.

    Concrete bug this catches: looking for a module literally called
    "zzpkg.inner", which no folder holds, and so recording nothing. The scan
    reads a package's __init__.py and the modules directly inside it, so
    recording zzpkg is what gets inner.py read.
    """
    _tree(tmp_path, "zzpkg/__init__.py", "zzpkg/inner.py")

    key, modules_info = _analyze("from .zzpkg.inner import z\n", tmp_path)

    assert modules_info[key].top_level_imports == {
        _key(tmp_path / "zzpkg" / "__init__.py")
    }


@pytest.mark.parametrize(
    ("files", "statement"),
    [
        ((f"zzcore{EXT_SUFFIX}",), "from .zzcore import f"),
        (("zzsub/helpers.py",), "from .zzsub import helpers"),
        ((), "from .zzgone import y"),
        ((), "from . import __version__"),
    ],
    ids=["extension-module", "folder-without-init", "absent", "package-attribute"],
)
def test_a_relative_import_with_nothing_to_read_is_recorded_nowhere(
    tmp_path: Path, files: tuple[str, ...], statement: str
) -> None:
    """A relative import of a compiled module, a bare folder or nothing leaves no trace.

    Behaviour under test: what the collector records when a relative import
    has no source file to resolve to.

    Concrete bug this catches: falling back to the bare name. A relative
    import never names a distribution, so "zzcore" or "zzsub" in the module's
    imports is a name veny would go on to ask PyPI for -- and install a
    stranger's package over the user's own code if PyPI has one.
    """
    _tree(tmp_path, *files)
    scan = ImportScan()

    key, modules_info = _analyze(f"{statement}\n", tmp_path, scan)

    assert modules_info[key].top_level_imports == set()
    assert scan.relative_targets == {}
```

- [ ] **Step 3: Write the scan tests**

Append to `tests/test_relative_imports.py`:

```python
def test_a_sub_package_reached_only_by_a_relative_import_is_read(
    tmp_path: Path,
) -> None:
    """`from . import zzsubpkg` makes the scan read the sub-package and its modules.

    Behaviour under test: the scan's first pass following a relative import
    to its target.

    Concrete bug this catches: recording the import and never queueing what
    it resolves to. veny then reports success and the script dies on the
    sub-package's first import. zzinnerdep catches queueing __init__.py
    alone: a package is read with the modules directly inside it.

    Expected values: both packages the sub-package needs. custom_modules
    holds only `pkg`, the one name the script imports absolutely -- it is
    what the report prints as "Your own modules".
    """
    _write(
        tmp_path,
        {
            "pkg/__init__.py": "from . import zzsubpkg\n",
            "pkg/zzsubpkg/__init__.py": "import zzsubdep\n",
            "pkg/zzsubpkg/inner.py": "import zzinnerdep\n",
            "s.py": "import pkg\n",
        },
    )

    scan = _scan(tmp_path / "s.py")

    assert scan.all_imports == {"zzsubdep", "zzinnerdep"}
    assert scan.custom_modules == {"pkg": tmp_path / "pkg"}


def test_a_relative_import_is_resolved_against_the_file_that_holds_it(
    tmp_path: Path,
) -> None:
    """`from ..zzup import y` in pkg/sub/mod.py is pkg/zzup.py, and never "zzup".

    Behaviour under test: the scan resolving a relative import against the
    importing file's own folder, two levels deep.

    Concrete bug this catches: looking for zzup beside pkg/sub/mod.py, or
    beside the script, finding nothing, and asking PyPI for "zzup".

    Expected value: zzupdep alone, which pkg/zzup.py imports.
    """
    _write(
        tmp_path,
        {
            "pkg/__init__.py": "from .sub import mod\n",
            "pkg/sub/__init__.py": "X = 1\n",
            "pkg/sub/mod.py": "from ..zzup import y\n",
            "pkg/zzup.py": "import zzupdep\n\ny = 1\n",
            "s.py": "import pkg\n",
        },
    )

    scan = _scan(tmp_path / "s.py")

    assert scan.all_imports == {"zzupdep"}


def test_a_relative_import_in_a_function_is_followed_only_when_it_is_called(
    tmp_path: Path,
) -> None:
    """A relative import inside a function counts when the function is reached.

    Behaviour under test: the scan's second pass, which follows the imports
    of functions the script actually calls.

    Concrete bug this catches: looking the import up by name beside the
    script, which is how an import inside a function used to be resolved
    whichever file held it. "zzlazy" was then sent to PyPI and the package
    it imports was missed. unused() catches the opposite fault, following
    every relative import whether or not its function runs.

    Expected value: zzlazydep alone. g() is called and imports .zzlazy,
    which imports zzlazydep; nothing calls unused().
    """
    _write(
        tmp_path,
        {
            "pkg/__init__.py": "from .zzmod import g\n\ng()\n",
            "pkg/zzmod.py": (
                "def g():\n"
                "    from .zzlazy import h\n"
                "    return h\n"
                "\n"
                "\n"
                "def unused():\n"
                "    from .zznever import k\n"
                "    return k\n"
            ),
            "pkg/zzlazy/__init__.py": "import zzlazydep\n\nh = 1\n",
            "pkg/zznever/__init__.py": "import zzneverdep\n\nk = 1\n",
            "s.py": "import pkg\n",
        },
    )

    scan = _scan(tmp_path / "s.py")

    assert scan.all_imports == {"zzlazydep"}


def test_a_relative_imports_name_does_not_satisfy_an_absolute_import(
    tmp_path: Path,
) -> None:
    """pkg/zzdist.py, reached as `.zzdist`, is not what `import zzdist` means.

    Behaviour under test: that a relative import is kept out of the map of
    top-level names.

    Concrete bug this catches: one name standing for two things. Python
    cannot import pkg/zzdist.py as `zzdist`, so the script's own
    `import zzdist` needs a package; veny used to see the name already
    marked as the user's and skip the install.
    """
    _write(
        tmp_path,
        {
            "pkg/__init__.py": "X = 1\n",
            "pkg/mod.py": "from .zzdist import y\n",
            "pkg/zzdist.py": "y = 1\n",
            "s.py": "import pkg.mod\nimport zzdist\n",
        },
    )

    scan = _scan(tmp_path / "s.py")

    assert scan.all_imports == {"zzdist"}
    assert "zzdist" not in scan.custom_modules


@pytest.mark.parametrize(
    ("files", "statement"),
    [
        ((f"pkg/zzcore{EXT_SUFFIX}",), "from .zzcore import f"),
        (("pkg/zzsub/helpers.py",), "from .zzsub import helpers"),
        ((), "from .zzgone import y"),
    ],
    ids=["extension-module", "folder-without-init", "absent"],
)
def test_a_relative_import_never_asks_for_a_package(
    tmp_path: Path, files: tuple[str, ...], statement: str
) -> None:
    """Whatever a relative import names, veny installs nothing for it.

    Behaviour under test: the whole scan, for a relative import whose target
    has no source: an extension module, a folder without __init__.py, or
    nothing at all.

    Concrete bug this catches: the regression this work started from.
    `from .zzsub import helpers` runs under plain Python, and veny asked
    PyPI for "zzsub". A missing target is Python's error to report, at run
    time; it is never a missing distribution.
    """
    _tree(tmp_path, *files)
    _write(
        tmp_path,
        {
            "pkg/__init__.py": "X = 1\n",
            "pkg/mod.py": f"{statement}\n",
            "s.py": "import pkg.mod\n",
        },
    )

    scan = _scan(tmp_path / "s.py")

    assert scan.all_imports == set()
```

- [ ] **Step 4: Write the call-graph tests**

Append to `tests/test_relative_imports.py`:

```python
@pytest.mark.parametrize(
    ("statement", "call"),
    [
        ("from .zzmod import g", "g()"),
        ("from .zzmod import g as h", "h()"),
        ("from . import zzmod", "zzmod.g()"),
        ("from . import zzmod as m", "m.g()"),
    ],
    ids=["name", "renamed-name", "module", "renamed-module"],
)
def test_a_call_through_a_relative_import_reaches_the_functions_own_imports(
    tmp_path: Path, statement: str, call: str
) -> None:
    """Calling g() through any relative spelling counts the imports inside g.

    Behaviour under test: the tie between a name a relative import binds and
    the file it came from, which the call graph follows.

    Concrete bug this catches: recording the import without tying the bound
    name to its file. The target is still read, but a call into it leads
    nowhere, so an import inside the called function is never installed.
    For the two module spellings the tie did not exist before this work;
    for the two name spellings it existed only through the bare name.

    Expected value: zzfn alone. g() imports it; unused() is never called.
    """
    _write(
        tmp_path,
        {
            "pkg/__init__.py": f"{statement}\n\n{call}\n",
            "pkg/zzmod.py": (
                "def g():\n    import zzfn\n\n\ndef unused():\n    import zzunused\n"
            ),
            "s.py": "import pkg\n",
        },
    )

    scan = _scan(tmp_path / "s.py")

    assert scan.all_imports == {"zzfn"}


@pytest.mark.parametrize(
    ("statement", "base"),
    [("from .zzbase import Base", "Base"), ("from . import zzbase", "zzbase.Base")],
    ids=["name", "module"],
)
def test_a_method_inherited_from_a_relatively_imported_base_is_followed(
    tmp_path: Path, statement: str, base: str
) -> None:
    """self.helper() resolves to Base.helper when Base came from a relative import.

    Behaviour under test: the call graph's base-class lookup for a base
    named by its module's key.

    Concrete bug this catches: splitting the base's name on its first dot,
    as a `module.Class` name is split. A key is a file path ending in ".py",
    so the split lands inside the path, the edge points at a module that
    does not exist, and the import inside the inherited method is lost.

    Expected value: zzinherited, which Base.helper imports when Child().run()
    calls it.
    """
    _write(
        tmp_path,
        {
            "pkg/__init__.py": (
                f"{statement}\n"
                "\n"
                "\n"
                f"class Child({base}):\n"
                "    def run(self):\n"
                "        return self.helper()\n"
                "\n"
                "\n"
                "Child().run()\n"
            ),
            "pkg/zzbase.py": (
                "class Base:\n    def helper(self):\n        import zzinherited\n"
            ),
            "s.py": "import pkg\n",
        },
    )

    scan = _scan(tmp_path / "s.py")

    assert scan.all_imports == {"zzinherited"}


def test_a_method_called_on_an_attribute_typed_through_a_relative_module_is_followed(
    tmp_path: Path,
) -> None:
    """self.thing.work() is followed when thing is annotated `zzthing.Thing`.

    Behaviour under test: the collector naming a type that is an attribute
    of a relatively imported module.

    Concrete bug this catches: joining the module's key and the class with a
    dot, as two parts of a dotted name are joined. The key already ends with
    the call graph's separator, so the result names no function and the
    import inside work() is lost.

    Expected value: zzworkdep, which Thing.work imports when go() calls it.
    """
    _write(
        tmp_path,
        {
            "pkg/__init__.py": (
                "from . import zzthing\n"
                "\n"
                "\n"
                "class User:\n"
                "    def __init__(self, thing: zzthing.Thing):\n"
                "        self.thing = thing\n"
                "\n"
                "    def go(self):\n"
                "        return self.thing.work()\n"
                "\n"
                "\n"
                "User(zzthing.Thing()).go()\n"
            ),
            "pkg/zzthing.py": (
                "class Thing:\n    def work(self):\n        import zzworkdep\n"
            ),
            "s.py": "import pkg\n",
        },
    )

    scan = _scan(tmp_path / "s.py")

    assert scan.all_imports == {"zzworkdep"}


def test_a_name_from_a_dotted_relative_import_is_not_tied_to_the_packages_init(
    tmp_path: Path,
) -> None:
    """`from .zzpkg.inner import z` does not make z() a call into zzpkg/__init__.py.

    Behaviour under test: what the collector ties a bound name to when the
    relative import names a module below its first component.

    Concrete bug this catches: tying z to the first component's file. The
    package's __init__.py happens to define a z of its own, and veny would
    follow the call into that one and install zzwrong, which nothing runs.

    Expected value: zzinnertop, which inner.py imports at its top level and
    the scan reads because inner.py sits directly in the package. zzright,
    inside the z that is really called, is not found: the scan does not
    follow a call below an import's first component. That limit is item 1
    of "Not fixed here" in the design, and this test will need zzright
    added when it is lifted.
    """
    _write(
        tmp_path,
        {
            "pkg/__init__.py": "from .zzpkg.inner import z\n\nz()\n",
            "pkg/zzpkg/__init__.py": "def z():\n    import zzwrong\n",
            "pkg/zzpkg/inner.py": (
                "import zzinnertop\n\n\ndef z():\n    import zzright\n"
            ),
            "s.py": "import pkg\n",
        },
    )

    scan = _scan(tmp_path / "s.py")

    assert scan.all_imports == {"zzinnertop"}
```

- [ ] **Step 5: Run the tests and see them fail**

Run: `pixi run python -m pytest -q tests/test_relative_imports.py`

Expected: `21 failed, 14 passed`.

The 14 that pass are Task 2's ten and four guards, which today's code
satisfies only because a relative import's bare name happens to resolve
beside the importing file:

- `…reaches_the_functions_own_imports[name]` and `[renamed-name]`
- `…inherited_from_a_relatively_imported_base_is_followed[name]`
- `test_a_name_from_a_dotted_relative_import_is_not_tied_to_the_packages_init`

Step 12 shows each of the four bites. Typical failures among the 21:
`assert {'zzmod'} == {'/…/zzmod.py'}` (the bare name is recorded),
`assert {'zzup', 'zzupdep'} == {'zzupdep'}` (the bare name goes to PyPI),
`assert set() == {'zzsubdep', 'zzinnerdep'}` (the target is never read), and
`AttributeError: 'ImportScan' object has no attribute 'relative_targets'`.

- [ ] **Step 6: Give `ImportScan` the map**

In `src/veny/analysis/scan_state.py`, replace

```python
        custom_modules:        Local module name to the file that provides it.
```

with

```python
        custom_modules:        Top-level import name to the user's own file or
                               folder that provides it. A relative import
                               is never entered here.
```

replace

```python
        seen_stdlib_imports:   Standard-library names skipped during the scan.
    """
```

with

```python
        seen_stdlib_imports:   Standard-library names skipped during the scan.
        relative_targets:      What each resolved relative import reads: the
                               target's module key (the resolved path of
                               its file, or of its __init__.py) to the
                               file or package folder the scan queues.
    """
```

and after the field `seen_stdlib_imports` add

```python
    relative_targets: dict[str, Path] = field(default_factory=dict)
```

- [ ] **Step 7: Teach the collector**

All in `src/veny/analysis/imports.py`.

At the top of the file, replace

```python
Import names are normalized to their top-level component before anything
classifies them, so a dotted name never reaches the stdlib check verbatim.
"""
```

with

```python
Import names are normalized to their top-level component before anything
classifies them, so a dotted name never reaches the stdlib check verbatim.
A relative import is the exception: it is resolved against the importing
file and recorded as the module key of the file it reads, never as a name.
"""
```

Directly above `def process_import(` (below `_relative_target`), add

```python
def _attribute_of(value: str, attr: str) -> str:
    """Name an attribute of something the collector has already named.

    Args:
        value: A dotted name; or a relative import's module key followed by
            the call graph's separator, which names the module itself.
        attr: The attribute.

    Returns:
        `value.attr`; for a module named by its key, `key::attr`, which is
        the form the call graph splits into a module and a function.
    """
    return f"{value}{attr}" if value.endswith(_SEP) else f"{value}.{attr}"
```

Replace the whole body of `visit_ImportFrom` below its docstring,

```python
        module = node.module or ""
        # Extract the top-level package
        top_level_package = module.split(".")[0] if module else ""
        for alias in node.names:
            full_name = f"{module}.{alias.name}" if module else alias.name
            name = alias.asname or alias.name
            self.aliases[name] = full_name
            # `from . import x` has no module, so no top-level package: it
            # names the script's own package, never a distribution.
            if not top_level_package:
                continue
            if alias.name != "*":
                self._note_submodule(full_name)
            if self.current_function:
                self.module_info.functions[
                    self.current_function
                ].imports_in_function.add(top_level_package)
            else:
                self.module_info.top_level_imports.add(top_level_package)
        self.generic_visit(node)
```

with this body and three new methods:

```python
        module = node.module or ""
        if node.level:
            self._visit_relative_import(node, module)
            self.generic_visit(node)
            return
        # An absolute import always names a module. Extract the top-level
        # package.
        top_level_package = module.split(".")[0]
        for alias in node.names:
            full_name = f"{module}.{alias.name}"
            name = alias.asname or alias.name
            self.aliases[name] = full_name
            if alias.name != "*":
                self._note_submodule(full_name)
            self._record_import(top_level_package)
        self.generic_visit(node)

    def _record_import(self, name: str) -> None:
        """Record an import for the current function, or for the top level.

        Args:
            name: A top-level import name, or the module key of a relative
                import's target.
        """
        if self.current_function:
            self.module_info.functions[self.current_function].imports_in_function.add(
                name
            )
        else:
            self.module_info.top_level_imports.add(name)

    def _relative_key(self, level: int, name: str) -> str | None:
        """Resolve one relative name and note what the scan must read for it.

        Args:
            level: The number of leading dots in the import statement.
            name: The first name after the dots.

        Returns:
            The target's module key, which is the resolved path of the
            module's file or of the package's __init__.py; None when the
            target has no source to read.
        """
        target = _relative_target(self.file_path, level, name)
        if target is None:
            return None
        module_file = target / "__init__.py" if ek.safe_is_dir(target) else target
        key = os.fspath(module_file.resolve())
        self.scan.relative_targets[key] = target
        return key

    def _visit_relative_import(self, node: ast.ImportFrom, module: str) -> None:
        """Record a relative import under the file it resolves to.

        A relative import names code in the importing file's own package. It
        is resolved here, against this file, and recorded as its target's
        module key and not as a name: a key cannot be taken for a top-level
        import, and is never looked up on PyPI. A target with no source to
        read (a compiled module, a folder without __init__.py, an attribute
        of the package) is recorded nowhere, because there is nothing to
        read and nothing to install.

        Each name the statement binds is tied to that key, so that a call
        through the name is followed into the target.

        Args:
            node: The statement; its level is one or more.
            module: The dotted name after the dots, empty for
                `from . import x`.
        """
        if module:
            # `from .x import a, b` and `from .x.y import a` both read x.
            first, _, rest = module.partition(".")
            key = self._relative_key(node.level, first)
            if key is None:
                return
            for alias in node.names:
                tail = f"{rest}.{alias.name}" if rest else alias.name
                self.aliases[alias.asname or alias.name] = f"{key}{_SEP}{tail}"
            self._record_import(key)
            return
        # `from . import a, b`: each name may be a module of its own.
        for alias in node.names:
            key = self._relative_key(node.level, alias.name)
            if key is None:
                continue
            self.aliases[alias.asname or alias.name] = f"{key}{_SEP}"
            self._record_import(key)
```

The old `if module else` forms and the `if not top_level_package` guard are
gone on purpose. An absolute `from` import always has a module name, so
after the `node.level` branch they could never be taken.

In `get_full_name`, replace

```python
            value = self.get_full_name(node.value)
            return f"{value}.{node.attr}" if value else node.attr
```

with

```python
            value = self.get_full_name(node.value)
            return _attribute_of(value, node.attr) if value else node.attr
```

In `_type_name`, replace

```python
            base = self._type_name(node.value)
            return f"{base}.{node.attr}" if base else node.attr
```

with

```python
            base = self._type_name(node.value)
            return _attribute_of(base, node.attr) if base else node.attr
```

- [ ] **Step 8: Teach the call graph a base class named by a key**

In `src/veny/analysis/call_graph.py`, replace

```python
    """Class to hold information about a module."""
```

with

```python
    """Class to hold information about a module.

    An import is recorded as its top-level name. A relative import is
    recorded as the module key of the file it resolves to, here and in
    FunctionInfo.imports_in_function alike.
    """
```

In `build_call_graph`, replace

```python
                                else:
                                    if "." in base:
```

with

```python
                                else:
                                    if _SEP in base:
                                        # Named through a relative import, so
                                        # it already starts with its module's
                                        # key. A key is a path and holds
                                        # dots; it must not be split on one.
                                        called_full_name = f"{base}.{meth}"
                                    elif "." in base:
```

- [ ] **Step 9: Make both passes of the scan read the target**

All in `src/veny/analysis/scan.py`.

In `_enqueue_top_level_imports`, replace

```python
        resolved = process_import(scan, import_name, module_path, is_stdlib=is_stdlib)
        if not resolved:
            scan.all_imports.add(import_name)
            continue
        possible_module_file_path = scan.custom_modules.get(import_name)
        if possible_module_file_path is None:
            continue
```

with

```python
        # A relative import was resolved where it was read and is recorded as
        # its target's module key. Only a name is looked up.
        possible_module_file_path = scan.relative_targets.get(import_name)
        if possible_module_file_path is None:
            resolved = process_import(
                scan, import_name, module_path, is_stdlib=is_stdlib
            )
            if not resolved:
                scan.all_imports.add(import_name)
                continue
            possible_module_file_path = scan.custom_modules.get(import_name)
            if possible_module_file_path is None:
                continue
```

In `find_imports_in_script`'s second pass, replace

```python
            process_import(scan, import_name, first_path, is_stdlib=is_stdlib)
            if import_name in scan.custom_modules:
                # It's a known local module that we haven't processed yet
                module_file_path = ek.ensure_path(scan.custom_modules[import_name])
```

with

```python
            # A relative import reached from a called function: its key says
            # what to read. Only a name is looked up.
            local_path = scan.relative_targets.get(import_name)
            if local_path is None:
                process_import(scan, import_name, first_path, is_stdlib=is_stdlib)
                local_path = scan.custom_modules.get(import_name)
            if local_path is not None:
                # It's a known local module that we haven't processed yet
                module_file_path = ek.ensure_path(local_path)
```

The rest of that block, down to the `else:` that adds the name to
`scan.all_imports`, is unchanged.

In `_analyze_module`'s docstring, after the `scan.custom_modules` line, add

```python
            - scan.relative_targets:  What each relative import the module makes resolves to.
```

- [ ] **Step 10: Run the tests and see them pass**

Run: `pixi run python -m pytest -q tests/test_relative_imports.py`

Expected: `35 passed`

- [ ] **Step 11: Take the marks off the six differential cases, gate, commit**

Run: `pixi run python -m pytest -q tests/test_local_module_rules.py`

Expected: `6 failed, 23 passed, 2 xfailed`. The six are the cases marked
`_not_yet("Task 3")`, now passing under a strict `xfail`.

In `tests/test_local_module_rules.py`, delete each of the six lines

```python
        marks=_not_yet("Task 3"),
```

(one in `CASES`, five in `RUN_CASES`). Leave the two `_not_yet("Task 4")`
lines and the helper.

Run it again. Expected: `29 passed, 2 xfailed`.

Run the gate from Global Constraints. Expected suite: `600 passed, 2 xfailed`.

In `PROGRESS.md`, **Next action**: change `Task 3 of` to `Task 4 of`.

```bash
git add tests/test_relative_imports.py tests/test_local_module_rules.py
git add src/veny/analysis PROGRESS.md
git commit -m "fix: resolve a relative import against the file that holds it

The collector reads the import level. A relative import is recorded as
the module key of the file it resolves to, never as a top-level name,
so it is never sent to PyPI and never satisfies an absolute import. The
scan reads its target, and the call graph follows calls through the
names it binds.

Co-Authored-By: Claude <noreply@anthropic.com>"
```

- [ ] **Step 12: Mutate every argument at the new call sites**

The project's standing check. Make each change with the Edit tool, run
`pixi run python -m pytest -q tests/test_relative_imports.py`, confirm the
named test is among the failures, and undo the change with the Edit tool
before the next. A mutation that fails nothing is a finding: stop and
report it.

| # | Where | Change | A test that must fail |
|---|---|---|---|
| 1 | `_relative_key` | `_relative_target(self.file_path, level, name)` → `_relative_target(self.file_path.parent, level, name)` | `…recorded_under_its_targets_key_not_its_name` |
| 2 | `_relative_key` | the same call, `level` → `1` | both `…number_of_dots_reaches_the_lookup` |
| 3 | `_visit_relative_import` | `self._relative_key(node.level, first)` → `self._relative_key(node.level, module)` | `…dotted_relative_import_is_recorded_as_its_first_component` |
| 4 | `_visit_relative_import` | `self._relative_key(node.level, first)` → `self._relative_key(1, first)` | `…number_of_dots_reaches_the_lookup[named-module]` |
| 5 | `_visit_relative_import` | `self._relative_key(node.level, alias.name)` → `self._relative_key(1, alias.name)` | `…number_of_dots_reaches_the_lookup[bare]` |
| 6 | `_relative_key` | `self.scan.relative_targets[key] = target` → `… = module_file` | `…sub_package_reached_only_by_a_relative_import_is_read` |
| 7 | named branch | replace the `self.aliases[…] = f"{key}{_SEP}{tail}"` line with `pass` | `…functions_own_imports[name]`, `[renamed-name]`, `…base_is_followed[name]` |
| 8 | named branch | `self.aliases[alias.asname or alias.name]` → `self.aliases[alias.name]` | `…functions_own_imports[renamed-name]` |
| 9 | named branch | `tail = f"{rest}.{alias.name}" if rest else alias.name` → `tail = alias.name` | `…not_tied_to_the_packages_init` |
| 10 | bare branch | `self.aliases[alias.asname or alias.name]` → `self.aliases[alias.name]` | `…functions_own_imports[renamed-module]` |
| 11 | bare branch | `continue` → `break` | `…each_name_of_a_bare_relative_import_is_resolved_on_its_own` |
| 12 | `get_full_name` | `_attribute_of(value, node.attr)` → `f"{value}.{node.attr}"` | `…functions_own_imports[module]` |
| 13 | `_type_name` | `_attribute_of(base, node.attr)` → `f"{base}.{node.attr}"` | `…attribute_typed_through_a_relative_module_is_followed` |
| 14 | `build_call_graph` | `if _SEP in base:` → `if False:` | both `…relatively_imported_base_is_followed` |
| 15 | `_enqueue_top_level_imports` | `scan.relative_targets.get(import_name)` → `None` | `…sub_package_reached_only_by_a_relative_import_is_read` |
| 16 | second pass | `scan.relative_targets.get(import_name)` → `None` | `…in_a_function_is_followed_only_when_it_is_called` |

With mutation 7 in place, also run
`pixi run python -m pytest -q tests/test_local_module_rules.py -k call-through`.
Expected: `1 failed`, with `assert [] == ['zzfn']`. That is Task 1's guard
row biting.

Mutations 7 and 9 are what show the four guards from Step 5 bite.

Then `git status --short` must print nothing.

---

### Task 4: Absolute imports use the path folders only

**Goal:** `process_import` resolves an absolute import against the path
folders and nowhere else, a package before a module inside one folder; and
the two "beside the script" lists name only what sits in the script's own
folder.

**Files:**
- Modify: `tests/test_import_discovery.py` — one import, four new tests
- Modify: `src/veny/analysis/imports.py` — `process_import` only
- Modify: `src/veny/analysis/scan.py` — one new function and its call
- Modify: `src/veny/analysis/scan_state.py` — two docstring entries
- Modify: `tests/test_local_module_rules.py` — the last two marks and the
  `_not_yet` helper deleted
- Modify: `PROGRESS.md` — **Next action**, `Task 4 of` → `Task 5 of`

**Acceptance Criteria:**
- [ ] Before the code changes, `tests/test_import_discovery.py` ends
  `4 failed, 40 passed`; after, `44 passed`.
- [ ] `process_import` no longer looks beside the importing file, and neither
  `samedir_files` nor `subfolders` is written anywhere but
  `_record_what_sits_beside_the_script`:
  `rg -n "samedir_files|subfolders" src/veny/analysis/imports.py`
  prints nothing.
- [ ] `tests/test_local_module_rules.py` has no `xfail` and no `_not_yet`,
  and ends `31 passed`.
- [ ] The five mutations in Step 9 each fail the test named for them.
- [ ] The full suite ends `606 passed`; mypy stays at 22.

**Verify:** `pixi run python -m pytest -q tests/test_import_discovery.py tests/test_local_module_rules.py` → `75 passed`

**Steps:**

- [ ] **Step 1: Write the failing tests**

In `tests/test_import_discovery.py`, add `import importlib.machinery` to the
imports at the top, between `import contextlib` and `import logging`. Then
append to the end of the file:

```python
def test_a_module_beside_a_module_inside_a_package_is_out_of_reach(
    tmp_path: Path,
) -> None:
    """Inside a package, `import zzsibling` is not the file beside the importing module.

    Behaviour under test: where process_import looks for an absolute import
    -- the top of the path folders, and nowhere else.

    Concrete bug this catches: looking beside whichever file holds the
    import. Python resolves `import zzsibling` against sys.path, and pkg/ is
    not on it, so the run dies with ModuleNotFoundError unless a package
    provides the name. veny took pkg/zzsibling.py for it and skipped the
    install.
    """
    project = tmp_path / "proj"
    (project / "pkg").mkdir(parents=True)
    (project / "pkg" / "__init__.py").write_text("X = 1\n")
    (project / "pkg" / "mod.py").write_text("import zzsibling\n")
    (project / "pkg" / "zzsibling.py").write_text("# unrelated\n")
    script = project / "s.py"
    script.write_text("import pkg.mod\n\nprint(pkg.mod)\n")

    scan = _scan(script, {})

    assert scan.all_imports == {"zzsibling"}
    assert "zzsibling" not in scan.custom_modules


def test_the_scripts_folder_beats_a_module_beside_the_importing_helper(
    tmp_path: Path,
) -> None:
    """A helper's `import zzx` is the zzx.py beside the script, not the one beside the helper.

    Behaviour under test: that an absolute import is resolved the same way
    whichever file holds it -- through the path folders, in order, with the
    script's own folder first.

    Concrete bug this catches: trying the importing file's folder first. The
    helper sits in a PYTHONPATH folder that also holds a zzx.py, but Python
    reaches the script's folder first and never opens that one; veny read
    both and installed for both.

    Expected values: zzfroma alone, which the script's zzx.py imports.
    """
    hinted = tmp_path / "hinted"
    hinted.mkdir()
    (hinted / "helper.py").write_text("import zzx\n")
    (hinted / "zzx.py").write_text("import zzfromb\n")
    project = tmp_path / "proj"
    project.mkdir()
    (project / "zzx.py").write_text("import zzfroma\n")
    script = project / "s.py"
    script.write_text("import helper\n\nprint(helper)\n")
    scan = ImportScan(sys_path_hints=[hinted])

    pipeline.find_imports_in_script(
        _a_settings(cwd=project, rawlog=True),
        scan,
        script,
        is_stdlib=stdlib_index.for_running_interpreter().__contains__,
    )

    assert scan.custom_modules["zzx"] == project / "zzx.py"
    assert scan.all_imports == {"zzfroma"}


def test_a_package_beats_a_module_of_the_same_name_in_one_path_folder(
    tmp_path: Path,
) -> None:
    """With zzboth/__init__.py and zzboth.py side by side, veny reads the package.

    Behaviour under test: the order of process_import's two lookups inside
    one path folder.

    Concrete bug this catches: trying the module first. Python imports the
    package, so veny would install what zzboth.py imports and miss what the
    package does.

    Expected value: taken from Python's own finder for the folder
    (importlib.machinery.FileFinder), not assumed; then zzfrompkg alone,
    which the package's __init__.py imports.
    """
    project = tmp_path / "proj"
    (project / "zzboth").mkdir(parents=True)
    (project / "zzboth" / "__init__.py").write_text("import zzfrompkg\n")
    (project / "zzboth.py").write_text("import zzfrommod\n")
    script = project / "s.py"
    script.write_text("import zzboth\n\nprint(zzboth)\n")
    finder = importlib.machinery.FileFinder(
        os.fspath(project),
        (importlib.machinery.SourceFileLoader, importlib.machinery.SOURCE_SUFFIXES),
    )
    spec = finder.find_spec("zzboth")
    assert spec is not None and spec.origin is not None
    assert Path(spec.origin) == project / "zzboth" / "__init__.py"

    scan = _scan(script, {})

    assert scan.custom_modules["zzboth"] == Path(spec.origin).parent
    assert scan.all_imports == {"zzfrompkg"}


def test_only_what_sits_in_the_scripts_folder_is_reported_as_beside_it(
    tmp_path: Path,
) -> None:
    """The two "beside the script" lists name the script's own folder's modules only.

    Behaviour under test: what the scan puts in samedir_files and
    subfolders, which the report prints as "Imported files in the same
    directory as the script" and "Imported subfolders".

    Concrete bug this catches: listing whatever was found beside any
    importing file, which is how the lists were filled while the scan looked
    there: pkg/zzinner.py and pkg/zzinnerpkg, inside a package, were
    reported as beside the script. Also caught: listing a module found in
    another path folder, and listing a compiled module or a folder without
    __init__.py, which are the user's own but are not files or packages the
    scan read. The run's directory is neither folder, so taking it for the
    script's cannot pass.
    """
    project = tmp_path / "proj"
    hinted = tmp_path / "hinted"
    elsewhere = tmp_path / "elsewhere"
    for folder in (
        project / "pkg" / "zzinnerpkg",
        project / "zzns",
        hinted / "zzhintedpkg",
        elsewhere,
    ):
        folder.mkdir(parents=True)
    (project / "beside.py").write_text("X = 1\n")
    (project / "pkg" / "__init__.py").write_text("X = 1\n")
    (project / "pkg" / "mod.py").write_text("import zzinner\nimport zzinnerpkg\n")
    (project / "pkg" / "zzinner.py").write_text("X = 1\n")
    (project / "pkg" / "zzinnerpkg" / "__init__.py").write_text("X = 1\n")
    (project / "zzext.abi3.so").write_bytes(b"")
    (project / "zzns" / "mod.py").write_text("X = 1\n")
    (hinted / "zzhinted.py").write_text("X = 1\n")
    (hinted / "zzhintedpkg" / "__init__.py").write_text("X = 1\n")
    script = project / "s.py"
    script.write_text(
        "import beside\n"
        "import pkg.mod\n"
        "import zzext\n"
        "import zzhinted\n"
        "import zzhintedpkg\n"
        "from zzns import mod\n"
    )
    scan = ImportScan(sys_path_hints=[hinted])

    pipeline.find_imports_in_script(
        _a_settings(cwd=elsewhere, rawlog=True),
        scan,
        script,
        is_stdlib=stdlib_index.for_running_interpreter().__contains__,
    )

    assert scan.samedir_files == [project / "beside.py"]
    assert scan.subfolders == ["pkg"]
```

- [ ] **Step 2: Run the tests and see them fail**

Run: `pixi run python -m pytest -q tests/test_import_discovery.py`

Expected: `4 failed, 40 passed`:

| Test | Why it fails today |
|---|---|
| `…module_beside_a_module_inside_a_package_is_out_of_reach` | `assert set() == {'zzsibling'}` |
| `…scripts_folder_beats_a_module_beside_the_importing_helper` | `assert {'zzfroma', 'zzfromb'} == {'zzfroma'}` |
| `…package_beats_a_module_of_the_same_name_in_one_path_folder` | `assert {'zzfrommod', 'zzfrompkg'} == {'zzfrompkg'}` |
| `…only_what_sits_in_the_scripts_folder_is_reported_as_beside_it` | `samedir_files` also holds `pkg/zzinner.py` |

The third one is worth understanding before changing the code. Today veny
reads the module first, then reads the package as well through a side
effect of the lookup this task deletes. Deleting that lookup without also
putting the package first would leave veny reading `zzboth.py` alone, which
Python never imports.

- [ ] **Step 3: Describe what `process_import` now decides**

In `src/veny/analysis/imports.py`, replace `process_import`'s one-line
docstring

```python
    """Process an import by checking if it's a local custom module or a standard import, and handle it accordingly."""
```

with

```python
    """Decide whether an absolute import names the user's own module.

    Python resolves an absolute import against sys.path, wherever the
    importing file sits. So the name is looked for at the top of the path
    folders and nowhere else: the script's own folder, PYTHONPATH's, then
    those the script adds. A relative import never comes here; the
    collector resolves it against the importing file.

    Args:
        scan: The scan to record the verdict in. Reads sys_path_hints and
            submodule_names; fills custom_modules and loaded_custom_modules.
        module_name: The top-level name being imported.
        file_path: The file that holds the import. Only its name is used:
            a file's import of its own name is left unresolved.
        is_stdlib: Predicate returning True for standard-library names.

    Returns:
        True when the name is the user's own module, package, compiled
        module or folder. False for a standard-library name, and for a name
        that has to come from an installed package.
    """
```

- [ ] **Step 4: Delete the two lookups beside the importing file**

Still in `process_import`. Replace

```python
    base_dir = file_path.parent
    module_path_str = module_name.replace(".", os.sep)
```

with

```python
    module_path_str = module_name.replace(".", os.sep)
```

Then delete this whole block, which sits between the "Constructed module
path" debug line and the comment `# Check if this module is in the
custom_modules dictionary.`:

```python
    # Check if the import is a .py file in the same directory
    potential_file_path = (base_dir / f"{module_path_str}.py").expanduser().resolve()
    if (
        ek.safe_is_file(potential_file_path)
        and potential_file_path not in scan.samedir_files
    ):
        scan.custom_modules[module_name] = potential_file_path
        scan.loaded_custom_modules.add(module_name)
        scan.samedir_files.append(potential_file_path)
        if logging.getLogger().isEnabledFor(logging.DEBUG):
            logging.debug("Added same directory file: %s", potential_file_path)
        return True

    # Check if the import is a package (directory with __init__.py)
    potential_dir_path = (base_dir / module_path_str).expanduser().resolve()
    if logging.getLogger().isEnabledFor(logging.DEBUG):
        logging.debug("Constructed potential directory path: %s", potential_dir_path)
    if (
        ek.safe_is_dir(potential_dir_path)
        and ek.safe_is_file(potential_dir_path / "__init__.py")
        and module_path_str not in scan.subfolders
    ):
        scan.custom_modules[module_name] = potential_dir_path
        scan.loaded_custom_modules.add(module_name)
        if logging.getLogger().isEnabledFor(logging.DEBUG):
            logging.debug("Resolved local package to: %s", potential_dir_path)
        scan.subfolders.append(module_path_str)
        if logging.getLogger().isEnabledFor(logging.DEBUG):
            logging.debug("Added subfolder: %s", module_path_str)
        return True

```

Leave the "Avoid loopback to the same file" guard above it exactly as it
is. It is out of scope (the spec's "Not fixed here", item 5).

- [ ] **Step 5: Try the package before the module in each path folder**

Still in `process_import`. Replace

```python
    for root in scan.sys_path_hints:
        # Look for a single-file module
        candidate = (root / f"{module_path_str}.py").expanduser().resolve()
        if ek.safe_is_file(candidate):
            scan.custom_modules[module_name] = candidate
            scan.loaded_custom_modules.add(module_name)
            if logging.getLogger().isEnabledFor(logging.DEBUG):
                logging.debug(
                    "Resolved via sys.path hint (file): %s → %s", module_name, candidate
                )
            return True

        # Look for a package dir with __init__.py
        pkg = (root / module_path_str).expanduser().resolve()
        if ek.safe_is_dir(pkg) and ek.safe_is_file(pkg / "__init__.py"):
            scan.custom_modules[module_name] = pkg
            scan.loaded_custom_modules.add(module_name)
            if logging.getLogger().isEnabledFor(logging.DEBUG):
                logging.debug(
                    "Resolved via sys.path hint (package): %s → %s", module_name, pkg
                )
            return True
```

with

```python
    for root in scan.sys_path_hints:
        # Look for a package dir with __init__.py first: within one folder
        # Python takes a package over a module of the same name.
        pkg = (root / module_path_str).expanduser().resolve()
        if ek.safe_is_dir(pkg) and ek.safe_is_file(pkg / "__init__.py"):
            scan.custom_modules[module_name] = pkg
            scan.loaded_custom_modules.add(module_name)
            if logging.getLogger().isEnabledFor(logging.DEBUG):
                logging.debug(
                    "Resolved via sys.path hint (package): %s → %s", module_name, pkg
                )
            return True

        # Look for a single-file module
        candidate = (root / f"{module_path_str}.py").expanduser().resolve()
        if ek.safe_is_file(candidate):
            scan.custom_modules[module_name] = candidate
            scan.loaded_custom_modules.add(module_name)
            if logging.getLogger().isEnabledFor(logging.DEBUG):
                logging.debug(
                    "Resolved via sys.path hint (file): %s → %s", module_name, candidate
                )
            return True
```

and, just below that loop, replace the comment

```python
    # Nothing with source to read, beside the importing file or at the top of
    # any path folder. Two kinds of module have none. Both are looked for only
    # in the path folders, which is where Python looks: an import inside a
    # package cannot reach something that merely sits beside the importing
    # module.
```

with

```python
    # Nothing with source to read at the top of any path folder. Two kinds of
    # module have none, and they are looked for in the same folders.
```

- [ ] **Step 6: Fill the two lists when the scan finishes**

In `src/veny/analysis/scan.py`, directly above `def _alias_map(`, add

```python
def _record_what_sits_beside_the_script(scan: ImportScan, script_dir: Path) -> None:
    """Fill the two lists the report prints about the script's own folder.

    Args:
        scan: The finished scan. Reads custom_modules; appends to
            samedir_files and subfolders.
        script_dir: The script's folder, resolved.
    """
    for name, path in scan.custom_modules.items():
        module_file = _module_file(path)
        if module_file is None or path.parent != script_dir:
            continue
        if module_file == path:
            scan.samedir_files.append(path)
        else:
            scan.subfolders.append(name)
```

At the very end of `find_imports_in_script`, replace

```python
                # If not a local module, add to scan.all_imports
                scan.all_imports.add(import_name)

    return scan
```

with

```python
                # If not a local module, add to scan.all_imports
                scan.all_imports.add(import_name)

    _record_what_sits_beside_the_script(scan, script_dir)
    return scan
```

`_module_file` already tells the three cases apart: it returns the path
itself for a source file, the `__init__.py` for a package, and None for a
compiled module or a folder without `__init__.py`.

In `src/veny/analysis/scan_state.py`, replace

```python
        samedir_files:         Local files found beside the script.
        subfolders:            Package subfolders found under the script.
```

with

```python
        samedir_files:         The user's own module files in the script's
                               folder.
        subfolders:            The names of the user's own packages in the
                               script's folder.
```

- [ ] **Step 7: Run the tests and see them pass**

Run: `pixi run python -m pytest -q tests/test_import_discovery.py`

Expected: `44 passed`

Run: `rg -n "samedir_files|subfolders" src/veny/analysis/imports.py`

Expected: no output. (`base_dir` still appears further down the file, in
`_register_constant_path_for_module`. That one is a different variable and
stays.)

- [ ] **Step 8: Take off the last marks, gate, commit**

Run: `pixi run python -m pytest -q tests/test_local_module_rules.py`

Expected: `2 failed, 29 passed`. The two are the cases marked
`_not_yet("Task 4")`, now passing under a strict `xfail`.

In `tests/test_local_module_rules.py`, delete both lines

```python
        marks=_not_yet("Task 4"),
```

and delete the helper, which nothing uses any more:

```python
def _not_yet(task: str) -> pytest.MarkDecorator:
    """Mark a case today's veny gets wrong; the named task removes the mark."""
    return pytest.mark.xfail(
        strict=True, raises=AssertionError, reason=f"fixed by {task}"
    )
```

Run it again. Expected: `31 passed`. Then
`rg -n "xfail|_not_yet" tests/test_local_module_rules.py` prints nothing.

Run the gate from Global Constraints. Expected suite: `606 passed`.

In `PROGRESS.md`, **Next action**: change `Task 4 of` to `Task 5 of`.

```bash
git add tests/test_import_discovery.py tests/test_local_module_rules.py
git add src/veny/analysis PROGRESS.md
git commit -m "fix: resolve an absolute import against the path folders only

process_import no longer looks beside the importing file, so a module
that merely sits next to the importer inside a package stops hiding an
install, and a helper's import resolves the way the script's does. A
package is tried before a module of the same name, as Python does. The
two 'beside the script' lists are filled from the script's own folder.

Co-Authored-By: Claude <noreply@anthropic.com>"
```

- [ ] **Step 9: Mutate every argument at the new call sites**

As in Task 3: Edit, run
`pixi run python -m pytest -q tests/test_import_discovery.py`, confirm the
named test fails, undo with Edit.

| # | Where | Change | A test that must fail |
|---|---|---|---|
| 1 | `find_imports_in_script` | `_record_what_sits_beside_the_script(scan, script_dir)` → `(scan, settings.cwd)` | `…only_what_sits_in_the_scripts_folder_is_reported_as_beside_it` |
| 2 | `_record_what_sits_beside_the_script` | `if module_file is None or path.parent != script_dir:` → `if module_file is None:` | the same test |
| 3 | `_record_what_sits_beside_the_script` | the same line → `if path.parent != script_dir:` | the same test |
| 4 | `_record_what_sits_beside_the_script` | `if module_file == path:` → `if True:` | the same test, and `test_the_scan_records_the_local_files_folders_and_sys_path_it_followed` |
| 5 | `process_import`, path-folder loop | add `and not ek.safe_is_file(root / f"{module_path_str}.py")` to the package test, so a module of the same name wins again | `test_a_package_beats_a_module_of_the_same_name_in_one_path_folder` |

Then `git status --short` must print nothing.

---

### Task 5: Close the records

**Goal:** Both specs and `PROGRESS.md` say what is now true: the regression
and row 8 are closed, what is still open is listed once, and the next action
is the whole-branch review.

**Files:**
- Modify: `docs/superpowers/specs/2026-11-26-local-module-rules-design.md` —
  the status line and three notes
- Modify: `docs/superpowers/specs/2026-11-26-relative-imports-design.md` —
  the status line
- Modify: `docs/superpowers/plans/2026-11-27-relative-imports.md` — the
  "Execution amendments" section at its end
- Modify: `PROGRESS.md` — **Next action** and the "Local modules by Python's
  rules" block

**Acceptance Criteria:**
- [ ] `rg -n "regression open|Open regression|not yet fixed" PROGRESS.md docs/superpowers/specs/2026-11-26-local-module-rules-design.md`
  prints nothing.
- [ ] `PROGRESS.md`'s **Next action** names the whole-branch review and no
  task of this plan.
- [ ] No file under `src/` or `tests/` changes.
- [ ] The full suite ends `606 passed`; mypy stays at 22.

**Verify:** `pixi run python -m pytest -q` → `606 passed`

**Steps:**

- [ ] **Step 1: Close items 1 and 10 in the earlier spec**

In `docs/superpowers/specs/2026-11-26-local-module-rules-design.md`, the
`**Status:**` paragraph at the top says `with one regression open (see "Not
fixed here", item 10) and amendments marked where they were made`. Change
those words to

```text
with the one regression it had (see "Not fixed here", item 10) fixed on
2026-11-27, and amendments marked where they were made
```

Then, under "Not fixed here":

Item 1 ("Row 8.") ends `from absolute imports in the scanner.` Append to
that item, as a new sentence in the same paragraph:

```text
**Closed 2026-11-27** by `2026-11-26-relative-imports-design.md`: an
absolute import is now resolved against the path folders only.
```

The paragraph under the heading "Open at `912d060`: one regression, and the
limits the last review measured" says `Item 10 is a regression this branch
introduced and must be fixed before it is merged.` Change that sentence to

```text
Item 10 was a regression this branch introduced; it was fixed on
2026-11-27, before any merge.
```

Item 10 begins `**REGRESSION, not yet fixed. A relative import of a
sub-folder without`. Change `**REGRESSION, not yet fixed.` to
`**REGRESSION, fixed 2026-11-27.` and append to the item:

```text
**Fixed** by `2026-11-26-relative-imports-design.md`: a relative import is
resolved against the importing file's own package and is never sent to
PyPI.
```

- [ ] **Step 2: Mark the relative-imports spec implemented**

In `docs/superpowers/specs/2026-11-26-relative-imports-design.md`, add one
sentence to the end of the `**Status:**` paragraph, with today's date:

```text
Implemented on branch `local-module-rules` by
`docs/superpowers/plans/2026-11-27-relative-imports.md` (<date>).
```

- [ ] **Step 3: Record what execution changed**

In this plan's last section, "Execution amendments", replace the one
sentence there with a numbered list of every correction made while the plan
was executed: the task and step, what the plan said, what was true. If
nothing was corrected, write `None.` Put a short note at each place in the
task text that an amendment touches.

- [ ] **Step 4: Bring PROGRESS.md up to date**

In **Current work**, replace the opening of the **Next action** paragraph,
from `**Next action:**` up to and including the sentence that ends `The
branch must not be merged before this lands.`, with

```text
**Next action:** **the whole-branch review of `local-module-rules`**, then
the owner decides on the merge and on releasing 0.2.5 (`RELEASING.md`). The
relative-import fix is complete: all five tasks of
`docs/superpowers/plans/2026-11-27-relative-imports.md` are on the branch,
which closes the regression (the earlier design's item 10) and row 8. The
suite ends `606 passed` with no expected failures; mypy is at 22. Nothing
is merged, pushed or released.
```

In the same paragraph, delete the sentence that begins `The fix wave's own
review found` and ends `rules" below).` It describes the regression as
open.

Change the heading

```text
### Local modules by Python's rules (2026-11-26): implemented on branch `local-module-rules`, one regression open, not merged or released
```

to

```text
### Local modules by Python's rules (2026-11-26): implemented on branch `local-module-rules`, not merged or released
```

Under that heading, replace the whole bullet that begins
`- **Open regression** (design item 10)` with

```text
- **The regression is closed** (design item 10), and so is row 8 (item 1).
  Inside a package, `from .zzsub import helpers` with no
  `pkg/zzsub/__init__.py` was sent to PyPI after the fix wave. The scanner
  now tells a relative import from an absolute one: a relative import is
  resolved against the importing file's own package and recorded under the
  file it reads, never under a name; an absolute import is resolved against
  the path folders only.
```

and replace the whole bullet that begins `- **Design for that fix:**` with

```text
- **Design and plan for that fix:**
  `docs/superpowers/specs/2026-11-26-relative-imports-design.md` (approved
  2026-11-27) and `docs/superpowers/plans/2026-11-27-relative-imports.md`,
  all five tasks complete. The suite is 558 → 606 passed with no expected
  failures left; mypy is at 22. What it leaves open is in that design's
  "Not fixed here" and, for two measured gaps, in Deferred items: "A dotted
  import is followed to its first component only" and "A file that imports
  its own name is sent to PyPI".
```

Delete the bullet that begins `- **Plan for that fix:**`; the bullet above
now covers it.

In the bullet that begins `- Release: not done, and not before that
regression is fixed.`, change those words to `- Release: not done.`

If the numbers the gate reports differ from `606 passed` and 22, write the
numbers the gate reports, and say why in "Execution amendments".

(Amended during execution: three more stale passages were found and
corrected. See "Execution amendments", 2.)

- [ ] **Step 5: Gate and commit**

Run the gate from Global Constraints. Expected suite: `606 passed`.

Run the check from the acceptance criteria. Expected: no output.

```bash
git add docs/superpowers PROGRESS.md
git commit -m "docs: record the relative-import fix as done

Co-Authored-By: Claude <noreply@anthropic.com>"
```

---

## Further mutations checked while planning

These were run against the finished code beside the ones in Tasks 2 to 4.
They are not call-site arguments, so no task repeats them; they are listed
so that a reviewer knows they were tried.

| Change | Tests that failed |
|---|---|
| Named branch: drop `self._record_import(key)` | `…recorded_under_its_targets_key_not_its_name` and five more |
| Bare branch: replace the `self.aliases[…] = f"{key}{_SEP}"` line with `pass` | `…functions_own_imports[module]`, `[renamed-module]`, `…base_is_followed[module]`, `…attribute_typed_through_a_relative_module_is_followed` |
| Bare branch: drop `self._record_import(key)` | `…each_name_of_a_bare_relative_import_is_resolved_on_its_own`, `…number_of_dots_reaches_the_lookup[bare]`, `…sub_package_reached_only_by_a_relative_import_is_read` |
| `_record_import`: also add to `top_level_imports` when inside a function | `…inside_a_function_belongs_to_that_function`, `…in_a_function_is_followed_only_when_it_is_called` |
| `find_imports_in_script`: drop the call to `_record_what_sits_beside_the_script` | `…only_what_sits_in_the_scripts_folder_is_reported_as_beside_it`, `test_the_scan_records_the_local_files_folders_and_sys_path_it_followed` |

## Whole-branch review and fix wave

Added on 2026-11-27 by the session that executed the plan. The scratch
ledger it is drawn from is deleted when the work is finished, so this
section is the record.

### What the review found

The review covered the whole branch against `main` (`13fb979..2d6db72`) and
measured about 45 layouts against plain Python, with a harness that runs any
source tree. Its verdict was "ready to merge with fixes". The relative-import
half was correct in every layout. The faults were all in what Task 4 did to
absolute imports.

- **C1, Critical.** With the lookup beside the importing file gone, an
  absolute import of a sibling inside a package was sent to PyPI in six
  layouts that plain Python, `main` and 0.2.4 all run: both orders of the
  dual-mode `try`/`except ImportError` import, an `if __package__` guard, a
  tool in a package folder that nothing imports (reached two ways), and a
  package that puts its own folder on `sys.path` through `__file__`. A real
  run of the first exited 1 with "Could not find a package that provides the
  import zzhelper". This is a gap in the approved design, not a slip in the
  code.
- **I1, Important.** The script's folder did not lead the path folders when
  `PYTHONPATH` already named it.
- **I2, Important.** Folders a script adds were searched in alphabetical
  order and after the script's folder, even for `sys.path.insert(0, ...)`.
  With a module of one name in two folders veny read the wrong one, in three
  layouts, two of which `main` got right.
- **Minor.** Gaps that are the same on `main` and in neither design (below);
  three comments that still said `ImportScan` has eight fields; missing
  tests for the layouts above and for a cycle of relative imports. The
  review also triaged the 17 Minor findings the task reviews had deferred:
  none had to be fixed before merge, five should be.

### Rulings made during execution

The owner has seen none of these. Each ends with what it costs if it is
wrong. Ruling 6 reverses part of what the owner approved.

1. **Before Task 1: keep the `_scan` helper in
   `tests/test_relative_imports.py`**, though it repeats about eight lines
   of a helper in `tests/test_import_discovery.py`. Each test module here
   owns its small helpers. Cost: one trivial dedup later.
2. **Before Task 1: keep the dotted-import test's expected value
   `{"zzinnertop"}`**, which is short of Python's answer by a recorded
   limit. Its docstring names the limit and what must change when it is
   lifted, and the assertion still fails on the bug it targets. Cost: a test
   edit when depth is fixed.
3. **Task 1: accept the implementer's commit message ("eight new cases")
   over the plan's ("nine").** The plan miscounted. Cost: none.
4. **Task 5: have the implementer correct three stale passages the plan had
   not listed**, and record them as amendment 2 below. The task's goal was
   that the records say what is true. Cost: a wording fix if one of the
   sentences should have stayed as history.
5. **Final review: package the code, not the documents.** The reviewer got
   the whole branch's diff limited to `src/`, `tests/` and `README.md`, and
   a second diff of this plan's range, and was told where the specs are. The
   two plans alone are about 5,600 lines. Cost: an inconsistency in a
   document the reviewer did not open goes unseen.
6. **C1: keep "path folders first", and add the importing file's folder back
   as a last resort.** A name found on no path folder but beside the
   importing file is tied to that sibling, as it was before this work, and a
   WARNING names both files. Row 8 goes back to being a recorded limit and a
   strict expected failure. Reason: the scan cannot tell the six layouts
   from row 8 without modelling which statements run, and by the owner's
   own earlier calls, sending a user's module to PyPI blocked the merge
   (item 10) while row 8 was "leave it". Cost: row 8, which the owner had
   asked to close, stays open, with a warning. To undo it, delete the
   last-resort block in `process_import` and row 8's `xfail`.
7. **I1: fix.** The script's folder is moved to the head of the path
   folders. Cost: none known.
8. **I2: fix, not record.** Folders one module adds are searched in
   statement order, and `sys.path.insert(0, ...)` puts a folder ahead of the
   script's own. Measured clean before it went in. Cost:
   `SysPathVisitor.paths` changes from a set to an ordered mapping, and five
   existing assertions in `tests/test_imports.py` change with it. The first
   design's item 14 is narrowed, not closed.
9. **Deferred minors: follow the reviewer's triage.** Fixed in the wave:
   `visit_Import` and `_register_import_name` use `_record_import`; the
   `name` line of `_relative_key`'s docstring; a test that a cycle of
   relative imports ends the scan; the "eight fields" comments. Fixed in the
   records: the two `PROGRESS.md` bullets and amendment 2's wording. Left:
   the rest, which are prose in test docstrings or cannot be reached today.
   Cost: none.
10. **Gaps that are the same on `main`: record, do not fix.** A call into a
    module first reached from inside a function; a call through a name a
    package re-exports, or through a module imported from a package; and
    `run.py` beside a package `run/`. They are in `PROGRESS.md`'s Deferred
    items. Cost: they stay open.
11. **The records of the fix wave were written by the executing session, not
    by the fix subagent**, because the rulings are its own to state. They
    are in the range the re-review read. Cost: none if the re-review is
    sound.

### The fix wave

One commit, `bbbe849`. It was built and measured in a scratch worktree
first, and the commit is byte-identical to the measured patch.

- With the new tests alone: `19 failed, 604 passed`.
- With the code: `622 passed, 1 xfailed` (row 8). mypy stays at 22; ruff and
  format are clean.
- All of the review's layouts now give Python's answer except the gaps in
  ruling 10 and two layouts Python itself refuses.
- Twelve mutations of the new call sites each failed a named test:

| Where | Change | A test that failed |
|---|---|---|
| `process_import`, last resort | level `1` → `2` | `…last_resort_and_is_said_out_loud` |
| the same call | `file_path` → `file_path.parent` | the same test |
| last resort | the name not tied to the sibling | the same test |
| last resort | `logging.warning` → `logging.debug` | the same test |
| `process_import` | the last resort tried before the path folders | `test_a_path_folder_beats_the_file_beside_the_importer` |
| `find_imports_in_script` | the script's folder added only when absent | `…leads_even_when_pythonpath_names_it_later` |
| `_analyze_module` | an `insert(0, …)` folder appended | `…put_at_the_front_of_sys_path_is_searched_first` |
| `SysPathVisitor.visit_Call` | any constant first argument leads | `…keeps_statement_order_and_marks_what_leads` |
| the same expression | no `isinstance` guard | the same test |
| `_analyze_module` | added folders sorted | `…in_statement_order[zfirst-asecond]` |
| `_put_first` | appends | `…leads_even_when_pythonpath_names_it_later` |
| `_put_first` | keeps the old entry | the same test |

The design carries the change in "Amendments after the whole-branch
review".

### The re-review of the fix wave

One scoped re-review, as the process allows, over `2d6db72..ef27822`. It
re-ran the review's 38 layouts at the new head and measured seven probes of
its own on `main`, on the head before the wave and on the head after it.

- **C1, I1, I2 and the minors taken into the wave: addressed.** The harness
  prints only the gaps recorded as the same on `main`, and the two layouts
  Python itself refuses.
- **The records: not addressed, narrowly.** Two sentences in the earlier
  spec still read as if row 8 were closed, and three claims in the two
  specs were too strong. Corrected in the commit that added this
  subsection.
- **New, Important.** The last-resort guess is kept by name, so a guess
  made for one file also answers the script's own import of that name. A
  script that says `import zzpypi`, beside a package whose unimported
  `zztool.py` says the same and has a `zzpypi.py` sibling, gets nothing
  installed and dies on its own import. That was right for the one commit
  between Task 4 and the fix wave, and is as on `main`.
- **New, Minor.** The guess is not revisited when a later module puts the
  real module's folder at the front of `sys.path`. Two packages that use the
  dual-mode import for same-named siblings share one guess. And
  `insert(0, x)` followed by `append(x)` loses the leading place.
- **Out of the wave's scope.** The dual-mode import inside a called function
  still goes to PyPI, on all three trees.

There is no second fix wave. The rulings on what the re-review left open,
continuing the list above:

12. **The by-name guess (Important): park it, and put it to the owner with
    ruling 6.** It is real. It is the other half of the same trade: tying
    the name is what makes the dual-mode layouts work through the scan's
    second pass, and the re-review confirmed that dropping the tie brings
    them back. Changing it means a guess that holds only for the file it
    was made for, which is new design work. Cost: a script whose own import
    shares a name with a guessed sibling is not given the package, as on
    0.2.4. It is in the design's "Not fixed here", item 6, and in
    `PROGRESS.md`'s Open questions.
13. **The two Minor consequences of the by-name guess: park them** in the
    same place. Cost: they stay open, as on `main`.
14. **`insert(0, x)` then `append(x)`: park it.** Real, and one line to fix,
    but it would be a second wave. It is a deferred item. Cost: a folder
    both inserted at the front and appended is searched after the script's
    own.
15. **The absolute import inside a called function: record it.** The same
    on `main`, and it needs the importing file carried with each
    function-level import. It is a deferred item. Cost: it stays open.
16. **The records: correct them in the executing session**, as in ruling
    11. This last commit of records has had no review. Cost: an error in it
    stands until the owner reads it.

## Execution amendments

Corrections made while the plan was executed. Each was a defect in this
plan, found by an implementer or a reviewer. The task text above carries a
note at each place. Task 5 checked this list against the implementers'
reports; it is complete.

1. **Task 1, Step 10, the commit message.** The plan said "Seven of the nine
   new cases". Task 1 adds eight cases, one in `CASES` and seven in
   `RUN_CASES`, and marks seven of them. The eighth marked case, row 8, was
   already in the file. The implementer wrote "eight", and the commit
   carries that.
2. **Task 5, three passages the plan did not list.** Task 5's acceptance
   check had four matches. Three more passages said the same in other words
   and were outside it: the "What the local-module rules work leaves wrong"
   bullet in `PROGRESS.md`'s Deferred items, the bullet under its Open
   questions, and the sentence about row 8 in the earlier spec's Problem
   section. The implementer found them by reading and they were corrected
   in a second commit. The note is at Task 5's Step 4.
3. **Task 5's records were overtaken by the whole-branch review.** Task 5
   wrote that row 8 was closed and that the suite ended `606 passed` with no
   expected failure. The review's fix wave reopened row 8 as a recorded
   limit, and the suite ends `622 passed, 1 xfailed`. The records were
   corrected in the commit that added "Whole-branch review and fix wave".
   Task 5's text above is left as it was executed.
