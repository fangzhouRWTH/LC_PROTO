from __future__ import annotations

from dataclasses import dataclass, field
import pathlib
from typing import Any

import numpy as np

from .frame import Pose3D, SensorFrame
from .pointcloud_render import pointcloud_oblique_preview_u8


@dataclass
class SensorDiagnosticsPrinter:
    enabled: bool = False
    interval_s: float = 1.0
    active_only: bool = True
    _last_print_time_by_sensor: dict[str, float] = field(default_factory=dict)

    def maybe_print(
        self,
        *,
        timestamp: float,
        frames: dict[str, SensorFrame],
        active_sensor_id: str | None = None,
    ) -> None:
        if not self.enabled:
            return

        for sensor_id, frame in frames.items():
            if self.active_only and active_sensor_id and sensor_id != active_sensor_id:
                continue
            last_print_time = self._last_print_time_by_sensor.get(sensor_id)
            if (
                last_print_time is not None
                and float(timestamp) - last_print_time < max(0.0, self.interval_s)
            ):
                continue
            self._last_print_time_by_sensor[sensor_id] = float(timestamp)
            print(_format_sensor_diagnostic(frame))


@dataclass
class SensorDebugFrameWriter:
    output_dir: pathlib.Path | None = None
    interval_s: float = 1.0
    active_only: bool = True
    _last_write_time_by_sensor: dict[str, float] = field(default_factory=dict)
    _write_index_by_sensor: dict[str, int] = field(default_factory=dict)

    @property
    def enabled(self) -> bool:
        return self.output_dir is not None

    def maybe_write(
        self,
        *,
        timestamp: float,
        frames: dict[str, SensorFrame],
        active_sensor_id: str | None = None,
    ) -> None:
        if not self.enabled:
            return

        for sensor_id, frame in frames.items():
            if self.active_only and active_sensor_id and sensor_id != active_sensor_id:
                continue

            last_write_time = self._last_write_time_by_sensor.get(sensor_id)
            if (
                last_write_time is not None
                and float(timestamp) - last_write_time < max(0.0, self.interval_s)
            ):
                continue

            preview = _frame_preview_image_u8(frame)
            if preview is None:
                continue

            self._last_write_time_by_sensor[sensor_id] = float(timestamp)
            output_path = self._make_output_path(sensor_id, float(timestamp))
            _write_png(output_path, preview)
            print(f"[SENSOR] wrote debug preview: {output_path}")
            data = frame.data or {}
            rgb_preview = _as_rgb_u8(data.get("rgb_u8"))
            if rgb_preview is not None:
                rgb_output_path = output_path.with_name(
                    f"{output_path.stem}_rgb.png"
                )
                _write_png(rgb_output_path, rgb_preview)
                print(f"[SENSOR] wrote RGB preview: {rgb_output_path}")
            pointcloud_preview = None
            is_native_lidar = data.get("lidar_xyz_sensor") is not None
            if is_native_lidar:
                pointcloud_preview = _pointcloud_camera_preview_u8(
                    data.get("lidar_xyz_camera_optical"),
                    data.get("pointcloud_rgb_u8"),
                    intrinsics_value=data.get("camera_intrinsics_px"),
                    resolution_value=data.get("resolution"),
                    max_points=data.get("pointcloud_preview_max_points"),
                    point_size=2,
                    brighten=True,
                )
                lidar_output_path = output_path.with_name(
                    f"{output_path.stem}_lidar_sensor.ply"
                )
                point_count = _write_pointcloud_ply(
                    lidar_output_path,
                    data.get("lidar_xyz_sensor"),
                    data.get("pointcloud_rgb_u8"),
                )
                if point_count:
                    print(
                        "[SENSOR] wrote native LiDAR XYZ point cloud: "
                        f"{lidar_output_path} ({point_count} points)"
                    )
            elif data.get("pointcloud_xyz_world") is not None:
                pointcloud_preview = _pointcloud_world_camera_preview_u8(
                    data.get("pointcloud_xyz_world"),
                    data.get("pointcloud_rgb_u8_world"),
                    world_pose=frame.world_pose,
                    intrinsics_value=data.get("camera_intrinsics_px"),
                    resolution_value=(
                        data.get("depth_resolution")
                        or data.get("resolution")
                    ),
                )
            elif data.get("pointcloud_xyz") is not None:
                pointcloud_preview = _pointcloud_camera_preview_u8(
                    data.get("pointcloud_xyz"),
                    data.get("pointcloud_rgb_u8"),
                    intrinsics_value=data.get("camera_intrinsics_px"),
                    resolution_value=(
                        data.get("depth_resolution")
                        or data.get("resolution")
                    ),
                )
            if pointcloud_preview is not None:
                pointcloud_output_path = output_path.with_name(
                    f"{output_path.stem}_camera_pointcloud.png"
                )
                _write_png(pointcloud_output_path, pointcloud_preview)
                print(
                    "[SENSOR] wrote camera-aligned point-cloud preview: "
                    f"{pointcloud_output_path}"
                )
            if data.get("pointcloud_xyz_world") is not None:
                for color_mode in ("rgb", "depth"):
                    oblique_preview = pointcloud_oblique_preview_u8(
                        data,
                        color_mode=color_mode,
                    )
                    if oblique_preview is None:
                        continue
                    oblique_output_path = output_path.with_name(
                        f"{output_path.stem}_oblique_{color_mode}.png"
                    )
                    _write_png(oblique_output_path, oblique_preview)
                    print(
                        "[SENSOR] wrote oblique point-cloud preview: "
                        f"{oblique_output_path}"
                    )

    def _make_output_path(self, sensor_id: str, timestamp: float) -> pathlib.Path:
        assert self.output_dir is not None
        index = self._write_index_by_sensor.get(sensor_id, 0)
        self._write_index_by_sensor[sensor_id] = index + 1
        timestamp_ms = int(round(max(0.0, timestamp) * 1000.0))
        return (
            pathlib.Path(self.output_dir)
            / sensor_id
            / f"{index:06d}_{timestamp_ms:010d}ms.png"
        )


