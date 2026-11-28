# Relative imports by Python's rules — design

**Status:** approved by the owner on 2026-11-27, as drafted on 2026-11-26.
The one decision the draft left open went the way it recommended; see "The
owner's decision". Writing the plan amended three points, each marked where
it applies and listed under "Amendments made while planning" at the end.
Implemented on branch `local-module-rules` by
`docs/superpowers/plans/2026-11-27-relative-imports.md` (2026-11-27).
**Scope:** how the scanner treats `from .x import y` and its relatives, and
where it looks for an absolute import. This is ruling 5 of
`2026-11-26-local-module-rules-design.md` ("item 10 is fixed the full way"),
done on the same branch, `local-module-rules`, before any merge. No change to
how packages are resolved, installed, cached or run.

## Problem

The scanner has one kind of import: a top-level name.
`ImportFunctionCollector.visit_ImportFrom` never reads `node.level`, so
`from .x import y` is recorded as the name `x`, exactly like
`from x import y`, and `from . import x` is dropped. Every name then goes
through `process_import`, which looks beside the importing file first and
keeps what it finds in one map from name to file, `scan.custom_modules`.

So a relative import is recognised only by the accident of that lookup, an
absolute import inside a package is satisfied by a sibling Python cannot
reach, and one name stands for two different things.

Measured on 2026-11-26 with real veny runs (`--justprint --offline`, started
as the `veny` command from `proj`). Names are made up so that PyPI cannot
have them. `main` at `13fb979` and the branch at `1c3f4ec` give the same
answer in every row.

| # | Layout | What Python does | What veny does |
|---|---|---|---|
| 1 | `pkg/mod.py` has `from .zzsub import helpers`; `pkg/zzsub/helpers.py`, no `pkg/zzsub/__init__.py` (item 10) | runs | asks PyPI for `zzsub` |
| 2 | `pkg/mod.py` has `from .zzcore import f`; `pkg/zzcore.<tag>.so` | finds it | asks PyPI for `zzcore` |
| 3 | `pkg/sub/mod.py` has `from ..zzup import y`; `pkg/zzup.py` | runs | asks PyPI for `zzup` |
| 4 | `pkg/mod.py` has `import zzsibling`; `pkg/zzsibling.py` (row 8) | `ModuleNotFoundError` | skips the install |
| 5 | `pkg/mod.py` has `from .zzdist import y`; `pkg/zzdist.py`; the script has `import zzdist` | `ModuleNotFoundError` for the script's import | skips the install |
| 6 | `pkg/__init__.py` has `from . import zzsubpkg`; `pkg/zzsubpkg/__init__.py` imports `zzsubdep` | needs `zzsubdep` | never reads the sub-package; installs nothing |
| 7 | `pkg/zzmod.py` has `def g(): from .zzsubpkg import h`, and `g` is called; `pkg/zzsubpkg/__init__.py` imports `zzlazydep` | needs `zzlazydep` | asks PyPI for `zzsubpkg`; misses `zzlazydep` |
| 8 | `proj/zzx.py` imports `zzfroma`; on `PYTHONPATH`, `pp/helper.py` has `import zzx` and `pp/zzx.py` imports `zzfromb`; the script imports `helper` | imports `proj/zzx.py` only | reads both; installs `zzfromb` too |

Python's answers were measured, not assumed: rows 1, 3 to 8 by running the
script, rows 1 to 3 also by `importlib.util.find_spec(".name", package)`.

Row 1 is a regression only against this branch's own earlier commits: at
`7bd9e10` the branch installed nothing for `zzsub`, and `912d060` took that
away. `main` never handled it.

One thing in this area works and must keep working. `pkg/__init__.py` has
`from .zzmod import g` and calls `g()`; `g` imports `zzfn` and an uncalled
function imports `zzunused`. veny installs `zzfn` only.

## Decision

- A **relative** import is resolved against the importing file's own package
  folder, one folder up per extra dot. It never names a distribution, so it
  never reaches PyPI and never appears among the names veny reports,
  whether or not the target exists.
- An **absolute** import is resolved only against the path folders, in
  order: the script's folder, each `PYTHONPATH` folder, each folder the
  script adds. The lookup beside the importing file goes.
