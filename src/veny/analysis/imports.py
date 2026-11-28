"""Walk a module's AST and record what it imports, and from where.

Import names are normalized to their top-level component before anything
classifies them, so a dotted name never reaches the stdlib check verbatim.
A relative import is the exception: it is resolved against the importing
file and recorded as the module key of the file it reads, never as a name.
"""

import ast
import logging
import os
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path

import emmykit as ek

from .call_graph import _SEP, FunctionInfo, ModuleInfo
from .literals import safe_eval
from .scan_state import ImportScan


def _is_sys_path(node: ast.AST) -> bool:
    """Report whether an expression is spelled `sys.path`.

    Args:
        node: The expression to test.

    Returns:
        True for the attribute `path` of the name `sys`.
    """
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "sys"
        and node.attr == "path"
    )


class SysPathVisitor(ast.NodeVisitor):
    """Visitor class to extract sys.path modifications.

    Attributes:
        paths:      The folders a module adds to sys.path, where the statement
                    could be read, in the order of the statements. Each maps
                    to whether its statement puts it ahead of everything
                    already on sys.path (`sys.path.insert(0, ...)`).
        unreadable: The line number and source text of each statement that
                    adds to sys.path in a way this visitor cannot turn into a
                    folder. The scan reports these, because a module in such
                    a folder will not be recognised as the user's own.
    """

    def __init__(self, pathlib_aliases: set[str] | None = None) -> None:
        """Initialize the sys.path visitor."""
        self.paths: dict[str, bool] = {}
        self.unreadable: list[tuple[int, str]] = []
        self._aliases = pathlib_aliases or set()

    def visit_Assign(self, node: ast.Assign) -> None:
        """Visit an assignment statement and check if it's modifying sys.path."""
        target = node.targets[0] if node.targets else None
        if target is not None and _is_sys_path(target):
            paths = safe_eval(ast.unparse(node.value), pathlib_aliases=self._aliases)
            if isinstance(paths, list):
                self.paths.update(
                    dict.fromkeys((p for p in paths if isinstance(p, str)), False)
                )
            else:
                self.unreadable.append((node.lineno, ast.unparse(node)))
        elif isinstance(target, ast.Subscript) and _is_sys_path(target.value):
            # sys.path[0:0] = [...] and its relatives are not interpreted.
            self.unreadable.append((node.lineno, ast.unparse(node)))
        self.generic_visit(node)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        """Record `sys.path += ...`, which this visitor does not interpret."""
        if _is_sys_path(node.target):
            self.unreadable.append((node.lineno, ast.unparse(node)))
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        """Visit a function call and check if it's modifying sys.path."""
        if isinstance(node.func, ast.Attribute) and _is_sys_path(node.func.value):
            if node.func.attr in {"append", "insert"}:
                # None is safe_eval's "could not evaluate". An empty string
                # evaluated fine: it is the directory the script is started
                # from, and the scan turns it into that folder.
                path = (
                    safe_eval(ast.unparse(node.args[-1]), pathlib_aliases=self._aliases)
                    if node.args
                    else None
                )
                if isinstance(path, str):
                    # insert(0, path) leads. For append the first argument
                    # is the path itself, which is never 0.
                    first = node.args[0]
                    self.paths[path] = (
                        isinstance(first, ast.Constant) and first.value == 0
                    )
                else:
                    self.unreadable.append((node.lineno, ast.unparse(node)))
            elif node.func.attr == "extend":
                self.unreadable.append((node.lineno, ast.unparse(node)))
        elif (
            isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "site"
            and node.func.attr == "addsitedir"
        ):
            # Adds a folder to sys.path as well; not interpreted.
            self.unreadable.append((node.lineno, ast.unparse(node)))
        self.generic_visit(node)


# The last suffix of an extension module. Its full suffix carries an
# interpreter tag in the middle (name.cpython-312-x86_64-linux-gnu.so,
# name.abi3.so), and the interpreter that will run the script need not be the
# one running veny, so the tag is not matched.
_EXTENSION_SUFFIXES: tuple[str, ...] = (".so", ".pyd")


