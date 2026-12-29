"""The agent guide, the skills and CLAUDE.md name commands and tools that exist."""

import re
import shlex
from pathlib import Path

import pytest

from oblique import cli
from oblique.toolkit import all_tools
from oblique.toolkit.registry import all_commands

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs/agent-guide.md"
DOCS = [GUIDE, *sorted((ROOT / ".claude/skills").rglob("*.md"))]
LAUNCHERS = {"ctl", "live", "mcp", "start"}  # commands of oblique/cli.py that are not in the registry
_CODE = re.compile(r"^```\w*\n(.*?)^```|`([^`\n]+)`", re.MULTILINE | re.DOTALL)
_TOOL_ROW = re.compile(r"^\|[^|]*\|[^|]*`oblique[^|]*\|([^|]*)\|$", re.MULTILINE)


def _command_lines(doc: Path) -> list[str]:
    """What follows ``oblique`` in each command written in code in *doc*."""
    code = "\n".join(block or span for block, span in _CODE.findall(doc.read_text(encoding="utf-8")))
    return re.findall(r"^oblique ([a-z].*)$", code, re.MULTILINE)


def test_the_guide_is_short() -> None:
    assert len(GUIDE.read_text(encoding="utf-8").splitlines()) <= 400


@pytest.mark.parametrize("doc", DOCS, ids=lambda doc: str(doc.relative_to(ROOT)))
def test_every_command_named_exists(doc: Path) -> None:
    known = {command.name for command in all_commands()} | LAUNCHERS
    lines = _command_lines(doc)

    assert lines
    assert {line.split()[0] for line in lines} <= known


def test_every_full_command_in_the_guide_parses() -> None:
    lines = [line for line in _command_lines(GUIDE) if "projects." in line]

    assert len(lines) > 8
    for line in lines:
        cli.build_parser().parse_args(shlex.split(line, comments=True))


def test_every_mcp_tool_named_in_the_guide_exists() -> None:
    cells = _TOOL_ROW.findall(GUIDE.read_text(encoding="utf-8"))
    # Arguments are given in parentheses after a tool's name.
    named = {name for cell in cells for name in re.findall(r"`([a-z_]+)`", re.sub(r"\([^)]*\)", "", cell))}

    assert named >= {"check_patch", "contact_sheet", "compare", "scaffold"}
    assert named <= {spec.name for spec in all_tools()}


def test_claude_md_lists_every_tool_with_its_summary() -> None:
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")

    for spec in all_tools():
        assert f"# {spec.name}: {spec.summary}" in text, spec.name