- For the script itself, and for a module directly in a path folder, the two
  give the same answer, so nothing changes there.

## Design

### Part 1: the collector tells the two kinds apart

- `visit_ImportFrom` reads `node.level`. A statement with dots is resolved
  where it is read, by a new function that takes the importing file, the
  level and the first name after the dots. For `from . import a, b` each
  imported name is tried.
- What it can find, and what happens next:
  - `x.py`: the file is read for its own imports.
  - `x/__init__.py`: the package is read as a local package is read today,
    its `__init__.py` and the modules directly inside it.
  - a compiled module, a folder without `__init__.py`, or nothing (an
    attribute of the package, such as `from . import __version__`): there is
    nothing to read, and nothing is installed.
- A resolved relative import is recorded under the path of the file it
  resolves to, which is the key the call graph already uses for a module.
  It is never entered in `scan.custom_modules` under a bare name. A relative
  name therefore cannot be mistaken for a top-level one (row 5), and two
  packages that each have a `util.py` are never confused.
- A name bound by a relative import (`g` in `from .zzmod import g`, `m` in
  `from . import m`) is tied to that file in the call graph, so a call
  through it still reaches the function's own imports.
- A relative import inside a function is resolved against the file that
  contains it and is followed only when the function is reachable, like any
  other import there (row 7).

### Part 2: absolute imports use the path folders only

- `process_import` loses its two lookups beside the importing file. The
  path folders already begin with the script's folder.
- Inside one path folder a package is tried before a module of the same
  name, as Python does. (Added while planning; see "Amendments made while
  planning", 1.)
- This closes row 4 (row 8 of the first design, its item 1) and row 8 above.
  It also removes the fault the first design noted in passing: an import
  inside a function was resolved against the script's folder, whichever file
  contained it. An absolute import no longer depends on where the importing
  file sits. One old guard still reads the importing file's name; see "Not
  fixed here", item 5.

### Part 3: what the user sees

- "Your own modules (nothing is installed for these)" lists absolute names
  only. Today a relative import puts its bare name there (`zzmod`), which
  claims something false about `import zzmod`. Files reached through
  relative imports still appear in the "Processing module" lines.
- "Imported files in the same directory as the script" and "Imported
  subfolders" stay. They are filled from what is found in the script's own
  folder, which is what they say. Today a sibling inside a package is listed
  there too. The scan fills them when it finishes, from its map of the
  user's own modules: the entries whose file or package sits in the script's
  folder.
- Nothing else changes: no new flag, no new message.

### Part 4: tests against the interpreter

- Rows 1 to 8 and the keep-working layout become rows of
  `tests/test_local_module_rules.py`; row 4 is the existing row 8 with its
  `xfail` removed.
- Rows 1, 3, 5, 6, 7, 8 and the keep-working layout are judged by running
  the script under plain Python. Each layout lacks at most one package, so
  the run either finishes or dies with `ModuleNotFoundError` for one name,
  and veny's list of packages to install must be exactly that name, or
  empty. That one comparison covers what the draft asked for separately: the
  relative name is not listed, the package its target imports is, and in
  row 8 the namesake's package is not. (Changed while planning; see
  "Amendments made while planning", 2.)
- Row 2, the compiled sibling, cannot be run, because the test's extension
  module is an empty file. Python's answer there is
  `importlib.util.find_spec(".zzcore", "pkg")` in a real interpreter beside
  the script, and veny must not list the name.
- Unit tests come first and are seen to fail, following the `test-design`
  skill: the resolution function over each kind of target and each level;
  the collector for the three statement forms, at top level and inside a
  function; the call graph through a relative name, a relative module and a
  base class imported relatively; and the scan's wiring. Every argument at
  each new call site is mutated and a named test must die.
- Gates: ruff, ruff format and pytest green; mypy no higher than 22.

### Evidence that this is enough

A throwaway copy of `src/` with these changes (about 60 lines in
`imports.py`, `scan.py`, `scan_state.py` and `call_graph.py`) was run
through the same layouts: every row gave Python's answer, and the
keep-working layout still installed `zzfn` only. The existing suite, run
against that copy, moved one test:
`test_the_scan_records_the_local_files_folders_and_sys_path_it_followed`,
which pins the two "same directory" fields the prototype had stopped
filling. Part 3 keeps them filled.

