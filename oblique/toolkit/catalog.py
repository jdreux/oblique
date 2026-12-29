"""The tool that shows what every registered module looks like."""

from __future__ import annotations

import json
import statistics
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from oblique.core.errors import ObliqueError
from oblique.toolkit.registry import tool
from oblique.toolkit.results import Result
from oblique.toolkit.session import open_renderer, output_folder, session

_RENDER = (480, 270)  # frames are rendered and timed at this size
_WIDTH = 768  # of every preview
_FPS = 10
_FRAME_TIMES = (1.0, 3.0, 5.0)  # of a module without a texture input
_PAIR_TIME = 3.0  # of the before and after pair
_UNTIMED = 3  # first frames, which include compiling
_SOURCE = "oblique.assets.catalog_source"
_AUDIO = "test:groove"
_PATCH = """\
from oblique.core.catalog import preview_patch


def oblique_patch(width, height):
    return preview_patch({name!r}, width, height)
"""


@dataclass
class CatalogResult(Result):
    out_dir: str
    index: str
    catalog: str
    modules: list[str]  # that rendered
    failed: list[dict[str, str]]  # name and error of each

    def summary(self) -> str:
        lines = [f"Wrote {self.index}", f"{len(self.modules)} modules shown, {len(self.failed)} failed"]
        return "\n".join(lines + [f"  {entry['name']}: {entry['error']}" for entry in self.failed])


@tool("catalog", "Show every module in a picture, with its values.", cli="catalog")
def catalog(*, out_dir: str = "docs/catalog") -> CatalogResult:
    """Render each registered module to <Name>.png and describe it in catalog.json and index.md.

    A module without a texture input is shown at 1, 3 and 5 seconds of test:groove. One with a
    texture input is shown before and after, on a test card with moving shapes. A module that does
    not render is listed under failed with its error.

    Args:
        out_dir: Folder for the catalogue. Files of the same names in it are replaced.
    """
    from oblique.core import catalog as build

    folder = output_folder("catalog", out_dir)
    entries: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    with session(), tempfile.TemporaryDirectory(prefix="oblique-catalog-") as scratch:
        source = _render(_SOURCE, [_PAIR_TIME])[0][0]
        for spec in build.module_specs():
            entry = _entry(spec, build.PREVIEW_VALUES.get(spec.name, {}))
            image = folder / f"{spec.name}.png"
            patch = Path(scratch) / f"show_{spec.name.lower()}.py"
            patch.write_text(_PATCH.format(name=spec.name), encoding="utf-8")
            try:
                pair = any(param.semantic == "texture" for param in spec.params)
                frames, milliseconds = _render(str(patch), [_PAIR_TIME] if pair else list(_FRAME_TIMES))
                _refuse_blank(frames)
                if pair:
                    _draw(image, [source, frames[0]], ["before", "after"])
                else:
                    _draw(image, frames, [f"{t:g} s" for t in _FRAME_TIMES])
                entries.append({**entry, "ms_per_frame": milliseconds, "preview": image.name})
            except Exception as exc:
                image.unlink(missing_ok=True)  # a picture of an earlier build would mislead
                failed.append({**entry, "error": _reason(exc, scratch)})

    _write(folder / "catalog.json", json.dumps({"modules": entries, "failed": failed}, indent=2) + "\n")
    _write(folder / "index.md", _markdown(entries, failed))
    return CatalogResult(
        str(folder),
        str(folder / "index.md"),
        str(folder / "catalog.json"),
        [entry["name"] for entry in entries],
        [{"name": entry["name"], "error": entry["error"]} for entry in failed],
    )


def _render(patch: str, times: list[float]) -> tuple[list[Any], float]:
    """The frames of *patch* at *times*, from a run that starts at 0, and the median time of a frame."""
    wanted = {round(t * _FPS) for t in times}
    frames, spent = [], []
    with open_renderer(patch, width=_RENDER[0], height=_RENDER[1], audio=_AUDIO) as renderer:
        run = renderer.iter_frames([i / _FPS for i in range(max(wanted) + 1)], _FPS)
        start = time.perf_counter()
        for index, frame in enumerate(run):  # reading the frame back waits for the GPU
            spent.append((time.perf_counter() - start) * 1000.0)
            if index in wanted:
                frames.append(frame)
            start = time.perf_counter()
    return frames, round(statistics.median(spent[_UNTIMED:]), 1)


