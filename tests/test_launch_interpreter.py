"""Which Python runs the script, tested by running veny for real.

Each test puts a second interpreter in front of veny, runs veny as a
subprocess on a script that prints the environment it is running in, and
compares that with the environment the test built. The expected value never
comes from veny: it is the folder the test created. Nothing here needs PyPI.
The second interpreters come from the standard library's venv module, and the
one package a script needs is a file the test drops into an environment.

The design is docs/superpowers/specs/2026-11-28-launch-interpreter-design.md.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "src"

# What the script under test prints: the environment it is really running in.
# realpath on both sides, because a temporary folder is reached through a
# symlink on macOS and the two spellings must agree.
WHERE_AM_I = "import os\nimport sys\n\nprint(os.path.realpath(sys.prefix))\n"


# Removed by Task 4 of docs/superpowers/plans/2026-11-28-launch-interpreter.md,
# which makes all four pass. strict, so that the task cannot forget to.
NOT_YET = pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="veny still launches its own interpreter on the two no-build paths",
)


def _an_environment(folder: Path) -> Path:
    """Build a virtual environment without pip and return its folder."""
    subprocess.run(
        [sys.executable, "-m", "venv", "--without-pip", os.fspath(folder)],
        check=True,
        timeout=120,
    )
    return folder


def _site_packages(environment: Path) -> Path:
    """Ask an environment's own interpreter where its packages live."""
    result = subprocess.run(
        [
            os.fspath(environment / "bin" / "python"),
            "-c",
            "import sysconfig; print(sysconfig.get_path('purelib'))",
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return Path(result.stdout.strip())


@pytest.fixture(scope="module")
def environments(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """Two environments that are neither veny's own nor each other.

    Returns:
        `target`, which a test puts first on PATH so that it is the python3
        veny classifies against, and `activated`, which a test names in
        VIRTUAL_ENV. Only `activated` holds the module `zzonlyhere`.
    """
    root = tmp_path_factory.mktemp("environments")
    target = _an_environment(root / "target")
    activated = _an_environment(root / "activated")
    (_site_packages(activated) / "zzonlyhere.py").write_text("X = 1\n")
    return target, activated


def _run_veny(
    tmp_path: Path, source: str, *, path_head: Path, virtual_env: Path | None
) -> tuple[subprocess.CompletedProcess[str], str]:
    """Run veny for real on a script holding `source`.

    Args:
        tmp_path: Where the script and veny's own cache folder go.
        source: The script's text.
        path_head: The folder put first on PATH, so its python3 is the one
            veny finds.
        virtual_env: What VIRTUAL_ENV names, or None to leave it unset.

    Returns:
        The finished process, and its whole output for assertion messages.
    """
    script = tmp_path / "proj" / "where.py"
    script.parent.mkdir()
    script.write_text(source)
    home = tmp_path / "home"
    home.mkdir()
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"PYTHONPATH", "PYTHONSAFEPATH", "VIRTUAL_ENV"}
    }
    env["PYTHONPATH"] = os.fspath(SRC)
    env["HOME"] = os.fspath(home)
    env["PATH"] = os.pathsep.join([os.fspath(path_head), env.get("PATH", "")])
    if virtual_env is not None:
        env["VIRTUAL_ENV"] = os.fspath(virtual_env)
    result = subprocess.run(
        [sys.executable, "-m", "veny", "--offline", os.fspath(script)],
        cwd=script.parent,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=180,
    )
    return result, result.stdout + result.stderr


@NOT_YET
def test_a_script_that_needs_nothing_runs_under_python3_from_path(
    tmp_path: Path, environments: tuple[Path, Path]
) -> None:
    """With nothing to install and nothing activated, python3 from PATH runs it.

    Behaviour under test: path 1 of the design, in the shape a tool install
    gives -- the python3 veny classifies against is not the interpreter veny
    itself runs on.

    Concrete bug this catches: launching sys.executable, as veny did through
    0.2.5. The script then runs in veny's own environment, on a Python the
    user did not choose, and dies whenever that Python's standard library
    lacks a module python3 has.

    Expected value obtained by construction: the test built `target` and put
    it first on PATH, so its folder is the only right answer.
    """
    target, _ = environments

    result, output = _run_veny(
        tmp_path, WHERE_AM_I, path_head=target / "bin", virtual_env=None
    )

    assert result.returncode == 0, output
    assert os.path.realpath(target) in result.stdout.splitlines(), output


@NOT_YET
def test_a_script_runs_in_the_activated_environment_that_has_its_package(
    tmp_path: Path, environments: tuple[Path, Path]
) -> None:
    """A package only the activated environment has is found, and used, there.

    Behaviour under test: path 2 of the design. The script imports a module
    that exists nowhere but in the activated environment, and python3 on
    PATH is a third interpreter, so veny's own, the target and the activated
    one are three different environments.

    Concrete bug this catches: checking the activated environment and then
    launching another interpreter. veny reports nothing wrong and the script
    dies with ModuleNotFoundError, which is what 0.2.5 does under a tool
    install for every script that needs a package.

    Expected value obtained by construction: `activated` is the only
    environment holding zzonlyhere, so the script can only have printed that
    folder if it ran there.
    """
    target, activated = environments

    result, output = _run_veny(
        tmp_path,
        "import zzonlyhere\n" + WHERE_AM_I,
        path_head=target / "bin",
        virtual_env=activated,
    )

    assert result.returncode == 0, output
    assert os.path.realpath(activated) in result.stdout.splitlines(), output


@NOT_YET
def test_an_activated_environment_runs_the_script_even_when_path_names_another(
    tmp_path: Path, environments: tuple[Path, Path]
) -> None:
    """VIRTUAL_ENV, not PATH, says which environment runs the script.

    Behaviour under test: "activated first", the owner's decision A. The
    script needs nothing installed, python3 on PATH is one environment, and
    VIRTUAL_ENV names another.

    Concrete bug this catches: giving path 1 its own rule ("launch the
    target") while path 2 launches the activated environment. The two paths
    then disagree about which Python an activated environment means, and a
    script moves between interpreters when it gains or loses an import.

    Expected value obtained by construction: the test names `activated` in
    VIRTUAL_ENV and puts `target` on PATH, so the two answers are different
    folders and only `activated` is right.
    """
    target, activated = environments

    result, output = _run_veny(
        tmp_path, WHERE_AM_I, path_head=target / "bin", virtual_env=activated
    )

    assert result.returncode == 0, output
    assert os.path.realpath(activated) in result.stdout.splitlines(), output


@NOT_YET
def test_a_virtual_env_that_is_gone_is_ignored_with_a_warning(
    tmp_path: Path, environments: tuple[Path, Path]
) -> None:
    """A VIRTUAL_ENV left pointing at a deleted folder does not decide anything.

    Behaviour under test: the owner's decision B. The variable names a folder
    that does not exist, so the run carries on as if it were unset.

    Concrete bug this catches: trusting the variable. veny would hand
    subprocess a python that is not there, and the run would end in a
    FileNotFoundError traceback where 0.2.5 ran the script.

    Expected values obtained by construction and from the design: `target` is
    first on PATH, and the warning's wording is the design's, Part 1.
    """
    target, _ = environments
    gone = tmp_path / "gone"

    result, output = _run_veny(
        tmp_path, WHERE_AM_I, path_head=target / "bin", virtual_env=gone
    )

    assert result.returncode == 0, output
    assert os.path.realpath(target) in result.stdout.splitlines(), output
    assert (
        f"VIRTUAL_ENV names {gone}, which has no Python interpreter in it. "
        "Ignoring it." in output
    )
