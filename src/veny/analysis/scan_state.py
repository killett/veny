"""The mutable state one import scan accumulates."""

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ImportScan:
    """What scanning a script and its local modules discovered.

    Mutable by design: a scan accumulates into it as it walks. Contrast
    Settings, which is frozen because it is fixed before the run starts.

    Attributes:
        all_imports:           Import names the reachable code actually uses.
        custom_modules:        Local module name to the file that provides it.
        loaded_custom_modules: Names resolved to a local module.
        samedir_files:         Local files found beside the script.
        subfolders:            Package subfolders found under the script.
        sys_path_hints:        Folders whose top level Python searches for the
                               script, in the order veny searches them: the
                               script's own, PYTHONPATH's, then those the
                               script adds to sys.path.
        submodule_names:       Top-level import name to the names imported from
                               directly inside it (`from a import b` and
                               `import a.b` both record b under a).
        seen_stdlib_imports:   Standard-library names skipped during the scan.
    """

    all_imports: set[str] = field(default_factory=set)
    custom_modules: dict[str, Path] = field(default_factory=dict)
    loaded_custom_modules: set[str] = field(default_factory=set)
    samedir_files: list[Path] = field(default_factory=list)
    subfolders: list[str] = field(default_factory=list)
    sys_path_hints: list[Path] = field(default_factory=list)
    submodule_names: dict[str, set[str]] = field(default_factory=dict)
    seen_stdlib_imports: set[str] = field(default_factory=set)
