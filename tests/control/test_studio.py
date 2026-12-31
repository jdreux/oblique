"""Notes, takes, options and loops of a running show."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from concurrent.futures import Future
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from oblique.control.show import Show
from oblique.core import renderer, sketchbook
from oblique.core.errors import ObliqueError
from oblique.core.runner import OfflineClock
from oblique.testing.headless_show import HeadlessEngine
from tests.conftest import create_gpu_context

LEVEL = "plain.level"
SHADER = "#version 330 core\nuniform float u_level;\nout vec4 color;\nvoid main() { color = vec4(u_level, 0, 0, 1); }\n"
PATCH = """\
from dataclasses import dataclass
from pathlib import Path
from oblique import AudioFileInput, BaseAVModule, BaseAVParams, ObliquePatch, param
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.core.base_av_module import ParamFloat

@dataclass
class PlainParams(BaseAVParams):
    level: ParamFloat = param(0.25, min=0.0, max=1.0)

class Plain(BaseAVModule):
    frag_shader_path = str(Path(__file__).with_name("plain.frag"))
    def prepare_uniforms(self, t):
        return {"u_level": self.value("level")}

def oblique_patch(width, height):
    module = Plain(PlainParams(width=width, height=height, level=0.25))
    return ObliquePatch(audio_output=AudioFileInput(str(ensure_test_audio("click120"))), tick_callback=lambda t: module)
