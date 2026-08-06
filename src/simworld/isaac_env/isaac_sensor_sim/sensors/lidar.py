from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..annotator_runtime import ReplicatorAnnotatorRuntime
from ..base import BaseSensor, SensorDataSource
from ..camera_utils import ensure_xform_path
from ..frame import Pose3D, SensorFrame
from ..mount import SensorMountSpec
from ..pose_provider import get_world_pose
from .multimodal_camera import camera_intrinsics_pixels


LIDAR_POINTCLOUD_ANNOTATOR = "IsaacExtractRTXSensorPointCloudNoAccumulator"


@dataclass
class MountedIsaacRtxLidarSensor(BaseSensor):
    """Native RTX LiDAR with a co-located RGB inspection camera.

    The LiDAR return is produced by Isaac's RTX ray sensor, not reconstructed
    from camera depth.  The RGB camera only makes the native returns easy to
    inspect from the same origin and forward direction.
    """

    sensor_id: str
    mount: SensorMountSpec
    child_name: str = "rtx_lidar"
    rgb_camera_child_name: str = "rtx_lidar_rgb_camera"
    config_file_name: str = "Hesai_XT32_SD10"
    config_variant: str | None = None
    render_product_resolution: tuple[int, int] = (32, 32)
    rgb_resolution: tuple[int, int] = (960, 600)
    rgb_focal_length: float = 16.0
    rgb_horizontal_aperture: float = 20.0
    rgb_vertical_aperture: float = 12.5
    rgb_clipping_range: tuple[float, float] = (0.05, 1000.0)
    preview_max_points: int = 60_000
    annotator_init_delay_updates: int = 3
    background_capture: bool = False
    capture_rgb: bool = True
    sensor_type: str = "mounted_isaac_rtx_lidar"
    data_source: SensorDataSource | str = SensorDataSource.ISAAC_RTX
    _initialized: bool = field(default=False, init=False)
    _pending_activation: bool = field(default=False, init=False)
    _is_active: bool = field(default=False, init=False)
    _mount_wait_logged: bool = field(default=False, init=False)
    _active_update_count: int = field(default=0, init=False)
    _annotator_init_attempted: bool = field(default=False, init=False)
    _creation_attempted: bool = field(default=False, init=False)
    _lidar_runtime: ReplicatorAnnotatorRuntime | None = field(
        default=None,
        init=False,
    )
    _rgb_runtime: ReplicatorAnnotatorRuntime | None = field(
        default=None,
        init=False,
    )
    _warning: str | None = field(default=None, init=False)

    @property
    def frame_id(self) -> str:
        return self.mount.frame_id

    @property
    def lidar_prim_path(self) -> str:
        return self.mount.child_path(self.child_name)

    @property
    def rgb_camera_prim_path(self) -> str:
        return self.mount.child_path(self.rgb_camera_child_name)

    @property
    def is_operational(self) -> bool:
        return self._initialized

    def initialize(self) -> None:
        self.ensure_target_ready()

    def ensure_target_ready(self) -> bool:
        if self._initialized:
            return True
        if self._creation_attempted and self._warning:
            return False

        from ...isaac_adaptor import isaac_context as iscctx

        context = iscctx.get_isaac_context()
        stage = context.omni_usd.get_context().get_stage()
        if stage is None:
            return False

        parent_prim = stage.GetPrimAtPath(self.mount.parent_prim_path)
        if not parent_prim.IsValid():
            if not self._mount_wait_logged:
                print(
                    "[INFO] Mounted RTX LiDAR waiting for parent prim: "
                    f"{self.mount.parent_prim_path}"
                )
                self._mount_wait_logged = True
            return False

        try:
            self._creation_attempted = True
            _enable_rtx_lidar_extensions()
            lidar_prim = self._ensure_lidar_prim(stage, context)
            if self.capture_rgb:
                self._ensure_rgb_camera(stage, context)
        except Exception as exc:
            self._warning = str(exc)
            print(
                "[WARNING] Could not create mounted RTX LiDAR "
                f"{self.lidar_prim_path}: {exc}"
            )
            return False

        if not _is_native_rtx_lidar_prim(lidar_prim, self.config_file_name):
            actual_type = lidar_prim.GetTypeName() if lidar_prim.IsValid() else "invalid"
            self._warning = (
                "Expected a native RTX LiDAR sensor at "
                f"{self.lidar_prim_path}, got {actual_type}"
            )
            print(f"[WARNING] {self._warning}")
            return False

        self._initialized = True
        self._mount_wait_logged = False
        self._warning = None
        print(
            "[INFO] Mounted RTX LiDAR ready: "
            f"{self.lidar_prim_path} config={self.config_file_name} "
            f"rgb={self.rgb_camera_prim_path if self.capture_rgb else 'disabled'}"
        )

        if self._pending_activation:
            self.activate()
            self._pending_activation = False
        return True

    def activate(self) -> None:
        if not self._initialized:
            self._pending_activation = True
            return
        self._is_active = True
        self._active_update_count = 0
        print(f"[INFO] Activated RTX LiDAR sensor: {self.lidar_prim_path}")

    def deactivate(self) -> None:
        self._is_active = False
        self._active_update_count = 0

    def update(self, timestamp: float, dt: float) -> SensorFrame | None:
        if not self.ensure_target_ready():
            return None

        if self._is_active or self.background_capture:
            self._active_update_count += 1
            self._ensure_annotator_runtimes()

        world_pose = get_world_pose(self.lidar_prim_path)
        lidar_raw = None
        if self._lidar_runtime is not None and self._lidar_runtime.initialized:
            lidar_raw = self._lidar_runtime.get_data().get(
                LIDAR_POINTCLOUD_ANNOTATOR
            )
        payload = lidar_pointcloud_payload(lidar_raw, world_pose=world_pose)

        rgb_raw = None
        if self.capture_rgb and self._rgb_runtime is not None and self._rgb_runtime.initialized:
            rgb_raw = self._rgb_runtime.get_data().get("rgb")
        payload.update(
            {
                "rgb_u8": _as_rgb_u8(_unwrap_annotator_data(rgb_raw)),
                "lidar_prim_path": self.lidar_prim_path,
                "rgb_camera_prim_path": self.rgb_camera_prim_path,
                "lidar_config": self.config_file_name,
                "lidar_variant": self.config_variant,
                "resolution": self.rgb_resolution,
                "camera_intrinsics_px": camera_intrinsics_pixels(
                    width=int(self.rgb_resolution[0]),
                    height=int(self.rgb_resolution[1]),
                    focal_length=float(self.rgb_focal_length),
                    horizontal_aperture=float(self.rgb_horizontal_aperture),
                    vertical_aperture=float(self.rgb_vertical_aperture),
                ),
                "pointcloud_preview_max_points": int(self.preview_max_points),
                "dt": float(dt),
            }
        )
        lidar_runtime = self._lidar_runtime
        rgb_runtime = self._rgb_runtime
        warnings = tuple(
            warning
            for warning in (
                self._warning,
                lidar_runtime.warning if lidar_runtime is not None else None,
                rgb_runtime.warning if rgb_runtime is not None else None,
            )
            if warning
        )
        return SensorFrame(
            sensor_id=self.sensor_id,
            sensor_type=self.sensor_type,
            timestamp=float(timestamp),
            frame_id=self.frame_id,
            parent_frame_id=self.mount.parent_prim_path,
            world_pose=world_pose,
            data=payload,
            meta={
                "data_source": _data_source_value(self.data_source),
                "visual_output": "native_rtx_lidar_pointcloud",
                "visualization_mode": "co_located_rgb_and_lidar",
                "modalities": (
                    ("rgb", "native_lidar_xyz")
                    if self.capture_rgb
                    else ("native_lidar_xyz",)
                ),
                "annotator_names": (
                    (LIDAR_POINTCLOUD_ANNOTATOR, "rgb")
                    if self.capture_rgb
                    else (LIDAR_POINTCLOUD_ANNOTATOR,)
                ),
                "annotator_runtime_ready": bool(
                    lidar_runtime
                    and lidar_runtime.initialized
                    and (
                        not self.capture_rgb
                        or (rgb_runtime and rgb_runtime.initialized)
                    )
                ),
                "annotator_warning": "; ".join(warnings) if warnings else None,
                "render_product_path": (
                    lidar_runtime.render_product_path
                    if lidar_runtime is not None
                    else None
                ),
                "rgb_render_product_path": (
                    rgb_runtime.render_product_path
                    if rgb_runtime is not None
                    else None
                ),
                "requires_renderer_control": True,
                "requires_external_labels": False,
            },
        )

    def _ensure_lidar_prim(self, stage: Any, context: Any) -> Any:
        existing = stage.GetPrimAtPath(self.lidar_prim_path)
        if existing.IsValid():
            if not _is_native_rtx_lidar_prim(existing, self.config_file_name):
                raise RuntimeError(
                    f"Prim already exists at {self.lidar_prim_path} but is not "
                    "the requested native RTX LiDAR sensor"
                )
            lidar_prim = existing
        else:
            import omni.kit.commands

            command_path, command_parent = rtx_sensor_command_location(
                self.mount.parent_prim_path,
                self.child_name,
            )
            success, lidar_prim = omni.kit.commands.execute(
                "IsaacSensorCreateRtxLidar",
                path=command_path,
                parent=command_parent,
                config=self.config_file_name,
                force_camera_prim=True,
            )
            if not success or not lidar_prim.IsValid():
                raise RuntimeError(
                    "IsaacSensorCreateRtxLidar failed for native product "
                    f"configuration {self.config_file_name}"
                )
            if str(lidar_prim.GetPath()) != self.lidar_prim_path:
                raise RuntimeError(
                    f"RTX LiDAR was created at {lidar_prim.GetPath()}, expected "
                    f"{self.lidar_prim_path}"
                )
            print(
                "[INFO] Native RTX LiDAR plugin loaded product configuration: "
                f"{self.config_file_name}"
            )

        UsdGeom = context.pxr_usd_geom
        Gf = context.pxr_gf
        xformable = UsdGeom.Xformable(lidar_prim)
        xformable.ClearXformOpOrder()
        xformable.AddTranslateOp().Set(Gf.Vec3d(*self.mount.translation))
        xformable.AddRotateXYZOp().Set(Gf.Vec3f(*self.mount.rotation_rpy_deg))
        return lidar_prim

    def _ensure_rgb_camera(self, stage: Any, context: Any) -> None:
        UsdGeom = context.pxr_usd_geom
        Gf = context.pxr_gf
        ensure_xform_path(stage, self.mount.parent_prim_path, UsdGeom)
        camera = UsdGeom.Camera.Define(stage, self.rgb_camera_prim_path)
        camera.CreateFocalLengthAttr().Set(float(self.rgb_focal_length))
        camera.CreateHorizontalApertureAttr().Set(
            float(self.rgb_horizontal_aperture)
        )
        camera.CreateVerticalApertureAttr().Set(float(self.rgb_vertical_aperture))
        camera.CreateClippingRangeAttr().Set(
            Gf.Vec2f(
                float(self.rgb_clipping_range[0]),
                float(self.rgb_clipping_range[1]),
            )
        )

        # RTX LiDAR uses +X forward, +Y left, +Z up. USD Camera uses -Z
        # forward and +Y up. This fixed rotation makes both look along +X.
        roll, pitch, yaw = self.mount.rotation_rpy_deg
        camera_rotation = (roll + 90.0, pitch, yaw - 90.0)
        xformable = UsdGeom.Xformable(camera.GetPrim())
        xformable.ClearXformOpOrder()
        xformable.AddTranslateOp().Set(Gf.Vec3d(*self.mount.translation))
        xformable.AddRotateXYZOp().Set(Gf.Vec3f(*camera_rotation))

    def _ensure_annotator_runtimes(self) -> None:
        if self._annotator_init_attempted:
            return
        if self._active_update_count <= max(0, self.annotator_init_delay_updates):
            return

        self._annotator_init_attempted = True
        self._lidar_runtime = ReplicatorAnnotatorRuntime(
            camera_prim_path=self.lidar_prim_path,
            resolution=self.render_product_resolution,
            annotator_names=(LIDAR_POINTCLOUD_ANNOTATOR,),
            render_vars=("GenericModelOutput", "RtxSensorMetadata"),
            render_product_name=f"{self.child_name}_render_product",
            attach_render_product_path=True,
        )
        self._lidar_runtime.initialize()
        if self.capture_rgb:
            self._rgb_runtime = ReplicatorAnnotatorRuntime(
                camera_prim_path=self.rgb_camera_prim_path,
                resolution=self.rgb_resolution,
                annotator_names=("rgb",),
                render_product_name=f"{self.rgb_camera_child_name}_render_product",
            )
            self._rgb_runtime.initialize()


