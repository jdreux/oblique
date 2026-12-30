"""Three scenes that follow the clock and the patterns of an Elektron machine, or of any sequencer.

Start it with ``oblique live projects.demo.demo_clock``. On the machine, send clock, transport and
program changes, as docs/elektron.md says. Pattern A01 brings up ``orbit``, A02 ``steps`` and A03
``rounds``. Without a clock it counts 120 beats a minute, and the keys 1 to 3 change the scene. It
makes no sound.
"""

from oblique import BeatClock, ObliquePatch, Scene
from oblique.modules.composition.composite_module import CompositeOp
from oblique.modules.composition.framing import FramingModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams

CELL = 0.2  # between two steps, in frame heights


def oblique_patch(width: int, height: int) -> ObliquePatch:
    beat = BeatClock(bpm=120)
    hit = beat.pulse(decay_s=0.15)
    bar_hit = beat.pulse(beat.beats_per_bar, decay_s=0.5)
    sixteenth = beat.pulse(0.25, decay_s=0.08)
    turn = beat.over(8 * beat.beats_per_bar)

    def shapes(shape: str, name: str, **values) -> ShapesModule:
        return ShapesModule(ShapesParams(width=width, height=height, shape=shape, name=name, **values))

    def step() -> tuple[int, int]:
        """Column and row of the sixteenth that plays, a beat to a row."""
        return divmod(int(beat.bar_phase * 16), 4)[::-1]

    # A slow turn over eight bars, and a twist that opens on each bar
    orbit = (
        shapes(
            "polygon",
            "orbit",
            sides=3,
            count=14,
            spread=0.045,
            radius=0.75,
            rotation=lambda: 9.0 * (1.0 - beat.bar_phase) ** 2,
            intensity=lambda: 0.5 + 1.2 * hit(),
        )
        .to(FramingModule, name="orbit_camera", angle=lambda: 360.0 * turn(), zoom=lambda: 1.0 + 0.12 * bar_hit())
        .to(PaletteModule, name="orbit_colour", palette="ice")
        .finish(name="orbit_grade")
    )

    # The sixteen steps of a bar, with the one that plays lit
    steps = (
        shapes("dot", "steps", count=4, spread=CELL, thickness_px=4.0, intensity=0.25)
        .mix(
            shapes(
                "ring",
                "playhead",
                count=1,
                radius=0.07,
                fill=0.6,
                center=(lambda: (step()[0] - 1.5) * CELL, lambda: (1.5 - step()[1]) * CELL),
                intensity=lambda: (1.2 + 1.8 * hit()) * (0.3 + 0.7 * sixteenth()),
            ),
            op=CompositeOp.LIGHT,
            name="steps_mix",
        )
        .to(PaletteModule, name="steps_colour", palette="ember")
        .finish(name="steps_grade")
    )

    # A ring leaves on each beat and takes a bar to cross the frame
    rounds = (
        shapes(
            "ring",
            "rounds",
            count=5,
            spread=0.3,
            radius=lambda: 0.3 * (4 + beat.phase),
            thickness_px=lambda: 2.0 + 10.0 * hit(),
            intensity=1.2,
        )
        .to(PaletteModule, name="rounds_colour", palette="ultraviolet")
        .finish(name="rounds_grade")
    )
    return ObliquePatch(
        scenes={
            "orbit": Scene(orbit, pattern="A01", fade_s=0.5),
            "steps": Scene(steps, pattern="A02", fade_s=0.5),
            "rounds": Scene(rounds, pattern="A03", fade_s=0.5),
        }
    )
