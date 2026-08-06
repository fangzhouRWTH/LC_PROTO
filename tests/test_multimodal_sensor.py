import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from isaac_env.isaac_sensor_sim.annotator_runtime import ReplicatorAnnotatorRuntime
from isaac_env.isaac_sensor_sim.diagnostics import (
    _multimodal_preview_grid_u8,
    _pointcloud_camera_preview_u8,
    _pointcloud_world_camera_preview_u8,
)
from isaac_env.isaac_sensor_sim.frame import Pose3D
from isaac_env.isaac_sensor_sim.mount import SensorMountSpec
from isaac_env.isaac_sensor_sim.presets import create_sensor_rig
from isaac_env.isaac_sensor_sim.sensors.multimodal_camera import (
    MountedIsaacMultimodalCameraSensor,
    camera_intrinsics_pixels,
    depth_to_pointcloud,
)
from isaac_env.isaac_sensor_sim.sensors.lidar import MountedIsaacRtxLidarSensor


class MultimodalSensorTest(unittest.TestCase):
    def test_runtime_forwards_annotator_init_params(self):
        calls = []
        annotators = {}

        class FakeAnnotator:
            def __init__(self, name):
                self.name = name
                self.attached = None

            def attach(self, render_products):
                self.attached = render_products

            def get_data(self):
                return self.name

        class FakeRegistry:
            @staticmethod
            def get_annotator(name, **kwargs):
                calls.append((name, kwargs))
                annotator = FakeAnnotator(name)
                annotators[name] = annotator
                return annotator

        class FakeRenderProduct:
            path = "/Render/Product"

        rep_core = types.ModuleType("omni.replicator.core")
        rep_core.AnnotatorRegistry = FakeRegistry
        rep_core.create = types.SimpleNamespace(
            render_product=lambda camera_path, resolution: FakeRenderProduct()
        )
        omni = types.ModuleType("omni")
        replicator = types.ModuleType("omni.replicator")
        omni.replicator = replicator
        replicator.core = rep_core

        modules = {
            "omni": omni,
            "omni.replicator": replicator,
            "omni.replicator.core": rep_core,
        }
        runtime = ReplicatorAnnotatorRuntime(
            camera_prim_path="/World/Camera",
            resolution=(64, 48),
            annotator_names=("rgb", "semantic_segmentation"),
            annotator_init_params={
                "semantic_segmentation": {"colorize": True},
            },
        )
        with patch.dict(sys.modules, modules):
            self.assertTrue(runtime.initialize())

        self.assertEqual(calls[0], ("rgb", {}))
        self.assertEqual(
            calls[1],
            ("semantic_segmentation", {"init_params": {"colorize": True}}),
        )
        self.assertEqual(runtime.get_data()["rgb"], "rgb")
        self.assertEqual(annotators["rgb"].attached[0].path, "/Render/Product")

    def test_depth_projection_keeps_rgb_alignment(self):
        depth = np.full((2, 2), 2.0, dtype=np.float32)
        rgb = np.asarray(
            [
                [[255, 0, 0], [0, 255, 0]],
                [[0, 0, 255], [255, 255, 0]],
            ],
            dtype=np.uint8,
        )

        points, colors = depth_to_pointcloud(
            depth,
            rgb_u8=rgb,
            focal_length=1.0,
            horizontal_aperture=2.0,
            vertical_aperture=2.0,
            near_m=0.1,
            far_m=10.0,
        )

        np.testing.assert_allclose(
            points,
            np.asarray(
                [
                    [-1.0, 1.0, 2.0],
                    [1.0, 1.0, 2.0],
                    [-1.0, -1.0, 2.0],
                    [1.0, -1.0, 2.0],
                ],
                dtype=np.float32,
            ),
        )
        np.testing.assert_array_equal(colors, rgb.reshape(-1, 3))
        intrinsics = camera_intrinsics_pixels(
            width=2,
            height=2,
            focal_length=1.0,
            horizontal_aperture=2.0,
            vertical_aperture=2.0,
        )
        camera_view = _pointcloud_camera_preview_u8(
            points[:1],
            colors[:1],
            intrinsics_value=intrinsics,
            resolution_value=(2, 2),
        )
        np.testing.assert_array_equal(camera_view[0, 0], rgb[0, 0])

    def test_native_world_points_project_into_source_camera_view(self):
        pose = Pose3D(
            position=(1.0, 2.0, 3.0),
            # 180 degrees around camera-local/world Y: local -Z faces world +Z.
            orientation_wxyz=(0.0, 0.0, 1.0, 0.0),
        )
        colors = np.asarray([[220, 20, 10]], dtype=np.uint8)
        preview = _pointcloud_world_camera_preview_u8(
            np.asarray([[1.0, 2.0, 5.0]], dtype=np.float32),
            colors,
            world_pose=pose,
            intrinsics_value={"fx": 2.0, "fy": 2.0, "cx": 2.0, "cy": 2.0},
            resolution_value=(5, 5),
        )

        self.assertIsNotNone(preview)
        self.assertGreater(int(preview[2, 2, 0]), int(preview[2, 2, 1]))
        self.assertGreater(int(preview[2, 2, 0]), int(preview[2, 2, 2]))

    def test_sensor_parses_aligned_annotator_outputs(self):
        sensor = MountedIsaacMultimodalCameraSensor(
            sensor_id="multimodal_view",
            mount=SensorMountSpec(
                parent_prim_path="/World",
                frame_id="scene/camera",
            ),
            resolution=(4, 3),
            focal_length=2.0,
            horizontal_aperture=4.0,
            vertical_aperture=3.0,
            pointcloud_stride=1,
        )
        rgb = np.full((3, 4, 4), 128, dtype=np.uint8)
        depth = np.full((3, 4), 5.0, dtype=np.float32)
        normal = np.zeros((3, 4, 4), dtype=np.float32)
        normal[:, :, 2] = 1.0
        semantic = np.zeros((3, 4, 4), dtype=np.uint8)
        semantic[:, :, 1] = 255
        native_points = np.asarray(
            [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]],
            dtype=np.float32,
        )

        result = sensor.process_annotator_data(
            {
                "rgb": rgb,
                "distance_to_image_plane": depth,
                "normals": normal,
                "semantic_segmentation": {
                    "data": semantic,
                    "info": {"idToLabels": {"1": {"class": "road"}}},
                },
                "pointcloud": {
                    "data": native_points,
                    "info": {
                        "pointRgb": np.asarray(
                            [255, 0, 0, 255, 0, 255, 0, 255],
                            dtype=np.uint8,
                        ),
                        "pointSemantic": np.asarray([1, 1], dtype=np.uint32),
                    },
                },
            }
        )

        self.assertEqual(result["rgb_u8"].shape, (3, 4, 3))
        self.assertEqual(result["normal_map"].shape, (3, 4, 3))
        self.assertEqual(result["semantic_rgb_u8"].shape, (3, 4, 3))
        self.assertEqual(result["pointcloud_xyz"].shape, (12, 3))
        self.assertEqual(result["pointcloud_xyz_world"].shape, (2, 3))
        self.assertEqual(result["pointcloud_rgb_u8_world"].shape, (2, 3))
        self.assertEqual(result["statistics"]["point_count"], 12)
        self.assertEqual(result["statistics"]["native_point_count"], 2)
        self.assertEqual(
            result["pointcloud_coordinate_frame"],
            "camera_optical_x_right_y_up_z_forward",
        )
        self.assertEqual(result["pointcloud_world_coordinate_frame"], "world")
        self.assertEqual(
            sensor.annotator_init_params["semantic_segmentation"],
            {"colorize": True},
        )
        self.assertEqual(
            sensor.annotator_init_params["pointcloud"],
            {"includeUnlabelled": False},
        )

    def test_multimodal_profile_supports_scene_only_demo(self):
        rig = create_sensor_rig(
            "multimodal",
            robot_type="none",
            robot_root_prim_path="/World",
        )
        self.assertEqual(rig.rig_id, "multimodal_demo_rig")
        self.assertEqual(rig.sensor_ids(), ("multimodal_view", "lidar_view"))
        camera = rig.get_sensor("multimodal_view")
        lidar = rig.get_sensor("lidar_view")
        self.assertEqual(camera.mount.parent_prim_path, "/World")
        self.assertEqual(camera.mount.translation, (-7.0, 0.0, 3.5))
        self.assertEqual(camera.pointcloud_stride, 8)
        self.assertIsInstance(lidar, MountedIsaacRtxLidarSensor)
        self.assertFalse(lidar.background_capture)
        self.assertFalse(lidar.capture_rgb)
        self.assertEqual(lidar.mount.translation, camera.mount.translation)
        self.assertEqual(rig.active_sensor_id, "multimodal_view")
        self.assertEqual(
            camera.annotator_names,
            (
                "rgb",
                "distance_to_image_plane",
                "normals",
                "semantic_segmentation",
                "pointcloud",
            ),
        )

        pointcloud_alias_rig = create_sensor_rig(
            "pointcloud",
            robot_type="none",
            robot_root_prim_path="/World",
        )
        self.assertEqual(pointcloud_alias_rig.rig_id, "multimodal_demo_rig")
        self.assertEqual(
            pointcloud_alias_rig.sensor_ids(),
            ("multimodal_view", "lidar_view"),
        )

        recording_rig = create_sensor_rig(
            "multimodal",
            robot_type="none",
            robot_root_prim_path="/World",
            background_lidar=True,
        )
        self.assertTrue(recording_rig.get_sensor("lidar_view").background_capture)
        self.assertFalse(recording_rig.get_sensor("lidar_view").capture_rgb)

        go2_rig = create_sensor_rig(
            "multimodal",
            robot_type="go2",
            robot_root_prim_path="/World/Go2_demo/base",
        )
        go2_camera = go2_rig.get_sensor("multimodal_view")
        go2_lidar = go2_rig.get_sensor("lidar_view")
        self.assertEqual(go2_camera.mount.translation, (0.42, 0.0, 0.48))
        self.assertEqual(go2_lidar.mount.translation, go2_camera.mount.translation)

    def test_sensor_check_scene_contains_demo_semantics(self):
        repo_root = Path(__file__).resolve().parents[1]
        scene_path = repo_root / "assets" / "sensor_test" / "multimodal_sensor_test.usda"
        script_path = repo_root / "scripts" / "run_multimodal_sensor_demo.sh"

        scene_text = scene_path.read_text(encoding="utf-8")
        self.assertIn("SemanticsLabelsAPI:class", scene_text)
        for label in (
            "ground",
            "road",
            "building",
            "vehicle",
            "pedestrian",
            "vegetation",
            "obstacle",
        ):
            self.assertIn(f'["{label}"]', scene_text)

        script_text = script_path.read_text(encoding="utf-8")
        self.assertIn("multimodal_sensor_test.usda", script_text)
        self.assertIn("SENSOR_PROFILE", script_text)


    def test_debug_preview_builds_six_panel_grid(self):
        data = {
            "rgb_u8": np.full((6, 8, 3), 80, dtype=np.uint8),
            "depth_m": np.linspace(1.0, 8.0, 48, dtype=np.float32).reshape(6, 8),
            "normal_rgb_u8": np.full((6, 8, 3), 127, dtype=np.uint8),
            "semantic_rgb_u8": np.full((6, 8, 3), (20, 200, 40), dtype=np.uint8),
            "pointcloud_xyz": np.asarray(
                [[-1.0, 0.0, 2.0], [0.0, 0.0, 3.0], [1.0, 0.0, 4.0]],
                dtype=np.float32,
            ),
            "pointcloud_rgb_u8": np.asarray(
                [[255, 0, 0], [0, 255, 0], [0, 0, 255]],
                dtype=np.uint8,
            ),
            "pointcloud_xyz_world": np.asarray(
                [[-1.0, 0.0, -2.0], [0.0, 0.0, -3.0], [1.0, 0.0, -4.0]],
                dtype=np.float32,
            ),
            "pointcloud_rgb_u8_world": np.asarray(
                [[255, 0, 0], [0, 255, 0], [0, 0, 255]],
                dtype=np.uint8,
            ),
            "statistics": {
                "min_m": 1.0,
                "max_m": 8.0,
                "point_count": 3,
            },
            "resolution": (8, 6),
            "camera_intrinsics_px": {"fx": 4.0, "fy": 4.0, "cx": 3.5, "cy": 2.5},
            "pointcloud_stride": 1,
            "semantic_id_to_labels": {"1": "road"},
        }

        preview = _multimodal_preview_grid_u8(
            data,
            world_pose=Pose3D(
                position=(0.0, 0.0, 0.0),
                orientation_wxyz=(1.0, 0.0, 0.0, 0.0),
            ),
        )

        self.assertEqual(preview.shape, (900, 960, 3))
        self.assertEqual(preview.dtype, np.uint8)


if __name__ == "__main__":
    unittest.main()
