"""Foundations for Oblique's shader‑driven AV modules.

Modules follow a Shadertoy‑like model: a fixed vertex shader draws a fullscreen
quad while fragment shaders implement the visuals.  The framework provides
helpers for optional ping‑pong buffering and additional off‑screen passes,
allowing complex compositions while keeping Python orchestration minimal.  The
code is optimised for Apple Silicon and GLSL 330.
"""

import dataclasses
import itertools
import weakref
from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import (
    Any,
    Callable,
    Generic,
    Protocol,
    TypedDict,
    TypeVar,
    Union,
    cast,
    get_type_hints,
    overload,
)

import moderngl

from oblique.core import building, profiler
from oblique.core.errors import ObliqueError
from oblique.core.frame import frame_serial
from oblique.core.param_store import ParamEntry, active_store, module_name
from oblique.core.params import STRUCTURAL_FIELDS, wrong_kinds
from oblique.core.renderer import PassUniforms, render_to_texture, target_pool
from oblique.core.targets import DEFAULT_FORMAT, released_owners
from oblique.processing.base_processing_operator import BaseProcessingOperator

# Dynamic parameter types - can be static values or computed at runtime
ParamInt = Union[int, Callable[[], int], BaseProcessingOperator[int]]
ParamFloat = Union[float, Callable[[], float], BaseProcessingOperator[float]]
ParamBool = Union[bool, Callable[[], bool], BaseProcessingOperator[bool]]
ParamStr = Union[str, Callable[[], str], BaseProcessingOperator[str]]

# List versions for array parameters
ParamIntList = Union[list[int], Callable[[], list[int]], BaseProcessingOperator[list[int]]]
ParamFloatList = Union[list[float], Callable[[], list[float]], BaseProcessingOperator[list[float]]]
ParamBoolList = Union[list[bool], Callable[[], list[bool]], BaseProcessingOperator[list[bool]]]
ParamStrList = Union[list[str], Callable[[], list[str]], BaseProcessingOperator[list[str]]]

# Texture params
ParamTexture = Union[moderngl.Texture, Callable[[], moderngl.Texture], "BaseAVModule"]
ParamTextureList = Union[
    list[moderngl.Texture],
    Callable[[], list[moderngl.Texture]],
    list["BaseAVModule"],
]


_uids = itertools.count(1)

_rendering: list["BaseAVModule"] = []  # modules in render_texture, outermost first
_feed_logs: list[list[tuple["BaseAVModule | None", "BaseAVModule"]]] = []  # open record_feeds() lists


@contextmanager
def record_feeds() -> Iterator[list[tuple["BaseAVModule | None", "BaseAVModule"]]]:
    """List what is rendered for what inside the block: (module that asked, or None, and module)."""
    feeds: list[tuple[BaseAVModule | None, BaseAVModule]] = []
    _feed_logs.append(feeds)
    try:
        yield feeds
    finally:
        _feed_logs.pop()


class Watcher(Protocol):
    """Told what modules do while they draw. See :func:`watched_by`."""

    def begin(self, module: "BaseAVModule") -> None: ...

    def end(self, module: "BaseAVModule", texture: moderngl.Texture | None) -> None:
        """*module* has drawn *texture*, which is valid until this returns, or has failed."""

    def resolve(self, module: "BaseAVModule", param: Any, value: Callable[[], Any]) -> Any:
        """Return ``value()``, which works *param* of *module* out."""


_watcher: Watcher | None = None


@contextmanager
def watched_by(watcher: Watcher) -> Iterator[None]:
    """Tell *watcher* what the modules drawn inside the block do."""
    global _watcher
    before, _watcher = _watcher, watcher
    try:
        yield
    finally:
        _watcher = before


@dataclass
class _History:
    """What a module remembers about one ping-pong pass at one size."""

    last_used: int = 0  # frame index
    filters: dict[int, int] = field(default_factory=dict)  # parity → filter of the target last drawn


