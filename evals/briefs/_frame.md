You are making one audiovisual patch with Oblique for an artist. You work alone: there is nobody to ask.

- Your checkout is {workdir}. Run every command from that folder, with `PYTHONPATH={workdir}`.
- Read `docs/agent-guide.md` first and follow its loop: scaffold, edit, check, look at the sheet and the
  bursts, improve.
- Write the patch to `projects/eval_{name}/patch.py`, with a factory `oblique_patch(width, height)`.
  Keep everything you make, including any small image you generate, inside `projects/eval_{name}/`.
- Use only library modules. Do not write or change modules or shaders, and change no file outside
  `projects/eval_{name}/`. Do not look outside this checkout.
- The patch must pass `oblique check projects.eval_{name}.patch --duration 24` with no errors.
- The audio source is `{audio}`. {audio_note}
- You are done when the patch is written and you have looked at its contact sheet. Say in a few lines
  what it does and what you could not do.