def lidar_pointcloud_payload(
    raw_output: Any,
    *,
    world_pose: Pose3D | None = None,
) -> dict[str, Any]:
    """Normalize Isaac's native no-accumulator LiDAR XYZ output."""

    raw_points = _unwrap_annotator_data(raw_output)
    try:
        points = np.asarray(raw_points, dtype=np.float32)
    except Exception:
        points = np.empty((0, 3), dtype=np.float32)
    if points.size and points.size % 3 == 0:
        points = points.reshape((-1, 3))
    elif points.ndim != 2 or points.shape[-1:] != (3,):
        points = np.empty((0, 3), dtype=np.float32)

    if len(points):
        ranges = np.linalg.norm(points[:, :3], axis=1)
        valid = np.all(np.isfinite(points[:, :3]), axis=1) & (ranges > 1.0e-4)
        points = np.ascontiguousarray(points[valid, :3])
        ranges = np.ascontiguousarray(ranges[valid].astype(np.float32))
    else:
        points = np.empty((0, 3), dtype=np.float32)
        ranges = np.empty((0,), dtype=np.float32)

    points_world = (
        transform_lidar_points_to_world(points, world_pose)
        if world_pose is not None
        else None
    )
    points_optical = lidar_iso_to_camera_optical(points)
    colors = lidar_range_colors_u8(ranges)
    status = "ready" if len(points) else "waiting_for_returns"
    info = raw_output.get("info") if isinstance(raw_output, dict) else None
    return {
        "lidar_status": status,
        "lidar_xyz_sensor": points,
        "lidar_xyz_world": points_world,
        "lidar_xyz_camera_optical": points_optical,
        "lidar_range_m": ranges,
        "lidar_coordinate_frame": "iso8855_x_forward_y_left_z_up",
        "lidar_world_coordinate_frame": "world" if points_world is not None else None,
        "lidar_return_batch": "per_render_frame",
        "lidar_accumulated": False,
        "lidar_annotator_info": dict(info) if isinstance(info, dict) else {},
        "pointcloud_xyz": points_optical,
        "pointcloud_xyz_world": points_world,
        "pointcloud_rgb_u8": colors,
        "pointcloud_rgb_u8_world": colors,
        "pointcloud_coordinate_frame": "camera_optical_x_right_y_up_z_forward",
        "pointcloud_source": (
            "isaac_rtx_lidar_extract_pointcloud_no_accumulator"
        ),
        "pointcloud_return_batch": "per_render_frame",
        "pointcloud_accumulated": False,
        "statistics": lidar_statistics(ranges),
    }