def _compiled_module(folder: Path, name: str) -> Path | None:
    """Find a module in a folder that has no source for veny to read.

    Args:
        folder: The directory to look in, top level only.
        name: The module's name.

    Returns:
        An extension module (`name.so`, `name.<tag>.so`, `name.pyd`) or a
        sourceless `name.pyc`, if one is a file directly in the folder; else
        None. A folder that cannot be listed holds none.
    """
    try:
        entries = sorted(folder.glob(f"{name}.*"))
    except OSError:
        return None
    for entry in entries:
        is_bytecode = entry.name == f"{name}.pyc"
        if (is_bytecode or entry.suffix in _EXTENSION_SUFFIXES) and ek.safe_is_file(
            entry
        ):
            return entry
    return None


def _holds_submodule(folder: Path, subnames: set[str]) -> bool:
    """Report whether a folder directly holds a sub-module that is imported from it.

    Python imports any directory as a namespace package, so a folder with no
    __init__.py proves nothing by existing: a data folder called `yaml`, or a
    checkout of a library beside a script that imports the installed one,
    would otherwise stop the real package from being installed. What the
    importing code reaches for inside the folder is the evidence.
    `from zzns import mod` is satisfied by `zzns/mod.py`. A bare `import zzns`
    names nothing inside, so a folder never satisfies it.

    Args:
        folder: The candidate, already resolved.
        subnames: The names imported from directly inside it, as the scan
            recorded them.

    Returns:
        True if one of them is a module, a folder or a compiled module
        directly inside the folder.
    """
    return any(
        ek.safe_is_file(folder / f"{sub}.py")
        or ek.safe_is_dir(folder / sub)
        or _compiled_module(folder, sub) is not None
        for sub in subnames
    )


def _relative_target(importing_file: Path, level: int, name: str) -> Path | None:
    """Find the source a relative import reads.

    Python resolves `from .name import x` against the package the importing
    file belongs to, which is the folder the file sits in, and climbs one
    folder for each further dot. Within that folder a package wins over a
    module of the same name.

    Args:
        importing_file: The file that holds the import statement.
        level: The number of leading dots; 1 is the file's own package.
        name: The first name after the dots.

    Returns:
        The package's folder when it has an __init__.py, else the module's
        file; None when there is neither. A compiled module and a folder
        without __init__.py are still the user's own code, but hold nothing
        for the scan to read.
    """
    folder = importing_file.parent
    for _ in range(level - 1):
        folder = folder.parent
    package = folder / name
    if ek.safe_is_file(package / "__init__.py"):
        return package
    module = folder / f"{name}.py"
    return module if ek.safe_is_file(module) else None


def _attribute_of(value: str, attr: str) -> str:
    """Name an attribute of something the collector has already named.

    Args:
        value: A dotted name; or a relative import's module key followed by
            the call graph's separator, which names the module itself.
        attr: The attribute.

    Returns:
        `value.attr`; for a module named by its key, `key::attr`, which is
        the form the call graph splits into a module and a function.
    """
    return f"{value}{attr}" if value.endswith(_SEP) else f"{value}.{attr}"


