"""Hot reload: an edited patch or shader takes over in the middle of a show, or changes nothing.

:class:`Reloader` watches the files a patch is made of. When a Python file changes it builds a
:class:`Candidate` next to the running patch, tries it off screen, and swaps it in between two
frames. When a shader file changes it compiles again only the shaders that include the file.
"""

from __future__ import annotations

import importlib
import os
import sys
import threading
import time
import traceback
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, ExitStack, contextmanager, nullcontext, suppress
from dataclasses import dataclass
from importlib.util import cache_from_source
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Literal

from oblique.core import live_api, renderer
from oblique.core.edits import Edit, Outcome, refused
from oblique.core.errors import ObliqueError, as_oblique_error, format_error
from oblique.core.logger import debug, error, info
from oblique.core.param_store import active_store
from oblique.core.patch_loader import LoadedPatch, is_stdlib, load_patch, parse_patch_reference, stop_inputs
from oblique.core.paths import Stamp, file_stamp, package_root
from oblique.core.playback import play
from oblique.core.runner import FrameRunner, LiveClock
from oblique.inputs.audio.sources import AudioDeviceError
from oblique.inputs.base_input import BaseInput
from oblique.inputs.midi.core.midi_input import MidiInput
from oblique.modules.core.base_av_module import record_feeds

if TYPE_CHECKING:
    from oblique.inputs.audio.core.base_audio_input import BaseAudioInput
    from oblique.modules.core.base_av_module import BaseAVModule

_SETTLE = 0.05  # seconds without another change before a change counts: editors write in several steps


@dataclass(frozen=True)
class ReloadEvent:
    kind: Literal["reload_started", "reload_ok", "reload_failed"]
    seconds: float | None = None  # reload_ok: how long the render loop was held up
    error: ObliqueError | None = None  # reload_failed


def default_roots(loaded: LoadedPatch) -> list[Path]:
    """The folders whose Python files belong to the patch: where its imports start, and the working directory."""
    return [loaded.file.parents[loaded.module.__name__.count(".")], Path.cwd()]