def rtx_sensor_command_location(
    parent_prim_path: str,
    child_name: str,
) -> tuple[str, str]:
    """Return command arguments that stay absolute under a stage default prim."""

    parent = str(parent_prim_path).rstrip("/") or "/"
    child = str(child_name).strip("/")
    if not child:
        raise ValueError("RTX sensor child name must not be empty.")
    return f"/{child}", parent


def _is_native_rtx_lidar_prim(prim: Any, config_name: str) -> bool:
    if not prim.IsValid():
        return False
    if prim.GetTypeName() == "OmniLidar":
        return True
    if prim.GetTypeName() != "Camera":
        return False

    def attribute_value(name: str) -> Any:
        attribute = prim.GetAttribute(name)
        return attribute.Get() if attribute and attribute.IsValid() else None

    return (
        str(attribute_value("cameraSensorType")) == "lidar"
        and str(attribute_value("sensorModelPluginName"))
        == "omni.sensors.nv.lidar.lidar_core.plugin"
        and str(attribute_value("sensorModelConfig")) == config_name
    )


def lidar_iso_to_camera_optical(points_sensor: Any) -> np.ndarray:
    points = np.asarray(points_sensor, dtype=np.float32).reshape((-1, 3))
    if len(points) == 0:
        return np.empty((0, 3), dtype=np.float32)
    return np.ascontiguousarray(
        np.column_stack((-points[:, 1], points[:, 2], points[:, 0]))
    )


