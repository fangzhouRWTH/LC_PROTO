import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from isaac_env.isaac_sensor_sim.diagnostics import (
    _lidar_preview_grid_u8,
    _write_pointcloud_ply,
)
from isaac_env.isaac_sensor_sim.frame import Pose3D
from isaac_env.isaac_sensor_sim.mount import SensorMountSpec
from isaac_env.isaac_sensor_sim.presets import create_sensor_rig
from isaac_env.isaac_sensor_sim.sensors.lidar import (
    MountedIsaacRtxLidarSensor,
    lidar_iso_to_camera_optical,
    lidar_pointcloud_payload,
    rtx_sensor_command_location,
    transform_lidar_points_to_world,
)


class LidarSensorTest(unittest.TestCase):
    def test_rtx_command_uses_explicit_parent_instead_of_stage_default_prim(self):
        self.assertEqual(
            rtx_sensor_command_location("/World", "lidar_demo_sensor"),
            ("/lidar_demo_sensor", "/World"),
        )
        self.assertEqual(
            rtx_sensor_command_location("/World/Go2/base/", "/rtx_lidar/"),
            ("/rtx_lidar", "/World/Go2/base"),
        )

    def test_background_capture_initializes_returns_without_stealing_active_view(self):
        sensor = MountedIsaacRtxLidarSensor(
            sensor_id="lidar_view",
            mount=SensorMountSpec(
                parent_prim_path="/World/Robot",
                frame_id="robot/rtx_lidar",
            ),
            background_capture=True,
            annotator_init_delay_updates=0,
        )
        sensor._initialized = True
        pose = Pose3D(
            position=(1.0, 2.0, 3.0),
            orientation_wxyz=(1.0, 0.0, 0.0, 0.0),
        )

        with patch(
            "isaac_env.isaac_sensor_sim.sensors.lidar.get_world_pose",
            return_value=pose,
        ), patch.object(sensor, "_ensure_annotator_runtimes") as ensure_runtimes:
            frame = sensor.update(timestamp=1.25, dt=1.0 / 60.0)

        ensure_runtimes.assert_called_once_with()
        self.assertFalse(sensor._is_active)
        self.assertEqual(frame.sensor_id, "lidar_view")
        self.assertEqual(frame.timestamp, 1.25)

    def test_native_extractor_payload_preserves_lidar_xyz(self):
        raw = {
            "data": np.asarray(
                [[5.0, 0.0, 0.0], [8.0, 2.0, 1.0], [np.nan, 0.0, 0.0]],
                dtype=np.float32,
            ),
            "info": {"transform": np.eye(4, dtype=np.float32)},
        }
        payload = lidar_pointcloud_payload(
            raw,
            world_pose=Pose3D(
                position=(1.0, 2.0, 3.0),
                orientation_wxyz=(1.0, 0.0, 0.0, 0.0),
            ),
        )

        self.assertEqual(payload["lidar_status"], "ready")
        self.assertEqual(payload["statistics"]["point_count"], 2)
        self.assertEqual(
            payload["pointcloud_source"],
            "isaac_rtx_lidar_extract_pointcloud_no_accumulator",
        )
        self.assertEqual(payload["pointcloud_return_batch"], "per_render_frame")
        self.assertFalse(payload["pointcloud_accumulated"])
        np.testing.assert_allclose(
            payload["lidar_xyz_sensor"],
            [[5.0, 0.0, 0.0], [8.0, 2.0, 1.0]],
        )
        np.testing.assert_allclose(
            payload["lidar_xyz_world"],
            [[6.0, 2.0, 3.0], [9.0, 4.0, 4.0]],
        )
        np.testing.assert_allclose(
            payload["lidar_xyz_camera_optical"],
            [[0.0, 0.0, 5.0], [-2.0, 1.0, 8.0]],
        )

    def test_lidar_iso_axes_map_to_camera_optical_axes(self):
        optical = lidar_iso_to_camera_optical(
            [[2.0, 0.0, 0.0], [2.0, 1.0, 0.0], [2.0, 0.0, 1.0]]
        )
        np.testing.assert_allclose(
            optical,
            [[0.0, 0.0, 2.0], [-1.0, 0.0, 2.0], [0.0, 1.0, 2.0]],
        )

    def test_world_transform_uses_lidar_pose(self):
        half_angle = math.radians(45.0)
        pose = Pose3D(
            position=(1.0, 2.0, 0.0),
            orientation_wxyz=(
                math.cos(half_angle),
                0.0,
                0.0,
                math.sin(half_angle),
            ),
        )
        transformed = transform_lidar_points_to_world([[2.0, 0.0, 0.0]], pose)
        np.testing.assert_allclose(transformed, [[1.0, 4.0, 0.0]], atol=1e-5)

    def test_lidar_preview_shows_rgb_aligned_and_oblique_views(self):
        points_sensor = np.asarray(
            [[4.0, 0.0, 0.0], [6.0, 1.0, 0.5], [8.0, -1.0, -0.5]],
            dtype=np.float32,
        )
        preview = _lidar_preview_grid_u8(
            {
                "lidar_status": "ready",
                "lidar_config": "Hesai_XT32_SD10",
                "lidar_xyz_sensor": points_sensor,
                "lidar_xyz_camera_optical": lidar_iso_to_camera_optical(
                    points_sensor
                ),
                "pointcloud_xyz_world": points_sensor,
                "pointcloud_rgb_u8": np.asarray(
                    [[255, 0, 0], [0, 255, 0], [0, 0, 255]],
                    dtype=np.uint8,
                ),
                "pointcloud_rgb_u8_world": np.asarray(
                    [[255, 0, 0], [0, 255, 0], [0, 0, 255]],
                    dtype=np.uint8,
                ),
                "rgb_u8": np.full((60, 96, 3), 80, dtype=np.uint8),
                "camera_intrinsics_px": {
                    "fx": 76.8,
                    "fy": 76.8,
                    "cx": 47.5,
                    "cy": 29.5,
                },
                "resolution": (96, 60),
                "statistics": {
                    "point_count": 3,
                    "min_range_m": 4.0,
                    "max_range_m": 8.1,
                },
            }
        )
        self.assertEqual(preview.shape, (720, 1280, 3))
        self.assertEqual(preview.dtype, np.uint8)
        self.assertGreater(int(preview.max()), 0)

    def test_lidar_uses_native_rtx_plugin_and_extractor(self):
        repo_root = Path(__file__).resolve().parents[1]
        source = (
            repo_root
            / "src/simworld/isaac_env/isaac_sensor_sim/sensors/lidar.py"
        ).read_text(encoding="utf-8")
        self.assertIn('"IsaacSensorCreateRtxLidar"', source)
        self.assertIn("force_camera_prim=True", source)
        self.assertIn(
            '"omni.sensors.nv.lidar.lidar_core.plugin"',
            source,
        )
        self.assertIn(
            '"IsaacExtractRTXSensorPointCloudNoAccumulator"',
            source,
        )

    def test_lidar_profile_uses_real_product_config(self):
        rig = create_sensor_rig(
            "lidar",
            robot_type="none",
            robot_root_prim_path="/World",
        )
        self.assertEqual(rig.rig_id, "lidar_demo_rig")
        self.assertEqual(rig.sensor_ids(), ("lidar_view",))
        lidar = rig.get_sensor("lidar_view")
        self.assertIsInstance(lidar, MountedIsaacRtxLidarSensor)
        self.assertEqual(lidar.mount.translation, (-6.0, 0.0, 1.8))
        self.assertEqual(lidar.config_file_name, "Hesai_XT32_SD10")
        self.assertEqual(lidar.data_source.value, "isaac_rtx")

    def test_native_lidar_xyz_can_be_saved_as_ply(self):
        points = np.asarray(
            [[5.0, 0.0, 0.0], [8.0, 2.0, 1.0], [np.nan, 0.0, 0.0]],
            dtype=np.float32,
        )
        colors = np.asarray(
            [[255, 0, 0], [0, 255, 0], [0, 0, 255]],
            dtype=np.uint8,
        )
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "lidar.ply"
            count = _write_pointcloud_ply(output_path, points, colors)
            payload = output_path.read_bytes()

        self.assertEqual(count, 2)
        self.assertIn(b"format binary_little_endian 1.0", payload)
        self.assertIn(b"element vertex 2", payload)
        self.assertIn(
            b"source IsaacExtractRTXSensorPointCloudNoAccumulator",
            payload,
        )

    def test_lidar_demo_uses_existing_inspection_scene(self):
        repo_root = Path(__file__).resolve().parents[1]
        scene = repo_root / "assets" / "sensor_test" / "multimodal_sensor_test.usda"
        script = repo_root / "scripts" / "run_lidar_sensor_demo.sh"
        defaults = repo_root / "scripts" / "sim_defaults.sh"
        self.assertTrue(scene.is_file())
        self.assertTrue(script.is_file())
        script_text = script.read_text(encoding="utf-8")
        defaults_text = defaults.read_text(encoding="utf-8")
        self.assertIn("lidar_demo", script_text)
        self.assertIn("lidar_view", script_text)
        self.assertIn("Hesai_XT32_SD10", script_text)
        self.assertIn("ENABLE_MOTION_BVH", script_text)
        self.assertIn("raytracingMotion/enabled=true", defaults_text)


if __name__ == "__main__":
    unittest.main()