Two call-graph details came out of the prototype and belong to the plan: an
attribute read through a relative module needs no dot between the module's
key and the attribute, and a base class named through a relative import
must be split on the call graph's own separator, not on the first dot.
Planning found a third place with the first fault: a type annotation that
names a class through a relative module (`thing: zzthing.Thing`).

## Not fixed here

1. **Depth.** An import is followed to its first component only, relative
   or absolute. `from .a.b import c` reads package `a` and the modules
   directly inside it, not `a/b/` when `b` is a sub-package. The absolute
   form of this is the decision below.
2. **Modules in a folder without `__init__.py`** are still not read for
   their own imports (item 4 of the first design), through a relative import
   too. In row 1, `helpers.py` is not read.
3. **A relative import Python refuses.** A relative import in the script
   itself or in a module with no parent package
   (`ImportError: attempted relative import with no known parent package`,
   measured), and one that climbs above the top-level package, are resolved
   by folder as if they were legal. veny installs nothing for them and says
   nothing; the run fails in Python either way.
4. Items 11 to 16 of the first design stand. Its items 1 and 10 close.
5. **A file that imports its own name.** `process_import` leaves an import
   unresolved when its name equals the importing file's stem. Measured on
   2026-11-27, on the branch at `b3e876f` and again with this design built:
   - `run.py` containing `import run` runs under plain Python; veny asks
     PyPI for `run`.
   - `pkg/zzx.py` containing `import zzx`, with a `zzx.py` beside the script
     that imports `zzfromtop`: Python needs `zzfromtop`; veny asks for `zzx`
     and never reads the top-level file.

   Removing the guard gave Python's answer on both, with the suite green,
   in a scratch copy. It is left out because it is a third change to how
   absolute imports resolve and the draft the owner approved did not name
   it. It is a deferred item in `PROGRESS.md`.

## The owner's decision

**A dotted absolute import is not followed into a sub-package.** Found while
measuring; it is on `main` too and is in no earlier list. With
`pkg/sub/mod.py` importing `zzdeep`, a script that says `import pkg.sub.mod`
gets nothing installed: only `pkg/__init__.py` and the modules directly in
`pkg/` are read. Python needs `zzdeep` (measured). The script dies at that
import after veny reports success.

The draft put two options to the owner:

- **Record it** (recommended). It is about how far an import is followed,
  not about telling relative from absolute, and it would also want item 2
  above done with it. It becomes a deferred item with this measurement, and
  this branch stays one fix.
- **Fix it here.** The scanner then follows every component of a dotted
  import, relative and absolute, which closes items 1 and 2 above as well.
  That is roughly a second piece of work the size of this one, on a branch
  that is already waiting to merge.

**Decided 2026-11-27: record it.** The owner approved the draft as written
and named neither option, so the recommended one stands. The gap is a
deferred item in `PROGRESS.md` ("A dotted import is followed to its first
component only"), with this measurement, and is not touched by this work.

## Amendments made while planning (2026-11-27)

The plan, `docs/superpowers/plans/2026-11-27-relative-imports.md`, was
written by building the change in a scratch copy and running it. That
turned up three things the approved draft did not say. The text above
carries each one.

1. **A package before a module, inside one path folder.** With
   `zzboth/__init__.py` and `zzboth.py` beside a script that says
   `import zzboth`, Python imports the package (measured). veny tried the
   file first, in both of its lookups, and read the package as well only by
   an accident of the lookup Part 2 removes. Part 2 as drafted would
   therefore have turned "reads both, installs for both" into "reads the
   wrong one". The path-folder lookup now tries the package first, and the
   new relative lookup does the same.
2. **The oracle for the new rows is a real run.** The draft asked
   `find_spec` about each relative name. `find_spec` imports the parent
   package to answer, so it cannot be asked about a layout whose package
   imports a made-up name, which is every row that proves veny read the
   right file. Running the script and reading the `ModuleNotFoundError` is
   the stronger check and needs no second expectation.
3. **The own-name guard stays**, so one sentence of Part 2 was too strong.
   See "Not fixed here", item 5.
