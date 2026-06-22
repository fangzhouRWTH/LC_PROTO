import unittest

from building_generator import generate_buildings


def square_polygon(x0: float, y0: float, x1: float, y1: float) -> dict:
    return {
        "type": "Polygon2D",
        "polygons": [
            {
                "outer": [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]],
                "holes": [],
            }
        ],
    }


class BuildingGeneratorTests(unittest.TestCase):
    def test_building_entrance_group_uses_building_side_segment_and_related_footprint(self) -> None:
        scene = {
            "generated": {
                "block_zone_adjustments": {
                    "footprints": [
                        {
                            "id": "prototype_a",
                            "feature_type": "PolygonFeature2D",
                            "block_id": "block_a",
                            "land_use": "B",
                            "footprint_prototype_mode": "O_shape",
                            "geometry": square_polygon(0.0, 0.0, 20.0, 20.0),
                        }
                    ],
                    "building_entrances": [
                        {
                            "id": "entrance_a",
                            "land_use": "B",
                            "geometry": {"type": "Point2D", "coordinates": [10.0, 0.0]},
                        }
                    ],
                    "adjusted_zones": [
                        {
                            "id": "building_zone_a",
                            "block_id": "block_a",
                            "zone_type": "building",
                            "geometry": square_polygon(0.0, 0.0, 20.0, 20.0),
                            "boundary_segments": [
                                {
                                    "id": "segment_a",
                                    "zone_id": "building_zone_a",
                                    "block_id": "block_a",
                                    "zone_type": "building",
                                    "boundary_type": "building_entrance_main",
                                    "adjacent_zone_type": "street_covered",
                                    "adjacent_zone_id": "covered_a",
                                    "related_zone_types": ["building", "street_covered"],
                                    "building_entrance_ids": ["entrance_a"],
                                    "geometry": {"type": "Polyline2D", "points": [[6.0, 0.0], [14.0, 0.0]]},
                                }
                            ],
                        },
                        {
                            "id": "covered_a",
                            "block_id": "block_a",
                            "zone_type": "street_covered",
                            "geometry": square_polygon(6.0, -5.0, 14.0, 0.0),
                            "boundary_segments": [],
                        },
                    ],
                }
            }
        }

        buildings = generate_buildings(scene)
        groups = buildings["building_entrance_groups"]

        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["source_building_footprint_id"], "prototype_a")
        self.assertEqual(groups[0]["source_building_entrance_ids"], ["entrance_a"])
        self.assertEqual(groups[0]["related_building_model"]["height_m"], 5.0)
        self.assertEqual(len(groups[0]["related_building_models"]), 1)
        self.assertEqual(groups[0]["generation_rule"]["levels_above_ground"], 1)
        self.assertNotIn("midpoint", groups[0]["building_entrance_segment"])

    def test_default_residential_non_covered_entrance_uses_three_floors(self) -> None:
        scene = {
            "generated": {
                "block_zone_adjustments": {
                    "footprints": [
                        {
                            "id": "prototype_r",
                            "block_id": "block_r",
                            "land_use": "R",
                            "footprint_prototype_mode": "I_shape",
                            "geometry": square_polygon(0.0, 0.0, 20.0, 20.0),
                        }
                    ],
                    "building_entrances": [{"id": "entrance_r", "land_use": "R"}],
                    "adjusted_zones": [
                        {
                            "id": "building_zone_r",
                            "block_id": "block_r",
                            "zone_type": "building",
                            "geometry": square_polygon(0.0, 0.0, 20.0, 20.0),
                            "boundary_segments": [
                                {
                                    "id": "segment_r",
                                    "zone_id": "building_zone_r",
                                    "block_id": "block_r",
                                    "zone_type": "building",
                                    "boundary_type": "building_entrance_main",
                                    "adjacent_zone_type": "yard",
                                    "adjacent_zone_id": "yard_r",
                                    "building_entrance_ids": ["entrance_r"],
                                    "geometry": {"type": "Polyline2D", "points": [[0.0, 8.0], [0.0, 16.0]]},
                                }
                            ],
                        }
                    ],
                }
            }
        }

        buildings = generate_buildings(scene)
        group = buildings["building_entrance_groups"][0]

        self.assertEqual([model["z_base_m"] for model in group["related_building_models"]], [0.0, 3.0, 6.0])
        self.assertEqual([model["height_m"] for model in group["related_building_models"]], [3.0, 3.0, 3.0])
        self.assertEqual(group["generation_rule"]["levels_above_ground"], 3)

    def test_residential_mass_dispatch_uses_three_three_meter_floors(self) -> None:
        scene = {
            "generated": {
                "block_zone_adjustments": {
                    "footprints": [
                        {
                            "id": "prototype_r",
                            "block_id": "block_r",
                            "land_use": "R",
                            "geometry": square_polygon(0.0, 0.0, 10.0, 10.0),
                        }
                    ],
                    "building_entrances": [],
                    "adjusted_zones": [],
                }
            }
        }
        scene["generated"]["block_zone_adjustments"]["adjusted_zones"] = [
            {
                "id": "building_r",
                "block_id": "block_r",
                "zone_type": "building",
                "geometry": square_polygon(0.0, 0.0, 10.0, 10.0),
                "boundary_segments": [],
            }
        ]

        buildings = generate_buildings(scene)
        mass_group = buildings["building_mass_groups"][0]
        models = mass_group["models"]

        self.assertEqual(mass_group["land_use"], "R")
        self.assertEqual(len(models), 3)
        self.assertEqual([model["z_base_m"] for model in models], [0.0, 3.0, 6.0])
        self.assertEqual([model["height_m"] for model in models], [3.0, 3.0, 3.0])
        self.assertEqual([model["layer_index"] for model in models], [1, 2, 3])

    def test_commercial_mass_dispatch_adds_upper_complete_footprint_from_public_zones(self) -> None:
        scene = {
            "generated": {
                "block_zone_adjustments": {
                    "footprints": [
                        {
                            "id": "prototype_b",
                            "block_id": "block_b",
                            "land_use": "B",
                            "geometry": square_polygon(0.0, 0.0, 10.0, 10.0),
                        }
                    ],
                    "building_entrances": [],
                    "adjusted_zones": [
                        {
                            "id": "building_b",
                            "block_id": "block_b",
                            "zone_type": "building",
                            "geometry": square_polygon(0.0, 0.0, 10.0, 10.0),
                            "boundary_segments": [],
                        },
                        {
                            "id": "public_passage_b",
                            "block_id": "block_b",
                            "zone_type": "public_passage",
                            "geometry": square_polygon(8.0, 0.0, 14.0, 10.0),
                            "boundary_segments": [],
                        },
                        {
                            "id": "street_covered_b",
                            "block_id": "block_b",
                            "zone_type": "street_covered",
                            "geometry": square_polygon(0.0, 8.0, 10.0, 12.0),
                            "boundary_segments": [],
                        },
                    ],
                }
            }
        }

        buildings = generate_buildings(scene)
        mass_group = buildings["building_mass_groups"][0]
        base_model, upper_layer_2, upper_layer_3 = mass_group["models"]

        self.assertEqual(mass_group["land_use"], "B")
        self.assertEqual(base_model["height_m"], 5.0)
        self.assertEqual(base_model["z_base_m"], 0.0)
        self.assertEqual(set(base_model["source_zone_ids"]), {"public_passage_b", "street_covered_b"})
        self.assertEqual(base_model["layer_index"], 1)
        self.assertEqual(upper_layer_2["height_m"], 5.0)
        self.assertEqual(upper_layer_2["z_base_m"], 5.0)
        self.assertEqual(upper_layer_2["layer_index"], 2)
        self.assertEqual(upper_layer_2["source_zone_ids"], ["public_passage_b"])
        self.assertEqual(upper_layer_3["height_m"], 5.0)
        self.assertEqual(upper_layer_3["z_base_m"], 10.0)
        self.assertEqual(upper_layer_3["layer_index"], 3)
        self.assertEqual(upper_layer_3["source_zone_ids"], [])
        self.assertNotEqual(base_model["base_geometry"], upper_layer_2["base_geometry"])
        self.assertNotEqual(upper_layer_2["base_geometry"], upper_layer_3["base_geometry"])


if __name__ == "__main__":
    unittest.main()
