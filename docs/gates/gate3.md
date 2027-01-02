# Gate 3: Engine

> On the Mac at 1080p, the six reference patches and Umbra hold 60 fps with a 99th-percentile frame
> time under 16.7 ms. A 20-minute soak grows memory by under 5%. 100 reloads leave the texture count
> flat. A patch that throws never blanks the output.
>
> Proposed on 2026-12-31, not yet agreed: in the soak, frames reach the screen evenly. In every 10 seconds at least
> 59 frames a second, and a 99th percentile of the time between two frames under 25 ms (1.5 frame periods).

`tools/gate3.sh` checks this: in a container as it is, and on the Mac with `--mac`.

## Results

Container: Linux, 4 cores, software renderer (llvmpipe, LLVM 20.1.2), 2026-12-29. Mac: M1 Pro, macOS 26.5.2,
built-in 120 Hz display, on mains power, 2026-12-30.

**Passed on 2026-12-30, by Julien's decision.** The soak was first set at 60 minutes, and the Mac run was stopped
after 25. Julien then shortened the requirement to 20 minutes and counted that run as meeting it. The script itself
did not report a pass: its `errors` rule counts the early stop, and its `targets` rule failed on one sample (below).

| Check | Container | Mac |
|---|---|---|
| Bench suite: no GL objects in a warmed-up frame | PASS (640x360) | PASS |
| Bench suite: p99 under 16.7 ms at 1920x1080 | not measured (software renderer) | PASS: worst is `ref_shared` at 9.7 ms; Umbra 8.1 ms |
| 100 reloads leave the targets as they were | PASS | PASS |
| A patch that throws keeps the last good picture | PASS | PASS |
| Soak of Umbra | PASS: 60 s headless, 320x180 | Accepted by Julien: 25 min; see below |

A longer headless soak in the container, 10 minutes of Umbra at 320x180 with the patch file touched
every 10 seconds, passed every rule:

| Measure | Value |
|---|---|
| Resident memory | 171.3 MB at 10 s, 179.0 MB at 300 s, 180.3 MB at 600 s (+0.73% from minute 5) |
| Render targets alive | 10 throughout, 2.46 MB |
| Reloads | 66 good, 0 failed (59 touches by the soak, the rest by other runs on the same file) |
| Errors | 0 |
| Frames | 15,907 (about 27 a second, llvmpipe on one thread) |

## The shortened Mac soak

Umbra in a window with music, a reload every minute, stopped by hand after 1506 of the 3600 seconds then asked for. The
data is in [gate3-mac/](gate3-mac/).

| Measure | Value |
|---|---|
| Size | 1800x1080: macOS shrinks a 1920-wide window to this display's 1800 points |
| Resident memory | 174.6 MB at 300 s, 178.5 MB at 1500 s (+2.23%), of which 1.9 MB in one step at 1380 s |
| Render targets alive | 10, except one sample of 15 at 70 s, during the first reload |
| Reloads | 25 good, 0 failed |
| Errors | none but the early stop; the sound did not stop |
| Frames | 87,671, 58.2 a second; 20 seconds around 430 s ran at 33 to 44 a second, cause unknown |
| Interval between frames, p99 | 20.0 ms median over the samples, 36.7 ms at worst |

The `targets` rule failed on the one sample of 15. The first reload comes at 60 s, when the rule's
baseline ends, so another run could fail in the same way.

## Uneven frames

The time to draw a frame was never the problem: p99 was 5 ms, on the processor, all through the soak, also in the dip.
The time between frames was. The run would have failed the proposed limit in most of its stretches, and says why:

- **58.5 frames a second throughout, p99 20 ms.** The numbers fit the frame limiter as it was before a0c7689, which waited
  from the end of the last swap and so lost what each swap took. That commit fixed it for displays over 60 Hz and
  carries this soak too; whether the soak ran before or after
  the fix was not written down. The runs of 2026-12-31 have a p50 of 16.65 and 16.67 ms; the soak's average was 17.1.
- **33 to 44 a second from about 424 to 440 s.** This fits a window that was covered, by another window, another space or a
  locked screen. macOS does not hold the swaps of such a window to the display, so GLFW sleeps to the next 1/60 s
  (`swapBuffersNSGL`), always a little too long. The limiter then waited past the next 1/60 s, and frames took two. A model of
  this swap gives 30 to 37 frames a second and p99 34 to 35 ms with the old limiter; the soak had 33.5 and 36.5.
  It was not the reload at 420 s: that came about 4 s earlier, and the other 24 had no dip. That the window was covered is
  inferred, not known.
- A display of 60 Hz, such as most projectors, still had the second fault. The limiter now notices a wait that ran past a
  refresh and leaves more room. With the model it holds 60 a second.

Not the cause, as far as the container shows: garbage collection (none of the oldest generation in 3,000 frames of Umbra; one
takes 9 ms). A reload does hold up one frame, by 84 ms there with Umbra at 320x180.

`tools/soak.py` now has the rule `pacing`, records how long the window was covered, and leaves frames that a reload held
up out of that rule (`reload_ms` has them). It says `NOT MEASURED` without a window or a graphics card.

**Only a Mac can show** whether a covered window behaves like the model, whether the limit holds on a real display, and
what the map page costs. `python tools/pacing.py` tries the likely causes one after another in 5 minutes
([mac-checks.md](../mac-checks.md#which-cause)). No program sees when a frame lights up: it has the times at which swaps
returned. At 120 Hz a frame can still stay for 8 or 25 ms without a trace in the numbers, so watching stays part of the check.

## Running it again on the Mac

From the repository root, on a display of at least 1920x1080 points, with sound on and the Mac plugged in:

```bash
caffeinate -dims tools/gate3.sh --mac                  # all five lines, about half an hour
oblique bench --suite --size 1920x1080 --output mac.json   # the p99 of each patch
python tools/soak.py --patch projects.umbra.patch --minutes 20 --size 1920x1080 --reload-every 60
```

Keep the window visible. Expected: five `PASS` lines and exit status 0, and the music never stops. In the soak's
`summary.json` (in `soak/` under the folder printed last) `size` is `1920x1080`, `errors` is empty and `frames` is
about 72,000 at 60 fps.

- On a built-in display 1800 points wide, macOS shrinks the window. For `1920x1080`, make a second display the main one
  first (System Settings, Displays).
- If `targets` is the only FAIL and `samples.csv` goes back to 10, it is the spike described above.
- If `pacing` is a FAIL, its line names the stretches, or says that the window was hidden, and then it does not count. `covered` in `samples.csv` says whether the window was hidden then.

Record the lines and numbers here and attach `samples.csv` and `summary.json`.
