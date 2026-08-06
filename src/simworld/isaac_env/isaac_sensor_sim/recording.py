from __future__ import annotations

from dataclasses import dataclass, field
import json
import pathlib
from typing import Any

import numpy as np

from .frame import SensorFrame


@dataclass
class SensorFrameSequenceWriter:
    """Write synchronized camera images and optional native LiDAR returns."""

    output_dir: pathlib.Path | None = None
    fps: float = 25.0
    max_frames: int = 0
    start_time_s: float = 0.0
    sensor_id: str = "multimodal_view"
    write_lidar: bool = False
    lidar_sensor_id: str = "lidar_view"
    _next_capture_time_s: float | None = None
    _timestamps_s: list[float] = field(default_factory=list)
    _camera_world_poses: list[dict[str, list[float]]] = field(default_factory=list)
    _resolution: tuple[int, int] | None = None
    _depth_near_m: float | None = None
    _depth_far_m: float | None = None
    _lidar_timestamps_s: list[float] = field(default_factory=list)
    _lidar_point_counts: list[int] = field(default_factory=list)
    _closed: bool = False

    def __post_init__(self) -> None:
        self.fps = float(self.fps)
        if self.fps <= 0.0:
            raise ValueError("Sensor sequence FPS must be greater than zero.")
        self.max_frames = max(0, int(self.max_frames))
        self.start_time_s = max(0.0, float(self.start_time_s))
        if self.output_dir is not None:
            self.output_dir = pathlib.Path(self.output_dir)

    @property
    def enabled(self) -> bool:
        return self.output_dir is not None

    @property
    def frame_count(self) -> int:
        return len(self._timestamps_s)

    @property
    def complete(self) -> bool:
        return self.max_frames > 0 and self.frame_count >= self.max_frames

    def maybe_write(
        self,
        *,
        timestamp: float,
        frames: dict[str, SensorFrame],
    ) -> bool:
        if not self.enabled or self.complete or self._closed:
            return False

        frame = frames.get(self.sensor_id)
        if frame is None:
            return False

        now_s = float(timestamp)
        if now_s + 1.0e-9 < self.start_time_s:
            return False
        if self._next_capture_time_s is not None and now_s + 1.0e-9 < self._next_capture_time_s:
            return False

        images = _aligned_demo_images(frame)
        if images is None:
            return False
        rgb_u8, depth_u8, normal_u8, near_m, far_m = images

        lidar_record = None
        if self.write_lidar:
            lidar_record = _native_lidar_record(frames.get(self.lidar_sensor_id))
            if lidar_record is None:
                return False

        height, width = rgb_u8.shape[:2]
        self._resolution = (int(width), int(height))
        self._depth_near_m = float(near_m)
        self._depth_far_m = float(far_m)

        index = self.frame_count
        assert self.output_dir is not None
        _write_png(self.output_dir / "rgb" / f"{index:06d}.png", rgb_u8)
        _write_png(self.output_dir / "depth" / f"{index:06d}.png", depth_u8)
        _write_png(self.output_dir / "normal" / f"{index:06d}.png", normal_u8)
        if lidar_record is not None:
            lidar_frame, lidar_arrays = lidar_record
            _write_lidar_npz(
                self.output_dir / "lidar" / f"{index:06d}.npz",
                frame=lidar_frame,
                arrays=lidar_arrays,
            )
            self._lidar_timestamps_s.append(float(lidar_frame.timestamp))
            self._lidar_point_counts.append(
                int(lidar_arrays["xyz_sensor"].shape[0])
            )

        self._timestamps_s.append(now_s)
        self._camera_world_poses.append(
            {
                "position": [float(value) for value in frame.world_pose.position],
                "orientation_wxyz": [
                    float(value) for value in frame.world_pose.orientation_wxyz
                ],
            }
        )
        interval_s = 1.0 / self.fps
        if self._next_capture_time_s is None:
            self._next_capture_time_s = now_s + interval_s
        else:
            while self._next_capture_time_s <= now_s + 1.0e-9:
                self._next_capture_time_s += interval_s

        if self.complete:
            self.close(complete=True)
        return True

    def close(self, *, complete: bool | None = None) -> pathlib.Path | None:
        if not self.enabled:
            return None
        if self._closed:
            assert self.output_dir is not None
            return self.output_dir / "manifest.json"

        self._closed = True
        assert self.output_dir is not None
        manifest_path = self.output_dir / "manifest.json"
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest = {
            "schema": "simworld.demo_sensor_sequence.v1",
            "sensor_id": self.sensor_id,
            "modalities": [
                "rgb",
                "depth",
                "surface_normal",
                *(["native_lidar_pointcloud"] if self.write_lidar else []),
            ],
            "fps": self.fps,
            "start_time_s": self.start_time_s,
            "requested_max_frames": self.max_frames,
            "frame_count": self.frame_count,
            "complete": self.complete if complete is None else bool(complete),
            "resolution": list(self._resolution) if self._resolution else None,
            "timestamps_s": self._timestamps_s,
            "camera_world_poses": self._camera_world_poses,
            "depth_visualization": {
                "mapping": "inverse_linear_grayscale",
                "near_m": self._depth_near_m,
                "far_m": self._depth_far_m,
            },
            "lidar": {
                "enabled": self.write_lidar,
                "sensor_id": self.lidar_sensor_id if self.write_lidar else None,
                "frame_count": len(self._lidar_point_counts),
                "timestamps_s": self._lidar_timestamps_s,
                "point_counts": self._lidar_point_counts,
                "format": "compressed_numpy_npz" if self.write_lidar else None,
                "return_batch": (
                    "per_render_frame_no_accumulator" if self.write_lidar else None
                ),
                "sensor_coordinate_frame": (
                    "iso8855_x_forward_y_left_z_up" if self.write_lidar else None
                ),
            },
        }
        manifest_path.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return manifest_path


