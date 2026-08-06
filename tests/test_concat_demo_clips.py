import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "concat_demo_clips",
    ROOT / "scripts/concat_demo_clips.py",
)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class ConcatDemoClipsTest(unittest.TestCase):
    def test_builds_video_only_concat_filter(self):
        self.assertEqual(
            MODULE.concat_filter(3),
            "[0:v:0][1:v:0][2:v:0]concat=n=3:v=1:a=0[v]",
        )

    def test_rejects_single_clip(self):
        with self.assertRaisesRegex(ValueError, "At least two"):
            MODULE.concat_filter(1)


if __name__ == "__main__":
    unittest.main()
