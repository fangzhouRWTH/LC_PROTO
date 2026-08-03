from __future__ import annotations

import math
from typing import Any

import numpy as np


def pointcloud_oblique_preview_u8(
    data: dict[str, Any],
    *,
    color_mode: str,
    size: tuple[int, int] = (1280, 720),
) -> np.ndarray | None:
    """Render world-space points from a virtual oblique observer camera."""

    points_value = data.get("pointcloud_xyz_world")
    if points_value is None:
        return None

    width, height = size
    canvas = np.full((height, width, 3), (5, 9, 15), dtype=np.uint8)
    try:
        points = np.asarray(points_value, dtype=np.float32)
    except Exception:
        return canvas
    if points.ndim != 2 or points.shape[1] < 3 or len(points) == 0:
        return _title_u8(canvas, color_mode, 0, 0)

    valid = np.all(np.isfinite(points[:, :3]), axis=1)
    points = points[valid, :3]
    colors_value = data.get("pointcloud_rgb_u8_world")
    if colors_value is None:
        colors_value = data.get("pointcloud_rgb_u8")
    colors = _point_colors_u8(colors_value, valid, len(points))
    if len(points) == 0:
        return _title_u8(canvas, color_mode, 0, 0)

    lower = np.percentile(points, 0.5, axis=0)
    upper = np.percentile(points, 99.5, axis=0)
    inside_bounds = np.all((points >= lower) & (points <= upper), axis=1)
    points = points[inside_bounds]
    colors = colors[inside_bounds]

    source_count = len(points)
    max_points = max(1, int(data.get("pointcloud_preview_max_points", 30_000)))
    if source_count > max_points:
        step = int(math.ceil(source_count / max_points))
        points = points[::step]
        colors = colors[::step]

    center = (lower + upper) * 0.5
    extent = np.maximum(upper - lower, 1.0e-3)
    radius = max(1.0, float(np.linalg.norm(extent) * 0.5))

    azimuth = math.radians(210.0)
    elevation = math.radians(28.0)
    eye_direction = np.asarray(
        [
            math.cos(elevation) * math.cos(azimuth),
            math.cos(elevation) * math.sin(azimuth),
            math.sin(elevation),
        ],
        dtype=np.float32,
    )
    eye = center + eye_direction * (radius * 2.2)
    forward = center - eye
    forward /= np.linalg.norm(forward)
    world_up = np.asarray([0.0, 0.0, 1.0], dtype=np.float32)
    right = np.cross(forward, world_up)
    right /= np.linalg.norm(right)
    camera_up = np.cross(right, forward)

    relative = points - eye
    view_x = relative @ right
    view_y = relative @ camera_up
    view_z = relative @ forward
    in_front = view_z > 1.0e-3
    view_x = view_x[in_front]
    view_y = view_y[in_front]
    view_z = view_z[in_front]
    colors = colors[in_front]
    if len(view_z) == 0:
        return _title_u8(canvas, color_mode, source_count, 0)

    focal_px = 0.5 * min(width, height) / math.tan(math.radians(24.0))
    columns = np.rint(width * 0.5 + focal_px * view_x / view_z).astype(np.int32)
    rows = np.rint(height * 0.53 - focal_px * view_y / view_z).astype(np.int32)
    visible = (
        (columns >= 0)
        & (columns < width)
        & (rows >= 52)
        & (rows < height)
    )
    columns = columns[visible]
    rows = rows[visible]
    view_z = view_z[visible]
    colors = colors[visible]
    if len(rows) == 0:
        return _title_u8(canvas, color_mode, source_count, 0)

    if color_mode == "depth":
        colors = _depth_colors_u8(view_z)
    else:
        colors = np.clip(
            colors.astype(np.float32) * 1.35 + 18.0,
            0.0,
            255.0,
        ).astype(np.uint8)

    order = np.argsort(view_z)[::-1]
    rows = rows[order]
    columns = columns[order]
    colors = colors[order]
    for row_offset, column_offset in ((0, 0), (0, 1), (1, 0), (1, 1)):
        rr = np.clip(rows + row_offset, 0, height - 1)
        cc = np.clip(columns + column_offset, 0, width - 1)
        canvas[rr, cc] = colors

    return _title_u8(canvas, color_mode, source_count, len(rows))


def _point_colors_u8(
    value: Any,
    valid_mask: np.ndarray,
    point_count: int,
) -> np.ndarray:
    try:
        colors = np.asarray(value)
    except Exception:
        colors = np.empty((0, 3), dtype=np.uint8)
    if colors.ndim == 2 and colors.shape[0] == len(valid_mask) and colors.shape[1] >= 3:
        colors = colors[valid_mask, :3]
        if colors.dtype != np.uint8:
            colors = np.clip(colors, 0.0, 255.0).astype(np.uint8)
        return np.ascontiguousarray(colors)
    return np.tile(np.asarray([[55, 210, 255]], dtype=np.uint8), (point_count, 1))


def _depth_colors_u8(depth: np.ndarray) -> np.ndarray:
    near = float(np.percentile(depth, 2.0))
    far = float(np.percentile(depth, 98.0))
    if far <= near:
        far = near + 1.0
    normalized = 1.0 - np.clip((depth - near) / (far - near), 0.0, 1.0)
    red = np.clip(1.5 - np.abs(4.0 * normalized - 3.0), 0.0, 1.0)
    green = np.clip(1.5 - np.abs(4.0 * normalized - 2.0), 0.0, 1.0)
    blue = np.clip(1.5 - np.abs(4.0 * normalized - 1.0), 0.0, 1.0)
    colors = np.stack((red, green, blue), axis=1) * 255.0
    return np.ascontiguousarray(colors.astype(np.uint8))


def _title_u8(
    canvas: np.ndarray,
    color_mode: str,
    source_count: int,
    rendered_count: int,
) -> np.ndarray:
    from PIL import Image, ImageDraw

    image = Image.fromarray(canvas)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, image.width, 48), fill=(9, 14, 23))
    draw.text(
        (18, 9),
        "Isaac native world-space point cloud",
        fill=(238, 244, 255),
    )
    detail = (
        f"oblique 3D view | {color_mode.upper()} color | "
        f"source {source_count:,} | rendered {rendered_count:,}"
    )
    draw.text((18, 27), detail, fill=(145, 175, 210))
    return np.ascontiguousarray(np.asarray(image, dtype=np.uint8))
