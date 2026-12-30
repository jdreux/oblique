"""Editing the files of a running patch, with a live runner that has no window."""

from __future__ import annotations

import gc
import os
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import mido
import numpy as np
import pytest
import soundfile as sf
from PIL import Image

from oblique.core import live_api, playback, reload, renderer, runner
from oblique.core.midi_mapper import MidiMapper
from oblique.core.param_store import ParamStore, use_store
from oblique.core.patch_loader import load_patch
from oblique.core.reload import Reloader, ReloadEvent, default_roots
from oblique.core.runner import FrameRunner, OfflineClock
from oblique.core.targets import read_pixels
from oblique.modules.core.base_av_module import BaseAVModule
from oblique.testing import golden

SIZE = (16, 8)
FPS = 60

SHADER = """#version 330 core
uniform float u_level;
out vec4 color;
#include "tint.glsl"
void main() { color = vec4(vec3(tint(u_level)), 1.0); }
"""
TINT = "float tint(float x) { return x; }\n"
TRAIL = """#version 330 core
uniform float u_step;
uniform sampler2D u_previous_frame;
out vec4 color;
void main() { color = vec4(texelFetch(u_previous_frame, ivec2(gl_FragCoord.xy), 0).rgb + u_step, 1.0); }
"""
FLAT_PATCH = """from pathlib import Path
from dataclasses import dataclass
from oblique import BaseAVModule, BaseAVParams, ObliquePatch
from oblique.modules.core.base_av_module import ParamFloat

LEVEL = 0.25


@dataclass
class FlatParams(BaseAVParams):
    level: ParamFloat = 0.0


class Flat(BaseAVModule[FlatParams, dict]):
    frag_shader_path = str(Path(__file__).with_name("flat.frag"))

    def prepare_uniforms(self, t):
        return {"u_level": self.value("level")}


def oblique_patch(width, height):
    flat = Flat(FlatParams(width, height, level=LEVEL))
    return ObliquePatch(tick_callback=lambda t: flat)
"""
AUDIO_PATCH = """import patch as flat
from oblique import ObliquePatch
from oblique.inputs.audio.core.audio_file_input import AudioFileInput

def oblique_patch(width, height):
    audio = AudioFileInput("{track}", chunk_size=100)
    {also}
    module = flat.Flat(flat.FlatParams(width, height, level=0.5))
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: module)
"""


class Show:
    """A running patch and its reloader. Edits are seen by the next frame, without the watching thread."""

    def __init__(self, ctx, folder: Path) -> None:
        self.ctx = ctx
        self.folder = folder
        self.store = ParamStore()
        self.events: list[ReloadEvent] = []
        self.runner: FrameRunner | None = None
        self.reloader: Reloader | None = None

    def close(self) -> None:
        if self.runner is not None:
            self.reloader.close()
            self.runner.release()

    def open(self, ref: str | None = None, size: tuple[int, int] = SIZE, **options) -> None:
        with self.store.rebuild():
            loaded = load_patch(ref or str(self.folder / "patch.py"), *size)
        source = loaded.patch.audio_output
        if source is not None and not source.is_started:
            source.start()
        self.runner = FrameRunner(loaded.patch, OfflineClock(0.0, FPS), source, ctx=self.ctx, size=size)
        options = {"sound": False, "interval": None, "on_event": self.events.append, **options}
        self.reloader = Reloader(self.runner, loaded, [self.folder], **options)

    def edit(self, name: str, old: str, new: str) -> None:
        file = self.folder / name
        text = file.read_text()
        assert old in text
        file.write_text(text.replace(old, new))

    def step(self, frames: int = 1) -> float:
        """Draw *frames* frames and return the value that every pixel of the last one has."""
        for _ in range(frames):
            self.reloader.poll()
            result = self.runner.step()
            assert result.error is None
        pixels = read_pixels(result.texture)[..., :3]
        assert pixels.min() == pixels.max()
        return round(float(pixels.flat[0]), 3)

    def said(self) -> list[str]:
        """What the events since the last call were, with the code and line of errors."""
        lines = []
        for event in self.events:
            failure = event.error
            place = f" {failure.code}" if failure else ""
            if failure and failure.file:
                place += f" {Path(failure.file).name}:{failure.line}"
            lines.append(event.kind.removeprefix("reload_") + place)
        self.events.clear()
        return lines