class Reloader:
    """
    Keeps what *runner* shows up to date with the files of *loaded_patch*.

    Only the files' times are read on a thread, every *interval* seconds. The work is done in
    :meth:`poll`, on the render thread between two frames. The values set in the active store, the
    running inputs and the feedback trails carry over to the new patch. Until it has drawn two trial
    frames nothing changes, and if it fails the old patch goes on.

    Parameters
    ----------
    runner:
        Draws the patch.
    loaded_patch:
        The patch *runner* has, from :func:`~oblique.core.patch_loader.load_patch`.
    roots:
        Folders whose imported Python files are watched and loaded again along with the patch file.
        Installed libraries and Oblique itself never are.
    python, shaders:
        Whether to watch the Python files and the shader files.
    sound:
        Whether audio that a new patch opens is played. False for a run without a sound card, which
        also keeps its clock.
    on_event:
        Called with a :class:`ReloadEvent` when a reload starts and when it ends. They are logged too.
        ``listeners`` holds it, and takes more.
    interval:
        ``None`` starts no thread: every :meth:`poll` looks at the files itself.
    """

    def __init__(
        self,
        runner: FrameRunner,
        loaded_patch: LoadedPatch,
        roots: Iterable[Path],
        *,
        python: bool = True,
        shaders: bool = True,
        sound: bool = True,
        on_event: Callable[[ReloadEvent], None] | None = None,
        interval: float | None = 0.25,
    ) -> None:
        self.runner = runner
        self.patch = loaded_patch
        self.roots = list(roots)
        self._python = python
        self._shaders = shaders
        self._sound = sound
        self.listeners: list[Callable[[ReloadEvent], None]] = [] if on_event is None else [on_event]
        # The Python files of the patch, and all files a failed one was made from, as they were when read
        self._files: dict[str, Stamp | None] = _stamps(python_files(self.roots, loaded_patch.ref))
        self.edits: list[Edit] = []  # what is changed in the patch after its code has built it
        self.outcomes: list[Outcome] = loaded_patch.edits
        self._requested = threading.Event()
        self._changed = threading.Event()
        self._closed = threading.Event()
        self._interval = interval
        self._thread = threading.Thread(target=self._watch, name="reload-watch", daemon=True)
        if interval is not None:
            self._thread.start()

    @property
    def files(self) -> list[str]:
        """The Python files the patch is made of."""
        return list(self._files)

    def stamps(self) -> dict[str, Stamp | None]:
        """Those files as they were when read, for :meth:`has_new_code`."""
        return dict(self._files)

    def has_new_code(self, since: Mapping[str, Stamp | None]) -> bool:
        """Whether a Python file of the patch was read again, changed, after :meth:`stamps` gave *since*."""
        return _differs(since, self._files)

    def request(self) -> None:
        """Load the patch again at the next :meth:`poll`, changed or not. Any thread may call this."""
        self._requested.set()

    def poll(self) -> None:
        """Bring the patch up to date if a file has changed. Call it between two frames.

        It does not raise: whatever goes wrong is a ``reload_failed``, and the patch shown goes on.
        """
        try:
            self._poll()
        except Exception as exc:
            debug("".join(traceback.format_exception(exc)))
            self._emit(ReloadEvent("reload_failed", error=as_oblique_error(exc)))

    def _poll(self) -> None:
        requested = self._requested.is_set()
        if not requested and not self._changed.is_set() and self._interval is not None:
            return
        self._requested.clear()
        self._changed.clear()
        python = requested or (self._python and _differs(self._files, _stamps(self._files)))
        if python:
            renderer.forget_failed_shaders()  # the trial compiles them again and reports them
        if self._shaders or requested:
            self._reload_shaders()
        if python:
            self._reload_patch()

    def close(self) -> None:
        """Stop watching."""
        self._closed.set()
        if self._thread.is_alive():
            self._thread.join()

    # -- Watching, on the thread ----------------------------------------------

    def _watch(self) -> None:
        while not self._closed.wait(self._interval):
            before = self._look()
            if not self._is_stale(before):
                continue
            while not self._closed.wait(_SETTLE):
                now = self._look()
                if now == before:
                    if self._is_stale(now):
                        self._changed.set()
                    break
                before = now

    def _made_from(self) -> list[Mapping[str, Stamp | None]]:
        """What is in use, as groups of files with their stamps when they were read."""
        return [*([self._files] if self._python else []), *(renderer.shader_files() if self._shaders else [])]

    def _look(self) -> dict[str, Stamp | None]:
        return _stamps({file for files in self._made_from() for file in files})

    def _is_stale(self, now: Mapping[str, Stamp | None]) -> bool:
        return any(_differs(files, now) for files in self._made_from())

    # -- Reloading, on the render thread --------------------------------------

    def _reload_shaders(self) -> None:
        began = time.perf_counter()
        count, errors = renderer.recompile_changed_shaders()
        if not count:
            return
        self._emit(ReloadEvent("reload_started"))
        # Several shaders can fail for the same line of a file they include.
        distinct = {(failure.code, failure.file, failure.line): failure for failure in errors}
        for failure in distinct.values():
            self._emit(ReloadEvent("reload_failed", error=failure))
        if not errors:
            self._emit(ReloadEvent("reload_ok", time.perf_counter() - began))

    def _reload_patch(self) -> None:
        self._emit(ReloadEvent("reload_started"))
        began = time.perf_counter()
        try:
            self._load(self.edits)
        except _EditedMeanwhile:
            return  # it is seen as a change again
        except (Exception, SystemExit) as exc:
            if not self._load_without_edits(exc):
                self._emit(ReloadEvent("reload_failed", error=as_oblique_error(exc)))
                return
        self._emit(ReloadEvent("reload_ok", time.perf_counter() - began))

    def _load_without_edits(self, exc: BaseException) -> bool:
        """Show the code alone, if it is the edits that no longer work with it. They stay, each with the reason."""
        if not self.edits:
            return False
        try:
            self._load([])
        except (Exception, SystemExit):
            return False
        reason = f"It does not work with the code as it is now: {as_oblique_error(exc).message}"
        self.outcomes = [Outcome(edit.module, edit.to, problem=reason) for edit in self.edits]
        return True

    def edit(self, edits: Sequence[Edit], new: bool = False) -> None:
        """Show the patch with *edits* in place of the ones it has. Call it between two frames.

        With *new* the last of them is one that must work. Raises if the patch cannot be drawn so, and
        then everything is as it was.
        """
        began = time.perf_counter()
        self._load(edits, new)
        self.edits = list(edits)
        self._emit(ReloadEvent("reload_ok", time.perf_counter() - began))

    def _load(self, edits: Sequence[Edit], new: bool = False) -> None:
        candidate = Candidate(self.patch.ref, self.runner, self.roots, self.patch.inputs, self._files, edits, new)
        try:
            loaded = candidate.build(self._swap)
        except _EditedMeanwhile:
            raise
        except (Exception, SystemExit):
            if not new:
                self._files = candidate.files
            raise
        old, self.patch, self._files = self.patch, loaded, candidate.files
        self.outcomes = loaded.edits
        self._let_go(old, loaded)
        for call in candidate.held_calls:
            try:
                call()
            except Exception as exc:
                error(f"The new patch is shown, but a call it made failed: {type(exc).__name__}: {exc}")

    @contextmanager
    def _swap(self, new: LoadedPatch) -> Iterator[None]:
        """Show *new* from the next frame on. If this or the block raises, the old patch is shown as before."""
        runner, audio = self.runner, new.patch.audio_output
        if audio is not None and audio is not runner.source and not audio.is_started:
            _start(audio)  # the one that was tried may have been another
        with ExitStack() as undo:
            undo.callback(runner.put_back, runner.patch, runner.scenes.copy())
            runner.patch = new.patch
            for before, after in _match_modules(self.patch, new):
                undo.callback(before.take_over_from, after)
                after.take_over_from(before)
            yield
            undo.pop_all()

    def _let_go(self, old: LoadedPatch, new: LoadedPatch) -> None:
        """Switch the sound over, and release what only *old* used.

        At once, as reference cycles can keep its modules around for long.
        """
        renderer.target_pool().release_all_but({module.uid for module in new.modules})
        runner, audio = self.runner, new.patch.audio_output
        if audio is not runner.source and self._sound:
            try:
                play(runner, audio)
            except Exception as exc:  # it has started, so this is not the patch's fault
                error(f"The new patch is shown without its sound: {type(exc).__name__}: {exc}")
                runner.playback, runner.clock = None, LiveClock(runner.clock.fps, first=runner.last_t)
        if audio is not runner.source:
            runner.source = audio
        stop_inputs(item for item in old.inputs if item not in new.inputs)

    def _emit(self, event: ReloadEvent) -> None:
        if event.kind == "reload_started":
            info("Reloading…")
        elif event.kind == "reload_ok":
            info(f"Reloaded in {event.seconds * 1000:.0f} ms")
        else:
            error(f"Reload failed; the last good version stays. {format_error(event.error)}")
        for listener in tuple(self.listeners):
            try:
                listener(event)
            except Exception as exc:
                error(f"A listener to reloads failed: {type(exc).__name__}: {exc}")


