"""The tool that lists the values of a patch that can be set from outside it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from oblique.toolkit.listing import table
from oblique.toolkit.registry import tool
from oblique.toolkit.results import Result

if TYPE_CHECKING:
    from oblique.core.param_store import ParamEntry


@dataclass
class ParamInfo:
    """One value. ``key`` is what ``--set`` takes."""

    key: str
    module: str
    field: str
    kind: str  # float, int or bool
    value: float
    default: float
    min: float
    max: float
    unit: str
    doc: str
    bound: bool  # computed by the patch for every frame: the value multiplies it, and 1 leaves it alone

    @classmethod
    def of(cls, entry: ParamEntry) -> ParamInfo:
        return cls(
            entry.key,
            entry.module or entry.group,
            entry.name,
            entry.kind,
            entry.value,
            entry.default,
            entry.min,
            entry.max,
            entry.unit,
            entry.doc,
            entry.bound,
        )


@dataclass
class ParamList(Result):
    params: list[ParamInfo]

    def summary(self) -> str:
        if not self.params:
            return "This patch has no values to set."
        rows = [
            (
                info.key,
                f"{info.value:g}",
                f"{info.min:g} to {info.max:g}" + (f" {info.unit}" if info.unit else ""),
                "scales" if info.bound else info.kind,
                info.doc,
            )
            for info in self.params
        ]
        return table(("Key", "Value", "Range", "Kind", "Description"), rows, right=(1,))


@tool("list_params", "List the values of a patch that --set can change, with their ranges.", cli="params")
def list_params(*, patch: str) -> ParamList:
    """Build a patch and list the numeric values of its modules and its own sliders. Nothing is rendered.

    A value the patch computes for every frame, for example from the music, has bound true: setting it
    multiplies what the patch computes.
    """
    from oblique.core.param_store import ParamStore
    from oblique.core.patch_loader import load_patch, unload_patch
    from oblique.inputs.audio.sources import override

    store = ParamStore()
    unload_patch(patch)
    # Silence instead of the patch's audio, so that no sound card or track is needed.
    with store.rebuild(), override("test:silence"):
        load_patch(patch, 480, 270)
    return ParamList([ParamInfo.of(entry) for entry in store.all_entries()])
