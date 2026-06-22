"""Regression tests for block road-width offsets and SpaceGen-compatible corner rounding."""

import json
import unittest
from copy import deepcopy
from pathlib import Path

from shapely.geometry import Polygon

from block_generator import InputValidationError, apply_corner_rounding, build_result


ROOT = Path(__file__).resolve().parents[1]


class BlockGeneratorTests(unittest.TestCase):
    def test_fixture_generates_rounded_corners_inside_road_width_blocks(self) -> None:
        with (ROOT / "0_json" / "urban_scene_input.json").open(encoding="utf-8") as handle:
            scene = json.load(handle)
        result = build_result(scene, tolerance=0.1, min_block_area_sqm=1.0)
        block_zones = result["generated"]["block_zones"]

        self.assertEqual(len(block_zones["blocks"]), 4)
        self.assertEqual(len(block_zones["corners"]), 16)
        for block in block_zones["blocks"]:
            pre_round = Polygon(block["road_width_adjusted_polygon"])
            rounded = Polygon(block["polygon"])
            self.assertTrue(pre_round.is_valid)
            self.assertTrue(rounded.is_valid)
            self.assertTrue(pre_round.buffer(1e-6).covers(rounded))
            self.assertEqual(len(block["corner_ids"]), 4)
            self.assertGreater(len(block["polygon"]), len(block["road_width_adjusted_polygon"]))

        first_block_radii = [corner["radius_m"] for corner in block_zones["corners"][:4]]
        self.assertEqual(first_block_radii, [9.0, 6.5, 9.0, 12.0])

    def test_corner_rounding_rejects_a_concave_block(self) -> None:
        concave_block = {
            "id": "concave",
            "polygon": [[0, 0], [4, 0], [4, 4], [2, 2], [0, 4], [0, 0]],
            "boundary_metadata": [
                {"road_id": f"road_{index}", "road_class": "local"}
                for index in range(5)
            ],
        }
        with self.assertRaises(InputValidationError):
            apply_corner_rounding([concave_block])

    def test_missing_road_width_uses_embedded_class_default(self) -> None:
        with (ROOT / "0_json" / "urban_scene_input.json").open(encoding="utf-8") as handle:
            scene = json.load(handle)
        scene = deepcopy(scene)
        scene["inputs"]["roads"][0].pop("width_m")
        result = build_result(scene, tolerance=0.1, min_block_area_sqm=1.0)
        segments = result["generated"]["block_zones"]["road_network"]["road_segments"]
        source_segments = [item for item in segments if item["road_id"] == "road_ns_001"]
        self.assertTrue(source_segments)
        self.assertTrue(all(item["width_m"] == 40.0 for item in source_segments))
        self.assertTrue(all(item["width_source"] == "embedded_default" for item in source_segments))


if __name__ == "__main__":
    unittest.main()
