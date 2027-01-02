"""Edge: one slanted line, and light that falls away from it. Each scene prints that same light another way.

Run it with its own track, or with an Elektron machine in its place::

    oblique live projects.edge.patch --width 1920 --height 1080
    oblique live projects.edge.patch --width 1920 --height 1080 --audio device:syntakt

See README.md for what each track does and what to play.
"""

from __future__ import annotations

from oblique import AudioFeatures, BaseAVModule, CompositeOp, Ease, ObliquePatch, Scene, Score, elektron, go, ramp
from oblique.core.frame import current_frame
from oblique.inputs.audio.sources import active_override, override
from oblique.inputs.device.elektron.machine_input import ElektronInput
from oblique.modules.composition.framing import FramingModule
from oblique.modules.composition.matte import MatteModule
from oblique.modules.effects.bits import BitsModule
from oblique.modules.effects.figures import FiguresModule
from oblique.modules.effects.fronts import FrontsModule, FrontsParams
from oblique.modules.effects.readout import ReadoutModule
from oblique.modules.effects.tear import TearModule
from oblique.modules.generative.field import FieldModule, FieldParams
from oblique.modules.generative.history import HistoryModule, HistoryParams
from oblique.modules.generative.ratio import RatioModule
from projects.edge.modules import LineModule, LineParams, PointsModule
from projects.edge.track import MACHINE, ensure_track

# Which track of your machine plays what. Change the numbers to fit your pattern.
TRACKS = {
    "kick": "track 1",
    "snare": "track 2",
    "hats": "track 3",
    "perc": "track 4",
    "bass": "track 5",
    "tone": "track 6",
}
SLANT = 58.0  # degrees, as in the icon
TURNS = (0.0, 64.0, 180.0, 244.0)  # from there, one for each snare. Two of them are the mirror image
SCENES = {"points": 16, "sums": 16, "bits": 16, "figures": 16, "all": 32}  # kicks that each lasts
PATTERNS = {"line": "A01", "points": "A02", "sums": "A03", "bits": "A04", "figures": "A05", "all": "A06"}
FRACTIONS = ((1, 3), (2, 5), (1, 4), (3, 8))
PAUSE = 0.75  # seconds without a kick after which the drums rest
CELL = (30, 21)  # of the figures


def sound() -> ElektronInput:
    """The machine or file that the show was started with, or else the recording of track.py."""
    if active_override() is not None:
        return elektron(names=TRACKS)
    with override(str(ensure_track())):
        return elektron(MACHINE, names=TRACKS)


