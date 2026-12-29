"""The table of tools: what is read from a function, and the parsers and schemas made from it."""

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import pytest

from oblique.core.errors import ObliqueError
from oblique.toolkit import registry
from oblique.toolkit.results import ImagePath, Result, image_paths


@dataclass
class Echo(Result):
    given: dict


@pytest.fixture(autouse=True)
def empty_table(monkeypatch):
    monkeypatch.setattr(registry, "_tools", {})
    monkeypatch.setattr(registry, "_commands", {})


@pytest.fixture
def sample():
    @registry.tool("sample", "A sample.", cli="sample")
    def sample(
        *,
        patch: str,
        count: int,
        kind: Literal["a", "b"] = "a",
        scale: float | None = None,
        tag: list[str] = [],  # noqa: B006
        set: dict[str, float] | None = None,
        sound: bool = True,
        fast: bool = False,
        seed: int = 0,
    ) -> Echo:
        """Do it.

        Args:
            count: How many,
                over two lines: with a colon.
            kind: Which 50%.
            scale: Size.

            tag: Tags.
            set: Values.
            sound: Sound.
            fast: Speed.
        """
        return Echo({"patch": patch, "count": count, "kind": kind, "scale": scale, "tag": tag, "set": set})

    return registry.all_tools()[0]


def parse(*argv: str) -> dict:
    (command,) = registry.all_commands()
    parser = argparse.ArgumentParser(exit_on_error=False)
    command.add_arguments(parser)
    return command.arguments(parser.parse_args(argv))


def test_schema(sample):
    schema = sample.params_schema
    properties = schema["properties"]

    assert schema["required"] == ["patch", "count"]
    assert schema["additionalProperties"] is False
    assert properties["count"] == {"type": "integer", "description": "How many, over two lines: with a colon."}
    assert properties["kind"] == {"type": "string", "enum": ["a", "b"], "description": "Which 50%.", "default": "a"}
    assert properties["scale"] == {"type": ["number", "null"], "description": "Size.", "default": None}
    assert properties["tag"]["items"] == {"type": "string"}
    assert properties["set"]["additionalProperties"] == {"type": "number"}
    assert properties["patch"]["description"] == registry.SHARED_DOCS["patch"]


def test_command_line_gives_only_what_was_typed(sample):
    assert parse("p.py", "3") == {"patch": "p.py", "count": 3}


def test_command_line_round_trip(sample):
    arguments = {
        "patch": "p.py",
        "count": 3,
        "kind": "b",
        "scale": -0.5,
        "tag": ["x", "y"],
        "set": {"grade.exposure": 0.5, "umbra.x": 2.0},
        "sound": False,
        "fast": True,
    }
    argv = registry.command_line(sample, arguments)

    assert argv[:3] == ["sample", "p.py", "3"]
    assert "--no-sound" in argv and "--fast" in argv
    assert parse(*argv[1:]) == arguments


def test_help_shows_defaults_and_survives_percent_signs(sample):
    (command,) = registry.all_commands()
    parser = argparse.ArgumentParser()
    command.add_arguments(parser)

    text = parser.format_help()

    assert "50%" in text and "(default: a)" in text and "(default: 0)" in text


@pytest.mark.parametrize("pair", ["novalue", "=3", "key=x"])
def test_a_bad_pair_is_refused(sample, pair):
    with pytest.raises((argparse.ArgumentError, SystemExit)):
        parse("p.py", "3", "--set", pair)


def test_call_reports_unknown_and_missing_arguments(sample):
    for arguments in ({"patch": "p"}, {"patch": "p", "count": 1, "nope": 2}):
        with pytest.raises(ObliqueError) as caught:
            registry.call(sample.func, arguments)
        assert caught.value.code == "USAGE_ERROR"


def test_mistakes_in_a_tool_are_refused_at_registration():
    def positional(patch: str) -> Echo: ...

    def undocumented(*, nope: str) -> Echo: ...

    def unhinted(*, patch) -> Echo: ...

    def reserved(*, json: bool = False) -> Echo: ...

    def unsupported(*, patch: set) -> Echo: ...

    for func in (positional, undocumented, unhinted, reserved, unsupported):
        with pytest.raises(TypeError, match=func.__name__):
            registry.tool("bad", "Bad.")(func)


def test_names_are_unique():
    def first(*, patch: str) -> Echo: ...

    def second(*, patch: str) -> Echo: ...

    registry.tool("one", "One.", cli="go")(first)
    registry.tool("one", "One.", cli="go")(first)  # its file was reloaded
    with pytest.raises(ValueError, match="already registered"):
        registry.tool("one", "One.")(second)

    registry.tool("two", "Two.", cli="go")(second)
    with pytest.raises(ValueError, match="belongs to both"):
        registry.all_commands()


def test_results_become_plain_json():
    np = pytest.importorskip("numpy")

    @dataclass
    class Nested(Result):
        path: ImagePath
        more: list[ImagePath]
        values: tuple
        file: Path

    result = Nested(
        ImagePath("/a.png"), [ImagePath("/b.png")], (np.float32(0.5), float("nan"), np.arange(2)), Path("x")
    )

    assert result.to_dict() == {
        "path": "/a.png",
        "more": ["/b.png"],
        "values": [0.5, None, [0, 1]],
        "file": "x",
    }
    assert image_paths(result) == ["/a.png", "/b.png"]