def _refuse_blank(frames: list[Any]) -> None:
    from oblique.core.frame_analysis import analyze_frame

    if all(analyze_frame(frame)["is_blank"] for frame in frames):
        raise ObliqueError("EXPORT_FAILED", "Every frame of the preview is blank.")


def _draw(path: Path, frames: list[Any], labels: list[str]) -> None:
    from PIL import Image

    from oblique.core.contact_sheet import draw_row

    cell = _WIDTH // len(frames)
    size = (cell, cell * _RENDER[1] // _RENDER[0])
    row = draw_row(frames, labels, size, len(frames))
    try:
        # A palette keeps the committed pictures small.
        row.quantize(256, method=Image.Quantize.MEDIANCUT).save(path, optimize=True)
    except OSError as exc:
        raise ObliqueError("EXPORT_FAILED", f"Cannot write '{path}': {exc}", "Choose a writable path.") from exc


def _entry(spec: Any, preview_values: dict[str, Any]) -> dict[str, Any]:
    """What catalog.json says about a module, apart from what rendering it tells."""
    values = [
        {
            "name": param.name,
            "type": "choice" if param.enum_values else ("number" if param.min is not None else param.semantic),
            "default": param.default,
            "min": param.min,
            "max": param.max,
            "unit": param.unit,
            "choices": param.enum_values,
            "description": param.description,
        }
        for param in spec.params
        if param.name not in spec.inputs
    ]
    return {
        "name": spec.name,
        "category": spec.category,
        "tags": spec.tags,
        "description": spec.description,
        "values": values,
        "inputs": spec.inputs,
        "output": spec.output,
        "cost_hint": spec.cost_hint,
        "example": spec.example,
        "preview_values": preview_values,
    }


def _reason(exc: Exception, scratch: str) -> str:
    text = f"{exc.code}: {exc.message}" if isinstance(exc, ObliqueError) else f"{type(exc).__name__}: {exc}"
    package = str(Path(__file__).resolve().parents[2])
    return " ".join(text.replace(f"{scratch}/", "").replace(f"{package}/", "").split())[:300]


def _markdown(entries: list[dict[str, Any]], failed: list[dict[str, Any]]) -> str:
    lines = [
        "# Module catalogue",
        "",
        "Written by `oblique catalog`; do not edit. Modules with a texture input are shown before and after "
        "on a test card, the others at 1, 3 and 5 seconds of `test:groove`. Times are per frame at 480x270 on "
        "the machine that built this, so compare them with each other only.",
    ]
    for entry in sorted(entries + failed, key=lambda entry: ("experimental" in entry["tags"], entry["name"])):
        lines += ["", f"## {entry['name']}", ""]
        if "experimental" in entry["tags"]:
            lines += ["**Experimental:** does not meet the module bar, and `list-modules` hides it.", ""]
        if "error" in entry:
            lines += [f"**Does not render:** `{entry['error']}`", ""]
        else:
            lines += [f"![{entry['name']}]({entry['preview']})", ""]
        cost = f"cost {entry['cost_hint']}"
        if "ms_per_frame" in entry:
            cost += f", {entry['ms_per_frame']} ms per frame"
        lines += [entry["description"], "", f"- {entry['category']}; {cost}", f"- Tags: {', '.join(entry['tags'])}"]
        lines.append(f"- Inputs: {', '.join(entry['inputs']) or 'none'}; output {entry['output']}")
        if entry["preview_values"]:
            shown = ", ".join(f"{name}={value}" for name, value in entry["preview_values"].items())
            lines.append(f"- Shown with: {shown}")
        if entry["values"]:
            lines += ["", "| Value | Default | Range | Meaning |", "| --- | --- | --- | --- |"]
            lines += [_row(value) for value in entry["values"]]
        if entry["example"]:
            lines += ["", "```python", entry["example"].strip(), "```"]
    return "\n".join(lines) + "\n"


def _row(value: dict[str, Any]) -> str:
    if value["choices"]:
        span = ", ".join(value["choices"])
    elif value["min"] is not None:
        span = f"{value['min']:g} to {value['max']:g} {value['unit']}".strip()
    else:
        span = ""
    default = "" if value["default"] is None else value["default"]
    cells = (value["name"], default, span, value["description"])
    return "| " + " | ".join(str(cell).replace("|", "\\|") for cell in cells) + " |"


def _write(path: Path, text: str) -> None:
    try:
        path.write_text(text, encoding="utf-8")
    except OSError as exc:
        raise ObliqueError("EXPORT_FAILED", f"Cannot write '{path}': {exc}", "Choose a writable path.") from exc
