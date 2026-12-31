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
what the sound moves. A dial sets the value in the running show, as `oblique ctl params.set` does. **Full screen**, or `f`, shows that step alone at the full size of the patch. Click in the
track to move the show there.

**Inputs** at the bottom shows what comes in: the sound, each feature of it that the patch reads, the clock of your gear and
the MIDI controls. Choose one to light up the steps it drives and list the values. A grey control is mapped to
nothing. A feature that the patch works with in its own code shows, but not what it moves.

The page takes some of the frame rate, and the show gets it back when the page is closed. If a patch is slow, choose
a smaller size at **Drawn at**; the output window then draws at that size too.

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
- `check_patch` before they play it: a good-looking patch can still drop frames or flash too much.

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
