"""Clipped magenta noise that ignores its music: ``oblique critique`` finds faults in it. No code of the check."""

from oblique import AudioFileInput
from oblique.inputs.audio.testsignals import ensure_test_audio
from tests.check_fixtures.common import patch


def oblique_patch(width: int, height: int):
    return patch(width, height, "ugly.frag", audio=AudioFileInput(str(ensure_test_audio("groove"))))
