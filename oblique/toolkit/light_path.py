"""The tool that draws a patch as the pictures its modules make, joined by lines."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from oblique.core.errors import ObliqueError
from oblique.toolkit.registry import tool
from oblique.toolkit.results import ImagePath, Result
from oblique.toolkit.session import open_renderer, output_folder, session
from oblique.toolkit.sheet import save_picture


@dataclass
class LightPathResult(Result):
    path: ImagePath
    t: float
    steps: list[dict[str, Any]]  # in the order of the light: name, module, output, inputs, empty_inputs, sound, moves
    module_path: ImagePath | None = None  # the still of the module asked for

    def summary(self) -> str:
        lines = [f"Wrote {self.path}"] + ([f"Wrote {self.module_path}"] if self.module_path else [])
        for step in self.steps:
            sources = ", ".join(link["source"] for link in step["inputs"])
            lines.append(f"{step['name']} ({step['module']})" + (f" <- {sources}" if sources else ""))
            for sound in step["sound"]:
                lines.append(f"    {sound['field'] or 'hears'}: {', '.join(sound['features'])}")
        return "\n".join(lines)


@tool("light_path", "Show what each module of a patch adds: its pictures, joined by lines.", cli="light-path")
def light_path(
    *,
    patch: str,
    t: float = 8.0,
    module: str | None = None,
    everything: bool = False,
    width: int = 640,
    height: int = 360,
    audio: str = "patch",
    seed: int = 0,
    set: dict[str, float] | None = None,
    params: str | None = None,
    preset: str | None = None,
    scene: str | None = None,
    warmup: float | None = None,
    out_dir: str | None = None,
) -> LightPathResult:
    """One moment of a patch as a path: light flows down from the sources to the finished picture.

    Use it to find the module that makes a picture look the way it does. Violet text names a part of
    the sound and the values it moves, such as "kicks: ages". Grey "moves" is a value that changes for
    a reason that was not seen. The bright line into a module is its main input. Linear light is shown through a
    fixed tone curve. Bloom and grade are drawn as one step, and above 24 modules so are modules of a
    kind that are made alike and feed the same step. The result lists every module, and its inputs that are empty.

    Args:
        t: The moment, in seconds.
        module: Name of a module whose still is also saved by itself, up to 640 pixels wide.
        everything: Draw every module by itself, however many there are.
        warmup: Seconds rendered before t. By default all of them, so trails and growth are as in the show.
    """
    if not t >= 0:
        raise ObliqueError("USAGE_ERROR", f"t must be >= 0, got {t}.")

    from PIL import Image

    from oblique.core.light_path import PathReader
    from oblique.core.light_path_picture import draw_path

    options: dict[str, Any] = {"set": set, "params": params, "preset": preset, "scene": scene}
    with session():
        lead = t if warmup is None else warmup
        with open_renderer(
            patch, width=width, height=height, audio=audio, seed=seed, warmup=lead, **options
        ) as renderer:
            reader = PathReader(t)
            with reader.reading():
                renderer.render_single(t)
            path = reader.path()
    if not path.steps:
        raise ObliqueError("PATCH_TICK_FAILED", "The patch drew no module.", "Return a module from tick.")
    chosen = path.step(module) if module else None
    if module and chosen is None:
        raise ObliqueError(
            "MODULE_UNKNOWN",
            f"No module named '{module}' was drawn at {t:g} s.",
            f"Drawn were: {', '.join(step.name for step in path.steps)}.",
        )
    folder = output_folder("light_path", out_dir)
    image = draw_path(path, f"{_name(patch)} at {t:g} s", everything=everything)
    steps = [
        {
            "name": step.name,
            "module": step.module,
            "output": step.output,
            "inputs": [{"source": link.source, "field": link.field} for link in step.inputs],
            "empty_inputs": step.empty_inputs,
            "sound": [{"field": sound.field, "features": sound.features} for sound in step.sound],
            "moves": step.moves,
        }
        for step in path.steps
    ]
    return LightPathResult(
        save_picture(image, folder / "path.png"),
        t,
        steps,
        save_picture(Image.fromarray(chosen.still), folder / "module.png") if chosen else None,
    )


def _name(patch: str) -> str:
    """A short name for the title: the last part of the reference that says something."""
    plain = patch.split(":")[0] if not patch.startswith("git:") else patch.split(":", 2)[-1]
    parts = [*Path(plain).with_suffix("").parts] if plain.endswith(".py") else plain.split(".")
    return parts[-2] if parts[-1] == "patch" and len(parts) > 1 else parts[-1]
