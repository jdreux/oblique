"""Edge: one slanted line, and light that falls away from it. Each scene prints that same light another way.

Run it with its own track, or with an Elektron machine in its place::

    oblique live projects.edge.patch --width 1920 --height 1080
    oblique live projects.edge.patch --width 1920 --height 1080 --audio device:tonverk

See README.md for what each track does and what to play.
"""

from __future__ import annotations

import math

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
from projects.edge.modules import CutModule, LineModule, LineParams, PointsModule, peaks
from projects.edge.track import MACHINE, ensure_track

# Which track of your machine plays what. Change the numbers to fit your pattern.
TRACKS = {
    "kick": "track 1",
    "hat": "track 2",
    "rim": "track 3",  # glitchy, with a delay
    "tom": "track 4",  # low and quiet
    "drone": "track 5",
    "texture": "track 6",
    "string": "track 7",  # a held tone
    "fx": "track 8",
}
SLANT = 58.0  # degrees, as in the icon
TURNS = (0.0, 64.0, 180.0, 244.0)  # from there, one after the other. Two of them are the mirror image
TURN = 8  # kicks from one to the next
LEAN = 9.0  # degrees that the drone leans the line, each way
SCENES = {"points": 16, "sums": 16, "bits": 16, "figures": 16, "all": 32}  # kicks that each lasts
PATTERNS = {"line": "A01", "points": "A02", "sums": "A03", "bits": "A04", "figures": "A05", "all": "A06"}
FRACTIONS = ((1, 3), (2, 5), (1, 4), (3, 8))
PAUSE = 1.0  # seconds without a kick after which the drums rest
CELL = (30, 21)  # of the figures


def sound() -> ElektronInput:
    """The machine or file that the show was started with, or else the recording of track.py."""
    if active_override() is not None:
        return elektron(names=TRACKS)
    with override(str(ensure_track())):
        return elektron(MACHINE, names=TRACKS)


