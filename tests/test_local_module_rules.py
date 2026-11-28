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

A second group of layouts is about relative imports, and about where an
absolute import inside a package may be looked for. Those are judged by
running the script itself under plain Python: the package the run dies for
is exactly what veny must offer to install. See
docs/superpowers/specs/2026-11-26-relative-imports-design.md.
"""

import ast
import dataclasses
import importlib.machinery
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

# The suffix this interpreter gives an extension module, for a layout that
# needs a file Python will take for one. find_spec never loads it, so an empty
# file is enough.
EXT_SUFFIX = importlib.machinery.EXTENSION_SUFFIXES[0]

# Appended to a layout's prelude and run by a real interpreter from a file
# beside the script, so sys.path is what the script itself would see.
#
# For a regular module or package the answer is the interpreter's own. For a
# folder without __init__.py it is the interpreter's answer plus one rule of
# veny's, stated here because the interpreter does not have it: Python
# imports ANY directory as a namespace package, so the folder counts only
# when the import statement reaches for something that sits directly inside
# it. A bare `import name` reaches for nothing.
ORACLE = """
import importlib.util
import json
import os

ROOT = os.path.realpath({root!r})
SUBNAMES = {subnames!r}
WITHIN = {within!r}


def _inside(path):
    return os.path.realpath(path).startswith(ROOT + os.sep)


def _holds_one(folder):
    for sub in SUBNAMES:
        if os.path.isfile(os.path.join(folder, sub + ".py")):
            return True
        if os.path.isdir(os.path.join(folder, sub)):
            return True
    return False


if WITHIN:
    # The way a relative import inside that package looks the name up.
    spec = importlib.util.find_spec("." + {name!r}, WITHIN)
else:
    spec = importlib.util.find_spec({name!r})
if spec is None:
    found = False
elif spec.origin not in (None, "namespace"):
    found = _inside(spec.origin)