def _format_sensor_diagnostic(frame: SensorFrame) -> str:
    data = frame.data or {}
    meta = frame.meta or {}

    parts = [
        "[SENSOR]",
        f"id={frame.sensor_id}",
        f"type={frame.sensor_type}",
        f"source={meta.get('data_source')}",
        f"active_visual={meta.get('visual_output')}",
        f"ready={meta.get('annotator_runtime_ready')}",
    ]

    warning = meta.get("annotator_warning")
    if warning:
        parts.append(f"warning={warning}")

    render_product_path = meta.get("render_product_path")
    if render_product_path:
        parts.append(f"render_product={render_product_path}")

    for key in (
        "raw_normal_shape",
        "raw_depth_shape",
        "normal_resolution",
        "depth_resolution",
        "normal_output_source",
        "normal_from_annotator",
    ):
        if key in data:
            parts.append(f"{key}={data.get(key)}")

    stats = data.get("statistics")
    if isinstance(stats, dict):
        parts.append(f"stats={_compact_dict(stats)}")

    return " ".join(parts)


def _compact_dict(value: dict[str, Any]) -> str:
    entries = []
    for key, item in value.items():
        entries.append(f"{key}:{_compact_value(item)}")
    return "{" + ", ".join(entries) + "}"


def _compact_value(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.4g}"
    if isinstance(value, tuple):
        return "(" + ",".join(_compact_value(item) for item in value) + ")"
    return str(value)


def _frame_preview_image_u8(frame: SensorFrame) -> np.ndarray | None:
    data = frame.data or {}
    lidar_preview = _lidar_preview_grid_u8(data)
    if lidar_preview is not None:
        return lidar_preview

    multimodal_preview = _multimodal_preview_grid_u8(
        data,
        world_pose=frame.world_pose,
    )
    if multimodal_preview is not None:
        return multimodal_preview

    pointcloud_preview = pointcloud_oblique_preview_u8(data, color_mode="rgb")
    if pointcloud_preview is not None:
        return pointcloud_preview

    normal_rgb = data.get("normal_rgb_u8")
    if normal_rgb is not None:
        image = _as_rgb_u8(normal_rgb)
        if image is not None:
            return image

    depth_m = data.get("depth_m")
    if depth_m is not None:
        return _depth_preview_u8(depth_m)

    return None


def _as_rgb_u8(value: Any) -> np.ndarray | None:
    try:
        image = np.asarray(value)
    except Exception:
        return None

    if image.ndim == 2:
        image = np.repeat(image[:, :, None], 3, axis=2)
    if image.ndim != 3 or image.shape[2] < 3:
        return None

    image = image[:, :, :3]
    if image.dtype != np.uint8:
        image = np.clip(image, 0, 255).astype(np.uint8)
    return np.ascontiguousarray(image)


