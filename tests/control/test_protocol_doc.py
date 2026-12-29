"""``docs/control-protocol.md`` names the methods and events that the code has."""

from __future__ import annotations

import re
from pathlib import Path

from oblique.control import protocol
from oblique.control.show import Show
from oblique.testing.headless_show import HeadlessEngine
from tests.conftest import create_gpu_context

ROOT = Path(__file__).resolve().parents[2]
DOCUMENT = (ROOT / "docs/control-protocol.md").read_text(encoding="utf-8")


def _section(name: str) -> str:
    return re.search(rf"^## {name}\n(.*?)(?=^## |\Z)", DOCUMENT, re.MULTILINE | re.DOTALL)[1]


def _headings(section: str) -> list[str]:
    return re.findall(r"^#{3,4} `([\w.]+)`$", section, re.MULTILINE)


def test_methods() -> None:
    create_gpu_context().release()
    registered: list[str] = []
    with Show(str(ROOT / "tests/reference_patches/ref_generative.py"), control=False) as show:
        loaded = show.load((32, 18))
        show.on_frame(lambda dt: registered.extend(show.server.methods) or show.quit())
        show.run(HeadlessEngine(loaded.patch, 32, 18), sound=False)

    section = _section("Methods")
    missing = [
        name for line in re.findall(r"^Not available yet: (.*)$", section, re.MULTILINE) for name in line.split(", ")
    ]
    missing = [name.strip("`.") for name in missing]
    assert sorted(_headings(section)) == sorted(registered)
    assert sorted([*registered, *missing]) == sorted(protocol.METHODS)


def test_events() -> None:
    assert sorted(_headings(_section("Events"))) == sorted(protocol.EVENTS)
