"""Tests for the environment veny gives the helper interpreters it starts."""

import os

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
