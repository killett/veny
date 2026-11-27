"""Tests for the environment veny gives the helper interpreters it starts."""

import ast
import os
from pathlib import Path

import veny
from veny import helper_env


def test_the_helper_environment_adds_safe_path_to_a_copy(monkeypatch):
    """helper_environ returns the environment plus PYTHONSAFEPATH, and changes nothing.

    Concrete bugs this catches: returning only the one variable, which strips
    PATH and HOME from the helper and stops it starting at all; and setting
    the variable on os.environ itself. The user's script inherits veny's
    environment, and with PYTHONSAFEPATH set Python would leave the script's
    own folder off sys.path, so the script could no longer import the module
    sitting next to it.
    """
    monkeypatch.setenv("VENY_TEST_MARK", "kept")
    monkeypatch.delenv("PYTHONSAFEPATH", raising=False)

    env = helper_env.helper_environ()

    assert env["PYTHONSAFEPATH"] == "1"
    assert env["VENY_TEST_MARK"] == "kept"
    assert "PYTHONSAFEPATH" not in os.environ


def test_every_interpreter_started_with_dash_c_gets_the_helper_environment():
    """No source file may start `python -c` more often than it asks for the helper environment.

    Behaviour under test: the rule that every helper interpreter veny starts
    runs with helper_environ(), checked over the whole package.

    Concrete bug this catches: a new `-c` helper added without `env=`. Two of
    the four existing ones were missed exactly that way when the rule was
    first applied, and nothing failed: the launch directory stayed on their
    import path, so a file there named like a module they import was run.

    Expected value: the count of files is pinned so that the walk below
    cannot pass by finding nothing.
    """
    package = Path(veny.__file__).parent
    with_dash_c = []
    offenders = []
    for path in sorted(package.rglob("*.py")):
        nodes = list(ast.walk(ast.parse(path.read_text())))
        dash_c = sum(isinstance(n, ast.Constant) and n.value == "-c" for n in nodes)
        asked = sum(
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == "helper_environ"
            for n in nodes
        )
        if dash_c:
            with_dash_c.append(path.name)
        if dash_c > asked:
            offenders.append(path.name)

    assert with_dash_c == [
        "alias_index.py",
        "cache_search.py",
        "stdlib_index.py",
        "verify.py",
    ]
    assert offenders == []
