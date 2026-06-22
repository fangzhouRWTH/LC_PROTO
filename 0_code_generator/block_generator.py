"""Validate road-centreline input, derive a planar road network, and generate blocks.

Standard-library only.  Input and output follow workflow_rev.md.
"""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from shapely.geometry import Polygon


EPSILON = 1e-9
ROAD_CLASSES = {
    "expressway",
    "primary",
    "secondary",
    "local",
    "tree-lined avenue",
    "internal road",
    "internal road(residential school)",
}
DEFAULT_ROAD_WIDTH_M = {
    "expressway": 60.0,
    "tree-lined avenue": 40.0,
    "primary": 40.0,
    "secondary": 24.0,
    "internal road": 15.0,
    "internal road(residential school)": 15.0,
    "local": 15.0,
}
CORNER_RADIUS_ROAD_CLASSES = [
    "expressway",
    "primary",
    "secondary",
    "local",
    "tree-lined avenue",
    "internal road",
]
CORNER_RADIUS_VALUES_M = [
    [16.5, 15.0, 13.5, 12.0, 11.0, 9.0],
    [15.0, 12.5, 12.0, 11.0, 9.0, 9.0],
    [13.5, 12.0, 9.0, 9.0, 7.0, 7.0],
    [12.0, 11.0, 9.0, 6.5, 6.5, 5.5],
    [11.0, 9.0, 7.0, 6.5, 6.5, 5.5],
    [9.0, 9.0, 7.0, 5.5, 5.5, 5.5],
]


class InputValidationError(ValueError):
    """Raised when the authored scene cannot be used to build a road graph."""


@dataclass(frozen=True)
class SourceSegment:
    road_id: str
    road_class: str
    width_m: float
    width_source: str
    segment_index: int
    start: tuple[float, float]
    end: tuple[float, float]


def _point(value: Any, label: str) -> tuple[float, float]:
    if not isinstance(value, list) or len(value) < 2:
        raise InputValidationError(f"{label} must be a coordinate array [x, y]")
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError) as exc:
        raise InputValidationError(f"{label} contains a non-numeric coordinate") from exc
    if not math.isfinite(x) or not math.isfinite(y):
        raise InputValidationError(f"{label} contains a non-finite coordinate")
    return x, y


