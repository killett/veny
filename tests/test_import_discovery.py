"""Pin which imports veny's scan discovers, independent of I/O recording."""

import argparse
import contextlib
import importlib.machinery
import logging
import os
import sys
from pathlib import Path

import pytest

from veny import alias_index, cli, pipeline, state, stdlib_index
from veny import settings as settings_module
from veny.analysis.scan_state import ImportScan

from .test_state_values import a_requirements as _a_requirements
from .test_state_values import a_settings as _a_settings


def _scan(script: Path, custom_modules: dict[str, Path]) -> ImportScan:
    """Run the import scan over one script and return what it found.

    Args:
        script:         The Python file to analyze.
        custom_modules: Local module name to file path, already known
                        before the scan starts.

    Returns:
        The ImportScan the scanner wrote its findings into.
    """
    scan = ImportScan(custom_modules=custom_modules)
    pipeline.find_imports_in_script(
        _a_settings(cwd=script.parent, rawlog=True),
        scan,
        script,
        is_stdlib=stdlib_index.for_running_interpreter().__contains__,
    )
    return scan


def test_the_scan_adapter_lets_the_scanner_name_the_files_it_opens(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """find_imports_in_script hands the scanner the Settings it logs through.

    `rawlog` is the Settings field analysis.scan reads, and
    pipeline.find_imports_in_script passes the run's own Settings straight
    through (it once copied five fields onto a new one). Measured 2026-08-19
    across all 17 `rawlog=` sites in cli/cache_search/last_used/verify:
    substituting the wrong-but-type-correct `True` left 16 of them with the
    whole suite green, this one included -- every scan test here sets
    rawlog=True and asserts on the imports found, never on a log record.

    Concrete bug this catches: `rawlog=True` in that Settings and the
    "Processing module: X" line vanishes for every file the scan walks into.
    That line is what tells a user which of their own local modules veny
    followed an import into -- the only visible trace of the recursive walk,
    and the first thing to look at when the scan reports an import from a
    file nobody expected it to open.
    """
    helper = tmp_path / "helper.py"
    helper.write_text("import numpy\n")
    script = tmp_path / "s.py"
    script.write_text("import helper\n\nhelper\n")
    scan = ImportScan(custom_modules={"helper": helper})

    with caplog.at_level(logging.INFO):
        pipeline.find_imports_in_script(
            _a_settings(cwd=tmp_path, rawlog=False),
            scan,
            script,
            is_stdlib=stdlib_index.for_running_interpreter().__contains__,
        )

    assert scan.all_imports == {"numpy"}
    assert f"Processing module: {script}" in caplog.text

    # And the other direction: a run that asked for raw logging must stay
    # quiet, so a hardcoded `rawlog=False` in that Settings is caught too.
    caplog.clear()
    quiet_scan = ImportScan(custom_modules={"helper": helper})

    with caplog.at_level(logging.INFO):
        pipeline.find_imports_in_script(
            _a_settings(cwd=tmp_path, rawlog=True),
            quiet_scan,
            script,
            is_stdlib=stdlib_index.for_running_interpreter().__contains__,
        )

    assert "Processing module:" not in caplog.text


def test_function_body_import_in_a_custom_module_is_discovered(
    tmp_path: Path,
) -> None:
    """An import inside a called function of a local module still counts."""
    helper = tmp_path / "helper.py"
    helper.write_text(
        "import numpy\n\n\ndef h():\n    import pandas\n\n    return pandas\n"
    )
    script = tmp_path / "s.py"
    script.write_text(
        "import requests\n"
        "import helper\n\n\n"
        "def main():\n"
        "    requests.get('https://example.com')\n"
        "    return helper.h()\n\n\n"
        "main()\n"
    )

    scan = _scan(script, {"helper": helper})

    assert scan.all_imports == {"numpy", "pandas", "requests"}
    assert scan.loaded_custom_modules == {"helper"}


def test_standard_library_imports_are_not_reported_as_needing_install(
    tmp_path: Path,
) -> None:
    """Stdlib names are recorded as seen, never as imports to install."""
    script = tmp_path / "s.py"
    script.write_text("import os\nimport json\nimport requests\n\nprint(os, json)\n")

    scan = _scan(script, {})

    assert scan.all_imports == {"requests"}
    assert {"os", "json"} <= scan.seen_stdlib_imports


def test_a_script_with_no_third_party_imports_yields_an_empty_import_set(
    tmp_path: Path,
) -> None:
    """The empty case is empty -- nothing is seeded into the import set."""
    script = tmp_path / "s.py"
    script.write_text("import sys\n\nprint(sys.version)\n")

    scan = _scan(script, {})

    assert scan.all_imports == set()


def test_a_prepopulated_custom_module_outside_the_script_dir_is_recognized(
    tmp_path: Path,
) -> None:
    """An entry already in scan.custom_modules is honoured from the first call.

    The collector writes such entries itself when a script loads a module by
    path (importlib.util.spec_from_file_location), so the scanner must see
    prior state from its very first call. faraway.py lives outside the
    script's own directory and is not a package, so the only way it can
    resolve is through the prepopulated custom_modules map, never through
    the same-directory or sys.path-hint fallbacks process_import also tries.
    """
    other_dir = tmp_path / "elsewhere"
    other_dir.mkdir()
    faraway = other_dir / "faraway.py"
    faraway.write_text("def go():\n    return 1\n")

    script_dir = tmp_path / "proj"
    script_dir.mkdir()
    script = script_dir / "s.py"
    script.write_text("import faraway\n\nfaraway.go()\n")

    scan = _scan(script, {"faraway": faraway})

    assert scan.all_imports == set()
    assert scan.loaded_custom_modules == {"faraway"}


def _a_run_that_can_classify(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[
    settings_module.Settings,
    argparse.Namespace,
    alias_index.AliasIndex,
    stdlib_index.StdlibIndex,
]:
    """A Settings, args, aliases and stdlib index list_packages can be driven with, off the network and off uv.

    Only two boundaries are replaced: the throwaway probe environment (a uv
    subprocess) and the alias index's network access. The scan, the stay-out
    filter and the classification copy-back are all real.

    Returns:
        The Settings, the args, the aliases and the stdlib index, in that
        order.
    """
    args = argparse.Namespace()
    aliases = alias_index.empty(tmp_path / "index")
    stdlib = stdlib_index.for_running_interpreter()
    # Not the default list: a substitution that reaches for a fresh Settings
    # would still exclude "myenv", and would look correct.
    settings = _a_settings(cwd=tmp_path, rawlog=False, stay_out_list=("keepout",))
    monkeypatch.setattr(
        pipeline,
        "_probe_venv",
        lambda target: contextlib.nullcontext(lambda import_name: False),
    )
    return settings, args, aliases, stdlib


def test_list_packages_scans_one_script_and_classifies_what_it_found(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """list_packages must scan the script it was given and hand the result to classification.

    Behaviour under test: the single-file branch of the analysis driver phase
    3e moved into pipeline.py, end to end -- the path resolution, the two
    file-shape questions, the scan call and the classification copy-back.
    Measured by substitution: every argument on this branch could be replaced
    with a wrong path (or the classification handed a throwaway Options) and
    the whole suite stayed green, because nothing drove list_packages at all.

    Concrete bugs this catches: scanning a path other than the one the user
    named finds another script's imports, so veny builds an environment for
    the wrong program; dropping the classification's result instead of
    returning it leaves requirements.uninstalled empty, so veny decides
    nothing needs installing and runs the script under an interpreter that cannot
    import what it needs. `extra-pkg` is asserted absent because --reqs was
    not given: use_reqs must be read from the flag, not assumed true.
    """
    project = tmp_path / "proj"
    project.mkdir()
    script = project / "s.py"
    script.write_text("import requests\n")
    settings, args, aliases, stdlib = _a_run_that_can_classify(tmp_path, monkeypatch)
    target = state.Target(
        python_script=script,
        script_dir=project,
        script_args=(),
        python_command="",
        timestamp="20260821-120000",
    )

    with caplog.at_level(logging.INFO):
        scan, requirements = pipeline.list_packages(
            settings,
            ImportScan(),
            target,
            args=args,
            aliases=aliases,
            extra_requirements={"extra-pkg": ">=2.0"},
            is_stdlib=stdlib.__contains__,
        )

    assert f"Processing a single Python script: {script}" in caplog.text
    # The scan comes back as a value, not as writes onto the Options.
    assert scan.all_imports == {"requests"}
    # Exactly {"requests"}: extra-pkg is an extra requirement, and without
    # --reqs it must not be folded into the imports the script needs.
    assert requirements.all_imports == {"requests"}
    assert {record.import_name for record in requirements.uninstalled} == {"requests"}


def test_report_warns_about_a_standard_library_import_that_needs_a_system_package(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """report must pass this run's own scan findings to the system-package warning.

    Behaviour under test: the one call report makes into another function of
    the pipeline. Measured by substitution: handing
    warn_about_system_packages a fresh Options left the whole suite green,
    because the only test of that warning calls it directly.

    Concrete bug this catches: the warning consulting anything other than the
    names this scan actually skipped, which silences the single line telling
    a user that `import tkinter` will keep failing until they install a
    package pip cannot provide -- the failure mode that looks like a veny bug
    and is not.
    """
    project = tmp_path / "proj"
    project.mkdir()
    script = project / "s.py"
    script.write_text("import tkinter\n")
    settings, args, aliases, stdlib = _a_run_that_can_classify(tmp_path, monkeypatch)
    target = state.Target(
        python_script=script,
        script_dir=project,
        script_args=(),
        python_command="",
        timestamp="20260821-120000",
    )
    scan, requirements = pipeline.list_packages(
        settings,
        ImportScan(),
        target,
        args=args,
        aliases=aliases,
        extra_requirements={},
        is_stdlib=stdlib.__contains__,
    )

    with caplog.at_level(logging.INFO):
        pipeline.report(settings, scan, requirements)

    assert "tkinter is in the standard library but needs the" in caplog.text


def test_the_scan_records_the_local_files_folders_and_sys_path_it_followed(
    tmp_path: Path,
) -> None:
    """The scan's three bookkeeping fields must be the run's own objects, not fresh ones.

    Behaviour under test: three of the nine fields
    pipeline.find_imports_in_script hands the scanner as its ImportScan.
    Measured by substitution: replacing samedir_files, subfolders or
    sys_path_hints with a fresh empty container left the whole suite green --
    every scan test asserted on all_imports and nothing else, so the scanner
    happily wrote its findings into an object the run then threw away.

    Concrete bug this catches: the accumulation those three fields exist for.
    The scanner walks the script's local modules breadth-first in one call,
    writing every finding into the scan it was handed; hand it a fresh
    container instead of the run's own and
    the report at the end of the run lists none of the local files or package
    folders the scan actually followed, which is the only place a user sees
    that veny read their own code rather than just their imports.
    """
    project = tmp_path / "proj"
    package = project / "pkg"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (project / "beside.py").write_text("import requests\n")
    hint_dir = tmp_path / "hinted"
    hint_dir.mkdir()
    script = project / "s.py"
    script.write_text(
        "import sys\n"
        f"sys.path.append({str(hint_dir)!r})\n"
        "import beside\n"
        "import pkg\n\n"
        "print(beside, pkg)\n"
    )

    scan = _scan(script, {})

    assert scan.samedir_files == [project / "beside.py"]
    assert scan.subfolders == ["pkg"]
    assert hint_dir in scan.sys_path_hints


def test_a_directory_argument_is_a_usage_error_not_a_traceback(tmp_path: Path) -> None:
    """A directory positional must come back as veny's usage status.

    Behaviour under test: what resolve_target does with a positional argument
    that names a directory rather than a file.

    Concrete bug this catches: resolve_target goes through ek.ensure_file,
    which raises IsADirectoryError, and nothing catches it -- so before this
    change `veny somedir/` was a traceback out of main() rather than a
    status. Folder scanning was the only thing that ever made a directory
    meaningful here, and 3e's deletion of --full removed its only producer.
    """
    args = argparse.Namespace(script=str(tmp_path), script_args=[])

    with pytest.raises(pipeline.UsageError) as excinfo:
        pipeline.resolve_target(args)

    assert str(tmp_path) in str(excinfo.value)


def test_a_missing_script_is_a_usage_error_not_a_traceback(tmp_path: Path) -> None:
    """A script that does not exist must come back as veny's usage status.

    Behaviour under test: what resolve_target does with a positional argument
    naming a path that is not there.

    Concrete bug this catches: `.resolve(strict=True)` raises
    FileNotFoundError out of resolve_target and nothing catches it, so
    `veny /no/such/script.py` printed a traceback instead of a message.
    Recorded as latent defect 2 in PROGRESS.md; this closes it.
    """
    missing = tmp_path / "no_such_script.py"
    args = argparse.Namespace(script=str(missing), script_args=[])

    with pytest.raises(pipeline.UsageError) as excinfo:
        pipeline.resolve_target(args)

    assert "no_such_script.py" in str(excinfo.value)


def test_a_directory_argument_returns_status_2_through_main(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End to end: the usage error must reach the shell as 2, not as a crash.

    Behaviour under test: the whole path from argv to exit status for a
    directory positional.

    Concrete bug this catches: raising anything cli.main does not catch --
    IsADirectoryError, or a bare ValueError -- propagates out of main() and
    the shell sees a Python traceback and status 1. Only pipeline.UsageError
    maps to veny's usage status of 2.
    """
    monkeypatch.setattr(sys, "argv", ["veny", str(tmp_path)])

    assert cli.main() == 2


def test_a_missing_script_returns_status_2_through_main(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End to end: a script that is not there must reach the shell as 2.

    Behaviour under test: the whole path from argv to exit status when the
    positional names nothing.

    Concrete bug this catches: FileNotFoundError is not IsADirectoryError, so
    a fix that catches only the directory case leaves this one travelling
    uncaught out of main() -- the shape latent defect 2 recorded. Only
    pipeline.UsageError maps to veny's usage status of 2.
    """
    monkeypatch.setattr(sys, "argv", ["veny", str(tmp_path / "no_such_script.py")])

    assert cli.main() == 2


def test_the_scan_list_packages_is_handed_is_the_one_it_fills(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """list_packages must fill the seeded scan, not a fresh one of its own.

    Behaviour under test: that the ImportScan handed to list_packages is the
    object the scanner writes into, and the object list_packages returns.

    Concrete bug this catches: constructing a fresh ImportScan inside
    list_packages instead of threading the seeded one through. The run seeds
    the scan before list_packages is ever reached -- with the PYTHONPATH
    folders the scanner searches for local modules -- and a fresh one drops
    that seeding, so a local module looks like a PyPI package and veny tries
    to pip install the user's own file. Expected values obtained by
    construction: one local helper, one real import.
    """
    helper = tmp_path / "my_helper.py"
    helper.write_text("import requests\n")
    script = tmp_path / "s.py"
    script.write_text("import my_helper\n\nmy_helper\n")
    settings, args, aliases, stdlib = _a_run_that_can_classify(tmp_path, monkeypatch)
    target = state.Target(
        python_script=script,
        script_dir=tmp_path,
        script_args=(),
        python_command="",
        timestamp="20260821-120000",
    )
    seeded = ImportScan(custom_modules={"my_helper": helper})

    returned, _ = pipeline.list_packages(
        settings,
        seeded,
        target,
        args=args,
        aliases=aliases,
        extra_requirements={},
        is_stdlib=stdlib.__contains__,
    )

    assert returned is seeded
    # The seeding was read: my_helper resolved to the local file rather than
    # being treated as a package, and the scan followed it to its own import.
    assert seeded.loaded_custom_modules == {"my_helper"}
    assert seeded.all_imports == {"requests"}


def test_a_file_that_is_not_python_is_a_usage_error_not_a_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A real file that is not a Python script must come back as a status.

    Behaviour under test: what list_packages does when resolve_target let the
    path through -- ek.ensure_file accepts any file -- but the content is not
    a script.

    Concrete bug this catches: the ValueError this used to raise travelled
    uncaught out of main(), so `veny notes.txt` printed a traceback and
    exited 1. It is now pipeline.UsageError, which cli.main maps to 2. This
    is the third of phase 4a's sanctioned behaviour changes and the only one
    the plan did not name; it was found by the whole-branch review, and both
    trees were run to confirm the old status was 1 and the new one is 2.
    """
    not_python = tmp_path / "notes.txt"
    not_python.write_text("this is not python\n")
    monkeypatch.setattr(sys, "argv", ["veny", os.fspath(not_python)])

    assert cli.main() == 2


def _scan_script(tmp_path: Path, source: str) -> ImportScan:
    """Scan tmp_path/s.py, holding source, the way a run scans its script."""
    script = tmp_path / "s.py"
    script.write_text(source)
    scan = ImportScan()
    pipeline.find_imports_in_script(
        _a_settings(cwd=tmp_path, rawlog=True),
        scan,
        script,
        is_stdlib=stdlib_index.for_running_interpreter().__contains__,
    )
    return scan


def test_a_relative_import_never_becomes_an_empty_import_name(tmp_path: Path) -> None:
    """`from . import sibling` names local code; it must not add "" to the imports.

    Concrete bug this catches: the collector took the top-level package from
    the ImportFrom node's module, which is None for `from . import sibling`,
    and recorded "" -- an import name classification turns into a record whose
    pip name is the empty string. The called function's own relative import
    catches a fix that guards only the top level.

    Expected value: no imports at all. A relative import names the script's
    own package's code, never a distribution, and os is standard library.
    """
    scan = _scan_script(
        tmp_path,
        "import os\n"
        "from . import sibling\n"
        "\n"
        "def load():\n"
        "    from . import other\n"
        "    return other\n"
        "\n"
        "os, sibling, load()\n",
    )

    assert scan.all_imports == set()


def test_a_local_module_imported_inside_a_called_function_is_followed(
    tmp_path: Path,
) -> None:
    """A module reached only from inside a function must have its imports followed.

    Concrete bug this catches: the scan's second pass analysed the newly
    reached helper, queued helper's own local imports onto the first pass's
    queue -- already drained, and never read again -- and then mistook
    "queued" for "already parsed", so inner was never analysed.

    Expected value: requests. Running s.py calls load(), which imports helper,
    which imports inner, which imports requests; the script cannot run without
    it.
    """
    (tmp_path / "inner.py").write_text("import requests\n")
    (tmp_path / "helper.py").write_text("import inner\n")

    scan = _scan_script(
        tmp_path, "def load():\n    import helper\n    return helper\n\nload()\n"
    )

    assert scan.all_imports == {"requests"}


def _a_package(tmp_path: Path, init: str = "", **modules: str) -> None:
    """Write tmp_path/pkg, a local package, with the given module sources."""
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text(init)
    for name, source in modules.items():
        (package / f"{name}.py").write_text(source)


def test_a_local_package_s_own_imports_are_followed(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A local package's __init__.py imports are the script's imports too.

    Concrete bug this catches: the scan queued local modules only when they
    were files, so a package -- a directory -- was never analysed, and the
    second pass logged a false ERROR ("Custom module path for pkg is not a
    file") on every run that imported one.

    Expected value: requests. `import pkg` runs pkg/__init__.py, which
    imports requests.
    """
    _a_package(tmp_path, init="import requests\n")

    with caplog.at_level(logging.ERROR):
        scan = _scan_script(tmp_path, "import pkg\n\npkg\n")

    assert scan.all_imports == {"requests"}
    assert caplog.records == []


def test_a_submodule_imported_from_a_local_package_is_followed(tmp_path: Path) -> None:
    """`from pkg import sub` reaches sub.py, so sub.py's imports count.

    Concrete bug this catches: the single-file reachability gap PROGRESS.md
    recorded -- only a directory scan ever enqueued a package's modules, and
    phase 4a deleted directory scanning.

    Expected value: requests, which running sub.py imports.
    """
    _a_package(tmp_path, sub="import requests\n")

    scan = _scan_script(tmp_path, "from pkg import sub\n\nsub\n")

    assert scan.all_imports == {"requests"}


def test_a_local_package_imported_inside_a_called_function_is_followed(
    tmp_path: Path,
) -> None:
    """A package first reached from inside a function is followed like a module.

    Concrete bug this catches: the scan's second pass accepted only files as
    local modules, so a package imported inside a reachable function was
    skipped with an ERROR instead of analysed.

    Expected value: requests, which pkg/__init__.py imports when load() runs.
    """
    _a_package(tmp_path, init="import requests\n")

    scan = _scan_script(
        tmp_path, "def load():\n    import pkg\n    return pkg\n\nload()\n"
    )

    assert scan.all_imports == {"requests"}


def test_a_function_called_on_a_local_package_has_its_imports_followed(
    tmp_path: Path,
) -> None:
    """Calling pkg.g() reaches the imports inside g's body.

    Concrete bug this catches: the call graph mapped local import names only
    to files, so a call through a package's name never resolved to its
    __init__.py, and an import inside the called function went unseen.

    Expected value: requests, which pkg.g() imports when the script calls it.
    """
    _a_package(tmp_path, init="def g():\n    import requests\n    return requests\n")

    scan = _scan_script(tmp_path, "import pkg\n\npkg.g()\n")

    assert scan.all_imports == {"requests"}


def test_a_folder_without_init_that_holds_python_is_the_users_package(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """`from zzns import mod` is the user's own when zzns/ holds mod.py.

    Behaviour under test: process_import's lookup at the top of the script's
    own folder, for a folder with no __init__.py.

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
    scan = ImportScan(sys_path_hints=[hinted])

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
        f"Cannot tell what {script}:6 adds to sys.path "
        "(sys.path.insert(0, os.path.dirname(__file__))). A module that "
        "Python finds only through that line will not be recognised as your "
        "own.",
        f"Cannot tell what {helper}:3 adds to sys.path "
        "(sys.path.extend(['/nowhere'])). A module that Python finds only "
        "through that line will not be recognised as your own.",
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


def test_a_bare_import_is_never_satisfied_by_a_folder(tmp_path: Path) -> None:
    """`import zzclone` is not the user's own just because a zzclone/ folder exists.

    Behaviour under test: the evidence process_import demands of a folder
    with no __init__.py -- that the importing code reaches for something
    directly inside it.

    Concrete bug this catches: counting any Python file anywhere inside. A
    checkout of a library beside a script that imports the installed library
    (the repository folder holds src/<name>/..., and no __init__.py at its
    top) would be taken for the user's own package from any launch
    directory, the library would not be installed, and `import zzclone`
    would hand the script an empty namespace.
    """
    project = tmp_path / "proj"
    (project / "zzclone" / "src" / "zzclone").mkdir(parents=True)
    (project / "zzclone" / "src" / "zzclone" / "core.py").write_text("X = 1\n")
    script = project / "s.py"
    script.write_text("import zzclone\n\nprint(zzclone)\n")

    scan = _scan(script, {})

    assert scan.all_imports == {"zzclone"}
    assert scan.custom_modules == {}


def test_a_folder_counts_only_for_a_sub_module_that_is_directly_inside(
    tmp_path: Path,
) -> None:
    """`from zzns import missing` is not satisfied by a zzns/ that holds other files.

    Concrete bug this catches: accepting the folder because it holds some
    Python file. Python would raise ImportError for the name that is not
    there, so the folder is not what the script is importing.
    """
    project = tmp_path / "proj"
    (project / "zzns").mkdir(parents=True)
    (project / "zzns" / "other.py").write_text("X = 1\n")
    script = project / "s.py"
    script.write_text("from zzns import missing\n\nprint(missing)\n")

    scan = _scan(script, {})

    assert scan.all_imports == {"zzns"}


def test_a_regular_package_elsewhere_beats_a_bare_folder_beside_the_script(
    tmp_path: Path,
) -> None:
    """A package with __init__.py in a later path folder wins over a nearer bare folder.

    Behaviour under test: the order of process_import's lookups. Python uses a
    folder without __init__.py only when no regular module or package of that
    name exists anywhere on the path.

    Concrete bug this catches: trying the bare folder in each place before
    moving to the next place. veny would then never read the real package,
    and the packages it imports would not be installed.
    """
    hinted = tmp_path / "hinted"
    (hinted / "zzdup").mkdir(parents=True)
    (hinted / "zzdup" / "__init__.py").write_text("import numpy\n")
    (hinted / "zzdup" / "mod.py").write_text("X = 1\n")
    project = tmp_path / "proj"
    (project / "zzdup").mkdir(parents=True)
    (project / "zzdup" / "mod.py").write_text("X = 2\n")
    script = project / "s.py"
    script.write_text("from zzdup import mod\n\nprint(mod.X)\n")
    scan = ImportScan(sys_path_hints=[hinted])

    pipeline.find_imports_in_script(
        _a_settings(cwd=project, rawlog=True),
        scan,
        script,
        is_stdlib=stdlib_index.for_running_interpreter().__contains__,
    )

    assert scan.custom_modules["zzdup"] == hinted / "zzdup"
    assert scan.all_imports == {"numpy"}


def test_a_bare_folder_beside_a_module_inside_a_package_is_out_of_reach(
    tmp_path: Path,
) -> None:
    """Inside a package, an absolute import cannot reach a folder beside the importing module.

    Behaviour under test: where process_import looks for a folder without
    __init__.py -- the top of the path folders only.

    Concrete bug this catches: also looking beside whichever file contains
    the import. Python resolves `from zzsibdir import x` against sys.path,
    and pkg/ is not on it, so the import fails unless a package provides
    zzsibdir; veny must go on to treat the name as one that needs installing.
    """
    project = tmp_path / "proj"
    (project / "pkg" / "zzsibdir").mkdir(parents=True)
    (project / "pkg" / "__init__.py").write_text("")
    (project / "pkg" / "mod.py").write_text("from zzsibdir import x\n")
    (project / "pkg" / "zzsibdir" / "x.py").write_text("X = 1\n")
    script = project / "s.py"
    script.write_text("import pkg.mod\n\nprint(pkg.mod)\n")

    scan = _scan(script, {})

    assert scan.all_imports == {"zzsibdir"}


@pytest.mark.parametrize(
    "filename",
    [
        "zzext.cpython-312-x86_64-linux-gnu.so",
        "zzext.abi3.so",
        "zzext.pyd",
        "zzext.pyc",
    ],
    ids=["tagged-so", "abi3-so", "pyd", "sourceless-pyc"],
)
def test_a_compiled_module_beside_the_script_is_the_users_own(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, filename: str
) -> None:
    """An extension module or a sourceless .pyc in the script's folder needs no package.

    Behaviour under test: process_import's lookup, at the top of each path
    folder, for a module with no source to read.

    Concrete bug this catches: recognising only .py files and packages. An
    f2py, Cython or pybind11 module built beside the script imports under
    plain Python; veny would send its name to PyPI and either refuse to run
    or install an unrelated package of that name. The ERROR assertion pins
    that the file is recorded without being opened as source.

    Expected values: the tag in the first filename is deliberately not this
    interpreter's. The interpreter that runs the script need not be the one
    running veny, so only the last suffix is matched.
    """
    project = tmp_path / "proj"
    project.mkdir()
    (project / filename).write_bytes(b"")
    script = project / "s.py"
    script.write_text("import zzext\n\nprint(zzext)\n")

    with caplog.at_level(logging.ERROR):
        scan = _scan(script, {})

    assert scan.all_imports == set()
    assert scan.custom_modules == {"zzext": project / filename}
    assert caplog.text == ""


def test_a_file_that_only_shares_a_stem_is_not_a_compiled_module(
    tmp_path: Path,
) -> None:
    """zzext.txt, zzext.cpython-312.pyc and zzextra.so are none of them the module zzext.

    Concrete bug this catches: matching on the stem alone, or on any file
    that starts with the name. A data file beside the script would then hide
    the install of a package with the same name. A tagged .pyc is what
    __pycache__ holds; beside the script Python does not import it.
    """
    project = tmp_path / "proj"
    project.mkdir()
    for name in ("zzext.txt", "zzext.cpython-312.pyc", "zzextra.so"):
        (project / name).write_bytes(b"")
    script = project / "s.py"
    script.write_text("import zzext\n\nprint(zzext)\n")

    scan = _scan(script, {})

    assert scan.all_imports == {"zzext"}
    assert scan.custom_modules == {}


def test_a_module_in_the_scripts_folder_is_found_from_inside_a_package(
    tmp_path: Path,
) -> None:
    """A module inside a package can import a module that sits beside the script.

    Behaviour under test: the script's own folder leading the path folders,
    for every file the scan reaches and not only for the script.

    Concrete bug this catches: looking only beside the importing file. The
    script's folder is first on sys.path for the whole run, so pkg/mod.py's
    `import zztop` finds zztop.py beside the script; veny would send the
    name to PyPI.
    """
    project = tmp_path / "proj"
    (project / "pkg").mkdir(parents=True)
    (project / "pkg" / "__init__.py").write_text("")
    (project / "pkg" / "mod.py").write_text("import zztop\n")
    (project / "zztop.py").write_text("import numpy\n")
    script = project / "s.py"
    script.write_text("import pkg.mod\n\nprint(pkg.mod)\n")

    scan = _scan(script, {})

    assert scan.all_imports == {"numpy"}
    assert scan.custom_modules["zztop"] == project / "zztop.py"


@pytest.mark.parametrize("first_wins", ["a_first", "z_first"])
def test_the_first_path_folder_that_holds_a_module_is_the_one_followed(
    tmp_path: Path, first_wins: str
) -> None:
    """When two path folders hold the same module, veny reads the one Python would import.

    Behaviour under test: that process_import walks sys_path_hints in the
    order it was given.

    Concrete bug this catches: holding the folders in a set, or sorting
    them. veny would then read whichever copy the hash order or the alphabet
    put first, and install that copy's imports instead of the real one's.
    Both orders are driven, so neither "alphabetical" nor "reverse
    alphabetical" passes by accident.
    """
    for folder, needs in (("a_first", "zzneeds_a"), ("z_first", "zzneeds_z")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "zzdup.py").write_text(f"import {needs}\n")
    project = tmp_path / "proj"
    project.mkdir()
    script = project / "s.py"
    script.write_text("import zzdup\n\nprint(zzdup)\n")
    other = "z_first" if first_wins == "a_first" else "a_first"
    scan = ImportScan(sys_path_hints=[tmp_path / first_wins, tmp_path / other])

    pipeline.find_imports_in_script(
        _a_settings(cwd=project, rawlog=True),
        scan,
        script,
        is_stdlib=stdlib_index.for_running_interpreter().__contains__,
    )

    assert scan.custom_modules["zzdup"] == tmp_path / first_wins / "zzdup.py"
    assert scan.all_imports == {"zzneeds_a" if first_wins == "a_first" else "zzneeds_z"}


def test_an_empty_path_entry_is_the_directory_the_run_was_started_from(
    tmp_path: Path,
) -> None:
    """`sys.path.insert(0, "")` makes modules in the launch directory the user's own.

    Behaviour under test: what the scan does with an empty string a script
    adds to sys.path.

    Concrete bug this catches: dropping it. Python reads an empty entry as
    the current directory, so a script kept in one folder and started from
    another, beside its helpers, imports them; veny would send the helper's
    name to PyPI without a word. The run's directory comes from Settings.cwd,
    which differs here from both the script's folder and the process's own.
    """
    launch = tmp_path / "launch"
    launch.mkdir()
    (launch / "zzcwd.py").write_text("X = 1\n")
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    script = scripts / "s.py"
    script.write_text('import sys\n\nsys.path.insert(0, "")\nimport zzcwd\n')
    scan = ImportScan()

    pipeline.find_imports_in_script(
        _a_settings(cwd=launch, rawlog=True),
        scan,
        script,
        is_stdlib=stdlib_index.for_running_interpreter().__contains__,
    )

    assert scan.all_imports == set()
    assert scan.custom_modules == {"zzcwd": launch / "zzcwd.py"}


def test_a_module_beside_the_importer_is_a_last_resort_and_is_said_out_loud(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Inside a package, `import zzsibling` is taken for the file beside the importer, with a warning.

    Behaviour under test: process_import's last lookup, beside the importing
    file, for a name that is in none of the path folders.

    Concrete bug this catches: sending the name to PyPI. veny cannot tell
    whether the statement works: Python resolves it against sys.path, and
    pkg/ is on it only if something the scan does not model put it there.
    Asking PyPI would refuse a script plain Python runs, or install a
    stranger's package over the user's own file, so the sibling is taken and
    the guess is reported. The warning is the other half: when the guess is
    wrong the run dies on this import, and the warning names the file to
    look at.

    Expected values: nothing to install; the name tied to the sibling; one
    warning, naming the importing file, the name and the sibling.
    """
    project = tmp_path / "proj"
    (project / "pkg").mkdir(parents=True)
    (project / "pkg" / "__init__.py").write_text("X = 1\n")
    (project / "pkg" / "mod.py").write_text("import zzsibling\n")
    (project / "pkg" / "zzsibling.py").write_text("# the user's own\n")
    script = project / "s.py"
    script.write_text("import pkg.mod\n\nprint(pkg.mod)\n")

    with caplog.at_level(logging.WARNING):
        scan = _scan(script, {})

    assert scan.all_imports == set()
    assert scan.custom_modules["zzsibling"] == project / "pkg" / "zzsibling.py"
    assert [record.getMessage() for record in caplog.records] == [
        f"{project / 'pkg' / 'mod.py'} imports zzsibling, which is in none of "
        "the folders Python searches for this script. Taking it to be "
        f"{project / 'pkg' / 'zzsibling.py'}, beside that file, and installing "
        "nothing for it. Python finds it there only if that folder is on "
        "sys.path when the import runs."
    ]


@pytest.mark.parametrize(
    ("files", "statement", "needs"),
    [
        (
            {
                "pkg/__init__.py": "from . import zzmod\n",
                "pkg/zzmod.py": (
                    "try:\n"
                    "    from .zzhelper import f\n"
                    "except ImportError:\n"
                    "    from zzhelper import f\n"
                ),
                "pkg/zzhelper.py": "import zzneeded\n\n\ndef f():\n    return 1\n",
            },
            "import pkg",
            {"zzneeded"},
        ),
        (
            {
                "pkg/__init__.py": "X = 1\n",
                "pkg/zzclean.py": "X = 1\n",
                "pkg/zztool.py": "import zzhelper\n",
                "pkg/zzhelper.py": "X = 1\n",
            },
            "from pkg import zzclean",
            set(),
        ),
    ],
    ids=["dual-mode-import", "a-file-nothing-imports"],
)
def test_an_absolute_import_of_a_sibling_that_never_runs_asks_for_no_package(
    tmp_path: Path, files: dict[str, str], statement: str, needs: set[str]
) -> None:
    """Two everyday layouts where the absolute import of a sibling is never executed.

    Behaviour under test: the same last lookup, in the layouts it exists
    for. In the first, a module that also runs as a script tries the relative
    import and keeps the absolute one for the `except ImportError` arm. In
    the second, the package folder holds a stand-alone tool that nothing
    imports; the scan reads every module of a package it follows.

    Concrete bug this catches: resolving absolute imports against the path
    folders and nowhere else, which this branch did for one commit. Both
    scripts run under plain Python, and veny refused them with "Could not
    find a package that provides the import zzhelper".

    Expected values: only what the files Python really runs import.
    zzhelper is never among them.
    """
    project = tmp_path / "proj"
    for name, text in files.items():
        path = project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    script = project / "s.py"
    script.write_text(f"{statement}\n")

    scan = _scan(script, {})

    assert scan.all_imports == needs


def test_a_path_folder_beats_the_file_beside_the_importer(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A name that is on the path is that module, whatever sits beside the importer.

    Behaviour under test: the order of process_import's lookups -- the path
    folders, and only then the importing file's folder.

    Concrete bug this catches: looking beside the importing file first, as
    veny did before this work. pkg/mod.py's `import zzx` is the zzx.py beside
    the script, which is on sys.path; pkg/zzx.py is not what Python imports.
    The warning must stay silent too: nothing was guessed.

    Expected values: zzfromtop, which the script's zzx.py imports.
    """
    project = tmp_path / "proj"
    (project / "pkg").mkdir(parents=True)
    (project / "pkg" / "__init__.py").write_text("X = 1\n")
    (project / "pkg" / "mod.py").write_text("import zzx\n")
    (project / "pkg" / "zzx.py").write_text("X = 1\n")
    (project / "zzx.py").write_text("import zzfromtop\n")
    script = project / "s.py"
    script.write_text("import pkg.mod\n\nprint(pkg.mod)\n")

    with caplog.at_level(logging.WARNING):
        scan = _scan(script, {})

    assert scan.custom_modules["zzx"] == project / "zzx.py"
    assert scan.all_imports == {"zzfromtop"}
    assert caplog.records == []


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


def test_the_scripts_folder_leads_even_when_pythonpath_names_it_later(
    tmp_path: Path,
) -> None:
    """The script's folder is searched first, wherever else it appears in the list.

    Behaviour under test: how find_imports_in_script places the script's
    folder among the path folders it is handed.

    Concrete bug this catches: adding the folder only when it is absent.
    With PYTHONPATH=pp:proj the folder was already in the list, behind pp, so
    veny read pp/zzx.py; Python puts the script's folder at sys.path[0] and
    imports proj/zzx.py.

    Expected values: zzfroma, which the script's own zzx.py imports; and the
    script's folder once, at the head of the list.
    """
    pp = tmp_path / "pp"
    pp.mkdir()
    (pp / "zzx.py").write_text("import zzfromb\n")
    project = tmp_path / "proj"
    project.mkdir()
    (project / "zzx.py").write_text("import zzfroma\n")
    script = project / "s.py"
    script.write_text("import zzx\n\nprint(zzx)\n")
    scan = ImportScan(sys_path_hints=[pp, project])

    pipeline.find_imports_in_script(
        _a_settings(cwd=project, rawlog=True),
        scan,
        script,
        is_stdlib=stdlib_index.for_running_interpreter().__contains__,
    )

    assert scan.custom_modules["zzx"] == project / "zzx.py"
    assert scan.all_imports == {"zzfroma"}
    assert scan.sys_path_hints == [project, pp]


def test_a_folder_put_at_the_front_of_sys_path_is_searched_first(
    tmp_path: Path,
) -> None:
    """`sys.path.insert(0, lib)` puts lib ahead of the script's own folder.

    Behaviour under test: where the scan places a folder a script inserts at
    index 0.

    Concrete bug this catches: appending every added folder after the
    script's folder and PYTHONPATH. lib/zzhelper.py imports zzutil, there is
    a zzutil.py in lib and another beside the script, and Python imports
    lib's because lib is now sys.path[0]. veny read the script's and missed
    what lib's needs.

    Expected values: zzfromlib, which lib/zzutil.py imports; lib ahead of
    the script's folder.
    """
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "zzhelper.py").write_text("import zzutil\n")
    (lib / "zzutil.py").write_text("import zzfromlib\n")
    project = tmp_path / "proj"
    project.mkdir()
    (project / "zzutil.py").write_text("import zzfromproj\n")
    script = project / "s.py"
    script.write_text(
        f"import sys\n\nsys.path.insert(0, {str(lib)!r})\nimport zzhelper\n"
    )

    scan = _scan(script, {})

    assert scan.custom_modules["zzutil"] == lib / "zzutil.py"
    assert scan.all_imports == {"zzfromlib"}
    assert scan.sys_path_hints == [lib, project]


@pytest.mark.parametrize(
    ("first", "second"), [("zfirst", "asecond"), ("afirst", "zsecond")]
)
def test_folders_a_script_appends_are_searched_in_statement_order(
    tmp_path: Path, first: str, second: str
) -> None:
    """Two appended folders that hold the same module: the first appended wins.

    Behaviour under test: the order in which the scan searches the folders
    one module adds to sys.path.

    Concrete bug this catches: sorting them, which is what the scan did.
    Both alphabetical orders are driven, so neither "sorted" nor "reverse
    sorted" passes by accident.

    Expected values: the package that the first folder's zzutil.py imports.
    """
    for folder in (first, second):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "zzutil.py").write_text(f"import zzfrom{folder}\n")
    project = tmp_path / "proj"
    project.mkdir()
    script = project / "s.py"
    script.write_text(
        "import sys\n\n"
        f"sys.path.append({str(tmp_path / first)!r})\n"
        f"sys.path.append({str(tmp_path / second)!r})\n"
        "import zzutil\n"
    )

    scan = _scan(script, {})

    assert scan.custom_modules["zzutil"] == tmp_path / first / "zzutil.py"
    assert scan.all_imports == {f"zzfrom{first}"}