def process_import(
    scan: ImportScan,
    module_name: str,
    file_path: str | os.PathLike[str],
    *,
    is_stdlib: Callable[[str], bool],
) -> bool:
    """Decide whether an absolute import names the user's own module.

    Python resolves an absolute import against sys.path, wherever the
    importing file sits. So the name is looked for at the top of the path
    folders first: the script's own folder, PYTHONPATH's, then those the
    script adds. A relative import never comes here; the collector
    resolves it against the importing file.

    A name found in none of them is looked for once more, beside the
    importing file. Python finds it there only when that folder is on
    sys.path as the statement runs, which this scan cannot always tell: the
    statement may be the absolute arm of a try/except around a relative
    import, the file may be one nothing imports, or the folder may be added
    by a line the scan cannot read. Taking the name for the user's own is
    then the safer mistake, and a warning says that it was taken so.

    Args:
        scan: The scan to record the verdict in. Reads sys_path_hints and
            submodule_names; fills custom_modules, loaded_custom_modules
            and seen_stdlib_imports.
        module_name: The top-level name being imported.
        file_path: The file that holds the import. Its folder is the last
            place looked in; and a file's import of its own name is left
            unresolved.
        is_stdlib: Predicate returning True for standard-library names.

    Returns:
        True when the name is the user's own module, package, compiled
        module or folder. False for a standard-library name, and for a name
        that has to come from an installed package.
    """
    if is_stdlib(module_name):
        scan.seen_stdlib_imports.add(module_name)
        if logging.getLogger().isEnabledFor(logging.DEBUG):
            logging.debug("Skipping standard library import: %s", module_name)
        return False

    file_path = ek.ensure_file(file_path)

    if logging.getLogger().isEnabledFor(logging.DEBUG):
        logging.debug("Processing import: %s from file %s", module_name, file_path)

    module_path_str = module_name.replace(".", os.sep)

    # Avoid loopback to the same file
    if module_name == file_path.stem:
        if logging.getLogger().isEnabledFor(logging.DEBUG):
            logging.debug("Avoiding loopback to the same file: %s", module_name)
        return False
    if logging.getLogger().isEnabledFor(logging.DEBUG):
        logging.debug("Constructed module path: %s", module_path_str)

    # Check if this module is in the custom_modules dictionary.
    if module_name in scan.custom_modules:
        module_file = scan.custom_modules[module_name]
        if module_name not in scan.loaded_custom_modules:
            scan.loaded_custom_modules.add(module_name)
            if logging.getLogger().isEnabledFor(logging.DEBUG):
                logging.debug(
                    "Resolved via custom_modules: %s → %s", module_name, module_file
                )
        return True

    # --- then the top of each path folder: the script's own, PYTHONPATH's,
    # --- and those the script adds
    for root in scan.sys_path_hints:
        # Look for a package dir with __init__.py first: within one folder
        # Python takes a package over a module of the same name.
        pkg = (root / module_path_str).expanduser().resolve()
        if ek.safe_is_dir(pkg) and ek.safe_is_file(pkg / "__init__.py"):
            scan.custom_modules[module_name] = pkg
            scan.loaded_custom_modules.add(module_name)
            if logging.getLogger().isEnabledFor(logging.DEBUG):
                logging.debug(
                    "Resolved via sys.path hint (package): %s → %s", module_name, pkg
                )
            return True

        # Look for a single-file module
        candidate = (root / f"{module_path_str}.py").expanduser().resolve()
        if ek.safe_is_file(candidate):
            scan.custom_modules[module_name] = candidate
            scan.loaded_custom_modules.add(module_name)
            if logging.getLogger().isEnabledFor(logging.DEBUG):
                logging.debug(
                    "Resolved via sys.path hint (file): %s → %s", module_name, candidate
                )
            return True

    # Nothing with source to read at the top of any path folder. Two kinds of
    # module have none, and they are looked for in the same folders.
    for root in scan.sys_path_hints:
        compiled = _compiled_module(root, module_path_str)
        if compiled is not None:
            scan.custom_modules[module_name] = compiled
            scan.loaded_custom_modules.add(module_name)
            if logging.getLogger().isEnabledFor(logging.DEBUG):
                logging.debug(
                    "Resolved to a compiled module: %s → %s", module_name, compiled
                )
            return True

    # A folder without __init__.py comes last, as it does for Python: a
    # regular module or package anywhere on the path wins over it.
    subnames = scan.submodule_names.get(module_name, set())
    for root in scan.sys_path_hints:
        folder = (root / module_path_str).expanduser().resolve()
        if (
            ek.safe_is_dir(folder)
            and not ek.safe_is_file(folder / "__init__.py")
            and _holds_submodule(folder, subnames)
        ):
            scan.custom_modules[module_name] = folder
            scan.loaded_custom_modules.add(module_name)
            if logging.getLogger().isEnabledFor(logging.DEBUG):
                logging.debug(
                    "Resolved to a folder without __init__.py: %s → %s",
                    module_name,
                    folder,
                )
            return True

    # Last, the importing file's own folder, which is where a one-dot
    # relative import of the same name would look.
    beside = _relative_target(file_path, 1, module_name)
    if beside is not None:
        scan.custom_modules[module_name] = beside
        scan.loaded_custom_modules.add(module_name)
        # Not debug-only: this is a guess, and a wrong one means a package
        # the script needs is not installed.
        logging.warning(
            "%s imports %s, which is in none of the folders Python searches "
            "for this script. Taking it to be %s, beside that file, and "
            "installing nothing for it. Python finds it there only if that "
            "folder is on sys.path when the import runs.",
            file_path,
            module_name,
            beside,
        )
        return True

    if logging.getLogger().isEnabledFor(logging.DEBUG):
        logging.debug(
            "Could not resolve local import, treating as external: %s", module_name
        )
    return False


