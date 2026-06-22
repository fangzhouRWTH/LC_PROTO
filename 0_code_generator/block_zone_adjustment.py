"""Adjust block-zone geometry using authored arcade and public-passage inputs.

Consumes block_zone_generator output, creates additional street-side zones, clips
public-passage inserts from the affected source zones, and appends boundary-segment
attributes to every final adjusted zone. Arcade coverage is transferred to facing,
parallel building edges, then clipped from the building footprint.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import random
from pathlib import Path
from typing import Any

from shapely.affinity import translate
from shapely.geometry import GeometryCollection, LineString, MultiPolygon, Point, Polygon
from shapely.ops import unary_union


EPSILON = 1e-6
SUPPORTED_ZONE_TYPES = {"building", "street", "block_entrance", "yard"}
SUPPORTED_URBAN_DESIGN_ELEMENT_TYPES = {"arcade", "public_passage_access"}
ARCADE_SEGMENT_MATCH_TOLERANCE_M = 12.0
ARCADE_BUILDING_PARALLEL_TOLERANCE_DEG = 5.0
PUBLIC_PASSAGE_ACCESS_MATCH_TOLERANCE_M = 6.0
ARCADE_WIDTH_M = 5.0
RESIDENTIAL_PODIUM_DEPTH_M = 12.0
COMMERCIAL_PODIUM_DEPTH_M = 24.0
BLOCK_LOOKUP_TOLERANCE_M = 1.0
ELEMENT_TO_BLOCK_MAX_DISTANCE_M = 40.0
ENTRANCE_PARALLEL_TOLERANCE_DEG = 8.0
MIN_ENTRANCE_SEGMENT_LENGTH_M = 2.0
MIN_STREET_COVERED_ENTRANCE_SEGMENT_LENGTH_M = 10.0
STREET_COVERED_SIDE_PAIR_DISTANCE_M = 6.0
BUILDING_ENTRANCE_SHORT_SEGMENT_THRESHOLD_M = 10.0
BUILDING_ENTRANCE_SEGMENT_LENGTH_M = 8.0
BUILDING_ENTRANCE_POINT_ON_SEGMENT_TOLERANCE_M = 1e-5
COLONNADE_MIN_SPACING_M = 4.0
COLONNADE_MAX_SPACING_M = 5.0
COLONNADE_TARGET_SPACING_M = 4.5
COLONNADE_COLUMN_SIZE_M = 0.4
COLONNADE_STREET_COVERED_SHIFT_M = 0.2
COLONNADE_BUILDING_BOUNDARY_CLEARANCE_M = 1e-5
FRONTAGE_RANK = {"primary_frontage": 3, "secondary_frontage": 2, "other_frontage": 1}
FRONTAGE_BY_ROAD_CLASS = {
    "tree-lined avenue": "primary_frontage",
    "primary": "primary_frontage",
    "secondary": "secondary_frontage",
    "local": "other_frontage",
    "internal road": "other_frontage",
    "expressway": "other_frontage",
}
BOUNDARY_TYPE_VALUES = {
    "block_entrance",
    "street_boundary_primary",
    "street_boundary_secondary",
    "block_boundary_primary",
    "block_boundary_secondary",
    "block_boundary_other",
    "building_entrance_main",
    "building_wall",
    "yard_boundary",
    "other_type",
}


class AdjustmentError(ValueError):
    pass


def _polygonal_geometry(geometry: Any, label: str) -> Polygon | MultiPolygon:
    if isinstance(geometry, Polygon):
        result = geometry
    elif isinstance(geometry, MultiPolygon):
        polygons = [item for item in geometry.geoms if isinstance(item, Polygon) and item.area > EPSILON]
        if not polygons:
            raise AdjustmentError(f"{label} has no polygonal area")
        result = unary_union(polygons)
    elif isinstance(geometry, GeometryCollection):
        polygons = [item for item in geometry.geoms if isinstance(item, Polygon) and item.area > EPSILON]
        if not polygons:
            raise AdjustmentError(f"{label} has no polygonal area")
        result = unary_union(polygons)
    else:
        raise AdjustmentError(f"{label} returned unsupported geometry type {geometry.geom_type}")
    if result.is_empty:
        raise AdjustmentError(f"{label} is empty")
    if not isinstance(result, (Polygon, MultiPolygon)):
        raise AdjustmentError(f"{label} must remain polygonal")
    if not result.is_valid:
        raise AdjustmentError(f"{label} must be valid")
    if result.area <= EPSILON:
        raise AdjustmentError(f"{label} must have positive area")
    return result


def _polygonal_or_none(geometry: Any) -> Polygon | MultiPolygon | None:
    if geometry.is_empty:
        return None
    if isinstance(geometry, Polygon):
        return geometry if geometry.area > EPSILON and geometry.is_valid else None
    if isinstance(geometry, MultiPolygon):
        polygons = [item for item in geometry.geoms if isinstance(item, Polygon) and item.area > EPSILON and item.is_valid]
        return unary_union(polygons) if polygons else None
    if isinstance(geometry, GeometryCollection):
        polygons = [item for item in geometry.geoms if isinstance(item, Polygon) and item.area > EPSILON and item.is_valid]
        return unary_union(polygons) if polygons else None
    return None


def serialise_geometry(geometry: Polygon | MultiPolygon) -> dict[str, Any]:
    polygons = [geometry] if isinstance(geometry, Polygon) else list(geometry.geoms)
    return {
        "type": "MultiPolygon2D" if len(polygons) > 1 else "Polygon2D",
        "polygons": [
            {
                "outer": [[round(x, 6), round(y, 6)] for x, y in polygon.exterior.coords],
                "holes": [
                    [[round(x, 6), round(y, 6)] for x, y in interior.coords]
                    for interior in polygon.interiors
                ],
            }
            for polygon in polygons
        ],
    }


def deserialise_geometry(value: dict[str, Any], label: str) -> Polygon | MultiPolygon:
    if value.get("type") not in {"Polygon2D", "MultiPolygon2D"}:
        raise AdjustmentError(f"{label} must be Polygon2D or MultiPolygon2D")
    polygons = []
    for index, item in enumerate(value.get("polygons") or []):
        polygon = Polygon(item.get("outer") or [], item.get("holes") or [])
        if polygon.is_empty or not polygon.is_valid or polygon.area <= EPSILON:
            raise AdjustmentError(f"{label} polygon {index} must be valid and non-zero-area")
        polygons.append(polygon)
    if not polygons:
        raise AdjustmentError(f"{label} must contain at least one polygon")
    return _polygonal_geometry(unary_union(polygons), label)


def _polyline_geometry(value: dict[str, Any], label: str) -> LineString:
    if value.get("type") != "Polyline2D":
        raise AdjustmentError(f"{label} must be Polyline2D")
    points = value.get("points") or []
    if len(points) < 2:
        raise AdjustmentError(f"{label} must contain at least two points")
    line = LineString(points)
    if line.is_empty or line.length <= EPSILON:
        raise AdjustmentError(f"{label} must be non-zero length")
    return line


def _point_geometry(value: dict[str, Any], label: str) -> Point:
    if value.get("type") != "Point2D":
        raise AdjustmentError(f"{label} must be Point2D")
    point = value.get("coordinates")
    if not isinstance(point, list) or len(point) < 2:
        raise AdjustmentError(f"{label} must provide coordinates [x, y]")
    return Point(float(point[0]), float(point[1]))


def _parse_urban_design_elements(scene: dict[str, Any]) -> list[dict[str, Any]]:
    authored = ((scene.get("inputs") or {}).get("urban_design_elements") or [])
    if not isinstance(authored, list):
        raise AdjustmentError("inputs.urban_design_elements must be a list")
    result = []
    for item in authored:
        element_type = item.get("type")
        element_id = str(item.get("id"))
        if element_type not in SUPPORTED_URBAN_DESIGN_ELEMENT_TYPES:
            continue
        geometry = (
            _polyline_geometry(item.get("geometry") or {}, f"urban_design_element {element_id}")
            if element_type == "arcade"
            else _point_geometry(item.get("geometry") or {}, f"urban_design_element {element_id}")
        )
        result.append({
            "id": element_id,
            "type": element_type,
            "attributes": item.get("attributes") or {},
            "geometry": geometry,
        })
    return result


def _segment_matches(segment: LineString, element: dict[str, Any]) -> bool:
    tolerance = ARCADE_SEGMENT_MATCH_TOLERANCE_M if element["type"] == "arcade" else PUBLIC_PASSAGE_ACCESS_MATCH_TOLERANCE_M
    return segment.distance(element["geometry"]) <= tolerance


def _segment_record(
    zone: dict[str, Any],
    polygon_index: int,
    ring_role: str,
    ring_index: int,
    split_index: int,
    start: tuple[float, float],
    end: tuple[float, float],
    matched_elements: list[dict[str, Any]],
    adjacent_zone: dict[str, Any] | None,
) -> dict[str, Any]:
    line = LineString([start, end])
    dx, dy = end[0] - start[0], end[1] - start[1]
    orientation_deg = math.degrees(math.atan2(dy, dx))
    arcade_ids = [item["id"] for item in matched_elements if item["type"] == "arcade"]
    public_passage_ids = [item["id"] for item in matched_elements if item["type"] == "public_passage_access"]
    return {
        "id": f"{zone['id']}_{ring_role}_{polygon_index + 1:02d}_{ring_index + 1:02d}_{split_index + 1:02d}",
        "zone_id": zone["id"],
        "block_id": zone["block_id"],
        "zone_type": zone["zone_type"],
        "polygon_index": polygon_index,
        "ring_role": ring_role,
        "segment_index": ring_index,
        "split_index": split_index,
        "geometry": {
            "type": "Polyline2D",
            "points": [[round(start[0], 6), round(start[1], 6)], [round(end[0], 6), round(end[1], 6)]],
        },
        "start": [round(start[0], 6), round(start[1], 6)],
        "end": [round(end[0], 6), round(end[1], 6)],
        "length_m": round(line.length, 6),
        "orientation_deg": round(orientation_deg, 6),
        "global_input_match_ids": [item["id"] for item in matched_elements],
        "has_arcade_influence": bool(arcade_ids),
        "arcade_ids": arcade_ids,
        "has_public_passage_access": bool(public_passage_ids),
        "public_passage_access_ids": public_passage_ids,
        "adjacent_zone_id": None if adjacent_zone is None else adjacent_zone["id"],
        "adjacent_zone_type": None if adjacent_zone is None else adjacent_zone["zone_type"],
        "adjacent_relationship": "zone_to_zone" if adjacent_zone is not None else "unmatched_boundary",
        "related_zone_types": [zone["zone_type"]] if adjacent_zone is None else [zone["zone_type"], adjacent_zone["zone_type"]],
        "boundary_type": "zone_boundary_segment",
        "building_entrance_ids": [],
        "building_entrance_roles": [],
        "adjustment_role": f"{zone['zone_type']}_boundary_segment",
    }


def _iter_line_parts(geometry: Any) -> list[LineString]:
    if geometry.is_empty:
        return []
    if isinstance(geometry, LineString):
        return [geometry] if geometry.length > EPSILON else []
    if hasattr(geometry, "geoms"):
        result: list[LineString] = []
        for part in geometry.geoms:
            result.extend(_iter_line_parts(part))
        return result
    return []


def _projected_distance_on_segment(segment: LineString, point: tuple[float, float]) -> float:
    distance = segment.project(Point(point))
    if distance <= EPSILON:
        return 0.0
    if segment.length - distance <= EPSILON:
        return segment.length
    return distance


def _unique_split_distances(distances: list[float], segment_length: float) -> list[float]:
    clamped = [min(max(value, 0.0), segment_length) for value in distances]
    result: list[float] = []
    for value in sorted(clamped):
        if not result or abs(value - result[-1]) > EPSILON:
            result.append(value)
    if not result or result[0] > EPSILON:
        result.insert(0, 0.0)
    if segment_length - result[-1] > EPSILON:
        result.append(segment_length)
    return result


def _line_between_distances(segment: LineString, start_distance: float, end_distance: float) -> LineString:
    start_point = segment.interpolate(start_distance, normalized=False)
    end_point = segment.interpolate(end_distance, normalized=False)
    return LineString([
        (start_point.x, start_point.y),
        (end_point.x, end_point.y),
    ])


def _segment_split_distances(
    segment: LineString,
    zone: dict[str, Any],
    all_zone_geometries: list[dict[str, Any]],
) -> list[float]:
    distances = [0.0, segment.length]
    for other in all_zone_geometries:
        if other["id"] == zone["id"]:
            continue
        shared = segment.intersection(other["geometry"].boundary)
        for line in _iter_line_parts(shared):
            coordinates = list(line.coords)
            distances.append(_projected_distance_on_segment(segment, coordinates[0]))
            distances.append(_projected_distance_on_segment(segment, coordinates[-1]))
    return _unique_split_distances(distances, segment.length)


def _adjacent_zone_for_segment(
    segment: LineString,
    zone: dict[str, Any],
    all_zone_geometries: list[dict[str, Any]],
) -> dict[str, Any] | None:
    matches = []
    for other in all_zone_geometries:
        if other["id"] == zone["id"]:
            continue
        shared_length = segment.intersection(other["geometry"].boundary).length
        if shared_length > EPSILON:
            matches.append((shared_length, other))
    if not matches:
        return None
    matches.sort(key=lambda item: item[0], reverse=True)
    if len(matches) > 1 and matches[1][0] > EPSILON:
        raise AdjustmentError(
            f"boundary segment of {zone['id']} has multiple positive-length adjacent zones: "
            f"{matches[0][1]['id']} and {matches[1][1]['id']}"
        )
    return matches[0][1]


def _extract_boundary_segments(
    zone: dict[str, Any],
    geometry: Polygon | MultiPolygon,
    elements: list[dict[str, Any]],
    all_zone_geometries: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Return boundary segments split to one owner-zone / one adjacent-zone relation.

    Accepted geometry is a valid Polygon/MultiPolygon in local metres. Ring edges
    are split at positive-length shared-boundary endpoints against all other final
    adjusted zones in the same result. Point-only touches do not create adjacency.
    """
    polygons = [geometry] if isinstance(geometry, Polygon) else list(geometry.geoms)
    result = []
    for polygon_index, polygon in enumerate(polygons):
        ring_sets = [("outer", list(polygon.exterior.coords))]
        ring_sets.extend(("hole", list(interior.coords)) for interior in polygon.interiors)
        for ring_role, ring in ring_sets:
            for segment_index, (start, end) in enumerate(zip(ring, ring[1:])):
                segment = LineString([start, end])
                split_distances = _segment_split_distances(segment, zone, all_zone_geometries)
                for split_index, (start_distance, end_distance) in enumerate(zip(split_distances, split_distances[1:])):
                    if end_distance - start_distance <= EPSILON:
                        continue
                    split_segment = _line_between_distances(segment, start_distance, end_distance)
                    matched_elements = [item for item in elements if _segment_matches(split_segment, item)]
                    adjacent_zone = _adjacent_zone_for_segment(split_segment, zone, all_zone_geometries)
                    result.append(_segment_record(
                        zone,
                        polygon_index,
                        ring_role,
                        segment_index,
                        split_index,
                        split_segment.coords[0],
                        split_segment.coords[-1],
                        matched_elements,
                        adjacent_zone,
                    ))
    return result