def _distance(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _cross(a: tuple[float, float], b: tuple[float, float]) -> float:
    return a[0] * b[1] - a[1] * b[0]


def _subtract(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    return a[0] - b[0], a[1] - b[1]


def _interpolate(a: tuple[float, float], b: tuple[float, float], t: float) -> tuple[float, float]:
    return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t


def _normalise(vector: tuple[float, float]) -> tuple[float, float]:
    length = math.hypot(*vector)
    if length <= EPSILON:
        raise InputValidationError("cannot normalise a zero-length geometry vector")
    return vector[0] / length, vector[1] / length


def _corner_radius_m(first_road_class: str, second_road_class: str) -> float:
    """SpaceGen Step-1 road-class-pair corner radius, embedded from default_network.yaml."""
    aliases = {"internal road(residential school)": "internal road"}
    first = aliases.get(first_road_class, first_road_class)
    second = aliases.get(second_road_class, second_road_class)
    try:
        first_index = CORNER_RADIUS_ROAD_CLASSES.index(first)
        second_index = CORNER_RADIUS_ROAD_CLASSES.index(second)
    except ValueError as exc:
        raise InputValidationError(
            f"no corner-radius rule for road classes: {first_road_class}, {second_road_class}"
        ) from exc
    return CORNER_RADIUS_VALUES_M[first_index][second_index]


def _polygon_area(ring: list[tuple[float, float]]) -> float:
    return sum(
        ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1]
        for i in range(len(ring) - 1)
    ) * 0.5


def _clip_to_left_half_plane(
    polygon: list[tuple[float, float]],
    start: tuple[float, float],
    end: tuple[float, float],
    inward_offset_m: float,
) -> list[tuple[float, float]]:
    """Clip a CCW polygon to the left side of an edge shifted inward."""
    direction = _subtract(end, start)
    length = math.hypot(*direction)
    if length <= EPSILON:
        raise InputValidationError("cannot offset a zero-length block boundary edge")
    threshold = inward_offset_m * length

    def signed_distance(point: tuple[float, float]) -> float:
        return _cross(direction, _subtract(point, start)) - threshold

    output: list[tuple[float, float]] = []
    for current, following in zip(polygon, polygon[1:] + polygon[:1]):
        current_distance = signed_distance(current)
        following_distance = signed_distance(following)
        current_inside = current_distance >= -EPSILON
        following_inside = following_distance >= -EPSILON
        if current_inside:
            output.append(current)
        if current_inside != following_inside:
            factor = current_distance / (current_distance - following_distance)
            output.append(_interpolate(current, following, factor))
    return output


def _format_point(point: tuple[float, float]) -> list[float]:
    return [round(point[0], 6), round(point[1], 6)]


def validate_scene(scene: dict[str, Any]) -> None:
    """Validate only authored input. Intersections are intentionally not input data."""
    if not isinstance(scene, dict):
        raise InputValidationError("root JSON value must be an object")
    scene_info = scene.get("scene_info")
    if not isinstance(scene_info, dict):
        raise InputValidationError("scene_info must be an object")
    if scene_info.get("unit") != "meter":
        raise InputValidationError("scene_info.unit must be 'meter'")
    if scene_info.get("coordinate_system") != "local_xy_up_z":
        raise InputValidationError("scene_info.coordinate_system must be 'local_xy_up_z'")

    inputs = scene.get("inputs")
    if not isinstance(inputs, dict):
        raise InputValidationError("inputs must be an object")
    if "intersections" in inputs:
        raise InputValidationError("inputs.intersections is not allowed; intersections are derived from roads")
    roads = inputs.get("roads")
    if not isinstance(roads, list) or not roads:
        raise InputValidationError("inputs.roads must be a non-empty array")

    ids: set[str] = set()
    for road_index, road in enumerate(roads):
        label = f"inputs.roads[{road_index}]"
        if not isinstance(road, dict):
            raise InputValidationError(f"{label} must be an object")
        road_id = road.get("id")
        if not isinstance(road_id, str) or not road_id.strip():
            raise InputValidationError(f"{label}.id must be a non-empty string")
        if road_id in ids:
            raise InputValidationError(f"duplicate road id: {road_id}")
        ids.add(road_id)
        if road.get("road_class") not in ROAD_CLASSES:
            valid = ", ".join(sorted(ROAD_CLASSES))
            raise InputValidationError(f"{label}.road_class must be one of: {valid}")
        width = road.get("width_m")
        if width is not None and (not isinstance(width, (int, float)) or not math.isfinite(float(width)) or float(width) <= 0):
            raise InputValidationError(f"{label}.width_m must be a positive number when provided")
        centerline = road.get("centerline")
        if not isinstance(centerline, list) or len(centerline) < 2:
            raise InputValidationError(f"{label}.centerline must have at least two points")
        previous: tuple[float, float] | None = None
        for point_index, raw_point in enumerate(centerline):
            point = _point(raw_point, f"{label}.centerline[{point_index}]")
            if previous is not None and _distance(previous, point) <= EPSILON:
                raise InputValidationError(f"{label}.centerline contains a zero-length segment")
            previous = point


def source_segments(scene: dict[str, Any]) -> list[SourceSegment]:
    result: list[SourceSegment] = []
    for road in scene["inputs"]["roads"]:
        input_width = road.get("width_m")
        width_m = float(input_width) if input_width is not None else DEFAULT_ROAD_WIDTH_M[road["road_class"]]
        width_source = "input" if input_width is not None else "embedded_default"
        points = [_point(p, f"road {road['id']} centerline") for p in road["centerline"]]
        for index, (start, end) in enumerate(zip(points, points[1:])):
            result.append(SourceSegment(
                road_id=road["id"],
                road_class=road["road_class"],
                width_m=width_m,
                width_source=width_source,
                segment_index=index,
                start=start,
                end=end,
            ))
    return result


def segment_intersection(
    a: SourceSegment, b: SourceSegment, tolerance: float
) -> tuple[float, float, tuple[float, float]] | None:
    """Return t on a, u on b, and point. Reject overlapping collinear inputs."""
    r = _subtract(a.end, a.start)
    s = _subtract(b.end, b.start)
    denominator = _cross(r, s)
    qp = _subtract(b.start, a.start)
    if abs(denominator) <= EPSILON:
        if abs(_cross(qp, r)) <= tolerance:
            raise InputValidationError(
                f"overlapping collinear road segments are unsupported: {a.road_id} and {b.road_id}"
            )
        return None
    t = _cross(qp, s) / denominator
    u = _cross(qp, r) / denominator
    if -tolerance <= t <= 1.0 + tolerance and -tolerance <= u <= 1.0 + tolerance:
        t = min(1.0, max(0.0, t))
        u = min(1.0, max(0.0, u))
        return t, u, _interpolate(a.start, a.end, t)
    return None


class NodeIndex:
    def __init__(self, tolerance: float) -> None:
        self.tolerance = tolerance
        self.points: list[tuple[float, float]] = []

    def get_or_add(self, point: tuple[float, float]) -> int:
        for index, existing in enumerate(self.points):
            if _distance(existing, point) <= self.tolerance:
                return index
        self.points.append(point)
        return len(self.points) - 1


def _unique_sorted(values: Iterable[float], tolerance: float) -> list[float]:
    result: list[float] = []
    for value in sorted(values):
        if not result or abs(value - result[-1]) > tolerance:
            result.append(value)
    return result


def derive_road_network(scene: dict[str, Any], tolerance: float) -> dict[str, Any]:
    segments = source_segments(scene)
    splits: list[list[float]] = [[0.0, 1.0] for _ in segments]
    intersection_sources: dict[tuple[int, int], set[str]] = {}

    for i, first in enumerate(segments):
        for j in range(i + 1, len(segments)):
            second = segments[j]
            hit = segment_intersection(first, second, tolerance)
            if hit is None:
                continue
            t, u, point = hit
            splits[i].append(t)
            splits[j].append(u)
            key = (round(point[0] / tolerance), round(point[1] / tolerance))
            intersection_sources.setdefault(key, set()).update((first.road_id, second.road_id))

    node_index = NodeIndex(tolerance)
    road_segments: list[dict[str, Any]] = []
    for source_index, source in enumerate(segments):
        values = _unique_sorted(splits[source_index], tolerance)
        for part_index, (start_t, end_t) in enumerate(zip(values, values[1:])):
            if end_t - start_t <= tolerance:
                continue
            start = _interpolate(source.start, source.end, start_t)
            end = _interpolate(source.start, source.end, end_t)
            if _distance(start, end) <= tolerance:
                continue
            start_node = node_index.get_or_add(start)
            end_node = node_index.get_or_add(end)
            road_segments.append({
                "id": f"road_segment_{len(road_segments) + 1:04d}",
                "road_id": source.road_id,
                "road_class": source.road_class,
                "width_m": source.width_m,
                "width_source": source.width_source,
                "source_segment_index": source.segment_index,
                "part_index": part_index,
                "start_node_id": f"node_{start_node + 1:04d}",
                "end_node_id": f"node_{end_node + 1:04d}",
                "centerline": [_format_point(start), _format_point(end)],
                "_start_index": start_node,
                "_end_index": end_node,
            })

    incident: dict[int, set[str]] = {index: set() for index in range(len(node_index.points))}
    for segment in road_segments:
        incident[segment["_start_index"]].add(segment["road_id"])
        incident[segment["_end_index"]].add(segment["road_id"])

    intersections = []
    for index, point in enumerate(node_index.points):
        roads = sorted(incident[index])
        if len(roads) >= 2:
            intersections.append({
                "id": f"intersection_{len(intersections) + 1:04d}",
                "position": _format_point(point),
                "connected_road_ids": roads,
                "connected_road_segment_ids": sorted(
                    segment["id"] for segment in road_segments
                    if index in {segment["_start_index"], segment["_end_index"]}
                ),
            })

    nodes = [
        {"id": f"node_{index + 1:04d}", "position": _format_point(point)}
        for index, point in enumerate(node_index.points)
    ]
    for segment in road_segments:
        del segment["_start_index"]
        del segment["_end_index"]
    return {"nodes": nodes, "intersections": intersections, "road_segments": road_segments}


def generate_blocks(network: dict[str, Any], min_area_sqm: float) -> list[dict[str, Any]]:
    """Find bounded faces with a half-edge walk; the unbounded outer face has negative area."""
    node_lookup = {item["id"]: tuple(item["position"]) for item in network["nodes"]}
    edges: list[tuple[str, str, str]] = []
    for segment in network["road_segments"]:
        edges.append((segment["start_node_id"], segment["end_node_id"], segment["id"]))

    outgoing: dict[str, list[tuple[float, str, str]]] = {}
    for start, end, segment_id in edges:
        for origin, destination in ((start, end), (end, start)):
            ox, oy = node_lookup[origin]
            dx, dy = node_lookup[destination]
            outgoing.setdefault(origin, []).append((math.atan2(dy - oy, dx - ox), destination, segment_id))
    for values in outgoing.values():
        values.sort(key=lambda item: (item[0], item[1], item[2]))

    visited: set[tuple[str, str, str]] = set()
    blocks: list[dict[str, Any]] = []
    seen_faces: set[tuple[tuple[float, float], ...]] = set()
    for start, end, segment_id in edges:
        for first_half_edge in ((start, end, segment_id), (end, start, segment_id)):
            if first_half_edge in visited:
                continue
            path: list[tuple[str, str, str]] = []
            current = first_half_edge
            while current not in visited:
                visited.add(current)
                path.append(current)
                origin, destination, _ = current
                choices = outgoing[destination]
                reverse_index = next(
                    index for index, (_, candidate_end, candidate_id) in enumerate(choices)
                    if candidate_end == origin and candidate_id == current[2]
                )
                # Take the clockwise neighbour of the reverse edge so the face stays on the left.
                _, next_destination, next_segment_id = choices[(reverse_index - 1) % len(choices)]
                current = (destination, next_destination, next_segment_id)
            if current != first_half_edge or len(path) < 3:
                continue
            ring = [node_lookup[edge[0]] for edge in path]
            ring.append(ring[0])
            area = _polygon_area(ring)
            if area <= min_area_sqm:
                continue
            canonical = tuple(sorted((round(x, 6), round(y, 6)) for x, y in ring[:-1]))
            if canonical in seen_faces:
                continue
            seen_faces.add(canonical)
            block_id = f"block_{len(blocks) + 1:04d}"
            blocks.append({
                "id": block_id,
                "polygon": [_format_point(point) for point in ring],
                "area_sqm": round(area, 3),
                "boundary_road_segment_ids": [edge[2] for edge in path],
            })
    return blocks


def apply_road_width_offsets(blocks: list[dict[str, Any]], network: dict[str, Any]) -> list[dict[str, Any]]:
    """Inset each convex road face by the adjacent road half-width only."""
    road_segments = {item["id"]: item for item in network["road_segments"]}
    result: list[dict[str, Any]] = []
    for raw_block in blocks:
        boundary_segments = [road_segments[item] for item in raw_block["boundary_road_segment_ids"]]
        boundary_metadata = []
        for road_segment in boundary_segments:
            road_half_width_m = road_segment["width_m"] * 0.5
            boundary_metadata.append({
                "road_segment_id": road_segment["id"],
                "road_id": road_segment["road_id"],
                "road_class": road_segment["road_class"],
                "road_half_width_m": road_half_width_m,
                "road_width_offset_m": road_half_width_m,
            })

        raw_ring = [tuple(point) for point in raw_block["polygon"][:-1]]
        inset_ring = raw_ring
        for index, boundary in enumerate(boundary_metadata):
            inset_ring = _clip_to_left_half_plane(
                inset_ring,
                raw_ring[index],
                raw_ring[(index + 1) % len(raw_ring)],
                boundary["road_width_offset_m"],
            )
            if len(inset_ring) < 3:
                raise InputValidationError(
                    f"road widths leave no usable block area for {raw_block['id']}; reduce road widths"
                )
        inset_ring.append(inset_ring[0])
        inset_area = _polygon_area(inset_ring)
        if inset_area <= EPSILON:
            raise InputValidationError(f"road widths leave no usable block area for {raw_block['id']}")

        block = dict(raw_block)
        block["road_centerline_polygon"] = raw_block["polygon"]
        block["polygon"] = [_format_point(point) for point in inset_ring]
        block["area_sqm"] = round(inset_area, 3)
        block["road_centerline_face_area_sqm"] = round(raw_block["area_sqm"], 3)
        block["boundary_offset_source"] = "adjacent_road_half_width"
        block["boundary_metadata"] = boundary_metadata
        result.append(block)
    return result


def apply_corner_rounding(
    blocks: list[dict[str, Any]], arc_segments: int = 4
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Round convex road-width-adjusted block corners using SpaceGen's radius table.

    Accepted geometry: one valid, simple, convex Polygon exterior ring without holes.
    Coordinates: local projected metres. Boundary points are preserved as part of the
    final polygon. Invalid, concave, or hole-bearing polygons fail clearly because
    variable-radius rounding is not defined by this module for those cases.
    """
    if arc_segments < 1:
        raise InputValidationError("arc_segments must be at least 1")
    result: list[dict[str, Any]] = []
    all_corners: list[dict[str, Any]] = []
    for raw_block in blocks:
        ring = [tuple(point) for point in raw_block["polygon"][:-1]]
        base_polygon = Polygon(ring)
        if not base_polygon.is_valid or base_polygon.is_empty or base_polygon.area <= EPSILON:
            raise InputValidationError(f"invalid road-width-adjusted block polygon: {raw_block['id']}")
        if len(base_polygon.interiors) > 0:
            raise InputValidationError(f"block corner rounding does not support holes: {raw_block['id']}")
        if base_polygon.convex_hull.area - base_polygon.area > EPSILON:
            raise InputValidationError(f"block corner rounding requires a convex polygon: {raw_block['id']}")

        metadata = raw_block["boundary_metadata"]
        if len(metadata) != len(ring):
            raise InputValidationError(f"boundary metadata does not match polygon edges: {raw_block['id']}")
        requested_radii = [
            _corner_radius_m(metadata[(index - 1) % len(ring)]["road_class"], metadata[index]["road_class"])
            for index in range(len(ring))
        ]
        interior_angles: list[float] = []
        tangent_distances: list[float] = []
        radii: list[float] = []
        for index, vertex in enumerate(ring):
            previous = ring[(index - 1) % len(ring)]
            following = ring[(index + 1) % len(ring)]
            to_previous = _subtract(previous, vertex)
            to_next = _subtract(following, vertex)
            previous_length = math.hypot(*to_previous)
            next_length = math.hypot(*to_next)
            previous_unit = _normalise(to_previous)
            next_unit = _normalise(to_next)
            cosine = max(-1.0, min(1.0, previous_unit[0] * next_unit[0] + previous_unit[1] * next_unit[1]))
            angle = math.acos(cosine)
            if angle <= EPSILON or math.pi - angle <= EPSILON:
                raise InputValidationError(f"cannot round degenerate block corner: {raw_block['id']} index {index}")
            tangent_factor = math.tan(angle * 0.5)
            maximum_radius = min(previous_length, next_length) * 0.49 * tangent_factor
            radius = min(requested_radii[index], maximum_radius)
            radii.append(radius)
            interior_angles.append(angle)
            tangent_distances.append(radius / tangent_factor)

        # Ensure tangent points on every shared edge do not overlap.
        for _ in range(len(ring) * 2):
            changed = False
            for index in range(len(ring)):
                edge_length = _distance(ring[index], ring[(index + 1) % len(ring)])
                combined = tangent_distances[index] + tangent_distances[(index + 1) % len(ring)]
                if combined > edge_length * 0.98:
                    scale = edge_length * 0.98 / combined
                    for corner_index in (index, (index + 1) % len(ring)):
                        tangent_distances[corner_index] *= scale
                        radii[corner_index] = tangent_distances[corner_index] * math.tan(interior_angles[corner_index] * 0.5)
                    changed = True
            if not changed:
                break

        tangent_in: list[tuple[float, float]] = []
        tangent_out: list[tuple[float, float]] = []
        corner_records: list[dict[str, Any]] = []
        rounded_ring: list[tuple[float, float]] = []
        for index, vertex in enumerate(ring):
            previous = ring[(index - 1) % len(ring)]
            following = ring[(index + 1) % len(ring)]
            previous_unit = _normalise(_subtract(previous, vertex))
            next_unit = _normalise(_subtract(following, vertex))
            tangent_in_point = _interpolate(vertex, previous, tangent_distances[index] / _distance(vertex, previous))
            tangent_out_point = _interpolate(vertex, following, tangent_distances[index] / _distance(vertex, following))
            tangent_in.append(tangent_in_point)
            tangent_out.append(tangent_out_point)
            bisector = _normalise((previous_unit[0] + next_unit[0], previous_unit[1] + next_unit[1]))
            centre_distance = radii[index] / math.sin(interior_angles[index] * 0.5)
            centre = (vertex[0] + bisector[0] * centre_distance, vertex[1] + bisector[1] * centre_distance)
            start_angle = math.atan2(tangent_in_point[1] - centre[1], tangent_in_point[0] - centre[0])
            end_angle = math.atan2(tangent_out_point[1] - centre[1], tangent_out_point[0] - centre[0])
            sweep = (end_angle - start_angle) % (2.0 * math.pi)
            rounded_ring.append(tangent_in_point)
            for step in range(1, arc_segments + 1):
                angle = start_angle + sweep * step / arc_segments
                rounded_ring.append((centre[0] + radii[index] * math.cos(angle), centre[1] + radii[index] * math.sin(angle)))
            corner_records.append({
                "block_id": raw_block["id"],
                "corner_index": index,
                "position": _format_point(vertex),
                "radius_m": round(radii[index], 6),
                "arc_center": _format_point(centre),
                "adjacent_road_ids": [metadata[(index - 1) % len(ring)]["road_id"], metadata[index]["road_id"]],
                "adjacent_road_classes": [metadata[(index - 1) % len(ring)]["road_class"], metadata[index]["road_class"]],
                "arc_segments": arc_segments,
            })
        rounded_ring.append(rounded_ring[0])
        rounded_polygon = Polygon(rounded_ring)
        if not rounded_polygon.is_valid or rounded_polygon.is_empty or rounded_polygon.area <= EPSILON:
            raise InputValidationError(f"corner rounding produced invalid polygon: {raw_block['id']}")
        # GEOS predicate with a 1e-6 m numerical allowance for arc discretisation.
        if not base_polygon.buffer(1e-6).covers(rounded_polygon):
            raise InputValidationError(f"corner rounding escapes source block boundary: {raw_block['id']}")

        block = dict(raw_block)
        block["road_width_adjusted_polygon"] = raw_block["polygon"]
        block["polygon"] = [_format_point(point) for point in rounded_ring]
        block["area_sqm"] = round(rounded_polygon.area, 3)
        block["corner_rounding_source"] = "embedded SpaceGen default_corner_radius_by_pair"
        block["corner_rounding_arc_segments"] = arc_segments
        for index, boundary in enumerate(block["boundary_metadata"]):
            boundary["straight_geometry"] = [
                _format_point(tangent_out[index]),
                _format_point(tangent_in[(index + 1) % len(ring)]),
            ]
        for record in corner_records:
            record["id"] = f"corner_{len(all_corners) + 1:04d}"
            all_corners.append(record)
        block["corner_ids"] = [record["id"] for record in corner_records]
        result.append(block)
    return result, all_corners


def build_result(scene: dict[str, Any], tolerance: float, min_block_area_sqm: float) -> dict[str, Any]:
    validate_scene(scene)
    network = derive_road_network(scene, tolerance)
    road_faces = generate_blocks(network, min_block_area_sqm)
    if not road_faces:
        raise InputValidationError("no bounded blocks were found in the derived road network")
    road_width_blocks = apply_road_width_offsets(road_faces, network)
    blocks, corners = apply_corner_rounding(road_width_blocks)

    zones = []
    segment_list = []
    for block in blocks:
        zone_id = f"zone_{block['id'].split('_')[-1]}"
        zones.append({
            "id": zone_id,
            "block_id": block["id"],
            "polygon": block["polygon"],
            "zone_type": "block",
            "land_use_constraint": None,
        })
        for index, boundary in enumerate(block["boundary_metadata"]):
            segment_list.append({
                "id": f"boundary_{block['id']}_{index + 1:02d}",
                "zone_id": zone_id,
                "geometry": boundary["straight_geometry"],
                "segment_type": "street_boundary",
                "adjacent_road_segment_id": boundary["road_segment_id"],
                "adjacent_road_id": boundary["road_id"],
                "road_class": boundary["road_class"],
                "road_half_width_m": boundary["road_half_width_m"],
                "road_width_offset_m": boundary["road_width_offset_m"],
            })

    result = dict(scene)
    generated = dict(result.get("generated") or {})
    generated["block_zones"] = {
        "intersections": network["intersections"],
        "corners": corners,
        "road_network": {
            "nodes": network["nodes"],
            "road_segments": network["road_segments"],
        },
        "blocks": blocks,
        "zones": zones,
        "segment_list": segment_list,
    }
    result["generated"] = generated
    validation = dict(result.get("validation") or {})
    validation["block_generator"] = {
        "status": "valid",
        "intersection_tolerance_m": tolerance,
        "min_block_area_sqm": min_block_area_sqm,
        "road_count": len(scene["inputs"]["roads"]),
        "intersection_count": len(network["intersections"]),
        "corner_count": len(corners),
        "block_count": len(blocks),
    }
    result["validation"] = validation
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate roads, derive the road network, and generate block boundaries")
    parser.add_argument("--input", default="../0_json/urban_scene_input.json", help="source UrbanScene JSON")
    parser.add_argument("--output", default="../0_json/urban_scene_block_zones.json", help="output UrbanScene JSON")
    parser.add_argument("--intersection-tolerance-m", type=float, default=0.1)
    parser.add_argument("--min-block-area-sqm", type=float, default=1.0)
    args = parser.parse_args()
    if args.intersection_tolerance_m <= 0 or args.min_block_area_sqm <= 0:
        raise InputValidationError("tolerances and minimum area must be positive")

    input_path = Path(args.input)
    output_path = Path(args.output)
    with input_path.open("r", encoding="utf-8") as handle:
        scene = json.load(handle)
    result = build_result(scene, args.intersection_tolerance_m, args.min_block_area_sqm)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    report = result["validation"]["block_generator"]
    print(f"[Done] roads={report['road_count']} intersections={report['intersection_count']} blocks={report['block_count']}")
    print(f"[Output] {output_path}")


if __name__ == "__main__":
    main()
