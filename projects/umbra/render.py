"""Offline render of Umbra, with its soundtrack on the video.

``oblique render`` covers frames and sequences. This adds the sound and holds a
scene or shot for reference pictures::

    python -m projects.umbra.render --output renders/umbra.mp4
    python -m projects.umbra.render --stills 12,27,40 --output renders/umbra
"""

from __future__ import annotations

import argparse
import subprocess
import time
from pathlib import Path

import numpy as np

from oblique.core.frame import frame_count, frame_times
from oblique.core.headless_renderer import HeadlessRenderer
from oblique.core.oblique_patch import ObliquePatch
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from projects.umbra.patch import oblique_patch

_RUN_UP = 2.0  # seconds that let the trails and gain settle when starting mid-track


def _to_bytes(frame: np.ndarray) -> np.ndarray:
    return (np.clip(frame[:, :, :3], 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


# TODO(T5): the renderer's video export has no sound yet. Once it does, delete this encoder
# and the loop that feeds it, and call renderer.render_video().
def _encoder(args: argparse.Namespace, soundtrack: str) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{args.width}x{args.height}",
            "-r",
            str(args.fps),
            "-i",
            "-",
            "-ss",
            str(args.start),
            "-i",
            soundtrack,
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-c:v",
            "libx264",
            "-preset",
            "slow",
            "-crf",
            "17",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "256k",
            "-shortest",
            "-movflags",
            "+faststart",
            args.output,
        ],
        stdin=subprocess.PIPE,
    )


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
        run_up = round(min(args.start, _RUN_UP) * args.fps)  # frames rendered but not written
        count = run_up + frame_count(end - args.start, args.fps)
        times = frame_times(args.start - run_up / args.fps, count, args.fps)
        encoder = _encoder(args, audio.file_path)
        for i, frame in enumerate(renderer.iter_frames(times, args.fps)):
            if i >= run_up:
                encoder.stdin.write(_to_bytes(frame).tobytes())
    encoder.stdin.close()
    if encoder.wait() != 0:
        raise SystemExit("ffmpeg failed")
    print(f"Rendered {count} frames in {time.perf_counter() - began:.1f}s to {output}")


if __name__ == "__main__":
    main()
