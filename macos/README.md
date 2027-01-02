# Oblique.app

A small native Mac app that plays patches without the terminal: one window with the
[light path](../README.md#the-light-path), a list to open patches from, and a menu for the sound. It runs `oblique path`.

```bash
macos/build.sh         # everything: Python environment and app, into /Applications
macos/build.sh env     # after changing the dependencies
macos/build.sh app     # after changing Oblique.swift, Info.plist or the icon
macos/build.sh update  # get the newest version, as Oblique > Update Oblique does
```

It needs [uv](https://docs.astral.sh/uv/) and Apple's command line tools (`xcode-select --install`). The app runs the
code of this checkout, so the folder has to stay. Edits to a patch or shader show up while it plays.

## Behaviour

- It opens with the patch that played last, and plays at once. The first time, or when that patch is gone, it shows the home
  screen instead.
- The home screen is the falling light with the way back to the patch, **Open a patch**, **Settings** and the recent patches. The
  house in the bar, or Shift+Cmd+H, goes there. The patch stops meanwhile, and nothing that was changed is lost: Space, Escape or
  Cmd+[ goes back to it, and it plays on from there if it was playing. Its settings are those that
  need no open patch; the page of a patch has more, such as its MIDI mappings.
- While a patch starts, the icon fills the window and its light falls away. It stands still and grey when something went
  wrong, and always with macOS's Reduce Motion.
- There is one bar, with the window buttons in it, which also moves the window: **Home**, **Back**, the patch, and on the right what plays and changes it, with **Settings**
  (Cmd+,) last. Stop and the sound are at the bottom, beside the track. Each shows its key. The menu of the sound (`t`)
  is also under File in the menu bar, for when no patch plays.
- The patch's name, or Cmd+P, opens the list of patches: the recent ones, then all of `projects/` by folder. A few letters of a
  name or folder find one, and Return plays it. **Open…** (Cmd+O) plays any other file, or adds a folder of patches
  to the list, where the × beside its name takes it off again. **Open Recent** is under File.
- The pictures in the list are from `projects/stills/` until a patch has played for 8 seconds. Then its own is kept in
  `.oblique/stills/`.
- The sound menu replaces the patch's own sound by a test track or by a file of yours (Shift+Cmd+O).
- **Back**, or Cmd+[, returns to the module, input or patch before. A walk with the arrow keys
  is one step. Cmd+Up and Cmd+Down play the patch above or below in the list.
- Space stops and plays, and so does Cmd+. from anywhere. A patch that is stopped stays on the page with its last picture, where its
  values can still be changed, and plays on from there. Cmd+R loads the patch again. Menu shortcuts all use Command,
  so plain keys go to the page, and `?` lists them. They are few, and all in `ACTIONS` in
  [page.js](../oblique/path_ui/static/page.js).
- The patch, the sound, the resolution and the MIDI inputs stay as you chose them, from patch to patch and until the next time.
- Closing the window quits. The show ends with the app, even if the app crashes.
- **Update Oblique** follows the branch `rework` until that is gone, then `main`. It only moves forward: if changes of
  yours are in the way it stops and shows what git says. Then the app opens again.
- The app acts as the artist of its own show. An agent cannot change that show: for this use
  `oblique live --with-agent`.
- macOS may ask for access to Documents, if the checkout is there, and to the microphone, for a patch that listens to a
  sound input. The app is signed for this Mac only, so macOS may ask again after `build.sh app`.

The Python environment is in `~/Library/Application Support/Oblique App`, the logs in `~/Library/Logs/Oblique`.
The icon is one shader, `icon/oblique-icon.frag`: a slanted line, and light that falls away from it as points. Each size is
drawn by itself (`u_size` is its width in pixels), because shrinking a large one turns the points grey. `Oblique.icns`
holds them all; `iconutil -c iconset macos/Oblique.icns -o /tmp/Oblique.iconset` takes them out.
`kill -USR1 <pid>` saves a picture of the page there as `window.png`.
