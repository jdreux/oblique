"""Opens audio and never listens to it."""

from oblique import AudioFileInput
from oblique.inputs.audio.testsignals import ensure_test_audio
from tests.check_fixtures.common import patch


def oblique_patch(width: int, height: int):
    return patch(width, height, audio=AudioFileInput(str(ensure_test_audio("groove"))))
