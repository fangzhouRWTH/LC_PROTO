import importlib.util
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "compose_demo_sensor_clip",
    ROOT / "scripts/compose_demo_sensor_clip.py",
)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class ComposeDemoSensorClipTest(unittest.TestCase):
    def test_multimodal_cycle_includes_native_lidar_after_camera_modalities(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            for folder in ("rgb", "depth", "normal"):
                (root / folder).mkdir()
                Image.new("RGB", (8, 6), (20, 40, 60)).save(
                    root / folder / "000000.png"
                )
            (root / "lidar").mkdir()
            np.savez_compressed(
                root / "lidar" / "000000.npz",
                xyz_world=np.asarray(
                    [[0.0, 0.0, 0.0], [1.0, 0.0, 0.5], [0.0, 1.0, 0.2]],
                    dtype=np.float32,
                ),
            )

            plan = MODULE.frame_plan(root, mode="multimodal-cycle")
            lidar_frame = MODULE.prepare_frame(
                plan[-1][0],
                label=plan[-1][1],
                output_size=(320, 180),
            )

        self.assertEqual(
            [label for _path, label in plan],
            ["RGB", "DEPTH", "SURFACE NORMAL", "NATIVE RTX LIDAR"],
        )
        self.assertEqual(lidar_frame.shape, (180, 320, 3))
        self.assertGreater(int(lidar_frame.max()), 0)

    def test_sensor_cycle_plan_keeps_modalities_in_presentation_order(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            for folder in ("rgb", "depth", "normal"):
                (root / folder).mkdir()
                for index in range(2):
                    Image.new("RGB", (8, 6), (index, 0, 0)).save(
                        root / folder / f"{index:06d}.png"
                    )

            plan = MODULE.frame_plan(root, mode="sensor-cycle")

        self.assertEqual([label for _path, label in plan], [
            "RGB", "RGB", "DEPTH", "DEPTH", "SURFACE NORMAL", "SURFACE NORMAL"
        ])

    def test_prepare_frame_outputs_requested_16_by_9_shape(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "frame.png"
            Image.new("RGB", (960, 600), (20, 40, 60)).save(path)
            frame = MODULE.prepare_frame(
                path,
                label="RGB",
                output_size=(320, 180),
            )

        self.assertEqual(frame.shape, (180, 320, 3))
        self.assertEqual(frame.dtype, np.uint8)


if __name__ == "__main__":
    unittest.main()
