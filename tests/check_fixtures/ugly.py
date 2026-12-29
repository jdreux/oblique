"""Clipped magenta noise that ignores its music: what the look rubric must score low. Not one of the check's codes."""

from oblique import AudioFileInput
from oblique.inputs.audio.testsignals import ensure_test_audio
from tests.check_fixtures.common import patch


def oblique_patch(width: int, height: int):
    return patch(width, height, "ugly.frag", audio=AudioFileInput(str(ensure_test_audio("groove"))))
