"""Building a patch together with an agent while it runs: notes, takes and options.

The artist marks a moment and says something about it (``note.*``), keeps and revisits versions
(``take.*``), and flips through what the agent offers (``options.*``). All of it goes into the patch's
journal (:mod:`oblique.core.sketchbook`), which the agent reads, and is published as ``journal``.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable, Mapping
from concurrent.futures import Future
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from oblique.control.server import write_png
from oblique.core import renderer
from oblique.core import sketchbook as book
from oblique.core.edits import Edit
from oblique.core.errors import ObliqueError
from oblique.core.reload import ReloadEvent

if TYPE_CHECKING:
    from oblique.control.show import Show

PICTURE_WIDTH = 960
MAX_OPTIONS = 9


@dataclass
class Moment:
    """What was on screen."""

    t: float
    values: dict[str, float]
    pixels: tuple[bytes, tuple[int, int], str]


@dataclass
class Offer:
    """What the agent put up for the artist to choose from."""

    question: str
    options: list[dict[str, Any]]  # name and values
    before: dict[str, float | None]  # of every key an option sets; None for the patch's own
    showing: int | None = None  # None: as it was


class Studio:
    """The state behind the methods, which are named after them: ``take.go`` is :meth:`take_go`."""

    def __init__(self, show: Show) -> None:
        self.show = show
        self.server = show.server
        self.store = show.store
        self.runner = show.runner
        self.file = show.loaded.file.resolve()
        self.marks: tuple[int, Moment] | None = None  # the last one
        self.mark_count = 0
        self.offer: Offer | None = None
        self.take: int | None = None  # the take on screen, or the one it was changed from
        self.changed = True  # since that take
        self.reloaded: str | None = None  # how a reload since the last frame ended
        self.pending: dict[str, float] | None = None  # values to set once a take's files are loaded
        self.store.watch(self._on_value)
        if show.reloader is not None:
            show.reloader.listeners.append(self._on_reload)
        self._find_out_which_take()
        self.report()

    # -- What clients see -----------------------------------------------------

    def report(self) -> None:
        self.server.set_status("take", {"number": self.take, "changed": self.changed})
        offer = self.offer
        self.server.set_status(
            "options",
            None
            if offer is None
            else {
                "question": offer.question,
                "names": [option["name"] for option in offer.options],
                "showing": None if offer.showing is None else offer.options[offer.showing]["name"],
            },
        )

    def _write(self, kind: str, by: str, text: str, moment: Moment | None = None, **more: Any) -> dict[str, Any]:
        """A journal entry about *moment*, now by default."""
        moment = moment or Moment(self._t(), book.set_values(self.store), ())
        return book.write_journal(self.file, kind, by, text, t=round(moment.t, 3), values=moment.values, **more)

    def _tell(self, kind: str, by: str, text: str, **more: Any) -> None:
        self.server.publish("journal", self._write(kind, by, text, **more))

    # -- Notes ----------------------------------------------------------------

    def note_mark(self) -> dict[str, Any]:
        self.mark_count += 1
        self.marks = (self.mark_count, self._moment())
        return {"mark": self.mark_count, "t": self.marks[1].t}

    def note_add(
        self, text: str, mark: int | None = None, by: str = "artist", modules: list[str] | None = None
    ) -> Future:
        text = _text("text", text)
        if not text:
            raise ObliqueError("USAGE_ERROR", "A note needs words.")
        if modules is not None and not (isinstance(modules, list) and all(isinstance(name, str) for name in modules)):
            raise ObliqueError("USAGE_ERROR", "modules is a list of the names of modules.")
        moment = self.marks[1] if self.marks is not None and self.marks[0] == mark else self._moment()
        by, take = _text("by", by), self.take
        # The picture first, so that whoever hears of the note finds it.
        drawn = book.picture_path(self.file, 0).with_name(f".{secrets.token_hex(4)}.png")

        def write() -> dict[str, Any]:
            entry = self._write("note", by, text, moment, take=take, modules=modules or None)
            path = drawn.replace(book.picture_path(self.file, entry["id"]))
            self.server.publish("journal", entry)
            return {**entry, "picture": str(path)}

        return self._draw(moment, drawn, write)

    def journal_list(self, since: int = 0) -> list[dict[str, Any]]:
        if not isinstance(since, int):
            raise ObliqueError("USAGE_ERROR", f"since must be the id of an entry, got {since!r}.")
        return book.read_journal(self.file, since)

    # -- Takes ----------------------------------------------------------------

    def take_list(self) -> list[dict[str, Any]]:
        return [
            {
                "number": take.number,
                "note": take.note,
                "by": take.by,
                "created": take.created,
                "values": take.values,
                "picture": take.picture,
                "current": take.number == self.take and not self.changed,
            }
            for take in book.list_takes(self.file)
        ]

    def take_save(self, note: str = "", by: str = "artist") -> Future:
        take = self._keep(_text("note", note), _text("by", by))
        self.report()
        return self._draw(self._moment(), take.path / "picture.png", lambda: self._told(take))

    def take_go(self, number: int | None = None, step: int | None = None, by: str = "artist") -> dict[str, Any]:
        """Files first, then the reload, then the values: nothing is drawn in between."""
        if (number is None) == (step is None) or not isinstance(number if step is None else step, int):
            raise ObliqueError("USAGE_ERROR", "Give either the number of a take or a step, such as -1.")
        takes = book.list_takes(self.file)
        by = _text("by", by)
        saved = None
        unsaved = self._is_unsaved(takes)
        if step is None:
            wanted = book.find_take(self.file, number)
        else:
            numbers = [take.number for take in takes]
            here = len(numbers) if unsaved else numbers.index(self.take)
            if not 0 <= here + step < len(numbers):
                raise ObliqueError("TAKE_NOT_FOUND", f"There is no {'earlier' if step < 0 else 'later'} take.")
            wanted = takes[here + step]
        if unsaved:
            picture = self._moment()
            kept = self._keep("Kept before going to another take", "show")
            self._draw(picture, kept.path / "picture.png", dict)
            saved = kept.number
        changed = book.restore_files(self.file, wanted)
        self.offer = None
        with self.server.tell_all():
            for key in book.set_values(self.store):
                self.store.clear(key)
            reloader = self.show.reloader
            if reloader is not None and (changed or reloader.edits != wanted.edits):
                self.pending = wanted.values
                reloader.edits = list(wanted.edits)
                reloader.request()
            else:
                self._set(wanted.values)
        self.take, self.changed = wanted.number, False
        self._tell("restored", by, wanted.note, take=wanted.number)
        self.report()
        return {"number": wanted.number, "note": wanted.note, "saved": saved, "files": changed}

    def _keep(self, note: str, by: str) -> book.Take:
        take = book.save_take(self.file, self._files(), book.set_values(self.store), note, by, self._edits())
        self.take, self.changed = take.number, False
        self._tell("take", by, note, take=take.number)
        return take

    @staticmethod
    def _told(take: book.Take) -> dict[str, Any]:
        return {"number": take.number, "note": take.note, "path": take.path, "picture": take.picture}

    def _files(self) -> dict[str, Any]:
        used = [file for files in renderer.shader_files() for file in files]
        reloader = self.show.reloader
        return book.own_files(self.file, [*used, *(reloader.files if reloader is not None else ())])

    def _edits(self) -> list[Edit]:
        """The modules that were swapped or dropped, and are not in the files."""
        return list(self.show.reloader.edits) if self.show.reloader is not None else []

    def _is_unsaved(self, takes: list[book.Take]) -> bool:
        """Whether what is on screen is in no take. Finds out which one it is, if any."""
        now = book.digest(self._files(), book.set_values(self.store), self._edits())
        same = [take.number for take in takes if take.digest == now]
        if same and self.take not in same:
            self.take = same[-1]
        self.changed = not same
        return not same

    def _find_out_which_take(self) -> None:
        takes = book.list_takes(self.file)
        if self._is_unsaved(takes):
            self.take = None

    def _set(self, values: Mapping[str, float]) -> None:
        for key, value in values.items():
            self.store.set(key, value)  # one the patch lacks is ignored

    def _on_reload(self, event: ReloadEvent) -> None:
        if event.kind != "reload_started":
            self.reloaded = event.kind

    def after_reload(self, dt: float) -> None:
        """Before a frame. Shaders and the patch are loaded one after the other, and by now both are."""
        if self.reloaded is None:
            return
        outcome, self.reloaded = self.reloaded, None
        pending, self.pending = self.pending, None
        if pending is not None and outcome == "reload_ok":
            with self.server.tell_all():
                self._set(pending)
        self.changed = pending is None
        self.report()

    def _on_value(self, key: str, value: float) -> None:
        if not self.changed and key != "master.level":
            self.changed = True
            self.report()

    # -- Options --------------------------------------------------------------

    def options_offer(self, options: list[dict[str, Any]], question: str = "") -> dict[str, Any]:
        question = _text("question", question)
        if not isinstance(options, list) or not 1 <= len(options) <= MAX_OPTIONS:
            raise ObliqueError("USAGE_ERROR", f"options must be a list of 1 to {MAX_OPTIONS}.")
        read = []
        for option in options:
            if not isinstance(option, dict) or not isinstance(option.get("values"), dict) or not option["values"]:
                raise ObliqueError("USAGE_ERROR", 'An option is {"name": "...", "values": {"key": number}}.')
            name = _text("name", option.get("name"))
            values = option["values"]
            if not name or any(name == other["name"] for other in read):
                raise ObliqueError("USAGE_ERROR", "Every option needs a name of its own.")
            if not all(isinstance(value, (int, float)) for value in values.values()):
                raise ObliqueError("USAGE_ERROR", f"The values of '{name}' must be numbers.")
            self.store.check(values)
            read.append({"name": name, "values": {key: float(value) for key, value in values.items()}})
        self._as_it_was()
        entries = {key: self.store.entry(key) for option in read for key in option["values"]}
        before = {key: entry.value if entry.overridden else None for key, entry in entries.items()}
        self.offer = Offer(question, read, before)
        self.report()
        return {"names": [option["name"] for option in read]}

    def options_show(self, name: str | None = None, step: int | None = None) -> dict[str, Any]:
        """The one called *name*, or *step* further on, round by way of how it was. Neither: how it was."""
        offer = self._offered()
        names = [option["name"] for option in offer.options]
        if step is not None:
            if name is not None or not isinstance(step, int):
                raise ObliqueError("USAGE_ERROR", "Give either a name or a step, such as 1.")
            place = (0 if offer.showing is None else offer.showing + 1) + step
            place %= len(names) + 1
            index = place - 1 if place else None
        elif name is None:
            index = None
        elif name in names:
            index = names.index(name)
        else:
            raise ObliqueError("USAGE_ERROR", f"No option is called '{name}'.", f"There are {', '.join(names)}.")
        self._as_it_was()
        if index is not None:
            with self.server.tell_all():
                self._set(offer.options[index]["values"])
        offer.showing = index
        self.report()
        return {"showing": None if index is None else names[index]}

    def options_keep(self, name: str | None = None, by: str = "artist") -> dict[str, Any]:
        offer = self._offered()
        if name is not None and (offer.showing is None or offer.options[offer.showing]["name"] != name):
            self.options_show(name)
        if offer.showing is None:
            raise ObliqueError("USAGE_ERROR", "None of the options is on screen.", "Show one, or drop them all.")
        option = offer.options[offer.showing]
        # As they are now: the artist may have moved a slider on it.
        values = {key: self.store.get(key) for key in option["values"] if key in self.store}
        self.offer = None
        self._tell("kept", _text("by", by), option["name"], question=offer.question, chosen=values)
        self.report()
        return {"kept": option["name"], "values": values}

    def options_drop(self, by: str = "artist") -> dict[str, Any]:
        offer = self._offered()
        self._as_it_was()
        self.offer = None
        self._is_unsaved(book.list_takes(self.file))
        names = [option["name"] for option in offer.options]
        self._tell("dropped", _text("by", by), "None of these", question=offer.question, options=names)
        self.report()
        return {"dropped": names}

    def _offered(self) -> Offer:
        if self.offer is None:
            raise ObliqueError("OPTIONS_NOT_FOUND", "No options are on offer.", "options.offer puts some up.")
        return self.offer

    def _as_it_was(self) -> None:
        if self.offer is None or self.offer.showing is None:
            return
        with self.server.tell_all():
            for key, value in self.offer.before.items():
                if key not in self.store:
                    continue  # gone since a reload
                if value is None:
                    self.store.clear(key)
                else:
                    self.store.set(key, value)
        self.offer.showing = None

    # -- Pictures -------------------------------------------------------------

    def _t(self) -> float:
        return self.runner.last.frame.t if self.runner.last is not None else 0.0

    def _moment(self) -> Moment:
        picture = self.runner.present
        return Moment(self._t(), book.set_values(self.store), (picture.read(), picture.size, picture.dtype))

    def _draw(self, moment: Moment, path: Any, answer: Callable[[], Any]) -> Future:
        def work() -> Any:
            path.parent.mkdir(parents=True, exist_ok=True)
            write_png(*moment.pixels, path, PICTURE_WIDTH)
            return answer()

        return self.server.defer(work)


def _text(name: str, value: Any) -> str:
    if not isinstance(value, str) or len(value) > 4000:
        raise ObliqueError("USAGE_ERROR", f"{name} must be a text of at most 4000 characters.")
    return value.strip()


def install(show: Show) -> None:
    studio = Studio(show)
    for method in (
        studio.note_mark,
        studio.note_add,
        studio.journal_list,
        studio.take_list,
        studio.take_save,
        studio.take_go,
        studio.options_offer,
        studio.options_show,
        studio.options_keep,
        studio.options_drop,
    ):
        show.server.register(method.__name__.replace("_", ".", 1), method)
    show.on_frame(studio.after_reload)