class Player:
    """The hits of each track. Where only a mix is heard, they are found in that."""

    def __init__(self, box: ElektronInput) -> None:
        self.box = box
        self.mix = AudioFeatures(box)
        self.score = Score(self.mix)

    @property
    def split(self) -> bool:
        return self.box.state != "partial" and self.box.source.timeline.channels > 2

    @property
    def kicks(self) -> list[float]:
        return self.box["kick"].hits if self.split else self.score.kicks

    @property
    def drums(self) -> bool:
        return self.kicks[0] < PAUSE

    def count(self, name: str) -> int:
        if self.split:
            return self.box[name].count
        beats = self.mix.kick_count
        return {"kick": beats, "snare": beats // 2, "perc": beats // 4}.get(name, self.mix.hat_count)

    def hit(self, name: str) -> float:
        if self.split:
            return self.box[name].hit
        return self.mix.hat if name in ("hats", "perc") else self.mix.kick

    def level(self, name: str) -> float:
        if self.split:
            return self.box[name].level
        return self.mix.bass if name == "bass" else self.mix.mid


class Conductor:
    """Changes the scene with the kicks, until somebody else does: a pattern, the page or a command."""

    def __init__(self, player: Player) -> None:
        self.player = player
        self.taken = False
        self.asked = "line"
        self.at = -1  # of SCENES
        self.since = 0  # the kick at which the scene came
        self.drums = False
        self._t = -1.0
        self._strange = 0  # frames in which another scene was drawn than the one asked for

    def follow(self, scene: str) -> None:
        """Called by every scene in each frame that it is drawn."""
        t = current_frame().t
        if t == self._t:
            return
        self._t = t
        self._strange = 0 if scene == self.asked else self._strange + 1
        self.taken = self.taken or self._strange > 2
        kicks, drums = self.player.count("kick"), self.player.drums
        if drums != self.drums:
            self.drums = drums
            if drums:
                self.at, self.since = (self.at + 1) % len(SCENES), kicks - 1
        if drums and kicks - self.since > list(SCENES.values())[self.at]:
            self.at, self.since = (self.at + 1) % len(SCENES), kicks - 1
        wanted = list(SCENES)[self.at] if drums else "line"
        if not self.taken and wanted != self.asked:
            self.asked = wanted
            go(wanted, fade_s=0.0)


class Slant:
    """Where the line is now: turned by each snare, and back at the slant of the icon while the drums rest."""

    def __init__(self, player: Player) -> None:
        self.player = player
        self.turn = Ease(0.0, 0.035)
        self.near = Ease(-1.3, 0.8)  # it comes in from outside the frame
        self.rest = 0.0  # when the drums stopped
        self._t = -1.0

    def _update(self) -> None:
        now = current_frame().t
        if now == self._t:
            return
        self._t = now
        drums = self.player.drums
        if drums:
            self.rest = now
        goal = TURNS[self.player.count("snare") % len(TURNS)] if drums else 0.0
        way = (goal - self.turn.value + 180.0) % 360.0 - 180.0  # the short one
        self.turn.to(self.turn.value + way, tau=0.035 if drums else 0.7)
        self.near.to(0.0)

    def angle(self) -> float:
        self._update()
        return SLANT + self.turn.value

    def offset(self) -> float:
        self._update()
        return self.near.value

    def open(self) -> float:
        """1 with drums. When they stop the light falls back to the line, and grows out of it again."""
        self._update()
        return 1.0 if self.player.drums else 0.12 + 0.88 * ramp(current_frame().t - self.rest, 0.0, 6.0)


def oblique_patch(width: int, height: int) -> ObliquePatch:
    """Build the patch."""
    box = sound()
    player, size = Player(box), {"width": width, "height": height}
    conductor, slant = Conductor(player), Slant(player)

    def line(name: str, draw: str, shift: float = 0.0, **values) -> LineModule:
        """One of the three pictures of the line. They move together."""
        return LineModule(
            LineParams(**size, name=name, draw=draw, angle=slant.angle, offset=lambda: slant.offset() + shift, **values)
        )

    # The light: it reaches further with the bass, a kick sends a front through it, and the tone clouds it
    light = line("light", "light", reach=lambda: slant.open() * (0.15 + 0.15 * player.level("bass")))
    far = line("far", "far")
    mist = FieldModule(FieldParams(**size, name="mist", scale=2.2, level=0.75, contrast=1.4, speed=0.25))
    fronts = FrontsModule(
        FrontsParams(
            **size,
            name="fronts",
            distance_texture=far,
            ages=lambda: player.kicks,
            speed=1.5,
            width_px=26.0,
            tail=0.1,
            fade=2.6,
            intensity=0.7,
        )
    )
    clouded = mist.mix(light, amount=lambda: 0.9 * player.level("tone"), op=CompositeOp.MULTIPLY, name="clouded")
    lit = clouded.mix(fronts, amount=1.0, op=CompositeOp.LIGHT, name="lit")
    torn = lit.to(
        TearModule,
        name="tear",
        amount=lambda: 0.14 * player.hit("perc"),
        pattern=lambda: player.count("perc"),
        bands=18.0,
        share=0.3,
    ).to(FramingModule, name="close", zoom=1.3)  # so close that no slab brings its end into the frame

    # Four ways to print it
    points = torn.to(
        PointsModule,
        name="points",
        speed=lambda: (26.0 + 60.0 * player.level("bass")) * (1.0 if slant.angle() % 360.0 < 180.0 else -1.0),
        streak=lambda: player.count("hats"),
        strike=lambda: 5.0 * player.hit("hats"),
    )
    sums = torn.to(
        RatioModule,
        name="sums",
        share=1.3,
        cell=(5, 5),
        gap=(1, 1),
        fraction=lambda: FRACTIONS[player.count("kick") // 4 % len(FRACTIONS)],
        offset=lambda: 1 + 3 * (player.count("hats") % 12),
    )
    bits = torn.to(BitsModule, name="bits", depth=7, strips=12, column=2)
    written = HistoryModule(
        HistoryParams(**size, name="written", levels=lambda: player.mix.spectrum, cell=CELL, rate=25.7)
    )
    read = written.mix(torn, amount=0.65, op=CompositeOp.MULTIPLY, name="read")

    dark = line("dark", "light", level=0.0)

    def cut(
        print_: BaseAVModule, name: str, scene: str = "", under: BaseAVModule = dark, shift: float = 0.0
    ) -> MatteModule:
        """The print on the lit side of the line, and the line itself. The last one of a scene says which it is."""

        def edge() -> float:
            if scene:
                conductor.follow(scene)
            return 4.0

        side = line(f"{name}_side", "side", shift)
        return print_.to(MatteModule, name=name, matte_texture=side, under_texture=under, feather=0.0, edge=edge)

    # Cut before it is read, so that the number shown large is one that can be seen
    shown = read.to(
        MatteModule, name="shown", matte_texture=line("shown_side", "side"), under_texture=dark, feather=0.0
    )
    figures = shown.to(FiguresModule, name="figures", cell=CELL, depth=0.35, reverse=0.6)
    readout = cut(figures, "figures_cut", "figures").to(
        ReadoutModule,
        name="readout",
        values_texture=shown,
        hits=lambda: player.count("kick"),
        find="change",
        cell=CELL,
        size=44,
        line=1,
        place=lambda: (-0.45 if slant.angle() % 360.0 < 180.0 else 0.45, 0.0),
    )
    # All four at once, each behind a line of its own
    every = cut(bits, "first", shift=-0.66)
    every = cut(points, "second", under=every, shift=-0.22)
    every = cut(sums, "third", under=every, shift=0.22)
    every = cut(
        written.to(FiguresModule, name="spectrum", cell=CELL, depth=0.35), "fourth", "all", under=every, shift=0.66
    )

    scenes = {
        "line": cut(points, "line_cut", "line"),
        "points": cut(points, "points_cut", "points"),
        "sums": cut(sums, "sums_cut", "sums"),
        "bits": cut(bits, "bits_cut", "bits"),
        "figures": readout,
        "all": every,
    }
    return ObliquePatch(
        audio_output=box,
        scenes={name: Scene(picture, pattern=PATTERNS[name], fade_s=0.0) for name, picture in scenes.items()},
    )