def _lidar_preview_grid_u8(data: dict[str, Any]) -> np.ndarray | None:
    if data.get("lidar_xyz_sensor") is None:
        return None

    panel_size = (640, 360)
    rgb = _as_rgb_u8(data.get("rgb_u8"))
    camera_pointcloud = _pointcloud_camera_preview_u8(
        data.get("lidar_xyz_camera_optical"),
        data.get("pointcloud_rgb_u8"),
        intrinsics_value=data.get("camera_intrinsics_px"),
        resolution_value=data.get("resolution"),
        max_points=data.get("pointcloud_preview_max_points"),
        point_size=2,
        brighten=True,
    )
    oblique = pointcloud_oblique_preview_u8(
        data,
        color_mode="rgb",
        size=panel_size,
    )
    info = _lidar_info_panel_u8(data, size=panel_size)
    panels = (
        _captioned_panel_u8(rgb, "Co-located RGB", panel_size),
        _captioned_panel_u8(
            camera_pointcloud,
            "Native LiDAR XYZ - RGB camera view",
            panel_size,
        ),
        _captioned_panel_u8(
            oblique,
            "Native LiDAR XYZ - oblique 3D view",
            panel_size,
        ),
        _captioned_panel_u8(info, "LiDAR frame information", panel_size),
    )
    row_1 = np.concatenate(panels[0:2], axis=1)
    row_2 = np.concatenate(panels[2:4], axis=1)
    return np.ascontiguousarray(np.concatenate((row_1, row_2), axis=0))


def _lidar_info_panel_u8(
    data: dict[str, Any],
    *,
    size: tuple[int, int],
) -> np.ndarray:
    from PIL import Image, ImageDraw

    width, height = size
    image = Image.new("RGB", (width, height), color=(20, 24, 31))
    draw = ImageDraw.Draw(image)
    stats_value = data.get("statistics")
    stats = stats_value if isinstance(stats_value, dict) else {}
    lines = [
        f"Status: {data.get('lidar_status')}",
        f"Product config: {data.get('lidar_config')}",
        f"Point count: {stats.get('point_count', 0):,}",
        f"Range: {_format_range(stats.get('min_range_m'), stats.get('max_range_m'))}",
        "Extractor: PointCloudNoAccumulator",
        "Frame: ISO +X forward, +Y left, +Z up",
        "Each point is an RTX LiDAR ray return.",
        "RGB is inspection-only; XYZ is not depth-derived.",
    ]
    y = 24
    for line in lines:
        draw.text((24, y), line, fill=(225, 230, 238))
        y += 35
    return np.asarray(image, dtype=np.uint8)


def _multimodal_preview_grid_u8(
    data: dict[str, Any],
    *,
    world_pose: Pose3D | None = None,
) -> np.ndarray | None:
    rgb = _as_rgb_u8(data.get("rgb_u8"))
    if rgb is None:
        return None

    panel_size = (480, 300)
    depth = _depth_color_preview_u8(data.get("depth_m"))
    normal = _as_rgb_u8(data.get("normal_rgb_u8"))
    semantic = _as_rgb_u8(data.get("semantic_rgb_u8"))
    pointcloud = None
    if data.get("pointcloud_xyz_world") is not None and world_pose is not None:
        pointcloud = _pointcloud_world_camera_preview_u8(
            data.get("pointcloud_xyz_world"),
            data.get("pointcloud_rgb_u8_world"),
            world_pose=world_pose,
            intrinsics_value=data.get("camera_intrinsics_px"),
            resolution_value=(
                data.get("depth_resolution") or data.get("resolution")
            ),
        )
    if pointcloud is None:
        pointcloud = _pointcloud_camera_preview_u8(
            data.get("pointcloud_xyz"),
            data.get("pointcloud_rgb_u8"),
            intrinsics_value=data.get("camera_intrinsics_px"),
            resolution_value=(
                data.get("depth_resolution") or data.get("resolution")
            ),
        )
    info = _multimodal_info_panel_u8(data, size=panel_size)

    panels = (
        _captioned_panel_u8(rgb, "RGB", panel_size),
        _captioned_panel_u8(depth, "Depth", panel_size),
        _captioned_panel_u8(normal, "Normals", panel_size),
        _captioned_panel_u8(semantic, "Semantic segmentation", panel_size),
        _captioned_panel_u8(
            pointcloud,
            "Colored point cloud - camera view",
            panel_size,
        ),
        _captioned_panel_u8(info, "Frame information", panel_size),
    )
    row_1 = np.concatenate(panels[0:2], axis=1)
    row_2 = np.concatenate(panels[2:4], axis=1)
    row_3 = np.concatenate(panels[4:6], axis=1)
    return np.ascontiguousarray(np.concatenate((row_1, row_2, row_3), axis=0))


