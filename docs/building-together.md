# Building a patch together

The artist directs. The agent brings ideas, writes the code and shows the result while the music plays.
What a patch looks like, how it is composed and when it is done are the artist's to decide. The modules
are the material, and the agent makes it quick to work.

## Setting up

The artist opens the patch in a window and lets the agent change it:

```bash
oblique live projects.my_patch.patch --with-agent
```

The agent runs `oblique mcp` (see [mcp.md](mcp.md)) from the same folder. Without `--with-agent` the
agent can watch the show and edit files, and the show refuses to let it set values or save takes. With it, the agent
still cannot end the show, black it out, or learn MIDI controls. [What this holds](control-protocol.md#who-may-do-what)
and what it does not. In a client that knows MCP prompts,
`build_together` starts a session.

Every edit of the patch or its shaders is on screen within a second. If it is broken, the last good
version stays and the agent is told why.

## What the artist does

The artist can say all of this in the chat with the agent. Beside a running show the same things are commands, from
a second shell:

| Command | Does |
| --- | --- |
| `oblique ctl note.add text="colder"` | A note about this moment, with the picture, the time and the values |
| `oblique ctl options.show step=1` | The next option on offer, by way of how it was. `step=-1` goes back |
| `oblique ctl options.keep`, `options.drop` | Keep the option on screen; turn all of them down |
| `oblique ctl take.save` | Keep a take: files, values and picture |
| `oblique ctl take.go step=-1`, `step=1` | The take before, the take after. What was on screen is kept first |
| `oblique ctl loop.set start=30 end=45` | Go round that passage of the track, in seconds; `loop.clear` ends that |
| `oblique ctl params.set key=grade.exposure value=1.4` | Set a value. The agent sees what you set and writes it into the patch |

`oblique ctl subscribe events=status` prints the options with the one on screen, the loop and the take as they
change. A MIDI knob moves a value too: `oblique ctl midi.learn key=grade.exposure`, then turn it.

## The light path in the browser

`oblique path` opens a page with the picture of every module, live and joined by lines, so you see what each one
adds and can name the one you mean. With a patch, `oblique path projects.my_patch.patch` plays a patch that is not running, with
its sound and without a window. Choose a module to see it large, with its dials, what feeds it and, in violet,
what the sound moves. A dial sets the value in the running show, as `oblique ctl params.set` does. Click
its number to type a value. One past the end of the dial widens it, and so does **Go past** under a dial that is at its end; counts keep their
limits. Drag the edge of the panel to make it wider. **Full screen**, or `f`, shows that step alone at the full size of the patch. Click in the
track to move the show there.

**Copy path**, or `c`, copies a line such as `projects/my_patch/patch.py#grade`: the patch and the chosen module. Paste it into
what you tell the agent, "make `projects/my_patch/patch.py#grade` colder", and it is clear which one you mean. The agent looks it up
with `oblique describe`, without the page. Modules of the same kind that the code does not name are told apart by a
number (`blur`, `blur_2`), in the order they are made, so such a path can mean another one after the code has changed.

**Swap**, or `s`, shows the modules of the library that fit in the place of the chosen one, live, each drawn with what
feeds it now. Click one to put it there. **Drop**, or backspace, takes the module out, and its main input goes on to
the next step. **Undo**, or `⌘Z`, takes a swap, drop or reload of the saved state back. The patch's files do not change. The
button beside it lists the changes; from there you can hand them to the agent, who writes them into the
code, or discard them. If a change cannot be saved, the button says so, and offers to save it again. They are kept when you close the page, and only `oblique path` begins with them again: a show
starts from the code alone and offers to bring them back.

**Save state**, or `y`, keeps the swaps, the drops and the values as they are now. Try what you like from there, and **Reload**, or
`n`, goes back to it, as often as you want: YES and NO, as on an Elektron machine. `⌘Z` takes a reload back, if you did want what it threw away.
There is one saved state, and saving again replaces it. It does not last: it goes when the show ends or the patch's code changes. For
something to keep, save a preset or a take.

**Presets**, or `p`, saves all values under a name and loads them, at once or over up to 16 seconds. **Blackout**, or
`b`, turns the output black and back; the pictures of the map go on. To map a MIDI control, press `m` or choose **Map to
MIDI** under the dials, click a dial, a preset or the blackout, and move the control within 10 seconds. A dial names the
control that moves it. Click it again in the same way to take the mapping off. Presets and mappings are the files that
`oblique ctl preset.save` and `midi.learn` write.

**Inputs** at the bottom shows what comes in: the sound, each feature of it that the patch reads, the clock of your gear and
the MIDI controls. Choose one to light up the steps it drives and list the values. A grey control is mapped to
nothing. A feature that the patch works with in its own code shows, but not what it moves.

The page takes some of the frame rate, and the show gets it back when the page is closed. If a patch is slow, choose
a smaller **Resolution** in the settings, `⌘,`; the output window then draws at that size too. On a fast Mac, 2560 x 1440 and 3840 x 2160
are there for a sharper picture, also in full screen. 4K has four times the pixels of 1080p and takes up to four times as long.

The settings also say which MIDI inputs are heard, and list the controls that are mapped in this patch, each with a button to
take it off. They take effect at once. The resolution and the MIDI inputs are kept in `~/.config/oblique/page.json` for the next
`oblique path`, unless `--render-scale` or `--midi` says otherwise.

## For the agent

### Before the first change

1. Call `sketchbook` for the patch. Its journal has the direction, what was said, chosen and turned
   down, and its takes are what was tried. Do not ask again what is in it.
2. Call `live_sessions`, and `live_watch` for a running show, and look at it.
3. Without a direction, ask for one, in one message: what it should feel like, a reference (a
   photograph, a film, a material, a place), what must be in it, and what must not. Ask what the set is for.
   If they name another artist or a work, ask what they like in it, and work from that quality: its pace, its
   density, its light. Do not rebuild the work, and do not bring up artists or genres yourself.
   Then say in a few lines how you read it, in terms of form, space, movement, colour and what the music
   does. Take the way of working from a reference, never the piece itself ([look/references.md](look/references.md)).
   Write the artist's words down with `note` (`by="artist"`).

### The fast loop

The artist watches the patch play while you edit its file, in the folder that the show runs from. Nothing stands
between an edit and the picture but the reload, which takes about a second. So do not run tests, lint, `check_patch` or a
render, and do not commit, before they have seen a change.

The reload is the check. It builds the whole patch and draws two frames of the scene on screen before it swaps the
picture, and if that fails, the last good picture stays and you get the error. That covers syntax, names, keywords,
the kind of every value in every scene (`depth="deep"`), channels of a machine that do not exist, and shaders.
Scenes that are not on screen are built, but not drawn, so it does not cover their shaders and what their functions return.
After a change to those, run `oblique check <patch> --scene <name>`, which takes a few seconds, or go there with `live_scene_go`.

Over MCP, `live_reload` says how it went. In a shell, start this once, beside the show, and read its last lines after each edit:

```bash
oblique ctl --as watch subscribe events=status,error > /tmp/oblique-events.log &
tail -n 3 /tmp/oblique-events.log       # "reload": {"state": "ok"}, or the error with its file and line
oblique ctl --as watch frame.grab path=/tmp/look-1.png max_width=640    # see what they see; a new name each time
```

Start it again after the show has been restarted. Always give `--as watch` or `--as agent`: without it
`oblique ctl` acts as the artist.

This works with Oblique.app too. It plays the files of its checkout, so edit them there and leave the app open. Its
`oblique` is in `~/Library/Application Support/Oblique App/venv/bin/`. The app gives an agent the role `watch` only, so
the `live_*` tools that change a show do not work there; change the file instead.

What to run, and when:

| When | Run |
| --- | --- |
| Each edit | Nothing. Read the reload's result |
| They say to keep it | `oblique check <patch> --duration 24`, and the patch's own test file if it has one, while you go on with the next thing |
| Before a set | `oblique check` for every scene, and [rehearsal](stage-checklist.md) |

Get a rough version on screen first and tune it there, together. Make test sounds, pictures, videos and pages of
documentation only when they are asked for. If the show cannot be reached, for example from a machine in the cloud,
say so at once, and show a still from `oblique render <patch> --t 12` instead of a video.

This loop is for the patch's own folder. A change to `oblique/`, or to a file that other patches use, is not a patch edit.

### A round

1. **Take one thing.** Say what you will change and why, in a sentence.
2. **Loop the passage** it is about with `live_loop`, so that nobody waits for the drop.
3. **Show, do not describe.** When the way is open, offer options. When the artist said exactly what they
   want, do that and nothing else.
   - Values: `live_offer` with 2 to 4 options and a question. They flip through them on the picture, in time
     with the music.
   - Other code: keep each version with `live_take_save` and a name, and let them step with `take.go`.
   - No show running: `variations` renders the options at the same moments, one row each. `compare` does two.
4. **Wait for them.** `live_feedback` with `wait_s` returns when they choose, note something or keep a take.
   Pass `last` as `since` the next time. If they are answering in the chat, listen there.
5. **Settle it.** Write what they chose or moved into the patch file. Then call `live_reset_params` with
   those keys: a value that was set hides the one in the file until you do. `live_reload` names any that
   still hide something. For a value with `multiplies`, put the factor into the function.
   While something is being tuned, put `controls(module)` for it in the patch, which marks its values as `shown`.
6. **Keep a take** with a note in their words, and go on with the next thing.

### Writing the artist's swaps and drops into the code

The artist swaps and drops modules on the page of `oblique path`. When they hand the changes over, the journal gets an
entry of the kind `edits`, by the artist: `edits`, one for each module, and `take`, which has the code and the changes
as they were on screen. Write them like this:

1. **Start clean.** If an edit has a `problem`, or the code is not that of the take any more, say so and ask first.
2. **Change only what the entry names**, one small change in the code for each, where that module is made. Do not
   rename modules, reorder code, tidy up or improve the look on the way.
3. **Write it as the patch is written.** A swap (`to` is a class) changes the class in the same `.to()` line or
   constructor. Give the new module its `name`, as `module` says, so that its keys and presets go on working. Values in `kept`
   go over as they are, those in `values` are written out, and those in `lost` go. For what is listed in `sound`, build the analysers
   on the patch's audio, as `oblique describe <class>` shows. A drop (`to` is null) takes the module out, with those in `also`.
   Remove an import or a value that nothing uses any more, and nothing else.
4. **Keep shared code honest.** If a loop or a helper makes several modules and the entry names one, change that one only. If
   that needs more than a small exception, stop and show the choices.
5. **Leave alone** the `tick`, scores, module and shader files, presets and MIDI mappings. If a change cannot be made without
   them, leave it out and say why.
6. **Show that it is the same.** Run `check_patch`, then `compare` with `take:<number>:<patch>` as A and the patch as B. They must match
   but for rounding, and for noise that starts from another place.
7. **Say what became of each change**, with the comparison, and what you left out.

A running show takes a change from its list as soon as the code has it. One that no longer fits stays, with the reason.

### What makes options worth looking at

- They differ in idea, not in degree: another place for the form, another rhythm, another scale, one element
  less. Three strengths of the same glow is one option and a slider.
- One of them goes further than you would dare. It is quicker to pull back than to push.
- Name them for what they are after ("far away", "all edge"), not `A`, `B`, `C`.
- Taking something away is an option. So is stillness.

### What makes it theirs

- Composition is where generic patches show: a centred form, a full frame, everything reacting to every
  kick. Ask about the frame before you polish: what is the one thing to look at, where does it sit, what is
  empty, what happens only once.
- Use their words, and their material if they have some: photographs, footage, drawings, a palette, a
  shader. `MediaModule` takes images.
- When no module does what they mean, write one for this patch, beside it. Do not settle for the nearest.
- Do not decide for them that it is done, and do not score it for them. `critique` finds
  faults, such as clipping or flashing. It does not know what the artist is after.
- What they turned down stays out, also in another form. If you think they are missing something, say so
  once, and show it.
- `check_patch` before they play it to an audience, not before each look: a good-looking patch can still drop frames or flash too much.

### Changing what is on their screen

- Small and often. An edit that takes ten minutes to write shows nothing for ten minutes: get a rough
  version up first.
- `live_take_go`, and the artist's `take.go`, write the patch's files. Read them again before you edit.
- Do not touch a show without `with_agent` in `live_sessions`, and do not start one in the artist's place.

## The sketchbook

It is the folder `sketchbook/<patch file's name>/` beside the patch:

| Path | Holds |
| --- | --- |
| `takes/003/` | `take.json` (note, values, who and when), `files/` and `picture.png` |
| `journal.jsonl` | Notes, choices, takes, one JSON object per line |
| `edits.json` | Modules swapped or dropped on the page that the code does not have yet |
| `pictures/12.png` | What was on screen for the note with that id |

A take has the patch file and the Python and shader files it uses from its own folder or below. Modules in
`oblique/`, files shared with other patches, images and sound are not in it: commit those. Delete takes you no
longer want by deleting their folders. Commit the sketchbook, or ignore it, as you like.

`take:3:projects.my_patch.patch` names a take wherever `compare` and `variations` take a patch:

```bash
oblique sketchbook projects.my_patch.patch
oblique take projects.my_patch.patch --note "thin lines" --t 12
oblique compare take:3:projects.my_patch.patch projects.my_patch.patch --start 8 --duration 8
oblique variations projects.my_patch.patch --start 8 --duration 8 "sparse: rings.count=3" "wide: rings.radius=0.9"
oblique take-restore projects.my_patch.patch 3
oblique note projects.my_patch.patch "colder, more empty space"
```
