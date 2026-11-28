# Local modules by Python's rules — design

**Status:** approved 2026-11-26 and implemented on branch
`local-module-rules`, with the one regression it had (see "Not fixed here",
item 10) fixed on 2026-11-27, and amendments marked where they were made.
Merged to `main` at `d91a65a` on 2026-11-27 and released as 0.2.5 on
2026-11-28.
Parts 1, 3 and 4 follow the direction the owner approved in conversation
that day. Part 2 was found while writing this document, and the owner ruled
it in; see "Rulings" at the end.
**Scope:** how veny decides that an imported name needs no package installed,
because it is the user's own code or is already available. Removes the
custom-module pickle cache and the directory-tree search, keeps the launch
directory out of veny's helper subprocesses, adds two log messages, and
tests the result against the interpreter itself. No change to how packages
are resolved, installed, cached or run.

## Problem

Apart from names it is told never to install, veny installs nothing for an
import name in three cases: the name is standard library, the name is a
"custom module" (the user's own code), or the target interpreter can already
import it. The second and third are decided from
evidence that has nothing to do with what Python will do when the script
runs. A file or folder that merely shares a name with a package is enough to
make veny skip the install, and the script then dies with
`ModuleNotFoundError`.

Measured on `main` at `13fb979` on 2026-11-26, with veny launched the way the
console script launches it (a launcher file in its own `bin` folder), unless
a row says otherwise. Names are made up so that PyPI cannot have them.

| # | Layout | What Python does | What veny does |
|---|---|---|---|
| 1 | An old `.veny_custom_modules_*.pkl` in the launch directory maps `yaml` to an unrelated `~/oldstuff/yaml.py` | needs PyYAML | skips the install (veny 0.2.4 from PyPI, 2026-11-25 rehearsal) |
| 2 | A stray file two folders below a `PYTHONPATH` folder | cannot import it | skips the install |
| 3 | A stray file below the launch directory, veny run as `python -m veny` | cannot import it | skips the install |
| 4 | A stray file in the launch directory; the script lives in another folder | cannot import it | reports "YES - installed", skips the install |
| 5 | A data folder `yaml/` holding no Python files, beside the script | imports the real PyYAML when it is installed | reports "YES - installed", skips the install |
| 6 | The launch directory holds a file that writes a marker when imported; the script, elsewhere, imports that name | never imports it | executes the file during analysis, even with `--justprint` |
| 7 | The launch directory holds a file called `json.py` | not involved | veny's interpreter probe executes it and alias resolution degrades |
| 8 | Inside a package, a file beside a module that imports that name absolutely | cannot import it | skips the install |

The launch directory is the directory veny is started from.

Two causes account for rows 1 to 7.

**Cause A, rows 1 to 3: the cache and the tree search.**
`analysis/custom_modules.dict_of_custom_modules` loads the newest pickle in
the launch directory and never invalidates it. With no pickle it walks every
non-standard directory on veny's *own* `sys.path`, recursively, and maps each
`.py` file stem and each `__init__.py` folder, at any depth, to its bare
name. `classify.split_imports` treats every name in that map as a custom
module. Python only imports top-level names from a path folder, and veny's own
`sys.path` is not the script's. In the rehearsal, deleting the pickle made the
next `--justprint` list `yaml` as uninstalled. Pickles from before the
2025-09-10 rename are named `.mypy_*`, do not match, and are inert.

What veny's own `sys.path` holds depends on how veny was started: the
launcher's folder plus `PYTHONPATH` for the `veny` command, and the launch
directory plus `PYTHONPATH` for `python -m veny`, which is what `pixi run
veny` uses.

**Cause B, rows 4 to 7: the helper subprocesses see the launch directory.**
Four helpers each run `python -c ...`: `verify.run_import_check_in_venv`,
`alias_index.probe_interpreter`, `stdlib_index.for_interpreter` and
`cache_search.installed_state_in_venv`. For `-c`, Python puts the current
directory first on `sys.path`. The import check calls `import_module`, so any
module in the launch directory satisfies it and is executed, and any folder
there satisfies it as a namespace package. The other three import `json`, so
a file of that name in the launch directory is executed and the probe fails.

(Amended during execution, 2026-11-26: this document first named only the
first two helpers. The other two were found in review, where a stray
`json.py` was reproduced running under both.)

Row 8 has a third cause and is not fixed here; see "Not fixed here".
(Narrowed on 2026-11-27 by the follow-up design, not closed; see the note
under item 1 there.)

### Why the tree search exists

The single-file veny ran as `python3 ~/veny.py`. With `veny.py` in the home
directory, its `sys.path[0]` was home. The walk therefore recognised any
module of the user's
anywhere under home, and the pickle existed because that walk was slow. The
packaged veny's own `sys.path` holds nothing of the user's, so the search has
lost its purpose and kept its hazards.

Measured by calling the walk directly on two directories, which is what
`python -m veny` started there would walk:

- This container's home: 3.6 s, 617 names, including `numpy`, `requests` and
  `click`, all pointing into `~/.cache/uv`, the cache uv fills when veny
  installs packages.
- `/workspace`: 0.4 s, 135 names, including `typing_extensions`, pointing at a
  conda test file under `.pixi`.

For the `veny` command the walk covers only the launcher's folder and
`PYTHONPATH`. It took 5 ms here.

## Decision

veny installs nothing for a name only when one of these holds:

1. It is standard library (unchanged).
2. It is the user's own: a module or package at the **top level** of a folder
   Python will search for this script. Those folders are the importing file's
   folder (unchanged), each `PYTHONPATH` folder, and each folder added by a
   `sys.path` line veny can read (unchanged). (Since the follow-up design,
   2026-11-27, the importing file's folder is searched last, not first, and
   a hit there is reported with a warning.)
3. The target interpreter already provides it, judged **without** the launch
   directory on the path.

No cache, no tree search, and no dependence on how veny was started or on
files left behind by an older veny.

## Design

### Part 1: the cache and the tree search go

- `analysis/custom_modules.py` loses `dict_of_custom_modules`, the pickle
  load and save, and the filename helpers that only match pickle names. It
  gains `pythonpath_roots(settings, environ)`, which returns the `PYTHONPATH`
  entries that are existing directories, in order. Relative entries resolve
  against the launch directory and an empty entry means the launch directory,
  as they do for Python (measured). Entries `is_standard_path` rejects are
  left out, so a `PYTHONPATH` that points at a `site-packages` folder is still
  answered by the import check, not scanned as the user's source.
  `settings.search_above_this_dir` keeps its meaning and filters these
  folders as it filtered `sys.path` entries.
- `pipeline.run` builds `ImportScan(sys_path_hints=...)` from those folders
  and no longer seeds `custom_modules`. `process_import` already looks for
  `name.py` and `name/__init__.py` at the top of each hint folder, so no new
  lookup code is needed. veny's own `sys.path` is never read.
- `--rc` is removed. argparse then rejects it with status 2, like the other
  retired flags. `--no-cache` keeps its venv meaning and loses the sentence
  about the custom-module cache.
- Leftover pickles are never read and nothing is printed about them.
  `--blank-slate` still deletes them.

What stops being recognised: a module nested below a `PYTHONPATH` folder, a
module below the launch directory under `python -m veny`, and a module beside
the launcher. Python cannot import any of them without a `sys.path` line.

### Part 2: the helper subprocesses stop seeing the launch directory

- All four `python -c` call sites run with `PYTHONSAFEPATH=1` added to the
  child's environment, built by one function in a new bottom-layer module,
  `helper_env.py`. Python 3.11 and later then do not put the current
  directory on `sys.path`; `PYTHONPATH` is still honoured, as it is in the
  real run. An environment variable is used instead of the `-P` flag because
  an interpreter older than 3.11 ignores the variable but rejects the flag,
  and the activated-virtualenv branch can meet such an interpreter. The
  script itself is launched exactly as before.
- The scanner recognises, at the top of each path folder, the things Python
  imports from there that veny's source lookup misses. The path folders are
  an ordered list: the script's own folder, the `PYTHONPATH` folders in
  order, then the folders the script adds. A module with source is looked
  for everywhere first. Then come two kinds with nothing to read, neither of
  which is scanned for its own imports:
  - a compiled or sourceless module: `name.so`, `name.<tag>.so`, `name.pyd`
    or `name.pyc`;
  - last, a folder with no `__init__.py`, and only when an import statement
    reaches for a sub-module that sits directly inside it. `from tools
    import plotting` needs `tools/plotting.py`. A bare `import tools` is
    never satisfied by a folder.

(Amended after the whole-branch review, 2026-11-26. The first version of
this bullet counted a folder when any `.py` file existed anywhere inside it,
looked beside every importing file, and tried the folder before looking
elsewhere. The review measured four layouts that worked on `main` and failed
with it, and a checkout of a library beside a script hiding that library's
install. Commit `912d060` carries the rule above.)

The second bullet exists only to prevent a regression from the first. Before
this change, a folder without `__init__.py` or a compiled module beside the
script "worked" solely through the leak, and only when veny was started from
the script's folder. Measured with the variable set and no scanner change:
`from zznspkg import mod` went from running to being sent to PyPI.

Measured with the variable exported for a whole veny run, as a prototype of
this change: rows 4 and 5 list the name as uninstalled, and rows 6 and 7
leave no marker file.

### Part 3: veny says what it decided

- The end-of-run report gains one INFO line that lists every name veny
  treated as the user's own, each with the file or folder that decided it.
  Today most such names are never named at INFO. Classification's "YES -
  custom module" line is printed only for a name that was handed to
  classification and resolved later, and the path is logged only at DEBUG
  (measured while planning, 2026-11-26: of five local modules in one script,
  one got that line).
- veny logs a WARNING for each `sys.path` statement it cannot turn into a
  folder: an `append` or `insert` whose argument it cannot evaluate, an
  assignment it cannot evaluate, and `extend` and `+=`, which it does not
  interpret. The message gives the file, the line and the source text, and
  says that modules in that folder will not be recognised as the user's. It
  is emitted wherever `sys.path` lines are scanned today: the script and the
  local modules reached through top-level imports. A readable path that does
  not exist on this machine is not warned about.

### Part 4: tests against the interpreter

A new differential test file builds each layout in a temporary directory and
compares two answers.

- **Python's answer.** A real interpreter runs a small file placed where the
  importing file is, executes the layout's `sys.path` lines, and reports
  `importlib.util.find_spec(name)`. The name is the user's when the spec is
  found inside the layout, with one stated policy on top: a namespace hit
  counts only when the folder holds a `.py` file.
- **veny's answer.** A real veny run in a subprocess, started as the `veny`
  command or as `python -m veny`, with `--justprint --offline` so that
  nothing is installed and nothing reaches the network. Nothing is stubbed.
  (Amended while planning: an in-process run cannot reproduce how the launch
  mode shapes veny's own `sys.path`, which is what rows 2 and 3 turn on.)

The layouts are rows 1 to 7 as negatives, plus these positives: a module, a
package and a folder without `__init__.py` beside the script; that same
folder with veny started from another directory; a top-level module in a
`PYTHONPATH` folder; a quoted path in the script; a quoted path in a helper
module. Row 8 is included as an expected failure that names the gap.

Each change also gets unit tests written first and seen to fail, following the
`test-design` skill. Tests that pin the cache (`test_a_pickle_of_string_paths_
loads_as_paths`, the two `use_cache` wiring tests, the empty-cache message
test) are replaced by tests of the new behaviour, not deleted without a
successor. The gates are unchanged: ruff, ruff format and pytest green, mypy
at its 23-error ceiling.

## Not fixed here

Each of these is recorded so that it is a known limit and not a surprise.

1. **Row 8.** Inside a package, a sibling file still makes an absolute import
   count as the user's. `process_import` looks beside the importing file, and
   relative imports (`from .x import y`) depend on that same lookup because
   the collector drops the import level. Fixing it means separating relative
   from absolute imports in the scanner. **Narrowed 2026-11-27, not
   closed.** `2026-11-26-relative-imports-design.md` first closed it, and its
   whole-branch review reopened it because closing it sent a user's own
   module to PyPI in everyday layouts. The path folders are now searched
   first, and relative imports no longer use this lookup; but a name found on
   no path folder is still taken for a sibling of the importing file, with a
   warning, and that guess then answers every other import of the name. See
   that design's "Not fixed here", item 6.
2. **Path lines veny cannot read.** A module in a folder added through a
   variable, `__file__`, `~`, `Path.home()` or an environment variable is not
   recognised. Of seven spellings tested, only a plain quoted path was read.
   veny then asks PyPI for the name. Part 3 makes this visible. The owner's
   old `univ_defs` preamble is this case: the helper's line is
   `sys.path.append(str(univ_defs_dir))`. The owner has since converted those
   scripts to `import emmykit as ek`, which runs correctly on `main`
   (measured: a venv with emmykit 0.7.0, exit 0).
3. **A name PyPI does not have.** veny still refuses to run the script
   ("Could not find a package that provides the import", status 1).
4. **Folders without `__init__.py`.** Their modules are still not scanned for
   their own imports.
5. **A bare data folder at the top of a `PYTHONPATH` folder** still satisfies
   the import check (measured with the Part 2 prototype: "YES - installed").
6. **Relative quoted paths.** veny resolves `sys.path.append("lib")` against
   the file's folder; Python resolves it against the launch directory.
7. **`sys.path` lines in modules first reached from inside a function** are
   not scanned.
8. **The interpreter mismatch** in the "all packages already installed"
   branch stays in PROGRESS.md's Deferred items.
9. **Interpreters older than 3.11** ignore `PYTHONSAFEPATH`, so a helper
   started on one still sees the launch directory. veny builds on 3.12 or
   later; only the activated-virtualenv branch can meet an older one.

### Open at `912d060`: one regression, and the limits the last review measured

Items 10 to 16 come from the re-review of the fix wave. Item 10 was a
regression this branch introduced; it was fixed on 2026-11-27, before any
merge. The rest are limits.

10. **REGRESSION, fixed 2026-11-27. A relative import of a sub-folder without
    `__init__.py`.** Inside a regular package, `from .zzsub import helpers`
    with `pkg/zzsub/helpers.py` and no `pkg/zzsub/__init__.py` is sent to
    PyPI. Plain Python runs it, and the branch handled it until `912d060`.
    The scanner treats a relative import as a top-level name (item 1's
    cause), and the lookup beside the importing file that happened to resolve
    it was removed so that an absolute import could no longer reach a sibling
    folder. Fixing it means telling relative imports from absolute ones, at
    least for this lookup. **Fixed** by
    `2026-11-26-relative-imports-design.md`: a relative import is resolved
    against the importing file's own package and is never sent to PyPI.
11. **A folder used only through a bare import.** `import plugins` followed
    by `importlib.import_module(f"plugins.{name}")` is no longer the user's
    own, because no import statement names a sub-module. Plain Python runs
    it.
12. **Late evidence.** When the only statement that reaches inside a bare
    folder sits in a function of a module first reached from a function, the
    verdict can differ from run to run.
13. **Compiled modules are matched by their last suffix.** A `.so` built for
    another Python version, `name.old.so`, and a `.pyd` on Linux are taken
    as the user's module though Python will not import them. The run then
    fails at the import.
14. **Order of the folders a script adds.** They are searched after
    `PYTHONPATH` even when the script uses `sys.path.insert(0, ...)`, and
    folders added by two different modules are not in a fixed order.
    **Narrowed 2026-11-27** by the follow-up design's fix wave: the folders
    one module adds are searched in statement order, and
    `sys.path.insert(0, ...)` puts a folder ahead of the script's own. Still
    open: when a statement runs relative to the imports around it, and the
    order between folders added by different modules.
15. **Cost beside a large folder.** Looking for a compiled module lists the
    folder once per unresolved name: 30,000 files beside a script with 40
    external imports took a run from 1.3 s to 3.0 s.
16. **A flat checkout.** `X/X.py` or `X/X/` beside a script that does
    `from X import X` still hides the install of `X`.

### The follow-up the owner chose (2026-11-26)

The owner ruled that item 10 is fixed the full way: the scanner learns to
tell a relative import from an absolute one. That also closes item 1 (row
8), which the owner had earlier left for a follow-up. (In the event it
narrowed item 1 and did not close it; see the note under item 1.) It is new
work with
its own short design and plan, on this same branch, before any merge. What
this document's work already established, so the next design need not
re-derive it:

- **Where the level is lost.** `ImportFunctionCollector.visit_ImportFrom`
  in `src/veny/analysis/imports.py` never reads `node.level`.
  `from .x import y` is recorded as the top-level name `x`, exactly like
  `from x import y`. `from . import x` has no module name and is skipped
  entirely.
- **What resolves relative imports today.** `process_import` looks for
  `name.py` and `name/__init__.py` beside the importing file before it looks
  anywhere else. That lookup is the only reason a relative import of a
  sibling module or package is recognised, and it is also row 8: inside a
  package it makes an absolute import of a sibling file the user's own,
  which Python cannot import.
- **What `912d060` changed.** A compiled module and a folder without
  `__init__.py` are looked for only at the top of the path folders
  (`ImportScan.sys_path_hints`: the script's folder, `PYTHONPATH`, folders
  the script adds). A relative import of either, from inside a package, is
  therefore sent to PyPI. That is item 10 for the folder, and the same fault
  for `from .core import f` with a compiled `pkg/core.<tag>.so`, which was
  wrong before this branch too.
- **The rule to aim for.** A relative import resolves against the importing
  file's own package folder, climbing one folder per extra dot, and can name
  a module, a package, a folder without `__init__.py` or a compiled module
  there. It never names a distribution, so an unresolved one must never
  reach PyPI. An absolute import resolves only against the path folders. For
  the script itself, and for a module sitting directly in a path folder, the
  two coincide, so nothing changes there. (The follow-up design aimed for
  this rule and, after its whole-branch review, kept the importing file's
  folder as a last resort for absolute imports.)
- **Also wrong, same area.** An import inside a function is resolved through
  the call graph against the script's folder, not the folder of the file
  that contains it (`find_imports_in_script`'s second pass calls
  `process_import(scan, name, first_path)`).
- **Tests to write first**, as rows in `tests/test_local_module_rules.py`:
  item 10's layout (`pkg/mod.py` does `from .zzsub import helpers`,
  `pkg/zzsub/helpers.py`, no `pkg/zzsub/__init__.py`; Python runs it, veny
  must install nothing for `zzsub`); row 8 with its `xfail` removed; a
  relative import of a compiled sibling; `from . import x`; and a two-dot
  import (`from ..x import y`).
- **State to start from.** The suite ends `558 passed, 1 xfailed` (the one
  is row 8), ruff is clean, mypy is at 22. Items 11 to 16 stay as limits
  unless the new design takes one on.

## Consequences for upgrading

- Old pickles become inert on every machine, so the upgrade needs no pickle
  cleanup. Until this is released, the 0.2.4 guidance stands: delete them
  before the first run.
- A command line or cron entry that passes `--rc` exits with status 2.
- A script loses recognition of a module only when all three of these hold:
  the module sits below a `PYTHONPATH` folder (or below the launch directory
  under `python -m veny`), it is not at that folder's top level, and the
  script reaches it through a path line veny cannot read. veny then handles
  the name as item 2 of "Not fixed here" describes, with the Part 3 warning.

This would ship as 0.2.5. The release follows `RELEASING.md` and is a
separate, owner-triggered step. (It shipped as 0.2.5 on 2026-11-28.)

## Documentation

- README: the `custom_modules.py` line in the structure listing, and a
  sentence in "Upgrading from the alias install" saying old pickles are
  ignored from 0.2.5.
- PROGRESS.md: the deferred item about pickles moved here on 2026-11-26.

## Rulings

The draft left four decisions to the owner, who ruled on 2026-11-26:

1. **Part 2 is in.** Rows 4 to 7 are the same failure as the one that started
   this, through a different door.
2. **`--rc` is removed outright**, not kept as a flag that does nothing.
3. **Leftover pickles are ignored silently.** No log line mentions them.
4. **Row 8 is left for a follow-up.** It stays in "Not fixed here".

A fifth ruling came after the whole-branch review, the same day:

5. **Item 10 is fixed the full way**, by telling relative imports from
   absolute ones, which takes row 8 with it. See "The follow-up the owner
   chose" under "Not fixed here".
