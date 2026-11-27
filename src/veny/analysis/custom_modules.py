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
        try:
            root = (settings.cwd / entry).resolve()
        except (OSError, RuntimeError):
            # A symlink loop, before Python 3.13. Python ignores a path entry
            # it cannot use, and one bad entry must not end every run.
            continue
        if root in roots or not ek.safe_is_dir(root):
            continue
        if is_standard_path(settings, root):
            continue
        if not settings.search_above_this_dir and not root.is_relative_to(settings.cwd):
            continue
        roots.append(root)
    return roots
