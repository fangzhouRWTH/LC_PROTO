"""Generate building-branch handoff geometry from adjusted block zones.

The module reads ``generated.block_zone_adjustments`` and creates the first
building-branch package:

* grouped building-entrance handoff geometry;
* related simple extruded building context models;
* block-level building mass models;
* street/public-space geometry for the later street-scape branch;
* facade boundary geometry for the later facade branch.

All final geometric matching uses Shapely predicates/distances. Bounding boxes
are not used as final geometry decisions.
"""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
from typing import Any

from shapely.geometry import GeometryCollection, LineString, MultiPolygon, Polygon
from shapely.ops import unary_union


EPSILON = 1e-6
RESIDENTIAL_FLOOR_HEIGHT_M = 3.0
COMMERCIAL_FLOOR_HEIGHT_M = 5.0
DEFAULT_CONTEXT_LEVEL_COUNT = 3
LOW_COVERED_CONTEXT_LEVEL_COUNT = 1
RESIDENTIAL_MASS_LEVEL_COUNT = 3
COMMERCIAL_BASE_LEVEL_COUNT = 1
COMMERCIAL_UPPER_LEVEL_COUNT = 2
LOW_COVERED_ADJACENT_ZONE_TYPES = {"street_covered", "public_passage"}
COMMERCIAL_LAND_USE_VALUES = {"B", "B1", "B2"}
BUILDING_ENTRANCE_BOUNDARY_TYPE = "building_entrance_main"
BUILDING_ZONE_TYPE = "building"
STREET_GEOMETRY_ZONE_TYPES = {"street", "street_covered", "public_passage"}
LAYER_CLIP_ZONE_TYPES_BY_LAYER = {
    1: {"public_passage", "street_covered"},
    2: {"public_passage"},
}


class BuildingGenerationError(ValueError):
    pass


def _round_point(point: tuple[float, float] | list[float]) -> list[float]:
    return [round(float(point[0]), 6), round(float(point[1]), 6)]


def _serialise_polygon(polygon: Polygon) -> dict[str, Any]:
    return {
        "outer": [_round_point(point) for point in polygon.exterior.coords],
        "holes": [[_round_point(point) for point in hole.coords] for hole in polygon.interiors],
    }


def serialise_geometry(geometry: Polygon | MultiPolygon) -> dict[str, Any]:
    polygons = [geometry] if isinstance(geometry, Polygon) else list(geometry.geoms)
    return {
        "type": "MultiPolygon2D" if len(polygons) > 1 else "Polygon2D",
        "polygons": [_serialise_polygon(polygon) for polygon in polygons],
    }


def deserialise_geometry(payload: dict[str, Any], label: str) -> Polygon | MultiPolygon:
    geometry_type = payload.get("type")
    if geometry_type == "Polygon2D":
        polygons = payload.get("polygons") or [payload]
    elif geometry_type == "MultiPolygon2D":
        polygons = payload.get("polygons") or []
    else:
        raise BuildingGenerationError(f"{label} must be Polygon2D or MultiPolygon2D")

    shapely_polygons: list[Polygon] = []
    for index, item in enumerate(polygons):
        outer = item.get("outer")
        if not outer or len(outer) < 4:
            raise BuildingGenerationError(f"{label}.polygon[{index}] requires a closed outer ring")
        holes = item.get("holes") or []
        polygon = Polygon(outer, holes)
        if not polygon.is_valid:
            raise BuildingGenerationError(f"{label}.polygon[{index}] is invalid")
        if polygon.area <= EPSILON:
            raise BuildingGenerationError(f"{label}.polygon[{index}] has no positive area")
        shapely_polygons.append(polygon)

    if not shapely_polygons:
        raise BuildingGenerationError(f"{label} has no polygons")
    result = unary_union(shapely_polygons)
    if isinstance(result, GeometryCollection):
        result = unary_union([item for item in result.geoms if isinstance(item, Polygon) and item.area > EPSILON])
    if not isinstance(result, (Polygon, MultiPolygon)) or result.is_empty:
        raise BuildingGenerationError(f"{label} must resolve to polygonal geometry")
    if not result.is_valid:
        raise BuildingGenerationError(f"{label} resolved to invalid geometry")
    return result


