# Oblique.app

A small native Mac app that plays patches without the terminal: one window with the
[light path](../README.md#the-light-path), a menu for the patch and one for the sound. It runs `oblique path`.

```bash
macos/build.sh         # everything: Python environment and app, into /Applications
macos/build.sh env     # after changing the dependencies
macos/build.sh app     # after changing Oblique.swift, Info.plist or the icon
macos/build.sh update  # get the newest version, as Oblique > Update Oblique does
```

It needs [uv](https://docs.astral.sh/uv/) and Apple's command line tools (`xcode-select --install`). The app runs the
code of this checkout, so the folder has to stay. Edits to a patch or shader show up while it plays.

## Behaviour

- It opens with the patch that played last, at first `projects.studies.shore`, and plays at once.
- The patch menu lists what is in `projects/`. **Open Patch File…** (Cmd+O) plays any other. The sound menu replaces
  the patch's own sound by a test track or by a file of yours (Shift+Cmd+O).
- Cmd+. stops and plays, Cmd+R starts the patch again. Plain keys go to the page: arrows follow the path, and `f`
  shows the chosen module full screen.
- Closing the window quits. The show ends with the app, even if the app crashes.
- **Update Oblique** follows the branch `rework` until that is gone, then `main`. It only moves forward: if changes of
  yours are in the way it stops and shows what git says. Then the app opens again.
- The app acts as the artist of its own show. An agent cannot change that show: for this use
  `oblique live --with-agent`.
- macOS may ask for access to Documents, if the checkout is there, and to the microphone, for a patch that listens to a
  sound input. The app is signed for this Mac only, so macOS may ask again after `build.sh app`.

The Python environment is in `~/Library/Application Support/Oblique App`, the logs in `~/Library/Logs/Oblique`.
`kill -USR1 <pid>` saves a picture of the page there as `window.png`.