# --- Base params dataclass ---
@dataclass
class BaseAVParams:
    width: ParamInt
    height: ParamInt
    # Names the module in the keys of its values, such as "grade" in grade.exposure
    name: str | None = field(default=None, kw_only=True)


# --- Unified texture pass dataclass ---
@dataclass
class TexturePass:
    """A Shadertoy‑style pass for on‑screen or off‑screen rendering.

    Each pass runs a fragment shader and outputs a texture; it never draws to
    the screen directly.  Optional ping‑pong feedback lets a pass read its
    previous result, and passes can be chained to form more complex
    compositions or used as intermediate buffers.

    Attributes
    ----------
    name:
        Names the pass in the profile and keys its ping-pong history. If omitted, it is the uniform
        the pass is bound to, after the names of the passes around it (``u_outer/u_inner``). Passes of
        one module that would share a name get ``_2``, ``_3``, in the order they are drawn.
    frag_shader_path:
        Path to the fragment shader for this pass.
    uniforms:
        Mapping ``uniform_name → source`` where source can be:
            • A ``TexturePass`` instance – its rendered texture will be injected.
            • A ``BaseAVModule`` instance – its rendered texture will be injected.
            • A ``moderngl.Texture`` instance.
            • Any primitive value (int, float, bool, str, tuple, list, etc.)
        Keys are passed through verbatim at runtime. Use explicit ``u_`` prefixes.
    width / height:
        Optional fixed resolution for this pass. If omitted, the caller's resolution is used.
    ping_pong:
        Enable double‑buffered rendering. When true, the pass alternates cached targets per frame.
    previous_uniform_name:
        If ping‑pong is enabled and a previous texture exists, it will be injected under this
        uniform name (default: ``u_previous``).
    filter:
        Optional texture filtering override for this pass's render target and
        nested pass traversal. When ``None``, the caller-provided default filter
        is used.
    inherit_parent_uniforms:
        Controls whether this pass receives uniforms inherited from its parent pass/module.
        When ``False``, only this pass's explicit ``uniforms`` values and ``u_resolution``
        are provided.
    format:
        Texture format of this pass's targets: ``rgba8``, ``rgba16f`` or ``rgba32f``. When
        ``None``, the module's ``texture_format`` is used.
    instances:
        Draw this many quads instead of one that fills the frame. The vertex shader that places them
        by ``gl_InstanceID`` is the ``.vert`` file of the same name beside the fragment shader. Their
        light adds up, or with ``brightest`` a pixel shows the strongest.
    """

    frag_shader_path: str
    uniforms: dict[
        str,
        Union["TexturePass", "BaseAVModule", moderngl.Texture, int, float, bool, str, tuple, list],
    ] = field(default_factory=dict)
    width: int | None = None
    height: int | None = None
    ping_pong: bool = False
    name: str | None = None
    previous_uniform_name: str = "u_previous"
    filter: int | None = None
    inherit_parent_uniforms: bool = True
    format: str | None = None
    instances: int | None = None
    brightest: bool = False


class Uniforms(TypedDict, total=True):
    # Extend this in each module for specific uniforms
    u_resolution: tuple[int, int]


P = TypeVar("P", bound="BaseAVParams")
U = TypeVar("U", bound="Uniforms")