def transform_lidar_points_to_world(
    points_sensor: Any,
    world_pose: Pose3D,
) -> np.ndarray:
    points = np.asarray(points_sensor, dtype=np.float32).reshape((-1, 3))
    quaternion = np.asarray(world_pose.orientation_wxyz, dtype=np.float32)
    norm = float(np.linalg.norm(quaternion))
    if not np.isfinite(norm) or norm <= 1.0e-12:
        quaternion = np.asarray((1.0, 0.0, 0.0, 0.0), dtype=np.float32)
    else:
        quaternion = quaternion / norm
    w, x, y, z = quaternion
    quaternion_vector = np.asarray((x, y, z), dtype=np.float32)
    cross_1 = np.cross(quaternion_vector, points)
    rotated = points + (2.0 * w * cross_1) + (
        2.0 * np.cross(quaternion_vector, cross_1)
    )
    return np.ascontiguousarray(
        rotated + np.asarray(world_pose.position, dtype=np.float32)
    )


def lidar_range_colors_u8(ranges_value: Any) -> np.ndarray:
    ranges = np.asarray(ranges_value, dtype=np.float32).reshape(-1)
    if len(ranges) == 0:
        return np.empty((0, 3), dtype=np.uint8)
    finite = ranges[np.isfinite(ranges)]
    if len(finite):
        near = float(np.percentile(finite, 1.0))
        far = float(np.percentile(finite, 99.0))
    else:
        near, far = 0.0, 1.0
    if far <= near:
        far = near + 1.0
    normalized = 1.0 - np.clip((ranges - near) / (far - near), 0.0, 1.0)
    red = np.clip(1.5 - np.abs(4.0 * normalized - 3.0), 0.0, 1.0)
    green = np.clip(1.5 - np.abs(4.0 * normalized - 2.0), 0.0, 1.0)
    blue = np.clip(1.5 - np.abs(4.0 * normalized - 1.0), 0.0, 1.0)
    return np.ascontiguousarray(
        (np.stack((red, green, blue), axis=1) * 255.0).astype(np.uint8)
    )