def _line_from_segment(segment: dict[str, Any], label: str) -> LineString:
    geometry = segment.get("geometry") or {}
    points = geometry.get("points") or []
    if geometry.get("type") != "Polyline2D" or len(points) != 2:
        raise BuildingGenerationError(f"{label} must contain a 2-point Polyline2D geometry")
    line = LineString(points)
    if line.length <= EPSILON:
        raise BuildingGenerationError(f"{label} has zero length")
    return line


def _floor_height_for_land_use(land_use: str | None) -> float:
    return COMMERCIAL_FLOOR_HEIGHT_M if land_use in COMMERCIAL_LAND_USE_VALUES else RESIDENTIAL_FLOOR_HEIGHT_M


def _base_building_type_for_land_use(land_use: str | None) -> str:
    return "commercial" if land_use in COMMERCIAL_LAND_USE_VALUES else "residential"


def _model_height_rule(segment: dict[str, Any], land_use: str | None) -> dict[str, Any]:
    floor_height = _floor_height_for_land_use(land_use)
    adjacent_zone_type = segment.get("adjacent_zone_type")
    levels = (
        LOW_COVERED_CONTEXT_LEVEL_COUNT
        if adjacent_zone_type in LOW_COVERED_ADJACENT_ZONE_TYPES
        else DEFAULT_CONTEXT_LEVEL_COUNT
    )
    return {
        "land_use": land_use,
        "base_building_type": _base_building_type_for_land_use(land_use),
        "floor_height_m": floor_height,
        "levels_above_ground": levels,
        "height_m": round(levels * floor_height, 6),
        "height_rule": (
            "one_floor_when_adjacent_to_street_covered_or_public_passage"
            if levels == LOW_COVERED_CONTEXT_LEVEL_COUNT
            else "default_three_floor_context_body"
        ),
        "adjacent_zone_type": adjacent_zone_type,
    }


def _extruded_model_from_geometry(
    model_id: str,
    source_footprint_id: str | None,
    source_footprint_ids: list[str],
    base_geometry: dict[str, Any],
    height_rule: dict[str, Any],
    z_base_m: float = 0.0,
    extra_sources: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "id": model_id,
        "type": "ExtrudedMultiPolygon3D",
        "source_footprint_id": source_footprint_id,
        "source_footprint_ids": source_footprint_ids,
        "source_zone_ids": extra_sources or [],
        "base_geometry": copy.deepcopy(base_geometry),
        "z_base_m": round(float(z_base_m), 6),
        "height_m": height_rule["height_m"],
        "floor_height_m": height_rule["floor_height_m"],
        "levels_above_ground": height_rule["levels_above_ground"],
        "layer_index": height_rule.get("layer_index"),
        "height_rule": height_rule["height_rule"],
        "base_building_type": height_rule["base_building_type"],
    }


def _extruded_model(model_id: str, footprint: dict[str, Any], height_rule: dict[str, Any]) -> dict[str, Any]:
    return _extruded_model_from_geometry(
        model_id=model_id,
        source_footprint_id=footprint["id"],
        source_footprint_ids=[footprint["id"]],
        base_geometry=footprint["geometry"],
        height_rule=height_rule,
    )


