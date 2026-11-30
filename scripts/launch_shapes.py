#!/usr/bin/env python3
"""Check, under a real tool install, which Python veny runs a script with.

veny decides what a script needs against one interpreter and must launch it
under that same interpreter. Under `uv tool install veny` three interpreters
are in play -- veny's own private one, python3 on PATH, and an activated
environment's -- and only a real tool install shows all three apart. The
suite's own tests (tests/test_launch_interpreter.py) cover the rule with a
second interpreter; this script covers the install shape itself, in the
sixteen shapes of docs/superpowers/specs/2026-11-28-launch-interpreter-design.md
and one more.

It installs two venys as uv tools into a scratch folder -- a baseline from
PyPI and a candidate wheel -- runs every shape through both (the two
development shapes run once, from the source tree), and compares what
happened with what is expected of each. It exits 0 only if every outcome is
the expected one, the baseline's included: a baseline that behaves
unexpectedly means the scratch setup is not what this script assumes.

Needs the network (uv fetches the baseline, PyYAML, and any Python it lacks)
and builds real environments, so it is NOT part of `pixi run test`. Run it
before publishing a change to which interpreter launches the script:

    pixi run build
    pixi run python scripts/launch_shapes.py --candidate dist/veny-<version>-py3-none-any.whl

Run it with a Python 3.13 that is not managed by uv (the pixi environment's
is): shape 3 needs a 3.13 that is a different install from veny's own.
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import uv

REPO_ROOT = Path(__file__).resolve().parent.parent
UV = uv.find_uv_bin()

# What is on PATH behind the folder a shape puts first. Deliberately not the
# caller's PATH: a python3 of 3.12 or later found there would become the
# target in shape 8, which needs PATH to offer none.
SYSTEM_PATH = "/usr/bin:/bin"

# veny's own interpreter under the tool install, and the version shape 3
# needs a second install of.
TOOL_PYTHON = "3.13"

WHERE_AM_I = 'import os\nimport sys\n\nprint("ran in", os.path.realpath(sys.prefix))\n'
SCRIPTS = {
    "needs_nothing.py": WHERE_AM_I,
    # Standard library in 3.12, removed in 3.13.
    "needs_cgi.py": "import cgi\n" + WHERE_AM_I,
    "needs_yaml.py": "import yaml\n" + WHERE_AM_I,
    # Standard library in 3.11, removed in 3.12.
    "needs_distutils.py": "import distutils\n" + WHERE_AM_I,
}

STALE_WARNING = "which has no Python interpreter in it. Ignoring it."


@dataclasses.dataclass(frozen=True)
class Shape:
    """One way of running veny, and what each veny is expected to do in it.

    Attributes:
        number: The row number in the design's table; 17 is the extra one.
        label: What the shape is, in a few words.
        script: Which of SCRIPTS is run.
        path_head: The environment whose bin folder leads PATH, by name.
        activated: The environment VIRTUAL_ENV names, by name, or None.
        baseline: The outcome expected of veny 0.2.5, or None when the shape
            is not run through it.
        candidate: The outcome expected of the candidate.
        from_source: True runs the working tree with `python -m veny`
            instead of an installed tool (the development shape).
    """

    number: int
    label: str
    script: str
    path_head: str
    activated: str | None
    baseline: str | None
    candidate: str
    from_source: bool = False


SHAPES = (
    Shape(
        1,
        "python3 is 3.12; needs nothing",
        "needs_nothing.py",
        "t312",
        None,
        "runs in own",
        "runs in t312",
    ),
    Shape(
        2,
        "python3 is 3.12; import cgi",
        "needs_cgi.py",
        "t312",
        None,
        "dies: no cgi",
        "runs in t312",
    ),
    Shape(
        3,
        "python3 is another 3.13 install; needs nothing",
        "needs_nothing.py",
        "t313",
        None,
        "runs in own",
        "runs in t313",
    ),
    Shape(
        4,
        "activated 3.12 environment has PyYAML; import yaml",
        "needs_yaml.py",
        "act",
        "act",
        "dies: no yaml",
        "runs in act",
    ),
    Shape(
        5,
        "activated 3.12 environment; needs nothing",
        "needs_nothing.py",
        "act",
        "act",
        "runs in own",
        "runs in act",
    ),
    Shape(
        6,
        "activated environment lacks PyYAML; import yaml",
        "needs_yaml.py",
        "act_bare",
        "act_bare",
        "told to deactivate",
        "told to deactivate",
    ),
    Shape(
        7,
        "nothing activated; import yaml",
        "needs_yaml.py",
        "t312",
        None,
        "runs in cache",
        "runs in cache",
    ),
    Shape(
        8,
        "no python3 of 3.12 or later on PATH; needs nothing",
        "needs_nothing.py",
        "t311",
        None,
        "runs in own",
        "runs in own",
    ),
    Shape(
        9,
        "activated 3.11 environment has PyYAML; import yaml",
        "needs_yaml.py",
        "act311",
        "act311",
        "dies: no yaml",
        "runs in act311",
    ),
    Shape(
        10,
        "activated 3.11 environment; needs nothing",
        "needs_nothing.py",
        "act311",
        "act311",
        "runs in own",
        "runs in act311",
    ),
    Shape(
        11,
        "VIRTUAL_ENV set, PATH not led by it; import yaml",
        "needs_yaml.py",
        "t312",
        "act",
        "dies: no yaml",
        "runs in act",
    ),
    Shape(
        12,
        "VIRTUAL_ENV set, PATH not led by it; needs nothing",
        "needs_nothing.py",
        "t312",
        "act",
        "runs in own",
        "runs in act",
    ),
    Shape(
        13,
        "development shape; needs nothing",
        "needs_nothing.py",
        "runner",
        None,
        None,
        "runs in runner",
        from_source=True,
    ),
    Shape(
        14,
        "VIRTUAL_ENV names a folder that is gone; needs nothing",
        "needs_nothing.py",
        "t312",
        "gone",
        "runs in own",
        "runs in t312, with the warning",
    ),
    Shape(
        15,
        "VIRTUAL_ENV names a folder that is gone; import yaml",
        "needs_yaml.py",
        "t312",
        "gone",
        "traceback: FileNotFoundError",
        "runs in cache, with the warning",
    ),
    Shape(
        16,
        "development shape; activated 3.12 environment has PyYAML; import yaml",
        "needs_yaml.py",
        "act",
        "act",
        None,
        "runs in act",
        from_source=True,
    ),
    Shape(
        17,
        "activated 3.11 environment; import distutils",
        "needs_distutils.py",
        "act311",
        "act311",
        "dies: no distutils",
        "runs in act311",
    ),
)


def _uv(*arguments: str, env: dict[str, str] | None = None) -> None:
    """Run uv quietly and stop the script if it fails.

    Args:
        *arguments: uv's own arguments.
        env: Variables to add to the caller's environment for this call.
    """
    full_env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"PYTHONPATH", "VIRTUAL_ENV"}
    }
    full_env.update(env or {})
    subprocess.run([UV, "--quiet", *arguments], check=True, env=full_env)


def build(scratch: Path, baseline: str, candidate: Path) -> dict[str, Path]:
    """Build every environment the shapes need, and install both venys.

    Args:
        scratch: An empty folder to build in.
        baseline: What to install as the baseline, as uv spells it.
        candidate: The wheel to install as the candidate.

    Returns:
        Each environment's folder by the name the shapes use, plus
        `own:baseline` and `own:candidate`, each veny's own environment.
    """
    places = {
        "t312": scratch / "t312",
        "t313": scratch / "t313",
        "t311": scratch / "t311",
        "act": scratch / "act",
        "act_bare": scratch / "act_bare",
        "act311": scratch / "act311",
        "gone": scratch / "gone",
        "runner": Path(sys.prefix),
    }
    _uv("venv", "--python", "3.12", os.fspath(places["t312"]))
    _uv("venv", "--python", sys.executable, os.fspath(places["t313"]))
    _uv("venv", "--python", "3.11", os.fspath(places["t311"]))
    _uv("venv", "--python", "3.12", os.fspath(places["act"]))
    _uv("venv", "--python", "3.12", os.fspath(places["act_bare"]))
    _uv("venv", "--python", "3.11", os.fspath(places["act311"]))
    for name in ("act", "act311"):
        python = os.fspath(places[name] / "bin" / "python")
        _uv("pip", "install", "--python", python, "pyyaml")
    for name, what in (("baseline", baseline), ("candidate", os.fspath(candidate))):
        tools = scratch / "tools" / name
        _uv(
            "tool",
            "install",
            "--python",
            TOOL_PYTHON,
            "--python-preference",
            "only-managed",
            what,
            env={
                "UV_TOOL_DIR": os.fspath(tools),
                "UV_TOOL_BIN_DIR": os.fspath(scratch / "toolbin" / name),
            },
        )
        places[f"own:{name}"] = tools / "veny"
        # A project folder each. veny keeps a script's last-used record
        # beside the script, so in a shared folder the second veny would be
        # handed the environment the first one built.
        project = scratch / f"proj-{name}"
        project.mkdir()
        for filename, source in SCRIPTS.items():
            (project / filename).write_text(source)
    return places


def outcome(output: str, places: dict[str, Path], own: Path, home: Path) -> str:
    """Say in a few words what one run did.

    Args:
        output: Everything the run printed.
        places: The environments by name, from build().
        own: The environment of the veny that was run.
        home: The HOME the run was given; veny's cache is under it.

    Returns:
        "runs in <name>", with ", with the warning" appended when veny said
        it was ignoring VIRTUAL_ENV; or "dies: no <module>"; or "traceback:
        FileNotFoundError"; or "told to deactivate"; or "unrecognised".
    """
    ran = re.search(r"^ran in (.+)$", output, re.MULTILINE)
    if ran is not None:
        prefix = Path(ran.group(1))
        name = "somewhere else"
        if prefix == Path(os.path.realpath(own)):
            name = "own"
        elif Path(os.path.realpath(home / "veny")) in prefix.parents:
            name = "cache"
        # A named environment wins over "own": in the development shape the
        # two are the same folder, and the shape expects the name.
        for place_name, place in places.items():
            if ":" not in place_name and prefix == Path(os.path.realpath(place)):
                name = place_name
        warned = ", with the warning" if STALE_WARNING in output else ""
        return f"runs in {name}{warned}"
    died = re.search(r"^ModuleNotFoundError: No module named '([^']+)'$", output, re.M)
    if died is not None:
        return f"dies: no {died.group(1)}"
    if "FileNotFoundError" in output:
        return "traceback: FileNotFoundError"
    if "Please deactivate the current virtual environment" in output:
        return "told to deactivate"
    return "unrecognised"


def run_shape(
    shape: Shape, which: str, scratch: Path, places: dict[str, Path], uv_cache: str
) -> str:
    """Run one shape through one veny and name the outcome.

    Args:
        shape: The shape to run.
        which: "baseline" or "candidate".
        scratch: The folder build() built in.
        places: The environments by name, from build().
        uv_cache: uv's real cache folder. HOME is redirected for the run, so
            uv has to be told where it is.

    Returns:
        The outcome, as outcome() words it.
    """
    home = scratch / f"home-{which}"
    home.mkdir(exist_ok=True)
    head = places[shape.path_head] / "bin"
    env = {
        "HOME": os.fspath(home),
        "PATH": f"{head}:{SYSTEM_PATH}",
        "UV_CACHE_DIR": uv_cache,
    }
    if shape.activated is not None:
        env["VIRTUAL_ENV"] = os.fspath(places[shape.activated])
    if shape.from_source:
        command = [sys.executable, "-m", "veny"]
        env["PYTHONPATH"] = os.fspath(REPO_ROOT / "src")
        own = Path(sys.prefix)
    else:
        command = [os.fspath(scratch / "toolbin" / which / "veny")]
        own = places[f"own:{which}"]
    done = subprocess.run(
        [*command, shape.script],
        cwd=scratch / f"proj-{which}",
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )
    output = done.stdout + done.stderr
    (scratch / f"shape-{shape.number:02d}-{which}.txt").write_text(output)
    return outcome(output, places, own, home)


def main() -> int:
    """Build the scratch setup, run every shape, print the table.

    Returns:
        0 if every outcome was the expected one, 1 otherwise.
    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument(
        "--candidate",
        type=Path,
        required=True,
        help="the wheel to check, e.g. dist/veny-0.2.6-py3-none-any.whl",
    )
    parser.add_argument(
        "--baseline",
        default="veny==0.2.5",
        help="what to install as the baseline (default: %(default)s)",
    )
    parser.add_argument(
        "--scratch",
        type=Path,
        default=None,
        help="an empty or missing folder to build in (default: a new temporary one)",
    )
    args = parser.parse_args()
    if f"{sys.version_info[0]}.{sys.version_info[1]}" != TOOL_PYTHON:
        print(f"Run this with a Python {TOOL_PYTHON}; shape 3 needs one.")
        return 1
    if shutil.which("python3.12", path=SYSTEM_PATH) is not None:
        print(f"python3.12 is in {SYSTEM_PATH}, so shape 8 cannot be set up here.")
        return 1
    candidate = args.candidate.resolve()
    if not candidate.is_file():
        print(f"No wheel at {candidate}.")
        return 1
    scratch = args.scratch or Path(tempfile.mkdtemp(prefix="veny-launch-shapes-"))
    scratch.mkdir(parents=True, exist_ok=True)
    scratch = scratch.resolve()
    if any(scratch.iterdir()):
        print(f"{scratch} is not empty.")
        return 1

    print(f"Building in {scratch} ...")
    places = build(scratch, args.baseline, candidate)
    for which in ("baseline", "candidate"):
        version = subprocess.run(
            [os.fspath(scratch / "toolbin" / which / "veny"), "--version"],
            capture_output=True,
            text=True,
            check=True,
            env={"HOME": os.fspath(scratch), "PATH": SYSTEM_PATH},
        ).stdout.strip()
        print(f"{which}: {version}, in {places[f'own:{which}']}")

    uv_cache = subprocess.run(
        [UV, "cache", "dir"], capture_output=True, text=True, check=True
    ).stdout.strip()
    wrong = 0
    total = 0
    for shape in SHAPES:
        print(f"[{shape.number}] {shape.label}")
        for which, expected in (
            ("baseline", shape.baseline),
            ("candidate", shape.candidate),
        ):
            if expected is None:
                continue
            got = run_shape(shape, which, scratch, places, uv_cache)
            total += 1
            verdict = "ok" if got == expected else f"WRONG, expected: {expected}"
            wrong += got != expected
            name = "source tree" if shape.from_source else which
            print(f"    {name}: {got} [{verdict}]")
    print(f"{total - wrong} of {total} outcomes as expected. Output kept in {scratch}.")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