else:
    found = any(
        _inside(folder) and _holds_one(folder)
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
        must_install: Names veny must list as needing a package. They are
            imported by the module Python would really import, so listing
            them shows veny read that module and not a namesake.
        within: A package of the layout. When set, the interpreter is asked
            for `name` the way a relative import inside that package asks:
            find_spec("." + name, within).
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
    must_install: tuple[str, ...] = ()
    within: str = ""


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


def _reached_inside(statement: str, name: str) -> list[str]:
    """The names an import statement reaches for directly inside `name`.

    `from name import a, b` gives a and b; `import name.a.b` and
    `from name.a import b` give a; a bare `import name` gives nothing.
    """
    reached: set[str] = set()
    for node in ast.walk(ast.parse(statement)):
        if isinstance(node, ast.Import):
            dotted = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            dotted = [f"{node.module}.{alias.name}" for alias in node.names]
        else:
            continue
        for parts in (item.split(".") for item in dotted):
            if parts[0] == name and len(parts) > 1:
                reached.add(parts[1])
    return sorted(reached)


def _python_finds_it(layout: Layout, root: Path, script: Path) -> bool:
    """Ask a real interpreter whether it finds the name inside the layout."""
    oracle = script.parent / "veny_test_oracle.py"
    lines = [line.replace("{root}", os.fspath(root)) for line in layout.prelude]
    oracle.write_text(
        "\n".join(lines)
        + ORACLE.format(
            root=os.fspath(root),
            name=layout.name,
            subnames=_reached_inside(layout.statement, layout.name),
            within=layout.within,
        )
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


def _veny_would_install(
    layout: Layout, root: Path, script: Path, home: Path, how: str
) -> tuple[list[str], str]:
    """Run veny for real and report which names it would install a package for.

    Returns:
        The names, and veny's output for the assertion message.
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
    return ast.literal_eval(match.group(1)), output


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
FILE_STARTED_ELSEWHERE = dataclasses.replace(BESIDE_THE_SCRIPT, launch_dir="elsewhere")
COMPILED_MODULE_BESIDE_THE_SCRIPT = Layout(
    files={f"proj/zzext{EXT_SUFFIX}": ""},
    script="proj/run.py",
    statement="import zzext",
    name="zzext",
    python_finds_it=True,
    launch_dir="proj",
)
EMPTY_ENTRY_MEANS_THE_LAUNCH_DIRECTORY = Layout(
    files={"launch/zzcwd.py": "X = 1\n"},
    script="scripts/run.py",
    prelude=("import sys", 'sys.path.insert(0, "")'),
    statement="import zzcwd",
    name="zzcwd",
    python_finds_it=True,
    launch_dir="launch",
)
REGULAR_PACKAGE_BEATS_A_BARE_FOLDER = Layout(
    files={
        "pp/zzreg/__init__.py": "import zzregdep\n",
        "proj/zzreg/local.py": "X = 1\n",
    },
    script="proj/run.py",
    statement="import zzreg",
    name="zzreg",
    python_finds_it=True,
    launch_dir="proj",
    pythonpath=("pp",),
    must_install=("zzregdep",),
)
CHECKOUT_NAMED_LIKE_A_PACKAGE = Layout(
    files={"proj/zzclone/src/zzclone/core.py": "X = 1\n"},
    script="proj/run.py",
    statement="import zzclone",
    name="zzclone",
    python_finds_it=False,
    launch_dir="proj",
)
BARE_FOLDER_BESIDE_A_MODULE_INSIDE_A_PACKAGE = Layout(
    files={
        "proj/pkg/__init__.py": "",
        "proj/pkg/mod.py": "from zzsibdir import x\n",
        "proj/pkg/zzsibdir/x.py": "X = 1\n",
    },
    script="proj/run.py",
    statement="import pkg.mod",
    name="zzsibdir",
    python_finds_it=False,
    launch_dir="proj",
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
DUAL_MODE_IMPORT = Layout(
    files={
        "proj/pkg/__init__.py": "from . import zzmod\n",
        "proj/pkg/zzmod.py": (
            "try:\n"
            "    from .zzhelper import f\n"
            "except ImportError:\n"
            "    from zzhelper import f\n"
        ),
        "proj/pkg/zzhelper.py": "def f():\n    return 1\n",
    },
    script="proj/run.py",
    statement="import pkg",
    name="zzhelper",
    python_finds_it=True,
    launch_dir="proj",
)
TOOL_NOTHING_IMPORTS = Layout(
    files={
        "proj/pkg/__init__.py": "X = 1\n",
        "proj/pkg/zzclean.py": "X = 1\n",
        "proj/pkg/zztool.py": "import zzhelper\n",
        "proj/pkg/zzhelper.py": "X = 1\n",
    },
    script="proj/run.py",
    statement="from pkg import zzclean",
    name="zzhelper",
    python_finds_it=True,
    launch_dir="proj",
)
PACKAGE_ADDS_ITS_OWN_FOLDER = Layout(
    files={
        "proj/pkg/__init__.py": (
            "import os\n"
            "import sys\n"
            "\n"
            "sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\n"
            "import zzhelper\n"
        ),
        "proj/pkg/zzhelper.py": "X = 1\n",
    },
    script="proj/run.py",
    statement="import pkg",
    name="zzhelper",
    python_finds_it=True,
    launch_dir="proj",
)
SCRIPT_FOLDER_ALSO_ON_PYTHONPATH = Layout(
    files={
        "proj/zzx.py": "import zzfroma\n",
        "pp/zzx.py": "import zzfromb\n",
    },
    script="proj/run.py",
    statement="import zzx",
    name="zzx",
    python_finds_it=True,
    launch_dir="proj",
    pythonpath=("pp", "proj"),
)
FRONT_OF_SYS_PATH_BEATS_THE_SCRIPT_FOLDER = Layout(
    files={
        "proj/zzutil.py": "import zzfromproj\n",
        "lib/zzhelper.py": "import zzutil\n",
        "lib/zzutil.py": "import zzfromlib\n",
    },
    script="proj/run.py",
    prelude=("import sys", 'sys.path.insert(0, "{root}/lib")'),
    statement="import zzhelper",
    name="zzutil",
    python_finds_it=True,
    launch_dir="proj",
)
APPENDED_FOLDERS_IN_STATEMENT_ORDER = Layout(
    files={
        "zfirst/zzhelper.py": "import zzutil\n",
        "zfirst/zzutil.py": "import zzfromfirst\n",
        "asecond/zzutil.py": "import zzfromsecond\n",
    },
    script="proj/run.py",
    prelude=(
        "import sys",
        'sys.path.append("{root}/zfirst")',
        'sys.path.append("{root}/asecond")',
    ),
    statement="import zzhelper",
    name="zzutil",
    python_finds_it=True,
    launch_dir="proj",
)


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
    ),
    pytest.param(TOP_OF_A_PYTHONPATH_FOLDER, "command", id="top-of-pythonpath"),
    pytest.param(TOP_OF_A_PYTHONPATH_FOLDER, "module", id="top-of-pythonpath-m"),
    pytest.param(QUOTED_PATH_IN_THE_SCRIPT, "command", id="quoted-path-in-script"),
    pytest.param(QUOTED_PATH_IN_A_HELPER, "command", id="quoted-path-in-helper"),
    pytest.param(
        OLD_PICKLE_NAMES_A_STRAY,
        "command",
        id="row1-old-pickle",
    ),
    pytest.param(
        STRAY_BELOW_A_PYTHONPATH_FOLDER,
        "command",
        id="row2-stray-below-pythonpath",
    ),
    pytest.param(
        STRAY_BELOW_THE_LAUNCH_DIRECTORY,
        "module",
        id="row3-stray-below-launch-dir-m",
    ),
    pytest.param(
        STRAY_BELOW_THE_LAUNCH_DIRECTORY, "command", id="row3-control-command"
    ),
    pytest.param(
        STRAY_IN_THE_LAUNCH_DIRECTORY,
        "command",
        id="row4-stray-in-launch-dir",
    ),
    pytest.param(
        DATA_FOLDER_BESIDE_THE_SCRIPT,
        "command",
        id="row5-data-folder",
    ),
    pytest.param(
        LAUNCH_DIRECTORY_FILE_WITH_A_SIDE_EFFECT,
        "command",
        id="row6-side-effect",
    ),
    pytest.param(
        LAUNCH_DIRECTORY_FILE_NAMED_JSON,
        "command",
        id="row7-json-py",
    ),
    pytest.param(FILE_STARTED_ELSEWHERE, "command", id="file-started-elsewhere"),
    pytest.param(
        COMPILED_MODULE_BESIDE_THE_SCRIPT, "command", id="compiled-module-beside-script"
    ),
    pytest.param(
        EMPTY_ENTRY_MEANS_THE_LAUNCH_DIRECTORY, "command", id="empty-path-entry"
    ),
    pytest.param(
        REGULAR_PACKAGE_BEATS_A_BARE_FOLDER, "command", id="regular-beats-bare-folder"
    ),
    pytest.param(
        CHECKOUT_NAMED_LIKE_A_PACKAGE, "command", id="checkout-named-like-a-package"
    ),
    pytest.param(
        BARE_FOLDER_BESIDE_A_MODULE_INSIDE_A_PACKAGE,
        "command",
        id="bare-folder-inside-a-package",
    ),
    pytest.param(
        SIBLING_INSIDE_A_PACKAGE,
        "command",
        id="row8-sibling-inside-a-package",
        marks=pytest.mark.xfail(
            strict=True,
            raises=AssertionError,
            reason=(
                "a recorded limit: 'Not fixed here', item 6, of the "
                "relative-imports design. veny takes the sibling and warns."
            ),
        ),
    ),
    pytest.param(
        RELATIVE_COMPILED_SIBLING,
        "command",
        id="relative-compiled-sibling",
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
    expectation never comes from veny's own code. One rule on top of the
    interpreter's answer is the test's own and is stated beside ORACLE: a
    folder without __init__.py counts only when the statement reaches for
    something directly inside it.
    """
    root = tmp_path / "layout"
    script = _build(layout, root)

    python_finds_it = _python_finds_it(layout, root, script)
    assert python_finds_it is layout.python_finds_it

    would_install, output = _veny_would_install(
        layout, root, script, tmp_path / "home", how
    )

    assert (layout.name not in would_install) is python_finds_it, output
    for name in layout.must_install:
        assert name in would_install, output
    for relative in layout.must_not_appear:
        assert not (root / relative).exists(), f"{relative} was executed\n{output}"


RUN_CASES = [
    pytest.param(
        RELATIVE_BARE_FOLDER,
        None,
        id="relative-bare-folder",
    ),
    pytest.param(
        RELATIVE_TWO_DOTS,
        "zzupdep",
        id="relative-two-dots",
    ),
    pytest.param(
        RELATIVE_NAME_IS_NOT_A_TOP_LEVEL_ONE,
        "zzdist",
        id="relative-name-is-not-a-top-level-one",
    ),
    pytest.param(
        RELATIVE_SUB_PACKAGE,
        "zzsubdep",
        id="relative-sub-package",
    ),
    pytest.param(
        RELATIVE_IMPORT_IN_A_CALLED_FUNCTION,
        "zzlazydep",
        id="relative-import-in-a-called-function",
    ),
    pytest.param(
        SCRIPT_FOLDER_BEATS_A_HELPERS_SIBLING,
        "zzfroma",
        id="script-folder-beats-a-helpers-sibling",
    ),
    pytest.param(
        CALL_THROUGH_A_RELATIVE_NAME, "zzfn", id="call-through-a-relative-name"
    ),
    pytest.param(DUAL_MODE_IMPORT, None, id="dual-mode-import"),
    pytest.param(TOOL_NOTHING_IMPORTS, None, id="tool-nothing-imports"),
    pytest.param(PACKAGE_ADDS_ITS_OWN_FOLDER, None, id="package-adds-its-own-folder"),
    pytest.param(
        SCRIPT_FOLDER_ALSO_ON_PYTHONPATH,
        "zzfroma",
        id="script-folder-also-on-pythonpath",
    ),
    pytest.param(
        FRONT_OF_SYS_PATH_BEATS_THE_SCRIPT_FOLDER,
        "zzfromlib",
        id="front-of-sys-path-beats-the-script-folder",
    ),
    pytest.param(
        APPENDED_FOLDERS_IN_STATEMENT_ORDER,
        "zzfromfirst",
        id="appended-folders-in-statement-order",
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
    bare name; letting a relative import's name satisfy an absolute import
    Python cannot resolve; never reading a sub-package reached only through a
    relative import; reading a namesake Python would not import, then
    installing for it, because the path folders were searched in the wrong
    order; and asking PyPI for a sibling that an absolute import inside a
    package names but never needs. Each ends with the script dead on an
    import after veny reported success, with a package installed that
    nothing needs, or with veny refusing a script plain Python runs.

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
