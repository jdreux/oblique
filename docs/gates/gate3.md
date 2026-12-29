# Gate 3: Engine

> On the Mac at 1080p, the six reference patches and Umbra hold 60 fps with a 99th-percentile frame
> time under 16.7 ms. A 60-minute soak grows memory by under 5%. 100 reloads leave the texture count
> flat. A patch that throws never blanks the output.

`tools/gate3.sh` checks this: in a container as it is, and on the Mac with `--mac`.

## Results

Container: Linux, 4 cores, software renderer (llvmpipe, LLVM 20.1.2), 2026-12-29. The Mac runs have
not been made.

| Check | Container | Mac |
|---|---|---|
| Bench suite: no GL objects in a warmed-up frame | PASS (640x360) | not run |
| Bench suite: p99 under 16.7 ms at 1920x1080 | not measured (software renderer) | not run |
| 100 reloads leave the targets as they were | PASS | not run |
| A patch that throws keeps the last good picture | PASS | not run |
| Soak of Umbra | PASS: 60 s headless, 320x180 | not run: 60 min, 1920x1080, window and music |

A longer headless soak in the container, 10 minutes of Umbra at 320x180 with the patch file touched
every 10 seconds, passed every rule:

| Measure | Value |
|---|---|
| Resident memory | 171.3 MB at 10 s, 179.0 MB at 300 s, 180.3 MB at 600 s (+0.73% from minute 5) |
| Render targets alive | 10 throughout, 2.46 MB |
| Reloads | 66 good, 0 failed (59 touches by the soak, the rest by other runs on the same file) |
| Errors | 0 |
| Frames | 15,907 (about 27 a second, llvmpipe on one thread) |

## Filling in the Mac column

```bash
caffeinate -dims tools/gate3.sh --mac                  # all five lines, a little over an hour
oblique bench --suite --size 1920x1080 --output mac.json   # the p99 of each patch
python tools/soak.py --patch projects.umbra.patch --minutes 60 --size 1920x1080 --reload-every 60
```

See the E8 section of [mac-checks.md](../mac-checks.md) for what to expect. Attach the soak's
`samples.csv` and `summary.json`.
