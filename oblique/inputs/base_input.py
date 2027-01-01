from abc import ABCMeta, abstractmethod
from typing import Any

from oblique.core import building


class _InputType(ABCMeta):
    """Lets a patch that is loaded again get its running inputs back; see :mod:`oblique.core.building`."""

    def __call__(cls, *args: Any, **kwargs: Any) -> Any:
        return building.make_input(cls, super().__call__, args, kwargs)


class BaseInput(metaclass=_InputType):
    """Universal interface for all input sources.

    Concrete input classes must provide start/stop lifecycle methods and expose
    a read/peek pair for retrieving data.  Implementations may accept
    implementation specific arguments for :meth:`read` and :meth:`peek`.
    """

    @classmethod
    def made_under(cls) -> object:
        """What a new input depends on beside its arguments: a running one is used again only if that is the same."""
        return None

    @property
    @abstractmethod
    def device_name(self) -> str:
        """Return a human readable name for the input device/source."""
        raise NotImplementedError

    @abstractmethod
    def start(self) -> None:
        """Start the input stream or resource."""
        raise NotImplementedError

    @abstractmethod
    def stop(self) -> None:
        """Stop the input stream or resource."""
        raise NotImplementedError

    @abstractmethod
    def read(self, *args, **kwargs) -> Any:
        """Return data from the input source."""
        raise NotImplementedError

    @abstractmethod
    def peek(self, *args, **kwargs) -> Any:
        """Return recent data without consuming it."""
        raise NotImplementedError