class BaseAVModule(ABC, Generic[P, U]):
    """Abstract base for all shader‑driven AV modules.

    Subclasses provide a GLSL fragment shader and implement :meth:`prepare_uniforms`
    to supply typed uniforms.  At render time the framework pairs that fragment
    shader with the stock fullscreen vertex shader, optionally managing
    ping‑pong or additional off‑screen passes defined via :class:`TexturePass`.

    Required attributes and methods
    --------------------------------
    - ``metadata`` – ``dict`` with keys ``name``, ``description``, ``parameters``
    - ``frag_shader_path`` – path to the fragment shader
    - ``__init__(params: BaseAVParams)`` – initialise with module‑specific parameters
    - ``prepare_uniforms(t: float) -> RenderData`` – return fragment shader path and uniforms

    Optional methods
    ----------------
    - ``render_texture(ctx, width, height, t)`` – override to customise rendering
      beyond the default :func:`oblique.core.renderer.render_to_texture`
    - ``texture_format`` – ``rgba8``, ``rgba16f`` (default) or ``rgba32f``, for all of the
      module's passes that set no ``format`` of their own
    """

    metadata: dict[str, Any] = {
        "name": "BaseAVModule",
        "description": (
            "Abstract base class for AV modules. Subclasses must define metadata, update, and render methods."
        ),
        "parameters": {},
    }
    frag_shader_path: str  # Must be set by subclass
    ping_pong: bool = False
    previous_uniform_name: str = "u_previous_frame"
    texture_format: str = DEFAULT_FORMAT
    expects_linear: bool = False  # its input must be linear light, not a finished picture
    # It only moves, filters or combines its inputs, without clamp or gamma, so its picture is
    # whatever theirs is: oblique check looks at them instead of at its output tag.
    passes_light: bool = False
    optional_uniforms: frozenset[str] = frozenset()  # offered to the shader, which may ignore them

    def __init__(self, params: P):
        """
        Initialize the module with parameters.

        Args:
            params (BaseAVParams): Initial parameters for the module.
        """
        if not hasattr(self, "frag_shader_path") or not isinstance(self.frag_shader_path, str):
            raise TypeError(f"{self.__class__.__name__} must define a class attribute 'frag_shader_path' (str)!")
        self.params = params
        if frame_serial() is None:  # while the patch is built, so that a mistake in any scene shows at once
            self._refuse_wrong_kinds()

        # First part of the keys of this module's values. The store adds _2 to a name already taken.
        self.name: str = _checked_name(getattr(params, "name", None)) or module_name(type(self))
        # What the store holds for each numeric field: one entry, or two for a two-number field
        self.param_entries: dict[str, tuple[ParamEntry, ...]] | None = None
        store = active_store()
        if store is not None and frame_serial() is None:  # one built in every frame would never stop adding keys
            store.add_module(self)

        # Names this module's persistent targets in the pool. Unlike id(), it is never reused.
        self.uid: int = next(_uids)
        weakref.finalize(self, released_owners.append, self.uid)

        self.made_at: list[tuple[str, int]] = []  # the patch's lines that build it, innermost first, if it was loaded
        building.note_module(self)

        # Sane defaults for development: a single main pass with the module's shader
        self.texture_pass: TexturePass = TexturePass(
            frag_shader_path=self.frag_shader_path,
            uniforms={},
            ping_pong=self.ping_pong,
            previous_uniform_name=self.previous_uniform_name,
            name="main",
        )

        # Counts the frames this module has rendered. It stays put while one frame renders the
        # module at several sizes, and after a failed render.
        self._frame_index: int = 0
        self._has_rendered = False  # at the current _frame_index
        self._rendered_serial: int | None = None  # frame of the last finished render

        # Ping-pong history by (pass tag, width, height). The textures themselves are in the target pool.
        self._history: dict[tuple[str, int, int], _History] = {}

        # Textures already rendered in the frame _memo_serial, by (width, height, filter)
        self._memo: dict[tuple[int, int, int], moderngl.Texture] = {}
        self._memo_serial: int | None = None

        # For phase(): by field, the speed, the time and what to add to their product
        self._phases: dict[str, tuple[float, float, float]] = {}

    @abstractmethod
    def prepare_uniforms(self, t: float) -> U:
        """
        Prepare the uniform data and shader information needed for rendering.

        This method is called by render_texture() to compute the current state
        of uniforms (shader parameters) and return the shader path. The returned
        data is used by the renderer to draw the module.

        Args:
            t (float): Current time in seconds, used for animation and time-based effects.

        Returns:
            RenderData: Dictionary containing:
                - 'frag_shader_path': str - Path to the fragment shader file
                - 'uniforms': Uniforms - TypedDict of uniform values to pass to the shader

        Note:
            This method should be stateless and deterministic for the same input time.
            All time-varying effects should be computed here based on the time parameter.
        """

    def render_texture(
        self,
        ctx: moderngl.Context,
        width: int,
        height: int,
        t: float,
        filter=moderngl.NEAREST,
    ) -> moderngl.Texture:
        """
        Render this module and return a texture, which is valid until the frame ends.

        Within one frame, a repeated request for the same size and filter returns the same
        texture without rendering. Outside a frame every call renders.

        The rendering pipeline traverses any TexturePass instances
        returned by ``prepare_uniforms`` (or attached to the module as nested
        dependencies) to build a dependency graph on-the-fly.
        Each pass can inherit the non-pass uniforms defined for the parent
        module/pass (default) and can in turn declare additional texture inputs
        via its own ``uniforms`` mapping.

        The traversal guarantees that:
        1. Each TexturePass is rendered exactly once per frame.
        2. Dependencies are rendered first (depth-first).
        3. The resulting textures are substituted back into the final uniforms
           before the main shader is rendered.
        4. When ping_pong is enabled, two cached targets are alternated and the
           previous texture is injected under ``previous_uniform_name`` if available.
        """
        for feeds in _feed_logs:
            feeds.append((_rendering[-1] if _rendering else None, self))
        serial = frame_serial()
        if serial is None:
            return self._render_tracked(ctx, width, height, t, filter)

        if serial != self._memo_serial:
            self._memo = {}
            self._memo_serial = serial
        key = (width, height, filter)
        texture = self._memo.get(key)
        if texture is None:
            texture = self._memo[key] = self._render_tracked(ctx, width, height, t, filter)
        return texture

    def _render_tracked(
        self, ctx: moderngl.Context, width: int, height: int, t: float, filter: int
    ) -> moderngl.Texture:
        _rendering.append(self)
        texture = None
        if _watcher is not None:
            _watcher.begin(self)
        try:
            texture = self._render(ctx, width, height, t, filter)
            return texture
        finally:
            _rendering.pop()
            if _watcher is not None:
                _watcher.end(self, texture)

    def _render(self, ctx: moderngl.Context, width: int, height: int, t: float, filter: int) -> moderngl.Texture:
        serial = frame_serial()
        if self._has_rendered and (serial is None or serial != self._rendered_serial):
            self._frame_index += 1
            self._has_rendered = False

        # Ask the subclass for initial uniforms
        with profiler.cpu("uniforms"):
            initial_uniforms = dict(self.prepare_uniforms(t))

        # Resolve BaseAVModule (or list thereof) to textures and separate base uniforms in a single loop
        base_uniforms: dict[str, Any] = {}
        for key, value in list(initial_uniforms.items()):
            # Resolve BaseAVModule or list[BaseAVModule] to texture(s)
            if isinstance(value, BaseAVModule) or (
                isinstance(value, list) and all(isinstance(v, BaseAVModule) for v in value)
            ):
                value = self._resolve_texture_param(value, ctx, width, height, t, filter)
                initial_uniforms[key] = value  # update in-place for later use

            # Only include non-TexturePass in base_uniforms
            if not isinstance(value, TexturePass):
                base_uniforms[key] = value

        # Per-call caches/state
        processed: dict[str, moderngl.Texture] = {}
        names = {id(self.texture_pass): self.texture_pass.name or "main"}  # of the passes, by id

        # Render every TexturePass referenced in the initial uniforms to get final uniforms
        final_uniforms = dict(base_uniforms)
        for uniform_name, value in initial_uniforms.items():
            if isinstance(value, TexturePass):
                final_uniforms[uniform_name] = self._render_texture_pass(
                    pass_obj=value,
                    ctx=ctx,
                    parent_width=width,
                    parent_height=height,
                    t=t,
                    texture_filter=filter,
                    inherited_uniforms=final_uniforms,
                    processed=processed,
                    names=names,
                    path=uniform_name,
                )
            else:
                final_uniforms[uniform_name] = value

        # Ensure the main/root pass gets its own resolution
        final_uniforms.setdefault("u_resolution", (width, height))

        # Render the root/main pass (self.texture_pass) with inherited uniforms
        root_tex = self._render_texture_pass(
            pass_obj=self.texture_pass,
            ctx=ctx,
            parent_width=width,
            parent_height=height,
            t=t,
            texture_filter=filter,
            inherited_uniforms=final_uniforms,
            processed=processed,
            names=names,
            path="main",
        )

        self._has_rendered = True
        self._rendered_serial = serial

        return root_tex

    def _render_texture_pass(
        self,
        pass_obj: TexturePass,
        ctx: moderngl.Context,
        parent_width: int,
        parent_height: int,
        t: float,
        texture_filter: int,
        inherited_uniforms: dict[str, Any],
        processed: dict[str, moderngl.Texture],
        names: dict[int, str],
        path: str,
    ) -> moderngl.Texture:
        """Render a single TexturePass, resolving dependencies depth-first.

        This method is side-effect free except for updating the provided `processed`
        cache and the module's internal ping-pong history.
        """
        pass_width = pass_obj.width if pass_obj.width is not None else parent_width
        pass_height = pass_obj.height if pass_obj.height is not None else parent_height

        # Memoisation within a frame, by the size drawn: a pass of fixed size is the same for every parent
        memo_key = f"{id(pass_obj)}:{pass_width}x{pass_height}"
        if memo_key in processed:
            return processed[memo_key]

        name = _pass_name(pass_obj, path, names)
        pass_filter = pass_obj.filter if pass_obj.filter is not None else texture_filter

        # Build uniforms for this pass from inherited values (opt-in per pass).
        uniforms: dict[str, Any] = {}
        if pass_obj.inherit_parent_uniforms:
            uniforms.update(inherited_uniforms)
        uniforms["u_resolution"] = (pass_width, pass_height)

        # Resolve explicit texture inputs / dependencies declared on the pass
        for key, source in (pass_obj.uniforms or {}).items():
            if isinstance(source, TexturePass):
                tex = self._render_texture_pass(
                    pass_obj=source,
                    ctx=ctx,
                    parent_width=pass_width,
                    parent_height=pass_height,
                    t=t,
                    texture_filter=pass_filter,
                    inherited_uniforms=uniforms,
                    processed=processed,
                    names=names,
                    path=key if pass_obj is self.texture_pass else f"{name}/{key}",
                )
            elif isinstance(source, BaseAVModule):
                tex = source.render_texture(ctx, pass_width, pass_height, t, pass_filter)
            elif isinstance(source, moderngl.Texture):
                tex = source
            else:
                # Primitive uniforms are passed as-is
                tex = source

            uniforms[key] = tex

        fmt = pass_obj.format or self.texture_format
        uniforms = self._report_only_own(pass_obj, uniforms)

        # A ping-pong pass draws into one of two persistent targets and reads the other (zeros at first).
        slot = None
        if pass_obj.ping_pong:
            parity = self._frame_index % 2
            history = self._history.setdefault((name, pass_width, pass_height), _History())
            previous = target_pool().acquire_persistent(
                self.uid,
                f"{name}:{1 - parity}",
                pass_width,
                pass_height,
                fmt,
                history.filters.get(1 - parity, pass_filter),
            )
            uniforms[pass_obj.previous_uniform_name or "u_previous"] = previous.texture
            slot = f"{name}:{parity}"

        # Render the pass itself
        with profiler.gpu(type(self).__name__, self.uid, name, pass_width, pass_height):
            tex = render_to_texture(
                self,
                pass_width,
                pass_height,
                pass_obj.frag_shader_path,
                cast(Uniforms, uniforms),
                pass_filter,
                slot=slot,
                fmt=fmt,
                instances=pass_obj.instances,
                brightest=pass_obj.brightest,
            )

        # Update memo and ping-pong history
        processed[memo_key] = tex
        if pass_obj.ping_pong:
            history.filters[parity] = pass_filter
            history.last_used = self._frame_index
            self._evict_ping_pong_history(name, pass_width, pass_height)

        return tex

    def _report_only_own(self, pass_obj: TexturePass, uniforms: dict[str, Any]) -> dict[str, Any]:
        """*uniforms*, marked with those a shader may ignore without a warning."""
        if pass_obj is not self.texture_pass:  # it is offered all the module's uniforms, so those are not extra
            return PassUniforms(uniforms, set(pass_obj.uniforms or {}))
        if self.optional_uniforms:
            return PassUniforms(uniforms, set(uniforms) - self.optional_uniforms)
        return uniforms

    def _evict_ping_pong_history(self, name: str, width: int, height: int) -> None:
        """Give up the history of a pass at sizes it is no longer rendered at.

        Within a frame loop, a resolution lives as long as it is rendered in every frame, so that a
        module shown at two sizes keeps a trail for each.
        """
        for key, history in list(self._history.items()):
            tag, old_width, old_height = key
            if tag != name or (old_width, old_height) == (width, height):
                continue
            if frame_serial() is not None and history.last_used >= self._frame_index - 1:
                continue
            del self._history[key]
            for parity in (0, 1):
                target_pool().release_persistent(self.uid, f"{tag}:{parity}", old_width, old_height)

    def rendered_since(self, serial: int) -> bool:
        """Whether this module has been drawn in the frame numbered *serial* (see ``frame_serial``) or later."""
        return self._rendered_serial is not None and self._rendered_serial >= serial

    def release_history(self) -> None:
        """Free the targets kept from frame to frame. They are made anew, empty, at the next render.

        A module that holds on to such targets must forget them here. Call it between two frames.
        """
        target_pool().release_persistent_of(self.uid)
        self._history.clear()
        self._memo = {}

    def take_over_from(self, old: "BaseAVModule") -> None:
        """Go on where *old* stopped: read and draw into its ping-pong targets from the next frame on.

        For a module just built in place of *old*, which must not render again.
        """
        target_pool().move_owner(old.uid, self.uid)
        self._history, old._history = old._history, {}
        self._frame_index, self._has_rendered = old._frame_index, old._has_rendered

    def value(self, field: str) -> Any:
        """The numeric param *field* for this frame, with what was set from outside the patch laid over it.

        A function or operator is called first, and a two-number field gives a tuple. See
        :mod:`oblique.core.param_store` for how a set value applies.
        """
        own = getattr(self.params, field)
        if isinstance(own, (tuple, list)) and len(own) == 2:
            own = (self._resolve_param(own[0]), self._resolve_param(own[1]))
        else:
            own = self._resolve_param(own)
        entries = self.param_entries.get(field) if self.param_entries else None
        if entries is None:
            return own
        if len(entries) == 1:
            return entries[0].overlay(own)
        return entries[0].overlay(own[0]), entries[1].overlay(own[1])

    def phase(self, field: str, t: float) -> float:
        """How far something that moves at the speed *field* has come by *t*.

        For a fixed speed that is ``t * speed``. When the speed changes, by a kick or a knob, it goes on
        from where it is, while ``t * speed`` would jump, and further the longer the show has run.
        """
        speed = float(self.value(field))
        old_speed, last, offset = self._phases.get(field, (speed, t, 0.0))
        if t < last:  # time went back: start again
            offset = 0.0
        elif speed != old_speed:
            offset += last * (old_speed - speed)
        self._phases[field] = (speed, t, offset)
        return t * speed + offset

    @overload
    def _resolve_param(self, param: ParamInt) -> int: ...

    @overload
    def _resolve_param(self, param: ParamFloat) -> float: ...

    @overload
    def _resolve_param(self, param: ParamBool) -> bool: ...

    @overload
    def _resolve_param(self, param: ParamStr) -> str: ...

    @overload
    def _resolve_param(self, param: ParamIntList) -> list[int]: ...

    @overload
    def _resolve_param(self, param: ParamFloatList) -> list[float]: ...

    @overload
    def _resolve_param(self, param: ParamBoolList) -> list[bool]: ...

    @overload
    def _resolve_param(self, param: ParamStrList) -> list[str]: ...

    def _resolve_param(
        self,
        param: ParamInt
        | ParamFloat
        | ParamBool
        | ParamStr
        | ParamIntList
        | ParamFloatList
        | ParamBoolList
        | ParamStrList,
    ) -> int | float | bool | str | list[int] | list[float] | list[bool] | list[str]:
        if isinstance(param, BaseProcessingOperator):
            work_out = param.process
        elif isinstance(param, Callable):
            work_out = param
        else:
            return param
        return work_out() if _watcher is None else _watcher.resolve(self, param, work_out)

    @overload
    def _resolve_texture_param(
        self, param: ParamTexture, ctx: moderngl.Context, width: int, height: int, t: float, filter: int
    ) -> moderngl.Texture: ...

    @overload
    def _resolve_texture_param(
        self, param: ParamTextureList, ctx: moderngl.Context, width: int, height: int, t: float, filter: int
    ) -> list[moderngl.Texture]: ...

    def _resolve_texture_param(
        self,
        param: ParamTexture | ParamTextureList,
        ctx: moderngl.Context,
        width: int,
        height: int,
        t: float,
        filter: int,
    ) -> moderngl.Texture | list[moderngl.Texture]:
        if isinstance(param, Callable):
            return param()
        elif isinstance(param, BaseAVModule):
            return param.render_texture(ctx, width, height, t, filter)
        elif isinstance(param, list):
            return [self._resolve_texture_param(p, ctx, width, height, t, filter) for p in param]
        else:
            return param

    def _resolve_resolution(self) -> tuple[int, int]:
        """Helper method to resolve the resolution of the module."""
        return (self._resolve_param(self.params.width), self._resolve_param(self.params.height))

    # ------------------------------------------------------------------
    # Chainable composition API: .to() and .mix()
    # ------------------------------------------------------------------

    def _refuse_wrong_kinds(self) -> None:
        wrong = wrong_kinds(self.params)
        if not wrong:
            return
        who = getattr(self.params, "name", None) or type(self).__name__
        file, line = next(iter(building.lines_that_make(self)), (None, None))
        raise ObliqueError(
            "PATCH_VALUE_KIND",
            f"{who}: " + "; ".join(f"{name} takes {wanted}, not {given}" for name, wanted, given in wrong) + ".",
            f"'oblique describe {type(self).__name__}' lists what each value takes.",
            file,
            line,
        )

    def to(self, module_cls: type["BaseAVModule"], **kwargs: Any) -> "BaseAVModule":
        """Chain this module's output as the primary texture input of *module_cls*.

        Introspects the target module's ``Params`` dataclass, finds the first
        ``ParamTexture`` / ``BaseAVModule`` field, and wires ``self`` into it.
        ``width`` and ``height`` are inherited from the source unless overridden.
        ``name="..."`` names the new module in the keys of its values.

        Example::

            result = (
                noise_module
                .to(FeedbackModule, feedback_strength=0.9)
                .to(BarrelDistortionModule, strength=0.5)
                .to(LevelModule, invert=True)
            )
        """
        params_cls = _get_params_class(module_cls)
        input_field = _find_texture_input_field(params_cls)

        if input_field is None:
            raise TypeError(
                f"{module_cls.__name__} has no ParamTexture / BaseAVModule field "
                "to auto-wire. Pass the texture input explicitly."
            )

        params_dict: dict[str, Any] = {
            "width": self.params.width,
            "height": self.params.height,
        }

        # Auto-wire only if the caller didn't supply the field explicitly.
        if input_field not in kwargs:
            params_dict[input_field] = self

        params_dict.update(kwargs)
        return module_cls(params_cls(**params_dict))

    def finish(self, **grade: Any) -> "BaseAVModule":
        """Turn linear light into a finished picture: ``.to(BloomModule).to(GradeModule, **grade)``.

        Use it last. The values of the two are keyed ``bloom.*`` and ``grade.*``.
        """
        from oblique.modules.effects.bloom import BloomModule
        from oblique.modules.effects.grade import GradeModule

        return self.to(BloomModule, name="bloom").to(GradeModule, **{"name": "grade", **grade})

    def mix(
        self,
        other: "BaseAVModule",
        amount: "ParamFloat" = 0.5,
        op: Any = None,
        name: str | None = None,
    ) -> "BaseAVModule":
        """Blend this module with *other* via :class:`CompositeModule`.

        Returns a ``CompositeModule`` (which is itself a ``BaseAVModule``,
        so the chain can continue). *name* names it in the keys of its values.

        Example::

            result = module_a.mix(module_b, amount=0.7, op=CompositeOp.SCREEN)
        """
        from oblique.modules.composition.composite_module import (
            CompositeModule,
            CompositeOp,
            CompositeParams,
        )

        if op is None:
            op = CompositeOp.SCREEN

        return CompositeModule(
            CompositeParams(
                width=self.params.width,
                height=self.params.height,
                top_texture=self,
                bottom_texture=other,
                operation=op,
                mix=amount,
                name=name,
            )
        )


