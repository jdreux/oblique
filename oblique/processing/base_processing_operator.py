from abc import ABC, abstractmethod
from typing import Any, Generic, TypeVar

from oblique.core.frame import FrameContext, current_frame, frame_serial, unframed_context

T = TypeVar("T")


class BaseProcessingOperator(ABC, Generic[T]):
    """
    Abstract base class for all processing operators in Oblique.

    Subclasses implement :meth:`compute`. Patches and modules read the value with
    :meth:`process`, which computes it once per frame however many of them ask.
    """

    # Class attributes, so that a subclass need not call super().__init__().
    _cached_serial: int | None = None
    _cached_value: Any = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        if "process" in cls.__dict__:
            raise TypeError(
                f"{cls.__name__} overrides process(), which would run once per reader instead of once per frame. "
                "Rename it to compute(self, frame)."
            )

    def __init__(self) -> None:
        """Initialize the processing operator."""

    @abstractmethod
    def compute(self, frame: FrameContext) -> T:
        """
        Compute the value for *frame*. Called at most once per frame, so state may advance here.
        :param frame: The frame being rendered
        :return: Processed result (type depends on implementation)
        """

    def process(self) -> T:
        """
        Return the value for the current frame, computing it on the first call in the frame.

        All readers in a frame share the returned object, so do not modify it. Outside a frame
        every call computes.
        """
        serial = frame_serial()
        if serial is None:
            return self.compute(unframed_context())
        if serial != self._cached_serial:
            self._cached_value = self.compute(current_frame())
            self._cached_serial = serial
        return self._cached_value