class Player:
    """What each track does now. Where only a mix is heard, its kick, hat, bass, middle and highs play the parts."""

    def __init__(self, box: ElektronInput) -> None:
        self.box = box
        self.mix = AudioFeatures(box)
        self.score = Score(self.mix)
        self.string = AudioFeatures(box["string"], num_bands=96)
        self._run = False  # whether the kicks of a mix are a steady run

    @property
    def split(self) -> bool:
        return self.box.state != "partial" and self.box.source.timeline.channels > 2

    @property
    def kicks(self) -> list[float]:
        return self.box["kick"].hits if self.split else self.score.kicks

    @property
    def drums(self) -> bool:
        ages = self.kicks
        if self.split:
            return ages[0] < PAUSE
        # A drone in a mix can pass for quick kicks. Only an even run of slower ones sets off the drums
        gaps = [older - newer for newer, older in zip(ages[:3], ages[1:4], strict=True)]
        self._run = ages[0] < PAUSE and (self._run or (min(gaps) > 0.27 and max(gaps) < 1.15 * min(gaps)))
        return self._run

    def count(self, name: str) -> int:
        if self.split:
            return self.box[name].count
        return {"hat": self.mix.hat_count, "rim": self.mix.kick_count // 4}.get(name, self.mix.kick_count)

    def hit(self, name: str) -> float:
        if self.split:
            return self.box[name].hit
        return self.mix.hat if name == "hat" else 0.0

    def level(self, name: str) -> float:
        if self.split:
            return self.box[name].level
        mix = self.mix
        return {"drone": mix.bass, "string": mix.mid, "texture": mix.high, "rim": 0.6 * mix.hat}.get(name, 0.0)

    def notes(self) -> list[tuple[float, float]]:
        """Where the tones of the strings lie, and how loud each is."""
        return peaks(self.string.spectrum if self.split else self.mix.spectrum, self.level("string"))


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
    """Where the line is now. The kicks turn it, the drone leans it, the tom pushes it."""

    def __init__(self, player: Player) -> None:
        self.player = player
        self.turn = Ease(0.0, 0.035)
        self.near = Ease(-1.3, 0.8)  # it comes in from outside the frame
        self.push = Ease(0.0, 0.03)
        self.drone, self.texture = Ease(0.0, 0.5), Ease(0.0, 0.25)  # slower than they are heard: these two are felt
        self.leant = 0.0  # rounds of the lean so far
        self.rest = 0.0  # when the drums stopped
        self._t = -1.0

    def update(self) -> None:
        frame, player = current_frame(), self.player
        if frame.t == self._t:
            return
        self._t = frame.t
        drums = player.drums
        if drums:
            self.rest = frame.t
        goal = TURNS[max(player.count("kick") - 1, 0) // TURN % len(TURNS)] if drums else 0.0
        way = (goal - self.turn.value + 180.0) % 360.0 - 180.0  # the short one
        self.turn.to(self.turn.value + way, tau=0.035 if drums else 0.7)
        self.near.to(0.0)
        self.push.to(player.hit("tom"))
        self.texture.to(player.level("texture"))
        self.leant += self.drone.to(player.level("drone")) * min(frame.dt, 0.1) / 20.0

    def angle(self) -> float:
        self.update()
        return SLANT + self.turn.value + LEAN * math.sin(2.0 * math.pi * self.leant)

    def offset(self) -> float:
        self.update()
        return self.near.value - 0.05 * self.push.value

    def reach(self) -> float:
        """How far the light falls. When the drums stop it falls back to the line, and grows out of it again."""
        self.update()
        opened = 1.0 if self.player.drums else 0.12 + 0.88 * ramp(current_frame().t - self.rest, 0.0, 6.0)
        return opened * (0.08 + 0.2 * self.drone.value)

    def mist(self) -> float:
        self.update()
        return self.texture.value


def oblique_patch(width: int, height: int) -> ObliquePatch:
    """Build the patch."""
    box = sound()
    player, size = Player(box), {"width": width, "height": height}
    conductor, slant = Conductor(player), Slant(player)

    def line(name: str, draw: str, **values) -> LineModule:
        """One of the pictures of the line. They move together."""
        return LineModule(LineParams(**size, name=name, draw=draw, angle=slant.angle, offset=slant.offset, **values))

    # The light: the drone sets its reach, a kick sends a front through it, the texture hangs veins of it in the dark,
    # and the rim tears it
    light = line("light", "light", reach=slant.reach, level=0.85)
    far = line("far", "far")
    mist = FieldModule(
        FieldParams(
            **size,
            name="mist",
            scale=2.4,
            stretch=5.0,
            angle=slant.angle,
            warp=0.35,
            level=0.52,
            contrast=3.0,
            speed=lambda: 0.05 + 0.8 * slant.mist(),
            intensity=lambda: 0.6 * slant.mist(),
        )
    )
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
    clouded = light.mix(mist, amount=1.0, op=CompositeOp.LIGHT, name="clouded")
    lit = clouded.mix(fronts, amount=1.0, op=CompositeOp.LIGHT, name="lit")
    torn = lit.to(
        TearModule,
        name="tear",
        amount=lambda: 0.14 * player.level("rim"),  # the level, so that its echoes tear too, each one less
        pattern=lambda: player.count("rim"),
        bands=18.0,
        share=0.3,
    ).to(FramingModule, name="close", zoom=1.3)  # so close that no slab brings its end into the frame

    # Four ways to print it
    points = torn.to(
        PointsModule,
        name="points",
        speed=lambda: (20.0 + 70.0 * slant.drone.value) * (1.0 if slant.angle() % 360.0 < 180.0 else -1.0),
        streak=lambda: player.count("hat"),
        strike=lambda: 5.0 * player.hit("hat"),
    )
    sums = torn.to(
        RatioModule,
        name="sums",
        share=1.3,
        cell=(5, 5),
        gap=(1, 1),
        fraction=lambda: FRACTIONS[player.count("kick") // 4 % len(FRACTIONS)],
        offset=lambda: 1 + 3 * (player.count("hat") % 12),
    )
    bits = torn.to(BitsModule, name="bits", depth=7, strips=12, column=2)
    written = HistoryModule(
        HistoryParams(**size, name="written", levels=lambda: player.mix.spectrum, cell=CELL, rate=25.7)
    )
    read = written.mix(torn, amount=0.65, op=CompositeOp.MULTIPLY, name="read")

    def cut(print_: BaseAVModule, scene: str, **others: BaseAVModule) -> CutModule:
        """The print on the lit side of the line, the line itself, and the strings on its dark side."""

        def breaks() -> float:
            conductor.follow(scene)
            return 0.55 * player.level("fx")

        return print_.to(
            CutModule,
            name=f"{scene}_cut",
            angle=slant.angle,
            offset=slant.offset,
            notes=player.notes,
            breaks=breaks,
            pattern=lambda: player.count("fx") * 64 + int(current_frame().t * 10.0) % 64,
            **others,
        )

    # Cut before it is read, so that the number shown large is one that can be seen
    shown = read.to(
        MatteModule,
        name="shown",
        matte_texture=line("shown_side", "side"),
        under_texture=line("dark", "light", level=0.0),
        feather=0.0,
    )
    figures = shown.to(FiguresModule, name="figures", cell=CELL, depth=0.35, reverse=0.6)
    readout = cut(figures, "figures").to(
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
    spectrum = written.to(FiguresModule, name="spectrum", cell=CELL, depth=0.35)
    scenes = {
        "line": cut(points, "line"),
        "points": cut(points, "points"),
        "sums": cut(sums, "sums"),
        "bits": cut(bits, "bits"),
        "figures": readout,
        "all": cut(bits, "all", second=points, third=sums, fourth=spectrum),
    }
    return ObliquePatch(
        audio_output=box,
        scenes={name: Scene(picture, pattern=PATTERNS[name], fade_s=0.0) for name, picture in scenes.items()},
    )
