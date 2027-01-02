"""``oblique path <patch>``: play a patch without a window, small and with its sound, and show its light path."""

from __future__ import annotations

from collections.abc import Mapping
from concurrent.futures import Future

from oblique.control.features.path import most_scale
from oblique.control.show import Show
from oblique.core.errors import ObliqueError
from oblique.core.logger import warning
from oblique.core.playback import seek
from oblique.inputs.audio import override
from oblique.path_ui.remembered import recall
from oblique.path_ui.stills import keep_still
from oblique.testing.headless_show import HeadlessEngine

DRAWN_WIDTH = 640  # at first; the page can ask for more, up to twice the size of the patch


def play_patch(
    patch: str,
    *,
    size: tuple[int, int],
    t: float = 0.0,
    audio: str = "patch",
    values: Mapping[str, float] | None = None,
    preset: str | None = None,
    midi: str | None = None,
    browser: bool = True,
    render_scale: float | None = None,
) -> None:
    """Play *patch* from *t* until Ctrl-C, with its files watched and its page served by a process of its own.

    *render_scale* is the factor on *size* that is drawn, by default what the page was last set to, or ``DRAWN_WIDTH``
    pixels across. *midi* too is by default what the page was last set to, or every input.
    """
    if render_scale is None and (kept := recall("scale")) is not None:
        render_scale = min(kept, most_scale(size))
    with override(audio), Show(patch, midi=midi or recall("midi") or "all") as show:
        loaded = show.load(size, values, preset)
        scale = render_scale or max(0.1, min(1.0, DRAWN_WIDTH / size[0]))
        engine = HeadlessEngine(loaded.patch, *size, sound=True, render_scale=scale)
        opened: list[Future] = []

        def open_page(dt: float) -> None:
            if not opened:
                if t > 0:
                    seek(show.runner, t)
                try:
                    show.server.call("edit.resume")  # this is where they are made
                except ObliqueError as exc:
                    warning(f"The changes of last time are not shown: {exc.message}")
                opened.append(show.server.call("path.open", browser=browser))
                opened[0].add_done_callback(_say)
            elif opened[0].done() and opened[0].exception() is not None:
                show.quit()

        show.on_frame(open_page)
        keep_still(show, patch)
        try:
            show.run(engine, python=True, shaders=True)
        except KeyboardInterrupt:
            return
        if opened and opened[0].done() and (failure := opened[0].exception()) is not None:
            raise failure if isinstance(failure, ObliqueError) else ObliqueError("INTERNAL", str(failure))


def _say(done: Future) -> None:
    if done.exception() is None:
        print(f"Playing. The light path, live: {done.result()['url']}\nCtrl-C ends it.", flush=True)
