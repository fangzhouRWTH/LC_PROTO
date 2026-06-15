import unittest
from pathlib import Path

from engine.scene_asset_paths import resolve_relative_asset_path


class SceneAssetPathsTest(unittest.TestCase):
    def test_resolve_relative_texture_against_scene_dir(self):
        scene_dir = Path("/proj/assets/blocks/7")
        resolved = resolve_relative_asset_path(
            "./textures/WATER00.jpg",
            scene_dir,
        )
        self.assertEqual(
            resolved,
            str((scene_dir / "textures" / "WATER00.jpg").resolve()),
        )

    def test_resolve_preserves_absolute_and_remote_paths(self):
        scene_dir = Path("/proj/assets/blocks/7")
        absolute = "/tmp/WATER00.jpg"
        self.assertEqual(
            resolve_relative_asset_path(absolute, scene_dir),
            absolute,
        )
        self.assertEqual(
            resolve_relative_asset_path("omniverse://localhost/foo.usd", scene_dir),
            "omniverse://localhost/foo.usd",
        )


if __name__ == "__main__":
    unittest.main()