def _segment_line_from_record(segment: dict[str, Any]) -> LineString:
    return LineString(segment["geometry"]["points"])


def _entrance_applies_to_segment(entrance: dict[str, Any], segment: dict[str, Any], line: LineString) -> bool:
    if entrance["block_id"] != segment["block_id"]:
        return False
    if segment["zone_id"] != entrance["building_zone_id"] and segment.get("adjacent_zone_id") != entrance["building_zone_id"]:
        return False
    point = Point(entrance["geometry"]["coordinates"])
    if line.distance(point) > BUILDING_ENTRANCE_POINT_ON_SEGMENT_TOLERANCE_M:
        return False
    projected = line.project(point)
    return -BUILDING_ENTRANCE_POINT_ON_SEGMENT_TOLERANCE_M <= projected <= line.length + BUILDING_ENTRANCE_POINT_ON_SEGMENT_TOLERANCE_M


def _rewrite_segment_geometry(segment: dict[str, Any], line: LineString, split_index: int) -> dict[str, Any]:
    start = tuple(line.coords[0])
    end = tuple(line.coords[-1])
    dx, dy = end[0] - start[0], end[1] - start[1]
    updated = dict(segment)
    updated["id"] = f"{segment['zone_id']}_{segment['ring_role']}_{segment['polygon_index'] + 1:02d}_{segment['segment_index'] + 1:02d}_{split_index + 1:02d}"
    updated["split_index"] = split_index
    updated["geometry"] = {
        "type": "Polyline2D",
        "points": [[round(start[0], 6), round(start[1], 6)], [round(end[0], 6), round(end[1], 6)]],
    }
    updated["start"] = [round(start[0], 6), round(start[1], 6)]
    updated["end"] = [round(end[0], 6), round(end[1], 6)]
    updated["length_m"] = round(line.length, 6)
    updated["orientation_deg"] = round(math.degrees(math.atan2(dy, dx)), 6)
    return updated


def _mark_building_entrance_segment(segment: dict[str, Any], entrances: list[dict[str, Any]]) -> dict[str, Any]:
    updated = dict(segment)
    updated["boundary_type"] = "building_entrance_segment"
    updated["building_entrance_ids"] = sorted(entrance["id"] for entrance in entrances)
    updated["building_entrance_roles"] = sorted({entrance["entry_role"] for entrance in entrances})
    updated["building_entrance_types"] = sorted({entrance["entrance_type"] for entrance in entrances})
    return updated


def _apply_building_entrance_segments_to_one_segment(
    segment: dict[str, Any],
    entrances: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    line = _segment_line_from_record(segment)
    matching = [entrance for entrance in entrances if _entrance_applies_to_segment(entrance, segment, line)]
    if not matching:
        return [segment]
    if line.length < BUILDING_ENTRANCE_SHORT_SEGMENT_THRESHOLD_M:
        return [_mark_building_entrance_segment(segment, matching)]

    entrance_windows = []
    half_length = BUILDING_ENTRANCE_SEGMENT_LENGTH_M * 0.5
    for entrance in matching:
        projected = line.project(Point(entrance["geometry"]["coordinates"]))
        start_distance = projected - half_length
        end_distance = projected + half_length
        if start_distance < -EPSILON or end_distance > line.length + EPSILON:
            raise AdjustmentError(
                f"building entrance {entrance['id']} cannot create a centered "
                f"{BUILDING_ENTRANCE_SEGMENT_LENGTH_M} m segment on boundary segment {segment['id']}"
            )
        entrance_windows.append((max(0.0, start_distance), min(line.length, end_distance), entrance))
    sorted_windows = sorted(entrance_windows, key=lambda item: item[0])
    merged_windows: list[tuple[float, float, list[dict[str, Any]]]] = []
    for start_distance, end_distance, entrance in sorted_windows:
        if not merged_windows or start_distance - merged_windows[-1][1] > EPSILON:
            merged_windows.append((start_distance, end_distance, [entrance]))
            continue
        previous_start, previous_end, previous_entrances = merged_windows[-1]
        merged_windows[-1] = (
            previous_start,
            max(previous_end, end_distance),
            [*previous_entrances, entrance],
        )

    breakpoints = _unique_split_distances(
        [0.0, line.length, *[value for start, end, _ in merged_windows for value in (start, end)]],
        line.length,
    )
    result = []
    for split_index, (start_distance, end_distance) in enumerate(zip(breakpoints, breakpoints[1:])):
        if end_distance - start_distance <= EPSILON:
            continue
        child_line = _line_between_distances(line, start_distance, end_distance)
        child = _rewrite_segment_geometry(segment, child_line, split_index)
        child_window_entrances = [
            entrance
            for window_start, window_end, entrances_in_window in merged_windows
            if start_distance >= window_start - EPSILON and end_distance <= window_end + EPSILON
            for entrance in entrances_in_window
        ]
        if child_window_entrances:
            child = _mark_building_entrance_segment(child, child_window_entrances)
        result.append(child)
    return result


def _apply_building_entrance_segments(
    adjusted_zones: list[dict[str, Any]],
    building_entrances: list[dict[str, Any]],
) -> None:
    """Split final boundary segments into dedicated building-entrance segments.

    A selected entrance point on a short segment marks the whole segment. On a
    longer segment, an 8 m segment centred on the point is created and the
    original boundary segment is re-split around it. The operation is applied to
    every zone-side segment that contains the entrance point, including the
    adjacent public-space side when present.
    """
    if not building_entrances:
        return
    for zone in adjusted_zones:
        next_segments = []
        for segment in zone["boundary_segments"]:
            next_segments.extend(_apply_building_entrance_segments_to_one_segment(segment, building_entrances))
        zone["boundary_segments"] = next_segments
        zone["matched_global_input_ids"] = sorted({item for segment in next_segments for item in segment["global_input_match_ids"]})


def _ensure_unique_boundary_segment_ids(adjusted_zones: list[dict[str, Any]]) -> None:
    """Ensure each boundary segment has a stable unique ID after all re-splitting.

    Segment extraction and later entrance re-splitting can create multiple child
    records from one original ring edge. They are valid separate segments, but
    duplicate IDs make JSON inspection and Blender rendering ambiguous. This pass
    preserves the first occurrence of an ID and appends a deterministic
    occurrence suffix to later duplicates.
    """
    seen: dict[str, int] = {}
    for zone in adjusted_zones:
        for segment in zone.get("boundary_segments") or []:
            base_id = segment["id"]
            occurrence = seen.get(base_id, 0) + 1
            seen[base_id] = occurrence
            if occurrence == 1:
                segment["boundary_segment_base_id"] = base_id
                continue
            segment["boundary_segment_base_id"] = base_id
            segment["id"] = f"{base_id}_part_{occurrence:02d}"


def _colonnade_point_distances(segment_length: float) -> list[float]:
    """Return deterministic column-chain distances with 4-5 m spacing where possible."""
    if segment_length <= EPSILON:
        return []
    if segment_length < COLONNADE_MIN_SPACING_M:
        return [segment_length * 0.5]
    count = max(1, round(segment_length / COLONNADE_TARGET_SPACING_M))
    spacing = segment_length / count
    if spacing > COLONNADE_MAX_SPACING_M:
        count = math.ceil(segment_length / COLONNADE_MAX_SPACING_M)
        spacing = segment_length / count
    elif spacing < COLONNADE_MIN_SPACING_M and count > 1:
        count = math.floor(segment_length / COLONNADE_MIN_SPACING_M)
        spacing = segment_length / count
    return [(index + 0.5) * spacing for index in range(count)]


def _normal_toward_target_zone(
    point: Point,
    tangent: tuple[float, float],
    target_geometry: Polygon | MultiPolygon,
) -> tuple[float, float]:
    left = (-tangent[1], tangent[0])
    right = (tangent[1], -tangent[0])
    left_probe = Point(point.x + left[0] * COLONNADE_STREET_COVERED_SHIFT_M, point.y + left[1] * COLONNADE_STREET_COVERED_SHIFT_M)
    right_probe = Point(point.x + right[0] * COLONNADE_STREET_COVERED_SHIFT_M, point.y + right[1] * COLONNADE_STREET_COVERED_SHIFT_M)
    if target_geometry.buffer(EPSILON).covers(left_probe):
        return left
    if target_geometry.buffer(EPSILON).covers(right_probe):
        return right
    return left if left_probe.distance(target_geometry) <= right_probe.distance(target_geometry) else right


def _column_square(
    centre: Point,
    tangent: tuple[float, float],
    normal: tuple[float, float],
) -> Polygon:
    half = COLONNADE_COLUMN_SIZE_M * 0.5
    shifted = (
        centre.x + normal[0] * COLONNADE_STREET_COVERED_SHIFT_M,
        centre.y + normal[1] * COLONNADE_STREET_COVERED_SHIFT_M,
    )
    points = [
        (
            shifted[0] + tangent[0] * tx * half + normal[0] * ny * half,
            shifted[1] + tangent[1] * tx * half + normal[1] * ny * half,
        )
        for tx, ny in [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)]
    ]
    polygon = Polygon(points)
    if polygon.is_empty or not polygon.is_valid or polygon.area <= EPSILON:
        raise AdjustmentError("generated colonnade column polygon must be valid and non-zero-area")
    return polygon