def _normalise_footprints(footprints: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for index, footprint in enumerate(footprints):
        if not footprint.get("id"):
            raise BuildingGenerationError(f"footprints[{index}] requires id")
        if not footprint.get("block_id"):
            raise BuildingGenerationError(f"footprints[{index}] requires block_id")
        if footprint.get("feature_type") not in (None, "PolygonFeature2D"):
            raise BuildingGenerationError(
                f"footprints[{index}] must be a PolygonFeature2D when feature_type is provided"
            )
        geometry = deserialise_geometry(footprint.get("geometry") or {}, f"footprints[{index}].geometry")
        clone = copy.deepcopy(footprint)
        clone["_shapely_geometry"] = geometry
        result.append(clone)
    return result


def _match_footprint_for_segment(
    segment: dict[str, Any],
    line: LineString,
    footprints_by_block: dict[str, list[dict[str, Any]]],
) -> tuple[dict[str, Any], float]:
    block_id = segment.get("block_id")
    candidates = footprints_by_block.get(block_id) or []
    if not candidates:
        raise BuildingGenerationError(f"no first-floor footprint is available for block {block_id!r}")

    measured = [
        (float(item["_shapely_geometry"].distance(line)), item["id"], item)
        for item in candidates
    ]
    measured.sort(key=lambda item: (item[0], item[1]))
    return measured[0][2], round(measured[0][0], 6)


def _collect_building_segments(adjusted_zones: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for zone in adjusted_zones:
        if zone.get("zone_type") != BUILDING_ZONE_TYPE:
            continue
        for segment in zone.get("boundary_segments") or []:
            if segment.get("boundary_type") == BUILDING_ENTRANCE_BOUNDARY_TYPE:
                result.append(segment)
    return result


def _entrance_lookup(entrances: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    for entrance in entrances:
        entrance_id = entrance.get("id")
        if not entrance_id:
            raise BuildingGenerationError("building_entrances item missing id")
        lookup[entrance_id] = entrance
    return lookup


def _build_entrance_group(
    index: int,
    segment: dict[str, Any],
    footprint: dict[str, Any],
    match_distance_m: float,
    entrance_records: list[dict[str, Any]],
) -> dict[str, Any]:
    line = _line_from_segment(segment, f"building entrance segment {segment.get('id')}")
    land_use = footprint.get("land_use") or (entrance_records[0].get("land_use") if entrance_records else None)
    height_rule = _model_height_rule(segment, land_use)
    group_id = f"building_entrance_group_{index:04d}"
    entrance_segment = {
        "id": f"{group_id}_segment",
        "source_boundary_segment_id": segment["id"],
        "geometry": {
            "type": "Polyline2D",
            "points": [_round_point(point) for point in line.coords],
        },
        "length_m": round(line.length, 6),
        "boundary_type": segment.get("boundary_type"),
        "adjacent_zone_id": segment.get("adjacent_zone_id"),
        "adjacent_zone_type": segment.get("adjacent_zone_type"),
        "related_zone_types": segment.get("related_zone_types") or [],
    }
    layer_models: list[dict[str, Any]] = []
    for layer_index in range(1, height_rule["levels_above_ground"] + 1):
        layer_rule = {
            **height_rule,
            "height_m": height_rule["floor_height_m"],
            "levels_above_ground": 1,
            "layer_index": layer_index,
            "height_rule": f"{height_rule['height_rule']}_layer",
        }
        layer_models.append(
            _extruded_model_from_geometry(
                model_id=f"{group_id}_context_model_layer_{layer_index:02d}",
                source_footprint_id=footprint["id"],
                source_footprint_ids=[footprint["id"]],
                base_geometry=footprint["geometry"],
                height_rule=layer_rule,
                z_base_m=(layer_index - 1) * height_rule["floor_height_m"],
            )
        )
    return {
        "id": group_id,
        "group_name": "building_entrance",
        "source_boundary_segment_id": segment["id"],
        "source_building_entrance_ids": [item["id"] for item in entrance_records],
        "source_building_footprint_id": footprint["id"],
        "source_block_id": segment.get("block_id") or footprint.get("block_id"),
        "source_building_zone_id": segment.get("zone_id"),
        "land_use": land_use,
        "footprint_prototype_mode": footprint.get("footprint_prototype_mode"),
        "match_distance_m": match_distance_m,
        "building_entrance_segment": entrance_segment,
        "related_building_model": layer_models[0],
        "related_building_models": layer_models,
        "generation_rule": height_rule,
    }


def _street_geometry(adjusted_zones: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for zone in adjusted_zones:
        if zone.get("zone_type") in STREET_GEOMETRY_ZONE_TYPES:
            result.append(
                {
                    "id": f"street_geometry_{zone['id']}",
                    "source_zone_id": zone["id"],
                    "block_id": zone.get("block_id"),
                    "zone_type": zone.get("zone_type"),
                    "geometry": copy.deepcopy(zone["geometry"]),
                    "handoff_role": "street_scape_source_geometry",
                }
            )
    return result


def _facade_geometry(adjusted_zones: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for zone in adjusted_zones:
        if zone.get("zone_type") != BUILDING_ZONE_TYPE:
            continue
        for segment in zone.get("boundary_segments") or []:
            result.append(
                {
                    "id": f"facade_{segment['id']}",
                    "source_boundary_segment_id": segment["id"],
                    "source_building_zone_id": zone["id"],
                    "block_id": zone.get("block_id") or segment.get("block_id"),
                    "boundary_type": segment.get("boundary_type"),
                    "adjacent_zone_id": segment.get("adjacent_zone_id"),
                    "adjacent_zone_type": segment.get("adjacent_zone_type"),
                    "geometry": copy.deepcopy(segment["geometry"]),
                    "length_m": segment.get("length_m"),
                    "handoff_role": "building_facade_source_segment",
                }
            )
    return result


def _building_list(footprints: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for index, footprint in enumerate(footprints, start=1):
        land_use = footprint.get("land_use")
        floor_height = _floor_height_for_land_use(land_use)
        height_m = round(floor_height * DEFAULT_CONTEXT_LEVEL_COUNT, 6)
        public_footprint = {key: value for key, value in footprint.items() if not key.startswith("_")}
        result.append(
            {
                "id": f"building_{index:04d}",
                "source_footprint_id": footprint["id"],
                "block_id": footprint.get("block_id"),
                "land_use": land_use,
                "base_building_type": _base_building_type_for_land_use(land_use),
                "footprint_prototype_mode": footprint.get("footprint_prototype_mode"),
                "geometry": copy.deepcopy(public_footprint["geometry"]),
                "z_base_m": 0.0,
                "floor_height_m": floor_height,
                "levels_above_ground": DEFAULT_CONTEXT_LEVEL_COUNT,
                "height_m": height_m,
                "building_model": _extruded_model(
                    f"building_{index:04d}_context_model",
                    public_footprint,
                    {
                        "height_m": height_m,
                        "floor_height_m": floor_height,
                        "levels_above_ground": DEFAULT_CONTEXT_LEVEL_COUNT,
                        "height_rule": "default_three_floor_context_body",
                        "base_building_type": _base_building_type_for_land_use(land_use),
                    },
                ),
            }
        )
    return result


def _polygonal_union(items: list[Polygon | MultiPolygon], label: str) -> Polygon | MultiPolygon:
    if not items:
        raise BuildingGenerationError(f"{label} requires at least one polygonal geometry")
    result = unary_union(items)
    if isinstance(result, GeometryCollection):
        result = unary_union([item for item in result.geoms if isinstance(item, Polygon) and item.area > EPSILON])
    if not isinstance(result, (Polygon, MultiPolygon)) or result.is_empty:
        raise BuildingGenerationError(f"{label} must resolve to polygonal geometry")
    if not result.is_valid:
        raise BuildingGenerationError(f"{label} resolved to invalid geometry")
    if result.area <= EPSILON:
        raise BuildingGenerationError(f"{label} has no positive area")
    return result


def _layer_clip_geometries_by_block(
    adjusted_zones: list[dict[str, Any]],
) -> dict[int, dict[str, list[tuple[str, str, Polygon | MultiPolygon]]]]:
    result: dict[int, dict[str, list[tuple[str, str, Polygon | MultiPolygon]]]] = {
        layer_index: {} for layer_index in LAYER_CLIP_ZONE_TYPES_BY_LAYER
    }
    for index, zone in enumerate(adjusted_zones):
        matching_layers = [
            layer_index
            for layer_index, zone_types in LAYER_CLIP_ZONE_TYPES_BY_LAYER.items()
            if zone.get("zone_type") in zone_types
        ]
        if not matching_layers:
            continue
        block_id = zone.get("block_id")
        if not block_id:
            raise BuildingGenerationError(f"adjusted_zones[{index}] layer clip zone requires block_id")
        geometry = deserialise_geometry(zone.get("geometry") or {}, f"adjusted_zones[{index}].geometry")
        for layer_index in matching_layers:
            result[layer_index].setdefault(block_id, []).append((zone["id"], zone["zone_type"], geometry))
    return result


def _layer_geometry_for_footprint(
    footprint: dict[str, Any],
    clip_sources: list[tuple[str, str, Polygon | MultiPolygon]],
    layer_index: int,
) -> tuple[Polygon | MultiPolygon, list[str], list[str]]:
    if not clip_sources:
        return footprint["_shapely_geometry"], [], []
    overlapping_sources = [
        (zone_id, zone_type, geometry)
        for zone_id, zone_type, geometry in clip_sources
        if footprint["_shapely_geometry"].intersects(geometry)
        and footprint["_shapely_geometry"].intersection(geometry).area > EPSILON
    ]
    if not overlapping_sources:
        return footprint["_shapely_geometry"], [], []
    clip_union = unary_union([geometry for _, _, geometry in overlapping_sources])
    clipped = footprint["_shapely_geometry"].difference(clip_union)
    if clipped.is_empty or clipped.area <= EPSILON:
        raise BuildingGenerationError(f"layer {layer_index} footprint {footprint['id']} is fully removed by public clip zones")
    clipped_polygonal = _polygonal_union(
        [item for item in ([clipped] if isinstance(clipped, (Polygon, MultiPolygon)) else list(clipped.geoms)) if isinstance(item, (Polygon, MultiPolygon))],
        f"layer-{layer_index} clipped footprint {footprint['id']}",
    )
    return clipped_polygonal, [zone_id for zone_id, _, _ in overlapping_sources], sorted({zone_type for _, zone_type, _ in overlapping_sources})


def _building_mass_groups(
    footprints: list[dict[str, Any]],
    adjusted_zones: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    footprints_by_block: dict[str, list[dict[str, Any]]] = {}
    for footprint in footprints:
        footprints_by_block.setdefault(footprint["block_id"], []).append(footprint)
    layer_clip_by_block = _layer_clip_geometries_by_block(adjusted_zones)

    groups: list[dict[str, Any]] = []
    for group_index, block_id in enumerate(sorted(footprints_by_block), start=1):
        block_footprints = sorted(footprints_by_block[block_id], key=lambda item: item["id"])
        land_use_values = sorted({item.get("land_use") for item in block_footprints if item.get("land_use")})
        land_use = land_use_values[0] if land_use_values else None
        if len(land_use_values) > 1:
            raise BuildingGenerationError(f"block {block_id} has mixed footprint land_use values: {land_use_values}")
        footprint_ids = [item["id"] for item in block_footprints]
        models: list[dict[str, Any]] = []

        floor_height = _floor_height_for_land_use(land_use)
        base_building_type = _base_building_type_for_land_use(land_use)
        mass_level_count = COMMERCIAL_BASE_LEVEL_COUNT + COMMERCIAL_UPPER_LEVEL_COUNT if land_use in COMMERCIAL_LAND_USE_VALUES else RESIDENTIAL_MASS_LEVEL_COUNT
        clipped_zone_ids_for_group: set[str] = set()
        clipped_zone_ids_by_layer: dict[int, set[str]] = {}
        for footprint_index, footprint in enumerate(block_footprints, start=1):
            for layer_index in range(1, mass_level_count + 1):
                layer_geometry, clipped_zone_ids, clipped_zone_types = _layer_geometry_for_footprint(
                    footprint,
                    (layer_clip_by_block.get(layer_index) or {}).get(block_id) or [],
                    layer_index,
                )
                clipped_zone_ids_for_group.update(clipped_zone_ids)
                if clipped_zone_ids:
                    clipped_zone_ids_by_layer.setdefault(layer_index, set()).update(clipped_zone_ids)
                layer_rule = {
                    "height_m": floor_height,
                    "floor_height_m": floor_height,
                    "levels_above_ground": 1,
                    "layer_index": layer_index,
                    "height_rule": (
                        f"{base_building_type}_layer_{layer_index:02d}_from_footprint_clipped_by_{'_and_'.join(clipped_zone_types)}"
                        if clipped_zone_ids
                        else f"{base_building_type}_single_layer_from_building_footprint"
                    ),
                    "base_building_type": base_building_type,
                }
                models.append(
                    _extruded_model_from_geometry(
                        model_id=f"building_mass_{block_id}_{base_building_type}_layer_{layer_index:02d}_{footprint_index:02d}",
                        source_footprint_id=footprint["id"],
                        source_footprint_ids=[footprint["id"]],
                        base_geometry=serialise_geometry(layer_geometry) if clipped_zone_ids else footprint["geometry"],
                        height_rule=layer_rule,
                        z_base_m=(layer_index - 1) * floor_height,
                        extra_sources=clipped_zone_ids,
                    )
                )
        rule = {
            "rule_name": "layered_footprint_mass_with_layer_specific_public_void_clips",
            "first_layer": "building footprint clipped by same-block street_covered and public_passage where they overlap",
            "second_layer": "building footprint clipped by same-block public_passage where it overlaps",
            "upper_layers": "building footprint without street_covered/public_passage clipping from layer 3 upward",
            "layer_height_m": floor_height,
            "layer_count": mass_level_count,
            "clip_zone_types_by_layer": {
                str(layer_index): sorted(zone_types)
                for layer_index, zone_types in LAYER_CLIP_ZONE_TYPES_BY_LAYER.items()
            },
        }

        groups.append(
            {
                "id": f"building_mass_group_{group_index:04d}",
                "group_name": "building_mass",
                "block_id": block_id,
                "land_use": land_use,
                "source_footprint_ids": footprint_ids,
                "source_layer_clip_zone_ids": sorted(clipped_zone_ids_for_group),
                "source_layer_clip_zone_ids_by_layer": {
                    str(layer_index): sorted(zone_ids)
                    for layer_index, zone_ids in sorted(clipped_zone_ids_by_layer.items())
                },
                "massing_rule": rule,
                "models": models,
            }
        )
    return groups


def generate_buildings(scene: dict[str, Any]) -> dict[str, Any]:
    generated = scene.get("generated") or {}
    adjustments = generated.get("block_zone_adjustments") or {}
    if not adjustments:
        raise BuildingGenerationError("generated.block_zone_adjustments is required")

    adjusted_zones = adjustments.get("adjusted_zones") or []
    footprints_payload = adjustments.get("footprints") or []
    building_entrances = adjustments.get("building_entrances") or []
    if not adjusted_zones:
        raise BuildingGenerationError("generated.block_zone_adjustments.adjusted_zones is required")
    if not footprints_payload:
        raise BuildingGenerationError("generated.block_zone_adjustments.footprints is required")

    footprints = _normalise_footprints(footprints_payload)
    footprints_by_block: dict[str, list[dict[str, Any]]] = {}
    for footprint in footprints:
        footprints_by_block.setdefault(footprint["block_id"], []).append(footprint)

    entrances_by_id = _entrance_lookup(building_entrances)
    entrance_segments = _collect_building_segments(adjusted_zones)
    groups: list[dict[str, Any]] = []
    reports: list[dict[str, Any]] = []

    for index, segment in enumerate(entrance_segments, start=1):
        line = _line_from_segment(segment, f"building entrance segment {segment.get('id')}")
        footprint, match_distance_m = _match_footprint_for_segment(segment, line, footprints_by_block)
        entrance_records: list[dict[str, Any]] = []
        for entrance_id in segment.get("building_entrance_ids") or []:
            record = entrances_by_id.get(entrance_id)
            if record is None:
                raise BuildingGenerationError(
                    f"segment {segment.get('id')} references missing building entrance {entrance_id}"
                )
            entrance_records.append(record)
        groups.append(_build_entrance_group(index, segment, footprint, match_distance_m, entrance_records))
        reports.append(
            {
                "source_boundary_segment_id": segment["id"],
                "selected_footprint_id": footprint["id"],
                "match_method": "nearest_same_block_first_floor_prototype_to_entrance_segment",
                "match_distance_m": match_distance_m,
            }
        )

    public_footprints = [{key: value for key, value in item.items() if not key.startswith("_")} for item in footprints]
    street_geometry = _street_geometry(adjusted_zones)
    facade_geometry = _facade_geometry(adjusted_zones)
    building_list = _building_list(footprints)
    mass_groups = _building_mass_groups(footprints, adjusted_zones)

    return {
        "source_module": "block_zone_adjustment",
        "source_adjustment_zone_count": len(adjusted_zones),
        "footprints": public_footprints,
        "building_entrance": {
            "group_name": "building_entrance",
            "groups": groups,
        },
        "building_entrance_groups": groups,
        "building_mass": {
            "group_name": "building_mass",
            "groups": mass_groups,
        },
        "building_mass_groups": mass_groups,
        "street_geometry": street_geometry,
        "building_facade_geometry": facade_geometry,
        "building_list": building_list,
        "generation_reports": reports,
    }


def _validation(buildings: dict[str, Any]) -> dict[str, Any]:
    groups = buildings.get("building_entrance_groups") or []
    low_groups = [
        group["id"]
        for group in groups
        if group.get("generation_rule", {}).get("levels_above_ground") == LOW_COVERED_CONTEXT_LEVEL_COUNT
    ]
    return {
        "status": "ok",
        "module": "building_generator",
        "key_parameters": {
            "residential_floor_height_m": RESIDENTIAL_FLOOR_HEIGHT_M,
            "commercial_floor_height_m": COMMERCIAL_FLOOR_HEIGHT_M,
            "default_context_level_count": DEFAULT_CONTEXT_LEVEL_COUNT,
            "low_covered_context_level_count": LOW_COVERED_CONTEXT_LEVEL_COUNT,
            "low_covered_adjacent_zone_types": sorted(LOW_COVERED_ADJACENT_ZONE_TYPES),
            "layer_clip_zone_types_by_layer": {
                str(layer_index): sorted(zone_types)
                for layer_index, zone_types in LAYER_CLIP_ZONE_TYPES_BY_LAYER.items()
            },
            "building_entrance_boundary_type": BUILDING_ENTRANCE_BOUNDARY_TYPE,
        },
        "counts": {
            "footprints": len(buildings.get("footprints") or []),
            "building_entrance_groups": len(groups),
            "building_entrance_context_models": sum(
                len(group.get("related_building_models") or []) for group in groups
            ),
            "street_geometry": len(buildings.get("street_geometry") or []),
            "building_facade_geometry": len(buildings.get("building_facade_geometry") or []),
            "building_list": len(buildings.get("building_list") or []),
            "building_mass_groups": len(buildings.get("building_mass_groups") or []),
            "building_mass_models": sum(
                len(group.get("models") or []) for group in buildings.get("building_mass_groups") or []
            ),
            "one_floor_covered_or_passage_groups": len(low_groups),
        },
        "warnings": [],
        "errors": [],
    }


def run(input_path: Path, output_path: Path) -> dict[str, Any]:
    scene = json.loads(input_path.read_text(encoding="utf-8"))
    buildings = generate_buildings(scene)
    output = copy.deepcopy(scene)
    output.setdefault("generated", {})["buildings"] = buildings
    output.setdefault("validation", {})["building_generator"] = _validation(buildings)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate building branch handoff geometry.")
    parser.add_argument("--input", required=True, type=Path, help="Input UrbanScene JSON with block_zone_adjustments")
    parser.add_argument("--output", required=True, type=Path, help="Output UrbanScene JSON with generated.buildings")
    args = parser.parse_args()
    run(args.input, args.output)


if __name__ == "__main__":
    main()
