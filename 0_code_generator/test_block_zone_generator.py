"""Regression tests for first-floor R/B mass-prototype generation."""

import json
import unittest
from copy import deepcopy
from pathlib import Path

from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union

from block_zone_generator import PrototypeError, _endpoint_chamfer_trapezoid, _endpoint_yard_rectangle, _generate_footprints, _has_two_sided_shape_corner, _mall_bigbox_yard_geometry, _open_plaza_yard_size, _podium_edge_selection, _treatment_mode, apply_corner_treatments, build_result, classify_corner_types, deserialise_geometry, generate_prototype, merge_adjacent_same_type_zones, serialise_geometry


ROOT = Path(__file__).resolve().parents[1]


class BlockZoneGeneratorTests(unittest.TestCase):
    def test_generate_footprints_preserves_component_holes(self) -> None:
        component_geometry = serialise_geometry(
            Polygon(
                [(0.0, 0.0), (20.0, 0.0), (20.0, 20.0), (0.0, 20.0)],
                [[(5.0, 5.0), (15.0, 5.0), (15.0, 15.0), (5.0, 15.0)]],
            )
        )
        footprints = _generate_footprints([
            {
                "id": "prototype_test",
                "block_id": "block_test",
                "buildable_zone_id": "buildable_test",
                "parcel_control_id": "parcel_test",
                "land_use": "B",
                "base_building_type": "commercial",
                "footprint_prototype_mode": "O_shape",
                "first_floor_components": [
                    {"component_type": "commercial_podium", "geometry": component_geometry}
                ],
            }
        ])

        self.assertEqual(footprints[0]["id"], "prototype_test_first_floor_component_01")
        self.assertEqual(footprints[0]["feature_type"], "PolygonFeature2D")
        self.assertEqual(footprints[0]["geometry_role"], "canonical_first_floor_footprint_area")
        self.assertEqual(len(footprints[0]["geometry"]["polygons"][0]["holes"]), 1)

    def test_serialise_geometry_removes_redundant_collinear_vertices(self) -> None:
        polygon = Polygon([
            (0.0, 0.0),
            (10.0, 0.0),
            (10.0, 4.0),
            (10.0, 10.0),
            (0.0, 10.0),
            (0.0, 0.0),
        ])
        serialised = serialise_geometry(polygon)
        outer = serialised["polygons"][0]["outer"]

        self.assertNotIn([10.0, 4.0], outer)
        self.assertEqual(outer, [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0], [0.0, 0.0]])

    def test_fixture_covers_mall_bigbox_blocks(self) -> None:
        with (ROOT / "0_json" / "urban_scene_block_zone_prototypes.json").open(encoding="utf-8") as handle:
            result = json.load(handle)
        prototypes = result["generated"]["block_zone_prototypes"]["mass_prototypes"]
        self.assertEqual({item["land_use"] for item in prototypes}, {"B"})
        self.assertEqual(len(prototypes), 4)
        for item in prototypes:
            self.assertGreater(len(item["first_floor_components"]), 0)
        self.assertEqual(
            {item["footprint_prototype_mode"] for item in prototypes},
            {"mall_bigbox"},
        )
        for commercial in prototypes:
            self.assertEqual([component["component_type"] for component in commercial["first_floor_components"]], ["mall_bigbox"])
            self.assertEqual(commercial["first_floor_components"][0]["footprint_source"], "buildable_zone")
        public_zones = result["generated"]["block_zone_prototypes"]["public_zones"]
        self.assertEqual(len(public_zones), 14)
        self.assertEqual({item["zone_type"] for item in public_zones}, {"block_entrance", "yard"})
        self.assertEqual(sum(item["zone_type"] == "yard" for item in public_zones), 4)
        self.assertEqual(sum(item["zone_type"] == "block_entrance" for item in public_zones), 10)
        for zone in public_zones:
            self.assertTrue(deserialise_geometry(zone["geometry"], zone["id"]).is_valid)
        building_zones = result["generated"]["block_zone_prototypes"]["building_zones"]
        self.assertEqual(len(building_zones), 4)
        self.assertTrue(all(item["zone_type"] == "building" and item["land_use"] == "B" for item in building_zones))
        public_by_block = {}
        for zone in public_zones:
            public_by_block.setdefault(zone["block_id"], []).append(deserialise_geometry(zone["geometry"], zone["id"]))
        for building_zone in building_zones:
            building_geometry = deserialise_geometry(building_zone["geometry"], building_zone["id"])
            clipped_geometry = public_by_block[building_zone["block_id"]]
            self.assertLessEqual(building_geometry.intersection(unary_union(clipped_geometry)).area, 1e-6)
        street_zones = result["generated"]["block_zone_prototypes"]["street_zones"]
        self.assertEqual(len(street_zones), 4)
        self.assertTrue(all(item["zone_type"] == "street" for item in street_zones))
        blocks_by_id = {item["id"]: Polygon(item["polygon"]) for item in result["generated"]["block_zones"]["blocks"]}
        for street_zone in street_zones:
            block_id = street_zone["block_id"]
            all_zone_geometries = [
                deserialise_geometry(item["geometry"], item["id"])
                for item in [*building_zones, *public_zones, *street_zones]
                if item["block_id"] == block_id
            ]
            self.assertLessEqual(blocks_by_id[block_id].symmetric_difference(unary_union(all_zone_geometries)).area, 1e-5)
        commercial_remainder_yards = [item for item in public_zones if item.get("zone_role") == "commercial_building_remainder"]
        self.assertEqual(len(commercial_remainder_yards), 0)
        self.assertEqual(len(result["generated"]["block_zone_prototypes"]["block_zones"]), 22)
        validation = result["validation"]["block_zone_generator"]
        self.assertEqual(validation["pre_merge_block_zone_count"], 24)
        self.assertEqual(validation["merged_same_type_zone_count"], 2)
        self.assertTrue(any(len(item.get("merged_from_zone_ids", [])) > 1 for item in public_zones))
        treatments = result["generated"]["block_zone_prototypes"]["corner_treatments"]
        random_treatments = [item for item in treatments if item["treatment_selection"] == "random_50_50"]
        self.assertEqual(len(random_treatments), 6)
        self.assertEqual({item["corner_treatment_mode"] for item in random_treatments}, {"chamfer", "rectangular_plaza"})
        self.assertTrue(all(item["random_value"] is not None for item in random_treatments))
        corners = result["generated"]["block_zone_prototypes"]["corner_types"]
        self.assertEqual(len(corners), 16)
        self.assertIn("open_plaza_corner", {item["corner_type"] for item in corners})
        self.assertIn("normal_corner", {item["corner_type"] for item in corners})

    def test_same_type_adjacent_zones_merge_but_disjoint_remain_separate(self) -> None:
        zones = [
            {"id": "yard_a", "block_id": "block_test", "zone_type": "yard", "geometry": {"type": "Polygon2D", "polygons": [{"outer": [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]], "holes": []}]}},
            {"id": "yard_b", "block_id": "block_test", "zone_type": "yard", "geometry": {"type": "Polygon2D", "polygons": [{"outer": [[1, 0], [2, 0], [2, 1], [1, 1], [1, 0]], "holes": []}]}},
            {"id": "yard_c", "block_id": "block_test", "zone_type": "yard", "geometry": {"type": "Polygon2D", "polygons": [{"outer": [[4, 0], [5, 0], [5, 1], [4, 1], [4, 0]], "holes": []}]}},
            {"id": "street_a", "block_id": "block_test", "zone_type": "street", "geometry": {"type": "Polygon2D", "polygons": [{"outer": [[0, 2], [1, 2], [1, 3], [0, 3], [0, 2]], "holes": []}]}},
        ]
        merged, mapping, report = merge_adjacent_same_type_zones(zones)
        yards = [zone for zone in merged if zone["zone_type"] == "yard"]
        self.assertEqual(len(yards), 2)
        self.assertEqual(report["input_zone_count"], 4)
        self.assertEqual(report["output_zone_count"], 3)
        self.assertEqual(report["merged_zone_count"], 1)
        merged_yard = next(zone for zone in yards if set(zone["merged_from_zone_ids"]) == {"yard_a", "yard_b"})
        self.assertAlmostEqual(deserialise_geometry(merged_yard["geometry"], merged_yard["id"]).area, 2.0)
        self.assertEqual(mapping["yard_a"], merged_yard["id"])
        self.assertEqual(mapping["yard_b"], merged_yard["id"])
        self.assertEqual(mapping["yard_c"], "yard_c")

    def test_mall_bigbox_raw_footprint_is_buildable_envelope(self) -> None:
        envelope = box(0.0, 0.0, 180.0, 120.0)
        components = generate_prototype(envelope, "B", "mall_bigbox", [{"frontage_type": "primary_frontage"}] * 4)
        self.assertEqual(len(components), 1)
        self.assertEqual(components[0]["component_type"], "mall_bigbox")
        self.assertEqual(components[0]["footprint_source"], "buildable_zone")
        self.assertEqual(components[0]["selected_edge_indices"], [0, 1, 2, 3])
        self.assertLessEqual(deserialise_geometry(components[0]["geometry"], "mall").symmetric_difference(envelope).area, 1e-6)

    def test_mall_bigbox_yard_size_rules(self) -> None:
        ring = [(0.0, 0.0), (180.0, 0.0), (180.0, 120.0), (0.0, 120.0)]
        single, _, _, single_meta = _mall_bigbox_yard_geometry(ring, 0, {0})
        self.assertAlmostEqual(single.area, 180.0 * 0.5 * 120.0 * 0.5)
        self.assertEqual(single_meta["mall_bigbox_yard_sizing_rule"], "single_special_corner_half_edges")

        diagonal, _, _, diagonal_meta = _mall_bigbox_yard_geometry(ring, 0, {0, 2})
        self.assertEqual(diagonal_meta["mall_bigbox_yard_sizing_rule"], "two_diagonal_special_corners_third_edges_inner_chamfer")
        self.assertTrue(diagonal_meta["yard_inner_chamfer"])
        self.assertLess(diagonal.area, (180.0 / 3.0) * (120.0 / 3.0))

        same_side, _, _, same_side_meta = _mall_bigbox_yard_geometry(ring, 0, {0, 1})
        self.assertEqual(same_side_meta["mall_bigbox_yard_sizing_rule"], "two_same_side_special_corners_full_shared_edge_third_other_edge")
        self.assertAlmostEqual(same_side_meta["yard_following_edge_size_m"], 180.0)
        self.assertAlmostEqual(same_side_meta["yard_previous_edge_size_m"], 40.0)

        many, _, _, many_meta = _mall_bigbox_yard_geometry(ring, 0, {0, 1, 2})
        self.assertEqual(many_meta["mall_bigbox_yard_sizing_rule"], "three_or_four_special_corners_quarter_edges_inner_chamfer")
        self.assertTrue(many_meta["yard_inner_chamfer"])
        self.assertLess(many.area, (180.0 * 0.25) * (120.0 * 0.25))

    def test_multi_box_is_reserved_for_future_development(self) -> None:
        envelope = box(0.0, 0.0, 180.0, 120.0)
        boundaries = [{"frontage_type": "primary_frontage"}] * 4
        with self.assertRaises(PrototypeError):
            generate_prototype(envelope, "B2", "multi_box", boundaries)
        with self.assertRaises(PrototypeError):
            generate_prototype(envelope, "B1", "multi_box", boundaries)

    def test_transit_corner_has_priority_over_frontage_type(self) -> None:
        corners = [{
            "id": "corner_test", "block_id": "block_test", "corner_index": 0, "position": [0.0, 0.0], "radius_m": 8.0,
            "adjacent_road_ids": ["road_a", "road_b"], "adjacent_road_classes": ["primary", "secondary"],
        }]
        result = classify_corner_types(corners, [{"id": "metro_test", "type": "metro", "position": [5.9, 0.0]}])
        self.assertEqual(result[0]["corner_type"], "transit_corner")
        self.assertEqual(result[0]["related_transit_nodes"][0]["transit_node_id"], "metro_test")

    def test_transit_corner_default_chamfer_creates_yard(self) -> None:
        envelope = Polygon([[0.0, 0.0], [0.0, 100.0], [100.0, 100.0], [100.0, 0.0], [0.0, 0.0]])
        boundaries = [{"frontage_type": "primary_frontage"}] * 4
        components = generate_prototype(envelope, "R", "O_shape", boundaries)
        block = {
            "id": "block_test",
            "polygon": [[0.0, 0.0], [0.0, 100.0], [100.0, 100.0], [100.0, 0.0], [0.0, 0.0]],
            "road_width_adjusted_polygon": [[0.0, 0.0], [0.0, 100.0], [100.0, 100.0], [100.0, 0.0], [0.0, 0.0]],
        }
        corner = {
            "id": "corner_test", "block_id": "block_test", "corner_index": 0, "position": [0.0, 0.0], "radius_m": 8.0,
            "corner_type": "transit_corner", "adjacent_road_ids": [], "adjacent_road_classes": [],
        }
        _, treatments, zones = apply_corner_treatments(block, envelope, components, [corner], {"id": "control_test"})
        self.assertEqual(treatments[0]["corner_treatment_mode"], "chamfer")
        self.assertEqual(treatments[0]["cut_size_m"], 12.0)
        self.assertEqual(zones[0]["zone_type"], "yard")

    def test_transit_shape_endpoint_adds_chamfer_trapezoid_to_building(self) -> None:
        envelope = Polygon([[0.0, 0.0], [0.0, 120.0], [180.0, 120.0], [180.0, 0.0], [0.0, 0.0]])
        boundaries = [{"frontage_type": "primary_frontage"}] * 4
        components = generate_prototype(envelope, "B", "I_shape", boundaries, podium_depth_m=24.0)
        block = {
            "id": "block_test", "polygon": [[0.0, 0.0], [0.0, 120.0], [180.0, 120.0], [180.0, 0.0], [0.0, 0.0]],
            "road_width_adjusted_polygon": [[0.0, 0.0], [0.0, 120.0], [180.0, 120.0], [180.0, 0.0], [0.0, 0.0]],
        }
        corner = {
            "id": "corner_test", "block_id": "block_test", "corner_index": 1, "position": [0.0, 120.0], "radius_m": 8.0,
            "corner_type": "transit_corner", "adjacent_road_ids": [], "adjacent_road_classes": [],
        }
        final_components, treatments, zones = apply_corner_treatments(
            block, envelope, components, [corner], {"id": "control_test", "corner_treatment_modes": {"transit_corner": "chamfer"}}, podium_depth_m=24.0
        )
        self.assertNotIn("endpoint_chamfer_trapezoid", treatments[0])
        final_building = unary_union([deserialise_geometry(component["geometry"], component["component_type"]) for component in final_components])
        reserved_public_space = unary_union([deserialise_geometry(zone["geometry"], zone["id"]) for zone in zones])
        self.assertLessEqual(final_building.intersection(reserved_public_space).area, 1e-6)
        trapezoid = _endpoint_chamfer_trapezoid(envelope, (0.0, 120.0), (0.0, -1.0), (1.0, 0.0), 24.0, 24.0)
        coordinates = list(trapezoid.exterior.coords)
        outer_chamfer = LineString([coordinates[3], coordinates[0]])
        inner_chamfer = LineString([coordinates[2], coordinates[1]])
        self.assertAlmostEqual(outer_chamfer.distance(inner_chamfer), 24.0, places=6)

    def test_commercial_yard_endpoint_rectangle_uses_podium_depth_minus_setback(self) -> None:
        envelope = Polygon([[0.0, 0.0], [0.0, 120.0], [180.0, 120.0], [180.0, 0.0], [0.0, 0.0]])
        rectangle = _endpoint_yard_rectangle(envelope, list(envelope.exterior.coords)[:-1], 1, 2.0 * 24.0 - 8.0)
        self.assertTrue(rectangle.is_valid)
        self.assertAlmostEqual(rectangle.area, 1600.0, places=6)

    def test_open_plaza_yard_size_uses_shorter_edge_quarter_with_podium_cap(self) -> None:
        capped_ring = [(0.0, 0.0), (0.0, 120.0), (180.0, 120.0), (180.0, 0.0)]
        short_ring = [(0.0, 0.0), (0.0, 60.0), (180.0, 60.0), (180.0, 0.0)]
        self.assertEqual(_open_plaza_yard_size(capped_ring, 0), 24.0)
        self.assertEqual(_open_plaza_yard_size(short_ring, 0), 15.0)

    def test_random_corner_treatment_is_reproducible_per_block_and_type(self) -> None:
        control = {"id": "control_test", "corner_treatment_modes": {"open_plaza_corner": "random_50_50"}}
        first = _treatment_mode(control, "open_plaza_corner", "block_test", 42)
        second = _treatment_mode(control, "open_plaza_corner", "block_test", 42)
        self.assertEqual(first, second)
        self.assertIn(first[0], {"chamfer", "rectangular_plaza"})
        self.assertEqual(first[1], "random_50_50")
        self.assertGreaterEqual(first[2], 0.0)
        self.assertLess(first[2], 1.0)

    def test_b_uses_building_public_and_street_zone_pipeline(self) -> None:
        with (ROOT / "0_json" / "urban_scene_block_zones.json").open(encoding="utf-8") as handle:
            scene = json.load(handle)
        scene = deepcopy(scene)
        control = scene["inputs"]["planning_controls"]["parcel_controls"][0]
        control["land_use"] = "B"
        control["footprint_prototype_mode"] = "O_shape"
        control["podium_depth_m"] = 18.0
        result = build_result(scene)
        prototype = next(item for item in result["generated"]["block_zone_prototypes"]["mass_prototypes"] if item["parcel_control_id"] == control["id"])
        self.assertEqual(prototype["land_use"], "B")
        self.assertEqual(prototype["base_building_type"], "commercial")
        self.assertEqual([item["component_type"] for item in prototype["first_floor_components"]], ["commercial_podium"])
        self.assertEqual(prototype["first_floor_components"][0]["podium_depth_m"], 18.0)
        treatments = [item for item in result["generated"]["block_zone_prototypes"]["corner_treatments"] if item["block_id"] == prototype["block_id"]]
        self.assertTrue(all(item["podium_depth_m"] == 18.0 for item in treatments))
        normal_treatments = [item for item in treatments if item["corner_type"] == "normal_corner"]
        self.assertTrue(all(item["outer_chamfer_m"] == 9.0 for item in normal_treatments))
        building_zone = next(item for item in result["generated"]["block_zone_prototypes"]["building_zones"] if item["block_id"] == prototype["block_id"])
        self.assertEqual(building_zone["land_use"], "B")
        self.assertEqual(building_zone["source_footprint_component_types"], ["commercial_podium"])
        self.assertTrue(any(
            item["block_id"] == prototype["block_id"]
            and (
                item.get("zone_role") == "commercial_building_remainder"
                or "commercial_building_remainder" in item.get("zone_roles", [])
            )
            for item in result["generated"]["block_zone_prototypes"]["public_zones"]
        ))
        self.assertTrue(any(item["zone_type"] == "street" and item["block_id"] == prototype["block_id"] for item in result["generated"]["block_zone_prototypes"]["street_zones"]))

    def test_b_c_i_and_ii_anchor_on_a_longest_edge(self) -> None:
        ring = [(0.0, 0.0), (0.0, 120.0), (180.0, 120.0), (180.0, 0.0)]
        boundaries = [
            {"frontage_type": "primary_frontage"},
            {"frontage_type": "back_frontage"},
            {"frontage_type": "secondary_frontage"},
            {"frontage_type": "back_frontage"},
        ]
        for mode, expected_edges in {
            "C_shape": [1, 2, 3],
            "I_shape": [1],
            "II_shape": [1, 3],
        }.items():
            with self.subTest(mode=mode):
                selection = _podium_edge_selection(ring, mode, boundaries, "B")
                self.assertEqual(selection["anchor_edge_index"], 1)
                self.assertEqual(selection["selected_edge_indices"], expected_edges)
                self.assertTrue(selection["anchor_rule"].startswith("longest_edge"))

    def test_shape_endpoints_do_not_receive_inside_chamfers(self) -> None:
        self.assertEqual(
            [_has_two_sided_shape_corner({3, 0, 1}, index, 4) for index in range(4)],
            [True, True, False, False],
        )
        self.assertEqual(
            [_has_two_sided_shape_corner({0, 1}, index, 4) for index in range(4)],
            [False, True, False, False],
        )
        self.assertEqual(
            [_has_two_sided_shape_corner({0, 2}, index, 4) for index in range(4)],
            [False, False, False, False],
        )
        self.assertEqual(
            [_has_two_sided_shape_corner({0}, index, 4) for index in range(4)],
            [False, False, False, False],
        )

    def test_effective_setback_uses_frontage_setback_only(self) -> None:
        with (ROOT / "0_json" / "urban_scene_block_zone_prototypes.json").open(encoding="utf-8") as handle:
            result = json.load(handle)
        first_zone = result["generated"]["block_zone_prototypes"]["buildable_zones"][0]
        effective_setbacks = [item["effective_setback_m"] for item in first_zone["setback_boundaries"]]
        self.assertEqual(effective_setbacks, [8.0, 3.0, 5.0, 8.0])
        self.assertEqual(
            [item["frontage_type"] for item in first_zone["setback_boundaries"]],
            ["primary_frontage", "back_frontage", "secondary_frontage", "primary_frontage"],
        )
        for boundary in first_zone["setback_boundaries"]:
            self.assertEqual(boundary["effective_setback_m"], boundary["frontage_setback_m"])
            self.assertNotIn("adjacent_corner_radius_m", boundary)
        all_boundaries = [
            boundary
            for zone in result["generated"]["block_zone_prototypes"]["buildable_zones"]
            for boundary in zone["setback_boundaries"]
        ]
        expressway = next(item for item in all_boundaries if item["road_class"] == "expressway")
        self.assertEqual(expressway["frontage_type"], "back_expressway_frontage")
        self.assertEqual(expressway["effective_setback_m"], 8.0)

    def test_every_supported_mode_creates_valid_components(self) -> None:
        envelope = box(0.0, 0.0, 180.0, 120.0)
        residential_boundaries = [
            {"frontage_type": "primary_frontage"},
            {"frontage_type": "secondary_frontage"},
            {"frontage_type": "back_frontage"},
            {"frontage_type": "back_frontage"},
        ]
        modes = [
            ("R", "O_shape"), ("R", "C_shape"), ("R", "L_shape"), ("R", "II_shape"), ("R", "I_shape"),
            ("B", "O_shape"), ("B", "C_shape"), ("B", "L_shape"), ("B", "II_shape"), ("B", "I_shape"),
            ("B", "mall_bigbox"),
        ]
        for land_use, mode in modes:
            with self.subTest(land_use=land_use, mode=mode):
                components = generate_prototype(envelope, land_use, mode, residential_boundaries if land_use in {"R", "B"} else None)
                if land_use == "R":
                    self.assertEqual([component["component_type"] for component in components], ["residential_podium"])
                for component in components:
                    for polygon in component["geometry"]["polygons"]:
                        geometry = Polygon(polygon["outer"], polygon["holes"])
                        self.assertTrue(geometry.is_valid)
                        self.assertTrue(envelope.covers(geometry))


if __name__ == "__main__":
    unittest.main()
