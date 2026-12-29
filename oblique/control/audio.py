"""How the sound of a running show is doing."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from oblique.core.runner import FrameRunner

State = Literal["none", "ok", "lost", "ended"]


def audio_state(runner: FrameRunner) -> State:
    """The state of the source the picture follows; ``none`` for a patch without sound."""
    if runner.source is None:
        return "none"
    try:
        return runner.source.source.status()
    except Exception:  # an input of the patch's own may have no source, or one without a state
        return "ok"


def audio_status(runner: FrameRunner) -> dict[str, Any]:
    """The state with the rest of what is known. Asks the sound card for its name, so not for every frame."""
    source, playback = runner.source, runner.playback
    return {
        "state": audio_state(runner),
        "source": None if source is None else str(source.device_name),
        "live": source is not None and source.is_live,
        "playing": playback is not None and playback.position() is not None,
        "output_latency_ms": 0.0 if playback is None else playback.latency * 1000.0,
        "av_offset_ms": runner.av_offset * 1000.0,
    }
