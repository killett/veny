# Relative imports by Python's rules — design

**Status:** approved by the owner on 2026-11-27, as drafted on 2026-11-26.
The one decision the draft left open went the way it recommended; see "The
owner's decision". Writing the plan amended three points, each marked where
it applies and listed under "Amendments made while planning" at the end.
Implemented on branch `local-module-rules` by
`docs/superpowers/plans/2026-11-27-relative-imports.md` (2026-11-27). The
whole-branch review then changed Part 2: the importing file's folder is kept
as a last resort, so row 4 is a recorded limit again and is not closed. That
was decided while the plan was executed, **without the owner**; see
"Amendments after the whole-branch review" at the end. It was put to the
owner afterwards, and the branch was merged to `main` with it in place, at
`d91a65a` on 2026-11-27, and released as 0.2.5 on 2026-11-28.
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
- An **absolute** import is resolved against the path folders, in order:
  the script's folder, each `PYTHONPATH` folder, each folder the script
  adds. The lookup beside the importing file is no longer the first place
  looked. (As approved, this bullet said "only against the path folders" and
  that the lookup "goes". The whole-branch review found that too strong: the
  lookup stays as a last resort, with a warning. See "Amendments after the
  whole-branch review", 1.)
- For the script itself, and for a module directly in a path folder, the two
  give the same answer, so nothing changes there. (With the last resort one
  thing can: a guess made for a module inside a package also answers the
  script's own import of that name. See "Not fixed here", item 6.)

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
  packages that each have a `util.py` are not confused through their
  relative imports. (Through absolute imports of same-named siblings they
  still can be; see "Not fixed here", item 6.)
- A name bound by a relative import (`g` in `from .zzmod import g`, `m` in
  `from . import m`) is tied to that file in the call graph, so a call
  through it still reaches the function's own imports.
- A relative import inside a function is resolved against the file that
  contains it and is followed only when the function is reachable, like any
  other import there (row 7).

### Part 2: absolute imports use the path folders first

(The heading said "only" as approved. See "Amendments after the whole-branch
review", 1.)

- `process_import` loses its two lookups beside the importing file as the
  first places it looks. The path folders already begin with the script's
  folder. One lookup beside the importing file comes back after the path
  folders, and a hit there is reported with a warning.
- Inside one path folder a package is tried before a module of the same
  name, as Python does. (Added while planning; see "Amendments made while
  planning", 1.)
- This closes row 8 above. Row 4 (row 8 of the first design, its item 1) was
  closed by the plan and reopened by the whole-branch review; see "Not fixed
  here", item 6. It also removes the fault the first design noted in
  passing: an import inside a function was resolved against the script's
  folder, whichever file contained it. An absolute import that is found on a
  path folder no longer depends on where the importing file sits. One old
  guard still reads the importing file's name; see "Not fixed here", item 5.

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
  `xfail` removed. (After the whole-branch review row 4 carries its `xfail`
  again, and six rows were added: three for the layouts the review found,
  three for the order of the path folders.)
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
4. Items 11 to 13, 15 and 16 of the first design stand. Its item 10 closes.
   Its item 1 is narrowed and is item 6 below. Its item 14 is narrowed; see
   "Amendments after the whole-branch review", 3.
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
6. **A sibling of the importing file still satisfies an absolute import
   (row 4).** With `pkg/mod.py` saying `import zzsibling` and a
   `pkg/zzsibling.py` beside it, Python raises `ModuleNotFoundError` unless
   `pkg/` is on `sys.path`; veny installs nothing for the name. The plan
   closed this and the whole-branch review reopened it, because closing it
   broke scripts that run ("Amendments after the whole-branch review", 1).
   What is left of the old fault is narrower than it was before this work:
   the path folders are searched first, the sibling is tried last, and veny
   logs a warning that names the importing file and the sibling.

   The guess is kept by name, as it was on `main`. The re-review of the fix
   wave measured what that costs. All three of these were right for the one
   commit between Task 4 and the fix wave, and all three are now as they are
   on `main`:
   - The guess answers the script's own import of the same name. The script
     says `import zzpypi`, which only a package can satisfy. `pkg/zztool.py`,
     which nothing imports, also says `import zzpypi` and has a
     `pkg/zzpypi.py` beside it. veny installs nothing, and the script dies
     on its own import.
   - The guess is not revisited when a module read later puts a folder
     holding the real module at the front of `sys.path`.
   - Two packages that each use the dual-mode import for a same-named
     sibling share one guess, so a call in the second package is followed
     into the first one's sibling.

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

## Amendments after the whole-branch review (2026-11-27)

The plan's last step was a review of the whole branch, which measured about
45 layouts against plain Python. It found three faults in Part 2. All three
were fixed in one fix wave (`bbbe849`). The first fix reverses part of what
the owner approved, and **the choice was made by the session executing the
plan, not by the owner**, who may reverse it. The plan's section "Whole-
branch review and fix wave" lists that ruling and the others.

1. **The importing file's folder is kept, as a last resort.** Part 2 assumed
   that an absolute import inside a package never means a sibling. In six
   layouts that plain Python runs, and that `main` and 0.2.4 run, it does,
   or the statement never executes. veny asked PyPI for the sibling's name
   and refused the script ("Could not find a package that provides the
   import zzhelper"):

   | Layout | In `pkg/` |
   |---|---|
   | dual-mode import | `try: from .zzhelper import f` / `except ImportError: from zzhelper import f` |
   | the same, the other way round | `try: import zzhelper` / `except ImportError: from . import zzhelper` |
   | a guard | `if __package__: from . import zzhelper` / `else: import zzhelper` |
   | a tool nothing imports | `zztool.py` says `import zzhelper`; the script imports another module of the package. The scan reads every module of a package it follows. |
   | the same package, reached relatively | as above, through `from . import pkg` |
   | its own folder on the path | `__init__.py` runs `sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))`, then `import zzhelper` |

   The scan cannot tell these from row 4 without modelling which statements
   run. One of the two has to give. Sending a user's own module to PyPI is
   the worse mistake: it refuses a working script, or installs a stranger's
   package over the user's file. It is also the kind of fault that blocked
   the merge once already (the first design's item 10), while the owner's
   first call on row 4 was to leave it.

   So the path folders are searched first, as designed. A name found in
   none of them is looked for beside the importing file, a package before a
   module. A hit is tied to the name as it was before this work, so calls
   through it are followed, and veny logs a warning naming the importing
   file and the sibling. Row 4 is "Not fixed here", item 6, and its
   differential row is a strict expected failure again.

2. **The script's folder leads even when `PYTHONPATH` names it.** It was put
   at the head of the path folders only when absent. With
   `PYTHONPATH=pp:proj`, or `PYTHONPATH=pp:` and veny started from the
   script's folder, a module of one name in both was read from `pp`. Python
   reads the script's. The lookup beside the importing file used to hide
   this.

3. **Folders a script adds are searched in the order Python searches them.**
   The first design's item 14 said they come after `PYTHONPATH` even for
   `sys.path.insert(0, ...)`. With the lookup beside the importing file no
   longer first, that reached further: with a module of one name in two
   folders, veny read the one Python does not import, where `main` read the
   right one or both. The review measured three layouts, each with
   `X/zzhelper.py` importing `zzutil`: `insert(0, lib)` against a namesake
   beside the script; the same against one on `PYTHONPATH`; and two
   appended folders whose statement order is not alphabetical. Now the
   folders one module adds are searched in statement order, and a folder
   inserted at index 0 goes ahead of the script's own. Still not modelled:
   when a statement runs relative to the imports around it, and the order
   between folders added by different modules.

After the fix wave every layout the review measured gives Python's answer,
except two that plain Python itself refuses (a relative import in the
script; a target that does not parse) and those the review found to be the
same on `main` and outside this design. Those are deferred items in
`PROGRESS.md`: a call into a module first reached from inside a function; a
call through a name a package re-exports, or through a module imported from
a package; and the own-name guard of item 5 in a form with a package beside
the script. The suite ends `622 passed, 1 xfailed`; the expected failure is
row 4.

The fix wave had one scoped re-review, which re-ran the review's layouts
and added seven of its own. It confirmed the three fixes. It also found
what the last resort costs beyond row 4, now listed under "Not fixed here",
item 6, and two smaller things:

- `sys.path.insert(0, x)` followed by `sys.path.append(x)` of the same
  folder loses the leading place, because the later statement overwrites
  the earlier one's mark. Python keeps the folder at index 0.
- The dual-mode import, and the package that adds its own folder, are still
  sent to PyPI when the absolute import sits inside a called function. That
  is the same on `main`: the scan's second pass does not know which file
  holds an import, so the last resort looks beside the script.

Nothing further was changed. The process allows one fix wave, and what
remains is the owner's decision; `PROGRESS.md`'s Open questions puts it.