def _depth_color_preview_u8(value: Any) -> np.ndarray | None:
    try:
        depth = np.asarray(value, dtype=np.float32)
    except Exception:
        return None
    if depth.ndim == 3 and depth.shape[-1] == 1:
        depth = depth[:, :, 0]
    if depth.ndim != 2:
        return None

    valid = np.isfinite(depth) & (depth > 0.0)
    if not np.any(valid):
        return None
    valid_depth = depth[valid]
    near = float(np.percentile(valid_depth, 1.0))
    far = float(np.percentile(valid_depth, 99.0))
    if far <= near:
        far = near + 1.0

    normalized = 1.0 - np.clip((depth - near) / (far - near), 0.0, 1.0)
    normalized[~valid] = 0.0
    red = np.clip(1.5 - np.abs(4.0 * normalized - 3.0), 0.0, 1.0)
    green = np.clip(1.5 - np.abs(4.0 * normalized - 2.0), 0.0, 1.0)
    blue = np.clip(1.5 - np.abs(4.0 * normalized - 1.0), 0.0, 1.0)
    image = np.stack((red, green, blue), axis=2)
    image[~valid] = 0.0
    return np.ascontiguousarray((image * 255.0).astype(np.uint8))


def _pointcloud_camera_preview_u8(
    points_value: Any,
    colors_value: Any,
    *,
    intrinsics_value: Any,
    resolution_value: Any,
    max_points: int | None = None,
    point_size: int = 1,
    brighten: bool = False,
) -> np.ndarray:
    try:
        width = max(1, int(resolution_value[0]))
        height = max(1, int(resolution_value[1]))
    except (TypeError, ValueError, IndexError):
        width, height = 480, 300
    canvas = np.full((height, width, 3), (10, 13, 18), dtype=np.uint8)

    try:
        points = np.asarray(points_value, dtype=np.float32)
    except Exception:
        return canvas
    if points.ndim != 2 or points.shape[1] < 3 or len(points) == 0:
        return canvas

    try:
        fx = float(intrinsics_value["fx"])
        fy = float(intrinsics_value["fy"])
        cx = float(intrinsics_value["cx"])
        cy = float(intrinsics_value["cy"])
    except (TypeError, ValueError, KeyError):
        return canvas
    if fx <= 0.0 or fy <= 0.0:
        return canvas

    valid = (
        np.all(np.isfinite(points[:, :3]), axis=1)
        & (points[:, 2] > 0.0)
    )
    colors = _point_colors_u8(colors_value, valid, int(np.count_nonzero(valid)))
    points = points[valid, :3]
    if len(points) == 0:
        return canvas
    if max_points is not None and len(points) > max(1, int(max_points)):
        step = int(np.ceil(len(points) / max(1, int(max_points))))
        points = points[::step]
        colors = colors[::step]
    if brighten:
        colors = np.clip(
            colors.astype(np.float32) * 1.5 + 28.0,
            0.0,
            255.0,
        ).astype(np.uint8)

    z = points[:, 2]
    columns = np.rint(fx * points[:, 0] / z + cx).astype(np.int32)
    rows = np.rint(cy - fy * points[:, 1] / z).astype(np.int32)
    inside = (
        (columns >= 0)
        & (columns < width)
        & (rows >= 0)
        & (rows < height)
    )
    columns = columns[inside]
    rows = rows[inside]
    z = z[inside]
    colors = colors[inside]
    if len(rows) == 0:
        return canvas

    # Draw distant points first so nearer samples win if pixels overlap.
    order = np.argsort(z)[::-1]
    rows = rows[order]
    columns = columns[order]
    colors = colors[order]
    size = max(1, int(point_size))
    for row_offset in range(size):
        for column_offset in range(size):
            rr = np.clip(rows + row_offset, 0, height - 1)
            cc = np.clip(columns + column_offset, 0, width - 1)
            canvas[rr, cc] = colors
    return canvas