def _pass_name(pass_obj: TexturePass, path: str, names: dict[int, str]) -> str:
    """The name of *pass_obj* in this render: its own or *path*, numbered if another pass in *names* has it."""
    name = names.get(id(pass_obj))
    if name is None:
        base = name = pass_obj.name or path
        number = 2
        while name in names.values():
            name, number = f"{base}_{number}", number + 1
        names[id(pass_obj)] = name
    return name


# ------------------------------------------------------------------
# Helpers for the chainable API
# ------------------------------------------------------------------


def _checked_name(name: Any) -> str | None:
    if not isinstance(name, str):
        return None
    if not name.isidentifier():
        raise ValueError(f"A module name must be letters, digits and underscores, got '{name}'.")
    return name


def _get_params_class(module_cls: type[BaseAVModule]) -> type[BaseAVParams]:
    """Extract the ``Params`` dataclass from a module class's generic base."""
    for base in getattr(module_cls, "__orig_bases__", ()):
        args = getattr(base, "__args__", None)
        if args:
            candidate = args[0]
            if isinstance(candidate, type) and issubclass(candidate, BaseAVParams):
                return candidate
    raise TypeError(
        f"Cannot determine Params class for {module_cls.__name__}. "
        "Ensure it inherits BaseAVModule[SomeParams, SomeUniforms]."
    )


