import importlib.util
import sys
import types
from pathlib import Path


def load_module(name: str, path: Path):
    """Load a module from *path* and register it under *name* in ``sys.modules``."""
    parts = name.split(".")
    for i in range(1, len(parts)):
        pkg_name = ".".join(parts[:i])
        pkg_path = path.parents[len(parts) - i - 1]
        if pkg_name == "oblique":
            # The real package imports nothing up front, so it needs no stand-in.
            importlib.import_module(pkg_name)
        elif pkg_name not in sys.modules:
            pkg = types.ModuleType(pkg_name)
            pkg.__path__ = [str(pkg_path)]
            sys.modules[pkg_name] = pkg
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    # Register before executing: dataclasses look their module up in ``sys.modules``.
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module
