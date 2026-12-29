"""Offline render of Umbra with the audio in step with the picture.

``oblique render`` reads the audio once and then holds it, so every frame would
see the same instant of music. This advances the file with each frame and adds
the soundtrack to the video::

    python -m projects.umbra.render --output renders/umbra.mp4
    python -m projects.umbra.render --stills 12,27,40 --output renders/umbra
"""

from __future__ import annotations

import argparse
import subprocess
import time
from pathlib import Path

import numpy as np
from PIL import Image

from oblique.core.headless_renderer import HeadlessRenderer
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from projects.umbra.patch import oblique_patch


def _to_bytes(frame: np.ndarray) -> np.ndarray:
    return (np.clip(frame[:, :, :3], 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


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
    parser.add_argument("--fps", type=int, default=60)
    parser.add_argument("--start", type=float, default=0.0, help="Where to start in the track")
    parser.add_argument("--duration", type=float, help="Seconds to render (default: to the end of the track)")
    parser.add_argument("--scene", type=float, default=-1.0, help="Hold one scene instead of following the music")
    parser.add_argument("--shot", type=float, default=-1.0, help="Hold the wide (0) or close (1) shot")
    return parser


def main() -> None:  # noqa: C901
    parser = _parser()
    args = parser.parse_args()

    patch = oblique_patch(args.width, args.height)
    macros = patch.tick(0.0).params.input_texture.params
    macros.scene, macros.shot = args.scene, args.shot
    audio = patch.audio_output
    if not isinstance(audio, AudioFileInput):
        parser.error("offline rendering needs an audio file, not a live device")
    length = len(audio._buffer) / audio.sample_rate
    stills = sorted(float(s) for s in args.stills.split(",")) if args.stills else []
    end = min(length, max(stills) if stills else args.start + (args.duration or length))

    output = Path(args.output)
    encoder = None
    if stills:
        output.mkdir(parents=True, exist_ok=True)
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        encoder = _encoder(args, audio.file_path)

    # Two seconds of run-up let the trails and gain settle when starting mid-track.
    first = max(0.0, args.start - 2.0)
    frames = int(round((end - first) * args.fps)) + (1 if stills else 0)
    began = time.perf_counter()
    with HeadlessRenderer(patch, args.width, args.height) as renderer:
        audio.start()
        position = 0
        for i in range(frames):
            t = first + i / args.fps
            while position + audio.chunk_size <= t * audio.sample_rate:
                audio.read()
                position += audio.chunk_size
            if stills:
                if t + 0.5 / args.fps >= stills[0]:
                    frame = renderer.render_frame(t)
                    Image.fromarray(_to_bytes(frame)).save(output / f"umbra_{stills.pop(0):06.2f}.png")
                    if not stills:
                        break
                else:
                    patch.tick(t).render_texture(renderer.ctx, args.width, args.height, t)
            else:
                frame = renderer.render_frame(t)
                if t >= args.start - 1e-6:
                    encoder.stdin.write(_to_bytes(frame).tobytes())
    if encoder is not None:
        encoder.stdin.close()
        if encoder.wait() != 0:
            raise SystemExit("ffmpeg failed")
    print(f"Rendered {frames} frames in {time.perf_counter() - began:.1f}s to {output}")


if __name__ == "__main__":
    main()