def _pointcloud_world_camera_preview_u8(
    points_value: Any,
    colors_value: Any,
    *,
    world_pose: Pose3D,
    intrinsics_value: Any,
    resolution_value: Any,
) -> np.ndarray | None:
    """Project native world points into the source USD camera's RGB view."""

    try:
        points_world = np.asarray(points_value, dtype=np.float32)
    except Exception:
        return None
    if (
        points_world.ndim != 2
        or points_world.shape[1] < 3
        or len(points_world) == 0
    ):
        return None

    position = np.asarray(world_pose.position, dtype=np.float32)
    rotation_world_from_camera = _quaternion_rotation_matrix(
        world_pose.orientation_wxyz
    )
    camera_local = (
        points_world[:, :3] - position
    ) @ rotation_world_from_camera
    camera_optical = np.column_stack(
        (
            camera_local[:, 0],
            camera_local[:, 1],
            -camera_local[:, 2],
        )
    )
    return _pointcloud_camera_preview_u8(
        camera_optical,
        colors_value,
        intrinsics_value=intrinsics_value,
        resolution_value=resolution_value,
        max_points=30_000,
        point_size=2,
        brighten=True,
    )


def _quaternion_rotation_matrix(value: Any) -> np.ndarray:
    try:
        quaternion = np.asarray(value, dtype=np.float64).reshape(4)
    except Exception:
        quaternion = np.asarray((1.0, 0.0, 0.0, 0.0), dtype=np.float64)
    norm = float(np.linalg.norm(quaternion))
    if not np.isfinite(norm) or norm <= 1.0e-12:
        quaternion = np.asarray((1.0, 0.0, 0.0, 0.0), dtype=np.float64)
    else:
        quaternion = quaternion / norm
    w, x, y, z = quaternion
    return np.asarray(
        (
            (
                1.0 - 2.0 * (y * y + z * z),
                2.0 * (x * y - z * w),
                2.0 * (x * z + y * w),
            ),
            (
                2.0 * (x * y + z * w),
                1.0 - 2.0 * (x * x + z * z),
                2.0 * (y * z - x * w),
            ),
            (
                2.0 * (x * z - y * w),
                2.0 * (y * z + x * w),
                1.0 - 2.0 * (x * x + y * y),
            ),
        ),
        dtype=np.float32,
    )


def _point_colors_u8(
    value: Any,
    valid_mask: np.ndarray,
    point_count: int,
) -> np.ndarray:
    try:
        colors = np.asarray(value)
    except Exception:
        colors = np.empty((0, 3), dtype=np.uint8)
    if (
        colors.ndim == 2
        and colors.shape[0] == len(valid_mask)
        and colors.shape[1] >= 3
    ):
        colors = colors[valid_mask, :3]
        if colors.dtype != np.uint8:
            colors = np.clip(colors, 0.0, 255.0).astype(np.uint8)
        return np.ascontiguousarray(colors)
    return np.tile(np.asarray([[70, 210, 255]], dtype=np.uint8), (point_count, 1))


def _multimodal_info_panel_u8(
    data: dict[str, Any],
    *,
    size: tuple[int, int],
) -> np.ndarray:
    from PIL import Image, ImageDraw

    width, height = size
    image = Image.new("RGB", (width, height), color=(20, 24, 31))
    draw = ImageDraw.Draw(image)
    stats = data.get("statistics") if isinstance(data.get("statistics"), dict) else {}
    labels = data.get("semantic_id_to_labels")
    label_count = len(labels) if isinstance(labels, dict) else 0
    semantic_ready = _as_rgb_u8(data.get("semantic_rgb_u8")) is not None
    semantic_status = (
        f"{label_count} mapped IDs"
        if label_count
        else ("image ready" if semantic_ready else "unavailable")
    )
    lines = [
        f"Resolution: {data.get('resolution')}",
        f"Depth range: {_format_range(stats.get('min_m'), stats.get('max_m'))}",
        f"Camera point count: {stats.get('point_count', 0)}",
        f"Native point count: {stats.get('native_point_count', 0)}",
        f"Semantic output: {semantic_status}",
        f"Point stride: {data.get('pointcloud_stride')}",
        "All panels use one camera/render product.",
        "Native point cloud is projected into the RGB view.",
    ]
    y = 22
    for line in lines:
        draw.text((22, y), line, fill=(225, 230, 238))
        y += 27
    return np.asarray(image, dtype=np.uint8)


