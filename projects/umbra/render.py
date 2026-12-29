"""Offline render of Umbra: the video with its soundtrack, or reference stills.

The sound, the export and the run-up before ``--start`` come from the renderer. This adds the
scene and shot macros, and holds a scene or shot for reference pictures::

    python -m projects.umbra.render --output renders/umbra.mp4
    python -m projects.umbra.render --stills 12,27,40 --output renders/umbra
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from oblique.core.frame import frame_count
from oblique.core.headless_renderer import HeadlessRenderer
from oblique.core.oblique_patch import ObliquePatch
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from projects.umbra.patch import oblique_patch

_RUN_UP = 2.0  # seconds that let the trails and gain settle when starting mid-track


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", required=True, help="Video path, or a directory with --stills")
    parser.add_argument("--stills", help="Comma-separated times in seconds: write PNGs instead of a video")
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--fps", type=int, default=60, help="Video frame rate (stills warm up at 30 fps)")
    parser.add_argument("--start", type=float, default=0.0, help="Where to start in the track")
    parser.add_argument("--duration", type=float, help="Seconds to render (default: to the end of the track)")
    parser.add_argument("--scene", type=float, default=-1.0, help="Hold one scene instead of following the music")
    parser.add_argument("--shot", type=float, default=-1.0, help="Hold the wide (0) or close (1) shot")
    return parser


def main() -> None:
    parser = _parser()
    args = parser.parse_args()

    def factory(width: int, height: int) -> ObliquePatch:
        patch = oblique_patch(width, height)
        macros = patch.tick(0.0).params.input_texture.params
        macros.scene, macros.shot = args.scene, args.shot
        return patch

    began = time.perf_counter()
    output = Path(args.output)
    with HeadlessRenderer(factory, args.width, args.height) as renderer:
        audio = renderer.patch.audio_output
        if not isinstance(audio, AudioFileInput):
            parser.error("offline rendering needs an audio file, not a live device")
        length = audio.source.length / audio.sample_rate

        if args.stills:
            output.mkdir(parents=True, exist_ok=True)
            stills = [min(length, float(s)) for s in args.stills.split(",")]
            for t in sorted(stills):
                renderer.render_to_file(t, str(output / f"umbra_{t:06.2f}.png"))
            print(f"Rendered {len(stills)} stills in {time.perf_counter() - began:.1f}s to {output}")
            return

        output.parent.mkdir(parents=True, exist_ok=True)
        end = min(length, args.start + (args.duration or length))
        count = frame_count(end - args.start, args.fps)
        renderer.render_video(args.start, end, args.fps, str(output), run_up=_RUN_UP)
    print(f"Rendered {count} frames in {time.perf_counter() - began:.1f}s to {output}")


if __name__ == "__main__":
    main()
