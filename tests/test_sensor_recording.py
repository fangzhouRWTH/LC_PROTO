import json
import pathlib
import tempfile
import unittest

import numpy as np

from isaac_env.isaac_sensor_sim.frame import Pose3D, SensorFrame
from isaac_env.isaac_sensor_sim.recording import SensorFrameSequenceWriter


def _frame(*, normal_shape=(2, 3, 3)) -> SensorFrame:
    rgb = np.arange(18, dtype=np.uint8).reshape(2, 3, 3)
    depth = np.asarray([[0.2, 1.0, 25.0], [0.0, 5.0, np.inf]], dtype=np.float32)
    normal = np.full(normal_shape, 127, dtype=np.uint8)
    return SensorFrame(
        sensor_id="multimodal_view",
        sensor_type="mounted_isaac_multimodal_camera",
        timestamp=0.0,
        frame_id="robot/multimodal_camera",
        parent_frame_id="robot",
        world_pose=Pose3D(
            position=(0.0, 0.0, 0.0),
            orientation_wxyz=(1.0, 0.0, 0.0, 0.0),
        ),
        data={
            "rgb_u8": rgb,
            "depth_m": depth,
            "normal_rgb_u8": normal,
            "near_m": 0.2,
            "far_m": 25.0,
        },
    )


def _lidar_frame(*, timestamp=0.5) -> SensorFrame:
    xyz_sensor = np.asarray(
        [[4.0, 0.0, 0.0], [6.0, 1.0, 0.5]],
        dtype=np.float32,
    )
    return SensorFrame(
        sensor_id="lidar_view",
        sensor_type="mounted_isaac_rtx_lidar",
        timestamp=timestamp,
        frame_id="robot/rtx_lidar",
        parent_frame_id="robot",
        world_pose=Pose3D(
            position=(1.0, 2.0, 3.0),
            orientation_wxyz=(1.0, 0.0, 0.0, 0.0),
        ),
        data={
            "lidar_xyz_sensor": xyz_sensor,
            "lidar_xyz_world": xyz_sensor + np.asarray([1.0, 2.0, 3.0]),
            "lidar_range_m": np.linalg.norm(xyz_sensor, axis=1),
        },
    )


class SensorFrameSequenceWriterTest(unittest.TestCase):
    def test_writes_synchronized_native_lidar_npz_when_enabled(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            writer = SensorFrameSequenceWriter(
                output_dir=pathlib.Path(temp_dir),
                fps=2.0,
                max_frames=1,
                write_lidar=True,
            )
            frames = {
                "multimodal_view": _frame(),
                "lidar_view": _lidar_frame(),
            }

            self.assertTrue(writer.maybe_write(timestamp=0.5, frames=frames))

            root = pathlib.Path(temp_dir)
            lidar_path = root / "lidar" / "000000.npz"
            self.assertTrue(lidar_path.is_file())
            with np.load(lidar_path, allow_pickle=False) as lidar:
                np.testing.assert_allclose(
                    lidar["xyz_sensor"],
                    [[4.0, 0.0, 0.0], [6.0, 1.0, 0.5]],
                )
                np.testing.assert_allclose(lidar["sensor_position_world"], [1, 2, 3])
                self.assertEqual(float(lidar["timestamp_s"]), 0.5)

            manifest = json.loads((root / "manifest.json").read_text())
            self.assertIn("native_lidar_pointcloud", manifest["modalities"])
            self.assertEqual(manifest["lidar"]["frame_count"], 1)
            self.assertEqual(manifest["lidar"]["point_counts"], [2])
            self.assertEqual(
                manifest["lidar"]["return_batch"],
                "per_render_frame_no_accumulator",
            )

    def test_lidar_recording_waits_for_nonempty_native_returns(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            writer = SensorFrameSequenceWriter(
                output_dir=pathlib.Path(temp_dir),
                max_frames=1,
                write_lidar=True,
            )
            frames = {
                "multimodal_view": _frame(),
                "lidar_view": _lidar_frame(),
            }
            frames["lidar_view"].data["lidar_xyz_sensor"] = np.empty(
                (0, 3),
                dtype=np.float32,
            )

            self.assertFalse(writer.maybe_write(timestamp=0.5, frames=frames))
            self.assertEqual(writer.frame_count, 0)

    def test_writes_aligned_modalities_at_requested_cadence(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            writer = SensorFrameSequenceWriter(
                output_dir=pathlib.Path(temp_dir),
                fps=2.0,
                max_frames=2,
                start_time_s=0.5,
            )
            frames = {"multimodal_view": _frame()}

            self.assertFalse(writer.maybe_write(timestamp=0.0, frames=frames))
            self.assertTrue(writer.maybe_write(timestamp=0.5, frames=frames))
            self.assertFalse(writer.maybe_write(timestamp=0.7, frames=frames))
            self.assertTrue(writer.maybe_write(timestamp=1.0, frames=frames))
            self.assertTrue(writer.complete)

            root = pathlib.Path(temp_dir)
            for modality in ("rgb", "depth", "normal"):
                self.assertTrue((root / modality / "000000.png").is_file())
                self.assertTrue((root / modality / "000001.png").is_file())

            manifest = json.loads((root / "manifest.json").read_text())
            self.assertEqual(manifest["frame_count"], 2)
            self.assertEqual(manifest["resolution"], [3, 2])
            self.assertTrue(manifest["complete"])
            self.assertEqual(manifest["start_time_s"], 0.5)
            self.assertEqual(manifest["timestamps_s"], [0.5, 1.0])
            self.assertEqual(
                manifest["camera_world_poses"],
                [
                    {
                        "position": [0.0, 0.0, 0.0],
                        "orientation_wxyz": [1.0, 0.0, 0.0, 0.0],
                    },
                    {
                        "position": [0.0, 0.0, 0.0],
                        "orientation_wxyz": [1.0, 0.0, 0.0, 0.0],
                    },
                ],
            )

    def test_skips_frame_when_modalities_are_not_aligned(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            writer = SensorFrameSequenceWriter(
                output_dir=pathlib.Path(temp_dir),
                fps=25.0,
                max_frames=1,
            )
            wrote = writer.maybe_write(
                timestamp=0.0,
                frames={"multimodal_view": _frame(normal_shape=(1, 3, 3))},
            )
            self.assertFalse(wrote)
            self.assertEqual(writer.frame_count, 0)

    def test_rejects_non_positive_fps(self):
        with self.assertRaisesRegex(ValueError, "greater than zero"):
            SensorFrameSequenceWriter(fps=0.0)


if __name__ == "__main__":
    unittest.main()