def _format_range(near: Any, far: Any) -> str:
    try:
        return f"{float(near):.2f} - {float(far):.2f} m"
    except (TypeError, ValueError):
        return "unavailable"


def _captioned_panel_u8(
    value: Any,
    title: str,
    size: tuple[int, int],
) -> np.ndarray:
    from PIL import Image, ImageDraw

    width, height = size
    caption_height = 26
    body_height = max(1, height - caption_height)
    image = _as_rgb_u8(value)
    if image is None:
        image = np.zeros((body_height, width, 3), dtype=np.uint8)

    pil_image = Image.fromarray(image)
    resampling = getattr(Image, "Resampling", Image)
    pil_image = pil_image.resize((width, body_height), resample=resampling.NEAREST)
    panel = Image.new("RGB", (width, height), color=(12, 15, 20))
    panel.paste(pil_image, (0, caption_height))
    ImageDraw.Draw(panel).text((9, 6), title, fill=(240, 244, 250))
    return np.asarray(panel, dtype=np.uint8)


def _depth_preview_u8(value: Any) -> np.ndarray | None:
    try:
        depth = np.asarray(value, dtype=np.float32)
    except Exception:
        return None

    if depth.ndim == 3 and depth.shape[-1] == 1:
        depth = depth[:, :, 0]
    if depth.ndim != 2:
        return None

    valid = np.isfinite(depth) & (depth > 0.0)
    if not np.any(valid):
        return None

    valid_depth = depth[valid]
    near = float(np.percentile(valid_depth, 1.0))
    far = float(np.percentile(valid_depth, 99.0))
    if far <= near:
        far = near + 1.0

    normalized = np.clip((depth - near) / (far - near), 0.0, 1.0)
    normalized[~valid] = 0.0
    gray = (normalized * 255.0).astype(np.uint8)
    return np.repeat(gray[:, :, None], 3, axis=2)


def _write_png(path: pathlib.Path, image: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    from PIL import Image

    Image.fromarray(image).save(path)


def _write_pointcloud_ply(
    path: pathlib.Path,
    points_value: Any,
    colors_value: Any,
) -> int:
    """Write finite sensor-frame XYZ returns as binary little-endian PLY."""

    try:
        points = np.asarray(points_value, dtype=np.float32)
    except Exception:
        return 0
    if points.ndim != 2 or points.shape[1] < 3 or len(points) == 0:
        return 0

    points = points[:, :3]
    valid = np.all(np.isfinite(points), axis=1)
    points = np.ascontiguousarray(points[valid])
    if len(points) == 0:
        return 0

    try:
        colors = np.asarray(colors_value)
    except Exception:
        colors = np.empty((0, 3), dtype=np.uint8)
    colors_match_points = (
        colors.ndim == 2
        and colors.shape[0] == len(valid)
        and colors.shape[1] >= 3
    )
    if colors_match_points:
        colors = np.ascontiguousarray(colors[valid, :3])
        if colors.dtype != np.uint8:
            colors = np.clip(colors, 0.0, 255.0).astype(np.uint8)
    else:
        colors = np.tile(
            np.asarray([[55, 210, 255]], dtype=np.uint8),
            (len(points), 1),
        )

    vertices = np.empty(
        len(points),
        dtype=[
            ("x", "<f4"),
            ("y", "<f4"),
            ("z", "<f4"),
            ("red", "u1"),
            ("green", "u1"),
            ("blue", "u1"),
        ],
    )
    vertices["x"], vertices["y"], vertices["z"] = points.T
    vertices["red"], vertices["green"], vertices["blue"] = colors.T

    header = "\n".join(
        (
            "ply",
            "format binary_little_endian 1.0",
            "comment frame iso8855_x_forward_y_left_z_up",
            "comment source IsaacExtractRTXSensorPointCloudNoAccumulator",
            f"element vertex {len(vertices)}",
            "property float x",
            "property float y",
            "property float z",
            "property uchar red",
            "property uchar green",
            "property uchar blue",
            "end_header",
            "",
        )
    ).encode("ascii")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as stream:
        stream.write(header)
        vertices.tofile(stream)
    return len(vertices)