"""


@pytest.fixture
def patch(tmp_path) -> Iterator[Path]:
    create_gpu_context().release()
    renderer.cleanup_shader_cache()
    (tmp_path / "plain.frag").write_text(SHADER)
    (tmp_path / "patch.py").write_text(PATCH)
    yield tmp_path / "patch.py"
    renderer.cleanup_shader_cache()


def run(patch: Path, script: Callable, frames: int = 2000) -> None:
    """Run a show, going on with the generator *script* before every frame. It yields to draw one."""
    with Show(str(patch), control=False) as show:
        loaded = show.load((32, 18))
        steps: list = []

        def go_on(dt: float) -> None:
            if not steps:
                steps.append(script(show))
            assert show.runner.last is None or show.runner.last.frame.index < frames
            try:
                next(steps[0])
            except StopIteration:
                show.quit()
            except BaseException as exc:
                steps.append(exc)
                show.quit()

        show.on_frame(go_on)
        show.run(HeadlessEngine(loaded.patch, 32, 18, paced=False), sound=False)
    if len(steps) > 1:
        raise steps[1]


def call(show: Show, method: str, **params):
    """The result, also of slow work."""
    result = show.server.call(method, **params)
    return result.result(20) if isinstance(result, Future) else result


def red(path) -> float:
    return float(np.asarray(Image.open(path).convert("RGB"))[..., 0].mean()) / 255


def seen(show: Show) -> float:
    return red(call(show, "frame.grab")["path"])


def test_a_note_has_the_picture_and_values_of_when_it_was_marked(patch, tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    def script(show):
        yield
        call(show, "params.set", key=LEVEL, value=0.75)
        yield
        marked = call(show, "note.mark")
        call(show, "params.set", key=LEVEL, value=0.0)
        yield
        yield
        note = call(show, "note.add", text=" more of this ", mark=marked["mark"])
        assert (note["text"], note["values"], note["by"]) == ("more of this", {LEVEL: 0.75}, "artist")
        assert note["t"] == pytest.approx(marked["t"], abs=0.001)
        assert red(note["picture"]) == pytest.approx(0.75, abs=0.01)
        now = call(show, "note.add", text="and this", by="agent")
        assert red(now["picture"]) == 0
        assert [entry["id"] for entry in call(show, "journal.list", since=1)] == [2]
        about = call(show, "note.add", text="thinner", modules=["plain"])
        assert about["modules"] == ["plain"] and "modules" not in now
        with pytest.raises(ObliqueError, match="list of the names"):
            call(show, "note.add", text="thinner", modules="plain")
        with pytest.raises(ObliqueError, match="needs words"):
            call(show, "note.add", text="  ")

    run(patch, script)
    assert [entry["text"] for entry in sketchbook.read_journal(patch)] == ["more of this", "and this", "thinner"]


def test_takes_bring_back_files_and_values_and_lose_nothing(patch, tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    shader = patch.with_name("plain.frag")

    def script(show):
        yield
        assert show.server.status["take"] == {"number": None, "changed": True}
        first = call(show, "take.save", note="quiet")
        assert (first["number"], red(first["picture"])) == (1, pytest.approx(0.25, abs=0.01))
        assert set(sketchbook.find_take(patch, 1).files) == {"patch.py", "plain.frag"}
        call(show, "params.set", key=LEVEL, value=0.5)
        yield
        assert show.server.status["take"] == {"number": 1, "changed": True}
        call(show, "take.save", note="louder")

        # An edit of both files that nobody kept
        patch.write_text(PATCH.replace("level=0.25))", "level=0.125))"))
        shader.write_text(SHADER.replace("u_level, 0", "1.0 - u_level, 0"))
        call(show, "reload")
        yield
        yield
        yield
        assert seen(show) == pytest.approx(0.5, abs=0.01)
        gone = call(show, "take.go", step=-1)
        assert (gone["number"], gone["saved"]) == (2, 3)
        yield
        yield
        assert patch.read_text() == PATCH and shader.read_text() == SHADER
        assert (show.store.get(LEVEL), seen(show)) == (0.5, pytest.approx(0.5, abs=0.01))
        assert show.server.status["take"] == {"number": 2, "changed": False}

        gone = call(show, "take.go", step=-1)  # the same files, other values
        assert (gone["number"], gone["saved"], gone["files"]) == (1, None, [])
        yield
        yield
        assert seen(show) == pytest.approx(0.25, abs=0.01)
        assert not show.store.entry(LEVEL).overridden
        with pytest.raises(ObliqueError, match="no earlier"):
            call(show, "take.go", step=-1)
        with pytest.raises(ObliqueError, match="no take 9"):
            call(show, "take.go", number=9)

        call(show, "take.go", number=3)
        yield
        yield
        assert "level=0.125" in patch.read_text() and seen(show) == pytest.approx(0.5, abs=0.01)
        assert [take["number"] for take in call(show, "take.list") if take["current"]] == [3]
        assert len(call(show, "take.list")) == 3

    run(patch, script)


def test_a_new_show_knows_which_take_it_starts_on(patch, tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    def keep(show):
        yield
        call(show, "take.save")

    def look(show):
        assert show.server.status["take"]["number"] in (1, None)  # shaders are compiled with the first frame
        yield
        call(show, "take.go", number=1)
        assert len(call(show, "take.list")) == 1  # nothing had to be kept

    run(patch, keep)
    run(patch, look)


def test_options_are_shown_kept_and_dropped(patch, tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    options = [{"name": "far", "values": {LEVEL: 0.5}}, {"name": "near", "values": {LEVEL: 1.0}}]

    def script(show):
        yield
        with pytest.raises(ObliqueError, match="No options"):
            call(show, "options.show", step=1)
        for wrong in (
            [],
            [{"name": "a", "values": {"nothing": 1}}],
            [{"name": "a", "values": {LEVEL: 7}}],
            options[:1] * 2,
        ):
            with pytest.raises(ObliqueError):
                call(show, "options.offer", options=wrong)
        call(show, "options.offer", options=options, question="How close?")
        assert show.store.get(LEVEL) == 0.25
        shown = [call(show, "options.show", step=1)["showing"] for _ in range(4)]
        assert shown == ["far", "near", None, "far"]
        assert call(show, "options.show", step=-1)["showing"] is None
        assert not show.store.entry(LEVEL).overridden  # the patch's own again

        call(show, "options.show", name="near")
        assert call(show, "options.drop") == {"dropped": ["far", "near"]}
        assert show.store.get(LEVEL) == 0.25 and show.server.status["options"] is None

        call(show, "params.set", key=LEVEL, value=0.1)
        call(show, "options.offer", options=options, question="How close?")
        with pytest.raises(ObliqueError, match="None of the options"):
            call(show, "options.keep")
        call(show, "options.show", name="near")
        call(show, "options.show")
        assert show.store.get(LEVEL) == 0.1  # as it was set
        call(show, "options.show", name="far")
        call(show, "params.set", key=LEVEL, value=0.6)  # the artist goes further
        assert call(show, "options.keep") == {"kept": "far", "values": {LEVEL: 0.6}}

    run(patch, script)
    dropped, kept = sketchbook.read_journal(patch)
    assert (dropped["kind"], dropped["options"]) == ("dropped", ["far", "near"])
    assert (kept["kind"], kept["text"], kept["question"], kept["chosen"]) == ("kept", "far", "How close?", {LEVEL: 0.6})


def test_params_reset_lets_the_file_decide(patch, tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    def script(show):
        yield
        call(show, "params.set", key=LEVEL, value=1.0)
        patch.write_text(PATCH.replace("level=0.25))", "level=0.5))"))
        call(show, "reload")
        yield
        yield
        assert show.store.get(LEVEL) == 1.0  # hides the edit
        assert call(show, "params.reset", keys=[LEVEL]) == {"values": {LEVEL: 0.5}}
        with pytest.raises(ObliqueError, match="nothing"):
            call(show, "params.reset", keys=[LEVEL, "nothing"])

    run(patch, script)


def test_a_loop_goes_round_and_the_analysis_hears_it(patch, tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    times: list[tuple[float, float]] = []

    def script(show):
        yield
        with pytest.raises(ObliqueError, match="at least 0.5"):
            call(show, "loop.set", start=2.0, end=2.1)
        call(show, "loop.set", start=2.0, end=3.0)
        show.runner.clock = OfflineClock(2.0, 20)
        for _ in range(60):
            yield
            frame = show.runner.last.frame
            times.append((frame.t, frame.audio_time))
            if frame.t < 2.1:
                show.runner.clock = OfflineClock(frame.t + 0.05, 20)  # quicker than real time
        call(show, "loop.clear")
        assert show.server.status["loop"] is None

    run(patch, script)
    assert all(1.99 <= t < 3.1 for t, _ in times)
    assert all(abs(t - heard) < 0.01 for t, heard in times)
    assert sum(b < a for (a, _), (b, _) in zip(times, times[1:])) >= 2
