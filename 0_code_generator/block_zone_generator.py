"""Generate first-floor mass-prototype footprints for R and B controls.

Consumes block_generator output.  All final geometry operations use Shapely/GEOS.
"""

from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path
from typing import Any

from shapely import affinity
from shapely.geometry import GeometryCollection, LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import unary_union


EPSILON = 1e-6
FRONTAGE_TYPE_BY_ROAD_CLASS = {
    "tree-lined avenue": "primary_frontage",
    "primary": "primary_frontage",
    "secondary": "secondary_frontage",
    "local": "back_frontage",
    "internal road": "back_frontage",
    "internal road(residential school)": "back_frontage",
    "expressway": "back_expressway_frontage",
}
DEFAULT_SETBACKS_M = {"primary_frontage": 10.0, "secondary_frontage": 8.0, "back_frontage": 6.0}
TRANSIT_CORNER_DISTANCE_M = 6.0
RESIDENTIAL_PODIUM_DEPTH_M = 12.0
COMMERCIAL_PODIUM_DEPTH_M = 24.0
NORMAL_CORNER_CHAMFER_RATIO = 0.5
DEFAULT_CORNER_TREATMENT_MODE = {
    "transit_corner": "chamfer",
    "open_plaza_corner": "rectangular_plaza",
}
VALID_CORNER_TREATMENT_MODES = {"chamfer", "rectangular_plaza", "random_50_50"}
DEFAULT_FOOTPRINT_PROTOTYPE_MODE = {"R": "O_shape", "B": "mall_bigbox", "B1": "mall_bigbox", "B2": "mall_bigbox"}
VALID_FOOTPRINT_PROTOTYPE_MODES = {
    "R": {"O_shape", "C_shape", "L_shape", "II_shape", "I_shape"},
    "B": {"O_shape", "C_shape", "L_shape", "II_shape", "I_shape", "mall_bigbox"},
    "B1": {"O_shape", "C_shape", "L_shape", "II_shape", "I_shape", "mall_bigbox"},
    "B2": {"O_shape", "C_shape", "L_shape", "II_shape", "I_shape", "mall_bigbox"},
}
FUTURE_RESERVED_FOOTPRINT_PROTOTYPE_MODES = {"B1": {"multi_box"}}
SHAPE_FOOTPRINT_PROTOTYPE_MODES = {"O_shape", "C_shape", "L_shape", "II_shape", "I_shape"}
COMMERCIAL_LAND_USES = {"B", "B1", "B2"}


class PrototypeError(ValueError):
    pass


def _distance(first: tuple[float, float], second: tuple[float, float]) -> float:
    return math.hypot(first[0] - second[0], first[1] - second[1])


def polygon_from_ring(ring: list[list[float]], label: str) -> Polygon:
    polygon = Polygon(ring)
    if polygon.is_empty or not polygon.is_valid or polygon.area <= EPSILON:
        raise PrototypeError(f"{label} must be a valid, non-zero-area polygon")
    if len(polygon.interiors):
        raise PrototypeError(f"{label} must not contain holes before prototype generation")
    return polygon


def _point_on_segment(
    point: tuple[float, float],
    start: tuple[float, float],
    end: tuple[float, float],
) -> bool:
    """Return whether `point` is a redundant collinear vertex on segment start-end.

    Coordinates are local projected metres. This is a ring-cleanup predicate only:
    it does not decide geometric intersection, containment, or adjacency.
    """
    dx1, dy1 = point[0] - start[0], point[1] - start[1]
    dx2, dy2 = end[0] - point[0], end[1] - point[1]
    segment_length = _distance(start, end)
    if segment_length <= EPSILON:
        return False
    cross = abs(dx1 * dy2 - dy1 * dx2)
    if cross > EPSILON * max(1.0, segment_length):
        return False
    dot = dx1 * dx2 + dy1 * dy2
    return dot >= -EPSILON