class _EditedMeanwhile(ObliqueError):
    """A file changed while the candidate was built from it."""

    def __init__(self) -> None:
        super().__init__("EDIT_NOT_POSSIBLE", "The patch's files changed just now.", "Try it again.")


class Candidate:
    """
    The patch *ref*, built and tried next to the one that *runner* is showing.

    :meth:`build` returns it once it is shown, or raises and leaves the imported modules, the active
    store, the inputs and the pool as they were. It gets the *running* inputs it asks for again.

    ``files`` are the files it was made from, as far as it got, with their stamps from before they
    were read; *known* are those of the previous version. ``held_calls`` is what the patch asked of
    the control clients and the MIDI mapper, to be called once it is shown. *edits* are made in the
    patch; with *new*, the last of them must work.
    """

    def __init__(
        self,
        ref: str,
        runner: FrameRunner,
        roots: Sequence[Path],
        running: Sequence[BaseInput] = (),
        known: Iterable[str] = (),
        edits: Sequence[Edit] = (),
        new: bool = False,
    ) -> None:
        self.ref = ref
        self.runner = runner
        self.roots = roots
        self.running = running
        self.edits = edits
        self.new = new
        self.files: dict[str, Stamp | None] = _stamps(known)
        self.held_calls: list[Callable[[], None]] = []

    def build(self, show: Callable[[LoadedPatch], AbstractContextManager[None]]) -> LoadedPatch:
        """
        Load the patch, draw two frames of it, load it once more, and enter *show* with that.

        *show* puts it on screen, and takes that back if the last of the work, inside it, raises.

        The second copy is the one to show. Modules, operators and the patch's own code keep state in
        attributes and variables of any kind, such as clocks and counters, which only a new copy is
        sure not to have from the trial. Compiled shaders are kept, so it costs little.
        """
        store = active_store()
        imported = _forget_modules(self.roots, self.ref)
        new_inputs: list[BaseInput] = []
        started: list[BaseInput] = []
        try:
            with live_api.hold(), store.rebuild(keep=False) if store is not None else nullcontext():
                tried = load_patch(self.ref, *self.runner.size, self.running, self.edits)
                new_inputs = [item for item in tried.inputs if item not in self.running]
                if self.new and (problem := tried.edits[-1].problem) is not None:
                    raise refused(problem)
                audio = tried.patch.audio_output
                if audio is not None and audio is not self.runner.source and not audio.is_started:
                    started.append(audio)
                    _start(audio)  # if the device is gone, that must show now
                with _midi_undisturbed(tried.inputs), record_feeds() as feeds:
                    self.runner.try_out(tried.patch)
                drawn = {module.uid for _, module in feeds}
                if held := [module.name for module in tried.left_out if module.uid in drawn]:
                    raise refused(f"The patch's own code puts '{held[0]}' into the picture. Change it there.")

            self._note_files()
            self.files = {file: self.files[file] for file in python_files(self.roots, self.ref)}
            _forget_modules(self.roots, self.ref)
            with ExitStack() as shown, live_api.hold() as calls:
                with store.rebuild() if store is not None else nullcontext():
                    loaded = load_patch(self.ref, *self.runner.size, [*self.running, *new_inputs], self.edits)
                    new_inputs += [item for item in loaded.inputs if item not in [*self.running, *new_inputs]]
                    if _stamps(self.files) != self.files:
                        raise _EditedMeanwhile
                    shown.enter_context(show(loaded))
        except (Exception, SystemExit) as exc:
            try:
                self._note_files_of(exc)
            finally:
                _forget_modules(self.roots, self.ref)
                sys.modules.update(imported)
                stop_inputs([*new_inputs, *started])
            raise
        stop_inputs(item for item in new_inputs if item not in loaded.inputs)
        self.held_calls = calls
        return loaded

    def _note_files(self) -> None:
        """Add the files imported by now that were not known, as they are now."""
        self.files.update(_stamps(python_files(self.roots, self.ref) - self.files.keys()))

    def _note_files_of(self, exc: Exception) -> None:
        """Add the files whose change may put *exc* right."""
        self._note_files()
        self.files.update(renderer.failed_shader_files())
        others = set()
        if isinstance(exc, ObliqueError) and exc.file is not None:
            others.add(exc.file)  # a module with a syntax error is never imported
        if isinstance(exc.__cause__, ModuleNotFoundError) and exc.__cause__.name:
            missing = exc.__cause__.name.replace(".", "/")
            places = [Path(entry or ".") / missing for entry in sys.path]
            others.update(str(file) for place in places for file in (place.with_suffix(".py"), place / "__init__.py"))
        self.files.update(_stamps(others - self.files.keys()))


