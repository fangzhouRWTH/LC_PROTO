import json
import unittest
from copy import deepcopy
from pathlib import Path

from block_zone_adjustment import (
    build_result,
    deserialise_geometry,
    _extract_boundary_segments,
    _apply_building_entrance_segments,
    _assign_boundary_types,
    _generate_colonnade_columns,
    _merge_named_hole_zone_records,
    _segment_faces_arcade,
    _segment_is_valid_arcade_bar_edge,
)
from shapely.geometry import LineString, Point, Polygon


ROOT = Path(__file__).resolve().parents[1]


class BlockZoneAdjustmentTests(unittest.TestCase):
    def test_named_building_hole_zone_is_merged_into_parent_polygon_hole(self) -> None:
        zones = [
            {
                "id": "building_block_0001",
                "block_id": "block_0001",
                "zone_type": "building",
                "source_zone_ids": ["building_block_0001"],
                "generated_from_input_ids": [],
                "generated_rules": ["test_parent"],
                "street_depths_m": [],
                "podium_depths_m": [],
                "geometry": Polygon([(0.0, 0.0), (20.0, 0.0), (20.0, 20.0), (0.0, 20.0)]),
            },
            {
                "id": "building_block_0001_hole",
                "block_id": "block_0001",
                "zone_type": "building",
                "source_zone_ids": ["building_block_0001_hole"],
                "generated_from_input_ids": [],
                "generated_rules": ["test_hole"],
                "street_depths_m": [],
                "podium_depths_m": [],
                "geometry": Polygon([(5.0, 5.0), (15.0, 5.0), (15.0, 15.0), (5.0, 15.0)]),
            },
        ]

        merged, count = _merge_named_hole_zone_records(zones)

        self.assertEqual(count, 1)
        self.assertEqual([zone["id"] for zone in merged], ["building_block_0001"])
        self.assertEqual(merged[0]["merged_hole_zone_ids"], ["building_block_0001_hole"])
        self.assertEqual(len(merged[0]["geometry"].interiors), 1)
        self.assertAlmostEqual(merged[0]["geometry"].area, 300.0)

    def test_boundary_segments_split_by_adjacent_zone_relationship(self) -> None:
        owner = {
            "id": "owner_zone",
            "block_id": "block_test",
            "zone_type": "building",
        }
        owner_geometry = Polygon([(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)])
        all_zones = [
            {**owner, "geometry": owner_geometry},
            {
                "id": "street_a",
                "block_id": "block_test",
                "zone_type": "street",
                "geometry": Polygon([(0.0, -2.0), (4.0, -2.0), (4.0, 0.0), (0.0, 0.0)]),
            },
            {
                "id": "yard_b",
                "block_id": "block_test",
                "zone_type": "yard",
                "geometry": Polygon([(4.0, -2.0), (10.0, -2.0), (10.0, 0.0), (4.0, 0.0)]),
            },
        ]

        segments = _extract_boundary_segments(owner, owner_geometry, [], all_zones)
        adjacent = [segment for segment in segments if segment["adjacent_zone_id"] in {"street_a", "yard_b"}]

        self.assertEqual(
            {
                (segment["adjacent_zone_id"], tuple(map(tuple, segment["geometry"]["points"])))
                for segment in adjacent
            },
            {
                ("street_a", ((0.0, 0.0), (4.0, 0.0))),
                ("yard_b", ((4.0, 0.0), (10.0, 0.0))),
            },
        )

    def test_building_entrance_segments_mark_short_and_split_long_boundaries(self) -> None:
        zones = [{
            "id": "building_zone",
            "block_id": "block_test",
            "zone_type": "building",
            "matched_global_input_ids": [],
            "boundary_segments": [
                {
                    "id": "building_zone_outer_01_01_01",
                    "zone_id": "building_zone",
                    "block_id": "block_test",
                    "zone_type": "building",
                    "polygon_index": 0,
                    "ring_role": "outer",
                    "segment_index": 0,
                    "split_index": 0,
                    "geometry": {"type": "Polyline2D", "points": [[0.0, 0.0], [20.0, 0.0]]},
                    "start": [0.0, 0.0],
                    "end": [20.0, 0.0],
                    "midpoint": [10.0, 0.0],
                    "length_m": 20.0,
                    "orientation_deg": 0.0,
                    "global_input_match_ids": [],
                    "has_arcade_influence": False,
                    "arcade_ids": [],
                    "has_public_passage_access": False,
                    "public_passage_access_ids": [],
                    "adjacent_zone_id": "street_zone",
                    "adjacent_zone_type": "street",
                    "adjacent_relationship": "zone_to_zone",
                    "related_zone_types": ["building", "street"],
                    "boundary_type": "zone_boundary_segment",
                    "building_entrance_ids": [],
                    "building_entrance_roles": [],
                    "adjustment_role": "building_boundary_segment",
                },
                {
                    "id": "building_zone_outer_01_02_01",
                    "zone_id": "building_zone",
                    "block_id": "block_test",
                    "zone_type": "building",
                    "polygon_index": 0,
                    "ring_role": "outer",
                    "segment_index": 1,
                    "split_index": 0,
                    "geometry": {"type": "Polyline2D", "points": [[0.0, 1.0], [8.0, 1.0]]},
                    "start": [0.0, 1.0],
                    "end": [8.0, 1.0],
                    "midpoint": [4.0, 1.0],
                    "length_m": 8.0,
                    "orientation_deg": 0.0,
                    "global_input_match_ids": [],
                    "has_arcade_influence": False,
                    "arcade_ids": [],
                    "has_public_passage_access": False,
                    "public_passage_access_ids": [],
                    "adjacent_zone_id": "yard_zone",
                    "adjacent_zone_type": "yard",
                    "adjacent_relationship": "zone_to_zone",
                    "related_zone_types": ["building", "yard"],
                    "boundary_type": "zone_boundary_segment",
                    "building_entrance_ids": [],
                    "building_entrance_roles": [],
                    "adjustment_role": "building_boundary_segment",
                },
            ],
        }]
        entrances = [
            {
                "id": "entrance_long",
                "block_id": "block_test",
                "building_zone_id": "building_zone",
                "entry_role": "main",
                "entrance_type": "commercial_building_entrance",
                "geometry": {"type": "Point2D", "coordinates": [10.0, 0.0]},
            },
            {
                "id": "entrance_short",
                "block_id": "block_test",
                "building_zone_id": "building_zone",
                "entry_role": "service",
                "entrance_type": "commercial_building_entrance",
                "geometry": {"type": "Point2D", "coordinates": [4.0, 1.0]},
            },
        ]

        _apply_building_entrance_segments(zones, entrances)
        segments = zones[0]["boundary_segments"]
        entrance_segments = [segment for segment in segments if segment["boundary_type"] == "building_entrance_segment"]

        self.assertEqual(2, len(entrance_segments))
        self.assertTrue(any(segment["geometry"]["points"] == [[6.0, 0.0], [14.0, 0.0]] for segment in entrance_segments))
        self.assertTrue(any(segment["geometry"]["points"] == [[0.0, 1.0], [8.0, 1.0]] for segment in entrance_segments))
        self.assertEqual([8.0, 8.0], sorted(segment["length_m"] for segment in entrance_segments))

    def test_colonnade_columns_generate_between_street_and_street_covered(self) -> None:
        zones = [
            {
                "id": "street_zone",
                "block_id": "block_test",
                "zone_type": "street",
                "geometry": {
                    "type": "Polygon2D",
                    "polygons": [{"outer": [[0, -2], [10, -2], [10, 0], [0, 0], [0, -2]], "holes": []}],
                },
                "boundary_segments": [{
                    "id": "street_zone_outer_01_01_01",
                    "zone_id": "street_zone",
                    "block_id": "block_test",
                    "zone_type": "street",
                    "geometry": {"type": "Polyline2D", "points": [[0.0, 0.0], [10.0, 0.0]]},
                    "adjacent_zone_id": "covered_zone",
                    "adjacent_zone_type": "street_covered",
                }],
            },
            {
                "id": "covered_zone",
                "block_id": "block_test",
                "zone_type": "street_covered",
                "geometry": {
                    "type": "Polygon2D",
                    "polygons": [{"outer": [[0, 0], [10, 0], [10, 2], [0, 2], [0, 0]], "holes": []}],
                },
                "boundary_segments": [],
            },
            {
                "id": "building_zone",
                "block_id": "block_test",
                "zone_type": "building",
                "geometry": {
                    "type": "Polygon2D",
                    "polygons": [{"outer": [[0, 2], [10, 2], [10, 4], [0, 4], [0, 2]], "holes": []}],
                },
                "boundary_segments": [],
            },
        ]

        columns = _generate_colonnade_columns(zones)

        self.assertEqual(2, len(columns))
        self.assertEqual([[2.5, 0.0], [7.5, 0.0]], [column["center_point"]["coordinates"] for column in columns])
        for column in columns:
            polygon = deserialise_geometry(column["geometry"], column["id"])
            self.assertAlmostEqual(polygon.area, 0.16, places=6)
            self.assertGreater(polygon.intersection(deserialise_geometry(zones[1]["geometry"], "covered")).area, 0.0)

    def test_boundary_type_classification_uses_adjacent_zone_and_outer_frontage(self) -> None:
        zones = [
            {
                "id": "building_zone",
                "block_id": "block_test",
                "zone_type": "building",
                "geometry": {
                    "type": "Polygon2D",
                    "polygons": [{"outer": [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]], "holes": []}],
                },
                "boundary_segments": [
                    {
                        "id": "building_to_yard",
                        "zone_id": "building_zone",
                        "block_id": "block_test",
                        "zone_type": "building",
                        "geometry": {"type": "Polyline2D", "points": [[0, 0], [10, 0]]},
                        "adjacent_zone_id": "yard_zone",
                        "adjacent_zone_type": "yard",
                        "building_entrance_ids": [],
                    },
                    {
                        "id": "building_entrance",
                        "zone_id": "building_zone",
                        "block_id": "block_test",
                        "zone_type": "building",
                        "geometry": {"type": "Polyline2D", "points": [[0, 10], [8, 10]]},
                        "adjacent_zone_id": "street_zone",
                        "adjacent_zone_type": "street",
                        "building_entrance_ids": ["entrance_001"],
                    },
                ],
            },
            {
                "id": "yard_zone",
                "block_id": "block_test",
                "zone_type": "yard",
                "geometry": {
                    "type": "Polygon2D",
                    "polygons": [{"outer": [[0, -2], [10, -2], [10, 0], [0, 0], [0, -2]], "holes": []}],
                },
                "boundary_segments": [],
            },
            {
                "id": "street_zone",
                "block_id": "block_test",
                "zone_type": "street",
                "geometry": {
                    "type": "Polygon2D",
                    "polygons": [{"outer": [[0, 10], [8, 10], [8, 14], [0, 14], [0, 10]], "holes": []}],
                },
                "boundary_segments": [{
                    "id": "street_outer",
                    "zone_id": "street_zone",
                    "block_id": "block_test",
                    "zone_type": "street",
                    "geometry": {"type": "Polyline2D", "points": [[0, 14], [8, 14]]},
                    "adjacent_zone_id": None,
                    "adjacent_zone_type": None,
                    "building_entrance_ids": [],
                }],
            },
        ]
        blocks = [{
            "id": "block_test",
            "boundary_metadata": [{
                "road_id": "road_primary",
                "road_class": "primary",
                "straight_geometry": [[0, 14], [8, 14]],
            }],
        }]

        _assign_boundary_types(zones, blocks)

        self.assertEqual("yard_boundary", zones[0]["boundary_segments"][0]["boundary_type"])
        self.assertEqual("building_entrance_main", zones[0]["boundary_segments"][1]["boundary_type"])
        self.assertEqual("block_boundary_primary", zones[2]["boundary_segments"][0]["boundary_type"])

    def test_arcade_faces_only_first_exterior_building_boundary(self) -> None:
        building = Polygon([
            (0.0, 0.0),
            (100.0, 0.0),
            (100.0, 100.0),
            (70.0, 100.0),
            (70.0, 40.0),
            (30.0, 40.0),
            (30.0, 100.0),
            (0.0, 100.0),
            (0.0, 0.0),
        ])
        arcade = LineString([(0.0, -10.0), (100.0, -10.0)])
        inward_normal = (0.0, 1.0)

        self.assertTrue(_segment_faces_arcade(arcade, inward_normal, LineString([(0.0, 0.0), (100.0, 0.0)]), building))
        self.assertFalse(_segment_faces_arcade(arcade, inward_normal, LineString([(30.0, 40.0), (70.0, 40.0)]), building))

    def test_arcade_bar_edge_requires_street_adjacency_and_rejects_depth_or_center_yard_edges(self) -> None:
        street = {"geometry": Polygon([(0.0, -20.0), (100.0, -20.0), (100.0, 0.0), (0.0, 0.0)])}
        center_yard = {"geometry": Polygon([(30.0, 40.0), (70.0, 40.0), (70.0, 80.0), (30.0, 80.0)])}
        long_street_edge = LineString([(0.0, 0.0), (100.0, 0.0)])
        short_depth_edge = LineString([(0.0, 0.0), (0.0, 20.0)])
        inner_yard_edge = LineString([(30.0, 40.0), (70.0, 40.0)])

        self.assertTrue(_segment_is_valid_arcade_bar_edge(long_street_edge, [street], [center_yard], podium_depth_m=24.0))
        self.assertFalse(_segment_is_valid_arcade_bar_edge(short_depth_edge, [street], [center_yard], podium_depth_m=24.0))
        self.assertFalse(_segment_is_valid_arcade_bar_edge(inner_yard_edge, [street], [center_yard], podium_depth_m=24.0))

    def test_fixture_creates_street_covered_and_passage_entrance_zones(self) -> None:
        with (ROOT / "0_json" / "urban_scene_block_zone_prototypes.json").open(encoding="utf-8") as handle:
            scene = json.load(handle)
        result = build_result(scene, ["building", "street", "block_entrance", "yard"])
        adjustment = result["generated"]["block_zone_adjustments"]
        self.assertEqual(adjustment["selected_zone_types"], ["building", "street", "block_entrance", "yard"])
        adjusted_zones = adjustment["adjusted_zones"]
        self.assertGreater(len(adjusted_zones), 0)

        street_covered = [zone for zone in adjusted_zones if zone["zone_type"] == "street_covered"]
        self.assertGreaterEqual(len(street_covered), 2)
        self.assertTrue(result["validation"]["block_zone_adjustment"]["street_covered_clips_building"])
        self.assertTrue(result["validation"]["block_zone_adjustment"]["same_type_merge_deferred"])
        for covered_zone in street_covered:
            self.assertTrue(covered_zone["generated_rules"][0].startswith("arcade_parallel_facade_building_clip"))
            self.assertIn("target_building_segment", covered_zone)
            self.assertIn("source_arcade_inward_strip", covered_zone)
            self.assertIn("moved_arcade_strip", covered_zone)
            self.assertAlmostEqual(
                deserialise_geometry(covered_zone["source_arcade_inward_strip"], "source strip").area,
                deserialise_geometry(covered_zone["moved_arcade_strip"], "moved strip").area,
            )
            matching_building = next(
                zone for zone in adjusted_zones
                if zone["id"] == covered_zone["source_zone_ids"][0] and zone["zone_type"] == "building"
            )
            self.assertLessEqual(
                deserialise_geometry(covered_zone["geometry"], covered_zone["id"]).intersection(
                    deserialise_geometry(matching_building["geometry"], matching_building["id"])
                ).area,
                1e-6,
            )
        public_passages = [zone for zone in adjusted_zones if zone["zone_type"] == "public_passage"]
        self.assertEqual(len(public_passages), 2)
        generated_entrances = [
            zone for zone in adjusted_zones
            if zone["zone_type"] == "block_entrance" and zone["generated_from_input_ids"]
        ]
        for passage in public_passages:
            passage_geometry = deserialise_geometry(passage["geometry"], passage["id"])
            for entrance in generated_entrances:
                if entrance["block_id"] != passage["block_id"]:
                    continue
                self.assertLessEqual(
                    passage_geometry.intersection(deserialise_geometry(entrance["geometry"], entrance["id"])).area,
                    1e-6,
                )
        for covered_zone in street_covered:
            covered_geometry = deserialise_geometry(covered_zone["geometry"], covered_zone["id"])
            for passage in public_passages:
                self.assertLessEqual(
                    covered_geometry.intersection(deserialise_geometry(passage["geometry"], passage["id"])).area,
                    1e-6,
                )
        all_generated_inputs = {item for zone in adjusted_zones for item in zone["generated_from_input_ids"]}
        self.assertIn("arcade_002", all_generated_inputs)
        self.assertIn("arcade_003", all_generated_inputs)
        self.assertIn("arcade_004", all_generated_inputs)
        self.assertNotIn("arcade_001", all_generated_inputs)
        self.assertIn("public_passage_access_001", all_generated_inputs)
        self.assertIn("public_passage_access_002", all_generated_inputs)
        for passage in public_passages:
            self.assertEqual(passage["podium_depths_m"], [24.0])
            self.assertEqual(len(passage["generated_from_input_ids"]), 2)

    def test_generated_public_passage_block_entrance_records_geometry_inputs(self) -> None:
        with (ROOT / "0_json" / "urban_scene_block_zone_prototypes.json").open(encoding="utf-8") as handle:
            scene = json.load(handle)
        result = build_result(scene, ["building", "street", "block_entrance", "yard"])
        adjusted_zones = result["generated"]["block_zone_adjustments"]["adjusted_zones"]
        generated_block_entrances = [
            zone for zone in adjusted_zones
            if zone["zone_type"] == "block_entrance" and zone["generated_from_input_ids"]
        ]
        self.assertGreaterEqual(len(generated_block_entrances), 2)
        first = generated_block_entrances[0]
        self.assertGreater(len(first["street_depths_m"]), 0)
        self.assertGreater(len(first["podium_depths_m"]), 0)
        self.assertGreater(len(first["boundary_segments"]), 0)
        self.assertEqual(first["podium_depths_m"], [24.0])
        self.assertTrue(all(depth in {4.0, 5.0, 6.0, 8.0} for depth in first["street_depths_m"]))

    def test_residential_entrances_are_boundary_points_and_limited_to_two(self) -> None:
        with (ROOT / "0_json" / "urban_scene_block_zone_prototypes.json").open(encoding="utf-8") as handle:
            scene = deepcopy(json.load(handle))
        scene["inputs"]["planning_controls"]["parcel_controls"][0]["land_use"] = "R"
        scene["inputs"]["planning_controls"]["parcel_controls"][0]["footprint_prototype_mode"] = "O_shape"
        for element in scene["inputs"]["urban_design_elements"]:
            if element["id"] == "public_passage_access_001":
                element["geometry"]["coordinates"] = [20.0, 50.0]
            elif element["id"] == "public_passage_access_003":
                element["geometry"]["coordinates"] = [108.0, 50.0]
        result = build_result(scene, ["building", "street", "block_entrance", "yard"])
        adjustment = result["generated"]["block_zone_adjustments"]
        entrances = [entrance for entrance in adjustment["building_entrances"] if entrance["land_use"] == "R"]
        self.assertGreaterEqual(len(entrances), 1)
        self.assertLessEqual(len(entrances), 2)
        self.assertTrue(all(entrance["land_use"] == "R" for entrance in entrances))
        self.assertEqual(
            0,
            sum(1 for zone in adjustment["adjusted_zones"] if zone["block_id"] == "block_0001" and zone["zone_type"] == "public_passage"),
        )
        building = next(zone for zone in adjustment["adjusted_zones"] if zone["id"] == entrances[0]["building_zone_id"])
        building_geometry = deserialise_geometry(building["geometry"], building["id"])
        for entrance in entrances:
            coordinates = entrance["geometry"]["coordinates"]
            self.assertLessEqual(building_geometry.boundary.distance(Point(coordinates)), 1e-6)

    def test_commercial_entrances_include_main_service_and_secondary(self) -> None:
        with (ROOT / "0_json" / "urban_scene_block_zone_prototypes.json").open(encoding="utf-8") as handle:
            scene = deepcopy(json.load(handle))
        result = build_result(scene, ["building", "street", "block_entrance", "yard"])
        adjustment = result["generated"]["block_zone_adjustments"]
        entrances = [
            entrance for entrance in adjustment["building_entrances"]
            if entrance["block_id"] == "block_0002"
        ]
        self.assertGreaterEqual(len(entrances), 3)
        by_footprint = {}
        for entrance in entrances:
            by_footprint.setdefault(entrance["footprint_id"], []).append(entrance)
        self.assertIn("building_block_0002", by_footprint)
        self.assertIn("building_block_0002.001", by_footprint)
        for footprint_entrances in by_footprint.values():
            self.assertEqual(1, sum(1 for entrance in footprint_entrances if entrance["entry_role"] == "main"))
            self.assertEqual(1, sum(1 for entrance in footprint_entrances if entrance["entry_role"] == "service"))
            self.assertGreaterEqual(sum(1 for entrance in footprint_entrances if entrance["entry_role"] == "secondary"), 1)
        self.assertFalse(any(entrance.get("source_public_passage_id") for entrance in entrances))

    def test_footprints_output_uses_first_floor_prototype_components(self) -> None:
        with (ROOT / "0_json" / "urban_scene_block_zone_prototypes.json").open(encoding="utf-8") as handle:
            scene = json.load(handle)
        result = build_result(scene, ["building", "street", "block_entrance", "yard"])
        adjustment = result["generated"]["block_zone_adjustments"]
        prototypes = scene["generated"]["block_zone_prototypes"]["mass_prototypes"]
        expected_count = sum(len(prototype["first_floor_components"]) for prototype in prototypes)

        self.assertEqual(expected_count, len(adjustment["footprints"]))
        first = adjustment["footprints"][0]
        source_component = prototypes[0]["first_floor_components"][0]
        self.assertEqual("prototype_0001_first_floor_component_01", first["id"])
        self.assertEqual(prototypes[0]["id"], first["prototype_id"])
        self.assertEqual(source_component["component_type"], first["component_type"])
        self.assertEqual(
            0.0,
            deserialise_geometry(first["geometry"], first["id"]).symmetric_difference(
                deserialise_geometry(source_component["geometry"], "source component")
            ).area,
        )

    def test_largest_yard_selects_commercial_main_entrance(self) -> None:
        with (ROOT / "0_json" / "urban_scene_block_zone_prototypes.json").open(encoding="utf-8") as handle:
            result = build_result(json.load(handle), ["building", "street", "block_entrance", "yard"])
        adjustment = result["generated"]["block_zone_adjustments"]
        yards_by_block = {}
        for zone in adjustment["adjusted_zones"]:
            if zone["zone_type"] == "yard":
                yards_by_block.setdefault(zone["block_id"], []).append(zone)
        for block_id, yards in yards_by_block.items():
            largest_yard = max(yards, key=lambda zone: deserialise_geometry(zone["geometry"], zone["id"]).area)
            self.assertTrue(any(
                entrance["block_id"] == block_id
                and entrance["entry_role"] == "main"
                and entrance.get("yard_id") == largest_yard["id"]
                for entrance in adjustment["building_entrances"]
            ))

    def test_drops_small_covered_segment_and_excludes_public_passage_candidates(self) -> None:
        with (ROOT / "0_json" / "urban_scene_block_zone_prototypes.json").open(encoding="utf-8") as handle:
            result = build_result(json.load(handle), ["building", "street", "block_entrance", "yard"])
        candidates = result["generated"]["block_zone_adjustments"]["building_entrance_candidates"]
        self.assertNotIn(
            "candidate_building_block_0002_edge_02_04",
            {candidate["id"] for candidate in candidates},
        )
        self.assertFalse(any(candidate["candidate_kind"] == "public_passage_edge" for candidate in candidates))


if __name__ == "__main__":
    unittest.main()
