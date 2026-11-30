# veny

veny runs a Python script without asking you to manage its environment by
hand. It analyzes the script's imports, resolves each one to the pip package
that actually provides it, and builds (or reuses a cached) virtual
environment holding exactly those packages before running the script inside
it.

## Installation

veny is an application, so install it as a tool rather than into a project
environment — that gives it a private virtual environment with a satisfying
interpreter and its `emmykit` and `uv` dependencies resolved for it:

```
uv tool install veny
```

`pipx install veny` works the same way. To install from a clone instead, so
that `git pull` takes effect with no reinstall:

```
uv tool install --editable ~/path/to/veny
```

Either way the `veny` command lands on your PATH — visible to scripts, cron and
`subprocess`, not just to interactive shells. `uv tool upgrade veny` and
`uv tool uninstall veny` manage it from there.

### Upgrading from the alias install

Earlier versions of veny installed themselves by appending a line to a shell
configuration file. A shell alias takes precedence over PATH, so that line will
keep running the old copy after you install the command. Delete it from your
`~/.bashrc`, `~/.zshrc` or equivalent:

```
alias veny="python3 ~/veny.py"
```

then refresh the current shell's command lookup with `hash -r` (bash) or
`rehash` (zsh), or just open a new terminal.

### Upgrading from 0.2.4 or earlier

Versions through 0.2.4, and the alias-installed script before them, left
`.veny_custom_modules_*.pkl` files in the directories they were run from. From
0.2.5 veny never reads them, and they are safe to delete.

`--rc`, which refreshed that cache, went with it: a command line that still
passes `--rc` exits with status 2.

### Working on veny itself

```
pixi install
pixi run veny my_script.py
```

This installs the development tools (ruff, mypy, pytest, pre-commit) plus the
scaffold baseline — none of it is a runtime dependency of veny. `pixi run veny`
runs the working tree directly through `python -m veny`; no editable install is
involved. veny's runtime dependencies are
[emmykit](https://pypi.org/project/emmykit/) (`pip install 'emmykit>=0.7.0'`),
which provides its utility layer, and
[uv](https://pypi.org/project/uv/), installed alongside it as a PyPI
dependency and located through `uv.find_uv_bin()`; beyond that it must run on
a bare interpreter, since its job is to bootstrap environments for other
scripts.

## Quick usage

```
veny my_script.py [script args...]
```

or, inside a clone of this repo without installing:

```
pixi run veny my_script.py [script args...]
```

veny inspects `my_script.py`'s imports, finds or builds a virtual
environment with the packages it needs, and runs the script in it. Pass
`--justprint` to see the resolved package list without running anything, or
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

Each cached virtual environment carries a `veny_manifest.json` recording the
interpreter it was built for and, per package, the import name, the pip name,
the installed version, and any `--reqs` pin. veny matches a cached environment
against that file; the folder name
(`<venv_name>-py<major.minor>-<YYYYMMDD>-<HHMMSS>-<packages>`, packages
normalized and joined with `_`, truncated to the first 5 with an
`_and_N_more` tail beyond that) is only a quick filter. Environments built by
earlier versions of veny have no manifest, so they are never matched again —
but they are also never deleted, so they accumulate in the cache directory
until removed by hand.

### Cached environments have no pip

veny builds its environments with `uv venv`, which does not install `pip` into
them. A script that shells out to `pip` from inside its veny-built environment
will not find one. This is deliberate: veny manages the environment's packages,
and a script installing into it is working against that.

## Project structure

```
src/veny/
    __init__.py     # Version literal.
    __main__.py     # python -m veny.
    py.typed        # PEP 561 marker: veny's type hints ship with it.
    cli.py          # Argument parsing and exit-status policy. Nothing else:
                    # the run itself belongs to pipeline.py.
    pipeline.py     # The run: analyze -> classify -> acquire an environment
                    # -> run the script. The only module that knows the order.
    cache_search.py # Picks a cached virtual environment for this run
                    # (last-used / latest / oldest / smallest), confirms it
                    # by import-checking it, and records the state of a
                    # freshly built one (folder rename + manifest).
    settings.py     # Settings, the frozen per-run invariants analysis/ reads.
    helper_env.py   # The environment (PYTHONSAFEPATH=1) for the helper
                    # interpreters veny starts with `python -c`.
    analysis/       # AST analysis: what a script imports, and what it does
                    # with sys.path.
        __init__.py       # Subpackage docstring only; exports nothing.
        literals.py       # Evaluates the restricted expression subset veny
                          # reads out of source (sys.path literals, a short
                          # os.path allow-list, pathlib construction).
        custom_modules.py # Finds the PYTHONPATH folders that may hold the
                          # user's own modules.
        scan_state.py     # ImportScan, the mutable state one scan
                          # accumulates.
        call_graph.py     # The call graph of a scanned script, and what each
                          # function reaches.
        imports.py        # Walks a module's AST and records what it
                          # imports, and from where.
        scan.py           # Walks a script and the local modules it reaches,
                          # collecting imports.
    alias_index.py  # Import-name -> pip-name resolution (overrides, cache,
                    # target-interpreter probe, PyPI confirmation chain).
    classify.py     # Decides which of a run's imports are already installed,
                    # which must be installed, and which are unusable.
    environment.py  # The one place veny invokes uv: venv creation, package
                    # install/uninstall, and the requirements file they read.
    last_used.py    # The one record veny keeps between runs: which
                    # environment last ran this script. One fixed file per
                    # script, `.<script>-veny-last-used.json`, written beside
                    # it and overwritten each run. Imports only `state` from
                    # veny, for `LastUsed`.
    pypi_client.py  # Confirms a project provides an import name by reading a
                    # wheel's central directory over an HTTP range request.
    state.py        # The frozen per-run values: Target, VenvHandle,
                    # Requirements, and LastUsed.
    stdlib_index.py # Standard-library membership for the target interpreter.
    venv_cache.py   # Folder naming, manifests, and matching for cached
                    # virtual environments.
    verify.py       # Proves what a virtual environment really provides, and
                    # repairs what it does not (import checks, candidate
                    # resolution, attributable confirmation).
scripts/            # smoke-install.sh: wheel + console-script verification.
                    # differential_3d/3e/4a/4b/4c.py: the per-phase old-vs-new
                    # behavioural differentials of the finished
                    # re-architecture, kept as its record. 4a builds on 3e's
                    # harness, 4b on 4a's and 4c on 4b's; 3d stands alone.
                    # wiring_sweep_4a/4b/4c.py: the per-phase STANDING CHECK,
                    # which mutates every argument at every call site the
                    # phase touched and names the test that dies.
                    # sweep_sandbox.py: the throwaway copy of the tree the
                    # sweeps mutate, so a sweep killed mid-run never leaves
                    # a mutation in the working tree.
                    # launch_shapes.py: installs 0.2.5 and a candidate wheel
                    # as uv tools and checks which Python runs the script,
                    # in seventeen shapes (release-time; needs the network).
tests/              # pytest test suite; wheels.py builds the wheel the live
                    # environment/verify tests install, and module_analysis.py
                    # analyzes a source string the way the scanner does, for
                    # the collector and call-graph tests.
docs/               # Design docs and implementation plans.
```

Note that `alias_index.py` is about *import-name aliases* — it is unrelated to
the shell alias this work removed, and it stays.

## License

Apache License 2.0. See [LICENSE](LICENSE).