def _find_texture_input_field(params_cls: type[BaseAVParams]) -> str | None:
    """Return the name of the first ``ParamTexture`` / ``BaseAVModule`` field."""
    return next(iter(texture_fields(params_cls)), None)


def texture_fields(params_cls: type[BaseAVParams]) -> list[str]:
    """The names of the ``ParamTexture`` / ``BaseAVModule`` fields."""
    try:
        hints = get_type_hints(params_cls)
    except Exception:
        hints = {}

    return [
        f.name
        for f in dataclasses.fields(params_cls)
        if f.name not in STRUCTURAL_FIELDS and _hint_contains_base_av_module(hints.get(f.name, f.type))
    ]


def _hint_contains_base_av_module(hint: Any) -> bool:
    """Check whether a type hint is or contains ``BaseAVModule``."""
    # Bare class
    if hint is BaseAVModule or (isinstance(hint, type) and issubclass(hint, BaseAVModule)):
        return True

    # Union containing BaseAVModule (e.g. ParamTexture)
    if getattr(hint, "__origin__", None) is Union:
        return any(_hint_contains_base_av_module(a) for a in hint.__args__)

    # ForwardRef("BaseAVModule") — happens when get_type_hints can't resolve
    if hasattr(hint, "__forward_arg__") and hint.__forward_arg__ == "BaseAVModule":
        return True

    return False