@pytest.fixture
def show(gpu, tmp_path, monkeypatch) -> Iterator[Show]:
    renderer.set_ctx(gpu)
    monkeypatch.syspath_prepend(str(tmp_path))
    files = {"patch.py": FLAT_PATCH, "flat.frag": SHADER, "tint.glsl": TINT, "trail.frag": TRAIL}
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    before = dict(sys.modules)
    show = Show(gpu, tmp_path)
    with use_store(show.store):
        yield show
    show.close()
    renderer.cleanup_shader_cache()
    renderer.cleanup_texture_cache()
    for name in sys.modules.keys() - before.keys():
        if str(getattr(sys.modules[name], "__file__", "")).startswith(str(tmp_path)):
            del sys.modules[name]


@pytest.fixture
def track(tmp_path) -> Callable[..., str]:
    def write(name: str, seconds: int = 2) -> str:
        path = tmp_path / name
        sf.write(path, np.full((seconds * 1000, 1), 0.5), 1000, subtype="FLOAT")
        return str(path)

    return write


# -- a Python edit ---------------------------------------------------------------


def test_an_edit_changes_the_picture_and_leaves_the_audio_alone(show, track) -> None:
    show.edit(
        "patch.py",
        "from oblique.mod",
        "from oblique.inputs.audio.core.audio_file_input import AudioFileInput\nfrom oblique.mod",
    )
    show.edit("patch.py", "ObliquePatch(tick", f'ObliquePatch(audio_output=AudioFileInput("{track("a.wav")}"), tick')
    show.open()
    assert show.step(6) == 0.25
    audio, heard = show.runner.source, []

    show.edit("patch.py", "0.25", "0.75")
    for _ in range(4):
        picture = show.step()
        heard.append(audio.timeline.head_time)

    assert picture == 0.75 and show.said() == ["started", "ok"]
    assert show.runner.source is audio and show.runner.source.source is audio.source and audio.is_started
    assert heard == pytest.approx([i / FPS for i in range(6, 10)], abs=1e-3)


