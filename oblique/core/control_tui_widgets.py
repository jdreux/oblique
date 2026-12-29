"""The widgets of the panel. No text of a patch is read as markup, so no name can break them."""

from __future__ import annotations

import hashlib
import math
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, ClassVar

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Input, Label, RichLog, Sparkline, Static

# -- Sliders ------------------------------------------------------------------

_RANGE_WIDTH = 16


def widget_id(key: str) -> str:
    """The id of the slider of *key*, which may hold any character."""
    return "p-" + hashlib.sha1(key.encode("utf-8", "surrogatepass")).hexdigest()[:10]


def number(value: Any, fallback: float) -> float:
    """*value* as a finite float, or *fallback*. The show sends ``null`` for NaN and infinity."""
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return fallback
    return result if math.isfinite(result) else fallback


def show_number(value: float) -> str:
    if abs(value - round(value)) < 0.005 and abs(value) < 100_000:
        return str(int(round(value)))
    if abs(value) >= 100:
        return f"{value:.0f}"
    return f"{value:.1f}" if abs(value) >= 10 else f"{value:.2f}"


class ParamBar(Static, can_focus=True):
    """One value: its key, a bar that is nudged with the arrows or dragged, and its range.

    *entry* is one item of ``params.list``. A value that multiplies what the patch computes has a
    multiplication sign after its key.
    """

    DEFAULT_CSS = """
    ParamBar { height: 1; padding: 0 1; }
    """
    BINDINGS: ClassVar = [
        ("left", "nudge(-1)", "Less"),
        ("right", "nudge(1)", "More"),
        ("shift+left", "nudge(-10)", "Much less"),
        ("shift+right", "nudge(10)", "Much more"),
    ]

    class Changed(Message):
        def __init__(self, bar: ParamBar, value: float) -> None:
            super().__init__()
            self.bar = bar
            self.value = value

    def __init__(self, entry: dict[str, Any]) -> None:
        self.key = str(entry["key"])
        super().__init__(id=widget_id(self.key))
        self.kind = str(entry.get("kind", "float"))
        self.scales = bool(entry.get("bound"))
        self.min_val = number(entry.get("min"), 0.0)
        self.max_val = number(entry.get("max"), self.min_val + 1.0)
        step = number(entry.get("step"), 0.0) or (self.max_val - self.min_val) / 100
        self.step = max(1.0, step) if self.kind == "bool" or (self.kind == "int" and not self.scales) else step
        self.value = number(entry.get("value"), self.min_val)
        self.dragging = False

    def set_value(self, value: Any) -> None:
        """Show *value*, which came from the show."""
        value = number(value, self.value)
        if value != self.value:
            self.value = value
            self.refresh()

    @property
    def _columns(self) -> tuple[int, int]:
        """Width of the key's column and of the bar."""
        width = self.content_size.width or 80
        name = max(14, min(34, width * 2 // 5))
        return name, max(1, width - name - _RANGE_WIDTH)

    def render(self) -> Text:
        name_width, width = self._columns
        name = Text(f"{self.key} \u00d7" if self.scales else self.key, style="bold" if self.has_focus else "")
        if name.cell_len > name_width - 1:
            name.truncate(name_width - (3 if self.scales else 1), overflow="ellipsis")
            if self.scales:
                name.append(" \u00d7")
        name.truncate(name_width, pad=True)

        ratio = max(0.0, min(1.0, (self.value - self.min_val) / max(self.max_val - self.min_val, 1e-9)))
        filled = int(ratio * width)
        cells = list("\u2588" * filled + "\u2591" * (width - filled))
        text = f" {show_number(self.value)} "
        start = max(0, (width - len(text)) // 2)
        cells[start : start + len(text)] = text[: width - start]
        styles = ("bold white on dodger_blue1", "bold white on grey27") if self.has_focus else None
        full, empty = styles or ("white on grey37", "grey62 on grey15")
        name.append("".join(cells[:filled]), style=full)
        name.append("".join(cells[filled:]), style=empty)
        name.append(f" {show_number(self.min_val)}\u25c2 \u25b8{show_number(self.max_val)}", style="dim")
        return name

    def _change(self, value: float) -> None:
        value = max(self.min_val, min(self.max_val, value))
        if value != self.value:
            self.value = value
            self.refresh()
            self.post_message(self.Changed(self, value))

    def action_nudge(self, steps: int) -> None:
        self._change(self.value + steps * self.step)

    def _set_from(self, x: int) -> None:
        name_width, width = self._columns
        position = x - self.styles.padding.left - name_width
        self._change(self.min_val + max(0.0, min(1.0, position / width)) * (self.max_val - self.min_val))

    def on_mouse_down(self, event: events.MouseDown) -> None:
        self.focus()
        if event.x - self.styles.padding.left >= self._columns[0]:  # not on the key
            self.dragging = True
            self.capture_mouse()
            self._set_from(event.x)
        event.stop()

    def on_mouse_move(self, event: events.MouseMove) -> None:
        if self.dragging:
            self._set_from(event.x)
            event.stop()

    def on_mouse_up(self, event: events.MouseUp) -> None:
        if self.dragging:
            self.dragging = False
            self.release_mouse()
            event.stop()


class GroupHeader(Static):
    """The name of a module above its sliders."""

    DEFAULT_CSS = """
    GroupHeader { background: $primary-background; padding: 0 1; margin: 1 0 0 0; text-style: bold; }
    """

    def __init__(self, group: str) -> None:
        super().__init__(Text(f"\u25b8 {group}"))
        self.group = group


# -- Questions ----------------------------------------------------------------


class NameQuestion(ModalScreen):
    """Asks for a name. Enter gives it back, without spaces around it; escape gives ``None``."""

    DEFAULT_CSS = """
    NameQuestion { align: center middle; }
    NameQuestion Input { width: 60; }
    """
    BINDINGS: ClassVar = [("escape", "dismiss(None)", "Cancel")]
    AUTO_FOCUS = "Input"  # or it would take the app's, none, and typed letters would be keys of the panel

    def __init__(self, question: str) -> None:
        super().__init__()
        self._question = question

    def compose(self) -> ComposeResult:
        yield Input(placeholder=self._question)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self.dismiss(event.value.strip() or None)


# -- Charts -------------------------------------------------------------------

_CHART_POINTS = 200


class ChartRow(Horizontal):
    DEFAULT_CSS = """
    ChartRow { height: 2; margin: 0 1; }
    ChartRow .chart-label { width: 22; }
    ChartRow .chart-value { width: 10; text-align: right; color: $accent; }
    ChartRow Sparkline { width: 1fr; height: 2; }
    """

    def __init__(self, channel: str) -> None:
        super().__init__()
        self.data: deque[float] = deque(maxlen=_CHART_POINTS)
        self._spark = Sparkline([0.0], min_color="#5f5f5f", max_color="#1e90ff")
        self._name = Label(Text(channel), classes="chart-label")
        self._value = Label("", classes="chart-value")

    def compose(self) -> ComposeResult:
        yield self._name
        yield self._spark
        yield self._value

    def push(self, value: float) -> None:
        self.data.append(value)
        self._spark.data = list(self.data)
        self._value.update(show_number(value))


class ChartArea(VerticalScroll, can_focus=False):
    DEFAULT_CSS = """
    ChartArea { height: auto; max-height: 10; }
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.rows: dict[str, ChartRow] = {}

    def add_point(self, channel: str, value: float) -> None:
        row = self.rows.get(channel)
        if row is None:
            row = self.rows[channel] = ChartRow(channel)
            self.mount(row)
        row.push(value)

    def clear(self) -> None:
        self.rows.clear()
        self.remove_children()


# -- Log ----------------------------------------------------------------------

_LINES_PER_SECOND = 20
_KEPT_LINES = 100
_WAITING_LINES = 100  # more, and the oldest are counted instead of shown


@dataclass
class LogLine:
    level: str
    message: str
    count: int = 1

    def text(self) -> Text:
        level_style = {"ERROR": "bold red", "CRITICAL": "bold red", "WARNING": "yellow"}.get(self.level, "dim")
        text = Text.assemble((self.level, level_style), " ", self.message)
        if self.count > 1:
            text.append(f" (\u00d7{self.count})", style="bold")
        return text


class LogBuffer:
    """
    Log messages on their way to the screen: repeats become one line with a count, and at most 20
    lines are added a second. Any thread may :meth:`add`.
    """

    def __init__(self) -> None:
        self.shown: deque[LogLine] = deque(maxlen=_KEPT_LINES)
        self._waiting: deque[LogLine] = deque()
        self._skipped = 0
        self._added: deque[float] = deque()  # when the lines of the last second were shown
        self._changed = False
        self._unsaved: deque[str] = deque(maxlen=20_000)
        self._lock = threading.Lock()

    def add(self, level: str, message: str) -> None:
        with self._lock:
            self._unsaved.append(f"{time.strftime('%H:%M:%S')} [{level}] {message}\n")
            lines = self._waiting or self.shown
            last = lines[-1] if lines else None
            if last is not None and (last.level, last.message) == (level, message):
                last.count += 1
                self._changed = True
                return
            self._waiting.append(LogLine(level, message))
            if len(self._waiting) > _WAITING_LINES:
                self._skipped += self._waiting.popleft().count

    def take(self, now: float) -> bool:
        """Move waiting lines to :attr:`shown`, as many as the pace allows. True if that changed."""
        with self._lock:
            while self._added and now - self._added[0] >= 1.0:
                self._added.popleft()
            while (self._skipped or self._waiting) and len(self._added) < _LINES_PER_SECOND:
                if self._skipped:
                    line = LogLine("WARNING", f"{self._skipped} log messages not shown")
                    self._skipped = 0
                else:
                    line = self._waiting.popleft()
                self.shown.append(line)
                self._added.append(now)
                self._changed = True
            changed, self._changed = self._changed, False
            return changed

    def unsaved(self) -> list[str]:
        """Every message since the last call, for the log file."""
        with self._lock:
            lines = list(self._unsaved)
            self._unsaved.clear()
            return lines


class LogPanel(RichLog):
    DEFAULT_CSS = """
    LogPanel { height: 8; border-top: solid $primary-background; scrollbar-size: 1 1; }
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(wrap=True, min_width=20, **kwargs)

    def show_lines(self, lines: deque[LogLine]) -> None:
        self.clear()
        for line in list(lines):
            self.write(line.text())