def _start(audio: BaseAudioInput) -> None:
    try:
        audio.start()
    except Exception as exc:
        raise AudioDeviceError(f"The audio of the new patch cannot start: {type(exc).__name__}: {exc}") from exc


@contextmanager
def _midi_undisturbed(inputs: Iterable[BaseInput]) -> Iterator[None]:
    """Give the MIDI messages that are read in the block back afterwards: they are for the patch that is shown."""
    with ExitStack() as stack:
        for item in inputs:
            if isinstance(item, MidiInput):
                stack.enter_context(item.undisturbed())
        yield


def _match_modules(old: LoadedPatch, new: LoadedPatch) -> list[tuple[BaseAVModule, BaseAVModule]]:
    """The modules of the two patches with the same name and class. A reload makes classes anew, so by name too."""

    def identity(module: BaseAVModule) -> tuple[str, str, str]:
        return module.name, type(module).__module__, type(module).__qualname__

    waiting: dict[tuple[str, str, str], list[BaseAVModule]] = {}
    for module in old.modules:
        waiting.setdefault(identity(module), []).append(module)
    return [(waiting[key].pop(0), module) for module in new.modules if waiting.get(key := identity(module))]


def _stamps(files: Iterable[str]) -> dict[str, Stamp | None]:
    return {file: file_stamp(file) for file in files}


