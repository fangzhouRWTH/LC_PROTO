"""Generate walkability attributes and pedestrian points from adjusted block zones.

This module consumes ``generated.block_zone_adjustments``. It appends
``walkable_priority`` and ``walkable`` to each boundary segment, then generates
pedestrian point seeds on walkable boundary segments. Colonnade column center
points from ``street_covered`` are treated as arcade columns: if they lie within
1 m of a segment, the segment is split by their projections and midpoint points
are generated for every sub-segment longer than 3 m.

Only robust Shapely line predicates/projections are used for final geometric
decisions. Unsupported boundary types fail clearly.
"""

from __future__ import annotations

import argparse
import copy
import json
from collections import Counter
from pathlib import Path
from typing import Any

from shapely.geometry import LineString, Point


EPSILON = 1e-6
ARCADE_COLUMN_MATCH_DISTANCE_M = 1.0
ARCADE_COLUMN_MIN_SUBSEGMENT_LENGTH_M = 3.0
SHORT_SEGMENT_LENGTH_M = 50.0
LONG_SEGMENT_LENGTH_M = 150.0
AXIS_ALIGNED_ANGLE_TOLERANCE_DEG = 2.0

PRIORITY_BY_BOUNDARY_TYPE = {
    "block_entrance": 0,
    "building_entrance_main": 0,
    "street_boundary_primary": 2,
    "yard_boundary": 4,
    "block_boundary_secondary": 4,
    "block_boundary_primary": 6,
    "street_boundary_secondary": 6,
    "building_other_type": 8,
    "block_other_type": 8,
    "block_boundary_other": 8,
    "other_type": 8,
    "building_wall": 15,
}
NON_WALKABLE_BOUNDARY_TYPES = {"building_wall"}
EXCLUDED_ZONE_TYPES = {"building"}
BLOCK_BOUNDARY_TYPES = {"block_boundary_primary", "block_boundary_secondary", "block_boundary_other", "other_type"}


class WalkableGenerationError(ValueError):
    pass


def _round_point(point: tuple[float, float] | list[float]) -> list[float]:
    return [round(float(point[0]), 6), round(float(point[1]), 6)]


def _segment_line(segment: dict[str, Any]) -> LineString:
    geometry = segment.get("geometry") or {}
    points = geometry.get("points") or []
    if geometry.get("type") != "Polyline2D" or len(points) != 2:
        raise WalkableGenerationError(f"boundary segment {segment.get('id')} must contain 2-point Polyline2D geometry")
    line = LineString(points)
    if line.length <= EPSILON:
        raise WalkableGenerationError(f"boundary segment {segment.get('id')} has zero length")
    return line


def _column_points(adjustment: dict[str, Any]) -> list[dict[str, Any]]:
    result = []
    for index, column in enumerate(adjustment.get("colonnade_columns") or [], start=1):
        point = (column.get("center_point") or {}).get("coordinates")
        if not point or len(point) < 2:
            raise WalkableGenerationError(f"colonnade_columns[{index}] requires center_point.coordinates")
        result.append(
            {
                "id": column.get("id") or f"colonnade_column_{index:04d}",
                "point": Point(float(point[0]), float(point[1])),
                "coordinates": _round_point(point),
                "source_zone_id": column.get("source_street_covered_zone_id"),
            }
        )
    return result


def _append_segment_walkability(adjusted_zones: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], Counter[str]]:
    boundary_types = Counter()
    unsupported = set()
    for zone in adjusted_zones:
        for segment in zone.get("boundary_segments") or []:
            boundary_type = segment.get("boundary_type")
            boundary_types[boundary_type] += 1
            if boundary_type not in PRIORITY_BY_BOUNDARY_TYPE:
                unsupported.add(str(boundary_type))
    if unsupported:
        raise WalkableGenerationError(f"unsupported boundary_type values: {sorted(unsupported)}")

    for zone in adjusted_zones:
        for segment in zone.get("boundary_segments") or []:
            boundary_type = segment["boundary_type"]
            segment["walkable_priority"] = PRIORITY_BY_BOUNDARY_TYPE[boundary_type]
            segment["walkable"] = boundary_type not in NON_WALKABLE_BOUNDARY_TYPES
            segment["walkability_rule"] = (
                "building_wall_not_walkable"
                if not segment["walkable"]
                else "boundary_type_priority_walkable"
            )
            segment["is_corner_segment"] = _is_corner_segment(segment)
            if segment["is_corner_segment"]:
                segment["pedestrian_point_skip_reason"] = "corner_block_boundary_segment"
    return adjusted_zones, boundary_types


