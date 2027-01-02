from collections.abc import Mapping
from pathlib import Path
from typing import Callable, Optional

from oblique.core.scenes import Scene, pattern_name
from oblique.inputs.audio.core.base_audio_input import BaseAudioInput
from oblique.modules.core.base_av_module import BaseAVModule


class ObliquePatch:
    """
    Main user-facing builder for AV chains in Oblique.
    Manages modules, connections, and output selection.
    """

    def __init__(
        self,
        tick_callback: Optional[Callable[[float], BaseAVModule]] = None,
        audio_output: Optional[BaseAudioInput] = None,
        *,
        scenes: Optional[Mapping[str, "Scene | BaseAVModule"]] = None,
        initial: Optional[str] = None,
    ) -> None:
        """
        Initialize a patch.

        Give either *tick_callback*, which returns the module to draw at a time, or *scenes*: the
        looks of the patch by name, each a module or a :class:`~oblique.core.scenes.Scene`.
        *initial* is the scene shown first, by default the first one.
        """
        if (tick_callback is None) == (scenes is None):
            raise ValueError("A patch needs either tick_callback or scenes.")
        self.audio_output: Optional[BaseAudioInput] = audio_output
        self.tick_callback: Optional[Callable[[float], BaseAVModule]] = tick_callback
        self.scenes: Optional[dict[str, Scene]] = None
        if scenes is not None:
            if not scenes:
                raise ValueError("scenes must hold at least one scene.")
            self.scenes = {name: item if isinstance(item, Scene) else Scene(item) for name, item in scenes.items()}
            initial = next(iter(self.scenes)) if initial is None else initial
            programs = [program for scene in self.scenes.values() for program in set(scene.programs)]
            if twice := sorted({pattern_name(p) for p in programs if programs.count(p) > 1}):
                raise ValueError(f"Two scenes ask for the same pattern: {', '.join(twice)}.")
        if initial is not None and initial not in (self.scenes or {}):
            raise ValueError(f"initial names no scene: {initial!r}.")
        self.initial: Optional[str] = initial
        # Filled in by the patch loader: the patch's file and every module it built
        self.file: Optional[Path] = None
        self.modules: list[BaseAVModule] = []

    def tick(self, t: float) -> BaseAVModule:
        """
        The module to draw at *t*: what the tick callback returns, or the initial scene's.

        A frame loop draws a patch with scenes by its own record of the scene shown.
        """
        if self.scenes is not None:
            return self.scenes[self.initial].module
        return self.tick_callback(t)
