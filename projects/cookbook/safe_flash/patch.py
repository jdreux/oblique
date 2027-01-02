"""Safe flash: hard white flashes that stay within the flash-rate limit."""

from oblique import AudioFeatures, AudioFileInput, CompositeOp, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.generative.shapes import ShapesModule, ShapesParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)
    size = dict(width=width, height=height)

    def flash() -> float:
        # The gate: every second kick only, so never more than one flash per 0.36 s (kicks are 0.18 s apart
        # at the closest), and about one a second at 126 BPM. It depends on the audio, not the frame rate.
        return f.kick if f.kick_count % 2 == 1 else 0.0

    # A slit of light: small in area, so its flash hardly moves the mean brightness of the frame
    slit = ShapesModule(
        ShapesParams(
            **size,
            name="slit",
            shape="line",
            count=1,
            radius=1.2,
            rotation=lambda: -14.0 if f.groove > 0.5 else 76.0,
            glow=0.7,
            thickness_px=lambda: 2.5 + 55.0 * flash(),
            intensity=lambda: 0.7 + 1.8 * flash(),
        )
    )
    # A comb across it: bars change height on every second kick. Without drums they lie along the slit
    comb = ShapesModule(
        ShapesParams(
            **size,
            name="comb",
            shape="line",
            rotation=lambda: 76.0 if f.groove > 0.5 else -14.0,
            count=lambda: 48 if f.groove > 0.5 else 11,
            radius=lambda: 0.14 + 0.14 * ((f.kick_count // 2) % 3) if f.groove > 0.5 else 1.2,
            spread=lambda: 0.03 if f.groove > 0.5 else 0.1,
            thickness_px=lambda: 2.0 + 2.5 * f.kick + 6.0 * flash(),
            intensity=lambda: 0.8 + 1.2 * flash() + 0.6 * f.hat,
        )
    )
    out = comb.mix(slit, amount=1.0, op=CompositeOp.ADD).finish(fringe=0.15, grain=0.3)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