def _generate_colonnade_columns(adjusted_zones: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Generate column polygons on street/street-covered shared boundary segments.

    Only `street` zone boundary segments whose adjacent zone is `street_covered`
    are used, which prevents duplicate generation from the opposite side. Column
    centre points are spaced at approximately 4.5 m, constrained to 4-5 m when
    the segment length allows it. Candidate points lying on a building boundary
    are removed.
    """
    zone_lookup = {
        zone["id"]: {**zone, "geometry_obj": deserialise_geometry(zone["geometry"], zone["id"])}
        for zone in adjusted_zones
    }
    building_boundaries = [
        zone["geometry_obj"].boundary
        for zone in zone_lookup.values()
        if zone["zone_type"] == "building"
    ]
    columns = []
    column_index = 1
    for zone in adjusted_zones:
        if zone["zone_type"] != "street":
            continue
        for segment in zone["boundary_segments"]:
            if segment.get("adjacent_zone_type") != "street_covered":
                continue
            street_covered_zone = zone_lookup.get(segment.get("adjacent_zone_id"))
            if street_covered_zone is None:
                raise AdjustmentError(f"street-covered adjacent zone {segment.get('adjacent_zone_id')} is missing")
            line = _segment_line_from_record(segment)
            if line.length <= EPSILON:
                continue
            dx = line.coords[-1][0] - line.coords[0][0]
            dy = line.coords[-1][1] - line.coords[0][1]
            length = math.hypot(dx, dy)
            tangent = (dx / length, dy / length)
            for distance in _colonnade_point_distances(line.length):
                point = line.interpolate(distance, normalized=False)
                if any(point.distance(boundary) <= COLONNADE_BUILDING_BOUNDARY_CLEARANCE_M for boundary in building_boundaries):
                    continue
                normal = _normal_toward_target_zone(point, tangent, street_covered_zone["geometry_obj"])
                polygon = _column_square(point, tangent, normal)
                columns.append({
                    "id": f"colonnade_column_{column_index:04d}",
                    "block_id": zone["block_id"],
                    "source_street_zone_id": zone["id"],
                    "source_street_covered_zone_id": street_covered_zone["id"],
                    "source_boundary_segment_id": segment["id"],
                    "spacing_rule": "4_to_5m_point_array",
                    "column_size_m": COLONNADE_COLUMN_SIZE_M,
                    "shift_to_street_covered_m": COLONNADE_STREET_COVERED_SHIFT_M,
                    "center_point": {
                        "type": "Point2D",
                        "coordinates": [round(point.x, 6), round(point.y, 6)],
                    },
                    "geometry": serialise_geometry(polygon),
                })
                column_index += 1
    return columns


def _undirected_unit(line: LineString) -> tuple[float, float]:
    dx = line.coords[-1][0] - line.coords[0][0]
    dy = line.coords[-1][1] - line.coords[0][1]
    length = math.hypot(dx, dy)
    if length <= EPSILON:
        raise AdjustmentError("direction requires non-zero segment")
    ux, uy = dx / length, dy / length
    if ux < -EPSILON or (abs(ux) <= EPSILON and uy < -EPSILON):
        ux, uy = -ux, -uy
    return ux, uy


def _parallel_to_direction(line: LineString, direction: tuple[float, float], tolerance_deg: float) -> bool:
    ux, uy = _undirected_unit(line)
    dot = abs(ux * direction[0] + uy * direction[1])
    return dot >= math.cos(math.radians(tolerance_deg))


def _short_edge_direction(geometry: Polygon | MultiPolygon) -> tuple[float, float] | None:
    """Return the undirected short-edge direction of a rectangle-like polygon."""
    polygon = geometry if isinstance(geometry, Polygon) else max(geometry.geoms, key=lambda item: item.area)
    rectangle = polygon.minimum_rotated_rectangle
    coords = list(rectangle.exterior.coords)
    edges = [
        LineString([start, end])
        for start, end in zip(coords, coords[1:])
        if LineString([start, end]).length > EPSILON
    ]
    if len(edges) < 4:
        return None
    shortest = min(edges, key=lambda item: item.length)
    return _undirected_unit(shortest)


def _rectangular_boundary_type(segment: dict[str, Any], target_zone: dict[str, Any]) -> str:
    direction = _short_edge_direction(target_zone["geometry_obj"])
    if direction is not None and _parallel_to_direction(_segment_line_from_record(segment), direction, ENTRANCE_PARALLEL_TOLERANCE_DEG):
        return "street_boundary_primary"
    return "street_boundary_secondary"


def _frontage_boundary_type(frontage_type: str | None) -> str:
    if frontage_type == "primary_frontage":
        return "block_boundary_primary"
    if frontage_type == "secondary_frontage":
        return "block_boundary_secondary"
    return "block_boundary_other"


def _outer_frontage_for_segment(segment: dict[str, Any], block: dict[str, Any]) -> tuple[str | None, dict[str, Any] | None]:
    line = _segment_line_from_record(segment)
    boundaries = block.get("boundary_metadata") or []
    if not boundaries:
        return None, None
    best = min(boundaries, key=lambda item: line.distance(LineString(item["straight_geometry"])))
    boundary_line = LineString(best["straight_geometry"])
    if line.distance(boundary_line) > BLOCK_LOOKUP_TOLERANCE_M:
        return None, None
    frontage = FRONTAGE_BY_ROAD_CLASS.get(str(best.get("road_class")), "other_frontage")
    return frontage, best


def _assign_boundary_types(
    adjusted_zones: list[dict[str, Any]],
    generated_blocks: list[dict[str, Any]],
) -> None:
    """Append requested boundary_type enum to every final boundary segment.

    The segment is directional: the owner zone is `zone_id` and the target is
    `adjacent_zone_id` when present. Unmatched outer-road segments are classified
    from the closest block frontage metadata.
    """
    zone_lookup = {
        zone["id"]: {**zone, "geometry_obj": deserialise_geometry(zone["geometry"], zone["id"])}
        for zone in adjusted_zones
    }
    block_lookup = {block["id"]: block for block in generated_blocks}
    for zone in adjusted_zones:
        block = block_lookup[zone["block_id"]]
        for segment in zone["boundary_segments"]:
            target_id = segment.get("adjacent_zone_id")
            target_zone = zone_lookup.get(target_id) if target_id else None
            if segment.get("building_entrance_ids"):
                boundary_type = "building_entrance_main"
            elif target_zone is None:
                frontage_type, boundary = _outer_frontage_for_segment(segment, block)
                boundary_type = _frontage_boundary_type(frontage_type) if frontage_type else "other_type"
                segment["outer_frontage_type"] = frontage_type
                if boundary is not None:
                    segment["outer_road_id"] = boundary.get("road_id")
                    segment["outer_road_class"] = boundary.get("road_class")
            elif target_zone["zone_type"] == "block_entrance":
                boundary_type = "block_entrance"
            elif target_zone["zone_type"] in {"street", "street_covered"}:
                boundary_type = _rectangular_boundary_type(segment, target_zone)
            elif target_zone["zone_type"] == "yard":
                boundary_type = "yard_boundary"
            elif target_zone["zone_type"] == "public_passage":
                boundary_type = _rectangular_boundary_type(segment, target_zone)
            elif target_zone["zone_type"] == "building":
                boundary_type = "building_wall"
            else:
                boundary_type = "other_type"
            if boundary_type not in BOUNDARY_TYPE_VALUES:
                raise AdjustmentError(f"unsupported boundary_type generated: {boundary_type}")
            segment["boundary_type"] = boundary_type


def _find_block_for_geometry(geometry: Point | LineString, blocks: list[dict[str, Any]]) -> dict[str, Any]:
    probe = geometry if isinstance(geometry, Point) else geometry.interpolate(0.5, normalized=True)
    best = None
    best_distance = float("inf")
    for block in blocks:
        polygon = Polygon(block["polygon"])
        if polygon.buffer(BLOCK_LOOKUP_TOLERANCE_M).covers(probe):
            return block
        distance = polygon.distance(probe)
        if distance < best_distance:
            best_distance = distance
            best = block
    if best is not None and best_distance <= ELEMENT_TO_BLOCK_MAX_DISTANCE_M:
        return best
    raise AdjustmentError(f"could not match geometry to any block: {geometry.wkt}")


def _match_control(block: dict[str, Any], controls: list[dict[str, Any]]) -> dict[str, Any]:
    polygon = Polygon(block["polygon"])
    matches = []
    for control in controls:
        position = control.get("match_position")
        if isinstance(position, list) and len(position) >= 2 and polygon.covers(Point(float(position[0]), float(position[1]))):
            matches.append(control)
    if len(matches) != 1:
        raise AdjustmentError(f"block {block['id']} must match exactly one parcel control; found {len(matches)}")
    return matches[0]


def _podium_depth_for_control(control: dict[str, Any]) -> float:
    authored = control.get("podium_depth_m")
    if authored is not None:
        value = float(authored)
        if value <= EPSILON:
            raise AdjustmentError(f"parcel control {control.get('id')} podium_depth_m must be positive")
        return value
    land_use = control.get("land_use")
    return RESIDENTIAL_PODIUM_DEPTH_M if land_use == "R" else COMMERCIAL_PODIUM_DEPTH_M


def _buildable_zone_for_block(block_id: str, buildable_zones: list[dict[str, Any]]) -> dict[str, Any]:
    matches = [zone for zone in buildable_zones if zone.get("block_id") == block_id]
    if len(matches) != 1:
        raise AdjustmentError(f"block {block_id} must have exactly one buildable zone; found {len(matches)}")
    return matches[0]


def _street_depth_for_boundary(boundary: dict[str, Any], buildable_zone: dict[str, Any]) -> float:
    road_id = boundary.get("road_id")
    matches = [
        item for item in buildable_zone.get("setback_boundaries") or []
        if item.get("road_id") == road_id
    ]
    if len(matches) != 1:
        raise AdjustmentError(
            f"buildable zone {buildable_zone.get('id')} must contain exactly one setback boundary for road {road_id}; found {len(matches)}"
        )
    depth_m = float(matches[0]["effective_setback_m"])
    if depth_m <= EPSILON:
        raise AdjustmentError(f"street depth for road {road_id} must be positive")
    return depth_m


def _nearest_boundary_metadata(block: dict[str, Any], geometry: Point | LineString) -> dict[str, Any]:
    best = None
    best_distance = float("inf")
    probe = geometry if isinstance(geometry, Point) else geometry.interpolate(0.5, normalized=True)
    for boundary in block.get("boundary_metadata") or []:
        line = LineString(boundary["straight_geometry"])
        distance = line.distance(probe)
        if distance < best_distance:
            best_distance = distance
            best = boundary
    if best is None:
        raise AdjustmentError(f"block {block['id']} has no boundary_metadata")
    return best


def _edge_frame(boundary: dict[str, Any], block_polygon: Polygon) -> tuple[tuple[float, float], tuple[float, float]]:
    start, end = boundary["straight_geometry"]
    dx, dy = float(end[0]) - float(start[0]), float(end[1]) - float(start[1])
    length = math.hypot(dx, dy)
    if length <= EPSILON:
        raise AdjustmentError("boundary straight_geometry must be non-zero length")
    tangent = (dx / length, dy / length)
    left_normal = (-tangent[1], tangent[0])
    midpoint = ((float(start[0]) + float(end[0])) * 0.5, (float(start[1]) + float(end[1])) * 0.5)
    left_probe = Point(midpoint[0] + left_normal[0], midpoint[1] + left_normal[1])
    right_probe = Point(midpoint[0] - left_normal[0], midpoint[1] - left_normal[1])
    if block_polygon.buffer(BLOCK_LOOKUP_TOLERANCE_M).covers(left_probe):
        return tangent, left_normal
    if block_polygon.buffer(BLOCK_LOOKUP_TOLERANCE_M).covers(right_probe):
        return tangent, (-left_normal[0], -left_normal[1])
    raise AdjustmentError("could not resolve inward block normal from boundary")


def _project_point_to_boundary(point: Point, boundary: dict[str, Any]) -> Point:
    line = LineString(boundary["straight_geometry"])
    if line.length <= EPSILON:
        raise AdjustmentError("boundary straight_geometry must be non-zero length")
    return line.interpolate(line.project(point))


def _access_rectangle(point: Point, tangent: tuple[float, float], normal: tuple[float, float], width_m: float, depth_m: float) -> Polygon:
    half_width = width_m * 0.5
    origin_a = (point.x - tangent[0] * half_width, point.y - tangent[1] * half_width)
    origin_b = (point.x + tangent[0] * half_width, point.y + tangent[1] * half_width)
    inner_b = (origin_b[0] + normal[0] * depth_m, origin_b[1] + normal[1] * depth_m)
    inner_a = (origin_a[0] + normal[0] * depth_m, origin_a[1] + normal[1] * depth_m)
    polygon = Polygon([origin_a, origin_b, inner_b, inner_a])
    return _polygonal_geometry(polygon, "public_passage_access rectangle")


def _connection_rectangle(start: Point, end: Point, width_m: float) -> Polygon:
    dx, dy = end.x - start.x, end.y - start.y
    length = math.hypot(dx, dy)
    if length <= EPSILON:
        raise AdjustmentError("paired public_passage_access points must not project to the same boundary point")
    nx, ny = -dy / length * width_m * 0.5, dx / length * width_m * 0.5
    polygon = Polygon([
        (start.x + nx, start.y + ny),
        (end.x + nx, end.y + ny),
        (end.x - nx, end.y - ny),
        (start.x - nx, start.y - ny),
    ])
    return _polygonal_geometry(polygon, "public passage connection rectangle")


def _one_sided_arcade_strip(line: LineString, normal: tuple[float, float], width_m: float) -> Polygon | MultiPolygon:
    dx, dy = line.coords[-1][0] - line.coords[0][0], line.coords[-1][1] - line.coords[0][1]
    line_length = math.hypot(dx, dy)
    if line_length <= EPSILON:
        raise AdjustmentError("arcade line must be non-zero length")
    tangent = (dx / line_length, dy / line_length)
    left_normal = (-tangent[1], tangent[0])
    sign = 1.0 if (left_normal[0] * normal[0] + left_normal[1] * normal[1]) >= 0 else -1.0
    strip = line.buffer(sign * width_m, single_sided=True, cap_style=2, join_style=2)
    return _polygonal_geometry(strip, "arcade one-sided strip")


def _ring_segments(polygon: Polygon) -> list[LineString]:
    """Return non-zero exterior segments; coordinates are local projected metres.

    This intentionally uses only the exterior ring: an arcade facing the public
    street cannot be assigned to a courtyard-hole boundary. Touching endpoints
    are retained as boundary segments, while zero-length segments are rejected.
    """
    return [
        LineString([start, end])
        for start, end in zip(polygon.exterior.coords, list(polygon.exterior.coords)[1:])
        if LineString([start, end]).length > EPSILON
    ]


def _lines_parallel(first: LineString, second: LineString, tolerance_deg: float) -> bool:
    """Check undirected line parallelism in local XY metres using angular tolerance."""
    first_dx, first_dy = first.coords[-1][0] - first.coords[0][0], first.coords[-1][1] - first.coords[0][1]
    second_dx, second_dy = second.coords[-1][0] - second.coords[0][0], second.coords[-1][1] - second.coords[0][1]
    first_length, second_length = math.hypot(first_dx, first_dy), math.hypot(second_dx, second_dy)
    if first_length <= EPSILON or second_length <= EPSILON:
        raise AdjustmentError("parallel check requires non-zero line segments")
    absolute_dot = abs((first_dx * second_dx + first_dy * second_dy) / (first_length * second_length))
    return absolute_dot >= math.cos(math.radians(tolerance_deg))


def _residential_entrance_candidates(
    building_zone: dict[str, Any],
    block: dict[str, Any],
    corners: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Create real building-boundary midpoint candidates for one residential block.

    Inputs are a valid Polygon/MultiPolygon building footprint and the source block's
    classified corners/boundaries in local projected metres. Every candidate is the
    midpoint of an exterior building segment. A segment parallel to a nearby block
    boundary is an edge candidate; otherwise it is treated as a chamfer candidate
    and linked to its nearest source corner. Holes are deliberately excluded because
    they do not face the public block perimeter. GEOS distances are final decisions;
    no bounding-box predicate is used.
    """
    candidates = []
    building_geometry = building_zone["geometry"]
    polygons = [building_geometry] if isinstance(building_geometry, Polygon) else list(building_geometry.geoms)
    boundaries = [
        {**item, "line": LineString(item["straight_geometry"])}
        for item in block.get("boundary_metadata") or []
    ]
    if not boundaries:
        raise AdjustmentError(f"block {block['id']} has no boundary metadata for residential entrances")
    for polygon_index, polygon in enumerate(polygons):
        for segment_index, segment in enumerate(_ring_segments(polygon)):
            if segment.length < MIN_ENTRANCE_SEGMENT_LENGTH_M:
                continue
            midpoint = segment.interpolate(0.5, normalized=True)
            parallel_boundaries = [
                item for item in boundaries
                if _lines_parallel(segment, item["line"], ENTRANCE_PARALLEL_TOLERANCE_DEG)
            ]
            if parallel_boundaries:
                boundary = min(parallel_boundaries, key=lambda item: segment.distance(item["line"]))
                frontage = FRONTAGE_BY_ROAD_CLASS.get(str(boundary["road_class"]), "other_frontage")
                candidates.append({
                    "id": f"{building_zone['id']}_edge_{polygon_index + 1:02d}_{segment_index + 1:02d}",
                    "kind": "edge",
                    "point": midpoint,
                    "frontage_type": frontage,
                    "road_id": boundary["road_id"],
                    "road_class": boundary["road_class"],
                    "segment": segment,
                })
                continue
            nearest_corner = min(corners, key=lambda corner: segment.distance(Point(corner["position"])))
            candidates.append({
                "id": f"{building_zone['id']}_chamfer_{polygon_index + 1:02d}_{segment_index + 1:02d}",
                "kind": "chamfer",
                "point": midpoint,
                "corner_id": nearest_corner["id"],
                "corner_type": nearest_corner["corner_type"],
                "frontage_type": "other_frontage",
                "segment": segment,
            })
    return candidates


def _apply_entrance_adjacency_priority(
    candidates: list[dict[str, Any]], street_covered_zones: list[dict[str, Any]], yard_zones: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Tag real building-boundary candidates adjacent to street cover or yards.

    A positive-length GEOS boundary intersection defines adjacency. Street-covered
    adjacency narrows one road-facing side to its covered segments. Yard adjacency
    creates one highest-priority candidate per yard, using its longest shared
    building boundary segment.
    """
    for candidate in candidates:
        segment = candidate["segment"]
        candidate["street_covered_adjacent"] = any(
            segment.intersection(zone["geometry"].boundary).length > EPSILON for zone in street_covered_zones
        )
        matches = [
            zone for zone in yard_zones
            if segment.intersection(zone["geometry"].boundary).length > EPSILON
        ]
        if matches:
            yard = max(matches, key=lambda zone: zone["geometry"].area)
            candidate["kind"] = "yard"
            candidate["yard_id"] = yard["id"]
            candidate["yard_area_sqm"] = yard["geometry"].area
            candidate["yard_corner_type"] = yard.get("yard_corner_type")
            candidate["frontage_type"] = "yard"

    assigned_yard_ids = {candidate.get("yard_id") for candidate in candidates if candidate.get("yard_id")}
    for yard in yard_zones:
        if yard["id"] in assigned_yard_ids:
            continue
        nearest = min(candidates, key=lambda candidate: candidate["segment"].distance(yard["geometry"]))
        fallback = dict(nearest)
        fallback["id"] = f"{nearest['id']}_yard_{yard['id']}"
        fallback["kind"] = "yard"
        fallback["yard_id"] = yard["id"]
        fallback["yard_area_sqm"] = yard["geometry"].area
        fallback["yard_corner_type"] = yard.get("yard_corner_type")
        fallback["frontage_type"] = "yard"
        candidates.append(fallback)

    def has_parallel_overlap(first: LineString, second: LineString) -> bool:
        dx, dy = first.coords[-1][0] - first.coords[0][0], first.coords[-1][1] - first.coords[0][1]
        length = math.hypot(dx, dy)
        if length <= EPSILON:
            raise AdjustmentError("entrance candidate segment must be non-zero length")
        unit = (dx / length, dy / length)
        first_start = Point(first.coords[0])
        second_values = [
            (point[0] - first_start.x) * unit[0] + (point[1] - first_start.y) * unit[1]
            for point in second.coords
        ]
        return max(0.0, min(length, max(second_values)) - max(0.0, min(second_values))) > EPSILON

    covered_candidates = [candidate for candidate in candidates if candidate.get("street_covered_adjacent")]
    filtered = [
        candidate for candidate in candidates
        if (
            not candidate.get("street_covered_adjacent")
            or candidate["segment"].length >= MIN_STREET_COVERED_ENTRANCE_SEGMENT_LENGTH_M
        )
        and not any(
            candidate.get("road_id")
            and candidate.get("road_id") == covered.get("road_id")
            and not candidate.get("street_covered_adjacent")
            and _lines_parallel(candidate["segment"], covered["segment"], ENTRANCE_PARALLEL_TOLERANCE_DEG)
            and candidate["segment"].distance(covered["segment"]) <= STREET_COVERED_SIDE_PAIR_DISTANCE_M
            and has_parallel_overlap(candidate["segment"], covered["segment"])
            for covered in covered_candidates
        )
    ]
    return filtered


def _individual_footprint_geometries(geometry: Polygon | MultiPolygon) -> list[Polygon]:
    """Return each positive-area exterior polygon as one individual building footprint.

    Input coordinates are local projected metres. A Polygon is one footprint;
    every Polygon inside a MultiPolygon is a separate footprint with its own
    entrance quota. Holes remain ignored later by `_ring_segments` because
    building entrances are generated from exterior boundary segments only.
    """
    polygons = [geometry] if isinstance(geometry, Polygon) else list(geometry.geoms)
    result = [polygon for polygon in polygons if polygon.area > EPSILON and polygon.is_valid]
    if not result:
        raise AdjustmentError("building geometry has no valid individual footprint polygons")
    return result


def _footprint_identifier(building_zone_id: str, footprint_index: int) -> str:
    """Return a stable display ID for one polygon part of a building zone."""
    return building_zone_id if footprint_index == 1 else f"{building_zone_id}.{footprint_index - 1:03d}"


def _pick_corner_candidate(candidates: list[dict[str, Any]], corner: dict[str, Any]) -> dict[str, Any] | None:
    matching = [candidate for candidate in candidates if candidate.get("kind") == "chamfer" and candidate.get("corner_id") == corner["id"]]
    pool = matching or candidates
    if not pool:
        return None
    return min(pool, key=lambda candidate: candidate["point"].distance(Point(corner["position"])))


def _farthest_pair(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(candidates) < 2:
        return candidates[:]
    return list(max(
        ((first, second) for index, first in enumerate(candidates) for second in candidates[index + 1:]),
        key=lambda pair: pair[0]["point"].distance(pair[1]["point"]),
    ))


def _select_residential_entrance_candidates(
    candidates: list[dict[str, Any]], corners: list[dict[str, Any]], random_seed: int, block_id: str
) -> list[dict[str, Any]]:
    """Apply the authored R priority table, returning no more than two unique candidates."""
    yard_candidates = [candidate for candidate in candidates if candidate.get("yard_id")]
    if yard_candidates:
        return sorted(yard_candidates, key=lambda candidate: (-candidate["yard_area_sqm"], candidate["id"]))[:2]
    special = [corner for corner in corners if corner["corner_type"] in {"transit_corner", "open_plaza_corner"}]
    primary = [candidate for candidate in candidates if candidate.get("frontage_type") == "primary_frontage"]
    secondary = [candidate for candidate in candidates if candidate.get("frontage_type") == "secondary_frontage"]
    rng = random.Random(f"{random_seed}:{block_id}:residential_entrance")

    def unique(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen, result = set(), []
        for item in items:
            if item is not None and item["id"] not in seen:
                result.append(item); seen.add(item["id"])
        return result[:2]

    if len(special) >= 3:
        diagonal_pairs = [
            (first, second) for index, first in enumerate(special) for second in special[index + 1:]
            if abs(int(first["corner_index"]) - int(second["corner_index"])) == 2
        ]
        selected_corners = max(diagonal_pairs, key=lambda pair: Point(pair[0]["position"]).distance(Point(pair[1]["position"]))) if diagonal_pairs else []
        return unique([_pick_corner_candidate(candidates, corner) for corner in selected_corners])
    if len(special) == 2:
        return unique([_pick_corner_candidate(candidates, corner) for corner in special])
    if len(special) == 1:
        corner_candidate = _pick_corner_candidate(candidates, special[0])
        if len(primary) >= 2:
            return unique([corner_candidate, max(primary, key=lambda candidate: candidate["point"].distance(Point(special[0]["position"])) )])
        if len(primary) == 1:
            return unique([corner_candidate, primary[0]])
        return unique([corner_candidate])

    # All corners are normal.
    if len(primary) >= 2:
        opposite_pairs = [
            (first, second) for index, first in enumerate(primary) for second in primary[index + 1:]
            if first.get("road_id") != second.get("road_id") and _lines_parallel(first["segment"], second["segment"], ENTRANCE_PARALLEL_TOLERANCE_DEG)
        ]
        return unique(list(max(opposite_pairs, key=lambda pair: pair[0]["point"].distance(pair[1]["point"]))) if opposite_pairs else _farthest_pair(primary))
    if len(primary) == 1 and len(secondary) >= 2:
        return unique([primary[0], max(secondary, key=lambda candidate: candidate["point"].distance(primary[0]["point"]))])
    if len(primary) == 1 and len(secondary) == 1:
        return unique([primary[0], secondary[0]])
    priority_single = primary[0] if len(primary) == 1 else (secondary[0] if len(secondary) == 1 else None)
    remaining = [candidate for candidate in candidates if candidate is not priority_single]
    if priority_single is not None:
        return unique([priority_single, rng.choice(remaining) if remaining else None])
    return unique(rng.sample(candidates, min(2, len(candidates))))


def _commercial_candidate_priority(candidate: dict[str, Any]) -> int:
    """Rank B entrance candidates: open > transit > primary > secondary > normal > other."""
    if candidate.get("kind") == "yard":
        if candidate.get("yard_corner_type") == "open_plaza_corner":
            return 6
        if candidate.get("yard_corner_type") == "transit_corner":
            return 5
        return 2
    if candidate.get("kind") == "chamfer":
        if candidate.get("corner_type") == "open_plaza_corner":
            return 6
        if candidate.get("corner_type") == "transit_corner":
            return 5
        return 2
    return FRONTAGE_RANK.get(candidate.get("frontage_type", "other_frontage"), 1)


def _commercial_candidate_sort_key(candidate: dict[str, Any]) -> tuple[float, float, str]:
    return (-float(_commercial_candidate_priority(candidate)), -float(candidate.get("yard_area_sqm", 0.0)), candidate["id"])


def _select_commercial_entrance_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Select B main, service, and secondary entrances for one individual footprint.

    One main entrance is selected from the highest priority candidate. One service
    entrance is selected from an `other_frontage` edge, the lowest requested
    priority. Every remaining candidate is a secondary entrance. A footprint
    without an other-frontage edge uses a documented lowest-priority fallback.
    """
    if len(candidates) < 3:
        raise AdjustmentError("commercial footprint requires at least three valid boundary entrance candidates")
    ranked = sorted(candidates, key=_commercial_candidate_sort_key)
    main = ranked[0]
    service_candidates = [
        candidate for candidate in candidates
        if candidate.get("kind") == "edge" and candidate.get("frontage_type") == "other_frontage" and candidate["id"] != main["id"]
    ]
    if not service_candidates:
        fallback_candidates = [candidate for candidate in candidates if candidate["id"] != main["id"]]
        if not fallback_candidates:
            raise AdjustmentError("commercial footprint has no remaining segment for its service entrance")
        service = sorted(fallback_candidates, key=lambda candidate: (_commercial_candidate_priority(candidate), candidate["id"]))[0]
        service["service_frontage_fallback"] = True
    else:
        service = sorted(service_candidates, key=lambda candidate: (_commercial_candidate_priority(candidate), candidate["id"]))[0]
        service["service_frontage_fallback"] = False
    selected = [(main, "main"), (service, "service")]
    selected_ids = {main["id"], service["id"]}
    for candidate in ranked:
        if candidate["id"] not in selected_ids:
            selected.append((candidate, "secondary"))
            selected_ids.add(candidate["id"])
    return selected


def _segment_faces_arcade(
    arcade: LineString,
    arcade_inward_normal: tuple[float, float],
    segment: LineString,
    building_geometry: Polygon | MultiPolygon,
) -> bool:
    """Return whether a parallel exterior facade truly faces the authored arcade.

    Inputs are local projected metre coordinates. The candidate must lie in the
    arcade's inward half-plane, be reachable from the arcade without crossing
    building area before the target boundary, and therefore be the first exterior
    building boundary facing that arcade. This rejects internal concave edges of
    C/II/I/L/O-style footprints even when they are parallel to the arcade.
    Holes and MultiPolygons are supported by the supplied GEOS geometry.
    """
    segment_midpoint = segment.interpolate(0.5, normalized=True)
    source_point = arcade.interpolate(arcade.project(segment_midpoint))
    dx, dy = segment_midpoint.x - source_point.x, segment_midpoint.y - source_point.y
    if dx * arcade_inward_normal[0] + dy * arcade_inward_normal[1] <= EPSILON:
        return False
    sight_line = LineString([source_point, segment_midpoint])
    if sight_line.length <= EPSILON:
        return False
    before_target = sight_line.interpolate(
        max(sight_line.length - EPSILON * 10.0, sight_line.length * 0.5),
        normalized=False,
    )
    path_before_target = LineString([source_point, before_target])
    return path_before_target.intersection(building_geometry).length <= EPSILON


def _segment_has_shared_boundary(segment: LineString, zones: list[dict[str, Any]]) -> bool:
    """Return whether a segment has positive-length boundary adjacency to any zone.

    Inputs are local projected metre coordinates. GEOS boundary intersections
    are the final adjacency predicate; bounding boxes are not used.
    """
    return any(segment.intersection(zone["geometry"].boundary).length > EPSILON for zone in zones)


def _is_non_corner_yard_zone(zone: dict[str, Any]) -> bool:
    """Return whether a yard is an internal/center-yard style zone, not a corner yard."""
    return zone.get("zone_type") == "yard" and not (
        str(zone.get("id", "")).startswith("yard_corner_")
        or zone.get("source_corner_id")
        or zone.get("source_corner_ids")
        or zone.get("corner_type")
    )


def _segment_is_valid_arcade_bar_edge(
    segment: LineString,
    street_zones: list[dict[str, Any]],
    non_corner_yard_zones: list[dict[str, Any]],
    podium_depth_m: float,
) -> bool:
    """Return whether a facade segment is a long outer podium-bar edge for arcade coverage.

    The segment must be longer than the active podium depth, share a boundary
    with the street zone, and not share a boundary with an internal/center yard.
    This rejects short depth/end edges and courtyard-facing inner edges.
    """
    if segment.length <= podium_depth_m + EPSILON:
        return False
    if not _segment_has_shared_boundary(segment, street_zones):
        return False
    return not _segment_has_shared_boundary(segment, non_corner_yard_zones)


def _build_insert_zone(
    zone_id: str,
    block_id: str,
    zone_type: str,
    geometry: Polygon | MultiPolygon,
    source_zone_id: str,
    source_input_ids: list[str],
    generated_rule: str,
    street_depth_m: float | None = None,
    podium_depth_m: float | None = None,
) -> dict[str, Any]:
    return {
        "id": zone_id,
        "block_id": block_id,
        "zone_type": zone_type,
        "source_zone_id": source_zone_id,
        "generated_from_input_ids": source_input_ids,
        "generated_rule": generated_rule,
        "street_depth_m": None if street_depth_m is None else round(street_depth_m, 6),
        "podium_depth_m": None if podium_depth_m is None else round(podium_depth_m, 6),
        "geometry": geometry,
    }


def _base_zone_record(zone: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": zone["id"],
        "block_id": zone["block_id"],
        "zone_type": zone["zone_type"],
        "source_zone_id": zone["id"],
        "generated_from_input_ids": [],
        "generated_rule": "upstream_block_zone_prototype",
        "street_depth_m": None,
        "podium_depth_m": None,
        "geometry": deserialise_geometry(zone["geometry"], f"zone {zone['id']}"),
    }


def _finalise_zone_records(zones: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Preserve every generated zone record without same-type merging.

    This adjustment stage must expose individual arcade-to-facade decisions for
    review. Final same-type merging is deliberately deferred to a later scene
    assembly stage.
    """
    finalised = []
    for zone in zones:
        geometry = _polygonal_geometry(zone["geometry"], f"final adjusted zone {zone['id']}")
        finalised.append({
            "id": zone["id"],
            "block_id": zone["block_id"],
            "zone_type": zone["zone_type"],
            "source_zone_ids": [zone["source_zone_id"]] if zone["source_zone_id"] else [],
            "generated_from_input_ids": zone["generated_from_input_ids"],
            "generated_rules": [zone["generated_rule"]],
            "street_depths_m": [] if zone["street_depth_m"] is None else [round(zone["street_depth_m"], 6)],
            "podium_depths_m": [] if zone["podium_depth_m"] is None else [round(zone["podium_depth_m"], 6)],
            "geometry": geometry,
            **({"target_building_segment": zone["target_building_segment"]} if "target_building_segment" in zone else {}),
            **({"source_arcade_inward_strip": zone["source_arcade_inward_strip"]} if "source_arcade_inward_strip" in zone else {}),
            **({"moved_arcade_strip": zone["moved_arcade_strip"]} if "moved_arcade_strip" in zone else {}),
            **({"connection_anchor_points": zone["connection_anchor_points"]} if "connection_anchor_points" in zone else {}),
        })
    return finalised


def _merge_named_hole_zone_records(zones: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Fold named `*_hole` building records into their parent building geometry.

    Accepted input is finalised valid Polygon/MultiPolygon zone records in local
    metre coordinates. Only `building` zones whose id ends with `_hole` are
    interpreted as void geometry. The hole geometry must be covered by the
    parent building geometry; the final parent geometry is computed with GEOS
    `difference`, not bbox logic. The standalone hole zone is removed and its id
    is recorded on the parent as `merged_hole_zone_ids`.
    """
    by_id = {zone["id"]: zone for zone in zones}
    consumed_hole_ids: set[str] = set()
    merged_count = 0
    for hole_zone in zones:
        hole_id = hole_zone["id"]
        if hole_zone.get("zone_type") != "building" or not hole_id.endswith("_hole"):
            continue
        parent_id = hole_id[: -len("_hole")]
        parent = by_id.get(parent_id)
        if parent is None:
            raise AdjustmentError(f"hole zone {hole_id} requires parent building zone {parent_id}")
        if parent.get("zone_type") != "building":
            raise AdjustmentError(f"hole zone {hole_id} parent {parent_id} must be a building zone")
        if parent.get("block_id") != hole_zone.get("block_id"):
            raise AdjustmentError(f"hole zone {hole_id} must be in the same block as parent {parent_id}")
        parent_geometry = _polygonal_geometry(parent["geometry"], f"parent building zone {parent_id}")
        hole_geometry = _polygonal_geometry(hole_zone["geometry"], f"hole building zone {hole_id}")
        intersection_area = parent_geometry.intersection(hole_geometry).area
        if abs(intersection_area - hole_geometry.area) > EPSILON:
            raise AdjustmentError(f"hole zone {hole_id} must be fully inside parent building zone {parent_id}")
        merged_geometry = _polygonal_geometry(parent_geometry.difference(hole_geometry), f"parent building zone {parent_id} with merged hole")
        parent["geometry"] = merged_geometry
        parent.setdefault("merged_hole_zone_ids", []).append(hole_id)
        parent["source_zone_ids"] = sorted(set(parent.get("source_zone_ids") or []) | set(hole_zone.get("source_zone_ids") or []))
        parent["generated_from_input_ids"] = sorted(
            set(parent.get("generated_from_input_ids") or []) | set(hole_zone.get("generated_from_input_ids") or [])
        )
        parent["generated_rules"] = list(dict.fromkeys((parent.get("generated_rules") or []) + ["named_hole_zone_merged_into_parent"]))
        parent["street_depths_m"] = sorted(set(parent.get("street_depths_m") or []) | set(hole_zone.get("street_depths_m") or []))
        parent["podium_depths_m"] = sorted(set(parent.get("podium_depths_m") or []) | set(hole_zone.get("podium_depths_m") or []))
        consumed_hole_ids.add(hole_id)
        merged_count += 1
    return [zone for zone in zones if zone["id"] not in consumed_hole_ids], merged_count


def _apply_street_side_inserts(
    block: dict[str, Any],
    base_zones: list[dict[str, Any]],
    insert_zones: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not insert_zones:
        return base_zones
    insert_union = unary_union([zone["geometry"] for zone in insert_zones])
    adjusted = []
    for zone in base_zones:
        clipped = _polygonal_or_none(zone["geometry"].difference(insert_union))
        if clipped is None:
            continue
        updated = dict(zone)
        updated["geometry"] = clipped
        adjusted.append(updated)
    adjusted.extend(insert_zones)
    return adjusted


def _arcade_building_coverage_zones(
    element: dict[str, Any],
    block: dict[str, Any],
    building_zones: list[dict[str, Any]],
    street_zones: list[dict[str, Any]],
    yard_zones: list[dict[str, Any]],
    podium_depth_m: float,
) -> list[dict[str, Any]]:
    """Move an arcade to visible, parallel building facades and cut 5 m coverage into them.

    Accepted geometry is an authored non-zero `LineString` arcade and valid
    `Polygon`/`MultiPolygon` building zones in local projected metre coordinates.
    The arcade must be parallel within `ARCADE_BUILDING_PARALLEL_TOLERANCE_DEG`.
    Only long exterior facade segments on the inward side of the source block
    edge, visible without a preceding building intersection, adjacent to street,
    and not adjacent to internal/center yards are retained. The full prebuilt
    source strip is translated to each target facade before clipping it to its
    source building; holes are not target facades, while multipolygon building
    zones are supported. Touching at a facade is allowed.
    """
    block_polygon = Polygon(block["polygon"])
    boundary = _nearest_boundary_metadata(block, element["geometry"])
    _, normal = _edge_frame(boundary, block_polygon)
    source_arcade_inward_strip = _one_sided_arcade_strip(element["geometry"], normal, ARCADE_WIDTH_M)
    non_corner_yard_zones = [zone for zone in yard_zones if _is_non_corner_yard_zone(zone)]
    coverage_zones = []
    for building_zone in building_zones:
        building_geometry = building_zone["geometry"]
        polygons = [building_geometry] if isinstance(building_geometry, Polygon) else list(building_geometry.geoms)
        for polygon_index, polygon in enumerate(polygons):
            for segment_index, facade_segment in enumerate(_ring_segments(polygon)):
                if not _lines_parallel(element["geometry"], facade_segment, ARCADE_BUILDING_PARALLEL_TOLERANCE_DEG):
                    continue
                if not _segment_faces_arcade(element["geometry"], normal, facade_segment, building_geometry):
                    continue
                if not _segment_is_valid_arcade_bar_edge(
                    facade_segment, street_zones, non_corner_yard_zones, podium_depth_m
                ):
                    continue
                source_midpoint = element["geometry"].interpolate(0.5, normalized=True)
                target_midpoint = facade_segment.interpolate(facade_segment.project(source_midpoint))
                offset_x, offset_y = target_midpoint.x - source_midpoint.x, target_midpoint.y - source_midpoint.y
                moved_strip = translate(source_arcade_inward_strip, xoff=offset_x, yoff=offset_y)
                clipped = _polygonal_or_none(moved_strip.intersection(building_geometry))
                if clipped is None:
                    continue
                coverage_zone = _build_insert_zone(
                    zone_id=f"street_covered_{element['id']}_{building_zone['id']}_{polygon_index + 1:02d}_{segment_index + 1:02d}",
                    block_id=block["id"],
                    zone_type="street_covered",
                    geometry=clipped,
                    source_zone_id=building_zone["source_zone_id"],
                    source_input_ids=[element["id"]],
                    generated_rule="arcade_parallel_facade_building_clip",
                )
                coverage_zone["target_building_segment"] = {
                    "polygon_index": polygon_index,
                    "segment_index": segment_index,
                    "geometry": {
                        "type": "Polyline2D",
                        "points": [[round(x, 6), round(y, 6)] for x, y in facade_segment.coords],
                    },
                }
                coverage_zone["source_arcade_inward_strip"] = serialise_geometry(source_arcade_inward_strip)
                coverage_zone["moved_arcade_strip"] = serialise_geometry(_polygonal_geometry(moved_strip, "translated arcade strip"))
                coverage_zones.append(coverage_zone)
    return coverage_zones


def _apply_arcade_building_coverage(
    base_zones: list[dict[str, Any]],
    coverage_zones: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Subtract arcade coverage only from source building zones, leaving other zones unchanged."""
    coverage_by_source: dict[str, list[Polygon | MultiPolygon]] = {}
    for zone in coverage_zones:
        coverage_by_source.setdefault(zone["source_zone_id"], []).append(zone["geometry"])
    adjusted = []
    for zone in base_zones:
        candidates = coverage_by_source.get(zone["id"])
        if not candidates:
            adjusted.append(zone)
            continue
        clipped = _polygonal_or_none(zone["geometry"].difference(unary_union(candidates)))
        if clipped is None:
            continue
        updated = dict(zone)
        updated["geometry"] = clipped
        updated["generated_rule"] = "upstream_block_zone_prototype_clipped_by_arcade"
        adjusted.append(updated)
    return adjusted


def _clip_arcade_coverage_by_public_passages(
    coverage_zones: list[dict[str, Any]],
    public_passage_zones: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Give public-passage geometry priority over street-covered building area.

    Arcade coverage only clips its source building. If a generated public
    passage overlaps that coverage, GEOS difference removes the overlap from
    `street_covered` before the same remaining geometry is removed from the
    building. Other zone types do not clip arcade coverage in this stage.
    """
    if not public_passage_zones:
        return coverage_zones
    public_passage_union = unary_union([zone["geometry"] for zone in public_passage_zones])
    clipped_zones = []
    for zone in coverage_zones:
        clipped = _polygonal_or_none(zone["geometry"].difference(public_passage_union))
        if clipped is None:
            continue
        updated = dict(zone)
        updated["geometry"] = clipped
        updated["generated_rule"] = "arcade_parallel_facade_building_clip_public_passage_priority"
        clipped_zones.append(updated)
    return clipped_zones


def _public_passage_insert_zone(
    element: dict[str, Any],
    block: dict[str, Any],
    street_zone: dict[str, Any],
    controls: list[dict[str, Any]],
    buildable_zone: dict[str, Any],
    clip_target: Polygon | MultiPolygon,
) -> dict[str, Any] | None:
    block_polygon = Polygon(block["polygon"])
    boundary = _nearest_boundary_metadata(block, element["geometry"])
    tangent, normal = _edge_frame(boundary, block_polygon)
    control = _match_control(block, controls)
    podium_depth_m = _podium_depth_for_control(control)
    street_depth_m = _street_depth_for_boundary(boundary, buildable_zone)
    boundary_point = _project_point_to_boundary(element["geometry"], boundary)
    candidate = _access_rectangle(boundary_point, tangent, normal, podium_depth_m, street_depth_m)
    clipped = _polygonal_or_none(candidate.intersection(clip_target))
    if clipped is None:
        return None
    return _build_insert_zone(
        zone_id=f"public_access_block_entrance_{element['id']}",
        block_id=block["id"],
        zone_type="block_entrance",
        geometry=clipped,
        source_zone_id=street_zone["source_zone_id"],
        source_input_ids=[element["id"]],
        generated_rule="public_passage_access_street_block_entrance",
        street_depth_m=street_depth_m,
        podium_depth_m=podium_depth_m,
    )


def _public_passage_connection_zone(
    pair_group: str,
    pair_elements: list[dict[str, Any]],
    block: dict[str, Any],
    street_zone: dict[str, Any],
    controls: list[dict[str, Any]],
    buildable_zone: dict[str, Any],
    clip_target: Polygon | MultiPolygon,
) -> dict[str, Any]:
    if len(pair_elements) != 2:
        raise AdjustmentError(f"public_passage_access pair_group {pair_group} must contain exactly two points; found {len(pair_elements)}")
    block_polygon = Polygon(block["polygon"])
    control = _match_control(block, controls)
    podium_depth_m = _podium_depth_for_control(control)
    entrance_inner_points = []
    for element in pair_elements:
        boundary = _nearest_boundary_metadata(block, element["geometry"])
        _, normal = _edge_frame(boundary, block_polygon)
        boundary_point = _project_point_to_boundary(element["geometry"], boundary)
        street_depth_m = _street_depth_for_boundary(boundary, buildable_zone)
        entrance_inner_points.append(Point(
            boundary_point.x + normal[0] * street_depth_m,
            boundary_point.y + normal[1] * street_depth_m,
        ))
    candidate = _connection_rectangle(entrance_inner_points[0], entrance_inner_points[1], podium_depth_m)
    clipped = _polygonal_or_none(candidate.intersection(clip_target))
    if clipped is None:
        raise AdjustmentError(f"public_passage pair_group {pair_group} produced no positive-area geometry after clipping")
    zone = _build_insert_zone(
        zone_id=f"public_passage_{pair_group}",
        block_id=block["id"],
        zone_type="public_passage",
        geometry=clipped,
        source_zone_id=street_zone["source_zone_id"],
        source_input_ids=sorted(element["id"] for element in pair_elements),
        generated_rule="pairwise_public_passage_access_connection",
        podium_depth_m=podium_depth_m,
    )
    zone["connection_anchor_points"] = [
        [round(point.x, 6), round(point.y, 6)] for point in entrance_inner_points
    ]
    return zone


def _generate_building_entrances(
    adjusted_zones: list[dict[str, Any]],
    generated_blocks: list[dict[str, Any]],
    controls: list[dict[str, Any]],
    corner_types: list[dict[str, Any]],
    source_block_zones: list[dict[str, Any]],
    scene_seed: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate auditable point entrances for R and B buildings after all shape adjustments."""
    block_lookup = {block["id"]: block for block in generated_blocks}
    candidate_records, entrances = [], []
    entrance_index = 1
    street_covered_zones = [
        {**zone, "geometry": deserialise_geometry(zone["geometry"], zone["id"])}
        for zone in adjusted_zones if zone["zone_type"] == "street_covered"
    ]
    source_zone_by_id = {zone["id"]: zone for zone in source_block_zones}
    yard_zones = []
    for zone in adjusted_zones:
        if zone["zone_type"] != "yard":
            continue
        source_yards = [source_zone_by_id[source_id] for source_id in zone["source_zone_ids"] if source_id in source_zone_by_id]
        source_corner_types = [item.get("corner_type") for item in source_yards if item.get("corner_type")]
        yard_corner_type = "open_plaza_corner" if "open_plaza_corner" in source_corner_types else "transit_corner" if "transit_corner" in source_corner_types else "normal_corner" if "normal_corner" in source_corner_types else None
        yard_zones.append({
            **zone,
            "geometry": deserialise_geometry(zone["geometry"], zone["id"]),
            "yard_corner_type": yard_corner_type,
        })
    for building_zone in adjusted_zones:
        if building_zone["zone_type"] != "building":
            continue
        block = block_lookup[building_zone["block_id"]]
        control = _match_control(block, controls)
        land_use = control.get("land_use")
        if land_use not in {"R", "B"}:
            continue
        block_corners = [corner for corner in corner_types if corner["block_id"] == block["id"]]
        if len(block_corners) != 4:
            raise AdjustmentError(f"residential block {block['id']} must have exactly four classified corners")
        building_geometry = deserialise_geometry(building_zone["geometry"], building_zone["id"])
        footprint_geometries = _individual_footprint_geometries(building_geometry)
        footprint_candidate_sets: list[tuple[int, str, list[dict[str, Any]]]] = []
        for footprint_index, footprint_geometry in enumerate(footprint_geometries, start=1):
            footprint_id = _footprint_identifier(building_zone["id"], footprint_index)
            working_zone = {**building_zone, "id": footprint_id, "geometry": footprint_geometry}
            candidates = _residential_entrance_candidates(working_zone, block, block_corners)
            for candidate in candidates:
                candidate["footprint_index"] = footprint_index
                candidate["footprint_id"] = footprint_id
            footprint_candidate_sets.append((footprint_index, footprint_id, candidates))

        all_candidates = [candidate for _, _, candidates in footprint_candidate_sets for candidate in candidates]
        all_candidates = _apply_entrance_adjacency_priority(
            all_candidates,
            [zone for zone in street_covered_zones if zone["block_id"] == block["id"]],
            [zone for zone in yard_zones if zone["block_id"] == block["id"]],
        )
        candidates_by_footprint: dict[int, list[dict[str, Any]]] = {}
        for candidate in all_candidates:
            candidates_by_footprint.setdefault(int(candidate["footprint_index"]), []).append(candidate)

        for footprint_index, footprint_id, _ in footprint_candidate_sets:
            candidates = candidates_by_footprint.get(footprint_index, [])
            if not candidates:
                raise AdjustmentError(f"building footprint {footprint_id} has no valid entrance candidates")
            selected_with_roles = (
                [(candidate, "residential") for candidate in _select_residential_entrance_candidates(candidates, block_corners, scene_seed, block["id"])]
                if land_use == "R"
                else _select_commercial_entrance_candidates(candidates)
            )
            selected_ids = {candidate["id"] for candidate, _ in selected_with_roles}
            for candidate in candidates:
                candidate_records.append({
                    "id": f"candidate_{candidate['id']}",
                    "block_id": block["id"],
                    "building_zone_id": building_zone["id"],
                    "footprint_id": footprint_id,
                    "land_use": land_use,
                    "footprint_index": footprint_index,
                    "candidate_kind": candidate["kind"],
                    "frontage_type": candidate["frontage_type"],
                    "corner_id": candidate.get("corner_id"),
                    "corner_type": candidate.get("corner_type"),
                    "road_id": candidate.get("road_id"),
                    "road_class": candidate.get("road_class"),
                    "street_covered_adjacent": candidate.get("street_covered_adjacent", False),
                    "yard_id": candidate.get("yard_id"),
                    "yard_area_sqm": None if candidate.get("yard_area_sqm") is None else round(candidate["yard_area_sqm"], 6),
                    "yard_corner_type": candidate.get("yard_corner_type"),
                    "service_frontage_fallback": candidate.get("service_frontage_fallback", False),
                    "selected": candidate["id"] in selected_ids,
                    "geometry": {"type": "Point2D", "coordinates": [round(candidate["point"].x, 6), round(candidate["point"].y, 6)]},
                    "source_building_segment": {"type": "Polyline2D", "points": [[round(x, 6), round(y, 6)] for x, y in candidate["segment"].coords]},
                })
            for candidate, entry_role in selected_with_roles:
                entrances.append({
                    "id": f"building_entrance_{entrance_index:04d}",
                    "block_id": block["id"],
                    "building_zone_id": building_zone["id"],
                    "footprint_id": footprint_id,
                    "land_use": land_use,
                    "footprint_index": footprint_index,
                    "footprint_prototype_mode": control.get("footprint_prototype_mode", "O_shape"),
                    "entrance_type": "residential_building_entrance" if land_use == "R" else "commercial_building_entrance",
                    "entry_role": entry_role,
                    "candidate_kind": candidate["kind"],
                    "frontage_type": candidate["frontage_type"],
                    "corner_id": candidate.get("corner_id"),
                    "corner_type": candidate.get("corner_type"),
                    "road_id": candidate.get("road_id"),
                    "source_public_passage_id": candidate.get("source_public_passage_id"),
                    "yard_id": candidate.get("yard_id"),
                    "yard_area_sqm": None if candidate.get("yard_area_sqm") is None else round(candidate["yard_area_sqm"], 6),
                    "yard_corner_type": candidate.get("yard_corner_type"),
                    "service_frontage_fallback": candidate.get("service_frontage_fallback", False),
                    "geometry": {"type": "Point2D", "coordinates": [round(candidate["point"].x, 6), round(candidate["point"].y, 6)]},
                    "source_candidate_id": candidate["id"],
                })
                entrance_index += 1
    return candidate_records, entrances


def _generate_footprints(mass_prototypes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Expose upstream FirstFloorPrototypes as explicit downstream footprints.

    Source geometry is `generated.block_zone_prototypes.mass_prototypes[]
    .first_floor_components[]`. This is intentionally the prototype footprint
    before block-zone adjustment clipping, not the final adjusted `building`
    zone geometry.
    """
    footprints = []
    for prototype in mass_prototypes:
        components = prototype.get("first_floor_components") or []
        for component_index, component in enumerate(components, start=1):
            geometry = deserialise_geometry(component["geometry"], f"{prototype['id']} component {component_index}")
            footprints.append({
                "id": f"{prototype['id']}_first_floor_component_{component_index:02d}",
                "block_id": prototype["block_id"],
                "prototype_id": prototype["id"],
                "buildable_zone_id": prototype.get("buildable_zone_id"),
                "parcel_control_id": prototype.get("parcel_control_id"),
                "land_use": prototype.get("land_use"),
                "base_building_type": prototype.get("base_building_type"),
                "footprint_prototype_mode": prototype.get("footprint_prototype_mode"),
                "component_index": component_index,
                "component_type": component.get("component_type"),
                "podium_depth_m": component.get("podium_depth_m"),
                "anchor_edge_index": component.get("anchor_edge_index"),
                "anchor_rule": component.get("anchor_rule"),
                "selected_edge_indices": component.get("selected_edge_indices"),
                "edge_lengths_m": component.get("edge_lengths_m"),
                "footprint_source": component.get("footprint_source"),
                "geometry": serialise_geometry(geometry),
            })
    return footprints


def _copy_or_generate_footprints(prototype_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Copy canonical block_zone_generator footprints, preserving hole geometry.

    New `block_zone_generator.py` output owns `generated.block_zone_prototypes
    .footprints[]`. Older fixtures are still supported by reconstructing from
    `mass_prototypes[]`, but current generation should use the copied upstream
    records.
    """
    upstream_footprints = prototype_data.get("footprints") or []
    if upstream_footprints:
        copied = []
        for index, footprint in enumerate(upstream_footprints):
            deserialise_geometry(footprint["geometry"], f"upstream footprint {footprint.get('id', index)}")
            copied.append(copy.deepcopy(footprint))
        return copied
    return _generate_footprints(prototype_data.get("mass_prototypes") or [])


def build_result(scene: dict[str, Any], selected_zone_types: list[str]) -> dict[str, Any]:
    prototype_data = ((scene.get("generated") or {}).get("block_zone_prototypes") or {})
    block_zones = prototype_data.get("block_zones") or []
    if not block_zones:
        raise AdjustmentError("generated.block_zone_prototypes.block_zones is required")
    generated_blocks = (((scene.get("generated") or {}).get("block_zones") or {}).get("blocks") or [])
    if not generated_blocks:
        raise AdjustmentError("generated.block_zones.blocks is required")
    buildable_zones = prototype_data.get("buildable_zones") or []
    if not buildable_zones:
        raise AdjustmentError("generated.block_zone_prototypes.buildable_zones is required")
    controls = (((scene.get("inputs") or {}).get("planning_controls") or {}).get("parcel_controls") or [])
    if not controls:
        raise AdjustmentError("inputs.planning_controls.parcel_controls is required")
    unsupported = sorted(set(selected_zone_types) - SUPPORTED_ZONE_TYPES)
    if unsupported:
        raise AdjustmentError(f"unsupported zone_types: {', '.join(unsupported)}")

    elements = _parse_urban_design_elements(scene)
    block_lookup = {block["id"]: block for block in generated_blocks}
    selected_set = set(selected_zone_types)

    base_by_block: dict[str, list[dict[str, Any]]] = {}
    for zone in block_zones:
        if zone.get("zone_type") not in selected_set:
            continue
        base_by_block.setdefault(zone["block_id"], []).append(_base_zone_record(zone))

    final_zone_records = []
    created_zone_count = 0
    for block_id, base_records in base_by_block.items():
        block = block_lookup[block_id]
        control = _match_control(block, controls)
        is_residential_block = control.get("land_use") == "R"
        street_candidates = [zone for zone in base_records if zone["zone_type"] == "street"]
        if len(street_candidates) != 1:
            raise AdjustmentError(f"block {block_id} must have exactly one street zone for adjustment; found {len(street_candidates)}")
        street_zone = street_candidates[0]
        buildable_zone = _buildable_zone_for_block(block_id, buildable_zones)
        clip_target = _polygonal_geometry(unary_union([zone["geometry"] for zone in base_records]), f"block {block_id} selected-zone union")
        clipping_insert_zones: list[dict[str, Any]] = []
        arcade_coverage_zones: list[dict[str, Any]] = []
        public_passage_elements_for_block = []
        public_passage_zones: list[dict[str, Any]] = []
        for element in elements:
            matched_block = _find_block_for_geometry(element["geometry"], generated_blocks)
            if matched_block["id"] != block_id:
                continue
            if element["type"] == "arcade":
                building_zones = [zone for zone in base_records if zone["zone_type"] == "building"]
                yard_zones_for_block = [zone for zone in base_records if zone["zone_type"] == "yard"]
                arcade_coverage_zones.extend(_arcade_building_coverage_zones(
                    element,
                    block,
                    building_zones,
                    [street_zone],
                    yard_zones_for_block,
                    _podium_depth_for_control(control),
                ))
            else:
                if is_residential_block:
                    continue
                public_passage_elements_for_block.append(element)
                insert_zone = _public_passage_insert_zone(element, block, street_zone, controls, buildable_zone, clip_target)
                if insert_zone is not None:
                    clipping_insert_zones.append(insert_zone)
        pairs_by_group: dict[str, list[dict[str, Any]]] = {}
        for element in public_passage_elements_for_block:
            pair_group = element["attributes"].get("pair_group")
            if not pair_group:
                raise AdjustmentError(f"public_passage_access {element['id']} must define attributes.pair_group")
            pairs_by_group.setdefault(str(pair_group), []).append(element)
        for pair_group, pair_elements in pairs_by_group.items():
            public_passage_zone = _public_passage_connection_zone(
                pair_group, pair_elements, block, street_zone, controls, buildable_zone, clip_target
            )
            clipping_insert_zones.append(public_passage_zone)
            public_passage_zones.append(public_passage_zone)
        arcade_coverage_zones = _clip_arcade_coverage_by_public_passages(
            arcade_coverage_zones, public_passage_zones
        )
        created_zone_count += len(clipping_insert_zones) + len(arcade_coverage_zones)
        passage_adjusted_zones = _apply_street_side_inserts(block, base_records, clipping_insert_zones)
        final_zone_records.extend(_apply_arcade_building_coverage(passage_adjusted_zones, arcade_coverage_zones))
        final_zone_records.extend(arcade_coverage_zones)

    finalised_records = _finalise_zone_records(final_zone_records)
    finalised_records, merged_named_hole_zone_count = _merge_named_hole_zone_records(finalised_records)
    adjusted_zones = []
    zone_geometry_records = []
    for zone in finalised_records:
        geometry = _polygonal_geometry(zone["geometry"], f"adjusted zone {zone['id']}")
        zone_payload = {
            "id": zone["id"],
            "block_id": zone["block_id"],
            "zone_type": zone["zone_type"],
            "source_zone_ids": zone["source_zone_ids"],
            "generated_from_input_ids": zone["generated_from_input_ids"],
            "generated_rules": zone["generated_rules"],
            "street_depths_m": zone["street_depths_m"],
            "podium_depths_m": zone["podium_depths_m"],
            "adjustment_status": "geometry_adjusted",
            "selected_by_zone_type": zone["zone_type"] in selected_set,
            "geometry": serialise_geometry(geometry),
        }
        if "target_building_segment" in zone:
            zone_payload["target_building_segment"] = zone["target_building_segment"]
        if "source_arcade_inward_strip" in zone:
            zone_payload["source_arcade_inward_strip"] = zone["source_arcade_inward_strip"]
        if "moved_arcade_strip" in zone:
            zone_payload["moved_arcade_strip"] = zone["moved_arcade_strip"]
        if "connection_anchor_points" in zone:
            zone_payload["connection_anchor_points"] = zone["connection_anchor_points"]
        if "merged_hole_zone_ids" in zone:
            zone_payload["merged_hole_zone_ids"] = sorted(zone["merged_hole_zone_ids"])
        zone_geometry_records.append({
            "id": zone_payload["id"],
            "block_id": zone_payload["block_id"],
            "zone_type": zone_payload["zone_type"],
            "geometry": geometry,
        })
        adjusted_zones.append(zone_payload)

    for zone_payload, zone_geometry in zip(adjusted_zones, zone_geometry_records):
        zone_payload["boundary_segments"] = _extract_boundary_segments(
            zone_payload, zone_geometry["geometry"], elements, zone_geometry_records
        )
        zone_payload["matched_global_input_ids"] = sorted({item for segment in zone_payload["boundary_segments"] for item in segment["global_input_match_ids"]})

    scene_seed = (scene.get("scene_info") or {}).get("random_seed", 0)
    if not isinstance(scene_seed, int):
        raise AdjustmentError("scene_info.random_seed must be an integer for residential entrance selection")
    corner_types = prototype_data.get("corner_types") or []
    building_entrance_candidates, building_entrances = _generate_building_entrances(
        adjusted_zones, generated_blocks, controls, corner_types, block_zones, scene_seed
    )
    _apply_building_entrance_segments(adjusted_zones, building_entrances)
    _assign_boundary_types(adjusted_zones, generated_blocks)
    _ensure_unique_boundary_segment_ids(adjusted_zones)
    colonnade_columns = _generate_colonnade_columns(adjusted_zones)
    footprints = _copy_or_generate_footprints(prototype_data)

    result = dict(scene)
    generated = dict(result.get("generated") or {})
    generated["block_zone_adjustments"] = {
        "selected_zone_types": selected_zone_types,
        "adjusted_zones": adjusted_zones,
        "footprints": footprints,
        "building_entrance_candidates": building_entrance_candidates,
        "building_entrances": building_entrances,
        "colonnade_columns": colonnade_columns,
    }
    result["generated"] = generated
    validation = dict(result.get("validation") or {})
    validation["block_zone_adjustment"] = {
        "status": "valid",
        "selected_zone_type_count": len(selected_zone_types),
        "selected_zone_count": len(adjusted_zones),
        "boundary_segment_count": sum(len(zone["boundary_segments"]) for zone in adjusted_zones),
        "boundary_type_counts": {
            boundary_type: sum(
                1
                for zone in adjusted_zones
                for segment in zone["boundary_segments"]
                if segment.get("boundary_type") == boundary_type
            )
            for boundary_type in sorted(BOUNDARY_TYPE_VALUES)
        },
        "missing_boundary_type_count": sum(
            1
            for zone in adjusted_zones
            for segment in zone["boundary_segments"]
            if not segment.get("boundary_type")
        ),
        "other_type_boundary_segment_count": sum(
            1
            for zone in adjusted_zones
            for segment in zone["boundary_segments"]
            if segment.get("boundary_type") == "other_type"
        ),
        "urban_design_element_count": len(elements),
        "supported_urban_design_element_types": sorted(SUPPORTED_URBAN_DESIGN_ELEMENT_TYPES),
        "created_insert_zone_count": created_zone_count,
        "street_covered_zone_count": sum(1 for zone in adjusted_zones if zone["zone_type"] == "street_covered"),
        "street_covered_clips_building": True,
        "same_type_merge_deferred": True,
        "merged_named_hole_zone_count": merged_named_hole_zone_count,
        "public_passage_zone_count": sum(1 for zone in adjusted_zones if zone["zone_type"] == "public_passage"),
        "residential_blocks_ignoring_public_passage_access_count": sum(
            1 for block in generated_blocks if _match_control(block, controls).get("land_use") == "R"
        ),
        "residential_building_entrance_candidate_count": sum(1 for item in building_entrance_candidates if item["land_use"] == "R"),
        "residential_building_entrance_count": sum(1 for item in building_entrances if item["land_use"] == "R"),
        "commercial_building_entrance_candidate_count": sum(1 for item in building_entrance_candidates if item["land_use"] == "B"),
        "commercial_building_entrance_count": sum(1 for item in building_entrances if item["land_use"] == "B"),
        "colonnade_column_count": len(colonnade_columns),
        "footprint_count": len(footprints),
    }
    result["validation"] = validation
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Adjust block zones using arcade and public-passage inputs")
    parser.add_argument("--input", default="../0_json/urban_scene_block_zone_prototypes.json")
    parser.add_argument("--output", default="../0_json/urban_scene_block_zone_adjustments.json")
    parser.add_argument(
        "--zone-types",
        nargs="+",
        default=sorted(SUPPORTED_ZONE_TYPES),
        help="upstream zone types to adjust and overlay",
    )
    args = parser.parse_args()
    with Path(args.input).open(encoding="utf-8") as handle:
        result = build_result(json.load(handle), args.zone_types)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    report = result["validation"]["block_zone_adjustment"]
    print(
        f"[Done] adjusted_zones={report['selected_zone_count']} "
        f"boundary_segments={report['boundary_segment_count']} "
        f"created_insert_zones={report['created_insert_zone_count']}"
    )


if __name__ == "__main__":
    main()
