"""Every capability of Oblique as one typed function.

Each tool is a function in a file of this package, marked with
:func:`~oblique.toolkit.registry.tool`. The command line and the MCP server are built from
:func:`all_tools`, so a new tool is a new file here and nothing else::

    from oblique.toolkit import render_frame, session

    with session():  # one GL context and one set of compiled shaders for every call inside
        early = render_frame(patch="projects.umbra.patch", t=5.0, audio="test:groove")
        late = render_frame(patch="projects.umbra.patch", t=30.0, audio="test:groove")

``judge`` scores a critique packet with a vision model. It is no tool, as each call costs money.

Importing this package loads no graphics or audio library: tools import those when they run.
"""

from importlib import import_module
from pkgutil import iter_modules

from oblique.toolkit.judge import judge
from oblique.toolkit.registry import ToolSpec, all_tools, tool
from oblique.toolkit.results import ImagePath, Result
from oblique.toolkit.session import session

for _file in sorted(entry.name for entry in iter_modules(__path__)):
    import_module(f"{__name__}.{_file}")

# After the imports, so that a tool wins over a file of the same name.
globals().update({_spec.name: _spec.func for _spec in all_tools()})

__all__ = [
    "ImagePath",
    "Result",
    "ToolSpec",
    "all_tools",
    "judge",
    "session",
    "tool",
    *(_spec.name for _spec in all_tools()),
]
