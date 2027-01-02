# Control protocol

Every `oblique live` opens a socket that local programs of the same user can
connect to, to read and steer the show. `--no-control` turns it off. There is no network listener.

The light path page (`oblique path`) is a client like any other. From a
shell, `oblique ctl` speaks it, as the artist unless you add `--as agent` or `--as watch`; an MCP client has the [`live_*` tools](mcp.md#running-shows). From Python, `oblique.control.client.ControlClient` does:

```bash
oblique ctl --list
oblique ctl params.set key=grade.exposure value=1.4 ramp_s=2
oblique ctl frame.grab path=now.png --session 4711
oblique ctl subscribe events=status,error      # prints events until interrupted
```

```python
from oblique.control.client import ControlClient

with ControlClient.connect(role="artist") as show:  # the show started last, or connect(4711, role=...)
    show.call("params.set", key="grade.exposure", value=1.4)
    show.call("subscribe", events=["status"])
    for event in show.events():
        print(event.name, event.data)
```

`oblique ctl` reads each `key=value` as JSON if the value is valid JSON, else as text. For the text `1`,
give `name='"1"'`. With `--json` it prints `{"ok": true, "result": ..., "warnings": []}`, or the error.

## Sessions

The files are in `~/.oblique/run/` (mode 0700). `$OBLIQUE_RUN_DIR` replaces the folder.

| File | Holds |
|---|---|
| `<pid>.sock` | The Unix domain socket (mode 0600) of the show with that process id |
| `<pid>.artist` | The key (mode 0600) that lets a connection do everything |
| `<pid>.agent` | The key (mode 0600) for what an agent may do. Only there with `--with-agent` |
| `<pid>.json` | `pid`, `patch`, `started` (seconds since 1970), `socket` (path), `protocol` (1) and `agent` (`true` for `--with-agent`: the artist lets an agent change the show) |

The description appears once the socket accepts connections, and all of them go when the show ends. The files of
a process that is gone are removed when the next show starts or the shows are listed.

## Who may do what

A connection has a role, and the show refuses what the role does not allow with `LIVE_CONTROL_DISABLED`. It
starts as `watch`. [`hello`](#hello) with one of the show's keys changes that.

| Role | May call | Who takes it |
|---|---|---|
| `watch` | `hello`, `subscribe`, `params.list`, `stats.get` (without `profile`), `frame.grab`, `path.get`, `journal.list`, `machine.list`, `midi.list`, `preset.list`, `scene.list`, `take.list` | Any connection; `ControlClient.connect()` |
| `agent` | Also `params.set`, `params.reset`, `reload`, `scene.go`, `preset.load`, `take.save`, `take.go`, `options.offer`, `loop.set`, `loop.clear` and `profile` | `oblique mcp` on a show opened with `--with-agent`; `oblique ctl --as agent` |
| `artist` | Everything, such as `quit`, `panic`, `blackout`, `preset.save` and `midi.learn` | `oblique ctl`, the page of `oblique path`; `oblique mcp --allow-live-control` |

A method that is in none of these lists is the artist's. With `frame.grab`, only the artist's connection replaces
a file or makes a folder. Takes of an agent's connection are always signed `agent`.

**What this holds, and what it does not.** It keeps a program from changing a show because it happened to connect,
and keeps an agent that uses the MCP server to what you opened to it. It is not a wall between programs of the same
user: the keys are files that you can read, so any program that runs as you, outside a sandbox, can read
`<pid>.artist` and act as you. It could also edit the patch or end the process without the socket. An agent with a
shell can run `oblique ctl` in the same way. To hold such an agent, run it in a sandbox or as another user, without
access to `~/.oblique/run`, or start the show with `--no-control`.

## Messages

One JSON object per line, UTF-8, at most 1,000,000 bytes per line. NaN and infinity are not allowed;
the show sends `null` for them.

```json
{"id": 7, "method": "params.set", "params": {"key": "umbra.intensity", "value": 0.8}}
{"id": 7, "ok": true, "result": {"key": "umbra.intensity", "value": 0.8}}
{"id": 8, "ok": false, "error": {"code": "PARAM_UNKNOWN", "message": "...", "hint": "...", "file": null, "line": null, "details": {}}}
{"event": "telemetry", "data": {"fps": 60.0, "frame_ms_p99": 9.1}}
```

- `id` is anything the client chooses. The answer carries it. Answers to slow methods (`frame.grab`) may
  come after those of later requests.
- `params` may be left out. A result with nothing to say is `{}`.
- Requests are applied between two frames, so an answer takes up to a frame, or longer while a patch
  reloads.
- The show never waits for a client. One that does not read loses the oldest telemetry
  first, then the oldest other events; at most 256 messages wait for it. One with 64 unanswered requests is
  not read from until some are answered.

Error codes of the protocol itself; methods add those of the tools, such as `PARAM_UNKNOWN`:

| Code | Meaning |
|---|---|
| `BAD_REQUEST` | The line is not a request. After one that is too long, the show closes the connection |
| `METHOD_UNKNOWN` | No such method |
| `METHOD_NOT_AVAILABLE` | The protocol has the method, and this show does not |
| `USAGE_ERROR` | A parameter is missing, unknown or of the wrong kind |
| `LIVE_CONTROL_DISABLED` | The connection's [role](#who-may-do-what) does not allow this, or the key is wrong |
| `INTERNAL` | The method failed; the show's log says more |

`ControlClient` raises these as `ObliqueError`, and `SESSION_NOT_FOUND` or `SESSION_LOST` when there is no
show, the connection ends or no answer comes in time.

## Methods

### `hello`

Optional `key`, the content of one of the show's key files, which gives the connection its
[role](#who-may-do-what). Returns `protocol` (1), `version` (of Oblique), `patch`, `pid`, `size` (width and height
drawn, in pixels), `fps` (the target; telemetry has the measured rate) `agent` (whether the show was
started with `--with-agent`) and `role` (what this connection may do).

### `subscribe`

`events`: list of [event](#events) names. From then on the client gets these events and no others; an
empty list ends them all. Returns nothing.

### `params.list`

No parameters. Returns a list with one object per value:

| Field | Meaning |
|---|---|
| `key` | What `params.set` takes |
| `module`, `field` | The module, or the group of a slider, and the name in it |
| `kind` | `float`, `int` or `bool` |
| `value`, `default`, `min`, `max` | Numbers |
| `step`, `unit`, `doc` | `step` may be `null`, the others empty |
| `bound` | The patch computes it for every frame, and the value multiplies that; 1 leaves it alone |
| `set` | Whether the value was set from outside, and so hides the one in the patch file |
| `widens` | Whether `params.widen` may take the value past its range |
| `group`, `shown` | Heading for a control surface, and whether the patch asked for it with `controls()` or `slider()` |

### `params.set`

`key`, `value` (a number) and optional `ramp_s` (seconds, default 0). Returns `key` and `value`, the
value applied: moved into the range and, for an `int` or `bool`, rounded.

With `ramp_s` the value moves there linearly in patch time, and the target is returned. An `int` or `bool`
switches halfway. Setting the value again, by any means, ends the ramp.

### `params.reset`

`keys`, a list. Takes back what was set, so that the patch's own values count again. Returns `values`, those
values by key. An unknown key changes nothing.

### `params.widen`

`key` and `to`, a number. Widens the range of a value until `to` is in it, so that `params.set`, a knob and a morph can go
there, and returns `key`, `min` and `max`. The value itself stays. A reload keeps the wider range, `params.reset` of the key takes it
back, and a preset or take with a value beyond the range widens it again. Counts and switches (`widens` is false) keep their limits:
`PARAM_OUT_OF_RANGE`.

### `reload`

No parameters. Loads the patch file, what it imports and changed shaders again, whether or not files are being watched.
Returns nothing: the outcome is in the `reload` entry of the [`status`](#status) event and, for a failure, an
[`error`](#error) event.

### `frame.grab`

Optional `path` (ends in `.png`; `oblique ctl` takes it from the shell's folder, the socket from the
show's) and `max_width` in pixels. Writes the last good picture as a PNG and returns `path` (absolute),
`width`, `height` and `t` (its patch time). Without `path` it goes into a new folder under `.oblique/out/grab/` where the show
was started. The artist's connection replaces an existing file; any other needs a new name in a folder that exists.

### `stats.get`

Optional `profile` (`true` or `false`) turns the profiler on or off; it is off at first. Returns:

| Field | Holds |
|---|---|
| `telemetry` | The same as the [`telemetry`](#telemetry) event |
| `frame` | `FrameStats` of the last frame: `frame_ms`, `tick_ms`, `render_ms`, `interval_p50_ms`, `interval_p99_ms`, `dropped`, `audio_lag_ms`. `null` before the first |
| `profiler` | `enabled`, and what `oblique profile` measures over the last 600 frames: `passes`, `cpu`, `frame_ms`, `texture_bytes`, `renderer` |
| `audio` | `state` (`none`, `ok`, `lost` or `ended`), `source` (name or `null`), `live` (a device), `playing`, `output_latency_ms`, `av_offset_ms`, `overflows` (input blocks before which samples were lost; not a loss of the device) |

### `quit`

No parameters. Ends the show before the next frame. Returns nothing.

### `machine.list`

No parameters. The Elektron machines that the patch listens to, with [`elektron()`](elektron.md#tracks-by-name) or after
[`machine.use`](#machineuse), usually none or one. Each has `machine` (such as `tonverk`), `label`, `device` (the name of its sound device), `state` and `channels`:
`name`, `label` (Elektron's), `kind` (`main`, `track`, `bus`, `fx` or `input`), `names` (those that the patch gave it) and
`level` (loudness now, 0 to 1 of full scale). `machine` is `null` and `channels` empty while it is not known which one it is.
`state` is `ok`, `waiting` (not plugged in), `partial` (it does not send all its channels) or `stand-in` (another sound
is used, with `--audio`).

### `machine.use`

`name`, such as `tonverk`, or `null`. Puts that Elektron machine in the place of every sound input of the patch, and builds
the patch again with it between two frames; values and trails stay. An input that asks for no channels hears the main mix,
and `elektron()` its channels by name. With `null` the patch has its own sound back, or what `--audio` gave it. Returns
`machine`. A machine that is not plugged in is waited for. If the patch cannot be built with it, or has no sound input,
that is the error and nothing changes. The patch's files are not touched, and the next show starts with its own sound.

### `midi.list`

No parameters. Returns `devices` (names of the open inputs, chosen with `--midi`), `mappings`, `learning`
(the target being learned, else `null`) and `actions` (names that can be mapped).

A mapping binds one control: `device`, `channel` (from 0) and `cc`, `note` or `program`. It has either `key`, `min`,
`max` and `pickup`, or `action` and `args`. `source` is `patch` for a `midi_map()` of the patch, whose
`device` and `channel` are `null` (any), and `file` for one that was learned. Learned mappings are kept in
`midi.json` beside the patch (`"version": 1`, the same fields) and override the patch's.

### `midi.inputs`

Optional `wanted`: `all`, `none` or part of an input's name, as `--midi` takes. The inputs that match are opened and the
others closed, until the show ends. Returns `wanted` as it is now and `available`, the names of every input that the
system lists.

### `midi.learn`

`key` (a value), or `action` with optional `args` (an object). The next control moved within 10 seconds is
bound, in place of the target's earlier one. A value takes a controller (CC); an action takes a note, a
program change, or a CC pressed to 64 or more. Optional for a value: `min` and `max` (default: the value's range; `min` above
`max` turns the knob round) and `pickup` (default `true`: the knob takes effect once it reaches or passes
the value, so that nothing jumps). Returns `learning` and `timeout_s` at once; the outcome is in the `midi`
entry of the [`status`](#status) event.

```bash
oblique ctl midi.learn key=grade.exposure
oblique ctl midi.learn action=preset.load args='{"name": "drop"}'
```

### `midi.cancel`

No parameters. Stops waiting for a control. Returns `cancelled`, false if nothing was being learned.

### `midi.unmap`

`key`, or `action` with optional `args` (without them, every mapping of the action). Returns `removed`, the
number of mappings dropped. A removed default of the patch stays removed, as `midi.json` records it.

### Presets

A preset is a set of values saved as `presets/<name>.json` beside the patch file:

```json
{"version": 1, "patch": "patch.py", "created": "2026-05-01T20:15:00+00:00", "slot": null,
 "values": {"grade.exposure": 1.4}, "untouched": []}
```

`values` holds what a load sets. A saved preset has every value of the patch, and `untouched` lists the
keys that nothing had set: a load leaves such a key to the patch as long as nothing has set it, so a
value the patch animates is not frozen. A file written by hand needs `version` and `values` alone.

Errors: `PRESET_NOT_FOUND`, and `PRESET_INVALID` for a name, slot or file that cannot be used.

### `preset.list`

No parameters. Returns the presets of this patch, by slot and then by name: `name`, `slot` (1 to 9 or
`null`), `created` and `path`. Presets saved by another patch in the same folder are left out.

### `preset.save`

`name` (no slash, no leading dot, at most 100 characters) and optional `slot` (1 to 9). Saves the values
as they are now, replacing a preset of that name. Returns `name`, `slot` and `path`. A slot moves to this
preset from any other; without `slot`, a preset that is replaced keeps its own.

### `preset.load`

`name` and optional `morph_s` (seconds, default 0). Returns `name` and `unknown`, the keys of the preset
that the patch lacks, which are skipped. Ranges are widened for the numbers, and counts are moved into theirs. With `morph_s` every value
moves there linearly in patch time, and an `int` or `bool` switches halfway; another load starts from
where the values are then. The values that change come as [`param_changed`](#param_changed) events, also
to the client that asked. The action `preset.load` does the same, for MIDI, with the same
parameters: `run_action("preset.load", name="warm", morph_s=2)`.

### Scenes

A patch with scenes has several looks, and shows one of them or fades from one to another. The
light path page has a list of them.

#### `scene.list`

No parameters. Returns the scenes in the patch's order, each with `name`, `preset` and `fade_s` (both
`null` if the scene has none), `patterns` (the [patterns](elektron.md) that bring it up, such as `A02`)
and `current`, which is true for the one shown or on its way. A patch without scenes gives an empty list.

#### `scene.go`

`name`, optional `fade_s` (seconds of patch time; default the scene's own, else 1; 0 switches at once)
and `curve` (`smooth`, the default, or `linear`). Returns `name`. The fade starts with the next frame,
and the scene's preset morphs over it. Asking for the scene shown or on its way does nothing. A fade
that is interrupted turns back, or for a third scene goes on from the picture as it was. The action
`scene.go` does the same, for MIDI: `run_action("scene.go", name="drop")`.

Errors: `SCENE_NOT_FOUND`, which lists the scenes; `PRESET_NOT_FOUND` or `PRESET_INVALID` for the
scene's preset, and then the scene does not change; `USAGE_ERROR`.

### Blackout, freeze and panic

Between the last good picture and the screen sits the output stage. It multiplies the picture by the
value `master.level` (0 to 1, default 1; set it with `params.set`) and by the blackout. `frame.grab`
takes the picture before this stage, so neither shows in it, and a freeze does.

In the output window `b` is `blackout`, `f` is `freeze` and `ctrl+p` is `panic`.

#### `blackout`

Optional `on` (`true` or `false`; toggles when absent) and `fade_s` (seconds of patch time, default
0.15). Returns `blackout`, where it is heading. Releasing it returns to `master.level` as set.

#### `freeze`

Optional `on` (toggles when absent). Returns `frozen`. The picture stands still; the patch, the sound
and its analysis go on.

#### `panic`

No parameters. Blacks out at once, clears every trail and feedback buffer, ends a freeze and returns
to the initial scene. The sound goes on. The blackout stays until it is released. Returns `blackout`
and `frozen`.

### Moving in the track

`t` in patch time is the place in the track while a file plays. With a sound device all of these fail with
`USAGE_ERROR`, except `loop.clear`. Without sound they move patch time alone.

#### `pause`

`on` (`true` stops, `false` goes on, left out turns it over). The sound stops and the picture stays where it is, with
its values, its scene and the place in the track. Values, swaps, scenes and `seek` still work and are drawn at that
moment, without fades. A device is still listened to, and going on hears what it sends then. Returns `paused`. It is
an action too.

#### `seek`

`t` (seconds). The next frame is at `t`, and the sound goes on from there, also after the track has ended.
Returns `t`. Audio analysis warms up on the 2 seconds before; feedback trails go on. It is an action too.

#### `loop.set`

`start` and `end` (seconds, at least 0.5 apart). Goes round this passage, and to its start at once if the show
is outside it. Sound pauses for a moment at each turn. Returns both.

#### `loop.clear`

No parameters. The track goes on from where it is.

### Notes, takes and options

For an artist and an agent who build a patch together: see [building-together.md](building-together.md), also
for the files these write. `by` is `artist` (the default) or `agent`.

#### `note.mark`

No parameters. Holds on to the picture, time and values of now for a note that is still to be written.
Returns `mark` and `t`. Only the last mark is held.

#### `note.add`

`text`, optional `mark` and `by`. Writes a note about the marked moment, or about now, and its picture.
Returns the journal entry.

#### `journal.list`

Optional `since` (an entry's `id`). Returns the entries after it, the oldest first. Each has `id`, `kind`
(`note`, `kept`, `dropped`, `take`, `restored` or `edits`), `by`, `created`, `text`, and mostly `t`, `values` (those that
were set), `take` and `picture` (a path). `kept` has `question` and `chosen`, the option's values as kept.

#### `take.list`

No parameters. Returns the takes, the oldest first: `number`, `note`, `by`, `created`, `values`, `picture` and
`current`, true for the one that is on screen unchanged.

#### `take.save`

Optional `note` and `by`. Keeps the patch's files, the values that are set and a picture. Returns `number`,
`note`, `path` and `picture`.

#### `take.go`

`number`, or `step` (-1 for the take before, 1 for the one after), and optional `by`. Writes the take's files,
reloads, and sets its values in place of those set now. What was there is kept as a take first, unless it is
in one. Returns `number`, `note`, `saved` (the take just kept, or `null`) and `files` (those that changed). How
the reload went is in the [`status`](#status) event. Error: `TAKE_NOT_FOUND`.

#### `options.offer`

`options`, a list of 1 to 9 objects with `name` and `values` (keys and numbers), and optional `question`. The
picture stays as it is. Replaces an earlier offer. A bad key or number refuses all of it.

#### `options.show`

`name`, or `step` (1 or -1) to go round the options by way of how it was, or neither for how it was. Returns
`showing`, `null` for how it was. This and the two below fail with `OPTIONS_NOT_FOUND` without an offer.

#### `options.keep`

Optional `name` (default: the one on screen) and `by`. Ends the offer with its values set. Returns `kept` and
`values`.

#### `options.drop`

Optional `by`. Ends the offer with everything as it was. Returns `dropped`, the names.

### Light path

The pictures of the modules, for the page of `oblique path`. The show reads and copies them only while a
client is subscribed to [`path.frame`](#pathframe).

#### `path.get`

No parameters. Returns the path as it is now, `null` while nobody is subscribed: `version` (goes up when the
modules, their links or what moves them change), `patch` (its file; with `#` and the name of a step, the path that
`oblique describe` takes), `aspect` (width over height), `steps`, `trails` (names of the
steps that keep pictures from frame to frame), `audio` (the file that is playing, or `null`) and `live_audio`
(whether the sound comes in from a device). Each step comes after its inputs and the picture is last; it has the fields of a step of `oblique light-path --json`.

#### `path.choose`

`steps`, a list of names, and optional `alone` (default `false`). These steps are copied large: one, or those of
a stack laid over each other. An empty list is the last one. With `alone` the patch is drawn at its full size, or larger
if `path.scale` says so, and nothing else is copied. There is one choice for the show, whoever makes it. Returns both.

#### `path.scale`

Optional `scale` (0.1 to 2, and above 1 only up to 4096 pixels a side). Draws the patch, and so the output, at this
factor on its width and height: 2 is 4K for a patch of 1920x1080. It holds until the last
subscriber leaves; without it, at the size the show was started with. Returns `scale`. Trails begin again, as they
are kept for each size.

#### `path.open`

Optional `browser` (default `true`). Starts the server of the page, if it does not run yet, and opens the page.
Returns its `url`, which holds a secret. The server ends with the show.

### Swap and drop

Changes to the modules of the running patch. Its files stay as they are: the changes are kept in
`sketchbook/<patch>/edits.json` beside it until an agent writes them into the code or they are discarded, and are
made again after every reload. The changed patch is drawn off screen first; if that fails, the method fails with
`EDIT_NOT_POSSIBLE`, or the error of the patch, and nothing changes. If the show has a change that cannot be saved, the
method does not fail: the change can be undone like any other, and `unsaved` says what went wrong until a later save works. A module is named as in its keys.

All but `edit.choices` and `edit.hand` return the `edits` entry of [`status`](#status).

#### `edit.choices`

Optional `module`. Returns `module` and `choices`, the modules of the library that fit in its place: `name` and
`about`. While the light path is watched they are drawn with what feeds that module, one in each frame, in the sheet
`choices` of [`path.frame`](#pathframe). Without `module`, or after a change, that ends.

#### `edit.swap`

`module` and `to`, a class of the library. The new module has the same name and inputs, and the values that mean
the same in both.

#### `edit.drop`

`module`. Its main input takes its place. A module that has nothing to work on without it goes too.

#### `edit.undo`

No parameters. Takes the last change back, with the values that were set on a module that comes back. After
`edit.reload_state` it brings back all changes and values as they were before that.

#### `edit.redo`

No parameters. Makes the change again that was undone last.

#### `edit.discard`

No parameters. Shows the code alone. `edit.undo` brings the changes back.

#### `edit.resume`

No parameters. Makes the changes that an earlier show was left with. A show starts from the code alone, apart
from one that `oblique path <patch>` plays.

#### `edit.keep`

No parameters. Saves the changes again after that has failed, and fails with `IO_ERROR` if it still does not work.
Does nothing when they are saved. Every further change, and the end of the show, tries again too.

#### `edit.hand`

Optional `by`. Asks an agent to write the changes into the code: keeps a take, and adds an entry of the kind `edits`
to the journal, which has `take` and `edits`. Returns `take` and `entry`, its `id`.

#### `edit.save_state`

No parameters. Keeps the swaps, the drops and every value that is set, in place of the state saved before. There is one,
in memory: it goes with the show, and when a Python file of the patch changes. A [take](#takelist) lasts, and has the files.

#### `edit.reload_state`

No parameters. Goes back to that state, which stays saved, and stops ramps. Values that were set since are the patch's own again. The scene,
the place in the track, MIDI mappings and the blackout stay as they are. Fails with `EDIT_NOT_POSSIBLE` if none is saved.

## Events

### `telemetry`

Ten times a second: `frame` (number of the last one), `t` (its patch time), `fps` (measured over 60 frames),
`frame_ms_p50` and `frame_ms_p99` (between presented frames, over the last 600), `dropped` (frames that
stayed on screen too long, since the start), `draw_ms` (CPU time of the last frame), `audio_lag_ms` and
`memory_peak_mb`.

### `param_changed`

`values`: object of key and new value, for everything that was set since the last one, at most 20 times a
second. Changes by a client's own `params.set` are not sent back to it, except the steps of a ramp.

### `params_list_changed`

No data. Values came, went or have a new range, as after a reload: call `params.list` again.

### `status`

The entries of the show's state that changed. The first one after subscribing holds all there are:

| Entry | Value |
|---|---|
| `audio` | `none`, `ok`, `lost` or `ended`. `lost` while a sound device in use is gone; it is looked for once a second |
| `midi` | `state` (`none`, `ok` or `lost`), `lost` (names of inputs that were open and are gone, or the `--midi` name that matches none), `devices` (names of the open inputs), `learning` (the target, else `null`) and `outcome` of the last learn (`null` before one): `result` `learned` with the `mapping`, or `timeout` or `cancelled` with the target |
| `gear` | The sequencer that is followed: `device`, `bpm`, `playing`, `synced` (`false` once its clock no longer comes in) and `pattern` (the last program change, as `A01` to `H16`, or `null`). `bpm` and `device` are `null` without a clock. `null` before a clock or a program change |
| `machines` | The `machine` and `state` of each entry of [`machine.list`](#machinelist) |
| `plugged_in` | `machines`: the Elektron machines that are plugged in, looked up once a second, each with `name`, `label`, `device`, `inputs` (channels it sends now), `of` (all it has) and `tested`. `used`: the one that [`machine.use`](#machineuse) took, or `null` |
| `blackout` | `true` while blacked out or fading to it |
| `paused` | `true` while the show stands still after [`pause`](#pause) |
| `frozen` | `true` while the picture is frozen |
| `scene` | `name` (the scene shown or on its way) and `fading_from` (during a fade between two scenes, else `null`); `null` for a patch without scenes |
| `take` | `number` of the take on screen, or the one it was changed from (`null` if in none), and `changed` |
| `options` | `question`, `names` and `showing` (`null` for how it was) while options are on offer, else `null` |
| `edits` | `changes`, `undo` and `redo` (how many steps there are), `waiting` (changes of an earlier show that are not shown), `handed` (an agent was asked to write them) and `unsaved` (why the last change could not be saved, or `null`) and `state` (whether `edit.reload_state` has a state to go back to). Each change has `module`, `to` (`null`: dropped), `was` (the class in the code), `also` (modules that went with it), `kept` and `lost` (values and inputs that did and did not carry over), `values` (what else the new one starts from), `sound` (what it hears) and `problem` (why it is not shown, or `null`) |
| `loop` | `start` and `end`, or `null` |
| `reload` | `state` (`started`, `ok` or `failed`) and `ms` (how long the picture was held up, or `null`). Missing before the first reload |
| `error` | The last [`error`](#error), `null` once a good frame or reload has followed. Missing before the first |
| `drawing` | While the light path is watched: `size` (width and height drawn), `scale` (of the full size) and `most` (the largest `scale` that `path.scale` takes), else `null`. Missing before that |
| `display` | After the filled display is unplugged: `display` (`lost`), `monitor` (its name) and `fullscreen` (`false`). Missing before that |

### `error`

A failure of the patch to draw, once until a good frame, or of a reload: `code`, `message`, `hint`, `file`,
`line` and `details`.

### `log`

`level` (`DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`) and `message`, at most 10,000 characters. Every
message, whatever `--log-level` is.

### `journal`

An entry was added: what `journal.list` returns for it, without `picture`.

### `path.changed`

What [`path.get`](#pathget) returns, each time its `version` goes up. It comes before the frames of that version.

### `path.frame`

A frame that was drawn. A client that falls behind gets only the newest, and one is left out when packing
does not keep up. `version`, `frame`, `t`, `fps` (over the last second), `chosen` (names), `values` (those of a
single chosen step, by the name of the param), `inputs` and `sheets`. A sheet is one JPEG with pictures of the same size
in rows: `cell` (their width and height), `columns` and `jpeg` (base64). `chosen` has one picture and is in every
frame; `path`, one picture for each step or stack, and `members`, those of the stack that is chosen or holds the
chosen step, are in every second. `choices` comes while [`edit.choices`](#editchoices) has some.

`inputs` is what comes in: `sound` (`level`, and 32 `bands` from 40 Hz to 16 kHz, 0 to 1; `null` without audio),
`features` (those the patch read in this frame, each as one number; lists of hits become a flash at each hit),
`controls` (MIDI: every mapping with the last `value` received, 0 to 127, and its `age` in seconds, both `null`
if it has not moved; then up to 12 controls without a mapping that moved last), `gear` (`beat` and `bpm`, or `null`) and `machines`
(as [`machine.list`](#machinelist) gives them).
