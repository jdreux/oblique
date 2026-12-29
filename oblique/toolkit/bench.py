"""The tool that measures how fast a patch renders."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from oblique.core.errors import ObliqueError
from oblique.toolkit.registry import tool
from oblique.toolkit.results import Result
from oblique.toolkit.session import session


@dataclass
class BenchResult(Result):
    patches: dict[str, dict[str, Any]]  # the numbers of each patch, as in a file written by --output
    output: str | None = None  # the file written
    comparison: str | None = None  # the change of each number since the earlier result

    def summary(self) -> str:
        from oblique.core import bench as core

        parts = [core.format_result({"patches": self.patches}), self.comparison]
        parts.append(f"Wrote {self.output}" if self.output else None)
        return "\n".join(part for part in parts if part)


@tool("bench", "Measure the frame time and GL allocations of a patch.", cli="bench")
def bench(
    *,
    patch: str | None = None,
    suite: bool = False,
    frames: int = 300,
    warmup: int = 30,
    size: str = "1920x1080",
    audio: str = "test:groove",
    output: str | None = None,
    compare: str | None = None,
) -> BenchResult:
    """Render a patch off screen as fast as possible and report frame time, CPU time, GL objects
    created per frame and texture memory. Frames step 1/60 s from 10 s, and the audio is stepped with them.

    Args:
        suite: Run the reference patches and projects.umbra.patch instead of one patch. Needs a source checkout.
        frames: Frames to measure.
        warmup: Frames rendered first, unmeasured.
        size: Frame size as WIDTHxHEIGHT.
        output: Write the JSON result to this path. With suite it is bench.json when not given.
        compare: Path of an earlier result, to report the change of each number.
    """
    from pathlib import Path

    from oblique.core import bench as core
    from oblique.core.patch_loader import load_patch, unload_patch

    if (patch is None) != suite:
        raise ObliqueError(
            "USAGE_ERROR",
            "Give 'oblique bench' either a patch or --suite.",
            "Run 'oblique bench <patch>' or 'oblique bench --suite'.",
        )
    width, height = core.parse_size(size)
    old = core.load_result(compare) if compare else None
    options = {"width": width, "height": height, "frames": frames, "warmup": warmup, "audio": audio}
    with session() as current:
        if patch is None:
            measured = core.run_suite(context=current.context, **options)
        else:
            unload_patch(patch)
            measured = core.run_bench(
                lambda w, h: load_patch(patch, w, h).patch, name=patch, context=current.context, **options
            )
    target = output or (core.SUITE_OUTPUT if suite else None)
    if target:
        core.save_result(measured, target)
    return BenchResult(
        core.runs_by_patch(measured),
        str(Path(target).resolve()) if target else None,
        core.compare(old, measured) if old is not None else None,
    )
