# Which Python runs the script — design

**Status:** approved by the owner on 2026-11-28, as drafted that day. Both
decisions the draft left open went the way it recommended; see "The owner's
decisions" at the end. Writing the plan amended three points, listed under
"Amendments made while planning". Implemented on branch `launch-interpreter`
by `docs/superpowers/plans/2026-11-28-launch-interpreter.md`; the live check
that plan adds ended `32 of 32 outcomes as expected`. Merged to `main` at
`f7174f9` on 2026-11-30 and released as 0.2.6 the same day. Everything in
"Measurements" was run, on veny 0.2.5 from PyPI and on two scratch
prototypes.
**Scope:** which interpreter veny launches the user's script with, on the two
paths where veny builds no environment of its own. No change to how imports
are scanned, classified, resolved, installed or cached.

## Problem

veny decides what a script needs against one Python and then, on two of its
four launch paths, runs the script under a different one.

It decides against the **target interpreter**: `ek.find_python()`, the first
of `python3` and `python3.12` on `PATH` that is at least 3.12. The
standard-library index, the alias probe and the throwaway environment that
answers "is this import already available" are all built from it. Only when
`PATH` has no such Python does veny's own interpreter serve.

It launches from four places in `pipeline.py`:

| Path | When | Launches today |
|---|---|---|
| 1. Nothing to install | every import is standard library, the user's own, or already available | `sys.executable`, veny's own interpreter |
| 2. Activated environment | `VIRTUAL_ENV` is set and that environment has every package the script needs | `sys.executable`, veny's own interpreter |
| 3. Cached or newly built environment | everything else | that environment's Python |
| 4. `--feeling-lucky` | the user asked for the last-used environment | the recorded interpreter |

Paths 3 and 4 are right. Paths 1 and 2 were right by accident under the old
alias install (`python3 ~/veny.py`), where veny's own interpreter *was*
`python3` on `PATH`. Under the documented install, `uv tool install veny`,
veny's own interpreter is a private one inside the tool's environment. It
need not be the same version as `python3`, and it has none of the packages
an activated environment holds.

Both faults were already recorded in `PROGRESS.md` as deferred items with no
owner, one found on 2026-08-23 (path 2) and one on 2026-11-25 (path 1). They
moved here when this design started. The path 2 entry asked for "its own plan
and its own user ruling" and for a live run from a tool install with the
package present in the activated environment, which nobody had done. It also
noted that phase 4c's guard fix (`d162cc6`) is what made path 2 reachable
from a tool install at all.