class ImportFunctionCollector(ast.NodeVisitor):
    """Visitor class to collect function and import information from a module."""

    def __init__(
        self, scan: ImportScan, module_name: str, file_path: str | os.PathLike[str]
    ) -> None:
        """Initialize the import function collector."""
        self.module_info: ModuleInfo = ModuleInfo(module_name)
        self.current_function: str | None = None
        self.current_class: str | None = None
        self.aliases: dict[str, str] = {}
        self.scan: ImportScan = scan
        self.file_path: Path = ek.ensure_path(file_path)
        self.base_classes: dict[str, list[str]] = {}
        self.attr_types: defaultdict[str, dict[str, str]] = defaultdict(
            dict
        )  # {class_name: {attr_name: "QualifiedTypeName"}}
        self._param_types: dict[str, str] = {}  # param name -> "QualifiedTypeName"

    def visit_Import(self, node: ast.Import) -> None:
        """Visit an import statement and add the imported module to the module's list of imports."""
        for alias in node.names:
            name = alias.asname or alias.name
            full_name = alias.name
            top_level_package = full_name.split(".")[0]
            self.aliases[name] = full_name
            self._note_submodule(full_name)
            self._record_import(top_level_package)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        """Visit an import from statement and add the imported module to the module's list of imports."""
        module = node.module or ""
        if node.level:
            self._visit_relative_import(node, module)
            self.generic_visit(node)
            return
        # An absolute import always names a module. Extract the top-level
        # package.
        top_level_package = module.split(".")[0]
        for alias in node.names:
            full_name = f"{module}.{alias.name}"
            name = alias.asname or alias.name
            self.aliases[name] = full_name
            if alias.name != "*":
                self._note_submodule(full_name)
            self._record_import(top_level_package)
        self.generic_visit(node)

    def _record_import(self, name: str) -> None:
        """Record an import for the current function, or for the top level.

        Args:
            name: A top-level import name, or the module key of a relative
                import's target.
        """
        if self.current_function:
            self.module_info.functions[self.current_function].imports_in_function.add(
                name
            )
        else:
            self.module_info.top_level_imports.add(name)

    def _relative_key(self, level: int, name: str) -> str | None:
        """Resolve one relative name and note what the scan must read for it.

        Args:
            level: The number of leading dots in the import statement.
            name: The name to look for: the first one after the dots, or,
                for `from . import x`, the imported name itself.

        Returns:
            The target's module key, which is the resolved path of the
            module's file or of the package's __init__.py; None when the
            target has no source to read.
        """
        target = _relative_target(self.file_path, level, name)
        if target is None:
            return None
        module_file = target / "__init__.py" if ek.safe_is_dir(target) else target
        key = os.fspath(module_file.resolve())
        self.scan.relative_targets[key] = target
        return key

    def _visit_relative_import(self, node: ast.ImportFrom, module: str) -> None:
        """Record a relative import under the file it resolves to.

        A relative import names code in the importing file's own package. It
        is resolved here, against this file, and recorded as its target's
        module key and not as a name: a key cannot be taken for a top-level
        import, and is never looked up on PyPI. A target with no source to
        read (a compiled module, a folder without __init__.py, an attribute
        of the package) is recorded nowhere, because there is nothing to
        read and nothing to install.

        Each name the statement binds is tied to that key, so that a call
        through the name is followed into the target.

        Args:
            node: The statement; its level is one or more.
            module: The dotted name after the dots, empty for
                `from . import x`.
        """
        if module:
            # `from .x import a, b` and `from .x.y import a` both read x.
            first, _, rest = module.partition(".")
            key = self._relative_key(node.level, first)
            if key is None:
                return
            for alias in node.names:
                tail = f"{rest}.{alias.name}" if rest else alias.name
                self.aliases[alias.asname or alias.name] = f"{key}{_SEP}{tail}"
            self._record_import(key)
            return
        # `from . import a, b`: each name may be a module of its own.
        for alias in node.names:
            key = self._relative_key(node.level, alias.name)
            if key is None:
                continue
            self.aliases[alias.asname or alias.name] = f"{key}{_SEP}"
            self._record_import(key)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        """Visit a function definition and add it to the module's list of functions."""
        func_name = node.name
        if self.current_class:
            func_name = f"{self.current_class}.{func_name}"
        self.module_info.functions[func_name] = FunctionInfo()
        if logging.getLogger().isEnabledFor(logging.DEBUG):
            logging.debug(
                "Added function: %s to module %s",
                func_name,
                self.module_info.module_name,
            )
        prev_function = self.current_function
        self.current_function = func_name
        # Track parameter annotations (only while inside this function)
        self._param_types = {}
        for a in node.args.args:
            if a.annotation is not None:
                t = self._type_name(a.annotation)
                if t:
                    self._param_types[a.arg] = t
        self.generic_visit(node)
        self.current_function = prev_function
        self._param_types = {}

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        """Visit a class definition and set the current class."""
        self.module_info.classes.add(node.name)
        prev_class = self.current_class
        self.current_class = node.name

        # Record base classes before visiting the body
        base_class_names = []
        for base in node.bases:
            base_name = self.get_full_name(base)
            if base_name:
                parts = base_name.split(".")
                if parts and parts[0] in self.aliases:
                    alias_target = self.aliases[parts[0]]
                    base_name = alias_target + "." + ".".join(parts[1:])
                base_class_names.append(base_name)
        self.base_classes[node.name] = base_class_names
        if logging.getLogger().isEnabledFor(logging.DEBUG):
            logging.debug(
                "Recorded base classes for %s: %s",
                node.name,
                self.base_classes[node.name],
            )
        # Now that base_classes is set, visit the class body
        self.generic_visit(node)
        self.current_class = prev_class

    def _qual(self, tail: str) -> str:
        """Prepend the current module name + '_SEP' to the input string."""
        return f"{self.module_info.module_name}{_SEP}{tail}"

    def extract_module_name_from_import(self, node: ast.Call) -> str | None:
        """Extract the module name from a dynamic import using __import__."""
        if node.args:
            module_arg = node.args[0]
            if isinstance(module_arg, ast.Constant) and isinstance(
                module_arg.value, str
            ):
                module_name = module_arg.value.split(".")[0]  # Get top-level package
                return module_name
            else:
                # Handle cases where module name cannot be resolved
                logging.error(
                    f"Cannot resolve dynamic import with non-constant module name: {ast.unparse(node)}"
                )
                return None
        else:
            logging.error(f"No arguments provided to __import__(): {ast.unparse(node)}")
            return None

    def _record_call(self, qualified: str) -> None:
        """Record a function call, either in the current function or at the top level."""
        if self.current_function:
            self.module_info.functions[self.current_function].function_calls.add(
                qualified
            )
        else:
            self.module_info.top_level_calls.add(qualified)

    def _maybe_alias(self, name: str) -> str:
        """Replace the first part of 'name' with its alias if it exists."""
        parts = name.split(".")
        if parts and parts[0] in self.aliases:
            parts[0] = self.aliases[parts[0]]
        return ".".join(parts)

    def _maybe_record_func_ref(self, node: ast.AST) -> None:
        """If 'node' looks like a reference to a function, record it as a call."""
        ref = self.get_full_name(node)
        if not ref:
            return
        # Case 1: plain name referring to a function defined in this module
        if "." not in ref and ref in self.module_info.functions:
            self._record_call(ref)
            return
        # Case 2: class defined here passed as a constructor -> treat as __init__
        if "." not in ref and ref in self.module_info.classes:
            self._record_call(self._qual(f"{ref}.__init__"))
            return
        # Case 3: qualified like other_module.func
        if "." in ref:
            qualified = self._maybe_alias(ref)
            self._record_call(qualified)
            return

    def visit_Call(self, node: ast.Call) -> None:
        """Visit a function call and add it to the function's list of calls."""
        func_name = self.get_full_name(node.func)
        original_func_name = func_name
        # Resolve self.<attr>.<method> to the attribute's type
        if func_name and self.current_class:
            parts = func_name.split(".")
            # Pattern: CurrentClass.<attr>.<method>[.<more>]
            if len(parts) >= 3 and parts[0] == self.current_class:
                attr = parts[1]
                method_tail = ".".join(parts[2:])
                t = self.attr_types.get(self.current_class, {}).get(attr)
                if t:
                    # Qualify local classes with the current module
                    if t in self.module_info.classes:
                        func_name = self._qual(f"{t}.{method_tail}")
                    else:
                        # t might already be qualified by an alias (e.g., "ek.LLMs")
                        func_name = f"{t}.{method_tail}"
        if func_name:
            parts = func_name.split(".")
            if parts[0] in self.module_info.classes:
                # It's a class from this module
                if func_name in self.module_info.classes:
                    # func_name is exactly the class name, treat as constructor
                    if logging.getLogger().isEnabledFor(logging.DEBUG):
                        logging.debug(
                            "%s is identified as a class. Converting to __init__ call.",
                            func_name,
                        )
                    func_name = self._qual(f"{func_name}.__init__")
                else:
                    # It's a method/attribute call on a class from this module
                    if logging.getLogger().isEnabledFor(logging.DEBUG):
                        logging.debug(
                            "%s is a method/attribute on a class from the same module. Qualifying with module name.",
                            func_name,
                        )
                    func_name = self._qual(func_name)
            else:
                if logging.getLogger().isEnabledFor(logging.DEBUG):
                    logging.debug("%s is not a class, leaving as-is.", func_name)
            # Handle dynamic imports
            if func_name == "__import__":
                module_name = self.extract_module_name_from_import(node)
                if module_name:
                    self._register_import_name(module_name)
                else:
                    logging.warning(
                        "Cannot resolve dynamic import: %s", ast.unparse(node)
                    )
            # Handle importlib.import_module(...)
            elif func_name == "importlib.import_module":
                abs_name = self.extract_module_name_from_importlib_import_module(node)
                if abs_name:
                    self._register_import_name(abs_name)
                else:
                    logging.warning(
                        "Cannot resolve importlib.import_module call: %s",
                        ast.unparse(node),
                    )
            # Handle importlib.util.spec_from_file_location(...)
            elif func_name == "importlib.util.spec_from_file_location":
                res = self.extract_from_importlib_spec_from_file_location(node)
                if res:
                    self._register_loaded_module(res)
            # Handle importlib.machinery.SourceFileLoader(...).load_module()
            # We match either the constructor itself or the chained .load_module():
            elif func_name == "importlib.machinery.SourceFileLoader":
                res = self.extract_from_importlib_sourcefileloader(node)
                if res:
                    self._register_loaded_module(res)
            # Also catch the chained call: importlib.machinery.SourceFileLoader(...).load_module()
            elif (
                isinstance(node.func, ast.Attribute) and node.func.attr == "load_module"
            ):
                # node.func.value should be the Call to SourceFileLoader(...)
                loader_call = node.func.value
                if isinstance(loader_call, ast.Call):
                    callee = self.get_full_name(loader_call.func)
                    if callee == "importlib.machinery.SourceFileLoader":
                        res = self.extract_from_importlib_sourcefileloader(loader_call)
                        if res:
                            self._register_loaded_module(res)
                        else:
                            logging.warning(
                                "Cannot resolve SourceFileLoader(...).load_module() call: %s",
                                ast.unparse(node),
                            )
            elif func_name.startswith("super."):
                # Handle super calls
                _, method_name = func_name.split(".", 1)
                if self.current_class and self.current_class in self.base_classes:
                    base_classes = self.base_classes[self.current_class]
                    if base_classes:
                        base_class = base_classes[0]  # Assuming single inheritance
                        func_name = f"{base_class}.{method_name}"
                self._record_call(func_name)
            else:
                # Normal calls
                self._record_call(func_name)
        for a in node.args:
            self._maybe_record_func_ref(a)
        for kw in node.keywords:
            if kw.value is not None:
                self._maybe_record_func_ref(kw.value)
        self.generic_visit(node)
        if logging.getLogger().isEnabledFor(logging.DEBUG):
            logging.debug(
                "Call found: original func_name=%s, resolved func_name=%s",
                original_func_name,
                func_name,
            )
        if self.current_function:
            if logging.getLogger().isEnabledFor(logging.DEBUG):
                logging.debug(
                    "Adding function call %s to %s", func_name, self.current_function
                )
        else:
            if logging.getLogger().isEnabledFor(logging.DEBUG):
                logging.debug("Adding top-level call: %s", func_name)

    def get_full_name(self, node: ast.AST) -> str | None:
        """Get the full name of a node, including any aliases."""
        if isinstance(node, ast.Name):  # Handle variable names
            if node.id in ("self", "cls"):  # Handle class methods
                if self.current_class:
                    return self.current_class
                else:
                    return node.id
            elif node.id == "super":  # Handle super() calls
                return "super"
            else:
                return self.aliases.get(node.id, node.id)
        elif isinstance(node, ast.Attribute):  # Handle attribute access
            value = self.get_full_name(node.value)
            return _attribute_of(value, node.attr) if value else node.attr
        elif isinstance(node, ast.Call):  # Handle super() calls
            func_name = self.get_full_name(node.func)
            return func_name
        return None

    def _type_name(self, node: ast.AST) -> str | None:
        """Extract a string type name from an annotation or qualified name.

        Handles Name or Attribute, using aliases when needed.
        """
        if isinstance(node, ast.Name):
            return self.aliases.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            base = self._type_name(node.value)
            return _attribute_of(base, node.attr) if base else node.attr
        return None

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        """Visit an annotated assignment and record attribute types.

        e.g. self.thing: Thing = thing.
        """
        if (
            self.current_class
            and isinstance(node.target, ast.Attribute)
            and isinstance(node.target.value, ast.Name)
            and node.target.value.id == "self"
        ):
            t = self._type_name(node.annotation)
            if t:
                self.attr_types[self.current_class][node.target.attr] = t
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        """Visit an assignment and try to infer attribute types from RHS.

        e.g. self.thing = thing   (infer type from param annotation if possible).
        """
        for tgt in node.targets:
            if (
                self.current_class
                and isinstance(tgt, ast.Attribute)
                and isinstance(tgt.value, ast.Name)
                and tgt.value.id == "self"
            ):
                # Try to infer type from RHS if RHS is a Name that matches a typed param
                if isinstance(node.value, ast.Name):
                    pname = node.value.id
                    t = self._param_types.get(pname)
                    if t:
                        self.attr_types[self.current_class][tgt.attr] = t
        self.generic_visit(node)

    # --- Importlib helpers -------------------------------------------------

    def _const_str(self, node: ast.AST) -> str | None:
        """Return node.value if the node is a constant string; else None."""
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        return None

    def _resolve_relative_module(self, name: str, package: str | None) -> str | None:
        """Resolve 'name' that may start with dots against an absolute 'package'.

        Mirrors importlib semantics roughly; for our purposes we only need to
        resolve to a package string to feed the rest of the pipeline.
        """
        if not name:
            return None
        if not name.startswith("."):
            return name  # already absolute
        if not package:
            return None  # cannot resolve without a package
        # Count leading dots
        i = 0
        while i < len(name) and name[i] == ".":
            i += 1
        # Climb up 'i-1' levels from package
        pkg_parts = package.split(".")
        if i - 1 > len(pkg_parts):
            return None
        base = ".".join(pkg_parts[: len(pkg_parts) - (i - 1)])
        tail = name[i:]
        return f"{base}.{tail}" if tail else base

    def _note_submodule(self, dotted_name: str) -> None:
        """Record what an import reaches for directly inside a top-level name.

        `import a.b.c` and `from a.b import c` both reach for `b` inside `a`;
        `from a import b` reaches for `b`. This is the only evidence that a
        folder with no __init__.py is meant to be imported, so process_import
        reads it before it treats such a folder as the user's own.

        Args:
            dotted_name: The absolute dotted name the import statement names.
        """
        parts = dotted_name.split(".")
        if len(parts) > 1 and parts[1]:
            self.scan.submodule_names.setdefault(parts[0], set()).add(parts[1])

    def _register_loaded_module(self, found: tuple[str, str | None]) -> None:
        """Record a dynamically loaded module and, when known, its file path.

        The pair is what the importlib extractors return: the module name,
        and the location argument when it was a constant string, else None.
        """
        mod, loc = found
        self._register_import_name(mod)
        if loc:
            self._register_constant_path_for_module(mod, loc)

    def _register_import_name(self, module_name: str) -> None:
        """Record an import for the current function, or for top level.

        Uses the top-level package, to match the existing pipeline.
        """
        top_level = module_name.split(".")[0] if module_name else None
        if not top_level:
            return
        self._note_submodule(module_name)
        self._record_import(top_level)

    def _register_constant_path_for_module(
        self, module_name: str, path_str: str
    ) -> None:
        """Map a dynamically loaded module to its constant file path.

        Best effort: mapping it immediately lets later phases resolve it as a
        local module.
        """
        try:
            # Resolve relative to the file we're analyzing
            base_dir = self.file_path.parent
            p = (
                (base_dir / path_str).expanduser().resolve()
                if not os.path.isabs(path_str)
                else Path(path_str).expanduser().resolve()
            )
        except Exception as e:
            # Deliberately broad: this is best-effort resolution of a string
            # the script wrote, and whatever resolving it raises means only
            # that the path cannot be mapped. The scan goes on without it.
            if logging.getLogger().isEnabledFor(logging.DEBUG):
                logging.debug(
                    "Failed to resolve path %s given base_dir %s: %s",
                    path_str,
                    os.fspath(base_dir),
                    e,
                )
            return
        # Only accept .py files or a directory with __init__.py
        if p.suffix == ".py" and ek.safe_exists(p):
            self.scan.custom_modules[module_name] = p
        elif ek.safe_is_dir(p) and ek.safe_exists(p / "__init__.py"):
            self.scan.custom_modules[module_name] = p

    def extract_module_name_from_importlib_import_module(
        self, node: ast.Call
    ) -> str | None:
        """Handle importlib.import_module(name, package=None) and aliased import_module().

        Only constant strings are supported.
        """
        if not node.args:
            return None
        name = self._const_str(node.args[0])
        if name is None:
            logging.error(
                f"Cannot resolve import_module with non-constant name: {ast.unparse(node)}"
            )
            return None
        pkg = None
        if len(node.args) >= 2:
            pkg = self._const_str(node.args[1])
        else:
            for kw in node.keywords or []:
                if kw.arg == "package":
                    pkg = self._const_str(kw.value)
        if name.startswith("."):
            abs_name = self._resolve_relative_module(name, pkg)
            if abs_name is None:
                logging.error(
                    f"Cannot resolve relative import_module without constant package: {ast.unparse(node)}"
                )
                return None
            return abs_name
        return name

    def extract_from_importlib_spec_from_file_location(
        self, node: ast.Call
    ) -> tuple[str, str] | None:
        """Handle importlib.util.spec_from_file_location(name, location, ...).

        Returns (module_name, location_path) if both are constant strings.
        """
        if len(node.args) < 2:
            return None
        mod = self._const_str(node.args[0])
        loc = self._const_str(node.args[1])
        if mod is None:
            logging.error(
                f"Cannot resolve spec_from_file_location with non-constant module name: {ast.unparse(node)}"
            )
            return None
        if loc is None:
            # We can still record the import name, just no path to register
            return (mod, None)
        return (mod, loc)

    def extract_from_importlib_sourcefileloader(
        self, node: ast.Call
    ) -> tuple[str, str] | None:
        """Handle importlib.machinery.SourceFileLoader(name, path).

        Returns (module_name, path) if both are constant strings.
        """
        if len(node.args) < 2:
            return None
        mod = self._const_str(node.args[0])
        loc = self._const_str(node.args[1])
        if mod is None:
            logging.error(
                f"Cannot resolve SourceFileLoader with non-constant module name: {ast.unparse(node)}"
            )
            return None
        if loc is None:
            return (mod, None)
        return (mod, loc)
