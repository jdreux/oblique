"""The path of one module of a patch, as the page copies it, looked up without the page."""

import pytest

from oblique.core.edits import Edit
from oblique.core.errors import ObliqueError
from oblique.core.sketchbook import write_edits
from oblique.toolkit import describe_module

PATCH = """\
from oblique.core.oblique_patch import ObliquePatch
from oblique.modules.core.visual_noise import VisualNoiseModule, VisualNoiseParams
from oblique.modules.effects.blur_module import BlurModule
from oblique.modules.effects.level_module import LevelModule


def soft(source):
    return source.to(BlurModule, kernel_size=5)


class Own(LevelModule):
    def __init__(self, params):
        super().__init__(params)


def oblique_patch(width, height):
    noise = VisualNoiseModule(VisualNoiseParams(width=width, height=height))
    one = soft(noise)
    two = soft(one)
    last = two.to(Own, name="grade", brightness=0.25)
    return ObliquePatch(tick_callback=lambda t: last)
"""


def line(text):
    return next(number for number, each in enumerate(PATCH.splitlines(), 1) if text in each)


@pytest.fixture
def patch(tmp_path, monkeypatch):
    (tmp_path / "patch.py").write_text(PATCH)
    monkeypatch.chdir(tmp_path)
    return "patch.py"


def test_a_path_names_the_module_its_lines_and_its_values(patch):
    info = describe_module(module_name=f"{patch}#grade")
    assert (info.name, info.place.path, info.place.fed_by) == ("Own", "patch.py#grade", ["blur_2"])
    assert info.place.code == [f"patch.py:{line('name=')}"]  # not the line in its own constructor
    values = {value.key: value.value for value in info.place.values}
    assert values["grade.brightness"] == 0.25
    assert "Made at: patch.py:" in info.summary()


def test_two_of_a_kind_made_by_one_line_are_told_apart(patch):
    made = [describe_module(module_name=f"{patch}#{name}").place.code for name in ("blur", "blur_2")]
    inside = f"patch.py:{line('kernel_size')}"
    assert made == [[inside, f"patch.py:{line('one =')}"], [inside, f"patch.py:{line('two =')}"]]


def test_a_name_that_is_not_there_brings_up_those_that_are(patch):
    with pytest.raises(ObliqueError) as caught:
        describe_module(module_name=f"{patch}#blurr")
    assert caught.value.code == "MODULE_UNKNOWN" and "blur" in caught.value.hint


def test_a_swap_and_a_drop_that_the_code_does_not_have_are_told(patch, tmp_path):
    write_edits(tmp_path / patch, [Edit("blur", "BarrelDistortionModule"), Edit("blur_2")])
    swapped = describe_module(module_name=f"{patch}#blur")
    assert swapped.name == "BarrelDistortionModule" and "instead of BlurModule" in swapped.place.changed
    assert swapped.place.code[0] == f"patch.py:{line('kernel_size')}"
    dropped = describe_module(module_name=f"{patch}#blur_2")
    assert dropped.name == "BlurModule" and dropped.place.changed.startswith("dropped")
    assert describe_module(module_name=f"{patch}#grade").place.changed == ""