def _differs(files: Mapping[str, Stamp | None], now: Mapping[str, Stamp | None]) -> bool:
    """Whether a file is not as it was. One that is missing now may just be being replaced, so it does not count."""
    return any(now.get(file) not in (None, stamp) for file, stamp in files.items())


def _author_modules(roots: Iterable[Path], ref: str) -> dict[str, ModuleType]:
    """The module of the patch *ref* and every other imported one under *roots* that is not a library's.

    That takes in modules that were imported before the patch, which looking at what an import adds
    would miss.
    """
    own = parse_patch_reference(ref).module_name
    folders = tuple({os.path.join(path(root), "") for root in roots for path in (os.path.abspath, os.path.realpath)})
    found = {}
    for name, module in list(sys.modules.items()):
        if name == own or (name != "__main__" and _is_authors(_path_of(module), folders)):
            found[name] = module
    return found


def _path_of(module: ModuleType) -> str:
    """The file of *module*, or the folder of a package without an ``__init__.py``."""
    names = getattr(module, "__dict__", {})
    try:
        return names.get("__file__") or next(iter(names.get("__path__") or ()), "")
    except KeyError:  # a folder whose parent package is no longer imported
        return ""


def _is_authors(path: str, folders: tuple[str, ...]) -> bool:
    # On strings first, as this runs for every imported module.
    if not path.startswith(folders) or path.startswith(os.path.join(package_root(), "")):
        return False
    return not {"site-packages", "dist-packages"} & set(path.split(os.sep)) and not is_stdlib(path)


def python_files(roots: Iterable[Path], ref: str) -> set[str]:
    """The Python files of the patch *ref*, once it is loaded, and of what it imports from *roots*."""
    return {path for module in _author_modules(roots, ref).values() if (path := _path_of(module)).endswith(".py")}


def _forget_modules(roots: Iterable[Path], ref: str) -> dict[str, ModuleType]:
    """Take the author's modules out of ``sys.modules``, so that the next import reads their files. Returns them."""
    modules = _author_modules(roots, ref)
    paths = {name: _path_of(module) for name, module in modules.items()}  # a folder in a package needs its parent
    for name, path in paths.items():
        del sys.modules[name]
        if path.endswith(".py"):
            # Python tells by the second and the size whether bytecode is stale, which misses quick edits.
            with suppress(OSError):
                os.unlink(cache_from_source(path))
    importlib.invalidate_caches()  # folders listed within the same second hide new files likewise
    return modules
