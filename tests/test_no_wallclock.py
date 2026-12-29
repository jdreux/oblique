"""Nothing in the render path may read the wall clock or draw unseeded random numbers.

Modules and operators take time from :func:`oblique.core.frame.current_frame` and random numbers
from :func:`oblique.core.frame.rng`. This reads the source of ``modules/`` and ``processing/``,
apart from ``if __name__ == "__main__":`` blocks, which are never part of a render.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[1] / "oblique"
FOLDERS = ("modules", "processing")

# Modules whose every use is a clock or a source of randomness.
BANNED_MODULES = ("time", "datetime", "random", "uuid", "secrets", "numpy.random")
# Single functions of modules that are otherwise fine to import.
BANNED_NAMES = ("os.urandom", "os.getrandom", "glfw.get_time", "glfw.get_timer_value")
# Fine under numpy.random: a type, and a generator whose seed is given.
ALLOWED_NAMES = ("numpy.random.Generator", "numpy.random.default_rng")
# Differ between runs, so they must not make a seed.
UNSTABLE_SEEDS = ("id", "hash")


def _is_main_block(node: ast.stmt) -> bool:
    if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
        return False
    sides = [node.test.left, *node.test.comparators]
    return any(isinstance(side, ast.Name) and side.id == "__name__" for side in sides) and any(
        isinstance(side, ast.Constant) and side.value == "__main__" for side in sides
    )


def _banned(name: str) -> bool:
    if name in ALLOWED_NAMES:
        return False
    return name in BANNED_NAMES or any(name == module or name.startswith(f"{module}.") for module in BANNED_MODULES)


def _dotted(node: ast.expr, aliases: dict[str, str]) -> str | None:
    """The full name of ``a.b.c`` with its import alias undone, or ``None`` if it is not one."""
    if isinstance(node, ast.Name):
        return aliases.get(node.id)
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value, aliases)
        return None if base is None else f"{base}.{node.attr}"
    return None


def _unseeded(call: ast.Call) -> bool:
    seeds = [*call.args, *(keyword.value for keyword in call.keywords)]
    if not seeds or any(isinstance(seed, ast.Constant) and seed.value is None for seed in seeds):
        return True
    return any(
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in UNSTABLE_SEEDS
        for seed in seeds
        for node in ast.walk(seed)
    )


def _imports(nodes: list[ast.AST]) -> tuple[dict[str, str], list[tuple[int, str]]]:
    """What each imported name stands for, and the banned imports."""
    aliases: dict[str, str] = {}
    found: list[tuple[int, str]] = []
    for node in nodes:
        if isinstance(node, ast.Import):
            for item in node.names:
                top = item.name.partition(".")[0]
                aliases[item.asname or top] = item.name if item.asname else top
                if _banned(item.name):
                    found.append((node.lineno, f"import {item.name}"))
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            for item in node.names:
                name = f"{node.module}.{item.name}"
                aliases[item.asname or item.name] = name
                if _banned(name):
                    found.append((node.lineno, f"from {node.module} import {item.name}"))
    return aliases, found


def violations(source: str) -> list[tuple[int, str]]:
    """``(line, what)`` for every clock read or unseeded random source in *source*."""
    tree = ast.parse(source)
    tree.body = [node for node in tree.body if not _is_main_block(node)]
    nodes = list(ast.walk(tree))
    aliases, found = _imports(nodes)

    for node in nodes:
        if isinstance(node, ast.Attribute):
            name = _dotted(node, aliases)
            # Report ``np.random.rand`` once, not also the ``np.random`` inside it.
            if name and _banned(name) and name != "numpy.random":
                found.append((node.lineno, name))
        elif isinstance(node, ast.Call):
            if _dotted(node.func, aliases) == "numpy.random.default_rng" and _unseeded(node):
                found.append((node.lineno, "default_rng() without a stable seed"))
    return sorted(set(found))


def test_no_wall_clock_or_unseeded_randomness_in_the_render_path() -> None:
    files = [path for folder in FOLDERS for path in sorted((PACKAGE / folder).rglob("*.py"))]
    assert len(files) > 30, "the scan found too few files to mean anything"

    found = [
        f"{path.relative_to(PACKAGE.parent)}:{line}: {what}"
        for path in files
        for line, what in violations(path.read_text(encoding="utf-8"))
    ]

    assert not found, "use current_frame() or rng() from oblique.core.frame:\n  " + "\n  ".join(found)


@pytest.mark.parametrize(
    "source",
    [
        "import time\ntime.time()",
        "import time as clock\nclock.perf_counter()",
        "from time import monotonic",
        "from datetime import datetime\ndatetime.now()",
        "import random\nrandom.random()",
        "from random import choice",
        "import numpy as np\nnp.random.rand(3)",
        "import numpy\nnumpy.random.seed(1)",
        "from numpy import random as nr\nnr.uniform()",
        "from numpy.random import randn",
        "import numpy.random",
        "import numpy as np\nnp.random.default_rng()",
        "import numpy as np\nnp.random.default_rng(None)",
        "from numpy.random import default_rng\ndefault_rng(id(object()))",
        "import os\nos.urandom(4)",
        "from os import urandom",
        "import uuid",
        "import glfw\nglfw.get_time()",
        "def later():\n    import time",
    ],
)
def test_the_scan_catches(source: str) -> None:
    assert violations(source)


@pytest.mark.parametrize(
    "source",
    [
        "import numpy as np\nrng = np.random.default_rng(7)",
        "import numpy as np\ndef noise(generator: np.random.Generator) -> None: ...",
        "from oblique.core.frame import rng\nrng().random()",
        "import os\nos.path.join('a', 'b')",
        'if __name__ == "__main__":\n    import time\n    import numpy as np\n    np.random.randn(3)',
        "def time_of(frame):\n    return frame.t",
    ],
)
def test_the_scan_allows(source: str) -> None:
    assert violations(source) == []
