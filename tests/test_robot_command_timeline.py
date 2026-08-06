import json
import pathlib
import tempfile
import unittest

from isaac_env.robot_command_timeline import RobotCommandTimeline


class RobotCommandTimelineTest(unittest.TestCase):
    def test_loads_segments_and_returns_commands(self):
        payload = {
            "stop_at_end": True,
            "segments": [
                {"duration_s": 1.0, "command": [0.0, 0.0, 0.0]},
                {"duration_s": 2.0, "command": [0.4, 0.0, 0.1]},
            ],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = pathlib.Path(temp_dir) / "commands.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            timeline = RobotCommandTimeline.from_json_file(path)

        self.assertEqual(timeline.duration_s, 3.0)
        self.assertEqual(timeline.command_at(0.5), (0.0, 0.0, 0.0))
        self.assertEqual(timeline.command_at(1.5), (0.4, 0.0, 0.1))
        self.assertEqual(timeline.command_at(4.0), (0.0, 0.0, 0.0))
        self.assertFalse(timeline.complete(2.99))
        self.assertTrue(timeline.complete(3.0))

    def test_rejects_invalid_command_shape(self):
        payload = {"segments": [{"duration_s": 1.0, "command": [0.2]}]}
        with tempfile.TemporaryDirectory() as temp_dir:
            path = pathlib.Path(temp_dir) / "commands.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "must contain 3 values"):
                RobotCommandTimeline.from_json_file(path)


if __name__ == "__main__":
    unittest.main()