def test_every_edit_is_seen_even_within_a_second_and_at_the_same_size(show) -> None:
    show.open("patch")  # by module name, so through Python's own import and its bytecode files
    for level in (0.5, 0.75, 0.25, 0.5):
        show.edit(
            "patch.py",
            next(t for t in ("0.25", "0.5\n", "0.75") if t in (show.folder / "patch.py").read_text()),
            f"{level}",
        )
        os.utime(show.folder / "patch.py", ns=(0, time.time_ns() // 10**9 * 10**9 + int(level * 1000)))
        assert show.step() == level


def test_a_syntax_error_is_reported_once_and_changes_nothing(show) -> None:
    show.open()
    module = show.reloader.patch.module
    show.step()
    show.edit("patch.py", "LEVEL = 0.25", "LEVEL = = 0.5")
    assert show.step(4) == 0.25
    assert show.said() == ["started", "failed PATCH_IMPORT_FAILED patch.py:6"]
    assert sys.modules[module.__name__] is module

    show.edit("patch.py", "= = 0.5", "= 0.5")
    assert show.step(2) == 0.5 and show.said() == ["started", "ok"]


@pytest.mark.parametrize("fails_on", ["tick 1", "tick 2", "render"])
def test_a_patch_that_fails_its_trial_never_shows(show, fails_on, monkeypatch) -> None:
    logged: list[str] = []
    monkeypatch.setattr(runner, "error", logged.append)
    show.open()
    show.step(3)
    frames, clock = show.runner._index, show.runner.clock._count
    present, stats = show.runner.present, renderer.target_pool().stats
    alive = stats.alive
    if fails_on == "render":
        show.edit("patch.py", 'self.value("level")', "1 / 0")
    else:
        show.edit("patch.py", "lambda t: flat", f"lambda t: count(flat, {fails_on[-1]})")
        show.edit(
            "patch.py",
            "def oblique",
            "seen = []\n\n\ndef count(flat, at):\n    seen.append(1)\n    return 1 / (at - len(seen)) and flat\n\n\n"
            "def oblique",
        )
    show.reloader.poll()
    assert (show.runner._index, show.runner.clock._count) == (frames, clock)
    assert show.runner.present is present and stats.alive == alive
    said = show.said()
    assert len(said) == 2 and said[1].startswith("failed PATCH_TICK_FAILED patch.py:")
    assert show.step(3) == 0.25 and show.said() == [] and logged == []


def test_the_trial_leaves_no_trace_in_the_new_patch(show) -> None:
    show.edit("patch.py", "LEVEL = 0.25", "ticks = []  # counted by the patch itself")
    show.edit("patch.py", "level=LEVEL", "level=lambda: len(ticks) / 8")
    show.edit("patch.py", "lambda t: flat", "lambda t: ticks.append(t) or flat")
    show.open()
    assert show.step(3) == 0.375
    show.edit("patch.py", "/ 8", "/ 4")
    assert show.step() == 0.25  # its first tick
    assert show.step() == 0.5


def test_a_helper_module_imported_before_the_patch_is_reloaded_too(show) -> None:
    (show.folder / "pack").mkdir()
    (show.folder / "pack" / "levels.py").write_text("LEVEL = 0.5\n")
    show.edit("patch.py", "LEVEL = 0.25", "from pack.levels import LEVEL")
    import pack.levels  # noqa: F401

    show.open()
    assert show.step() == 0.5
    show.edit("pack/levels.py", "0.5", "0.75")
    assert show.step() == 0.75
    show.edit("pack/levels.py", "LEVEL = 0.75", "LEVEL 0.25")
    assert show.step() == 0.75 and show.said()[-1] == "failed PATCH_IMPORT_FAILED levels.py:1"
    show.edit("pack/levels.py", "LEVEL 0.25", "LEVEL = 0.25")
    assert show.step() == 0.25


def test_a_folder_inside_a_package_does_not_stop_a_reload(show) -> None:
    (show.folder / "outer" / "inner").mkdir(parents=True)
    (show.folder / "outer" / "inner" / "levels.py").write_text("LEVEL = 0.5\n")
    show.edit("patch.py", "LEVEL = 0.25", "from outer.inner.levels import LEVEL")
    show.open()
    show.edit("outer/inner/levels.py", "0.5", "0.75")
    assert show.step() == 0.75 and show.said() == ["started", "ok"]
    show.edit("outer/inner/levels.py", "LEVEL = 0.75", "LEVEL 0.25")
    assert show.step() == 0.75
    assert {"outer", "outer.inner", "outer.inner.levels"} <= sys.modules.keys()


def test_a_module_written_after_the_patch_that_imports_it_is_found(show) -> None:
    show.open()
    show.edit("patch.py", "LEVEL = 0.25", "from written_later import LEVEL")
    assert show.step(2) == 0.25 and show.said() == ["started", "failed PATCH_IMPORT_FAILED patch.py:6"]
    (show.folder / "written_later.py").write_text("LEVEL = 0.75\n")
    assert show.step() == 0.75


def test_an_edit_during_the_trial_is_not_shown_untried(show, monkeypatch) -> None:
    show.open()
    show.step()
    try_out = FrameRunner.try_out
    edits = iter([("0.5", "0.75")])

    def edited_meanwhile(self, patch):
        try_out(self, patch)
        for old, new in edits:
            show.edit("patch.py", old, new)

    monkeypatch.setattr(FrameRunner, "try_out", edited_meanwhile)
    show.edit("patch.py", "0.25", "0.5")
    assert [show.step(), show.step()] == [0.25, 0.75]
    assert show.said() == ["started", "started", "ok"]


def test_a_deleted_file_changes_nothing_until_it_is_back(show) -> None:
    show.open()
    text = (show.folder / "patch.py").read_text()
    (show.folder / "patch.py").unlink()
    assert show.step(2) == 0.25 and show.said() == []
    (show.folder / "new.py").write_text(text.replace("0.25", "0.5"))
    os.replace(show.folder / "new.py", show.folder / "patch.py")
    assert show.step() == 0.5


def test_a_request_reloads_without_a_change_also_with_python_watching_off(show) -> None:
    show.open(python=False)
    show.edit("patch.py", "0.25", "0.5")
    assert show.step() == 0.25 and show.said() == []
    show.reloader.request()
    assert show.step() == 0.5 and show.said() == ["started", "ok"]


def test_only_files_of_the_author_are_watched(show, monkeypatch) -> None:
    show.open()
    assert set(show.reloader._files) == {str(show.folder / "patch.py")}
    monkeypatch.chdir(Path(__file__).parents[1])
    loaded = load_patch("projects.umbra.patch", *SIZE)
    roots = default_roots(loaded)
    assert roots == [Path(__file__).parents[1]] * 2
    files = reload.python_files(roots, loaded.ref)
    assert str(loaded.file) in files
    assert not [file for file in files if "site-packages" in file or f"{os.sep}oblique{os.sep}core" in file]


# -- values, panel and MIDI ------------------------------------------------------


def test_set_values_stay_after_a_reload_and_after_a_failed_one(show) -> None:
    show.open()
    show.store.set("flat.level", 0.5)
    show.edit("patch.py", "0.25", "0.125")
    assert show.step() == 0.5 and show.store.get("flat.level") == 0.5

    # It fails in its second frame, by when it has registered other values.
    show.edit("patch.py", "level=LEVEL)", 'level=LEVEL, name="other")')
    show.edit("patch.py", "lambda t: flat", "lambda t, seen=[]: seen.append(1) or [flat][len(seen) - 1]")
    assert show.step() == 0.5 and show.said()[-1].startswith("failed")
    assert "flat.level" in show.store and "other.level" not in show.store
    show.store.set("flat.level", 0.75)
    assert show.step() == 0.75


def test_a_failed_patch_leaves_the_midi_map_the_panel_and_the_log_alone(show, monkeypatch) -> None:
    mapper, panel = MidiMapper(show.store), []
    names = ("_controls_fn", "_slider_fn", "_midi_learn_fn", "_midi_map_fn", "_chart_fn")
    said = lambda *args, **kwargs: panel.append(args[0])  # noqa: E731
    for name, function in zip(names, (said, said, mapper.learn, mapper.map, said)):
        monkeypatch.setattr(live_api, name, function)
    monkeypatch.setattr(live_api.store, "_store", show.store)
    monkeypatch.setattr("oblique.core.logger.info", panel.append)
    show.open()

    calls = 'live_api.midi_map(7, "flat.level"); live_api.log("built"); live_api.slider("size", default=0.5)'
    show.edit("patch.py", "LEVEL = 0.25", "from oblique.core import live_api\nLEVEL = 0.25")
    show.edit("patch.py", "    return Ob", f"    {calls}\n    return Ob")
    show.edit("patch.py", "lambda t: flat", 'lambda t: live_api.chart("x", t) or 1 / 0')
    show.step()
    assert mapper.mappings == {} and panel == [] and "custom.size" not in show.store

    show.edit("patch.py", " or 1 / 0", " or flat")
    show.step()
    assert mapper.mappings == {7: "flat.level"} and show.store.get("custom.size") == 0.5
    assert panel == ["built", "x"]


# -- shaders ---------------------------------------------------------------------


def test_editing_an_include_recompiles_only_the_shaders_that_use_it(show) -> None:
    show.open()
    show.step()
    present = renderer._shader_cache[str(renderer.resolve_asset_path(runner._PRESENT_SHADER))]
    module = show.reloader.patch.modules[0]
    show.edit("tint.glsl", "return x", "return 2.0 * x")
    assert show.step() == 0.5
    assert present in renderer._shader_cache.values()
    assert show.reloader.patch.modules[0] is module and show.said() == ["started", "ok"]


def test_a_broken_shader_keeps_its_picture_and_is_reported_once(show) -> None:
    show.open()
    show.step()
    show.edit("tint.glsl", "return x", "return y")
    assert show.step(3) == 0.25 and show.said() == ["started", "failed SHADER_COMPILE tint.glsl:1"]
    show.edit("tint.glsl", "return y", "return 3.0 * x")
    assert show.step() == 0.75 and show.said() == ["started", "ok"]


def test_a_new_patch_with_a_broken_shader_is_tried_again_once_that_is_fixed(show) -> None:
    show.open()
    show.step()
    (show.folder / "new.frag").write_text(
        SHADER.replace("tint(u_level)", "tint(u_level) + 0.5").replace("tint.", "more.")
    )
    show.edit("patch.py", "flat.frag", "new.frag")
    assert show.step(3) == 0.25 and show.said() == ["started", "failed SHADER_INCLUDE_MISSING new.frag:4"]
    (show.folder / "more.glsl").write_text("float tint(float x) { return y; }\n")
    assert show.step(3) == 0.25 and show.said() == ["started", "failed SHADER_COMPILE more.glsl:1"]
    show.edit("more.glsl", "return y", "return x")
    assert show.step(3) == 0.75 and show.said() == ["started", "ok"]


def test_a_shader_edited_during_the_trial_of_a_patch_is_seen(show, monkeypatch) -> None:
    show.open()
    show.step()
    try_out = FrameRunner.try_out

    def edited_meanwhile(self, patch):
        try_out(self, patch)
        show.edit("tint.glsl", "return x", "return x + 0.125")

    monkeypatch.setattr(FrameRunner, "try_out", edited_meanwhile)
    show.edit("patch.py", "0.25", "0.5")
    assert [show.step(), show.step()] == [0.5, 0.625]


def test_shader_watching_can_be_off(show) -> None:
    show.open(shaders=False)
    show.step()
    show.edit("tint.glsl", "return x", "return 2.0 * x")
    assert show.step(2) == 0.25 and show.said() == []


# -- history ---------------------------------------------------------------------

TRAIL_PATCH = (
    FLAT_PATCH.replace('"flat.frag"', '"trail.frag"')
    .replace("u_level", "u_step")
    .replace("    def prepare", "    ping_pong = True\n\n    def prepare")
)


def test_a_trail_goes_on_under_the_same_name_class_and_format(show) -> None:
    (show.folder / "patch.py").write_text(TRAIL_PATCH.replace("0.25", "0.125"))
    show.open()
    assert show.step(3) == 0.375
    show.edit("patch.py", "0.125", "0.25")
    assert [show.step(), show.step(), show.step()] == [0.625, 0.875, 1.125]

    alive = renderer.target_pool().stats.alive
    show.edit("patch.py", "ping_pong = True", 'ping_pong = True\n    texture_format = "rgba32f"')
    assert show.step() == 0.25  # other targets, so it starts over
    assert renderer.target_pool().stats.alive == alive  # those in the old format are gone
    show.edit("patch.py", "level=LEVEL)", 'level=LEVEL, name="another")')
    assert show.step() == 0.25


def test_the_feedback_reference_goes_on_as_if_it_was_never_reloaded(show, gpu) -> None:
    file = show.folder / "ref_feedback.py"
    file.write_text((Path(__file__).parent / "reference_patches" / "ref_feedback.py").read_text())
    size, pictures = (160, 90), []
    for reloads in (False, True):
        one = Show(gpu, show.folder)
        with use_store(one.store):
            one.open(str(file), size)
            for i in range(25):
                if reloads and i in (15, 20):
                    one.reloader.request()
                one.reloader.poll()
                texture = one.runner.step().texture
        assert one.said() == (["started", "ok"] * 2 if reloads else [])
        pictures.append((np.clip(read_pixels(texture)[..., :3], 0, 1) * 255).round().astype(np.uint8))
        one.close()
    assert pictures[0].std() > 10
    assert golden.diff(*pictures).matches


def test_100_reloads_keep_no_targets_and_no_images(show) -> None:
    Image.new("RGBA", (4, 4), "white").save(show.folder / "white.png")
    (show.folder / "patch.py").write_text(TRAIL_PATCH)
    show.edit(
        "patch.py",
        "from oblique import",
        "from oblique.modules.core.media_module import MediaModule, MediaParams\nfrom oblique import",
    )
    image = f'MediaModule(MediaParams(file_path="{show.folder / "white.png"}", width=width, height=height))'
    show.edit("patch.py", "    return Ob", f"    mixed = {image}.mix(flat)\n    return Ob")
    show.edit("patch.py", "lambda t: flat", "lambda t: mixed")
    show.open()
    show.runner.step()
    show.reloader.request()
    show.reloader.poll()
    show.runner.step()
    stats = renderer.target_pool().stats
    alive, held = stats.alive, stats.bytes
    gc.collect()
    gc.disable()  # reference cycles then keep every old patch
    try:
        for _ in range(100):
            show.reloader.request()
            show.reloader.poll()
            assert show.runner.step().error is None
            assert (stats.alive, stats.bytes) == (alive, held)
    finally:
        gc.enable()
    gc.collect()  # the old modules die now, and must not take anything of the new ones along
    show.runner.step()
    assert (stats.alive, stats.bytes) == (alive, held)
    assert show.said() == ["started", "ok"] * 101


# -- inputs ----------------------------------------------------------------------


def _audio_patch(show, track: str, also: str = "pass") -> None:
    (show.folder / "sound.py").write_text(AUDIO_PATCH.format(track=track, also=also))


def test_a_patch_that_asks_for_other_audio_gets_it_and_the_old_one_stops(show, track) -> None:
    a, b = track("a.wav"), track("b.wav")
    _audio_patch(show, a, "other = AudioFileInput('" + b + "'); other.start()")
    show.open(str(show.folder / "sound.py"))
    show.step(5)
    first, other = show.reloader.patch.inputs
    assert first.is_started and other.is_started

    # An unplugged device raises when it is stopped. The new patch runs all the same.
    stop, first.stop = first.stop, lambda: stop() or 1 / 0
    _audio_patch(show, b)
    show.edit("sound.py", "chunk_size=100", "")
    show.step(2)
    assert show.runner.source is other and other.is_started  # it was there already
    assert not first.is_started and show.reloader.patch.inputs == [other]


def test_audio_that_cannot_start_keeps_the_patch_and_its_sound(show, track) -> None:
    _audio_patch(show, track("a.wav"))
    show.open(str(show.folder / "sound.py"))
    show.step(5)
    first = show.runner.source
    track("b.wav")
    show.edit("sound.py", "a.wav", "b.wav")
    show.edit("sound.py", "    pass", "    audio.start = lambda: 1 / 0")
    show.step()
    assert show.said() == ["started", "failed AUDIO_DEVICE_NOT_FOUND"]
    assert show.runner.source is first and first.is_started


def test_an_input_the_patch_starts_itself_is_not_rewound(show, track) -> None:
    _audio_patch(show, track("a.wav"), "audio.start()")
    show.open(str(show.folder / "sound.py"))
    show.step(5)
    audio = show.runner.source
    head = audio.timeline.head_sample
    show.edit("sound.py", "level=0.5", "level=0.75")
    assert show.step() == 0.75
    assert show.runner.source is audio and audio.timeline.head_sample > head > 0


class Card:
    """A sound card that takes chunks at once, counting them, until it is let go."""

    latency = 0.01
    open = 0

    def __init__(self, **kwargs) -> None:
        self.wait = threading.Event().wait

    def __enter__(self):
        Card.open += 1
        return self

    def __exit__(self, *exc) -> None:
        Card.open -= 1

    def write(self, chunk) -> None:
        self.wait(0.001)


def test_playback_runs_through_a_reload_and_changes_with_the_file(show, track, monkeypatch) -> None:
    monkeypatch.setattr(playback.sd, "OutputStream", Card)
    _audio_patch(show, track("a.wav"))
    show.open(str(show.folder / "sound.py"), sound=True)
    playback.play(show.runner, show.runner.source)
    first = show.runner.playback
    show.step(3)
    show.edit("sound.py", "level=0.5", "level=0.75")
    assert show.step() == 0.75
    assert show.runner.playback is first

    clock = show.runner.clock
    show.edit("sound.py", track("a.wav"), track("b.wav"))
    show.step()
    second = show.runner.playback
    assert second is not first and second.audio_input is show.runner.source and show.runner.clock is not clock
    assert not first._thread.is_alive() and first.audio_input.is_started is False

    show.edit("sound.py", "audio_output=audio, ", "")
    show.step()
    assert show.runner.playback is None and show.runner.source is None and Card.open == 0


def test_a_midi_port_stays_open_and_the_trial_takes_no_messages(show, monkeypatch) -> None:
    ports = []

    class Port:
        def __init__(self, name) -> None:
            self.name, self.closed, self.queue = name, False, []
            ports.append(self)

        def iter_pending(self):
            taken, self.queue = self.queue, []
            return iter(taken)

        def close(self) -> None:
            self.closed = True

    monkeypatch.setattr(mido, "open_input", lambda name: Port(name))
    show.edit(
        "patch.py", "LEVEL = 0.25", "from oblique.inputs.midi.core.midi_input import MidiInput\nLEVEL = 0.25\ngot = []"
    )
    show.edit("patch.py", "    return Ob", '    midi = MidiInput("knobs")\n    midi.start()\n    return Ob')
    show.edit("patch.py", "lambda t: flat", "lambda t: got.extend(midi.read()) or flat")
    show.open()
    show.step()
    midi = show.reloader.patch.inputs[0]
    ports[0].queue.append(mido.Message("control_change", control=7, value=99))
    show.edit("patch.py", "0.25", "0.5")
    assert show.step() == 0.5
    assert show.reloader.patch.inputs == [midi] and len(ports) == 1 and not ports[0].closed
    assert [message.value for message in show.reloader.patch.module.got] == [99]

    show.edit("patch.py", 'MidiInput("knobs")', 'MidiInput("keys")')
    show.step()
    assert [(port.name, port.closed) for port in ports] == [("knobs", True), ("keys", False)]


# -- failures after the trial -----------------------------------------------------


@pytest.mark.parametrize("fails_in", ["the modules", "the store"])
def test_a_failure_in_the_swap_puts_everything_back(show, monkeypatch, fails_in) -> None:
    (show.folder / "patch.py").write_text(TRAIL_PATCH.replace("0.25", "0.125"))
    show.open()
    show.store.set("flat.level", 0.125)
    assert show.step(3) == 0.375
    old, module, alive = show.reloader.patch, show.reloader.patch.module, renderer.target_pool().stats.alive

    if fails_in == "the store":  # as the block that builds the patch ends, with the new one in place
        describe = ParamStore._describe

        def fail_at_the_end(self, module) -> None:
            describe(self, module)
            if show.runner.patch is not old.patch:
                raise RuntimeError("no")

        monkeypatch.setattr(ParamStore, "_describe", fail_at_the_end)
    else:
        take_over = BaseAVModule.take_over_from

        def fail_after_taking(self, other) -> None:
            take_over(self, other)
            if other in old.modules:
                raise RuntimeError("no")

        monkeypatch.setattr(BaseAVModule, "take_over_from", fail_after_taking)
    show.edit("patch.py", "0.125", "0.25")
    assert show.step() == 0.5  # the trail goes on from where it was, by the old step
    assert show.said() == ["started", "failed INTERNAL"]
    assert show.reloader.patch is old and show.runner.patch is old.patch
    assert sys.modules[module.__name__] is module and show.store.get("flat.level") == 0.125
    assert show.step(2) == 0.75 and show.said() == []  # not tried again by itself
    assert renderer.target_pool().stats.alive == alive

    monkeypatch.undo()
    show.store.clear("flat.level")
    show.reloader.request()
    assert show.step() == 1.0 and show.said() == ["started", "ok"]


def test_a_second_copy_whose_audio_cannot_start_keeps_the_patch_and_its_sound(show, track, monkeypatch) -> None:
    monkeypatch.setattr(playback.sd, "OutputStream", Card)
    _audio_patch(show, track("a.wav", seconds=3600))  # the card takes it fast, and it must not end by itself
    show.open(str(show.folder / "sound.py"), sound=True)
    playback.play(show.runner, show.runner.source)
    show.step(3)
    first, player = show.runner.source, show.runner.playback
    monkeypatch.setattr(reload, "loads", [], raising=False)
    track("b.wav"), track("c.wav")
    show.edit("sound.py", "    audio = ", "    from oblique.core import reload; reload.loads.append(1)\n    audio = ")
    show.edit("sound.py", 'a.wav"', '" + "bc"[len(reload.loads) - 1] + ".wav"')  # another file each time
    show.edit("sound.py", "    pass", "    if len(reload.loads) == 2: audio.start = lambda: 1 / 0")
    show.step()
    assert show.said() == ["started", "failed AUDIO_DEVICE_NOT_FOUND"]
    assert show.runner.source is first and first.is_started
    assert show.runner.playback is player and player._thread.is_alive()
    playback.play(show.runner, None)


def test_a_call_or_a_listener_that_fails_does_not_stop_the_show(show, monkeypatch) -> None:
    logged: list[str] = []
    monkeypatch.setattr(reload, "error", logged.append)
    monkeypatch.setattr(live_api, "_midi_map_fn", MidiMapper(show.store).map)
    show.open()
    show.reloader.listeners.insert(0, lambda event: 1 / 0)
    show.edit("patch.py", "LEVEL = 0.25", "from oblique.core import live_api\nLEVEL = 0.75")
    show.edit("patch.py", "    return Ob", '    live_api.midi_map([7], "flat.level")\n    return Ob')
    assert show.step() == 0.75 and show.said() == ["started", "ok"]
    assert sum("ZeroDivisionError" in line for line in logged) == 2
    assert sum("a call it made failed: TypeError" in line for line in logged) == 1


def test_a_patch_that_exits_does_not_end_the_show(show) -> None:
    show.open()
    show.edit("patch.py", "LEVEL = 0.25", "import sys; sys.exit(3)")
    assert show.step(2) == 0.25 and show.said() == ["started", "failed INTERNAL"]


def test_poll_does_not_raise_whatever_fails(show, monkeypatch) -> None:
    show.open()
    monkeypatch.setattr(renderer, "recompile_changed_shaders", lambda: 1 / 0)
    assert show.step() == 0.25 and show.said() == ["failed INTERNAL"]


# -- the thread ------------------------------------------------------------------


def test_the_thread_sees_edits_of_patch_and_shader(show) -> None:
    show.open(interval=0.02)
    assert show.step() == 0.25

    def until(level: float) -> None:
        deadline = time.monotonic() + 10
        while show.step() != level:
            assert time.monotonic() < deadline
            time.sleep(0.005)

    (show.folder / "patch.py").write_text("")  # an editor that empties the file first
    (show.folder / "patch.py").write_text(FLAT_PATCH.replace("0.25", "0.5"))
    until(0.5)
    show.edit("tint.glsl", "return x", "return x + 0.25")
    until(0.75)
    assert show.said() == ["started", "ok"] * 2
    show.reloader.close()
    assert not show.reloader._thread.is_alive()
