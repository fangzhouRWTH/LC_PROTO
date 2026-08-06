import json
import pathlib
import tempfile
import unittest

from isaac_env.camera_shot_timeline import CameraShotTimeline


class CameraShotTimelineTest(unittest.TestCase):
    def test_loads_and_smoothly_interpolates_keyframes(self):
        payload = {
            "schema": "simworld.demo_camera_timeline.v1",
            "interpolation": "smoothstep",
            "keyframes": [
                {"time_s": 0.0, "eye": [0, 0, 10], "target": [0, 0, 0]},
                {"time_s": 2.0, "eye": [4, 2, 6], "target": [2, 0, 0]},
            ],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = pathlib.Path(temp_dir) / "shot.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            timeline = CameraShotTimeline.from_json_file(path)

        self.assertEqual(timeline.duration_s, 2.0)
        self.assertEqual(timeline.sample(0.0).eye, (0.0, 0.0, 10.0))
        self.assertEqual(timeline.sample(1.0).eye, (2.0, 1.0, 8.0))
        self.assertEqual(timeline.sample(5.0).target, (2.0, 0.0, 0.0))

    def test_rejects_invalid_keyframe_times(self):
        with self.assertRaisesRegex(ValueError, "increasing"):
            CameraShotTimeline.from_json_file(
                self._write_payload(
                    [
                        {"time_s": 1, "eye": [0, 0, 1], "target": [0, 0, 0]},
                        {"time_s": 1, "eye": [1, 0, 1], "target": [0, 0, 0]},
                    ]
                )
            )

    def _write_payload(self, keyframes):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        path = pathlib.Path(temp_dir.name) / "shot.json"
        path.write_text(json.dumps({"keyframes": keyframes}), encoding="utf-8")
        return path


if __name__ == "__main__":
    unittest.main()
