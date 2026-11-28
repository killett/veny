"""The environment veny gives the helper interpreters it starts."""

import os


def helper_environ() -> dict[str, str]:
    """Build the environment for a helper interpreter veny starts with `-c`.

    For `python -c`, Python puts the current directory first on sys.path.
    Every helper veny starts with `-c` imports something (the import check,
    the two interpreter probes, the installed-versions probe), so each would
    then find a file or folder in the directory veny was started from: a
    stray `yaml.py` there made the import check report PyYAML as installed,
    and a `json.py` there was executed by the interpreter probes.
    PYTHONSAFEPATH=1 (Python 3.11+) stops that and still honours PYTHONPATH,
    as the real run does.

    A variable, not the `-P` flag: an interpreter older than 3.11 ignores the
    variable but rejects the flag, and the activated-virtualenv branch can
    hand veny such an interpreter.

    A copy, never a change to os.environ: the user's script inherits veny's
    environment, and with this variable set it would lose its own folder
    from sys.path.

    Returns:
        A copy of the current environment with PYTHONSAFEPATH set to "1".
    """
    return {**os.environ, "PYTHONSAFEPATH": "1"}