def _is_corner_segment(segment: dict[str, Any]) -> bool:
    """Identify pedestrian-skip corner segments.

    A corner segment is defined here as a segment on the outer block boundary
    whose orientation is not axis-aligned. "On block boundary" is represented by
    the assigned boundary type: block_boundary_primary, block_boundary_secondary,
    block_boundary_other, or other_type. Axis-aligned means within +/- 2 degrees
    of 0, 90, 180, or 270 degrees.
    """
    if segment.get("boundary_type") not in BLOCK_BOUNDARY_TYPES:
        return False
    angle = float(segment.get("orientation_deg") or 0.0) % 360.0
    distance_to_axis = min(abs(angle - axis) for axis in (0.0, 90.0, 180.0, 270.0, 360.0))
    return distance_to_axis > AXIS_ALIGNED_ANGLE_TOLERANCE_DEG


def _ratios_from_arcade_columns(line: LineString, columns: list[dict[str, Any]]) -> list[tuple[float, dict[str, Any]]]:
    result = []
    for column in columns:
        distance = line.distance(column["point"])
        if distance > ARCADE_COLUMN_MATCH_DISTANCE_M:
            continue
        projected_distance = line.project(column["point"])
        ratio = min(max(projected_distance / line.length, 0.0), 1.0)
        result.append((round(ratio, 6), column))
    result.sort(key=lambda item: item[0])
    return result


def _unique_ratios(values: list[float]) -> list[float]:
    result: list[float] = []
    for value in sorted(values):
        if not result or abs(value - result[-1]) > EPSILON:
            result.append(value)
    return result


def _point_record(
    point_index: int,
    segment: dict[str, Any],
    line: LineString,
    ratio: float,
    source: str,
    arcade_column_ids: list[str] | None = None,
    subsegment_length_m: float | None = None,
) -> dict[str, Any]:
    point = line.interpolate(ratio, normalized=True)
    return {
        "id": f"pedestrian_point_{point_index:04d}",
        "geometry": {"type": "Point2D", "coordinates": _round_point([point.x, point.y])},
        "source_boundary_segment_id": segment["id"],
        "source_zone_id": segment.get("zone_id"),
        "block_id": segment.get("block_id"),
        "zone_type": segment.get("zone_type"),
        "boundary_type": segment.get("boundary_type"),
        "walkable_priority": segment.get("walkable_priority"),
        "source": source,
        "ratio_on_segment": round(ratio, 6),
        "segment_length_m": round(line.length, 6),
        "subsegment_length_m": None if subsegment_length_m is None else round(subsegment_length_m, 6),
        "arcade_column_ids": arcade_column_ids or [],
    }


