from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from ..frame import SensorFrame
from .isaac_annotator_camera import MountedIsaacAnnotatorCameraSensor
from .pointcloud_camera import native_pointcloud_payload


@dataclass
class MountedIsaacMultimodalCameraSensor(MountedIsaacAnnotatorCameraSensor):
    """One render product producing aligned visual demo modalities.

    RGB, depth, normals, semantics, a pixel-aligned depth point cloud, and an
    Isaac-native world point cloud all share one camera and render product.
    """

    rgb_annotator_name: str = "rgb"
    depth_annotator_name: str = "distance_to_image_plane"
    normal_annotator_name: str = "normals"
    semantic_annotator_name: str = "semantic_segmentation"
    native_pointcloud_annotator_name: str = "pointcloud"
    native_pointcloud_include_unlabelled: bool = False
    pointcloud_preview_max_points: int = 30_000
    near_m: float = 0.2
    far_m: float = 25.0
    pointcloud_stride: int = 4
    emit_pointcloud: bool = True
    sensor_type: str = "mounted_isaac_multimodal_camera"

    def __post_init__(self) -> None:
        self.annotator_names = (
            self.rgb_annotator_name,
            self.depth_annotator_name,
            self.normal_annotator_name,
            self.semantic_annotator_name,
            self.native_pointcloud_annotator_name,
        )
        init_params = {
            name: dict(params)
            for name, params in self.annotator_init_params.items()
        }
        semantic_params = {
            "colorize": True,
            **init_params.get(self.semantic_annotator_name, {}),
        }
        init_params[self.semantic_annotator_name] = semantic_params
        native_pointcloud_params = {
            "includeUnlabelled": bool(
                self.native_pointcloud_include_unlabelled
            ),
            **init_params.get(self.native_pointcloud_annotator_name, {}),
        }
        init_params[
            self.native_pointcloud_annotator_name
        ] = native_pointcloud_params
        self.annotator_init_params = init_params

    def process_annotator_data(self, raw_data: dict[str, Any]) -> dict[str, Any]:
        rgb_raw = _unwrap_annotator_data(raw_data.get(self.rgb_annotator_name))
        depth_raw = _unwrap_annotator_data(raw_data.get(self.depth_annotator_name))
        normal_raw = _unwrap_annotator_data(raw_data.get(self.normal_annotator_name))
        semantic_output = raw_data.get(self.semantic_annotator_name)
        semantic_raw = _unwrap_annotator_data(semantic_output)
        native_pointcloud = native_pointcloud_payload(
            raw_data.get(self.native_pointcloud_annotator_name),
            preview_max_points=self.pointcloud_preview_max_points,
        )

        rgb_u8 = _as_rgb_u8(rgb_raw)
        depth_m = _as_depth_m(depth_raw)
        normal_map = _as_normal_map(normal_raw)
        normal_rgb_u8 = _normal_preview_u8(normal_map)
        semantic_rgb_u8 = _as_rgb_u8(semantic_raw)
        semantic_info = _annotator_info(semantic_output)
        image_resolution = _image_resolution(depth_m) or tuple(self.resolution)
        camera_intrinsics_px = camera_intrinsics_pixels(
            width=int(image_resolution[0]),
            height=int(image_resolution[1]),
            focal_length=float(self.focal_length),
            horizontal_aperture=float(self.horizontal_aperture),
            vertical_aperture=float(self.vertical_aperture),
        )

        pointcloud_xyz = None
        pointcloud_rgb_u8 = None
        if self.emit_pointcloud and depth_m is not None:
            pointcloud_xyz, pointcloud_rgb_u8 = depth_to_pointcloud(
                depth_m,
                rgb_u8=rgb_u8,
                focal_length=float(self.focal_length),
                horizontal_aperture=float(self.horizontal_aperture),
                vertical_aperture=float(self.vertical_aperture),
                near_m=float(self.near_m),
                far_m=float(self.far_m),
                stride=max(1, int(self.pointcloud_stride)),
            )

        result = {
            "rgb_u8": rgb_u8,
            "depth_m": depth_m,
            "normal_map": normal_map,
            "normal_rgb_u8": normal_rgb_u8,
            "semantic_rgb_u8": semantic_rgb_u8,
            "semantic_info": semantic_info,
            "semantic_id_to_labels": semantic_info.get("idToLabels", {}),
            "pointcloud_xyz": pointcloud_xyz,
            "pointcloud_rgb_u8": pointcloud_rgb_u8,
            "pointcloud_coordinate_frame": "camera_optical_x_right_y_up_z_forward",
            "pointcloud_stride": max(1, int(self.pointcloud_stride)),
            "camera_intrinsics_px": camera_intrinsics_px,
            "resolution": self.resolution,
            "depth_resolution": image_resolution,
            "normal_resolution": _image_resolution(normal_map),
            "semantic_resolution": _image_resolution(semantic_rgb_u8),
            "depth_encoding": "float32_meters_distance_to_image_plane",
            "normal_encoding": "float32_xyz_unit",
            "near_m": float(self.near_m),
            "far_m": float(self.far_m),
            "statistics": _multimodal_statistics(depth_m, pointcloud_xyz),
            "raw_annotator_shapes": {
                name: _shape_of(value)
                for name, value in raw_data.items()
            },
        }
        result.update(native_pointcloud)
        result["statistics"].update(
            {
                "native_point_count": native_pointcloud[
                    "pointcloud_world_statistics"
                ]["point_count"],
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
                "visualization_mode": "render_product",
                "visual_output": "multimodal_render_product",
                "requires_external_labels": True,
                "modalities": (
                    "rgb",
                    "depth",
                    "normals",
                    "semantic_segmentation",
                    "pointcloud_from_depth",
                    "pointcloud_native_world",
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


def camera_intrinsics_pixels(
    *,
    width: int,
    height: int,
    focal_length: float,
    horizontal_aperture: float,
    vertical_aperture: float,
) -> dict[str, float]:
    if width <= 0 or height <= 0:
        raise ValueError("Camera image dimensions must be positive.")
    if (
        focal_length <= 0.0
        or horizontal_aperture <= 0.0
        or vertical_aperture <= 0.0
    ):
        raise ValueError("Camera focal length and apertures must be positive.")
    return {
        "fx": float(width) * float(focal_length) / float(horizontal_aperture),
        "fy": float(height) * float(focal_length) / float(vertical_aperture),
        "cx": (float(width) - 1.0) * 0.5,
        "cy": (float(height) - 1.0) * 0.5,
    }


def depth_to_pointcloud(
    depth_m: Any,
    *,
    rgb_u8: Any | None,
    focal_length: float,
    horizontal_aperture: float,
    vertical_aperture: float,
    near_m: float,
    far_m: float,
    stride: int = 1,
) -> tuple[np.ndarray, np.ndarray | None]:
    """Project image-plane depth into a compact camera-frame point cloud."""

    depth = _as_depth_m(depth_m)
    if depth is None:
        return np.empty((0, 3), dtype=np.float32), None

    height, width = depth.shape
    intrinsics = camera_intrinsics_pixels(
        width=width,
        height=height,
        focal_length=focal_length,
        horizontal_aperture=horizontal_aperture,
        vertical_aperture=vertical_aperture,
    )
    step = max(1, int(stride))
    sample_v = np.arange(0, height, step, dtype=np.float32)
    sample_u = np.arange(0, width, step, dtype=np.float32)
    grid_u, grid_v = np.meshgrid(sample_u, sample_v)
    sampled_depth = depth[::step, ::step]

    valid = (
        np.isfinite(sampled_depth)
        & (sampled_depth >= float(near_m))
        & (sampled_depth <= float(far_m))
    )
    if not np.any(valid):
        return np.empty((0, 3), dtype=np.float32), None

    fx = intrinsics["fx"]
    fy = intrinsics["fy"]
    cx = intrinsics["cx"]
    cy = intrinsics["cy"]

    z = sampled_depth[valid]
    x = (grid_u[valid] - cx) * z / fx
    y = -(grid_v[valid] - cy) * z / fy
    points = np.stack((x, y, z), axis=1).astype(np.float32, copy=False)

    colors = None
    rgb = _as_rgb_u8(rgb_u8)
    if rgb is not None and rgb.shape[:2] == depth.shape:
        colors = np.ascontiguousarray(rgb[::step, ::step, :3][valid])
    return np.ascontiguousarray(points), colors


def _unwrap_annotator_data(value: Any) -> Any:
    if isinstance(value, dict) and "data" in value:
        return value.get("data")
    return value


def _annotator_info(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    info = value.get("info")
    return dict(info) if isinstance(info, dict) else {}


def _as_rgb_u8(value: Any) -> np.ndarray | None:
    if value is None:
        return None
    try:
        image = np.asarray(value)
    except Exception:
        return None
    if image.ndim == 2:
        image = np.repeat(image[:, :, None], 3, axis=2)
    if image.ndim != 3 or image.shape[2] < 3:
        return None

    image = image[:, :, :3]
    if image.dtype == np.uint8:
        return np.ascontiguousarray(image)
    image = image.astype(np.float32, copy=False)
    finite = image[np.isfinite(image)]
    if finite.size and float(finite.max()) <= 1.0:
        image = image * 255.0
    image = np.nan_to_num(image, nan=0.0, posinf=255.0, neginf=0.0)
    return np.ascontiguousarray(np.clip(image, 0.0, 255.0).astype(np.uint8))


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


def _as_normal_map(value: Any) -> np.ndarray | None:
    if value is None:
        return None
    try:
        normal = np.asarray(value, dtype=np.float32)
    except Exception:
        return None
    if normal.ndim != 3 or normal.shape[2] < 3:
        return None

    normal = np.ascontiguousarray(normal[:, :, :3])
    lengths = np.linalg.norm(normal, axis=2, keepdims=True)
    valid = np.isfinite(lengths) & (lengths > 1.0e-6)
    normalized = np.zeros_like(normal, dtype=np.float32)
    np.divide(normal, lengths, out=normalized, where=valid)
    normalized[~np.isfinite(normalized)] = 0.0
    return np.ascontiguousarray(normalized)


def _normal_preview_u8(normal_map: np.ndarray | None) -> np.ndarray | None:
    if normal_map is None:
        return None
    encoded = np.clip((normal_map * 0.5 + 0.5) * 255.0, 0.0, 255.0)
    invalid = np.linalg.norm(normal_map, axis=2) <= 1.0e-6
    encoded[invalid] = 0.0
    return np.ascontiguousarray(encoded.astype(np.uint8))


def _multimodal_statistics(
    depth_m: np.ndarray | None,
    pointcloud_xyz: np.ndarray | None,
) -> dict[str, float | int | None]:
    stats: dict[str, float | int | None] = {
        "min_m": None,
        "max_m": None,
        "mean_m": None,
        "point_count": int(len(pointcloud_xyz)) if pointcloud_xyz is not None else 0,
    }
    if depth_m is None:
        return stats
    valid = depth_m[np.isfinite(depth_m) & (depth_m > 0.0)]
    if valid.size:
        stats.update(
            {
                "min_m": float(valid.min()),
                "max_m": float(valid.max()),
                "mean_m": float(valid.mean()),
            }
        )
    return stats


def _image_resolution(value: Any) -> tuple[int, int] | None:
    shape = _shape_of(value)
    if shape is None or len(shape) < 2:
        return None
    return int(shape[1]), int(shape[0])


def _shape_of(value: Any) -> tuple[int, ...] | None:
    value = _unwrap_annotator_data(value)
    if value is None:
        return None
    shape = getattr(value, "shape", None)
    return tuple(int(item) for item in shape) if shape is not None else None
