"""Demo patches used by documentation and tests."""

import os

from oblique.inputs.audio.testsignals import ensure_test_audio


def demo_track() -> str:
    """Audio file for the demos: ``$OBLIQUE_DEMO_TRACK``, else the bundled test track."""
    return os.environ.get("OBLIQUE_DEMO_TRACK") or str(ensure_test_audio("groove"))