def lidar_statistics(ranges_value: Any) -> dict[str, float | int | None]:
    ranges = np.asarray(ranges_value, dtype=np.float32).reshape(-1)
    finite = ranges[np.isfinite(ranges)]
    return {
        "point_count": int(len(ranges)),
        "min_range_m": float(np.min(finite)) if len(finite) else None,
        "max_range_m": float(np.max(finite)) if len(finite) else None,
        "mean_range_m": float(np.mean(finite)) if len(finite) else None,
    }


def _unwrap_annotator_data(value: Any) -> Any:
    if isinstance(value, dict) and "data" in value:
        return value.get("data")
    return value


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
        image = image.astype(np.float32, copy=False)
        finite = image[np.isfinite(image)]
        if finite.size and float(finite.max()) <= 1.0:
            image = image * 255.0
        image = np.nan_to_num(image, nan=0.0, posinf=255.0, neginf=0.0)
        image = np.clip(image, 0.0, 255.0).astype(np.uint8)
    return np.ascontiguousarray(image)


def _enable_rtx_lidar_extensions() -> None:
    import omni.kit.app

    manager = omni.kit.app.get_app().get_extension_manager()
    for extension_id in ("isaacsim.sensors.rtx", "omni.sensors.nv.lidar"):
        if not manager.is_extension_enabled(extension_id):
            manager.set_extension_enabled_immediate(extension_id, True)


def _data_source_value(value: Any) -> str:
    return getattr(value, "value", str(value))