The path 1 entry measured the fault on veny 0.2.4 (`python3` was 3.12.16,
veny's own 3.13.14, and `import cgi` died as in row 2 below). It gave a
workaround that holds for path 1 until this ships: install the tool on the
interpreter `python3` names, with `uv tool install --python <that path>
veny`. There is no workaround for path 2 short of deactivating the
environment.

## Measurements (2026-11-28)

veny 0.2.5 was installed from PyPI with `uv tool install --python 3.13` into
a scratch tool directory, so veny's own Python was 3.13.15. Three scripts
were run through it: one that prints which Python it is running on, one that
says `import cgi` (standard library in 3.12, removed in 3.13), and one that
says `import yaml`.

The same shapes were then run through two prototypes, each installed as a
tool the same way:

- **per path**: path 1 launches the target interpreter, path 2 launches the
  activated environment's Python.
- **activated first**: an activated environment's Python launches the script
  on both paths; with none activated, path 1 launches the target interpreter.
  A `VIRTUAL_ENV` that names a folder with no Python in it is ignored, with a
  warning.

"veny's own" below means the tool environment's 3.13.15. "Dies" means the
script ended with `ModuleNotFoundError` after veny reported nothing wrong.

| # | Shape | 0.2.5 | per path | activated first |
|---|---|---|---|---|
| 1 | `python3` is 3.12; standard library only | runs on veny's own 3.13 | runs on `python3`, 3.12 | same |
| 2 | `python3` is 3.12; `import cgi` | **dies**: no `cgi` in 3.13 | runs | runs |
| 3 | `python3` is a different 3.13 install; standard library only | runs on veny's own | runs on `python3` | same |
| 4 | activated 3.12 environment has PyYAML; `import yaml` | **dies**: no `yaml` in veny's own | runs in the activated environment | same |
| 5 | activated 3.12 environment; standard library only | runs on veny's own 3.13 | runs in the activated environment | same |
| 6 | activated environment lacks PyYAML; `import yaml` | exit 1, told to deactivate | unchanged | unchanged |
| 7 | nothing activated; `import yaml` | cached environment | unchanged | unchanged |
| 8 | no `python3` of 3.12 or later on `PATH`; standard library only | runs on veny's own | unchanged | unchanged |
| 9 | activated 3.11 environment has PyYAML; `import yaml` | **dies** | runs in the activated environment | same |
| 10 | activated 3.11 environment; standard library only | runs on veny's own 3.13 | **runs on veny's own 3.13** | runs in the activated environment |
| 11 | `VIRTUAL_ENV` set but `PATH` not led by it; `import yaml` | **dies** | runs in the activated environment | same |
| 12 | `VIRTUAL_ENV` set but `PATH` not led by it; standard library only | runs on veny's own | runs on `python3` from `PATH` | runs in the activated environment |
| 13 | development shape (`python -m veny`, the same `python3` on `PATH`); standard library only | same interpreter | unchanged | unchanged |
| 14 | `VIRTUAL_ENV` names a folder that is gone; standard library only | runs on veny's own | runs on `python3` | runs on `python3`, with a warning |
| 15 | `VIRTUAL_ENV` names a folder that is gone; `import yaml` | **traceback**: `FileNotFoundError` | same traceback | warning, then the cached environment |
| 16 | development shape; activated 3.12 environment has PyYAML; `import yaml` | runs on veny's own, and passes only because the development environment happens to hold PyYAML | runs in the activated environment | same |

What the table shows:

- **Path 2 never works under a tool install** (rows 4, 9, 11). veny checks
  the activated environment, finds the package, and launches a Python that
  does not have it. Path 1 runs every standard-library-only script on a
  Python the user did not choose (rows 1, 3, 5), which fails outright when
  the two versions disagree about the standard library (row 2).
- **The two prototypes differ only in rows 10 and 12**, the two shapes where
  an environment is activated but `python3` on `PATH` is not its Python.
- **Row 15 is a crash that 0.2.5 already has** and that was recorded
  nowhere: a `VIRTUAL_ENV` left pointing at a deleted folder ends in a
  traceback as soon as the script needs a package.
- Rows 6, 7, 8 and 13 do not change under either prototype.

One more shape, measured on 0.2.5 only: `uv tool run` (uvx) puts the tool
environment's own folder at the head of `PATH`, so there `python3` *is*
veny's own interpreter and path 1 has nothing to disagree about. Path 2
fails there as in row 4.

The existing suite, run against each prototype in its own worktree, fails
exactly the tests that pin today's behaviour and passes the rest: four tests
under "per path", the same four and two more under "activated first" (they
are named under "Tests").

## Decision

**A script runs under the interpreter veny checked it against.**

1. If an environment is activated, veny checks the script's needs against
   that environment, so that environment's Python launches the script, on
   path 1 as on path 2.
2. With none activated, path 1 launches the target interpreter, the Python
   the script was classified against.
3. A `VIRTUAL_ENV` that names a folder with no Python interpreter in it is
   not an activated environment. veny says so in a warning and carries on as
   if the variable were unset.

**Owner decision A: "activated first" or "per path"?** Recommended:
activated first, as written above. It makes one rule out of two, and it
follows the owner's ruling of 2026-08-23, that `VIRTUAL_ENV` alone says
whether the user is in an environment. "Per path" is the
smaller change, but in row 10 it still runs the script on veny's own
interpreter, which is the fault this design exists to remove, and it lets
paths 1 and 2 disagree about which Python an activated environment means.
What "activated first" costs is in "Not fixed here", item 1.

**Owner decision B: ignore a stale `VIRTUAL_ENV`, or leave row 15 alone?**
Recommended: ignore it with a warning, as in point 3. Under "activated
first" some guard is needed anyway, or row 14 turns from a run into a
traceback; measured, before the guard was added to the prototype. The
alternative is to guard path 1 only and record row 15 as a known crash.

## Design

### Part 1: one function names the activated interpreter

A private function in `pipeline.py` answers "which interpreter did the user
activate, if any". It reads `last_used.active_virtualenv_dir()`, asks
`environment.venv_python_for` for that environment's Python, and returns it
only if the file is there. Otherwise it logs the warning below and returns
`None`:

```
VIRTUAL_ENV names <folder>, which has no Python interpreter in it. Ignoring it.
```

`pipeline.run` calls it once, after classification, and both no-build paths
use the answer. The path 2 package check uses it too, so the interpreter
that is checked and the interpreter that is launched cannot differ.

### Part 2: the two launches

- Path 1 launches the activated interpreter when there is one, and
  otherwise `environment.venv_build_interpreter(target.python_command)`.
  That function already resolves the target interpreter to an absolute path
  and already falls back to veny's own interpreter when `PATH` has no
  suitable Python (row 8), so the fallback stays where it is.
- Path 2 launches the activated interpreter.
- `sys.executable` no longer appears at any launch.

Neither path builds or caches anything new, and paths 3 and 4 are not
touched.

### Part 3: what the user sees

- Under a tool install, a script that needs nothing installed runs on
  `python3` from `PATH`, as it did under the alias install, and a script in
  an activated environment runs in that environment.
- The `Running command:` line names the interpreter that really runs the
  script. Today it names veny's own, which reads as if the activated
  environment had been used when it was not.
- One new warning, in Part 1. No new option, and no message is removed.

### Part 4: tests

Unit tests, in `tests/test_cli_entry_point.py`:

- Four tests pin the launch under `sys.executable` and change to pin the
  rule instead:
  `test_main_runs_the_script_under_the_running_interpreter_when_nothing_is_missing`,
  `test_a_satisfied_surrounding_virtualenv_runs_the_script_under_it`,
  `test_every_launch_announces_the_command_it_is_about_to_run` and
  `test_every_launch_path_passes_the_scripts_own_arguments_through`.
  Their fixture makes `ek.find_python` answer the bare name `"python3"`,
  which resolves to a different file on every machine. The fixture gets a
  target interpreter of its own, distinct from the one running the tests,
  so a test can tell the target from veny's own.
- Two tests activate a folder that holds no interpreter and need one put
  there: `test_main_checks_the_surrounding_virtualenv_against_this_runs_imports`
  and `test_main_checks_the_virtualenv_it_is_running_inside`.
- New tests, one per line of the rule: nothing activated launches the
  target; no target on `PATH` launches veny's own; an activated environment
  launches its own Python on path 1 and on path 2; a `VIRTUAL_ENV` naming a
  missing folder, and one naming a folder without an interpreter, each warn
  and behave as unset on both paths.

End-to-end tests, real subprocesses and no network: one per no-build path.
Each puts a second interpreter in front of veny (built with the standard
library's `venv`), runs veny on a script that prints which Python it is
running under, and takes the expected answer from the interpreter the test
set up. The plan has to confirm these can run without PyPI; if path 2's
cannot, it stays a unit test and the live run below carries the evidence.

Live run before release: the sixteen shapes above, through the built wheel
installed as a tool, with the same measuring script. The script, the
prototypes' patches and today's results are kept in the gitignored
`.superpowers/scratch/2026-11-28-launch-interpreter/`.

### Part 5: documentation

- `README.md`: a short paragraph under "Quick usage" saying which Python
  runs the script: the activated environment's if one is activated, a cached
  environment's if packages are needed, otherwise `python3` from `PATH`.
- `PROGRESS.md`: the two deferred items moved here (done with this draft).

## Not fixed here

1. **Classification still uses the target interpreter when the activated
   environment's Python is a different one** (rows 9 to 12). The
   standard-library index comes from the target, and the script runs in the
   activated environment. By reading the code, not by measurement: a module
   that is standard library for the target but missing from the activated
   Python would make the script die on launch, as it would under plain
   `python3` in that environment. The other direction is caught, and was
   measured: in an activated 3.11 environment, `import distutils` (gone
   from 3.12) is treated as a package, the path 2 check finds it in the
   activated environment, and the script runs there. Closing the first
   direction means classifying against the activated interpreter, including
   Pythons older than 3.12, which veny does not do anywhere today.
2. **An environment entered by running its interpreter directly**, without
   activation, is still not seen. That is the accepted cost of the
   2026-08-23 ruling and is unchanged.
3. **"Already available" is judged in a bare environment built from the
   target, and path 1 launches the target itself.** The script therefore
   also sees whatever is installed in that Python. This is what the alias
   install did, and it is a superset of what was checked.
4. **`venv_build_interpreter` now also names the interpreter for a launch.**
   Its name says less than it does. The plan updates its docstring and does
   not rename it.
5. **Windows** is untested here, as elsewhere.

## Release

This would ship as 0.2.6. The release follows `RELEASING.md` and is a
separate, owner-triggered step. (It shipped as 0.2.6 on 2026-11-30.)

## The owner's decisions

The draft put two decisions to the owner, who approved it as written on
2026-11-28:

- **A: "activated first".** An activated environment's Python launches the
  script on both no-build paths. "Per path" is not built.
- **B: a stale `VIRTUAL_ENV` is ignored, with a warning.** Row 15's
  traceback goes away with it.

## Amendments made while planning (2026-11-28)

Writing the plan (`docs/superpowers/plans/2026-11-28-launch-interpreter.md`)
meant building the whole change once in a scratch worktree. Three points
came out differently from the draft above.

1. **The suite's own fixture removes `VIRTUAL_ENV`** (the plan's Task 2).
   Part 4 did not list this. Started from inside an activated environment,
   today's suite fails 25 tests, because every test that drives a run with a
   missing import takes the activated-environment branch; after this change
   path 1 reads the variable too. The fixture that already isolates `HOME`
   and the working directory now removes the variable as well.
2. **The live run is a committed script, `scripts/launch_shapes.py`** (the
   plan's Task 5), beside `scripts/smoke-install.sh`, not the scratch script
   Part 4 names. It installs 0.2.5 and the candidate wheel itself, checks
   every outcome against an expected one, and exits non-zero on any
   difference. It runs seventeen shapes: the sixteen above and the `import
   distutils` case from "Not fixed here", item 1. The interpreters it puts
   on `PATH` are virtual environments, so every outcome is a folder the
   script built. Each veny gets its own copy of the script folder: veny
   keeps a script's last-used record beside the script, and with one shared
   folder the candidate was handed the baseline's cached environment (the
   script's first run ended 30 of 32 for that reason).
3. **Four real-run tests, not two** (the plan's Task 1). Part 4 asked for
   one per no-build path. The plan adds one for decision A (`VIRTUAL_ENV`
   and `PATH` naming different environments) and one for decision B (a
   stale `VIRTUAL_ENV`). All four run offline. The path 2 test puts a third
   interpreter on `PATH`, so veny's own, the target and the activated
   environment are all different.