def _aligned_demo_images(
    frame: SensorFrame,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float, float] | None:
    data = frame.data if isinstance(frame.data, dict) else {}
    rgb_u8 = _as_rgb_u8(data.get("rgb_u8"))
    normal_u8 = _as_rgb_u8(data.get("normal_rgb_u8"))
    depth_m = _as_depth_m(data.get("depth_m"))
    if rgb_u8 is None or normal_u8 is None or depth_m is None:
        return None
    if rgb_u8.shape[:2] != normal_u8.shape[:2] or rgb_u8.shape[:2] != depth_m.shape:
        return None

    near_m = float(data.get("near_m", 0.2))
    far_m = float(data.get("far_m", 25.0))
    depth_u8 = _depth_preview_u8(depth_m, near_m=near_m, far_m=far_m)
    return rgb_u8, depth_u8, normal_u8, near_m, far_m


def _as_rgb_u8(value: Any) -> np.ndarray | None:
    if value is None:
        return None
    try:
        image = np.asarray(value)
    except Exception:
        return None
    if image.ndim != 3 or image.shape[2] < 3:
        return None
    image = image[:, :, :3]
    if image.dtype != np.uint8:
        image = np.nan_to_num(image, nan=0.0, posinf=255.0, neginf=0.0)
        if image.size and float(np.max(image)) <= 1.0:
            image = image * 255.0
        image = np.clip(image, 0.0, 255.0).astype(np.uint8)
    return np.ascontiguousarray(image)


def _as_depth_m(value: Any) -> np.ndarray | None:
    if value is None:
        return None
    try:
        depth = np.asarray(value, dtype=np.float32)
    except Exception:
        return None
    if depth.ndim == 3 and depth.shape[2] == 1:
        depth = depth[:, :, 0]
    if depth.ndim != 2:
        return None
    return np.ascontiguousarray(depth)


def _depth_preview_u8(
    depth_m: np.ndarray,
    *,
    near_m: float,
    far_m: float,
) -> np.ndarray:
    safe_near = max(0.0, float(near_m))
    safe_far = max(safe_near + 1.0e-6, float(far_m))
    valid = np.isfinite(depth_m) & (depth_m >= safe_near) & (depth_m <= safe_far)
    normalized = np.zeros(depth_m.shape, dtype=np.float32)
    normalized[valid] = 1.0 - (
        (depth_m[valid] - safe_near) / (safe_far - safe_near)
    )
    gray = np.clip(normalized * 255.0, 0.0, 255.0).astype(np.uint8)
    return np.ascontiguousarray(np.repeat(gray[:, :, None], 3, axis=2))


def _native_lidar_record(
    frame: SensorFrame | None,
) -> tuple[SensorFrame, dict[str, np.ndarray]] | None:
    if frame is None or not isinstance(frame.data, dict):
        return None
    try:
        xyz_sensor = np.asarray(
            frame.data.get("lidar_xyz_sensor"),
            dtype=np.float32,
        ).reshape((-1, 3))
    except Exception:
        return None
    if len(xyz_sensor) == 0:
        return None

    try:
        xyz_world = np.asarray(
            frame.data.get("lidar_xyz_world"),
            dtype=np.float32,
        ).reshape((-1, 3))
    except Exception:
        xyz_world = np.empty((0, 3), dtype=np.float32)
    if len(xyz_world) != len(xyz_sensor):
        xyz_world = np.empty((0, 3), dtype=np.float32)

    try:
        ranges_m = np.asarray(
            frame.data.get("lidar_range_m"),
            dtype=np.float32,
        ).reshape((-1,))
    except Exception:
        ranges_m = np.empty((0,), dtype=np.float32)
    if len(ranges_m) != len(xyz_sensor):
        ranges_m = np.linalg.norm(xyz_sensor, axis=1).astype(np.float32)

    return frame, {
        "xyz_sensor": np.ascontiguousarray(xyz_sensor),
        "xyz_world": np.ascontiguousarray(xyz_world),
        "range_m": np.ascontiguousarray(ranges_m),
    }


def _write_lidar_npz(
    path: pathlib.Path,
    *,
    frame: SensorFrame,
    arrays: dict[str, np.ndarray],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        path,
        xyz_sensor=arrays["xyz_sensor"],
        xyz_world=arrays["xyz_world"],
        range_m=arrays["range_m"],
        timestamp_s=np.asarray(float(frame.timestamp), dtype=np.float64),
        sensor_position_world=np.asarray(frame.world_pose.position, dtype=np.float64),
        sensor_orientation_wxyz=np.asarray(
            frame.world_pose.orientation_wxyz,
            dtype=np.float64,
        ),
    )


def _write_png(path: pathlib.Path, image_u8: np.ndarray) -> None:
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(image_u8).save(path)
