import unittest
from pathlib import Path

import numpy as np

from isaac_env.isaac_sensor_sim.mount import SensorMountSpec
from isaac_env.isaac_sensor_sim.pointcloud_render import (
    pointcloud_oblique_preview_u8,
)
from isaac_env.isaac_sensor_sim.presets import create_sensor_rig
from isaac_env.isaac_sensor_sim.sensors.pointcloud_camera import (
    MountedIsaacPointCloudCameraSensor,
)


class PointCloudSensorTest(unittest.TestCase):
    def test_native_pointcloud_output_is_normalized(self):
        sensor = MountedIsaacPointCloudCameraSensor(
            sensor_id="pointcloud_view",
            mount=SensorMountSpec(
                parent_prim_path="/World",
                frame_id="scene/pointcloud_camera",
            ),
        )
        result = sensor.process_annotator_data(
            {
                "pointcloud": {
                    "data": np.asarray(
                        [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]],
                        dtype=np.float32,
                    ),
                    "info": {
                        "pointRgb": np.asarray(
                            [255, 0, 0, 255, 0, 255, 0, 255],
                            dtype=np.uint8,
                        ),
                        "pointNormals": np.asarray(
                            [0, 0, 1, 0, 0, 1, 0, 0],
                            dtype=np.float32,
                        ),
                        "pointSemantic": np.asarray([3, 4], dtype=np.uint32),
                        "pointInstance": np.asarray([7, 8], dtype=np.uint32),
                    },
                }
            }
        )

        self.assertEqual(result["pointcloud_xyz_world"].shape, (2, 3))
        self.assertEqual(result["pointcloud_rgb_u8"].shape, (2, 3))
        self.assertEqual(result["pointcloud_rgb_u8_world"].shape, (2, 3))
        self.assertEqual(result["pointcloud_normals_world"].shape, (2, 3))
        self.assertEqual(result["statistics"]["point_count"], 2)
        self.assertEqual(result["pointcloud_coordinate_frame"], "world")
        self.assertEqual(
            sensor.annotator_init_params["pointcloud"],
            {"includeUnlabelled": False},
        )

    def test_oblique_renderer_produces_visible_rgb_and_depth_views(self):
        axis = np.linspace(-2.0, 2.0, 32, dtype=np.float32)
        grid_x, grid_y = np.meshgrid(axis, axis)
        floor = np.stack(
            (grid_x.reshape(-1), grid_y.reshape(-1), np.zeros(grid_x.size)),
            axis=1,
        )
        wall = np.stack(
            (
                np.full(grid_x.size, 1.5),
                grid_x.reshape(-1),
                grid_y.reshape(-1) + 2.0,
            ),
            axis=1,
        )
        points = np.concatenate((floor, wall), axis=0).astype(np.float32)
        colors = np.tile(
            np.asarray([[70, 160, 240]], dtype=np.uint8),
            (len(points), 1),
        )
        data = {
            "pointcloud_xyz_world": points,
            "pointcloud_rgb_u8_world": colors,
            "pointcloud_preview_max_points": 30_000,
        }

        rgb = pointcloud_oblique_preview_u8(
            data,
            color_mode="rgb",
            size=(640, 360),
        )
        depth = pointcloud_oblique_preview_u8(
            data,
            color_mode="depth",
            size=(640, 360),
        )

        self.assertEqual(rgb.shape, (360, 640, 3))
        self.assertEqual(depth.shape, (360, 640, 3))
        self.assertGreater(np.count_nonzero(rgb - np.asarray([5, 9, 15])), 100)
        self.assertFalse(np.array_equal(rgb, depth))

    def test_pointcloud_profile_reuses_unified_multimodal_camera(self):
        rig = create_sensor_rig(
            "pointcloud",
            robot_type="none",
            robot_root_prim_path="/World",
        )
        self.assertEqual(rig.rig_id, "multimodal_demo_rig")
        self.assertEqual(rig.sensor_ids(), ("multimodal_view", "lidar_view"))
        sensor = rig.get_sensor("multimodal_view")
        self.assertIn("pointcloud", sensor.annotator_names)
        self.assertIn("rgb", sensor.annotator_names)
        self.assertEqual(sensor.resolution, (960, 600))
        self.assertFalse(rig.get_sensor("lidar_view").background_capture)
        self.assertFalse(rig.get_sensor("lidar_view").capture_rgb)

    def test_pointcloud_demo_script_exists(self):
        repo_root = Path(__file__).resolve().parents[1]
        script = repo_root / "scripts" / "run_pointcloud_sensor_demo.sh"
        self.assertTrue(script.is_file())
        script_text = script.read_text(encoding="utf-8")
        self.assertIn("multimodal_demo", script_text)
        self.assertIn("multimodal_view", script_text)


if __name__ == "__main__":
    unittest.main()
