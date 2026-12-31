"""Tools for building a patch over many rounds: its takes, its journal, and options side by side.

A running show does the same over its control socket (``live_*`` in :mod:`oblique.toolkit.running`)
and writes to the same folder. See :mod:`oblique.core.sketchbook`.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from oblique.core.errors import ObliqueError
from oblique.toolkit.registry import tool
from oblique.toolkit.results import ImagePath, Result
from oblique.toolkit.session import open_renderer, output_file, save_image, session

MAX_OPTIONS = 8
AS_IT_IS = "as it is"
CELL_WIDTH = 256


@dataclass
class TakeInfo:
    number: int
    note: str
    by: str
    created: str
    values: dict[str, float]  # set over the files, by key
    picture: str | None  # a path, not sent along, as there may be many


@dataclass
class Sketchbook(Result):
    folder: str
    takes: list[TakeInfo]
    journal: list[dict[str, Any]]

    def summary(self) -> str:
        from oblique.core.sketchbook import spoken

        if not self.takes and not self.journal:
            return "Nothing is kept for this patch yet."
        lines = [f"take {take.number} ({take.by}): {take.note or 'no note'}" for take in self.takes]
        lines += [f"{entry['id']}. {entry['by']}, {entry['kind']}: {spoken(entry)}" for entry in self.journal]
        return "\n".join(lines)


@dataclass
class NoteResult(Result):
    entry: dict[str, Any]

    def summary(self) -> str:
        return f"Noted as {self.entry['id']}."


@dataclass
class TakeResult(Result):
    number: int
    note: str
    path: str
    files: list[str]
    picture: ImagePath

    def summary(self) -> str:
        return f"Kept take {self.number} with {', '.join(self.files)}"


@dataclass
class RestoreResult(Result):
    number: int
    note: str
    files: list[str]  # those that changed
    values: dict[str, float]  # that belong to the take, and are in no file
    saved: int | None  # the take that holds what was there before

    def summary(self) -> str:
        text = f"Went back to take {self.number}: {', '.join(self.files) or 'no file'} changed"
        text += f". What was there is take {self.saved}" if self.saved else ""
        if self.values:
            text += f". Its values are in no file: {', '.join(f'{k}={v:g}' for k, v in self.values.items())}"
        return text


@dataclass
class VariationsResult(Result):
    sheet_path: ImagePath
    rows: list[dict[str, Any]]  # letter, name, patch and values, from the top
    times: list[float]

    def summary(self) -> str:
        rows = ", ".join(f"{row['letter']} {row['name']}" for row in self.rows)
        return f"Wrote {self.sheet_path}\n{rows}"


@tool("sketchbook", "Show the takes and the journal of a patch: what was tried, said and chosen.", cli="sketchbook")
def sketchbook(*, patch: str, since: int = 0) -> Sketchbook:
    """Read this first when you go on with a patch, so that nobody has to say anything twice.

    The journal holds the artist's notes, the options they kept or turned down, and every take kept or
    gone back to. An entry has the time in the track, the values that were set and, for a note from a
    running show, the path of a picture of that moment. A note about one module, or a few,
    has their names in ``modules``.

    Args:
        since: Only journal entries after the one with this id.
    """
    from oblique.core import sketchbook as book

    file = book.patch_path(patch)
    takes = [
        TakeInfo(
            take.number,
            take.note,
            take.by,
            take.created,
            take.values,
            None if take.picture is None else str(take.picture.resolve()),
        )
        for take in book.list_takes(file)
    ]
    return Sketchbook(str(book.sketchbook_folder(file).resolve()), takes, book.read_journal(file, since))


@tool("note", "Write into the journal of a patch.", cli="note")
def note(*, patch: str, text: str, by: Literal["artist", "agent"] = "artist") -> NoteResult:
    """Keep what the artist said about the patch: the direction, a reference, what they like or rule out.

    Args:
        text: What was said, in the artist's own words where they are theirs.
        by: Whose words these are.
    """
    from oblique.core import sketchbook as book

    if not text.strip():
        raise ObliqueError("USAGE_ERROR", "A note needs words.")
    return NoteResult(book.write_journal(book.patch_path(patch), "note", by, text.strip()))


@tool("take_save", "Keep the patch as it is now as a take, to compare with or go back to.", cli="take")
def take_save(
    *,
    patch: str,
    note: str = "",
    t: float = 12.0,
    width: int = 960,
    height: int = 540,
    audio: str = "patch",
    set: dict[str, float] | None = None,
    warmup: float = 2.0,
) -> TakeResult:
    """Copy the patch's own files, in its folder or below, and render a picture of it.

    Use take:<number>:<patch> as a patch in compare, variations and open it later. In a running show
    live_take_save keeps the values set there too.

    Args:
        note: What this take is, in a few words.
        t: Time of the picture in seconds.
        warmup: Seconds rendered before the picture.
    """
    from oblique.core import renderer as gl
    from oblique.core import sketchbook as book
    from oblique.core.patch_loader import parse_patch_reference
    from oblique.core.reload import python_files

    file = book.patch_path(patch)
    with session(), open_renderer(patch, width=width, height=height, audio=audio, set=set, warmup=warmup) as renderer:
        pixels = renderer.render_single(t)
        used = [name for files in gl.shader_files() for name in files]
        depth = parse_patch_reference(patch).module_name.count(".")
        used += python_files([file.parents[depth], Path.cwd()], patch)
    take = book.save_take(file, book.own_files(file, used), set or {}, note, "agent")
    book.write_journal(file, "take", "agent", note, take=take.number, values=set or {})
    picture = save_image(pixels, take.path.resolve() / "picture.png")
    return TakeResult(take.number, note, str(take.path.resolve()), sorted(take.files), picture)


@tool("take_restore", "Put the files of a patch back as they were in a take.", cli="take-restore")
def take_restore(*, patch: str, number: int) -> RestoreResult:
    """Write the take's files over the patch's. What was there is kept as a take first, unless it is in one.

    A show that watches its files shows the result at once; live_take_go also brings the values back.

    Args:
        number: Which take, as sketchbook lists them.
    """
    from oblique.core import sketchbook as book

    file = book.patch_path(patch)
    take = book.find_take(file, number)
    root = file.parent
    here = {name: root / name for name in take.files if (root / name).is_file()}
    saved = None
    now = book.digest(here, {})
    known = [other for other in book.list_takes(file) if book.digest(other.files, {}) == now]
    if here and not known:
        saved = book.save_take(file, here, {}, "Kept before going to another take", "show").number
    changed = book.restore_files(file, take)
    if take.edits:
        book.write_edits(file, take.edits)
    book.write_journal(file, "restored", "agent", take.note, take=number)
    return RestoreResult(number, take.note, changed, take.values, saved)


@tool("variations", "Render several options of a patch side by side, to choose from.", cli="variations")
def variations(
    *,
    patch: str,
    options: list[str],
    start: float = 0.0,
    duration: float | None = None,
    columns: int = 5,
    width: int = 480,
    height: int = 270,
    fps: int = 30,
    audio: str = "patch",
    seed: int = 0,
    set: dict[str, float] | None = None,
    warmup: float = 2.0,
    out_dir: str | None = None,
) -> VariationsResult:
    """One image with a lettered row per option at the same moments, the patch as it is on top as A.

    Make the options differ in idea, not in degree, and say in a word what each is after.

    Args:
        options: Up to 7, each "name: key=value, key=value" with keys from list_params, or
            "name: <patch>" for another patch, git:<rev>:<patch> or take:<number>:<patch>.
        start: Time of the first frame in seconds.
        duration: Length of the span in seconds. By default the rest of the audio, at most 60, or 8 without.
        columns: Moments shown, evenly spaced over the span.
        warmup: Seconds rendered before start, so trails and analysis are settled.
    """
    if not 1 <= len(options) < MAX_OPTIONS:
        raise ObliqueError("USAGE_ERROR", f"Give 1 to {MAX_OPTIONS - 1} options, not {len(options)}.")
    if fps <= 0 or not start >= 0 or (duration is not None and not duration > 0):
        raise ObliqueError("USAGE_ERROR", "fps and duration must be above 0, and start at least 0.")

    from oblique.core import contact_sheet as sheet
    from oblique.core import sketchbook as book

    wanted = [(AS_IT_IS, patch, {}), *(parse_option(option, patch) for option in options)]
    strips, rows, run = [], [], None
    size = sheet.fit_cell(columns, len(wanted), CELL_WIDTH, width / height)
    with session():
        for letter, (name, ref, values) in zip("ABCDEFGH", wanted):
            with book.opened(ref) as (local, own):
                values = {**own, **(set or {}), **values}
                with open_renderer(
                    local, width=width, height=height, audio=audio, seed=seed, set=values, warmup=warmup
                ) as renderer:
                    if duration is None:
                        duration = sheet.default_duration(renderer, start)
                    run = sheet.sample_run(
                        renderer, start=start, duration=duration, fps=fps, count=columns, warmup=warmup
                    )
                    labels = [sheet.time_label(t) for t in run.cell_times]
                    labels[0] = f"{letter}: {name}, {labels[0]}"
                    strips.append(sheet.draw_row(run.cells, labels, size, columns))
                    if letter == "A":  # while its audio is open
                        lane = sheet.draw_lane(columns * size[0], start, start + duration, run.track, run.cell_times)
            rows.append({"letter": letter, "name": name, "patch": ref, "values": values})
    path = output_file("variations", out_dir, "variations.png")
    try:
        sheet.stack([*strips, lane]).save(path)
    except OSError as exc:
        raise ObliqueError("EXPORT_FAILED", f"Cannot write '{path}': {exc}", "Choose a writable path.") from exc
    return VariationsResult(ImagePath(path), rows, run.cell_times)


def parse_option(text: str, patch: str) -> tuple[str, str, dict[str, float]]:
    """Name, patch and values of ``name: key=value, key=value`` or ``name: <patch>``."""
    name, colon, rest = (part.strip() for part in text.partition(":"))
    if not (name and colon and rest):
        raise ObliqueError("USAGE_ERROR", f"Expected 'name: key=value, ...' or 'name: <patch>', got '{text}'.")
    if "=" not in rest:
        return name, rest, {}
    values = {}
    for part in rest.split(","):
        key, _, number = (piece.strip() for piece in part.partition("="))
        try:
            values[key] = float(number)
        except ValueError as exc:
            raise ObliqueError("USAGE_ERROR", f"'{part.strip()}' in '{name}' is not key=number.") from exc
    return name, patch, values