def _pedestrian_points_for_segment(
    start_index: int,
    segment: dict[str, Any],
    columns: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not segment.get("walkable", False) or segment.get("is_corner_segment", False):
        return []
    line = _segment_line(segment)
    matched_columns = _ratios_from_arcade_columns(line, columns)
    points = []
    point_index = start_index

    if matched_columns:
        ratio_to_columns: dict[float, list[dict[str, Any]]] = {}
        for ratio, column in matched_columns:
            ratio_to_columns.setdefault(ratio, []).append(column)
        ratios = _unique_ratios([0.0, 1.0, *ratio_to_columns])
        for start_ratio, end_ratio in zip(ratios, ratios[1:]):
            subsegment_length = line.length * (end_ratio - start_ratio)
            if subsegment_length <= ARCADE_COLUMN_MIN_SUBSEGMENT_LENGTH_M:
                continue
            midpoint_ratio = (start_ratio + end_ratio) * 0.5
            nearby_column_ids = [
                column["id"]
                for ratio, columns_at_ratio in ratio_to_columns.items()
                if start_ratio - EPSILON <= ratio <= end_ratio + EPSILON
                for column in columns_at_ratio
            ]
            points.append(
                _point_record(
                    point_index,
                    segment,
                    line,
                    midpoint_ratio,
                    "arcade_column_split",
                    sorted(set(nearby_column_ids)),
                    subsegment_length,
                )
            )
            point_index += 1
        if points:
            return points

    if line.length < SHORT_SEGMENT_LENGTH_M:
        ratios = [0.5]
    elif line.length < LONG_SEGMENT_LENGTH_M:
        ratios = [1.0 / 3.0, 2.0 / 3.0]
    else:
        ratios = [0.25, 0.5, 0.75]
    for ratio in ratios:
        points.append(_point_record(point_index, segment, line, ratio, "length_based"))
        point_index += 1
    return points


def _generate_pedestrian_points(adjusted_zones: list[dict[str, Any]], columns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    points = []
    point_index = 1
    for zone in adjusted_zones:
        for segment in zone.get("boundary_segments") or []:
            segment_points = _pedestrian_points_for_segment(point_index, segment, columns)
            points.extend(segment_points)
            point_index += len(segment_points)
    return points


def generate_walkable(scene: dict[str, Any]) -> dict[str, Any]:
    adjustment = ((scene.get("generated") or {}).get("block_zone_adjustments") or {})
    source_zones = adjustment.get("adjusted_zones") or []
    adjusted_zones = [
        copy.deepcopy(zone)
        for zone in source_zones
        if zone.get("zone_type") not in EXCLUDED_ZONE_TYPES
    ]
    if not adjusted_zones:
        raise WalkableGenerationError("generated.block_zone_adjustments.adjusted_zones must contain at least one outer-space zone")

    adjusted_zones, boundary_type_counts = _append_segment_walkability(adjusted_zones)
    columns = _column_points(adjustment)
    pedestrian_points = _generate_pedestrian_points(adjusted_zones, columns)
    segment_count = sum(len(zone.get("boundary_segments") or []) for zone in adjusted_zones)
    walkable_segment_count = sum(
        1 for zone in adjusted_zones for segment in zone.get("boundary_segments") or [] if segment.get("walkable")
    )
    corner_segment_count = sum(
        1 for zone in adjusted_zones for segment in zone.get("boundary_segments") or [] if segment.get("is_corner_segment")
    )
    return {
        "source_module": "block_zone_adjustment",
        "adjusted_zones": adjusted_zones,
        "pedestrian_points": pedestrian_points,
        "arcade_columns": [
            {
                "id": column["id"],
                "geometry": {"type": "Point2D", "coordinates": column["coordinates"]},
                "source_zone_id": column.get("source_zone_id"),
            }
            for column in columns
        ],
        "boundary_type_priority": dict(sorted(PRIORITY_BY_BOUNDARY_TYPE.items())),
        "non_walkable_boundary_types": sorted(NON_WALKABLE_BOUNDARY_TYPES),
        "excluded_zone_types": sorted(EXCLUDED_ZONE_TYPES),
        "supported_boundary_types": sorted(PRIORITY_BY_BOUNDARY_TYPE),
        "counts": {
            "source_adjusted_zone_count": len(source_zones),
            "excluded_zone_count": len(source_zones) - len(adjusted_zones),
            "adjusted_zone_count": len(adjusted_zones),
            "boundary_segment_count": segment_count,
            "walkable_segment_count": walkable_segment_count,
            "non_walkable_segment_count": segment_count - walkable_segment_count,
            "corner_segment_count": corner_segment_count,
            "pedestrian_point_count": len(pedestrian_points),
            "arcade_column_count": len(columns),
            "boundary_type_counts": dict(sorted(boundary_type_counts.items())),
        },
    }


def _validation(walkable: dict[str, Any]) -> dict[str, Any]:
    counts = walkable["counts"]
    return {
        "status": "ok",
        "module": "walkable_generator",
        "key_parameters": {
            "arcade_column_match_distance_m": ARCADE_COLUMN_MATCH_DISTANCE_M,
            "arcade_column_min_subsegment_length_m": ARCADE_COLUMN_MIN_SUBSEGMENT_LENGTH_M,
            "short_segment_length_m": SHORT_SEGMENT_LENGTH_M,
            "long_segment_length_m": LONG_SEGMENT_LENGTH_M,
            "axis_aligned_angle_tolerance_deg": AXIS_ALIGNED_ANGLE_TOLERANCE_DEG,
            "block_boundary_types": sorted(BLOCK_BOUNDARY_TYPES),
            "priority_by_boundary_type": walkable["boundary_type_priority"],
            "non_walkable_boundary_types": walkable["non_walkable_boundary_types"],
            "excluded_zone_types": walkable["excluded_zone_types"],
        },
        "counts": counts,
        "warnings": [],
        "errors": [],
    }


def run(input_path: Path, output_path: Path) -> dict[str, Any]:
    scene = json.loads(input_path.read_text(encoding="utf-8"))
    walkable = generate_walkable(scene)
    output = copy.deepcopy(scene)
    output.setdefault("generated", {})["walkable"] = walkable
    output.setdefault("validation", {})["walkable_generator"] = _validation(walkable)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate walkable segment attributes and pedestrian points.")
    parser.add_argument("--input", required=True, type=Path, help="Input UrbanScene JSON with block_zone_adjustments")
    parser.add_argument("--output", required=True, type=Path, help="Output UrbanScene JSON with generated.walkable")
    args = parser.parse_args()
    result = run(args.input, args.output)
    counts = result["generated"]["walkable"]["counts"]
    print(
        f"[Done] walkable_segments={counts['walkable_segment_count']} "
        f"pedestrian_points={counts['pedestrian_point_count']} "
        f"arcade_columns={counts['arcade_column_count']}"
    )


if __name__ == "__main__":
    main()
