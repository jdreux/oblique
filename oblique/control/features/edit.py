"""Swapping and dropping modules of the running show: the ``edit.*`` methods.

The patch's files stay as they are. The changes are kept beside them, in the sketchbook, until an agent
writes them into the code or they are discarded. A show starts from the code alone.

A change is made once the show has it. If it then cannot be saved, it stays, can be undone like any other, and
``unsaved`` in the status says why, until a later save works.

One state, the changes and the values, can be saved and gone back to as often as wanted. It is kept in memory alone,
and goes with the show or once the patch's code is another.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from oblique.core import sketchbook as book
from oblique.core.edits import Edit, build_swap, refused, swaps_for, with_edit
from oblique.core.errors import ObliqueError
from oblique.core.logger import debug, warning
from oblique.core.param_store import use_store
from oblique.core.paths import Stamp
from oblique.core.reload import ReloadEvent

if TYPE_CHECKING:
    from oblique.control.show import Show
    from oblique.modules.core.base_av_module import BaseAVModule

_MOST_STEPS = 100  # that can be undone


def install(show: Show) -> None:
    _Editing(show)


@dataclass
class _Moment:
    edits: list[Edit]
    values: dict[str, float]  # that were set: those of a dropped module are gone with it
    exact: bool = False  # going back to it also takes back what was set since


class _Editing:
    def __init__(self, show: Show) -> None:
        self._show, self._server, self._reloader = show, show.server, show.reloader
        self._file = show.loaded.file.resolve()
        self._known: list[Edit] = []  # what this has made, to notice when a take or the code brings others
        self._undo: list[_Moment] = []
        self._redo: list[_Moment] = []
        self._waiting, self._handed = book.read_edits(self._file)  # from an earlier show
        self._state: _Moment | None = None  # that was saved to go back to
        self._code: Mapping[str, Stamp | None] = {}  # that it was saved with
        self._unsaved: str | None = None  # why the file does not have what the show has
        self._stale = False  # after a reload that this did not ask for
        for name in ("choices", "swap", "drop", "undo", "redo", "discard", "resume", "keep", "hand"):
            self._server.register(f"edit.{name}", getattr(self, name))
        self._server.register("edit.save_state", self.save_state)
        self._server.register("edit.reload_state", self.reload_state)
        self._reloader.listeners.append(self._on_reload)
        show.on_frame(self._follow)
        show.on_close(self._try_again)
        self._report()

    # -- What to swap for --------------------------------------------------------

    def choices(self, module: str | None = None) -> dict[str, Any]:
        """Draw what *module* could be instead, for the page to show. Without one, stop that."""
        self._show.previews = []
        if module is None:
            return {"module": None, "choices": []}
        here, audio = self._find(module), self._show.runner.source
        choices, previews = [], []
        for spec in swaps_for(here):
            try:
                with use_store(None):  # no names and no values for these
                    previews.append(build_swap(here, spec, audio))
            except Exception as exc:
                debug(f"'{spec.name}' cannot be shown in the place of '{module}': {type(exc).__name__}: {exc}")
                continue
            choices.append({"name": spec.name, "about": spec.description})
        self._show.previews = previews
        self._show.runner.redraw()
        return {"module": module, "choices": choices}

    def _find(self, name: Any) -> BaseAVModule:
        found = next((module for module in self._reloader.patch.modules if module.name == name), None)
        if found is None:
            raise refused(f"The patch has no module '{name}' to change. It may be made inside another one.")
        return found

    # -- The changes -------------------------------------------------------------

    def swap(self, module: str, to: str) -> dict[str, Any]:
        self._find(module)
        if not isinstance(to, str):
            raise ObliqueError("USAGE_ERROR", "to must be the name of a module of the library.")
        return self._change(Edit(module, to))

    def drop(self, module: str) -> dict[str, Any]:
        self._find(module)
        return self._change(Edit(module))

    def _change(self, edit: Edit) -> dict[str, Any]:
        before = self._now()
        if not before.edits and self._waiting:
            before.edits = self._waiting  # so that undo brings them back
        self._make(with_edit(self._reloader.edits, edit), new=True)
        self._undo = [*self._undo, before][-_MOST_STEPS:]
        self._redo.clear()
        return self._told()

    def undo(self) -> dict[str, Any]:
        return self._step(self._undo, self._redo, "undo")

    def redo(self) -> dict[str, Any]:
        return self._step(self._redo, self._undo, "do again")

    def _step(self, source: list[_Moment], other: list[_Moment], what: str) -> dict[str, Any]:
        if not source:
            raise refused(f"There is nothing to {what}.")
        now = self._now()
        if source[-1].exact:
            now.exact = True
            self._go_to(source[-1])
        else:
            self._make(source[-1].edits, values=source[-1].values)
        source.pop()
        other.append(now)
        return self._told()

    def discard(self) -> dict[str, Any]:
        """Show the code alone."""
        now = self._now()
        if self._reloader.edits:
            self._make([])
            self._undo.append(now)
            self._redo.clear()
        else:  # those of an earlier show, which only the file has
            book.write_edits(self._file, [])
            self._waiting, self._handed, self._unsaved = [], False, None
        return self._told()

    def resume(self) -> dict[str, Any]:
        """Make the changes that an earlier show was left with."""
        if self._waiting:
            now = self._now()
            self._make(self._waiting, handed=self._handed)
            self._undo.append(now)
        return self._told()

    def keep(self) -> dict[str, Any]:
        """Save the changes again, after that has failed."""
        if self._unsaved is not None:
            self._save(self._reloader.edits, self._handed)
            if self._unsaved is not None:
                raise ObliqueError("IO_ERROR", self._unsaved, "The show still has the changes. Check the folder.")
        return self._told()

    # -- The state to go back to --------------------------------------------------

    def save_state(self) -> dict[str, Any]:
        """Keep the changes and the values as they are now, in place of the state saved before."""
        self._state, self._code = self._now(), self._reloader.stamps()
        return self._told()

    def reload_state(self) -> dict[str, Any]:
        """Go back to the saved state, which stays saved."""
        if self._state is None:
            raise refused("No state is saved.")
        before = self._now()
        before.exact = True
        if (before.edits, before.values) != (self._state.edits, self._state.values):
            self._go_to(self._state)
            self._undo = [*self._undo, before][-_MOST_STEPS:]
            self._redo.clear()
        else:
            self._stop_ramps()
        return self._told()

    def _go_to(self, moment: _Moment) -> None:
        """Show just the edits and values of *moment*. Without other edits nothing is built, so that is at once."""
        if moment.edits != self._reloader.edits:
            self._make(moment.edits)
        self._stop_ramps()
        store = self._show.store
        with self._server.tell_all():  # the client that asked does not know the values
            for key in book.set_values(store).keys() - moment.values.keys():
                store.clear(key)
            store.make_room(moment.values)  # one that was past its range goes back there
            for key, value in moment.values.items():
                store.set(key, value)

    def _stop_ramps(self) -> None:
        for entry in self._show.store.all_entries():
            if entry.key != book.STAGE_LEVEL:
                self._server.ramps.stop(entry.key)

    def _try_again(self) -> None:
        """When the show ends: what is not saved by then is lost."""
        if self._unsaved is not None:
            try:
                book.write_edits(self._file, self._reloader.edits, self._handed)
            except ObliqueError as exc:
                warning(f"The last swaps and drops are lost. {exc.message}")

    def _make(
        self,
        edits: Sequence[Edit],
        new: bool = False,
        values: dict[str, float] | None = None,
        handed: bool = False,
    ) -> None:
        self._known = list(edits)
        try:
            self._reloader.edit(edits, new)
        except Exception:
            self._known = list(self._reloader.edits)
            raise
        store = self._show.store
        for key, value in (values or {}).items():
            if key in store and not store.entry(key).overridden:
                store.make_room({key: value})
                store.set(key, value)
        self._save(edits, handed)

    def _now(self) -> _Moment:
        return _Moment(list(self._reloader.edits), book.set_values(self._show.store))

    def _save(self, edits: Sequence[Edit], handed: bool = False) -> None:
        """Bring the file in line with *edits*, which the show has already. A failure is told, not raised."""
        self._waiting, self._handed = [], handed
        self._show.previews = []
        try:
            book.write_edits(self._file, edits, handed)
            self._unsaved = None
        except ObliqueError as exc:
            self._unsaved = exc.message
            warning(f"The swaps and drops are shown but not saved. {exc.message}")
        self._report()

    # -- Into the code -----------------------------------------------------------

    def hand(self, by: str = "artist") -> dict[str, Any]:
        """Ask the agent to write the changes into the patch: a take to compare with, and an entry in the journal."""
        made = [outcome.to_dict() for outcome in self._reloader.outcomes]
        if not made:
            raise refused("There are no changes to write into the patch.")
        self._server.call("take.save", note="With the changes that are to be written into the code", by=by)
        take = self._server.status["take"]["number"]
        entry = book.write_journal(self._file, "edits", by, "Write these changes into the patch", take=take, edits=made)
        self._server.publish("journal", entry)
        self._save(self._reloader.edits, handed=True)
        return {"take": take, "entry": entry["id"]}

    def _on_reload(self, event: ReloadEvent) -> None:
        if event.kind == "reload_ok":
            self._stale = True
            if self._state is not None and self._reloader.has_new_code(self._code):
                self._state = None  # it would not look as it did

    def _follow(self, dt: float) -> None:
        """Before a frame, after a reload: let go of what the code has by now."""
        if not self._stale:
            return
        self._stale = False
        self._show.previews = []  # they were fed by the patch before
        reloader = self._reloader
        if reloader.edits != self._known:  # a take brought its own
            self._undo.clear()
            self._redo.clear()
        written = {
            outcome.module
            for outcome in reloader.outcomes
            if outcome.done or (self._handed and outcome.to is None and outcome.missing)
        }
        left = [edit for edit in reloader.edits if edit.module not in written]
        if written:
            reloader.edits = left
            reloader.outcomes = [outcome for outcome in reloader.outcomes if outcome.module not in written]
            self._undo.clear()  # the code is another now
            self._redo.clear()
        if left != self._known:
            self._known = left
            self._save(left, self._handed and bool(left))
        self._report()

    def _told(self) -> dict[str, Any]:
        self._report()
        return self._server.status["edits"]

    def _report(self) -> None:
        outcomes = self._reloader.outcomes
        self._server.set_status(
            "edits",
            {
                "changes": [outcome.to_dict() for outcome in outcomes],
                "undo": len(self._undo),
                "redo": len(self._redo),
                "waiting": len(self._waiting),
                "handed": self._handed,
                "unsaved": self._unsaved,
                "state": self._state is not None,
            },
        )
