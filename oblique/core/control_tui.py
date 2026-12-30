"""The terminal panel: sliders, status and log of a running show, as a client of its control socket.

``oblique live`` starts it in a process of its own, and ``oblique panel`` attaches it to any running
``start`` or ``live``. It loads no graphics or audio library.

Where to add to it:

- a key: one line in :attr:`ControlTUI.BINDINGS` and an ``action_`` method;
- a method of the show: :meth:`ControlTUI.send`, which puts a failure into the status line;
- an entry in the status line: a function in :data:`STATUS_ENTRIES`;
- the slider that has the focus: :attr:`ControlTUI.focused_key`.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.widgets import Footer, Header, Input, Static

from oblique.control.client import Event
from oblique.control.sessions import find_session
from oblique.core.control_tui_link import Answer, Connected, Disconnected, PanelLink
from oblique.core.control_tui_widgets import (
    ChartArea,
    GroupHeader,
    LogBuffer,
    LogPanel,
    NameQuestion,
    ParamBar,
    number,
    widget_id,
)
from oblique.core.errors import ObliqueError

_TICK_SECONDS = 0.05
_QUIT_AGAIN_SECONDS = 1.0  # the second q has to follow within this
_LOG_FILE = ".oblique_tui.log"
_LOG_FILE_BYTES = 2 * 1024 * 1024  # it starts again once it is larger
# What Shift with 1 to 9 types on a US keyboard. A terminal sends that character, not the key.
_SHIFTED_DIGITS = (
    "exclamation_mark",
    "at",
    "number_sign",
    "dollar_sign",
    "percent_sign",
    "circumflex_accent",
    "ampersand",
    "asterisk",
    "left_parenthesis",
)


@dataclass
class PanelState:
    """What the status line is made from."""

    connected: bool = False
    seen: bool = False  # a show has been connected before
    telemetry: dict[str, Any] = field(default_factory=dict)
    status: dict[str, Any] = field(default_factory=dict)  # the entries of the show's status events
    error: dict[str, Any] | None = None  # the last one, of the patch or of a call
    error_over: bool = False  # it is past, such as after a good frame


def _connection(state: PanelState) -> Text:
    if state.connected:
        return Text("connected", style="green")
    return Text("disconnected" if state.seen else "disconnected (waiting for a show)", style="bold red")


def _output(state: PanelState) -> Text | None:
    words = [word for entry, word in (("blackout", "BLACKOUT"), ("frozen", "FROZEN")) if state.status.get(entry)]
    return Text(" ".join(words), style="bold reverse red") if words else None


def _frames(state: PanelState) -> str | None:
    data = state.telemetry
    if not data:
        return None
    return (
        f"{number(data.get('fps'), 0):.1f} fps \u2502 p99 {number(data.get('frame_ms_p99'), 0):.1f} ms"
        f" \u2502 dropped {int(number(data.get('dropped'), 0))}"
    )


def _audio(state: PanelState) -> str | Text | None:
    if "audio" not in state.status:
        return None
    text = f"audio {state.status['audio']}"
    return Text(text, style="bold yellow") if state.status["audio"] == "lost" else text


def _midi_lost(state: PanelState) -> Text | None:
    lost = (state.status.get("midi") or {}).get("lost")
    return Text(f"MIDI lost: {', '.join(map(str, lost))}", style="bold yellow") if lost else None


def _reload(state: PanelState) -> Text | None:
    reload = state.status.get("reload")
    if not reload:
        return None
    text = f"reload {reload.get('state')}"
    if reload.get("ms") is not None:
        text += f" {number(reload['ms'], 0):.0f} ms"
    return Text(text, style="red" if reload.get("state") == "failed" else "")


def _scene(state: PanelState) -> Text | None:
    scene = state.status.get("scene")
    if not scene:
        return None
    if scene.get("fading_from"):
        return Text(f"scene {scene['fading_from']} \u2192 {scene.get('name')}")
    return Text(f"scene {scene.get('name')}")


def _gear(state: PanelState) -> Text | None:
    gear = state.status.get("gear")
    if not gear:
        return None
    if gear.get("bpm") is None:
        return Text(f"pattern {gear.get('pattern')}")
    text = f"{gear.get('device')} {number(gear['bpm'], 0):.1f} BPM"
    if not gear.get("playing"):
        text += " stopped"
    if gear.get("pattern"):
        text += f" {gear['pattern']}"
    lost = gear.get("playing") and not gear.get("synced")  # some send no clock while stopped
    return Text(f"{text}, clock lost", style="bold yellow") if lost else Text(text)


def _loop(state: PanelState) -> str | None:
    loop = state.status.get("loop")
    return f"loop {number(loop.get('start'), 0):.1f}\u2013{number(loop.get('end'), 0):.1f} s" if loop else None


def _take(state: PanelState) -> str | None:
    take = state.status.get("take")
    if not take or take.get("number") is None:
        return None
    return f"take {take['number']}" + (" + changes" if take.get("changed") else "")


def _options(state: PanelState) -> Text | None:
    offer = state.status.get("options")
    if not offer:
        return None
    names, showing = [str(name) for name in offer.get("names", [])], offer.get("showing")
    text = Text(f"{offer.get('question') or 'Options'} ", style="bold")
    for name in ("as it was", *names):
        shown = name == (showing if showing is not None else "as it was")
        text.append(f" {name} ", style="reverse" if shown else "not bold")
    return text.append(" o: next, k: keep, x: none of them", style="not bold dim")


def _display(state: PanelState) -> Text | None:
    return Text("display lost", style="bold yellow") if state.status.get("display") else None


def _midi(state: PanelState) -> Text | None:
    midi = state.status.get("midi")
    if not midi:
        return None
    learning, outcome = midi.get("learning"), midi.get("outcome")
    if learning:
        text = f"MIDI learn {learning.get('key') or learning.get('action')}: move a control"
        if not midi.get("devices"):
            text += " (no MIDI input is open)"
        return Text(text, style="bold yellow")
    if not outcome:
        return None
    if outcome.get("result") == "timeout":
        return Text(f"MIDI learn {outcome.get('key') or outcome.get('action')} timed out", style="yellow")
    mapping = outcome.get("mapping") or {}
    control = f"CC {mapping['cc']}" if "cc" in mapping else f"note {mapping.get('note')}"
    if "program" in mapping:
        control = f"program {mapping['program']}"
    target = mapping.get("key") or mapping.get("action")
    return Text(f"MIDI {control} \u2192 {target}", style="green")


def _error(state: PanelState) -> Text | None:
    if state.error is None:
        return None
    text = str(state.error.get("code", "INTERNAL"))
    if state.error.get("file"):
        text += f" {Path(str(state.error['file'])).name}"
        if state.error.get("line") is not None:
            text += f":{state.error['line']}"
    return Text(f"last error {text}", style="dim" if state.error_over else "bold red")


# Each gives its part of the status line, or None. They are shown in this order.
STATUS_ENTRIES: list[Callable[[PanelState], str | Text | None]] = [
    _connection,
    _output,
    _scene,
    _frames,
    _audio,
    _reload,
    _display,
    _midi_lost,
    _midi,
    _gear,
    _loop,
    _take,
    _error,
    _options,
]


def _saved(result: dict[str, Any]) -> str:
    slot = f" (slot {result['slot']})" if result.get("slot") else ""
    return f"Saved preset '{result.get('name')}'{slot}"


def status_line(state: PanelState) -> Text:
    parts = [part for entry in STATUS_ENTRIES if (part := entry(state))]
    return Text(" \u2502 ").join(Text(part) if isinstance(part, str) else part for part in parts)


class ControlTUI(App):
    """
    The panel.

    *session* is the process id of the show, or ``None`` for whichever was started last. *owner* is
    set by ``oblique live``: the process that started the panel, which leaves when that is gone, as the
    terminal is then the shell's again.
    """

    TITLE = "Oblique Controls"
    ENABLE_COMMAND_PALETTE = False  # ctrl+p is not for this
    AUTO_FOCUS = None  # a slider takes it, once there is one

    CSS = """
    #status { height: auto; max-height: 5; background: $primary-background; padding: 0 1; }
    #sliders { height: 1fr; }
    """

    BINDINGS: ClassVar = [
        ("q", "quit_show", "Quit (twice)"),
        ("b", "call('blackout')", "Blackout"),
        ("f", "call('freeze')", "Freeze"),
        # Panic works wherever the focus is.
        Binding("ctrl+p", "call('panic')", "Panic", priority=True),
        # Building together: docs/building-together.md
        ("n", "note", "Note"),
        ("t", "take", "Keep take"),
        Binding("left_square_bracket", "step_take(-1)", "Earlier take", key_display="["),
        Binding("right_square_bracket", "step_take(1)", "Later take", key_display="]"),
        ("o", "option(1)", "Next option"),
        Binding("O", "option(-1)", "Previous option", show=False),
        Binding("k", "call('options.keep')", "Keep option", show=False),  # the status line names these two
        Binding("x", "call('options.drop')", "No option", show=False),
        Binding("comma", "loop_start", "Loop from", key_display=","),
        Binding("full_stop", "loop_end", "Loop to", key_display="."),
        ("c", "call('loop.clear')", "No loop"),
        ("a", "all_values", "All values"),
        ("v", "call('path.open')", "Light path"),
        ("r", "reload", "Reload"),
        ("slash", "filter", "Filter"),
        Binding("escape", "close_filter", "Close filter", show=False),
        ("d", "list('devices')", "Devices"),
        ("m", "list('monitors')", "Monitors"),
        ("l", "list('modules')", "Modules"),
        ("M", "midi_learn", "MIDI learn"),
        ("s", "save_preset", "Save preset"),
        *(Binding(str(number), f"scene({number})", f"Scene {number}", show=False) for number in range(1, 10)),
        *(
            Binding(f"{key},shift+{slot}", f"load_slot({slot})", f"Preset {slot}", show=False)
            for slot, key in enumerate(_SHIFTED_DIGITS, start=1)
        ),
    ]

    def __init__(self, session: int | None = None, owner: int | None = None, log_file: str | None = _LOG_FILE) -> None:
        super().__init__()
        self.state = PanelState()
        self.logs = LogBuffer()
        self.link = PanelLink(session, self.logs.add)
        self.params: list[dict[str, Any]] = []  # of params.list, those that are shown
        self._owner = owner
        self._log_file = log_file
        self._layout: list[tuple[Any, ...]] = []  # of the sliders that are mounted
        self._filter = ""
        self._show_all = False  # also the values the patch did not ask to show
        self._loop_start = 0.0  # where "," was pressed
        self._quitting = False
        self._q_pressed = float("-inf")  # when q was last pressed once
        self._listing = False  # params.list is on its way
        self._list_again = False  # the values changed while it was
        self._status_shown = ""
        # Kept, as App.query looks at whatever screen is on top, such as a question of a later key.
        self._filter_box = Input(placeholder="Filter by key; enter keeps it, escape ends it", id="filter")
        self._filter_box.display = False  # until "/"
        self._sliders = VerticalScroll(id="sliders")
        self._charts = ChartArea(id="charts")
        self._log_panel = LogPanel(id="log")
        self._status_line = Static(id="status")

    def compose(self) -> ComposeResult:
        yield Header()
        yield self._filter_box
        yield self._sliders
        yield self._charts
        yield self._log_panel
        yield self._status_line
        yield Footer()

    def on_mount(self) -> None:
        if self._log_file is not None:
            path = Path(self._log_file)
            if path.exists() and path.stat().st_size > _LOG_FILE_BYTES:
                path.write_text("")
        self.link.start()
        self.set_interval(_TICK_SECONDS, self._tick)

    def on_unmount(self) -> None:
        self.link.close()

    # -- For keys and widgets -------------------------------------------------

    def send(self, method: str, on_result: Callable[[Any], Any] | None = None, **params: Any) -> None:
        """Call a method of the show without waiting for it. *on_result* gets the result, later.

        A failure is shown in the status line and the log.
        """
        if not self.link.call(method, params, on_result):
            self.logs.add("WARNING", f"{method}: no show is connected")

    @property
    def focused_key(self) -> str | None:
        """The key of the slider that has the focus."""
        return self.focused.key if isinstance(self.focused, ParamBar) else None

    def on_param_bar_changed(self, event: ParamBar.Changed) -> None:
        key = event.bar.key

        def applied(result: dict[str, Any]) -> None:
            if not (event.bar.dragging or self.link.waiting(key)):
                event.bar.set_value(result.get("value"))

        self.send("params.set", on_result=applied, key=key, value=event.value)

    # -- Actions --------------------------------------------------------------

    def action_reload(self) -> None:
        self.logs.add("INFO", "Reload requested")
        self.send("reload")

    def action_midi_learn(self) -> None:
        """Bind the next MIDI control moved to the focused slider."""
        key = self.focused_key
        if key is None:
            self.logs.add("WARNING", "MIDI learn: focus a slider first")
            return
        self.send("midi.learn", key=key)

    def action_call(self, method: str) -> None:
        """Call a method of the show that needs no parameters."""
        self.send(method)

    def action_quit_show(self) -> None:
        """End the show at the second ``q`` within a second, so that a stray key does not."""
        now = time.monotonic()
        if now - self._q_pressed > _QUIT_AGAIN_SECONDS:
            self._q_pressed = now
            self.logs.add("WARNING", "Press q again within a second to quit")
            return
        if not self.link.connected:
            self._leave_without_a_show()
            return
        self._quitting = True
        self.send("quit", on_result=lambda _: self.exit())

    def _leave_without_a_show(self) -> None:
        """``q`` twice without a show. The one that started the panel may still be loading: interrupt it."""
        if self._owner is not None and os.getppid() == self._owner:
            os.kill(self._owner, signal.SIGINT)
        self.exit()

    def action_filter(self) -> None:
        self._filter_box.display = True
        self._filter_box.focus()

    def action_close_filter(self) -> None:
        self._filter_box.value = ""
        self._filter_box.display = False
        self._apply_filter("")
        self._focus_a_slider()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input is self._filter_box:
            self._apply_filter(event.value)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input is self._filter_box:
            self._focus_a_slider()

    def action_save_preset(self) -> None:
        def save(name: str | None) -> None:
            if name is not None:
                self.send("preset.save", on_result=lambda saved: self.logs.add("INFO", _saved(saved)), name=name)
            if self.focused_key is None:  # the sliders may have been made anew meanwhile
                self._focus_a_slider()

        self.push_screen(NameQuestion("Save the values as a preset named; escape cancels"), save)

    def action_note(self) -> None:
        """Ask for words about what is on screen now, not once they are typed."""
        marks: list[int] = []
        self.send("note.mark", on_result=lambda marked: marks.append(marked["mark"]))

        def add(text: str | None) -> None:
            if text is not None:
                mark = {"mark": marks[0]} if marks else {}
                self.send("note.add", on_result=lambda note: self.logs.add("INFO", "Noted"), text=text, **mark)

        self.push_screen(NameQuestion("What about this moment? Enter keeps it, escape cancels"), add)

    def action_take(self) -> None:
        self.send("take.save", on_result=lambda take: self.logs.add("INFO", f"Kept take {take['number']}"))

    def action_step_take(self, step: int) -> None:
        def gone(take: dict[str, Any]) -> None:
            kept = f"; what was on screen is take {take['saved']}" if take.get("saved") else ""
            self.logs.add("INFO", f"Take {take['number']}: {take.get('note') or 'no note'}{kept}")

        self.send("take.go", on_result=gone, step=step)

    def action_option(self, step: int) -> None:
        self.send("options.show", step=step)

    def action_loop_start(self) -> None:
        self._loop_start = number(self.state.telemetry.get("t"), 0.0)
        self.logs.add("INFO", f"The loop starts at {self._loop_start:.1f} s: press . where it ends")

    def action_loop_end(self) -> None:
        self.send("loop.set", start=self._loop_start, end=number(self.state.telemetry.get("t"), 0.0))

    def action_all_values(self) -> None:
        """Show every value of the patch, or again only those it asks to show."""
        self._show_all = not self._show_all
        self._list_params()

    def action_scene(self, number: int) -> None:
        """Fade to the *number*-th scene of the patch."""

        def listed(scenes: list[dict[str, Any]]) -> None:
            if number > len(scenes):
                self.logs.add("WARNING", f"The patch has no scene {number}")
            else:
                self.send("scene.go", name=scenes[number - 1]["name"])

        self.send("scene.list", on_result=listed)

    def action_load_slot(self, slot: int) -> None:
        def loaded(result: dict[str, Any]) -> None:
            self.logs.add("INFO", f"Loaded preset '{result.get('name')}' (slot {slot})")
            if result.get("unknown"):
                self.logs.add("WARNING", f"The patch lacks {', '.join(result['unknown'])}: skipped")

        def listed(presets: list[dict[str, Any]]) -> None:
            name = next((preset["name"] for preset in presets if preset.get("slot") == slot), None)
            if name is None:
                self.logs.add("WARNING", f"No preset is in slot {slot}")
            else:
                self.send("preset.load", on_result=loaded, name=name)

        self.send("preset.list", on_result=listed)

    def action_list(self, what: str) -> None:
        """Log the output of ``oblique list-<what>``."""

        def run() -> None:
            command = [sys.executable, "-m", "oblique.cli", f"list-{what}"]
            try:
                done = subprocess.run(command, capture_output=True, text=True, timeout=30)
            except (OSError, subprocess.TimeoutExpired) as exc:
                self.logs.add("ERROR", f"list-{what}: {exc}")
                return
            for line in (done.stdout if done.returncode == 0 else done.stderr).rstrip().split("\n"):
                self.logs.add("INFO" if done.returncode == 0 else "ERROR", line)

        self.run_worker(run, thread=True)

    # -- What comes from the show ---------------------------------------------

    async def _tick(self) -> None:
        if self._owner is not None and os.getppid() != self._owner:
            self.exit()
            return
        while self.link.inbox:
            item = self.link.inbox.popleft()
            try:
                await self._take(item)
            except Exception as exc:  # whatever a show sends, the panel stays
                self.logs.add("ERROR", f"The panel could not use a message: {type(exc).__name__}: {exc}")
        if self.logs.take(time.monotonic()):
            self._log_panel.show_lines(self.logs.shown)
        self._save_log()
        self._show_status()

    def _show_status(self) -> None:
        line = status_line(self.state)
        if line.markup != self._status_shown:  # unchanged, it need not be drawn again
            self._status_shown = line.markup
            self._status_line.update(line)

    async def _take(self, item: Any) -> None:
        if isinstance(item, Event):
            await self._take_event(item.name, item.data)
        elif isinstance(item, Answer):
            await self._take_answer(item)
        elif isinstance(item, Connected):
            self.state = PanelState(connected=True, seen=True)
            self.sub_title = f"{item.hello.get('patch')} (pid {item.hello.get('pid')})"
            self._charts.clear()
            self._listing = self._list_again = False
            self._list_params()
        elif isinstance(item, Disconnected):
            self.state.connected = False
            self.state.telemetry = {}
            self.state.status = {}
            self.logs.add("WARNING", "disconnected")
            if self._quitting:
                self.exit()

    def _take_journal(self, entry: dict[str, Any]) -> None:
        """Say what the agent did. The artist knows what they did."""
        if entry.get("by") == "agent" and entry.get("text"):
            self.logs.add("INFO", f"Agent, {entry.get('kind')}: {entry['text']}")

    async def _take_event(self, name: str, data: dict[str, Any]) -> None:  # noqa: C901
        if name == "telemetry":
            self.state.telemetry = data
        elif name == "param_changed":
            for key, value in data.get("values", {}).items():
                self._set_bar(key, value)
        elif name == "params_list_changed":
            self._list_params()
        elif name == "status":
            self.state.status.update(data)
            if data.get("error"):
                self.state.error, self.state.error_over = data["error"], False
            elif "error" in data:
                self.state.error_over = True
        elif name == "error":
            self.state.error, self.state.error_over = data, False
        elif name == "journal":
            self._take_journal(data)
        elif name == "chart":
            self._charts.add_point(str(data.get("channel")), number(data.get("value"), 0.0))

    async def _take_answer(self, answer: Answer) -> None:
        if answer.method == "params.list":
            self._listing = False
            if self._list_again:
                self._list_again = False
                self._list_params()
        if answer.error is not None:
            if not (self._quitting and answer.error.code == "SESSION_LOST"):
                self.state.error, self.state.error_over = answer.error.to_dict(), False
                self.logs.add("ERROR", f"{answer.method}: {answer.error.code}: {answer.error.message}")
        elif answer.method == "params.list":
            await self.show_params(answer.result)
        elif answer.on_result is not None:
            answer.on_result(answer.result)

    def _list_params(self) -> None:
        # One request at a time. Answers and events come over different threads, so a change that
        # arrives meanwhile may or may not be in the answer: ask once more.
        if self._listing:
            self._list_again = True
        else:
            self._listing = True
            self.send("params.list")

    # -- Sliders --------------------------------------------------------------

    def _set_bar(self, key: str, value: Any) -> None:
        """Show a value that came from the show, unless the slider is being moved."""
        found = self._sliders.query(f"#{widget_id(key)}")
        if found and not (found.first(ParamBar).dragging or self.link.waiting(key)):
            found.first(ParamBar).set_value(value)

    async def show_params(self, entries: list[dict[str, Any]]) -> None:
        """Make the sliders match *entries*, the result of ``params.list``."""
        self.params = [entry for entry in entries if entry.get("shown") or self._show_all]
        layout = [
            tuple(entry.get(name) for name in ("key", "group", "min", "max", "step", "kind", "bound"))
            for entry in self.params
        ]
        if layout == self._layout:
            for entry in self.params:
                self._set_bar(str(entry["key"]), entry.get("value"))
            return
        widgets = self._make_sliders()
        area = self._sliders
        focused = self.focused_key
        with self.batch_update():
            await area.remove_children()
            await area.mount_all(widgets)
        self._layout = layout
        if self._filter:
            self._apply_filter(self._filter)
        if focused is not None and (found := self._sliders.query(f"#{widget_id(focused)}")):
            found.first().focus()
        elif not isinstance(self.focused, Input):
            self._focus_a_slider()

    def _make_sliders(self) -> list[Static]:
        """A header per group and a slider per value of :attr:`params`."""
        groups: dict[str, list[dict[str, Any]]] = {}
        for entry in self.params:
            groups.setdefault(str(entry.get("group")), []).append(entry)
        if "master" in groups:  # last, so that it does not take the focus, where a stray arrow dims the show
            groups["master"] = groups.pop("master")
        widgets: list[Static] = []
        for group, members in groups.items():
            widgets.append(GroupHeader(group))
            for entry in members:
                try:
                    widgets.append(ParamBar(entry))
                except Exception as exc:
                    self.logs.add("ERROR", f"No slider for {entry.get('key')!r}: {exc}")
        return widgets

    def _apply_filter(self, text: str) -> None:
        self._filter = text
        wanted = text.casefold()
        header, seen = None, False
        for widget in self._sliders.children:
            if isinstance(widget, GroupHeader):
                if header is not None:
                    header.display = seen
                header, seen = widget, False
            elif isinstance(widget, ParamBar):
                widget.display = wanted in widget.key.casefold()
                seen = seen or widget.display
        if header is not None:
            header.display = seen

    def _focus_a_slider(self) -> None:
        for bar in self._sliders.query(ParamBar):
            if bar.display:
                bar.focus()
                return

    def _save_log(self) -> None:
        lines = self.logs.unsaved()
        if self._log_file is None or not lines:
            return
        try:
            with open(self._log_file, "a", encoding="utf-8", errors="replace") as file:
                file.writelines(lines)
        except OSError:
            self._log_file = None


def run_panel(session: str = "latest") -> None:
    """``oblique panel``: attach to the show with process id *session*, or to the one started last.

    Raises :class:`~oblique.core.errors.ObliqueError` with ``SESSION_NOT_FOUND`` for a process id
    that has no show. Without one, the panel waits for a show.
    """
    pid = None
    if session != "latest":
        if not session.isdecimal():
            raise ObliqueError("USAGE_ERROR", f"--session takes a process id or 'latest', got '{session}'.")
        pid = find_session(session).pid
    ControlTUI(pid).run()
