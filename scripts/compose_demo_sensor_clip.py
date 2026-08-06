#!/usr/bin/env python3
"""Compose synchronized demo PNG sequences into a clean 16:9 MP4."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
from typing import Iterable

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from isaac_env.isaac_sensor_sim.pointcloud_render import (
    pointcloud_oblique_preview_u8,
)


MODE_MODALITIES = {
    "rgb": (("rgb", ""),),
    "sensor-cycle": (
        ("rgb", "RGB"),
        ("depth", "DEPTH"),
        ("normal", "SURFACE NORMAL"),
    ),
    "lidar": (("lidar", "NATIVE RTX LIDAR"),),
    "multimodal-cycle": (
        ("rgb", "RGB"),
        ("depth", "DEPTH"),
        ("normal", "SURFACE NORMAL"),
        ("lidar", "NATIVE RTX LIDAR"),
    ),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a 16:9 MP4 from a SimWorld sensor sequence manifest."
    )
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--mode",
        choices=tuple(MODE_MODALITIES),
        default="sensor-cycle",
    )
    parser.add_argument("--fps", type=float, default=None)
    parser.add_argument(
        "--frames-per-modality",
        type=int,
        default=0,
        help="Use at most this many frames per modality; zero uses every frame.",
    )
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--crf", type=int, default=18)
    return parser.parse_args()


def frame_plan(
    input_dir: Path,
    *,
    mode: str,
    frames_per_modality: int = 0,
) -> list[tuple[Path, str]]:
    try:
        modalities = MODE_MODALITIES[mode]
    except KeyError as exc:
        raise ValueError(f"Unsupported clip mode: {mode}") from exc

    result: list[tuple[Path, str]] = []
    limit = max(0, int(frames_per_modality))
    for folder, label in modalities:
        extension = "*.npz" if folder == "lidar" else "*.png"
        paths = sorted((input_dir / folder).glob(extension))
        if limit:
            paths = paths[:limit]
        if not paths:
            raise FileNotFoundError(
                f"No sensor frames found for {folder}: {input_dir / folder}"
            )
        result.extend((path, label) for path in paths)
    return result


def prepare_frame(
    path: Path,
    *,
    label: str,
    output_size: tuple[int, int],
) -> np.ndarray:
    if path.suffix.lower() == ".npz":
        return _prepare_lidar_frame(
            path,
            label=label,
            output_size=output_size,
        )
    image = Image.open(path).convert("RGB")
    image = _center_crop_to_aspect(image, output_size[0] / output_size[1])
    image = image.resize(output_size, Image.Resampling.LANCZOS)
    if label:
        _draw_label(image, label)
    return np.ascontiguousarray(np.asarray(image, dtype=np.uint8))


def _prepare_lidar_frame(
    path: Path,
    *,
    label: str,
    output_size: tuple[int, int],
) -> np.ndarray:
    with np.load(path, allow_pickle=False) as lidar:
        points_world = np.asarray(lidar["xyz_world"], dtype=np.float32)
    preview = pointcloud_oblique_preview_u8(
        {
            "pointcloud_xyz_world": points_world,
            "pointcloud_preview_max_points": 60_000,
        },
        color_mode="depth",
        size=output_size,
    )
    if preview is None:
        preview = np.full(
            (output_size[1], output_size[0], 3),
            (5, 9, 15),
            dtype=np.uint8,
        )
    image = Image.fromarray(preview)
    if label:
        _draw_label(image, label)
    return np.ascontiguousarray(np.asarray(image, dtype=np.uint8))


def _center_crop_to_aspect(image: Image.Image, target_aspect: float) -> Image.Image:
    width, height = image.size
    source_aspect = width / height
    if abs(source_aspect - target_aspect) < 1.0e-6:
        return image
    if source_aspect > target_aspect:
        crop_width = max(1, round(height * target_aspect))
        left = (width - crop_width) // 2
        return image.crop((left, 0, left + crop_width, height))
    crop_height = max(1, round(width / target_aspect))
    top = (height - crop_height) // 2
    return image.crop((0, top, width, top + crop_height))


def _draw_label(image: Image.Image, label: str) -> None:
    draw = ImageDraw.Draw(image, "RGBA")
    font = _label_font(max(18, round(image.height * 0.035)))
    left = round(image.width * 0.035)
    top = round(image.height * 0.055)
    bbox = draw.textbbox((left, top), label, font=font)
    padding_x = round(image.width * 0.012)
    padding_y = round(image.height * 0.010)
    draw.rounded_rectangle(
        (
            bbox[0] - padding_x,
            bbox[1] - padding_y,
            bbox[2] + padding_x,
            bbox[3] + padding_y,
        ),
        radius=max(4, round(image.height * 0.008)),
        fill=(8, 12, 18, 150),
    )
    draw.text((left, top), label, font=font, fill=(245, 248, 252, 255))


def _label_font(size: int):
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ):
        if Path(path).is_file():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def encode_mp4(
    frames: Iterable[np.ndarray],
    *,
    output_path: Path,
    fps: float,
    size: tuple[int, int],
    crf: int,
) -> None:
    try:
        import imageio_ffmpeg
    except ImportError as exc:
        raise RuntimeError(
            "imageio-ffmpeg is unavailable; run this script with the project Isaac Python."
        ) from exc

    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s:v",
        f"{size[0]}x{size[1]}",
        "-r",
        f"{float(fps):g}",
        "-i",
        "-",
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
        str(output_path),
    ]
    process = subprocess.Popen(command, stdin=subprocess.PIPE)
    assert process.stdin is not None
    try:
        for frame in frames:
            if frame.shape != (size[1], size[0], 3):
                raise ValueError(
                    f"Unexpected frame shape {frame.shape}; expected {(size[1], size[0], 3)}."
                )
            process.stdin.write(frame.tobytes())
    finally:
        process.stdin.close()
    return_code = process.wait()
    if return_code != 0:
        raise RuntimeError(f"ffmpeg exited with status {return_code}.")


def main() -> int:
    args = parse_args()
    input_dir = args.input.expanduser().resolve()
    manifest_path = input_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    fps = float(args.fps if args.fps is not None else manifest["fps"])
    if fps <= 0.0:
        raise ValueError("Output FPS must be greater than zero.")
    size = (int(args.width), int(args.height))
    if size[0] <= 0 or size[1] <= 0:
        raise ValueError("Output width and height must be positive.")

    plan = frame_plan(
        input_dir,
        mode=args.mode,
        frames_per_modality=args.frames_per_modality,
    )
    frames = (
        prepare_frame(path, label=label, output_size=size)
        for path, label in plan
    )
    output_path = args.output.expanduser().resolve()
    encode_mp4(
        frames,
        output_path=output_path,
        fps=fps,
        size=size,
        crf=args.crf,
    )
    duration_s = len(plan) / fps
    print(
        f"[OK] Wrote demo clip: {output_path} "
        f"frames={len(plan)} fps={fps:g} duration_s={duration_s:.2f} "
        f"size={size[0]}x{size[1]} mode={args.mode}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
