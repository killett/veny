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


@pytest.mark.parametrize(
    ("files", "needs"),
    [
        (
            {
                "pkg/__init__.py": "from . import a\n",
                "pkg/a.py": "from . import b\nimport zzadep\n",
                "pkg/b.py": "from . import a\nimport zzbdep\n",
            },
            {"zzadep", "zzbdep"},
        ),
        (
            {
                "pkg/__init__.py": "from .a import f\n\nf()\n",
                "pkg/a.py": (
                    "def f():\n    from .b import g\n    import zzadep\n    g()\n"
                ),
                "pkg/b.py": (
                    "def g():\n    from .a import f\n    import zzbdep\n    f()\n"
                ),
            },
            {"zzadep", "zzbdep"},
        ),
        (
            {
                "pkg/__init__.py": "from . import a\n",
                "pkg/a.py": "from . import a\nimport zzadep\n",
            },
            {"zzadep"},
        ),
    ],
    ids=["two-modules", "through-called-functions", "a-module-and-itself"],
)
def test_relative_imports_that_form_a_cycle_end_the_scan(
    tmp_path: Path, files: dict[str, str], needs: set[str]
) -> None:
    """Modules that relatively import each other are each read once.

    Behaviour under test: that the scan's queue and its second pass stop
    when a relative import leads back to a file already read.

    Concrete bug this catches: queueing a relative target without checking
    whether it was read, or re-walking a module every time a function reaches
    it. Relative imports are a new kind of edge in this walk, and a cycle
    through them would hang the run, not fail it.

    Expected values: what each module of the cycle imports, once.
    """
    _write(tmp_path, {**files, "s.py": "import pkg\n"})

    scan = _scan(tmp_path / "s.py")

    assert scan.all_imports == needs