def _remove_redundant_ring_vertices(coords: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Remove duplicate and collinear middle vertices while preserving ring shape."""
    open_ring = [(float(x), float(y)) for x, y in coords[:-1]]
    deduped: list[tuple[float, float]] = []
    for point in open_ring:
        if not deduped or _distance(deduped[-1], point) > EPSILON:
            deduped.append(point)
    if len(deduped) > 1 and _distance(deduped[0], deduped[-1]) <= EPSILON:
        deduped.pop()
    changed = True
    while changed and len(deduped) > 3:
        changed = False
        cleaned: list[tuple[float, float]] = []
        count = len(deduped)
        for index, point in enumerate(deduped):
            previous_point = deduped[(index - 1) % count]
            next_point = deduped[(index + 1) % count]
            if _point_on_segment(point, previous_point, next_point):
                changed = True
                continue
            cleaned.append(point)
        deduped = cleaned
    if len(deduped) < 3:
        raise PrototypeError("ring cleanup removed too many vertices")
    return deduped + [deduped[0]]


def _normalise_polygon_rings(polygon: Polygon) -> Polygon:
    """Return polygon with redundant collinear boundary vertices removed.

    The cleanup is applied after robust GEOS overlay operations to avoid downstream
    modules treating one straight facade as multiple boundary segments. If cleanup
    would change area or validity, generation fails rather than silently changing
    topology.
    """
    normalised = Polygon(
        _remove_redundant_ring_vertices(list(polygon.exterior.coords)),
        [_remove_redundant_ring_vertices(list(interior.coords)) for interior in polygon.interiors],
    )
    if normalised.is_empty or not normalised.is_valid or normalised.area <= EPSILON:
        raise PrototypeError("normalised polygon ring must remain valid and non-zero-area")
    if abs(normalised.area - polygon.area) > EPSILON:
        raise PrototypeError("normalised polygon ring changed polygon area")
    return normalised


def serialise_geometry(geometry: Polygon | MultiPolygon) -> dict[str, Any]:
    if isinstance(geometry, Polygon):
        polygons = [_normalise_polygon_rings(geometry)]
    elif isinstance(geometry, MultiPolygon):
        polygons = [_normalise_polygon_rings(polygon) for polygon in geometry.geoms]
    else:
        raise PrototypeError(f"unsupported footprint geometry type: {geometry.geom_type}")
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
    """Read this module's Polygon2D/MultiPolygon2D JSON in local projected metres.

    Holes and multipolygons are supported. Invalid, empty, or non-polygonal values
    fail; boundary touching is retained because later clipping uses GEOS `covers`.
    """
    if value.get("type") not in {"Polygon2D", "MultiPolygon2D"}:
        raise PrototypeError(f"{label} must be Polygon2D or MultiPolygon2D")
    polygons = []
    for index, item in enumerate(value.get("polygons") or []):
        polygon = Polygon(item.get("outer") or [], item.get("holes") or [])
        if polygon.is_empty or not polygon.is_valid or polygon.area <= EPSILON:
            raise PrototypeError(f"{label} polygon {index} must be valid and non-zero-area")
        polygons.append(polygon)
    if not polygons:
        raise PrototypeError(f"{label} must contain at least one polygon")
    return _polygonal_geometry(unary_union(polygons), label)


def _polygonal_geometry(geometry: Any, label: str) -> Polygon | MultiPolygon:
    """Keep polygonal GEOS output; lines/points are invalid for a footprint or zone."""
    if isinstance(geometry, Polygon):
        result = geometry
    elif isinstance(geometry, MultiPolygon):
        polygons = [item for item in geometry.geoms if isinstance(item, Polygon) and item.area > EPSILON]
        if not polygons:
            raise PrototypeError(f"{label} has no polygonal area")
        result = unary_union(polygons)
    elif isinstance(geometry, GeometryCollection):
        polygons = [item for item in geometry.geoms if isinstance(item, Polygon) and item.area > EPSILON]
        if not polygons:
            raise PrototypeError(f"{label} has no polygonal area")
        result = unary_union(polygons)
    else:
        raise PrototypeError(f"{label} returned unsupported geometry type {geometry.geom_type}")
    if result.is_empty or not result.is_valid or result.area <= EPSILON:
        raise PrototypeError(f"{label} must be valid and non-zero-area")
    if not isinstance(result, (Polygon, MultiPolygon)):
        raise PrototypeError(f"{label} must be polygonal after normalisation")
    return result


def _largest_polygon(geometry: Polygon | MultiPolygon, label: str) -> Polygon:
    if isinstance(geometry, Polygon):
        return geometry
    if isinstance(geometry, MultiPolygon) and geometry.geoms:
        return max(geometry.geoms, key=lambda item: item.area)
    raise PrototypeError(f"{label} is empty or split into no usable polygon")


def _match_control(block: dict[str, Any], controls: list[dict[str, Any]]) -> dict[str, Any]:
    polygon = polygon_from_ring(block["polygon"], f"block {block['id']}")
    matches = []
    for control in controls:
        position = control.get("match_position")
        if isinstance(position, list) and len(position) >= 2 and polygon.covers(Point(float(position[0]), float(position[1]))):
            matches.append(control)
    if len(matches) != 1:
        raise PrototypeError(f"block {block['id']} must match exactly one parcel control; found {len(matches)}")
    return matches[0]


def _frontage_setback(boundaries: list[dict[str, Any]], control: dict[str, Any]) -> list[tuple[dict[str, Any], float]]:
    values = dict(DEFAULT_SETBACKS_M)
    values.update(control.get("setbacks_m") or {})
    result = []
    for boundary in boundaries:
        try:
            frontage_type = FRONTAGE_TYPE_BY_ROAD_CLASS[boundary["road_class"]]
        except KeyError as exc:
            raise PrototypeError(f"no frontage type defined for road class: {boundary['road_class']}") from exc
        setback_key = "primary_frontage" if frontage_type == "back_expressway_frontage" else frontage_type
        result.append((boundary, frontage_type, float(values[setback_key])))
    return result


def classify_corner_types(corners: list[dict[str, Any]], transit_nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Classify corners using SpaceGen Step-1 semantics.

    A transit node within 6 m makes a transit_corner. Otherwise, a corner joining
    primary + secondary frontage, or two primary frontages, is an open_plaza_corner.
    All remaining corners are normal_corner. Coordinates are local projected metres.
    """
    valid_transit_nodes = []
    for node in transit_nodes:
        position = node.get("position")
        if not isinstance(position, list) or len(position) < 2:
            raise PrototypeError(f"transit node {node.get('id')} must have position [x, y]")
        valid_transit_nodes.append((str(node.get("id")), float(position[0]), float(position[1]), str(node.get("type", "unknown"))))
    result = []
    for corner in corners:
        x, y = float(corner["position"][0]), float(corner["position"][1])
        related_transit = [
            {"transit_node_id": node_id, "transit_type": node_type, "distance_m": round(math.hypot(x - node_x, y - node_y), 6)}
            for node_id, node_x, node_y, node_type in valid_transit_nodes
            if math.hypot(x - node_x, y - node_y) <= TRANSIT_CORNER_DISTANCE_M
        ]
        frontage_types = [FRONTAGE_TYPE_BY_ROAD_CLASS[item] for item in corner["adjacent_road_classes"]]
        unique_frontages = set(frontage_types)
        if related_transit:
            corner_type = "transit_corner"
        elif "primary_frontage" in unique_frontages and ("secondary_frontage" in unique_frontages or len(unique_frontages) == 1):
            corner_type = "open_plaza_corner"
        else:
            corner_type = "normal_corner"
        result.append({
            "id": corner["id"], "source_corner_id": corner["id"], "block_id": corner["block_id"],
            "corner_index": corner["corner_index"],
            "position": corner["position"], "radius_m": corner["radius_m"],
            "corner_type": corner_type, "adjacent_road_ids": corner["adjacent_road_ids"],
            "adjacent_road_classes": corner["adjacent_road_classes"], "adjacent_frontage_types": frontage_types,
            "related_transit_nodes": related_transit,
        })
    return result


def _extended_offset_line(start: tuple[float, float], end: tuple[float, float], inward_offset_m: float, extension_m: float) -> LineString:
    """Create an inward (left-side) offset line extended for robust GEOS intersections."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    if length <= EPSILON:
        raise PrototypeError("cannot offset a zero-length block boundary edge")
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    start_offset = (start[0] + nx * inward_offset_m, start[1] + ny * inward_offset_m)
    end_offset = (end[0] + nx * inward_offset_m, end[1] + ny * inward_offset_m)
    return LineString([
        (start_offset[0] - ux * extension_m, start_offset[1] - uy * extension_m),
        (end_offset[0] + ux * extension_m, end_offset[1] + uy * extension_m),
    ])


def buildable_polygon(block: dict[str, Any], control: dict[str, Any]) -> tuple[Polygon, list[dict[str, Any]]]:
    """Inset each frontage by its frontage setback and join extended offset lines.

    Accepted input is a valid, convex, CCW pre-round block polygon in projected metres.
    Every original edge is offset inward, extended beyond both endpoints, and joined with
    the adjacent offset lines by a GEOS line intersection. The resulting closed polygon
    has no holes or multipolygons by design. Invalid/parallel/non-point intersections fail.
    """
    raw_ring = block.get("road_width_adjusted_polygon")
    if not raw_ring:
        raise PrototypeError(f"block {block['id']} is missing road_width_adjusted_polygon")
    base_polygon = polygon_from_ring(raw_ring, f"pre-round block {block['id']}")
    if base_polygon.convex_hull.area - base_polygon.area > EPSILON or not base_polygon.exterior.is_ccw:
        raise PrototypeError(f"block {block['id']} must have a convex CCW pre-round boundary")
    vertices = [tuple(point) for point in raw_ring[:-1]]
    boundaries = block.get("boundary_metadata") or []
    if len(vertices) != len(boundaries):
        raise PrototypeError(f"block {block['id']} boundary metadata is inconsistent")

    frontage_values = _frontage_setback(boundaries, control)
    extension_m = max(_distance(vertices[index], vertices[(index + 1) % len(vertices)]) for index in range(len(vertices))) * 2.0
    offset_lines, metadata = [], []
    for index, (boundary, frontage_type, frontage_setback_m) in enumerate(frontage_values):
        effective_setback_m = frontage_setback_m
        offset_lines.append(_extended_offset_line(vertices[index], vertices[(index + 1) % len(vertices)], effective_setback_m, extension_m))
        metadata.append({
            "road_id": boundary["road_id"], "road_class": boundary["road_class"], "frontage_type": frontage_type,
            "frontage_setback_m": frontage_setback_m,
            "effective_setback_m": effective_setback_m,
        })

    inset_vertices = []
    for index in range(len(offset_lines)):
        intersection = offset_lines[(index - 1) % len(offset_lines)].intersection(offset_lines[index])
        if intersection.geom_type != "Point" or intersection.is_empty:
            raise PrototypeError(f"offset lines do not form a single corner at block {block['id']} index {index}")
        inset_vertices.append((intersection.x, intersection.y))
    result = Polygon(inset_vertices)
    if result.is_empty or not result.is_valid or result.area <= EPSILON:
        raise PrototypeError(f"effective setbacks leave no valid buildable area in block {block['id']}")
    if not base_polygon.buffer(EPSILON).covers(result):
        raise PrototypeError(f"frontage setbacks produce a polygon outside pre-round block {block['id']}")
    for index, line in enumerate(offset_lines):
        metadata[index]["offset_line_geometry"] = [[round(x, 6), round(y, 6)] for x, y in line.coords]
    return result, metadata


def _orientation_and_size(polygon: Polygon) -> tuple[float, float, float, tuple[float, float]]:
    rectangle = polygon.minimum_rotated_rectangle
    points = list(rectangle.exterior.coords)[:-1]
    edges = [(points[(i + 1) % 4][0] - points[i][0], points[(i + 1) % 4][1] - points[i][1]) for i in range(4)]
    lengths = [math.hypot(*edge) for edge in edges]
    index = max(range(4), key=lambda item: lengths[item])
    major = lengths[index]
    minor = lengths[(index + 1) % 4]
    angle = math.degrees(math.atan2(edges[index][1], edges[index][0]))
    centroid = polygon.centroid
    return major, minor, angle, (centroid.x, centroid.y)


def _oriented_box(center: tuple[float, float], length: float, width: float, angle: float) -> Polygon:
    candidate = box(-length * 0.5, -width * 0.5, length * 0.5, width * 0.5)
    candidate = affinity.rotate(candidate, angle, origin=(0.0, 0.0), use_radians=False)
    return affinity.translate(candidate, xoff=center[0], yoff=center[1])


def _fit_box(envelope: Polygon, centre: tuple[float, float], length: float, width: float, angle: float) -> Polygon:
    for scale in [1.0 - step * 0.02 for step in range(45)]:
        candidate = _oriented_box(centre, length * scale, width * scale, angle)
        if envelope.covers(candidate):
            return candidate
    raise PrototypeError("prototype rectangle cannot fit inside the buildable envelope")


def _podium_edge_selection(
    ring: list[tuple[float, float]], mode: str, setback_boundaries: list[dict[str, Any]], land_use: str
) -> dict[str, Any]:
    """Select footprint edges, using long-edge orientation for B C/I/II modes.

    The input is a four-edge convex buildable ring in projected metres. R always
    anchors on primary frontage. B C/I/II anchors on a longest edge; if multiple
    longest edges tie, a primary-frontage candidate is preferred, then the first in
    boundary order. This is an orientation rule, not a bbox approximation.
    """
    edge_lengths = [_distance(ring[index], ring[(index + 1) % len(ring)]) for index in range(len(ring))]
    primary_indices = [index for index, boundary in enumerate(setback_boundaries) if boundary["frontage_type"] == "primary_frontage"]
    frontage_anchor = primary_indices[0] if primary_indices else 0
    if land_use in COMMERCIAL_LAND_USES and mode in {"C_shape", "I_shape", "II_shape"}:
        longest_edge_m = max(edge_lengths)
        longest_indices = [index for index, length in enumerate(edge_lengths) if abs(length - longest_edge_m) <= EPSILON]
        primary_longest_indices = [index for index in longest_indices if index in primary_indices]
        anchor = (primary_longest_indices or longest_indices)[0]
        anchor_rule = "longest_edge_primary_tiebreak" if primary_longest_indices else "longest_edge_boundary_order_tiebreak"
    else:
        anchor = frontage_anchor
        anchor_rule = "primary_frontage" if primary_indices else "boundary_index_0_fallback"
    selections = {
        "O_shape": list(range(len(ring))),
        "C_shape": ([anchor, (anchor + 1) % len(ring), (anchor + 2) % len(ring)] if land_use in COMMERCIAL_LAND_USES else [(anchor - 1) % len(ring), anchor, (anchor + 1) % len(ring)]),
        "L_shape": [anchor, (anchor + 1) % len(ring)],
        "II_shape": [anchor, (anchor + 2) % len(ring)],
        "I_shape": [anchor],
    }
    return {
        "anchor_edge_index": anchor, "anchor_rule": anchor_rule, "selected_edge_indices": selections[mode],
        "edge_lengths_m": [round(length, 6) for length in edge_lengths],
    }


def _edge_podium_footprint(
    envelope: Polygon, mode: str, setback_boundaries: list[dict[str, Any]], depth_m: float, label: str, land_use: str
) -> tuple[Polygon | MultiPolygon, dict[str, Any]]:
    """Create an edge-based podium band for R/B footprint-prototype modes.

    The buildable envelope is a convex projected Polygon. Selected exterior edges are
    buffered by the documented SpaceGen podium/perimeter depth, clipped by that envelope, then unioned
    with GEOS. R uses a primary-frontage anchor. B C/I/II use a longest-edge anchor.
    B `C_shape` selects the anchor long edge, one adjacent short connector, and the
    opposite long edge; B I/II use their long-edge anchor(s).
    """
    ring = list(envelope.exterior.coords)[:-1]
    if len(ring) != 4:
        raise PrototypeError(f"{label} footprint prototypes currently require a four-edge buildable envelope")
    if len(ring) != len(setback_boundaries):
        raise PrototypeError(f"{label} boundary metadata does not match buildable envelope")
    selection = _podium_edge_selection(ring, mode, setback_boundaries, land_use)
    selected = selection["selected_edge_indices"]
    bands = [
        LineString([ring[index], ring[(index + 1) % len(ring)]]).buffer(
            depth_m, cap_style="flat", join_style="round"
        ).intersection(envelope)
        for index in selected
    ]
    footprint = unary_union(bands)
    if footprint.is_empty or not footprint.is_valid or footprint.area <= EPSILON:
        raise PrototypeError(f"{label} {mode} cannot fit inside the buildable envelope")
    if not envelope.covers(footprint):
        raise PrototypeError(f"{label} {mode} exceeds the buildable envelope")
    if footprint.geom_type not in {"Polygon", "MultiPolygon"}:
        raise PrototypeError(f"{label} {mode} returned unsupported geometry {footprint.geom_type}")
    return footprint, selection


def _shape_podium_component(
    envelope: Polygon, land_use: str, mode: str, setback_boundaries: list[dict[str, Any]] | None, podium_depth_m: float | None = None
) -> dict[str, Any]:
    """Generate R/B shape-mode podiums through one shared geometry operation.

    Both land uses use the same selected-edge buffering, GEOS clipping, union, and
    output metadata. Their only geometric inputs that differ here are the explicitly
    documented podium depth and B long-edge orientation rule. Later corner treatment
    reads this component's `podium_depth_m`, keeping chamfer and yard dimensions tied
    to the actual generated podium rather than a separate land-use fallback.
    """
    if setback_boundaries is None:
        raise PrototypeError(f"{land_use} shape podium generation requires setback boundary metadata")
    if land_use == "R":
        default_depth_m, component_type, label = RESIDENTIAL_PODIUM_DEPTH_M, "residential_podium", "residential podium"
    elif land_use in COMMERCIAL_LAND_USES:
        default_depth_m, component_type, label = COMMERCIAL_PODIUM_DEPTH_M, "commercial_podium", "commercial podium"
    else:
        raise PrototypeError(f"shape podium generation is unsupported for land_use {land_use}")
    depth_m = default_depth_m if podium_depth_m is None else float(podium_depth_m)
    if depth_m <= EPSILON:
        raise PrototypeError("podium_depth_m must be a positive number")
    footprint, selection = _edge_podium_footprint(envelope, mode, setback_boundaries, depth_m, label, land_use)
    return {
        "component_type": component_type, "podium_depth_m": depth_m, **selection,
        "geometry": serialise_geometry(footprint),
    }


def generate_prototype(
    envelope: Polygon, land_use: str, mode: str, setback_boundaries: list[dict[str, Any]] | None = None, podium_depth_m: float | None = None
) -> list[dict[str, Any]]:
    if land_use not in VALID_FOOTPRINT_PROTOTYPE_MODES:
        raise PrototypeError(f"unsupported land_use: {land_use}")
    if mode in FUTURE_RESERVED_FOOTPRINT_PROTOTYPE_MODES.get(land_use, set()):
        raise PrototypeError(f"{land_use} footprint prototype mode {mode} is reserved for future development and is currently disabled")
    if mode not in VALID_FOOTPRINT_PROTOTYPE_MODES[land_use]:
        raise PrototypeError(f"unsupported {land_use} footprint prototype mode: {mode}")
    major, minor, angle, centre = _orientation_and_size(envelope)
    if land_use == "R":
        return [_shape_podium_component(envelope, land_use, mode, setback_boundaries, podium_depth_m)]
    if land_use in COMMERCIAL_LAND_USES:
        if mode in SHAPE_FOOTPRINT_PROTOTYPE_MODES:
            return [_shape_podium_component(envelope, land_use, mode, setback_boundaries, podium_depth_m)]
        if mode == "mall_bigbox":
            ring = list(envelope.exterior.coords)[:-1]
            if len(ring) != 4:
                raise PrototypeError("mall_bigbox currently requires a four-edge buildable envelope")
            return [{
                "component_type": "mall_bigbox",
                "footprint_source": "buildable_zone",
                "selected_edge_indices": list(range(len(ring))),
                "geometry": serialise_geometry(envelope),
            }]
        if mode == "multi_box":
            components = []
            unit = (math.cos(math.radians(angle)), math.sin(math.radians(angle)))
            for index in range(3):
                offset = (index - 1) * major * 0.28
                location = (centre[0] + unit[0] * offset, centre[1] + unit[1] * offset)
                footprint = _fit_box(envelope, location, major * 0.24, minor * 0.42, angle)
                components.append({"component_type": "commercial_box", "sequence_index": index + 1, "geometry": serialise_geometry(footprint)})
            return components
        raise PrototypeError(f"unsupported {land_use} footprint prototype mode: {mode}")
    raise PrototypeError(f"unsupported land_use: {land_use}")


def _unit_vector(start: tuple[float, float], end: tuple[float, float], label: str) -> tuple[float, float]:
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    if length <= EPSILON:
        raise PrototypeError(f"{label} has a zero-length edge")
    return dx / length, dy / length


def _corner_local_geometry(
    envelope_ring: list[tuple[float, float]], corner_index: int, size_m: float
) -> tuple[Polygon, Polygon, tuple[float, float], tuple[float, float]]:
    """Build an inward corner square and a 45-degree outer chamfer triangle.

    The envelope must be a convex quadrilateral in local projected metres. The two
    returned direction vectors point from the corner along its incident envelope edges.
    The square is the rectangular-plaza clipping area; the triangle cuts the outside
    corner of a footprint. No bbox predicate is used for final geometry decisions.
    """
    if len(envelope_ring) != 4:
        raise PrototypeError("corner treatment currently requires a four-edge buildable envelope")
    vertex = envelope_ring[corner_index]
    previous = envelope_ring[(corner_index - 1) % len(envelope_ring)]
    following = envelope_ring[(corner_index + 1) % len(envelope_ring)]
    previous_direction = _unit_vector(vertex, previous, "corner previous edge")
    following_direction = _unit_vector(vertex, following, "corner following edge")
    previous_point = (vertex[0] + previous_direction[0] * size_m, vertex[1] + previous_direction[1] * size_m)
    following_point = (vertex[0] + following_direction[0] * size_m, vertex[1] + following_direction[1] * size_m)
    far_point = (previous_point[0] + following_direction[0] * size_m, previous_point[1] + following_direction[1] * size_m)
    chamfer = Polygon([vertex, previous_point, following_point])
    plaza = Polygon([vertex, previous_point, far_point, following_point])
    if not chamfer.is_valid or chamfer.area <= EPSILON or not plaza.is_valid or plaza.area <= EPSILON:
        raise PrototypeError("corner treatment geometry is invalid; adjacent edges must form a non-collinear corner")
    return chamfer, plaza, previous_direction, following_direction


def _corner_rectangle_geometry(
    envelope_ring: list[tuple[float, float]],
    corner_index: int,
    previous_size_m: float,
    following_size_m: float,
    inner_chamfer: bool = False,
) -> tuple[Polygon, tuple[float, float], tuple[float, float]]:
    """Build a corner yard rectangle/parallelogram with optional inner 45-degree cut.

    Accepted input is a convex four-edge buildable envelope in local projected metres.
    The rectangle is anchored at one buildable corner and follows the two incident
    edge directions. When `inner_chamfer` is true, the far interior corner is cut by
    a robust polygon construction; this is the mall-bigbox-only yard rule for
    diagonal and 3/4 special-corner cases.
    """
    if previous_size_m <= EPSILON or following_size_m <= EPSILON:
        raise PrototypeError("corner yard rectangle sizes must be positive")
    vertex = envelope_ring[corner_index]
    previous = envelope_ring[(corner_index - 1) % len(envelope_ring)]
    following = envelope_ring[(corner_index + 1) % len(envelope_ring)]
    previous_direction = _unit_vector(vertex, previous, "corner previous edge")
    following_direction = _unit_vector(vertex, following, "corner following edge")
    previous_point = (
        vertex[0] + previous_direction[0] * previous_size_m,
        vertex[1] + previous_direction[1] * previous_size_m,
    )
    following_point = (
        vertex[0] + following_direction[0] * following_size_m,
        vertex[1] + following_direction[1] * following_size_m,
    )
    far_point = (
        previous_point[0] + following_direction[0] * following_size_m,
        previous_point[1] + following_direction[1] * following_size_m,
    )
    if inner_chamfer:
        chamfer_size_m = min(previous_size_m, following_size_m) * 0.5
        previous_far_cut = (
            far_point[0] - previous_direction[0] * chamfer_size_m,
            far_point[1] - previous_direction[1] * chamfer_size_m,
        )
        following_far_cut = (
            far_point[0] - following_direction[0] * chamfer_size_m,
            far_point[1] - following_direction[1] * chamfer_size_m,
        )
        rectangle = Polygon([vertex, previous_point, following_far_cut, previous_far_cut, following_point])
    else:
        rectangle = Polygon([vertex, previous_point, far_point, following_point])
    if rectangle.is_empty or not rectangle.is_valid or rectangle.area <= EPSILON:
        raise PrototypeError("corner yard rectangle is invalid")
    return rectangle, previous_direction, following_direction


def _mall_bigbox_yard_geometry(
    envelope_ring: list[tuple[float, float]],
    corner_index: int,
    special_corner_indices: set[int],
) -> tuple[Polygon, tuple[float, float], tuple[float, float], dict[str, Any]]:
    """Create the mall-bigbox rectangular yard following special-corner layout rules.

    Special corners are `transit_corner` and `open_plaza_corner` corners in one block.
    - 1 special corner: half of each incident buildable edge.
    - 2 diagonal special corners: one third of each incident edge plus an inner chamfer.
    - 2 same-side special corners: full length along the shared side and one third on
      the other incident side.
    - 3 or 4 special corners: one quarter of each incident edge plus an inner chamfer.
    """
    if corner_index not in special_corner_indices:
        raise PrototypeError("mall-bigbox yard requested for a non-special corner")
    if len(envelope_ring) != 4:
        raise PrototypeError("mall_bigbox yard sizing currently requires a four-edge buildable envelope")
    special_count = len(special_corner_indices)
    if special_count < 1 or special_count > 4:
        raise PrototypeError("mall_bigbox special corner count must be between 1 and 4")
    previous_length = _distance(envelope_ring[corner_index], envelope_ring[(corner_index - 1) % len(envelope_ring)])
    following_length = _distance(envelope_ring[corner_index], envelope_ring[(corner_index + 1) % len(envelope_ring)])
    previous_size_m = previous_length * 0.5
    following_size_m = following_length * 0.5
    sizing_rule = "single_special_corner_half_edges"
    inner_chamfer = False
    if special_count == 2:
        other_index = next(index for index in special_corner_indices if index != corner_index)
        if (corner_index - other_index) % len(envelope_ring) == 2:
            previous_size_m = previous_length / 3.0
            following_size_m = following_length / 3.0
            sizing_rule = "two_diagonal_special_corners_third_edges_inner_chamfer"
            inner_chamfer = True
        else:
            previous_edge_index = (corner_index - 1) % len(envelope_ring)
            following_edge_index = corner_index
            shared_edge_index = previous_edge_index if other_index == (corner_index - 1) % len(envelope_ring) else following_edge_index
            previous_size_m = previous_length if shared_edge_index == previous_edge_index else previous_length / 3.0
            following_size_m = following_length if shared_edge_index == following_edge_index else following_length / 3.0
            sizing_rule = "two_same_side_special_corners_full_shared_edge_third_other_edge"
    elif special_count >= 3:
        previous_size_m = previous_length * 0.25
        following_size_m = following_length * 0.25
        sizing_rule = "three_or_four_special_corners_quarter_edges_inner_chamfer"
        inner_chamfer = True
    rectangle, previous_direction, following_direction = _corner_rectangle_geometry(
        envelope_ring, corner_index, previous_size_m, following_size_m, inner_chamfer
    )
    metadata = {
        "mall_bigbox_yard_sizing_rule": sizing_rule,
        "mall_bigbox_special_corner_count": special_count,
        "yard_previous_edge_size_m": round(previous_size_m, 6),
        "yard_following_edge_size_m": round(following_size_m, 6),
        "yard_inner_chamfer": inner_chamfer,
    }
    return rectangle, previous_direction, following_direction, metadata


def _open_plaza_yard_size(
    envelope_ring: list[tuple[float, float]], corner_index: int, podium_depth_m: float = RESIDENTIAL_PODIUM_DEPTH_M
) -> float:
    """Return the open-plaza yard side using adjacent buildable-edge lengths.

    Accepted geometry is a four-edge buildable envelope in projected metres. The
    yard size is the smaller of two supplied podium depths and one quarter of the shorter
    incident edge. This prevents a corner plaza from consuming too much of a short
    block edge; no bbox measurement is used.
    """
    vertex = envelope_ring[corner_index]
    previous = envelope_ring[(corner_index - 1) % len(envelope_ring)]
    following = envelope_ring[(corner_index + 1) % len(envelope_ring)]
    shorter_edge_m = min(_distance(vertex, previous), _distance(vertex, following))
    size_m = min(shorter_edge_m * 0.25, podium_depth_m * 2.0)
    if size_m <= EPSILON:
        raise PrototypeError("open-plaza yard size must be positive")
    return size_m


def _inner_chamfer_buffer(
    envelope: Polygon, footprint: Polygon | MultiPolygon, vertex: tuple[float, float], previous_direction: tuple[float, float], following_direction: tuple[float, float], size_m: float, podium_depth_m: float
) -> Polygon | MultiPolygon | None:
    """Create a local 45-degree inner chamfer by buffering into the interior void.

    The operation is only valid at a genuine concave interior corner: the point just
    beyond the inner corner must be part of the envelope's unbuilt void. A GEOS point
    buffer with one segment per quadrant creates the 45-degree diamond; it is clipped
    to the local void-side window and unioned into the building. This contracts the
    void locally, so the chamfer direction points toward the shape interior instead
    of enlarging the hole. This is deliberately not an offset of the building edge.
    Open C/I endpoints have no two-sided interior corner and are rejected by the
    caller before this function is reached.
    """
    inner_corner = (
        vertex[0] + (previous_direction[0] + following_direction[0]) * podium_depth_m,
        vertex[1] + (previous_direction[1] + following_direction[1]) * podium_depth_m,
    )
    void_probe = Point(
        inner_corner[0] + (previous_direction[0] + following_direction[0]) * EPSILON * 10.0,
        inner_corner[1] + (previous_direction[1] + following_direction[1]) * EPSILON * 10.0,
    )
    interior_void = envelope.difference(footprint)
    if interior_void.is_empty or not interior_void.covers(void_probe):
        return None
    local_window = Polygon([
        inner_corner,
        (inner_corner[0] + previous_direction[0] * size_m, inner_corner[1] + previous_direction[1] * size_m),
        (
            inner_corner[0] + (previous_direction[0] + following_direction[0]) * size_m,
            inner_corner[1] + (previous_direction[1] + following_direction[1]) * size_m,
        ),
        (inner_corner[0] + following_direction[0] * size_m, inner_corner[1] + following_direction[1] * size_m),
    ])
    inside_buffer = Point(inner_corner).buffer(size_m, quad_segs=1)
    addition = interior_void.intersection(inside_buffer).intersection(local_window)
    if addition.is_empty or addition.area <= EPSILON:
        return None
    return _polygonal_geometry(addition, "buffered inner chamfer")


def _has_two_sided_shape_corner(selected_edge_indices: set[int], corner_index: int, edge_count: int) -> bool:
    """Return whether both perimeter bands meet at one shape-mode corner.

    Edge `corner_index - 1` enters the corner and edge `corner_index` leaves it.
    Only their joint can be an inner chamfer. A C/L endpoint has one selected edge;
    II/I endpoints have at most one, so this exact topology check prevents any inner
    chamfer there without relying on boundary-touching geometry predicates.
    """
    return {(corner_index - 1) % edge_count, corner_index}.issubset(selected_edge_indices)


def _endpoint_chamfer_trapezoid(
    envelope: Polygon, vertex: tuple[float, float], previous_direction: tuple[float, float], following_direction: tuple[float, float], chamfer_size_m: float, podium_depth_m: float
) -> Polygon | MultiPolygon:
    """Build the footprint-addition trapezoid behind an endpoint chamfer.

    The outer parallel edge is the existing endpoint chamfer at `chamfer_size_m`.
    Its inner parallel edge is a true perpendicular offset by one active podium
    depth, then intersected with the two incident buildable-edge rays. The remaining
    two sides therefore lie on those edge directions. The robust GEOS intersection
    clips the trapezoid to the buildable envelope before it is unioned internally
    into the endpoint building component.
    """
    outer_previous = (
        vertex[0] + previous_direction[0] * chamfer_size_m,
        vertex[1] + previous_direction[1] * chamfer_size_m,
    )
    outer_following = (
        vertex[0] + following_direction[0] * chamfer_size_m,
        vertex[1] + following_direction[1] * chamfer_size_m,
    )
    chamfer_direction = _unit_vector(outer_previous, outer_following, "endpoint chamfer")
    normal = (-chamfer_direction[1], chamfer_direction[0])
    midpoint = ((outer_previous[0] + outer_following[0]) * 0.5, (outer_previous[1] + outer_following[1]) * 0.5)
    interior_direction = (previous_direction[0] + following_direction[0], previous_direction[1] + following_direction[1])
    normal_sign = 1.0 if normal[0] * interior_direction[0] + normal[1] * interior_direction[1] > 0.0 else -1.0
    inner_midpoint = (midpoint[0] + normal[0] * podium_depth_m * normal_sign, midpoint[1] + normal[1] * podium_depth_m * normal_sign)
    extension_m = max(_distance(vertex, point) for point in envelope.exterior.coords[:-1]) * 2.0
    inner_chamfer_line = LineString([
        (inner_midpoint[0] - chamfer_direction[0] * extension_m, inner_midpoint[1] - chamfer_direction[1] * extension_m),
        (inner_midpoint[0] + chamfer_direction[0] * extension_m, inner_midpoint[1] + chamfer_direction[1] * extension_m),
    ])
    previous_ray = LineString([vertex, (vertex[0] + previous_direction[0] * extension_m, vertex[1] + previous_direction[1] * extension_m)])
    following_ray = LineString([vertex, (vertex[0] + following_direction[0] * extension_m, vertex[1] + following_direction[1] * extension_m)])
    inner_previous_point = inner_chamfer_line.intersection(previous_ray)
    inner_following_point = inner_chamfer_line.intersection(following_ray)
    if inner_previous_point.geom_type != "Point" or inner_following_point.geom_type != "Point":
        raise PrototypeError("endpoint trapezoid inner chamfer must intersect both incident buildable edges once")
    inner_previous = (inner_previous_point.x, inner_previous_point.y)
    inner_following = (inner_following_point.x, inner_following_point.y)
    trapezoid = Polygon([outer_previous, outer_following, inner_following, inner_previous])
    return _polygonal_geometry(trapezoid.intersection(envelope), "endpoint chamfer trapezoid")


def _endpoint_yard_rectangle(
    envelope: Polygon, envelope_ring: list[tuple[float, float]], corner_index: int, side_m: float
) -> Polygon | MultiPolygon:
    """Create the internal commercial endpoint rectangle for yard treatment.

    The rectangle is anchored on the buildable corner and follows the two incident
    buildable-edge directions. In a non-orthogonal block it is the corresponding
    affine parallelogram. GEOS clips it to the valid buildable envelope.
    """
    _, rectangle, _, _ = _corner_local_geometry(envelope_ring, corner_index, side_m)
    return _polygonal_geometry(rectangle.intersection(envelope), "endpoint yard rectangle")


def _endpoint_corner_setback_m(setback_boundaries: list[dict[str, Any]], corner_index: int) -> float:
    """Return the conservative setback at a corner: max of its two incident edges."""
    if len(setback_boundaries) != 4:
        raise PrototypeError("endpoint corner setback requires four setback boundaries")
    values = [
        float(setback_boundaries[(corner_index - 1) % len(setback_boundaries)]["effective_setback_m"]),
        float(setback_boundaries[corner_index]["effective_setback_m"]),
    ]
    if any(value < 0.0 for value in values):
        raise PrototypeError("effective setback must not be negative")
    return max(values)


def _treatment_mode(control: dict[str, Any], corner_type: str, block_id: str, random_seed: int) -> tuple[str, str, float | None]:
    """Resolve a per-block corner treatment with an auditable deterministic draw.

    Explicit `chamfer` / `rectangular_plaza` values are used directly. The optional
    `random_50_50` value draws once per block and corner type from the scene seed;
    it is reproducible and does not depend on generator iteration order.
    """
    authored_modes = control.get("corner_treatment_modes") or {}
    if not isinstance(authored_modes, dict):
        raise PrototypeError(f"parcel control {control.get('id')} corner_treatment_modes must be an object")
    mode = authored_modes.get(corner_type, DEFAULT_CORNER_TREATMENT_MODE.get(corner_type, "chamfer"))
    if mode not in VALID_CORNER_TREATMENT_MODES:
        raise PrototypeError(f"corner treatment mode {mode} is invalid for {corner_type}")
    if mode != "random_50_50":
        return mode, "explicit" if corner_type in authored_modes else "default", None
    random_value = random.Random(f"{random_seed}:{block_id}:{corner_type}").random()
    return ("chamfer" if random_value < 0.5 else "rectangular_plaza"), "random_50_50", random_value


def _source_corner_wedge(
    source_ring: list[list[float]], corner_index: int, previous_endpoint: tuple[float, float], following_endpoint: tuple[float, float], rounded_block: Polygon
) -> Polygon | MultiPolygon:
    """Construct a corner wedge by perpendicular projections to pre-rounding edges.

    `previous_endpoint` and `following_endpoint` lie on the two offset buildable
    edges. Each is projected with GEOS onto its corresponding original
    `road_width_adjusted_polygon` edge, before the road corner was rounded. The
    resulting perpendicular connectors, the prototype treatment edge, and the
    clipped rounded road arc bound the public-space wedge. The rounded arc is never
    approximated by a straight source-corner connection.
    """
    corner = tuple(source_ring[corner_index])
    previous_edge = LineString([source_ring[(corner_index - 1) % 4], source_ring[corner_index]])
    following_edge = LineString([source_ring[corner_index], source_ring[(corner_index + 1) % 4]])
    previous_projection = previous_edge.interpolate(previous_edge.project(Point(previous_endpoint)))
    following_projection = following_edge.interpolate(following_edge.project(Point(following_endpoint)))
    wedge = Polygon([
        previous_endpoint,
        following_endpoint,
        (following_projection.x, following_projection.y),
        corner,
        (previous_projection.x, previous_projection.y),
    ])
    return _polygonal_geometry(wedge.intersection(rounded_block), "corner public-space wedge")


def apply_corner_treatments(
    block: dict[str, Any], envelope: Polygon, components: list[dict[str, Any]], corner_types: list[dict[str, Any]], control: dict[str, Any], random_seed: int = 0, podium_depth_m: float = RESIDENTIAL_PODIUM_DEPTH_M, land_use: str = "R", setback_boundaries: list[dict[str, Any]] | None = None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Clip prototype corners and produce auditable `block_entrance` / `yard` zones.

    Inputs are a convex four-edge buildable envelope, its source rounded block, and
    classified source corners in local projected metres. Normal corners always use a
    chamfer equal to half the active podium depth. Transit/open-plaza corners use the per-control mode or the documented
    defaults. A plaza is a local square (a rectangle in the orthogonal fixture) whose
    side is 1x/2x podium depth; it is clipped from all prototype components.

    A two-sided podium corner receives both outer and inner cuts. A one-sided endpoint
    receives only the outer cut. `block_entrance` is the rounded-block wedge outside
    the clipped footprint; plaza wedges become `yard`. Holes and multipolygons are
    supported in component geometry. Any invalid or empty required GEOS result fails.
    """
    envelope_ring = [tuple(point) for point in list(envelope.exterior.coords)[:-1]]
    rounded_block = polygon_from_ring(block["polygon"], f"rounded block {block['id']}")
    source_ring = block.get("road_width_adjusted_polygon") or []
    if len(source_ring) != 5:
        raise PrototypeError(f"block {block['id']} must have a closed four-edge road-width boundary for corner treatment")
    selected_edge_indices = {
        int(index)
        for component in components
        for index in component.get("selected_edge_indices", [])
    }
    uses_shape_topology = bool(selected_edge_indices)
    is_mall_bigbox = land_use in COMMERCIAL_LAND_USES and any(component.get("component_type") == "mall_bigbox" for component in components)
    special_corner_indices = {
        int(corner["corner_index"])
        for corner in corner_types
        if corner.get("corner_type") in {"transit_corner", "open_plaza_corner"}
    }
    working = [{**component, "geometry": deserialise_geometry(component["geometry"], f"component {component.get('component_type')}")} for component in components]
    treatments, public_zones, public_zone_geometries, endpoint_addition_candidates = [], [], [], []
    for corner in sorted(corner_types, key=lambda item: item["corner_index"]):
        index = int(corner["corner_index"])
        if index < 0 or index >= len(envelope_ring):
            raise PrototypeError(f"corner {corner['id']} index does not match buildable envelope")
        corner_type = corner["corner_type"]
        if corner_type == "normal_corner":
            treatment_mode, treatment_selection, random_value = "chamfer", "required_normal_corner", None
        else:
            treatment_mode, treatment_selection, random_value = _treatment_mode(control, corner_type, block["id"], random_seed)
        if corner_type == "normal_corner":
            size_m = podium_depth_m * NORMAL_CORNER_CHAMFER_RATIO
        elif is_mall_bigbox and corner_type in {"transit_corner", "open_plaza_corner"} and treatment_mode == "rectangular_plaza":
            size_m = 0.0
        elif corner_type == "open_plaza_corner" and treatment_mode == "rectangular_plaza":
            size_m = _open_plaza_yard_size(envelope_ring, index, podium_depth_m)
        else:
            size_m = podium_depth_m * (2.0 if corner_type == "open_plaza_corner" else 1.0)
        mall_yard_metadata: dict[str, Any] = {}
        if is_mall_bigbox and corner_type in {"transit_corner", "open_plaza_corner"} and treatment_mode == "rectangular_plaza":
            chamfer_size_m = podium_depth_m * (2.0 if corner_type == "open_plaza_corner" else 1.0)
            chamfer, _, _, _ = _corner_local_geometry(envelope_ring, index, chamfer_size_m)
            plaza, previous_direction, following_direction, mall_yard_metadata = _mall_bigbox_yard_geometry(
                envelope_ring, index, special_corner_indices
            )
            size_m = max(
                mall_yard_metadata["yard_previous_edge_size_m"],
                mall_yard_metadata["yard_following_edge_size_m"],
            )
        else:
            chamfer, plaza, previous_direction, following_direction = _corner_local_geometry(envelope_ring, index, size_m)
        cut_geometry = chamfer if treatment_mode == "chamfer" else plaza
        original_combined = unary_union([item["geometry"] for item in working])
        affected = any(item["geometry"].intersection(cut_geometry).area > EPSILON for item in working)
        outer_cut = chamfer if treatment_mode == "chamfer" else None
        inner_cut_applied = False
        endpoint_trapezoid: Polygon | MultiPolygon | None = None
        if affected:
            next_working = []
            for component in working:
                modified = component["geometry"].difference(cut_geometry)
                if modified.is_empty or modified.area <= EPSILON:
                    raise PrototypeError(f"corner treatment {corner['id']} removes component {component['component_type']} completely")
                next_working.append({**component, "geometry": _polygonal_geometry(modified, f"corner-treated {component['component_type']}")})
            working = next_working
            if treatment_mode == "chamfer":
                vertex = envelope_ring[index]
                selected_incident_edge_count = len({(index - 1) % len(envelope_ring), index}.intersection(selected_edge_indices))
                is_shape_endpoint = uses_shape_topology and selected_incident_edge_count == 1
                if corner_type in {"transit_corner", "open_plaza_corner"} and is_shape_endpoint:
                    endpoint_trapezoid = _endpoint_chamfer_trapezoid(
                        envelope, vertex, previous_direction, following_direction, size_m, podium_depth_m
                    )
                    endpoint_addition_candidates.append(endpoint_trapezoid)
            elif land_use in COMMERCIAL_LAND_USES:
                selected_incident_edge_count = len({(index - 1) % len(envelope_ring), index}.intersection(selected_edge_indices))
                is_shape_endpoint = uses_shape_topology and selected_incident_edge_count == 1
                if corner_type in {"transit_corner", "open_plaza_corner"} and is_shape_endpoint:
                    if setback_boundaries is None:
                        raise PrototypeError("commercial endpoint yard rectangle requires setback boundaries")
                    corner_setback_m = _endpoint_corner_setback_m(setback_boundaries, index)
                    rectangle_side_m = 2.0 * podium_depth_m - corner_setback_m
                    if rectangle_side_m <= EPSILON:
                        raise PrototypeError(f"commercial endpoint yard rectangle is infeasible at {corner['id']}: 2 * podium_depth_m - corner setback must be positive")
                    endpoint_addition_candidates.append(_endpoint_yard_rectangle(envelope, envelope_ring, index, rectangle_side_m))
            if treatment_mode == "chamfer":
                vertex = envelope_ring[index]
                if uses_shape_topology:
                    has_two_sided_corner = _has_two_sided_shape_corner(selected_edge_indices, index, len(envelope_ring))
                else:
                    previous_edge_length = _distance(vertex, envelope_ring[(index - 1) % len(envelope_ring)])
                    following_edge_length = _distance(vertex, envelope_ring[(index + 1) % len(envelope_ring)])
                    probe_distance = min(
                        podium_depth_m + 1.0,
                        min(previous_edge_length, following_edge_length) * 0.25,
                    )
                    probe_inset = min(1.0, podium_depth_m * 0.1)
                    previous_probe = Point(
                        vertex[0] + previous_direction[0] * probe_distance + following_direction[0] * probe_inset,
                        vertex[1] + previous_direction[1] * probe_distance + following_direction[1] * probe_inset,
                    )
                    following_probe = Point(
                        vertex[0] + following_direction[0] * probe_distance + previous_direction[0] * probe_inset,
                        vertex[1] + following_direction[1] * probe_distance + previous_direction[1] * probe_inset,
                    )
                    has_two_sided_corner = original_combined.contains(previous_probe) and original_combined.contains(following_probe)
                if has_two_sided_corner:
                    inner_cut = _inner_chamfer_buffer(envelope, original_combined, vertex, previous_direction, following_direction, size_m, podium_depth_m)
                    if inner_cut is not None:
                        working = [
                            {
                                **component,
                                "geometry": _polygonal_geometry(unary_union([component["geometry"], inner_cut]), f"inner-chamfered {component['component_type']}")
                                if component["geometry"].intersects(inner_cut) else component["geometry"],
                            }
                            for component in working
                        ]
                        inner_cut_applied = True
        if treatment_mode == "chamfer":
            treatment_vertices = list(chamfer.exterior.coords)
            previous_endpoint, following_endpoint = treatment_vertices[1], treatment_vertices[2]
            public_space_candidate = _source_corner_wedge(source_ring, index, previous_endpoint, following_endpoint, rounded_block)
        else:
            treatment_vertices = list(plaza.exterior.coords)
            previous_endpoint, following_endpoint = treatment_vertices[1], treatment_vertices[3]
            wedge = _source_corner_wedge(source_ring, index, previous_endpoint, following_endpoint, rounded_block)
            public_space_candidate = _polygonal_geometry(unary_union([plaza, wedge]), f"plaza candidate {corner['id']}")
        remaining_building = unary_union([item["geometry"] for item in working])
        zone_geometry = public_space_candidate.difference(remaining_building)
        if public_zone_geometries:
            zone_geometry = zone_geometry.difference(unary_union(public_zone_geometries))
        # Transit/open-plaza corner reservations are public yards even when their
        # footprint treatment uses a chamfer. Only normal-corner chamfers remain
        # block-entrance zones.
        zone_type = "yard" if corner_type in {"transit_corner", "open_plaza_corner"} else "block_entrance"
        if not zone_geometry.is_empty and zone_geometry.area > EPSILON:
            normalised_zone_geometry = _polygonal_geometry(zone_geometry, f"{zone_type} {corner['id']}")
            public_zones.append({
                "id": f"{zone_type}_{corner['id']}", "block_id": block["id"], "source_corner_id": corner["id"],
                "zone_type": zone_type, "corner_type": corner_type, "corner_treatment_mode": treatment_mode,
                **mall_yard_metadata,
                "geometry": serialise_geometry(normalised_zone_geometry),
            })
            public_zone_geometries.append(normalised_zone_geometry)
        treatments.append({
            "id": f"corner_treatment_{corner['id']}", "block_id": block["id"], "source_corner_id": corner["id"],
            "corner_type": corner_type, "corner_treatment_mode": treatment_mode, "cut_size_m": size_m,
            "podium_depth_m": podium_depth_m,
            "treatment_selection": treatment_selection, "random_value": round(random_value, 6) if random_value is not None else None,
            "outer_chamfer_m": size_m if treatment_mode == "chamfer" else None,
            "inner_chamfer_m": size_m if inner_cut_applied else None,
            **mall_yard_metadata,
            "affected_prototype": affected, "generated_zone_id": public_zones[-1]["id"] if public_zones and public_zones[-1]["source_corner_id"] == corner["id"] else None,
        })
    if endpoint_addition_candidates:
        reserved_public_space = unary_union(public_zone_geometries)
        for candidate in endpoint_addition_candidates:
            clipped_candidate = candidate.difference(reserved_public_space)
            if clipped_candidate.is_empty or clipped_candidate.area <= EPSILON:
                continue
            clipped_candidate = _polygonal_geometry(clipped_candidate, "public-zone-clipped endpoint trapezoid")
            working = [
                {
                    **component,
                    "geometry": _polygonal_geometry(unary_union([component["geometry"], clipped_candidate]), f"public-zone-clipped endpoint trapezoid {component['component_type']}")
                    if component["geometry"].intersects(clipped_candidate) else component["geometry"],
                }
                for component in working
            ]
    return [{**component, "geometry": serialise_geometry(component["geometry"])} for component in working], treatments, public_zones


def create_building_zone(
    envelope: Polygon, envelope_id: str, block: dict[str, Any], clipped_zones: list[dict[str, Any]], land_use: str
) -> dict[str, Any]:
    """Create an R/B `building` block zone from its buildable zone.

    The source is one valid no-hole buildable Polygon in local projected metres.
    `block_entrance` and `yard` polygons are unioned with GEOS and clipped from it;
    zones outside the envelope have no effect. Boundary touching does not count as
    remaining building area. The result may be Polygon or MultiPolygon but cannot be
    empty or invalid. Holes are preserved when produced by the robust overlay.
    """
    clip_geometries = [deserialise_geometry(item["geometry"], item["id"]) for item in clipped_zones]
    clipped_zone_ids = [item["id"] for item in clipped_zones]
    building_geometry = envelope.difference(unary_union(clip_geometries)) if clip_geometries else envelope
    building_geometry = _polygonal_geometry(building_geometry, f"building zone {block['id']}")
    return {
        "id": f"building_{block['id']}", "block_id": block["id"], "zone_type": "building", "land_use": land_use,
        "source_buildable_zone_id": envelope_id, "clipped_zone_ids": clipped_zone_ids,
        "geometry": serialise_geometry(building_geometry),
    }


def split_commercial_building_zone(
    base_building_zone: dict[str, Any], components: list[dict[str, Any]]
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Split a B building allocation by final commercial footprint coverage.

    `base_building_zone` has already excluded block-entrance and corner-yard zones.
    The robust GEOS union of final component footprints intersects it to become the
    commercial `building` zone. Its positive-area remainder becomes a `yard` zone.
    No residential zone passes through this function.
    """
    base_geometry = deserialise_geometry(base_building_zone["geometry"], base_building_zone["id"])
    component_geometries = [deserialise_geometry(component["geometry"], component["component_type"]) for component in components]
    footprint_geometry = unary_union(component_geometries)
    building_geometry = _polygonal_geometry(base_geometry.intersection(footprint_geometry), f"commercial building footprint zone {base_building_zone['block_id']}")
    building_zone = {
        **base_building_zone,
        "geometry": serialise_geometry(building_geometry),
        "source_footprint_component_types": [component["component_type"] for component in components],
    }
    yard_geometry = base_geometry.difference(building_geometry)
    if yard_geometry.is_empty or yard_geometry.area <= EPSILON:
        return building_zone, None
    yard_geometry = _polygonal_geometry(yard_geometry, f"commercial residual yard {base_building_zone['block_id']}")
    yard_zone = {
        "id": f"yard_commercial_remainder_{base_building_zone['block_id']}",
        "block_id": base_building_zone["block_id"], "zone_type": "yard", "land_use": "B",
        "zone_role": "commercial_building_remainder", "source_building_zone_id": base_building_zone["id"],
        "geometry": serialise_geometry(yard_geometry),
    }
    return building_zone, yard_zone


def _generate_footprints(mass_prototypes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Expose FirstFloorPrototype components as explicit downstream footprints.

    Each footprint geometry is copied from `first_floor_components[]` with holes
    and multipolygons preserved through GEOS validation. This is the canonical
    footprint handoff for later stretch/massing stages.
    """
    footprints = []
    for prototype in mass_prototypes:
        components = prototype.get("first_floor_components") or []
        for component_index, component in enumerate(components, start=1):
            geometry = deserialise_geometry(component["geometry"], f"{prototype['id']} component {component_index}")
            footprints.append({
                "id": f"{prototype['id']}_first_floor_component_{component_index:02d}",
                "feature_type": "PolygonFeature2D",
                "geometry_role": "canonical_first_floor_footprint_area",
                "geometry_semantics": "area_polygon_with_optional_holes",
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
                "footprint_handoff_source": "block_zone_generator.first_floor_components",
                "geometry": serialise_geometry(geometry),
            })
    return footprints


def create_street_zone(block: dict[str, Any], occupied_zones: list[dict[str, Any]]) -> dict[str, Any]:
    """Create the residual `street` block zone inside the rounded block boundary.

    The rounded block polygon is a valid local projected Polygon. All building,
    block-entrance, and yard zones for this block are unioned with GEOS and removed.
    The residual can be Polygon or MultiPolygon; holes are supported. The operation
    fails if no positive-area street remains, rather than emitting a misleading zone.
    """
    rounded_block = polygon_from_ring(block["polygon"], f"rounded block {block['id']}")
    occupied_geometries = [deserialise_geometry(item["geometry"], item["id"]) for item in occupied_zones]
    occupied = unary_union(occupied_geometries)
    street_geometry = _polygonal_geometry(rounded_block.difference(occupied), f"street zone {block['id']}")
    return {
        "id": f"street_{block['id']}", "block_id": block["id"], "zone_type": "street",
        "source_block_id": block["id"], "subtracted_zone_ids": [item["id"] for item in occupied_zones],
        "geometry": serialise_geometry(street_geometry),
    }


def _replace_zone_id_references(values: list[str], zone_id_mapping: dict[str, str]) -> list[str]:
    """Replace zone-id references after same-type zone merging, preserving order."""
    result = []
    seen = set()
    for value in values:
        mapped = zone_id_mapping.get(value, value)
        if mapped not in seen:
            result.append(mapped)
            seen.add(mapped)
    return result


def _merged_zone_record(
    block_id: str,
    zone_type: str,
    geometry: Polygon | MultiPolygon,
    source_zones: list[dict[str, Any]],
    sequence_index: int,
    force_generated_id: bool = False,
) -> dict[str, Any]:
    """Create one zone record from adjacent same-type source zones.

    Zones are merged only within one block and one final `zone_type`. Attributes that
    remain identical across all sources stay scalar. Corner-specific values that differ
    are preserved as arrays so the merge is auditable rather than silently discarding
    source identity.
    """
    source_ids = [zone["id"] for zone in source_zones]
    if len(source_ids) == 1 and not force_generated_id:
        zone_id = source_ids[0]
    else:
        zone_id = f"{zone_type}_{block_id}_merged_{sequence_index:02d}"
    result: dict[str, Any] = {
        "id": zone_id,
        "block_id": block_id,
        "zone_type": zone_type,
        "merged_from_zone_ids": source_ids,
        "geometry": serialise_geometry(geometry),
    }
    keys = sorted(set().union(*(zone.keys() for zone in source_zones)) - {"id", "block_id", "zone_type", "geometry"})
    for key in keys:
        values = [zone[key] for zone in source_zones if key in zone]
        if not values:
            continue
        if len(values) == len(source_zones) and all(value == values[0] for value in values):
            result[key] = values[0]
        else:
            result[f"{key}s" if not key.endswith("s") else f"{key}_values"] = values
    return result


def merge_adjacent_same_type_zones(
    zones: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, str], dict[str, int]]:
    """Merge touching/overlapping zones with the same `zone_type` inside each block.

    Accepted geometry is this module's Polygon2D/MultiPolygon2D in local projected
    metres. The robust GEOS union performs the final merge decision; bbox logic is
    not used. Disjoint same-type polygons remain separate output records.
    """
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for zone in zones:
        grouped.setdefault((zone["block_id"], zone["zone_type"]), []).append(zone)

    merged_zones: list[dict[str, Any]] = []
    zone_id_mapping: dict[str, str] = {}
    merge_report = {"input_zone_count": len(zones), "output_zone_count": 0, "merged_zone_count": 0}
    for block_id, zone_type in sorted(grouped):
        source_zones = grouped[(block_id, zone_type)]
        if len(source_zones) == 1:
            zone = dict(source_zones[0])
            zone.setdefault("merged_from_zone_ids", [zone["id"]])
            merged_zones.append(zone)
            zone_id_mapping[zone["id"]] = zone["id"]
            continue
        source_geometries = [
            deserialise_geometry(zone["geometry"], zone["id"])
            for zone in source_zones
        ]
        unioned = _polygonal_geometry(unary_union(source_geometries), f"merged {zone_type} zones in {block_id}")
        parts = list(unioned.geoms) if isinstance(unioned, MultiPolygon) else [unioned]
        parts = sorted(parts, key=lambda item: (round(item.centroid.x, 6), round(item.centroid.y, 6), round(item.area, 6)))
        used_zone_ids: set[str] = set()
        for index, part in enumerate(parts, start=1):
            contributors = [
                zone
                for zone, geometry in zip(source_zones, source_geometries)
                if geometry.intersection(part).area > EPSILON or geometry.touches(part)
            ]
            if not contributors:
                raise PrototypeError(f"merged {zone_type} zone in {block_id} has no source contributors")
            record = _merged_zone_record(block_id, zone_type, part, contributors, index)
            if record["id"] in used_zone_ids:
                record = _merged_zone_record(block_id, zone_type, part, contributors, index, force_generated_id=True)
            used_zone_ids.add(record["id"])
            merged_zones.append(record)
            for source in contributors:
                zone_id_mapping[source["id"]] = record["id"]
            if len(contributors) > 1:
                merge_report["merged_zone_count"] += len(contributors) - 1
    merge_report["output_zone_count"] = len(merged_zones)
    return merged_zones, zone_id_mapping, merge_report


def _apply_zone_id_mapping_to_references(
    zones: list[dict[str, Any]],
    corner_treatments: list[dict[str, Any]],
    zone_id_mapping: dict[str, str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Update auditable zone references after zone IDs are merged."""
    updated_zones = []
    for zone in zones:
        updated = dict(zone)
        if "clipped_zone_ids" in updated:
            updated["clipped_zone_ids"] = _replace_zone_id_references(updated["clipped_zone_ids"], zone_id_mapping)
        if "subtracted_zone_ids" in updated:
            updated["subtracted_zone_ids"] = _replace_zone_id_references(updated["subtracted_zone_ids"], zone_id_mapping)
        if "source_building_zone_id" in updated:
            updated["source_building_zone_id"] = zone_id_mapping.get(updated["source_building_zone_id"], updated["source_building_zone_id"])
        updated_zones.append(updated)

    updated_treatments = []
    for treatment in corner_treatments:
        updated = dict(treatment)
        if updated.get("generated_zone_id") is not None:
            updated["generated_zone_id"] = zone_id_mapping.get(updated["generated_zone_id"], updated["generated_zone_id"])
        updated_treatments.append(updated)
    return updated_zones, updated_treatments


def _corner_treatment_podium_depth(components: list[dict[str, Any]], land_use: str, input_override_m: float | None = None) -> float:
    """Resolve corner-treatment depth from generated podium component metadata.

    Shape-mode components must expose one positive `podium_depth_m`; this is the
    authoritative value for transit/open-plaza sizes and interior-chamfer placement.
    Non-shape retained B modes use the commercial default because they do not carry a
    single perimeter-podium component; R uses its residential default.
    """
    if input_override_m is not None:
        if input_override_m <= EPSILON:
            raise PrototypeError("podium_depth_m must be a positive number")
        return input_override_m
    depths = {float(component["podium_depth_m"]) for component in components if "podium_depth_m" in component}
    if len(depths) == 1:
        depth_m = depths.pop()
        if depth_m <= EPSILON:
            raise PrototypeError("component podium_depth_m must be positive")
        return depth_m
    if depths:
        raise PrototypeError("corner treatment requires exactly one podium_depth_m across shape components")
    return RESIDENTIAL_PODIUM_DEPTH_M if land_use == "R" else COMMERCIAL_PODIUM_DEPTH_M


def build_result(scene: dict[str, Any]) -> dict[str, Any]:
    block_zones = ((scene.get("generated") or {}).get("block_zones") or {})
    blocks = block_zones.get("blocks") or []
    if not blocks:
        raise PrototypeError("generated.block_zones.blocks is required")
    controls = (((scene.get("inputs") or {}).get("planning_controls") or {}).get("parcel_controls") or [])
    if not isinstance(controls, list) or not controls:
        raise PrototypeError("inputs.planning_controls.parcel_controls is required")
    corners = block_zones.get("corners") or []
    if not corners:
        raise PrototypeError("generated.block_zones.corners is required")
    corner_types = classify_corner_types(corners, ((scene.get("inputs") or {}).get("transit_nodes") or []))
    scene_seed = (scene.get("scene_info") or {}).get("random_seed", 0)
    if not isinstance(scene_seed, int):
        raise PrototypeError("scene_info.random_seed must be an integer when corner treatment randomization is used")
    envelopes, prototypes, corner_treatments, public_zones, building_zones, street_zones = [], [], [], [], [], []
    for block in blocks:
        control = _match_control(block, controls)
        land_use = control.get("land_use")
        if land_use not in VALID_FOOTPRINT_PROTOTYPE_MODES:
            raise PrototypeError(f"parcel control {control.get('id')} has unsupported land_use: {land_use}")
        mode = control.get("footprint_prototype_mode", DEFAULT_FOOTPRINT_PROTOTYPE_MODE[land_use])
        if mode in FUTURE_RESERVED_FOOTPRINT_PROTOTYPE_MODES.get(land_use, set()):
            raise PrototypeError(
                f"parcel control {control.get('id')} uses {land_use} footprint_prototype_mode {mode}, "
                "which is reserved for future development and currently disabled"
            )
        if mode not in VALID_FOOTPRINT_PROTOTYPE_MODES[land_use]:
            raise PrototypeError(f"footprint_prototype_mode {mode} is invalid for land_use {land_use}")
        envelope, setback_metadata = buildable_polygon(block, control)
        envelope_id = f"buildable_{block['id'].split('_')[-1]}"
        envelopes.append({
            "id": envelope_id, "block_id": block["id"], "parcel_control_id": control["id"],
            "polygon": serialise_geometry(envelope), "area_sqm": round(envelope.area, 3),
            "setback_boundaries": setback_metadata,
        })
        authored_podium_depth = control.get("podium_depth_m")
        if authored_podium_depth is not None:
            try:
                authored_podium_depth = float(authored_podium_depth)
            except (TypeError, ValueError) as exc:
                raise PrototypeError(f"parcel control {control.get('id')} podium_depth_m must be numeric") from exc
            if authored_podium_depth <= EPSILON:
                raise PrototypeError(f"parcel control {control.get('id')} podium_depth_m must be positive")
        initial_components = generate_prototype(envelope, land_use, mode, setback_metadata, authored_podium_depth)
        block_corner_types = [item for item in corner_types if item["block_id"] == block["id"]]
        if len(block_corner_types) != 4:
            raise PrototypeError(f"block {block['id']} must have exactly four classified corners for prototype treatment")
        treatment_podium_depth_m = _corner_treatment_podium_depth(initial_components, land_use, authored_podium_depth)
        final_components, block_treatments, block_public_zones = apply_corner_treatments(
            block, envelope, initial_components, block_corner_types, control, scene_seed, treatment_podium_depth_m, land_use, setback_metadata
        )
        corner_treatments.extend(block_treatments)
        if land_use == "R":
            building_zones.append(create_building_zone(envelope, envelope_id, block, block_public_zones, land_use))
        else:
            base_building_zone = create_building_zone(envelope, envelope_id, block, block_public_zones, land_use)
            commercial_building_zone, commercial_remainder_yard = split_commercial_building_zone(base_building_zone, final_components)
            building_zones.append(commercial_building_zone)
            if commercial_remainder_yard is not None and mode != "mall_bigbox":
                block_public_zones.append(commercial_remainder_yard)
        public_zones.extend(block_public_zones)
        block_building_zones = [item for item in building_zones if item["block_id"] == block["id"]]
        street_zones.append(create_street_zone(block, [*block_building_zones, *block_public_zones]))
        prototypes.append({
            "id": f"prototype_{block['id'].split('_')[-1]}", "block_id": block["id"],
            "buildable_zone_id": envelope_id, "parcel_control_id": control["id"],
            "land_use": land_use, "base_building_type": "residential_podium" if land_use == "R" else "commercial",
            "footprint_prototype_mode": mode, "first_floor_components": final_components,
        })
    raw_block_zones = [*building_zones, *public_zones, *street_zones]
    merged_block_zones, zone_id_mapping, merge_report = merge_adjacent_same_type_zones(raw_block_zones)
    merged_block_zones, corner_treatments = _apply_zone_id_mapping_to_references(
        merged_block_zones, corner_treatments, zone_id_mapping
    )
    building_zones = [zone for zone in merged_block_zones if zone["zone_type"] == "building"]
    public_zones = [zone for zone in merged_block_zones if zone["zone_type"] in {"block_entrance", "yard"}]
    street_zones = [zone for zone in merged_block_zones if zone["zone_type"] == "street"]
    result = dict(scene)
    generated = dict(result.get("generated") or {})
    footprints = _generate_footprints(prototypes)
    generated["block_zone_prototypes"] = {
        "corner_types": corner_types, "corner_treatments": corner_treatments, "public_zones": public_zones,
        "building_zones": building_zones, "street_zones": street_zones,
        "block_zones": merged_block_zones,
        "buildable_zones": envelopes, "mass_prototypes": prototypes, "footprints": footprints,
    }
    result["generated"] = generated
    validation = dict(result.get("validation") or {})
    validation["block_zone_generator"] = {
        "status": "valid", "corner_type_count": len(corner_types), "corner_treatment_count": len(corner_treatments),
        "public_zone_count": len(public_zones), "building_zone_count": len(building_zones),
        "street_zone_count": len(street_zones), "block_zone_count": len(building_zones) + len(public_zones) + len(street_zones),
        "buildable_zone_count": len(envelopes), "mass_prototype_count": len(prototypes),
        "footprint_count": len(footprints),
        "pre_merge_block_zone_count": merge_report["input_zone_count"],
        "merged_same_type_zone_count": merge_report["merged_zone_count"],
    }
    result["validation"] = validation
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate R/B first-floor mass prototypes")
    parser.add_argument("--input", default="../0_json/urban_scene_block_zones.json")
    parser.add_argument("--output", default="../0_json/urban_scene_block_zone_prototypes.json")
    args = parser.parse_args()
    with Path(args.input).open(encoding="utf-8") as handle:
        result = build_result(json.load(handle))
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    with Path(args.output).open("w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    report = result["validation"]["block_zone_generator"]
    print(f"[Done] buildable_zones={report['buildable_zone_count']} prototypes={report['mass_prototype_count']}")


if __name__ == "__main__":
    main()
