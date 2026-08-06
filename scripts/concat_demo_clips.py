#!/usr/bin/env python3
"""Concatenate already-normalized demo MP4 clips into one review reel."""

from __future__ import annotations

import argparse
from pathlib import Path
import subprocess


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Concatenate two or more 16:9 demo MP4 clips."
    )
    parser.add_argument("clips", nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--crf", type=int, default=18)
    return parser.parse_args()


def concat_filter(clip_count: int) -> str:
    if clip_count < 2:
        raise ValueError("At least two clips are required for concatenation.")
    inputs = "".join(f"[{index}:v:0]" for index in range(clip_count))
    return f"{inputs}concat=n={clip_count}:v=1:a=0[v]"


def concat_clips(clips: list[Path], *, output: Path, crf: int = 18) -> None:
    try:
        import imageio_ffmpeg
    except ImportError as exc:
        raise RuntimeError(
            "imageio-ffmpeg is unavailable; run this script with the project Isaac Python."
        ) from exc

    resolved = [path.expanduser().resolve() for path in clips]
    missing = [path for path in resolved if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"Demo clip not found: {missing[0]}")
    filter_graph = concat_filter(len(resolved))
    output = output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error"]
    for clip in resolved:
        command.extend(("-i", str(clip)))
    command.extend(
        (
            "-filter_complex",
            filter_graph,
            "-map",
            "[v]",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            str(max(0, min(51, int(crf)))),
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(output),
        )
    )
    subprocess.run(command, check=True)


def main() -> int:
    args = parse_args()
    concat_clips(args.clips, output=args.output, crf=args.crf)
    print(
        f"[OK] Wrote demo review reel: {args.output.expanduser().resolve()} "
        f"clips={len(args.clips)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
