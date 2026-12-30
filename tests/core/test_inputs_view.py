"""What the light path page gets of the sound and of the features."""

import math

import numpy as np
import pytest

from oblique import AudioFileInput
from oblique.core.frame import GearTime
from oblique.core.inputs_view import BANDS, as_number, sound
from oblique.inputs.audio.testsignals import ensure_test_audio


def test_the_bands_follow_the_pitch_and_silence_is_flat():
    sweep = AudioFileInput(str(ensure_test_audio("sweep")))
    tops = []
    for at in (2.0, 6.0):
        sweep.advance_to(at)
        now = sound(sweep, at)
        assert len(now["bands"]) == BANDS and now["level"] > 0.01
        tops.append(int(np.argmax(now["bands"])))
    assert tops[0] < tops[1]
    assert sound(sweep, -1.0) == {"level": 0.0, "bands": [0.0] * BANDS}
    assert sound(None, 0.0) is None


@pytest.mark.parametrize(
    ("name", "value", "number"),
    [
        ("kick", 0.5, 0.5),
        ("drums", True, 1.0),
        ("kicks", [], 0.0),
        ("kicks", [0.0, 0.5], 1.0),
        ("kick_times", [1.0, 2.0], 1.0),
        ("spectrum", [0.1, 0.7, 0.2], 0.7),
        ("BeatClock", GearTime(5.25, 120.0, True, True), 0.25),
        ("strange", "words", None),
        ("strange", math.nan, None),
    ],
)
def test_a_feature_becomes_one_number(name, value, number):
    assert as_number(name, value, 2.0) == number
