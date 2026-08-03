from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from ..frame import SensorFrame
from .isaac_annotator_camera import MountedIsaacAnnotatorCameraSensor


@dataclass
class MountedIsaacPointCloudCameraSensor(MountedIsaacAnnotatorCameraSensor):
    """Isaac-native world-space point cloud captured from one camera."""

    pointcloud_annotator_name: str = "pointcloud"
    include_unlabelled: bool = False
    preview_max_points: int = 30_000
    sensor_type: str = "mounted_isaac_pointcloud_camera"

    def __post_init__(self) -> None:
        self.annotator_names = (self.pointcloud_annotator_name,)
        init_params = {
            name: dict(params)
            for name, params in self.annotator_init_params.items()
        }
        pointcloud_params = {
            "includeUnlabelled": bool(self.include_unlabelled),
            **init_params.get(self.pointcloud_annotator_name, {}),
        }
        init_params[self.pointcloud_annotator_name] = pointcloud_params
        self.annotator_init_params = init_params

    def process_annotator_data(self, raw_data: dict[str, Any]) -> dict[str, Any]:
        result = native_pointcloud_payload(
            raw_data.get(self.pointcloud_annotator_name),
            preview_max_points=self.preview_max_points,
        )
        result.update(
            {
                "pointcloud_rgb_u8": result["pointcloud_rgb_u8_world"],
                "pointcloud_coordinate_frame": "world",
                "pointcloud_source": result["pointcloud_world_source"],
                "resolution": tuple(self.resolution),
                "statistics": _pointcloud_statistics(
                    result["pointcloud_xyz_world"]
                ),
                "raw_annotator_shapes": {
                    name: _shape_of(value)
                    for name, value in raw_data.items()
                },
            }
        )
        return result

    def update(self, timestamp: float, dt: float) -> SensorFrame | None:
        frame = super().update(timestamp, dt)
        if frame is None:
            return None

        meta = dict(frame.meta)
        meta.update(
            {
                "visualization_mode": "world_space_pointcloud",
                "visual_output": "pointcloud_oblique_preview",
                "requires_external_labels": False,
                "modalities": (
                    "world_xyz",
                    "rgb",
                    "normals",
                    "semantic_ids",
                    "instance_ids",
                ),
            }
        )
        return SensorFrame(
            sensor_id=frame.sensor_id,
            sensor_type=self.sensor_type,
            timestamp=frame.timestamp,
            frame_id=frame.frame_id,
            parent_frame_id=frame.parent_frame_id,
            world_pose=frame.world_pose,
            data=frame.data,
            meta=meta,
        )


def native_pointcloud_payload(
    output: Any,
    *,
    preview_max_points: int = 30_000,
) -> dict[str, Any]:
    """Normalize Isaac's native point-cloud annotator into world-space arrays."""

    pointcloud_xyz_world = _as_point_xyz(_annotator_data(output))
    info = _annotator_info(output)
    point_count = len(pointcloud_xyz_world)
    return {
        "pointcloud_xyz_world": pointcloud_xyz_world,
        "pointcloud_rgb_u8_world": _as_point_rgb(
            info.get("pointRgb"),
            point_count,
        ),
        "pointcloud_normals_world": _as_point_vectors(
            info.get("pointNormals"),
            point_count,
        ),
        "pointcloud_semantic_ids": _as_point_ids(
            info.get("pointSemantic"),
            point_count,
        ),
        "pointcloud_instance_ids": _as_point_ids(
            info.get("pointInstance"),
            point_count,
        ),
        "pointcloud_world_coordinate_frame": "world",
        "pointcloud_world_source": "isaac_native_pointcloud_annotator",
        "pointcloud_preview_max_points": max(1, int(preview_max_points)),
        "pointcloud_world_statistics": _pointcloud_statistics(
            pointcloud_xyz_world
        ),
    }


def _annotator_data(value: Any) -> Any:
    if isinstance(value, dict) and "data" in value:
        return value.get("data")
    return value


def _annotator_info(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    info = value.get("info")
    return dict(info) if isinstance(info, dict) else {}


def _as_point_xyz(value: Any) -> np.ndarray:
    try:
        points = np.asarray(value, dtype=np.float32)
    except Exception:
        return np.empty((0, 3), dtype=np.float32)
    if points.size == 0:
        return np.empty((0, 3), dtype=np.float32)
    if points.ndim == 1 and points.size % 3 == 0:
        points = points.reshape(-1, 3)
    if points.ndim != 2 or points.shape[1] < 3:
        return np.empty((0, 3), dtype=np.float32)
    return np.ascontiguousarray(points[:, :3])


def _as_point_rgb(value: Any, point_count: int) -> np.ndarray | None:
    try:
        colors = np.asarray(value)
    except Exception:
        return None
    if colors.size == 0:
        return None
    if colors.ndim == 1:
        channels = 4 if colors.size == point_count * 4 else 3
        if colors.size != point_count * channels:
            return None
        colors = colors.reshape(point_count, channels)
    if (
        colors.ndim != 2
        or colors.shape[0] != point_count
        or colors.shape[1] < 3
    ):
        return None
    if colors.dtype != np.uint8:
        colors = np.clip(colors, 0.0, 255.0).astype(np.uint8)
    return np.ascontiguousarray(colors[:, :3])


def _as_point_vectors(value: Any, point_count: int) -> np.ndarray | None:
    try:
        vectors = np.asarray(value, dtype=np.float32)
    except Exception:
        return None
    if vectors.size == 0:
        return None
    if vectors.ndim == 1:
        channels = 4 if vectors.size == point_count * 4 else 3
        if vectors.size != point_count * channels:
            return None
        vectors = vectors.reshape(point_count, channels)
    if (
        vectors.ndim != 2
        or vectors.shape[0] != point_count
        or vectors.shape[1] < 3
    ):
        return None
    return np.ascontiguousarray(vectors[:, :3])


def _as_point_ids(value: Any, point_count: int) -> np.ndarray | None:
    try:
        ids = np.asarray(value)
    except Exception:
        return None
    ids = ids.reshape(-1)
    if len(ids) != point_count:
        return None
    return np.ascontiguousarray(ids)


def _pointcloud_statistics(points: np.ndarray) -> dict[str, Any]:
    valid = points[
        np.all(np.isfinite(points[:, :3]), axis=1)
    ] if len(points) else points
    if len(valid) == 0:
        return {
            "point_count": 0,
            "bounds_min_world": None,
            "bounds_max_world": None,
        }
    return {
        "point_count": int(len(valid)),
        "bounds_min_world": tuple(float(value) for value in np.min(valid, axis=0)),
        "bounds_max_world": tuple(float(value) for value in np.max(valid, axis=0)),
    }


def _shape_of(value: Any) -> tuple[int, ...] | None:
    payload = _annotator_data(value)
    try:
        return tuple(int(item) for item in np.shape(payload))
    except Exception:
        return None
