"""Pin the AST walker that finds what a module imports and where from."""

import ast

from veny.analysis.imports import SysPathVisitor
from veny.analysis.literals import collect_pathlib_aliases


def test_sys_path_built_with_the_slash_operator_is_discovered() -> None:
    """The '/' gap silently hid whole sys.path directories from veny."""
    tree = ast.parse(
        "import sys\n"
        "from pathlib import Path\n"
        'sys.path.insert(0, Path("/opt/libs") / "extra")\n'
    )
    visitor = SysPathVisitor(collect_pathlib_aliases(tree))
    visitor.visit(tree)

    assert visitor.paths == {"/opt/libs/extra": True}


def _visit(source: str) -> SysPathVisitor:
    """Run the sys.path visitor over a module's source.

    Args:
        source: The module's text.

    Returns:
        The visitor, after it has walked the whole module.
    """
    tree = ast.parse(source)
    visitor = SysPathVisitor(collect_pathlib_aliases(tree))
    visitor.visit(tree)
    return visitor


def test_a_path_line_that_cannot_be_read_is_recorded_with_its_line_and_text() -> None:
    """An `append` whose argument cannot be evaluated is reported, not dropped.

    Concrete bug this catches: the silent drop this visitor had before. A
    module in a folder added through `__file__` was then sent to PyPI with no
    word about why, and the user had nothing to connect the refusal to the
    line that caused it.
    """
    visitor = _visit(
        "import os\n"
        "import sys\n"
        'sys.path.append("/opt/readable")\n'
        "sys.path.insert(0, os.path.dirname(__file__))\n"
    )

    assert visitor.paths == {"/opt/readable": False}
    assert visitor.unreadable == [(4, "sys.path.insert(0, os.path.dirname(__file__))")]


def test_extend_plus_equals_and_an_unreadable_assignment_are_recorded() -> None:
    """Every spelling that adds to sys.path without being interpreted is reported.

    Concrete bug this catches: reporting only `append` and `insert`. `extend`
    and `+=` are not interpreted at all, so their folders are invisible to
    veny in exactly the same way and deserve the same warning.
    """
    visitor = _visit(
        "import sys\n"
        'sys.path.extend(["/opt/a"])\n'
        'sys.path += ["/opt/b"]\n'
        "sys.path = compute()\n"
    )

    assert visitor.paths == {}
    assert visitor.unreadable == [
        (2, "sys.path.extend(['/opt/a'])"),
        (3, "sys.path += ['/opt/b']"),
        (4, "sys.path = compute()"),
    ]


def test_statements_that_add_no_unknown_folder_are_not_recorded() -> None:
    """Readable statements, a removal, and look-alikes on other objects are not unreadable.

    Concrete bugs this catches: treating "not a folder veny keeps" as "could
    not be read" -- `sys.path.insert(0, "")` evaluates fine, to the launch
    directory, and `sys.path.remove(...)` adds nothing; and dropping the
    check that the object is sys.path at all, which would warn on every
    `total += 1`, `self.path.append(item)` and `os.path.extend(...)` in the
    user's code. A warning on any of these is noise, and noise is what
    teaches a user to ignore the real one.
    """
    visitor = _visit(
        "import os\n"
        "import sys\n"
        'sys.path = ["/opt/a", "/opt/b"]\n'
        'sys.path.insert(0, "")\n'
        'sys.path.remove("/opt/a")\n'
        "total = 0\n"
        "total += 1\n"
        "class Walker:\n"
        "    def step(self, item):\n"
        "        self.path.append(item)\n"
        "        self.path += [item]\n"
        'os.path.extend(["/opt/c"])\n'
        "paths = {}\n"
        'paths[0:0] = ["/opt/d"]\n'
    )

    assert visitor.paths == {"/opt/a": False, "/opt/b": False, "": True}
    assert visitor.unreadable == []


def test_slice_assignment_and_addsitedir_are_recorded() -> None:
    """The two remaining ways to add a folder are reported like `extend` and `+=`.

    Concrete bug this catches: silence. `sys.path[0:0] = [...]` and
    `site.addsitedir(...)` both put a folder on the path that veny does not
    read, so a module found only there is sent to PyPI; without a warning
    nothing connects that to the line that caused it.
    """
    visitor = _visit(
        "import site\n"
        "import sys\n"
        'sys.path[0:0] = ["/opt/a"]\n'
        'site.addsitedir("/opt/b")\n'
    )

    assert visitor.paths == {}
    assert visitor.unreadable == [
        (3, "sys.path[0:0] = ['/opt/a']"),
        (4, "site.addsitedir('/opt/b')"),
    ]


def test_the_visitor_keeps_statement_order_and_marks_what_leads() -> None:
    """Folders are kept in the order of their statements; only `insert(0, ...)` leads.

    Behaviour under test: what SysPathVisitor.paths records beside each
    folder.

    Concrete bug this catches: holding the folders in a set, which is what
    the visitor did. The scan then searched them in alphabetical order and
    after the script's own folder, whatever the script said, so with a module
    of one name in two folders veny read the one Python does not import. The
    inserts at index 1 and at a variable index catch treating every insert as
    leading.
    """
    visitor = _visit(
        "import sys\n"
        'sys.path.append("/opt/z")\n'
        'sys.path.insert(0, "/opt/front")\n'
        'sys.path.insert(1, "/opt/second")\n'
        'sys.path.insert(n, "/opt/variable")\n'
        'sys.path.append("/opt/a")\n'
    )

    assert list(visitor.paths.items()) == [
        ("/opt/z", False),
        ("/opt/front", True),
        ("/opt/second", False),
        ("/opt/variable", False),
        ("/opt/a", False),
    ]
    assert visitor.unreadable == []
