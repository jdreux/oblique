"""Three scenes that fade into one another, on the test groove.

While ``oblique live projects.demo.demo_scenes`` runs, ``oblique ctl scene.go name=drift`` changes the
scene, and so does the list on the light path page. ``projects.demo.demo_scenes:auto_patch`` also fades to the
next scene by itself every ten seconds.
"""

from oblique import AudioFeatures, AudioFileInput, ObliquePatch, Scene, go
from oblique.core.frame import current_frame
from oblique.modules.effects.echo import EchoModule
from oblique.modules.effects.flow_field import FlowFieldModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams
from projects.demo import demo_track

SCENES = ("rings", "drift", "lattice")
AUTO_SECONDS = 10.0


def _build(width: int, height: int, every_s: float | None) -> ObliquePatch:
    audio = AudioFileInput(demo_track())
    features = AudioFeatures(audio)
    period: list[int | None] = [None]

    def follow() -> None:
        """Ask for the next scene at each new period, once, so that a key still has its say."""
        if every_s is None:
            return
        now = int(current_frame().t // every_s)
        if now != period[0]:
            if period[0] is not None:
                go(SCENES[now % len(SCENES)], fade_s=2.0)
            period[0] = now

    def pulse(base: float, amount: float, level: str = "kick"):
        def read() -> float:
            follow()
            return base + amount * getattr(features, level)

        return read

    def shapes(shape: str, name: str, **values) -> ShapesModule:
        return ShapesModule(ShapesParams(width=width, height=height, shape=shape, name=name, **values))

    radius, light = pulse(0.25, 0.2, "bass"), pulse(0.8, 2.5, "energy")
    rings = (
        shapes("ring", "rings", count=6, spread=0.05, radius=radius, intensity=light)
        .to(EchoModule, name="rings_echo", interval=0.12, zoom=1.12, decay=0.6)
        .to(PaletteModule, name="rings_colour", palette="ember")
        .finish(name="rings_grade")
    )
    drift = (
        shapes("line", "lines", count=7, radius=0.7, spread=0.11, glow=0.1, intensity=pulse(0.3, 2.0, "energy"))
        .to(FlowFieldModule, name="flow", flow=pulse(0.6, 1.5, "bass"), decay=0.8)
        .to(PaletteModule, name="drift_colour", palette="ice")
        .finish(name="drift_grade")
    )
    lattice = (
        shapes("dot", "dots", count=14, spread=0.07, thickness_px=pulse(2.0, 7.0), intensity=pulse(0.5, 2.0, "high"))
        .to(PaletteModule, name="lattice_colour", palette="ultraviolet")
        .finish(name="lattice_grade")
    )
    return ObliquePatch(
        audio_output=audio,
        scenes={"rings": Scene(rings), "drift": Scene(drift, fade_s=2.0), "lattice": Scene(lattice)},
    )


def oblique_patch(width: int, height: int) -> ObliquePatch:
    """The three scenes, changed by hand."""
    return _build(width, height, None)


def auto_patch(width: int, height: int) -> ObliquePatch:
    """The same, fading to the next scene every ten seconds."""
    return _build(width, height, AUTO_SECONDS)
