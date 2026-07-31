#!/usr/bin/env python3
"""Generate a robot training catalog from region-labeled USD.

V0 intentionally uses region-only task authoring. Region semantics can come from
``simworld:region_label`` custom attributes or from prim names such as
``region_open_street_001``. The generator infers simple start/goal pairs from
region geometry so block authors do not need to hand-name endpoints or task
anchors. Multi-region tasks are generated from an inferred connectivity graph so
cross-level regions are not connected unless a vertical connector such as stairs
is present.
"""

from __future__ import annotations

import argparse
import heapq
import json
import math
import sys
from collections import Counter, defaultdict, deque
from functools import lru_cache
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


SCHEMA_VERSION = "simworld.training_catalog.v0"
GENERATOR_NAME = "scripts/generate_training_catalog_from_usd.py"
GENERATOR_VERSION = "0.2.2"
DEFAULT_ROBOT_TYPE = "GO2"
DEFAULT_PREVIEW_MAX_GRAPH_REGIONS = 4
DEFAULT_SAMPLE_COUNT = 512
XY_ADJACENCY_TOLERANCE_M = 0.25
FLAT_Z_TOLERANCE_M = 0.35
ROUTE_CLEARANCE_M = 0.75
ROUTE_INSIDE_TOLERANCE_M = 0.03
ROUTE_SEGMENT_SAMPLE_SPACING_M = 0.25
ROUTE_CORNER_SMOOTH_M = 0.75
MIN_ROUTE_CORNER_ANGLE_DEG = 35.0
MAX_UNLABELED_NON_BRIDGE_M = 0.05
ENTRANCE_BRIDGE_TOLERANCE_M = 2.0

STREET_REGION_LABELS = {
    "open_street",
    "covered_street",
    "arcade_street",
    "corridor_walkway",
}

VERTICAL_CONNECTOR_LABELS = {
    "stairs_area",
    "ramp_area",
}

ENTRANCE_REGION_LABELS = {
    "entrance",
}

ENTRANCE_BRIDGE_TARGET_LABELS = {
    *STREET_REGION_LABELS,
    "plaza",
    "indoor_area",
    "outdoor_area",
}

SUPPORTED_REGION_LABELS = {
    *STREET_REGION_LABELS,
    *VERTICAL_CONNECTOR_LABELS,
    *ENTRANCE_REGION_LABELS,
    "plaza",
    "indoor_area",
    "outdoor_area",
}


@dataclass(frozen=True)
class Region:
    region_id: str
    label: str
    prim_path: str
    mesh_path: str
    points: tuple[tuple[float, float, float], ...]
    polygons: tuple[tuple[tuple[float, float, float], ...], ...] = ()
    block_id: str | None = None
    label_source: str = "simworld:region_label"

    @property
    def bbox_min(self) -> tuple[float, float, float]:
        return tuple(min(point[i] for point in self.points) for i in range(3))  # type: ignore[return-value]

    @property
    def bbox_max(self) -> tuple[float, float, float]:
        return tuple(max(point[i] for point in self.points) for i in range(3))  # type: ignore[return-value]

    @property
    def centroid(self) -> tuple[float, float, float]:
        if self.polygons:
            polygon = max(self.polygons, key=lambda item: abs(_polygon_area_xy(item)))
            count = len(polygon)
            return tuple(sum(point[i] for point in polygon) / count for i in range(3))  # type: ignore[return-value]
        count = len(self.points)
        return tuple(sum(point[i] for point in self.points) / count for i in range(3))  # type: ignore[return-value]

    @property
    def dimensions(self) -> tuple[float, float, float]:
        mins = self.bbox_min
        maxs = self.bbox_max
        return tuple(maxs[i] - mins[i] for i in range(3))  # type: ignore[return-value]

    @property
    def center_z(self) -> float:
        return self.centroid[2]

    @property
    def is_vertical_connector(self) -> bool:
        return self.label in VERTICAL_CONNECTOR_LABELS


@dataclass(frozen=True)
class RegionEdge:
    a: Region
    b: Region
    reason: str
    connection_point: tuple[float, float, float]


@dataclass(frozen=True)
class ConnectivityGraph:
    adjacency: dict[str, list[str]]
    edges: dict[tuple[str, str], RegionEdge]
    regions_by_id: dict[str, Region]


def _argv_after_blender_separator(argv: list[str]) -> list[str]:
    if "--" in argv:
        return argv[argv.index("--") + 1 :]
    return argv[1:]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate a V0 robot training catalog from region-labeled USD.",
    )
    parser.add_argument("--scene-usd", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--robot-type", default=DEFAULT_ROBOT_TYPE)
    parser.add_argument(
        "--planner-mode",
        choices=("preview", "coverage", "sampling"),
        default="preview",
        help="Path catalog mode: preview is compact, coverage enumerates all simple region paths, sampling samples coverage.",
    )
    parser.add_argument(
        "--max-graph-regions",
        default=None,
        type=int,
        help="Override max region count for graph paths. Defaults by planner mode.",
    )
    parser.add_argument(
        "--sample-count",
        default=DEFAULT_SAMPLE_COUNT,
        type=int,
        help="Approximate graph-path sample count for planner-mode=sampling; atomic paths are always kept.",
    )
    parser.add_argument(
        "--infer-label-from-name",
        action="store_true",
        default=True,
        help="Infer labels from prim names like region_open_street_001; enabled by default.",
    )
    parser.add_argument(
        "--no-infer-label-from-name",
        dest="infer_label_from_name",
        action="store_false",
        help="Only read simworld:region_label attributes.",
    )
    parser.add_argument("--indent", default=2, type=int)
    return parser.parse_args(_argv_after_blender_separator(sys.argv) if argv is None else argv)


def _rounded_point(point: Iterable[float]) -> list[float]:
    return [round(float(value), 4) for value in point]


def _distance(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def _path_length(points: list[tuple[float, float, float]]) -> float:
    return sum(_distance(a, b) for a, b in zip(points, points[1:]))


def _xy(point: tuple[float, float, float]) -> tuple[float, float]:
    return point[0], point[1]


def _polygon_area_xy(polygon: tuple[tuple[float, float, float], ...]) -> float:
    if len(polygon) < 3:
        return 0.0
    area = 0.0
    for a, b in zip(polygon, (*polygon[1:], polygon[0])):
        area += a[0] * b[1] - b[0] * a[1]
    return area * 0.5


def _mesh_face_polygons(
    points: tuple[tuple[float, float, float], ...],
    face_counts: list[int],
    face_indices: list[int],
) -> tuple[tuple[tuple[float, float, float], ...], ...]:
    polygons: list[tuple[tuple[float, float, float], ...]] = []
    cursor = 0
    for count in face_counts:
        indices = face_indices[cursor : cursor + count]
        cursor += count
        if count < 3 or len(indices) != count:
            continue
        if any(index < 0 or index >= len(points) for index in indices):
            continue
        polygon = tuple(points[index] for index in indices)
        if abs(_polygon_area_xy(polygon)) > 1e-8:
            polygons.append(polygon)
    if not polygons and len(points) >= 3:
        polygons.append(points)
    return tuple(polygons)


def _major_xy_axis(region: Region) -> int:
    dims = region.dimensions
    return 0 if dims[0] >= dims[1] else 1


def _average_point(points: Iterable[tuple[float, float, float]]) -> tuple[float, float, float]:
    items = list(points)
    count = len(items)
    return tuple(sum(point[i] for point in items) / count for i in range(3))  # type: ignore[return-value]


def _edge_center(region: Region, axis: int, side: str) -> tuple[float, float, float]:
    target = region.bbox_min[axis] if side == "min" else region.bbox_max[axis]
    candidates: list[tuple[float, float, tuple[float, float, float]]] = []
    for polygon in region.polygons or (region.points,):
        nearest_distance = min(abs(point[axis] - target) for point in polygon)
        edge_points = [
            point for point in polygon if abs(abs(point[axis] - target) - nearest_distance) < 1e-6
        ]
        if not edge_points:
            continue
        candidates.append((nearest_distance, -abs(_polygon_area_xy(polygon)), _average_point(edge_points)))
    if candidates:
        candidates.sort(key=lambda item: (item[0], item[1]))
        return candidates[0][2]

    nearest_distance = min(abs(point[axis] - target) for point in region.points)
    edge_points = [
        point for point in region.points if abs(abs(point[axis] - target) - nearest_distance) < 1e-6
    ]
    return _average_point(edge_points)


def _axis_endpoint_pair(region: Region, axis: int | None = None) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    selected_axis = _major_xy_axis(region) if axis is None else axis
    return (
        _safe_region_point(region, _edge_center(region, selected_axis, "min")),
        _safe_region_point(region, _edge_center(region, selected_axis, "max")),
    )


def _height_endpoint_pair(region: Region) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    min_z = region.bbox_min[2]
    max_z = region.bbox_max[2]
    low_points = [point for point in region.points if abs(point[2] - min_z) < 1e-6]
    high_points = [point for point in region.points if abs(point[2] - max_z) < 1e-6]

    def average(points: list[tuple[float, float, float]]) -> tuple[float, float, float]:
        count = len(points)
        return tuple(sum(point[i] for point in points) / count for i in range(3))  # type: ignore[return-value]

    return average(low_points), average(high_points)


def _make_path(
    *,
    path_id: str,
    robot_type: str,
    task_family: str,
    task_subtype: str,
    difficulty: str,
    points: list[tuple[float, float, float]],
    source_regions: list[Region],
    tags: list[str],
    constraints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    merged_constraints = {
        "authoring_mode": "region_only",
        "route_kind": "region_face_graph",
        "waypoint_source": "mesh_face_graph_inset",
        "route_clearance_m": ROUTE_CLEARANCE_M,
        "route_segment_sample_spacing_m": ROUTE_SEGMENT_SAMPLE_SPACING_M,
    }
    if constraints:
        merged_constraints.update(constraints)
    allowed_unlabeled_distance = float(
        merged_constraints.get("allowed_unlabeled_distance_m", MAX_UNLABELED_NON_BRIDGE_M)
    )
    points = _soften_route_corners(points, source_regions, allowed_unlabeled_distance)
    merged_constraints.update(
        {
            "corner_smoothing_m": ROUTE_CORNER_SMOOTH_M,
            "min_corner_angle_deg": MIN_ROUTE_CORNER_ANGLE_DEG,
        }
    )
    return {
        "path_id": path_id,
        "robot_type": robot_type,
        "task_family": task_family,
        "task_subtype": task_subtype,
        "difficulty": difficulty,
        "start": _rounded_point(points[0]),
        "goal": _rounded_point(points[-1]),
        "waypoints": [_rounded_point(point) for point in points],
        "expected_length_m": round(_path_length(points), 4),
        "source_regions": [region.region_id for region in source_regions],
        "tags": tags,
        "constraints": merged_constraints,
    }


def _path_id(robot_type: str, task_family: str, task_subtype: str, index: int) -> str:
    clean_robot = robot_type.lower()
    clean_subtype = "_".join(part for part in task_subtype.lower().split("_") if part)
    return f"{clean_robot}_{task_family}_{clean_subtype}_{index:03d}"


def _load_pxr_modules() -> tuple[Any, Any, Any, Any]:
    try:
        from pxr import Gf, Usd, UsdGeom  # type: ignore
    except ImportError as exc:
        raise ImportError(
            "OpenUSD Python bindings are required. Run this with Blender, e.g. "
            "`blender --background --python scripts/generate_training_catalog_from_usd.py -- ...`."
        ) from exc
    return Gf, Usd, UsdGeom, Usd.TimeCode.Default()


def _first_mesh_descendant(Usd: Any, prim: Any) -> Any | None:
    if prim.GetTypeName() == "Mesh":
        return prim
    for child in Usd.PrimRange(prim):
        if child.GetPath() == prim.GetPath():
            continue
        if child.GetTypeName() == "Mesh":
            return child
    return None


def _label_from_region_name(name: str) -> str | None:
    lower_name = name.lower()
    if not lower_name.startswith("region_"):
        return None
    suffix = lower_name.removeprefix("region_")
    for label in sorted(SUPPORTED_REGION_LABELS, key=len, reverse=True):
        if suffix == label or suffix.startswith(f"{label}_"):
            return label
    return None


def read_regions_from_usd(scene_usd: Path, *, infer_label_from_name: bool = True) -> list[Region]:
    Gf, Usd, UsdGeom, time_code = _load_pxr_modules()
    stage = Usd.Stage.Open(str(scene_usd))
    if stage is None:
        raise RuntimeError(f"Failed to open USD stage: {scene_usd}")

    xform_cache = UsdGeom.XformCache(time_code)
    raw_regions: list[
        tuple[
            str,
            str,
            str,
            tuple[tuple[float, float, float], ...],
            tuple[tuple[tuple[float, float, float], ...], ...],
            str | None,
            str,
        ]
    ] = []
    for prim in stage.Traverse():
        label_attr = prim.GetAttribute("simworld:region_label")
        label = label_attr.Get() if label_attr else None
        label_source = "simworld:region_label"
        if not label and infer_label_from_name:
            label = _label_from_region_name(prim.GetName())
            label_source = "prim_name"
        if not label:
            continue
        mesh_prim = _first_mesh_descendant(Usd, prim)
        if mesh_prim is None:
            continue
        mesh = UsdGeom.Mesh(mesh_prim)
        raw_points = mesh.GetPointsAttr().Get() or []
        if not raw_points:
            continue
        world_matrix = xform_cache.GetLocalToWorldTransform(mesh_prim)
        points = tuple(
            tuple(float(value) for value in world_matrix.Transform(Gf.Vec3d(point[0], point[1], point[2])))
            for point in raw_points
        )
        face_counts = [int(value) for value in (mesh.GetFaceVertexCountsAttr().Get() or [])]
        face_indices = [int(value) for value in (mesh.GetFaceVertexIndicesAttr().Get() or [])]
        polygons = _mesh_face_polygons(points, face_counts, face_indices)
        block_attr = prim.GetAttribute("simworld:block_id")
        block_id = block_attr.Get() if block_attr else None
        raw_regions.append(
            (str(label), str(prim.GetPath()), str(mesh_prim.GetPath()), points, polygons, block_id, label_source)
        )

    raw_regions.sort(key=lambda item: (item[0], item[1]))
    counters: defaultdict[str, int] = defaultdict(int)
    regions: list[Region] = []
    for label, prim_path, mesh_path, points, polygons, block_id, label_source in raw_regions:
        counters[label] += 1
        region_id = f"{label}_{counters[label]:02d}"
        regions.append(
            Region(
                region_id=region_id,
                label=label,
                prim_path=prim_path,
                mesh_path=mesh_path,
                points=points,
                polygons=polygons,
                block_id=block_id,
                label_source=label_source,
            )
        )
    return regions


def _regions_by_label(regions: list[Region]) -> dict[str, list[Region]]:
    grouped: defaultdict[str, list[Region]] = defaultdict(list)
    for region in regions:
        grouped[region.label].append(region)
    return dict(grouped)


def _polygon_bounds_xy(
    polygon: tuple[tuple[float, float, float], ...]
) -> tuple[float, float, float, float]:
    xs = [point[0] for point in polygon]
    ys = [point[1] for point in polygon]
    return min(xs), min(ys), max(xs), max(ys)


def _bounds_gap_xy(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> tuple[float, float]:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    gap_x = max(0.0, bx0 - ax1, ax0 - bx1)
    gap_y = max(0.0, by0 - ay1, ay0 - by1)
    return gap_x, gap_y


def _point_on_segment_xy(
    point: tuple[float, float],
    a: tuple[float, float],
    b: tuple[float, float],
    tolerance_m: float,
) -> bool:
    cross = abs((point[1] - a[1]) * (b[0] - a[0]) - (point[0] - a[0]) * (b[1] - a[1]))
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    if length <= 1e-9:
        return math.hypot(point[0] - a[0], point[1] - a[1]) <= tolerance_m
    if cross / length > tolerance_m:
        return False
    return (
        min(a[0], b[0]) - tolerance_m <= point[0] <= max(a[0], b[0]) + tolerance_m
        and min(a[1], b[1]) - tolerance_m <= point[1] <= max(a[1], b[1]) + tolerance_m
    )


def _point_in_polygon_xy(
    point: tuple[float, float],
    polygon: tuple[tuple[float, float, float], ...],
    tolerance_m: float,
) -> bool:
    vertices = [_xy(item) for item in polygon]
    for a, b in zip(vertices, (*vertices[1:], vertices[0])):
        if _point_on_segment_xy(point, a, b, tolerance_m):
            return True

    inside = False
    x, y = point
    for a, b in zip(vertices, (*vertices[1:], vertices[0])):
        xi, yi = a
        xj, yj = b
        crosses = (yi > y) != (yj > y)
        if crosses:
            x_at_y = (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi
            if x <= x_at_y + tolerance_m:
                inside = not inside
    return inside


def _orientation_xy(
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _segments_intersect_xy(
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
    d: tuple[float, float],
    tolerance_m: float,
) -> bool:
    o1 = _orientation_xy(a, b, c)
    o2 = _orientation_xy(a, b, d)
    o3 = _orientation_xy(c, d, a)
    o4 = _orientation_xy(c, d, b)
    if o1 * o2 < 0 and o3 * o4 < 0:
        return True
    return any(
        (
            abs(o1) <= tolerance_m and _point_on_segment_xy(c, a, b, tolerance_m),
            abs(o2) <= tolerance_m and _point_on_segment_xy(d, a, b, tolerance_m),
            abs(o3) <= tolerance_m and _point_on_segment_xy(a, c, d, tolerance_m),
            abs(o4) <= tolerance_m and _point_on_segment_xy(b, c, d, tolerance_m),
        )
    )


def _closest_point_on_segment_xy(
    point: tuple[float, float],
    a: tuple[float, float],
    b: tuple[float, float],
) -> tuple[float, float]:
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    denom = dx * dx + dy * dy
    if denom <= 1e-12:
        return a
    t = ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / denom
    t = max(0.0, min(1.0, t))
    return a[0] + t * dx, a[1] + t * dy


def _segment_distance_contact_xy(
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
    d: tuple[float, float],
) -> tuple[float, tuple[float, float]]:
    candidates: list[tuple[float, tuple[float, float]]] = []
    for point, s0, s1 in ((a, c, d), (b, c, d), (c, a, b), (d, a, b)):
        closest = _closest_point_on_segment_xy(point, s0, s1)
        midpoint = ((point[0] + closest[0]) * 0.5, (point[1] + closest[1]) * 0.5)
        candidates.append((math.hypot(point[0] - closest[0], point[1] - closest[1]), midpoint))
    return min(candidates, key=lambda item: item[0])


def _polygon_contact_xy(
    a: tuple[tuple[float, float, float], ...],
    b: tuple[tuple[float, float, float], ...],
    tolerance_m: float,
) -> tuple[bool, tuple[float, float]]:
    gap_x, gap_y = _bounds_gap_xy(_polygon_bounds_xy(a), _polygon_bounds_xy(b))
    if gap_x > tolerance_m or gap_y > tolerance_m:
        return False, (0.0, 0.0)

    contact_points: list[tuple[float, float]] = []
    for point in a:
        xy = _xy(point)
        if _point_in_polygon_xy(xy, b, tolerance_m):
            contact_points.append(xy)
    for point in b:
        xy = _xy(point)
        if _point_in_polygon_xy(xy, a, tolerance_m):
            contact_points.append(xy)

    a_vertices = [_xy(point) for point in a]
    b_vertices = [_xy(point) for point in b]
    best_distance = float("inf")
    best_point = (0.0, 0.0)
    for a0, a1 in zip(a_vertices, (*a_vertices[1:], a_vertices[0])):
        for b0, b1 in zip(b_vertices, (*b_vertices[1:], b_vertices[0])):
            if _segments_intersect_xy(a0, a1, b0, b1, tolerance_m):
                distance, point = _segment_distance_contact_xy(a0, a1, b0, b1)
                contact_points.append(point)
                best_distance = min(best_distance, distance)
                best_point = point
                continue
            distance, point = _segment_distance_contact_xy(a0, a1, b0, b1)
            if distance < best_distance:
                best_distance = distance
                best_point = point

    if contact_points:
        count = len(contact_points)
        return True, (
            sum(point[0] for point in contact_points) / count,
            sum(point[1] for point in contact_points) / count,
        )
    if best_distance <= tolerance_m:
        return True, best_point
    return False, (0.0, 0.0)


def _polygon_distance_contact_xy(
    a: tuple[tuple[float, float, float], ...],
    b: tuple[tuple[float, float, float], ...],
) -> tuple[float, tuple[float, float]]:
    connected, point = _polygon_contact_xy(a, b, XY_ADJACENCY_TOLERANCE_M)
    if connected:
        return 0.0, point

    a_vertices = [_xy(item) for item in a]
    b_vertices = [_xy(item) for item in b]
    best_distance = float("inf")
    best_point = (0.0, 0.0)
    for a0, a1 in zip(a_vertices, (*a_vertices[1:], a_vertices[0])):
        for b0, b1 in zip(b_vertices, (*b_vertices[1:], b_vertices[0])):
            distance, point = _segment_distance_contact_xy(a0, a1, b0, b1)
            if distance < best_distance:
                best_distance = distance
                best_point = point
    return best_distance, best_point


def _xy_adjacency(a: Region, b: Region, tolerance_m: float = XY_ADJACENCY_TOLERANCE_M) -> tuple[bool, tuple[float, float]]:
    best_contact: tuple[float, float] | None = None
    best_score = float("inf")
    for a_polygon in a.polygons:
        for b_polygon in b.polygons:
            connected, point_xy = _polygon_contact_xy(a_polygon, b_polygon, tolerance_m)
            if not connected:
                continue
            ax0, ay0, ax1, ay1 = _polygon_bounds_xy(a_polygon)
            bx0, by0, bx1, by1 = _polygon_bounds_xy(b_polygon)
            score = max(0.0, bx0 - ax1, ax0 - bx1) + max(0.0, by0 - ay1, ay0 - by1)
            if score < best_score:
                best_score = score
                best_contact = point_xy
    if best_contact is None:
        return False, (0.0, 0.0)
    return True, best_contact


def _xy_nearest_contact(
    a: Region,
    b: Region,
    max_distance_m: float,
) -> tuple[float, tuple[float, float]] | None:
    best: tuple[float, tuple[float, float]] | None = None
    for a_polygon in a.polygons or (a.points,):
        for b_polygon in b.polygons or (b.points,):
            gap_x, gap_y = _bounds_gap_xy(_polygon_bounds_xy(a_polygon), _polygon_bounds_xy(b_polygon))
            if math.hypot(gap_x, gap_y) > max_distance_m:
                continue
            distance, point_xy = _polygon_distance_contact_xy(a_polygon, b_polygon)
            if distance > max_distance_m:
                continue
            if best is None or distance < best[0]:
                best = (distance, point_xy)
    return best


def _entrance_bridge_roles(a: Region, b: Region) -> tuple[Region, Region] | None:
    if a.label in ENTRANCE_REGION_LABELS and b.label in ENTRANCE_BRIDGE_TARGET_LABELS:
        return a, b
    if b.label in ENTRANCE_REGION_LABELS and a.label in ENTRANCE_BRIDGE_TARGET_LABELS:
        return b, a
    return None


def _polygon_z_at_xy(
    polygon: tuple[tuple[float, float, float], ...],
    xy: tuple[float, float],
) -> float:
    if len(polygon) < 3:
        return _average_point(polygon)[2]
    p0 = polygon[0]
    for index in range(1, len(polygon) - 1):
        p1 = polygon[index]
        p2 = polygon[index + 1]
        ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        if abs(nz) > 1e-9:
            return p0[2] - (nx * (xy[0] - p0[0]) + ny * (xy[1] - p0[1])) / nz
    return _average_point(polygon)[2]


@lru_cache(maxsize=4096)
def _safe_polygon_center(
    polygon: tuple[tuple[float, float, float], ...]
) -> tuple[float, float, float]:
    if len(polygon) < 3:
        return _average_point(polygon)

    min_x, min_y, max_x, max_y = _polygon_bounds_xy(polygon)
    span_x = max_x - min_x
    span_y = max_y - min_y
    if span_x <= 1e-6 or span_y <= 1e-6:
        return _average_point(polygon)

    candidates: list[tuple[float, float, float]] = []
    average = _average_point(polygon)
    average_xy = _xy(average)
    if _point_in_polygon_xy(average_xy, polygon, ROUTE_INSIDE_TOLERANCE_M):
        candidates.append((_point_to_polygon_boundary_distance_xy(average_xy, polygon), average[0], average[1]))

    grid_steps = 13
    for x_index in range(grid_steps):
        x = min_x + span_x * x_index / (grid_steps - 1)
        for y_index in range(grid_steps):
            y = min_y + span_y * y_index / (grid_steps - 1)
            xy = (x, y)
            if not _point_in_polygon_xy(xy, polygon, ROUTE_INSIDE_TOLERANCE_M):
                continue
            candidates.append((_point_to_polygon_boundary_distance_xy(xy, polygon), x, y))

    if not candidates:
        return _average_point(polygon)

    _, x, y = max(candidates, key=lambda item: (item[0], -abs(item[1] - average[0]) - abs(item[2] - average[1])))
    return (x, y, _polygon_z_at_xy(polygon, (x, y)))


def _safe_point_in_polygon_toward_center(
    polygon: tuple[tuple[float, float, float], ...],
    point: tuple[float, float, float],
    clearance_m: float = ROUTE_CLEARANCE_M,
) -> tuple[float, float, float]:
    safe_center = _safe_polygon_center(polygon)
    safe_xy = _xy(safe_center)
    safe_clearance = _point_to_polygon_boundary_distance_xy(safe_xy, polygon)
    desired_clearance = min(clearance_m, safe_clearance * 0.7)
    point_xy = _xy(point)

    if (
        _point_in_polygon_xy(point_xy, polygon, ROUTE_INSIDE_TOLERANCE_M)
        and _point_to_polygon_boundary_distance_xy(point_xy, polygon) >= desired_clearance
    ):
        return (point[0], point[1], _polygon_z_at_xy(polygon, point_xy))

    candidates: list[tuple[float, float, float, float]] = []
    for step in range(1, 25):
        t = step / 24
        x = point[0] + (safe_center[0] - point[0]) * t
        y = point[1] + (safe_center[1] - point[1]) * t
        xy = (x, y)
        if not _point_in_polygon_xy(xy, polygon, ROUTE_INSIDE_TOLERANCE_M):
            continue
        boundary_distance = _point_to_polygon_boundary_distance_xy(xy, polygon)
        candidates.append((boundary_distance, -t, x, y))
        if boundary_distance >= desired_clearance:
            return (x, y, _polygon_z_at_xy(polygon, xy))

    if candidates:
        _, _, x, y = max(candidates, key=lambda item: (item[0], item[1]))
        return (x, y, _polygon_z_at_xy(polygon, (x, y)))
    return safe_center


def _safe_region_point(
    region: Region,
    point: tuple[float, float, float],
    clearance_m: float = ROUTE_CLEARANCE_M,
) -> tuple[float, float, float]:
    polygons = region.polygons or (region.points,)
    if not polygons:
        return point
    face_index = _face_index_for_point(region, point)
    return _safe_point_in_polygon_toward_center(polygons[face_index], point, clearance_m)


def _region_navigation_center(region: Region) -> tuple[float, float, float]:
    polygons = region.polygons or (region.points,)
    if not polygons:
        return region.centroid
    polygon = max(polygons, key=lambda item: abs(_polygon_area_xy(item)))
    return _safe_polygon_center(polygon)


def _polygon_contact_point3(
    a: tuple[tuple[float, float, float], ...],
    b: tuple[tuple[float, float, float], ...],
    xy: tuple[float, float],
) -> tuple[float, float, float]:
    return (xy[0], xy[1], (_polygon_z_at_xy(a, xy) + _polygon_z_at_xy(b, xy)) * 0.5)


def _polygon_center(polygon: tuple[tuple[float, float, float], ...]) -> tuple[float, float, float]:
    return _average_point(polygon)


def _point_to_segment_distance_xy(
    point: tuple[float, float],
    a: tuple[float, float],
    b: tuple[float, float],
) -> float:
    closest = _closest_point_on_segment_xy(point, a, b)
    return math.hypot(point[0] - closest[0], point[1] - closest[1])


def _point_to_polygon_distance_xy(
    point: tuple[float, float],
    polygon: tuple[tuple[float, float, float], ...],
) -> float:
    if _point_in_polygon_xy(point, polygon, XY_ADJACENCY_TOLERANCE_M):
        return 0.0
    vertices = [_xy(item) for item in polygon]
    return min(
        _point_to_segment_distance_xy(point, a, b)
        for a, b in zip(vertices, (*vertices[1:], vertices[0]))
    )


def _point_to_polygon_boundary_distance_xy(
    point: tuple[float, float],
    polygon: tuple[tuple[float, float, float], ...],
) -> float:
    vertices = [_xy(item) for item in polygon]
    return min(
        _point_to_segment_distance_xy(point, a, b)
        for a, b in zip(vertices, (*vertices[1:], vertices[0]))
    )


def _face_index_for_point(region: Region, point: tuple[float, float, float]) -> int:
    polygons = region.polygons or (region.points,)
    xy = _xy(point)
    ranked = [
        (_point_to_polygon_distance_xy(xy, polygon), -abs(_polygon_area_xy(polygon)), index)
        for index, polygon in enumerate(polygons)
    ]
    ranked.sort()
    return ranked[0][2]


@lru_cache(maxsize=4096)
def _region_face_adjacency(region: Region) -> dict[int, list[tuple[int, tuple[float, float, float]]]]:
    polygons = region.polygons or (region.points,)
    adjacency: dict[int, list[tuple[int, tuple[float, float, float]]]] = {index: [] for index in range(len(polygons))}
    for index, a in enumerate(polygons):
        for other_index, b in enumerate(polygons[index + 1 :], start=index + 1):
            connected, xy = _polygon_contact_xy(a, b, XY_ADJACENCY_TOLERANCE_M)
            if not connected:
                continue
            point = _polygon_contact_point3(a, b, xy)
            adjacency[index].append((other_index, point))
            adjacency[other_index].append((index, point))
    return adjacency


def _dedupe_route_points(
    points: list[tuple[float, float, float]],
) -> list[tuple[float, float, float]]:
    deduped: list[tuple[float, float, float]] = []
    for point in points:
        if deduped and _distance(deduped[-1], point) < 1e-5:
            continue
        deduped.append(point)
    return deduped


def _shortest_face_path(
    adjacency: dict[int, list[tuple[int, tuple[float, float, float]]]],
    start: int,
    goal: int,
) -> list[int] | None:
    queue: deque[list[int]] = deque([[start]])
    seen = {start}
    while queue:
        path = queue.popleft()
        current = path[-1]
        if current == goal:
            return path
        for neighbor, _ in adjacency.get(current, []):
            if neighbor in seen:
                continue
            seen.add(neighbor)
            queue.append([*path, neighbor])
    return None


def _face_transition_point(
    adjacency: dict[int, list[tuple[int, tuple[float, float, float]]]],
    a: int,
    b: int,
) -> tuple[float, float, float]:
    for neighbor, point in adjacency.get(a, []):
        if neighbor == b:
            return point
    raise KeyError((a, b))


def _add_unique_route_node(
    nodes: list[tuple[float, float, float]],
    point: tuple[float, float, float],
) -> None:
    key = (round(point[0], 3), round(point[1], 3), round(point[2], 3))
    for existing in nodes:
        if (round(existing[0], 3), round(existing[1], 3), round(existing[2], 3)) == key:
            return
    nodes.append(point)


@lru_cache(maxsize=32768)
def _visibility_candidate_points(
    region: Region,
    start: tuple[float, float, float],
    goal: tuple[float, float, float],
) -> tuple[tuple[float, float, float], ...]:
    polygons = region.polygons or (region.points,)
    nodes: list[tuple[float, float, float]] = []
    _add_unique_route_node(nodes, start)
    _add_unique_route_node(nodes, goal)

    for polygon in polygons:
        _add_unique_route_node(nodes, _safe_polygon_center(polygon))
        for vertex in polygon:
            inset = _safe_point_in_polygon_toward_center(
                polygon,
                vertex,
                clearance_m=min(ROUTE_CLEARANCE_M * 0.55, 0.45),
            )
            _add_unique_route_node(nodes, inset)

    for contacts in _region_face_adjacency(region).values():
        for _, point in contacts:
            _add_unique_route_node(
                nodes,
                _safe_region_point(region, point, clearance_m=min(ROUTE_CLEARANCE_M * 0.55, 0.45)),
            )

    return tuple(nodes)


def _visibility_route_in_region(
    region: Region,
    start: tuple[float, float, float],
    goal: tuple[float, float, float],
) -> list[tuple[float, float, float]] | None:
    nodes = _visibility_candidate_points(region, start, goal)
    if len(nodes) < 2:
        return None

    adjacency: list[list[tuple[int, float]]] = [[] for _ in nodes]
    for index, point in enumerate(nodes):
        for other_index in range(index + 1, len(nodes)):
            other = nodes[other_index]
            if not _segment_within_region(region, point, other):
                continue
            distance = _distance(point, other)
            adjacency[index].append((other_index, distance))
            adjacency[other_index].append((index, distance))

    distances = [float("inf")] * len(nodes)
    previous: list[int | None] = [None] * len(nodes)
    distances[0] = 0.0
    queue: list[tuple[float, int]] = [(0.0, 0)]
    while queue:
        distance, index = heapq.heappop(queue)
        if distance > distances[index]:
            continue
        if index == 1:
            break
        for neighbor, edge_distance in adjacency[index]:
            next_distance = distance + edge_distance
            if next_distance >= distances[neighbor]:
                continue
            distances[neighbor] = next_distance
            previous[neighbor] = index
            heapq.heappush(queue, (next_distance, neighbor))

    if not math.isfinite(distances[1]):
        return None

    indexes: list[int] = []
    cursor: int | None = 1
    while cursor is not None:
        indexes.append(cursor)
        cursor = previous[cursor]
    indexes.reverse()
    return _dedupe_route_points([nodes[index] for index in indexes])


def _point_in_region_xy(
    region: Region,
    point: tuple[float, float],
    tolerance_m: float = XY_ADJACENCY_TOLERANCE_M,
) -> bool:
    return any(_point_in_polygon_xy(point, polygon, tolerance_m) for polygon in region.polygons or (region.points,))


def _segment_within_region(
    region: Region,
    start: tuple[float, float, float],
    goal: tuple[float, float, float],
) -> bool:
    xy_distance = math.hypot(goal[0] - start[0], goal[1] - start[1])
    sample_count = max(2, min(384, math.ceil(xy_distance / ROUTE_SEGMENT_SAMPLE_SPACING_M)))
    for index in range(sample_count + 1):
        t = index / sample_count
        point = (start[0] + (goal[0] - start[0]) * t, start[1] + (goal[1] - start[1]) * t)
        if not _point_in_region_xy(region, point, ROUTE_INSIDE_TOLERANCE_M):
            return False
    return True


def _point_in_region_union_xy(
    regions: list[Region],
    point: tuple[float, float],
    tolerance_m: float = ROUTE_INSIDE_TOLERANCE_M,
) -> bool:
    return any(_point_in_region_xy(region, point, tolerance_m) for region in regions)


def _route_unlabeled_distance_m(
    route: list[tuple[float, float, float]],
    regions: list[Region],
) -> float:
    distance = 0.0
    for start, goal in zip(route, route[1:]):
        xy_distance = math.hypot(goal[0] - start[0], goal[1] - start[1])
        if xy_distance <= 1e-9:
            continue
        sample_count = max(1, min(384, math.ceil(xy_distance / ROUTE_SEGMENT_SAMPLE_SPACING_M)))
        step_distance = xy_distance / sample_count
        for index in range(sample_count):
            t = (index + 0.5) / sample_count
            point = (start[0] + (goal[0] - start[0]) * t, start[1] + (goal[1] - start[1]) * t)
            if not _point_in_region_union_xy(regions, point):
                distance += step_distance
    return distance


def _route_within_region(
    region: Region,
    route: list[tuple[float, float, float]],
) -> bool:
    return all(_segment_within_region(region, start, goal) for start, goal in zip(route, route[1:]))


def _internal_turn_angle_deg(
    previous: tuple[float, float, float],
    point: tuple[float, float, float],
    next_point: tuple[float, float, float],
) -> float:
    v1 = (previous[0] - point[0], previous[1] - point[1])
    v2 = (next_point[0] - point[0], next_point[1] - point[1])
    n1 = math.hypot(v1[0], v1[1])
    n2 = math.hypot(v2[0], v2[1])
    if n1 <= 1e-9 or n2 <= 1e-9:
        return 180.0
    cosine = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
    return math.degrees(math.acos(cosine))


def _point_between_xy(
    origin: tuple[float, float, float],
    target: tuple[float, float, float],
    distance_m: float,
) -> tuple[float, float, float]:
    dx = target[0] - origin[0]
    dy = target[1] - origin[1]
    length = math.hypot(dx, dy)
    if length <= 1e-9:
        return origin
    ratio = min(1.0, distance_m / length)
    return (
        origin[0] + dx * ratio,
        origin[1] + dy * ratio,
        origin[2] + (target[2] - origin[2]) * ratio,
    )


def _soften_route_corners(
    route: list[tuple[float, float, float]],
    regions: list[Region],
    allowed_unlabeled_distance_m: float,
) -> list[tuple[float, float, float]]:
    if len(route) <= 2:
        return route

    candidate: list[tuple[float, float, float]] = [route[0]]
    changed = False
    for previous, point, next_point in zip(route, route[1:], route[2:]):
        angle = _internal_turn_angle_deg(previous, point, next_point)
        previous_distance = _distance(previous, point)
        next_distance = _distance(point, next_point)
        trim = min(ROUTE_CORNER_SMOOTH_M, previous_distance * 0.35, next_distance * 0.35)
        if angle < MIN_ROUTE_CORNER_ANGLE_DEG and trim > 0.15:
            candidate.append(_point_between_xy(point, previous, trim))
            candidate.append(_point_between_xy(point, next_point, trim))
            changed = True
        else:
            candidate.append(point)
    candidate.append(route[-1])
    candidate = _dedupe_route_points(candidate)
    if not changed:
        return route
    if _route_unlabeled_distance_m(candidate, regions) <= allowed_unlabeled_distance_m + 1e-6:
        return candidate
    return route


def _smooth_region_route(
    region: Region,
    route: list[tuple[float, float, float]],
) -> list[tuple[float, float, float]]:
    if len(route) <= 2:
        return route

    smoothed = [route[0]]
    index = 0
    while index < len(route) - 1:
        next_index = len(route) - 1
        while next_index > index + 1:
            if _segment_within_region(region, route[index], route[next_index]):
                break
            next_index -= 1
        smoothed.append(route[next_index])
        index = next_index
    return _dedupe_route_points(smoothed)


def _best_effort_region_route(
    region: Region,
    start: tuple[float, float, float],
    goal: tuple[float, float, float],
) -> list[tuple[float, float, float]]:
    center = _region_navigation_center(region)
    route = _dedupe_route_points([start, center, goal])
    if _route_within_region(region, route):
        return route
    return _dedupe_route_points([start, goal])


@lru_cache(maxsize=65536)
def _region_local_route(
    region: Region,
    start: tuple[float, float, float],
    goal: tuple[float, float, float],
) -> list[tuple[float, float, float]]:
    polygons = region.polygons or (region.points,)
    if _segment_within_region(region, start, goal):
        return _dedupe_route_points([start, goal])

    if len(polygons) > 1:
        start_face = _face_index_for_point(region, start)
        goal_face = _face_index_for_point(region, goal)
        adjacency = _region_face_adjacency(region)
        face_path = _shortest_face_path(adjacency, start_face, goal_face)
        if face_path:
            points = [start]
            for a, b in zip(face_path, face_path[1:]):
                points.append(_face_transition_point(adjacency, a, b))
            points.append(goal)
            smoothed = _smooth_region_route(region, _dedupe_route_points(points))
            if _route_within_region(region, smoothed):
                return smoothed

    visibility_route = _visibility_route_in_region(region, start, goal)
    if visibility_route and _route_within_region(region, visibility_route):
        return _smooth_region_route(region, visibility_route)

    return _best_effort_region_route(region, start, goal)


def _append_route_segment(
    target: list[tuple[float, float, float]],
    segment: list[tuple[float, float, float]],
) -> None:
    for point in segment:
        if target and _distance(target[-1], point) < 1e-5:
            continue
        target.append(point)


def _connector_contact_z(connector: Region, other: Region) -> float | None:
    other_z = other.center_z
    low_z = connector.bbox_min[2]
    high_z = connector.bbox_max[2]
    if abs(other_z - low_z) <= FLAT_Z_TOLERANCE_M:
        return low_z
    if abs(other_z - high_z) <= FLAT_Z_TOLERANCE_M:
        return high_z
    return None


def _infer_entrance_bridge_edge(a: Region, b: Region) -> RegionEdge | None:
    roles = _entrance_bridge_roles(a, b)
    if roles is None:
        return None
    entrance, other = roles
    if abs(entrance.center_z - other.center_z) > FLAT_Z_TOLERANCE_M:
        return None
    nearest = _xy_nearest_contact(entrance, other, ENTRANCE_BRIDGE_TOLERANCE_M)
    if nearest is None:
        return None
    distance, point_xy = nearest
    return RegionEdge(
        a,
        b,
        f"entrance_bridge:{other.label}:gap_{distance:.2f}m",
        (point_xy[0], point_xy[1], (entrance.center_z + other.center_z) * 0.5),
    )


def _infer_region_edge(a: Region, b: Region) -> RegionEdge | None:
    xy_connected, point_xy = _xy_adjacency(a, b)
    if not xy_connected:
        return _infer_entrance_bridge_edge(a, b)

    if a.is_vertical_connector and b.is_vertical_connector:
        z0 = max(a.bbox_min[2], b.bbox_min[2])
        z1 = min(a.bbox_max[2], b.bbox_max[2])
        if z0 - z1 > FLAT_Z_TOLERANCE_M:
            return None
        return RegionEdge(a, b, "vertical_connector_overlap", (point_xy[0], point_xy[1], (z0 + z1) * 0.5))

    if a.is_vertical_connector or b.is_vertical_connector:
        connector = a if a.is_vertical_connector else b
        other = b if a.is_vertical_connector else a
        contact_z = _connector_contact_z(connector, other)
        if contact_z is None:
            return None
        return RegionEdge(a, b, f"vertical_connector:{connector.label}", (point_xy[0], point_xy[1], contact_z))

    if abs(a.center_z - b.center_z) > FLAT_Z_TOLERANCE_M:
        return None
    return RegionEdge(a, b, "same_level_adjacency", (point_xy[0], point_xy[1], (a.center_z + b.center_z) * 0.5))


def build_connectivity_graph(regions: list[Region]) -> ConnectivityGraph:
    adjacency: defaultdict[str, list[str]] = defaultdict(list)
    edges: dict[tuple[str, str], RegionEdge] = {}
    regions_by_id = {region.region_id: region for region in regions}

    for index, a in enumerate(regions):
        for b in regions[index + 1 :]:
            edge = _infer_region_edge(a, b)
            if edge is None:
                continue
            adjacency[a.region_id].append(b.region_id)
            adjacency[b.region_id].append(a.region_id)
            edges[(a.region_id, b.region_id)] = edge
            edges[(b.region_id, a.region_id)] = edge

    for region in regions:
        adjacency[region.region_id] = sorted(adjacency.get(region.region_id, []))
    return ConnectivityGraph(dict(sorted(adjacency.items())), edges, regions_by_id)


def _edge_for(graph: ConnectivityGraph, a: Region, b: Region) -> RegionEdge:
    return graph.edges[(a.region_id, b.region_id)]


def _find_shortest_region_path(graph: ConnectivityGraph, start_id: str, goal_id: str) -> list[Region] | None:
    queue: deque[list[str]] = deque([[start_id]])
    seen = {start_id}
    while queue:
        path = queue.popleft()
        current = path[-1]
        if current == goal_id:
            return [graph.regions_by_id[region_id] for region_id in path]
        for neighbor in graph.adjacency.get(current, []):
            if neighbor in seen:
                continue
            seen.add(neighbor)
            queue.append([*path, neighbor])
    return None


def _enumerate_simple_region_paths(graph: ConnectivityGraph, max_regions: int) -> list[list[Region]]:
    paths: list[list[Region]] = []
    for start_id in sorted(graph.regions_by_id):
        stack: list[list[str]] = [[start_id]]
        while stack:
            path = stack.pop()
            current = path[-1]
            for neighbor in sorted(graph.adjacency.get(current, []), reverse=True):
                if neighbor in path:
                    continue
                next_path = [*path, neighbor]
                if len(next_path) > max_regions:
                    continue
                paths.append([graph.regions_by_id[region_id] for region_id in next_path])
                stack.append(next_path)
    paths.sort(key=lambda items: (len(items), [item.region_id for item in items]))
    return paths


def _edge_is_entrance_bridge(edge: RegionEdge) -> bool:
    return edge.reason.startswith("entrance_bridge")


def _append_edge_transition(
    routed: list[tuple[float, float, float]],
    edge: RegionEdge,
    current_region: Region,
    next_region: Region,
) -> tuple[float, float, float]:
    portal = edge.connection_point
    if _edge_is_entrance_bridge(edge):
        current_side = _safe_region_point(current_region, portal)
        next_side = _safe_region_point(next_region, portal)
        _append_route_segment(routed, [current_side, next_side])
        return next_side
    _append_route_segment(routed, [portal])
    return portal


def _region_sequence_points(graph: ConnectivityGraph, regions: list[Region]) -> list[tuple[float, float, float]]:
    if len(regions) == 1:
        return [_region_navigation_center(regions[0])]

    routed: list[tuple[float, float, float]] = []
    current_point = _region_navigation_center(regions[0])
    for current_region, next_region in zip(regions, regions[1:]):
        edge = _edge_for(graph, current_region, next_region)
        portal = edge.connection_point
        target_point = _safe_region_point(current_region, portal) if _edge_is_entrance_bridge(edge) else portal
        _append_route_segment(routed, _region_local_route(current_region, current_point, target_point))
        current_point = _append_edge_transition(routed, edge, current_region, next_region)

    _append_route_segment(
        routed,
        _region_local_route(regions[-1], current_point, _region_navigation_center(regions[-1])),
    )
    return _dedupe_route_points(routed)


def _sequence_subtype(regions: list[Region]) -> str:
    return "_to_".join(region.label for region in regions)


def _graph_path_family_and_difficulty(regions: list[Region]) -> tuple[str, str, str]:
    labels = [region.label for region in regions]
    endpoints = {labels[0], labels[-1]}
    subtype = _sequence_subtype(regions)

    if "entrance" in labels:
        family = "entrance_transition"
    elif endpoints == {"indoor_area", "outdoor_area"}:
        family = "indoor_outdoor_transition"
    else:
        family = "composite_navigation"

    if "stairs_area" in labels or "ramp_area" in labels or len(labels) >= 5:
        difficulty = "hard" if len(labels) >= 4 else "medium"
    elif len(labels) >= 3:
        difficulty = "medium"
    else:
        difficulty = "easy"
    return family, subtype, difficulty


def _append_atomic_paths(
    *,
    paths: list[dict[str, Any]],
    counters: Counter[tuple[str, str]],
    grouped: dict[str, list[Region]],
    robot_type: str,
) -> None:
    for label in sorted(STREET_REGION_LABELS):
        for region in grouped.get(label, []):
            start, goal = _axis_endpoint_pair(region)
            route = _region_local_route(region, start, goal)
            if not _route_within_region(region, route):
                continue
            difficulty = "medium" if label in {"arcade_street", "corridor_walkway"} else "easy"
            for direction, points in (("forward", route), ("reverse", list(reversed(route)))):
                counters[("street_traversal", label)] += 1
                paths.append(
                    _make_path(
                        path_id=_path_id(robot_type, "street_traversal", label, counters[("street_traversal", label)]),
                        robot_type=robot_type,
                        task_family="street_traversal",
                        task_subtype=label,
                        difficulty=difficulty,
                        points=points,
                        source_regions=[region],
                        tags=["atomic", "region_only", label, f"direction_{direction}"],
                    )
                )

    for region in grouped.get("plaza", []):
        for axis_name, axis in (("x", 0), ("y", 1)):
            start, goal = _axis_endpoint_pair(region, axis=axis)
            route = _region_local_route(region, start, goal)
            if not _route_within_region(region, route):
                continue
            for direction, points in (("forward", route), ("reverse", list(reversed(route)))):
                counters[("plaza_traversal", "plaza_crossing")] += 1
                paths.append(
                    _make_path(
                        path_id=_path_id(
                            robot_type,
                            "plaza_traversal",
                            "plaza_crossing",
                            counters[("plaza_traversal", "plaza_crossing")],
                        ),
                        robot_type=robot_type,
                        task_family="plaza_traversal",
                        task_subtype="plaza_crossing",
                        difficulty="easy",
                        points=points,
                        source_regions=[region],
                        tags=["atomic", "region_only", "plaza", f"axis_{axis_name}", f"direction_{direction}"],
                    )
                )

    for region in grouped.get("entrance", []):
        start, goal = _axis_endpoint_pair(region)
        route = _region_local_route(region, start, goal)
        if not _route_within_region(region, route):
            continue
        for direction, points in (("forward", route), ("reverse", list(reversed(route)))):
            counters[("entrance_traversal", "entrance")] += 1
            paths.append(
                _make_path(
                    path_id=_path_id(
                        robot_type,
                        "entrance_traversal",
                        "entrance",
                        counters[("entrance_traversal", "entrance")],
                    ),
                    robot_type=robot_type,
                    task_family="entrance_traversal",
                    task_subtype="entrance",
                    difficulty="easy",
                    points=points,
                    source_regions=[region],
                    tags=["atomic", "region_only", "entrance", f"direction_{direction}"],
                )
            )

    for region in grouped.get("stairs_area", []):
        low, high = _height_endpoint_pair(region)
        route = _region_local_route(region, low, high)
        if not _route_within_region(region, route):
            continue
        for subtype, points in (("upstairs", route), ("downstairs", list(reversed(route)))):
            counters[("stairs_traversal", subtype)] += 1
            paths.append(
                _make_path(
                    path_id=_path_id(robot_type, "stairs_traversal", subtype, counters[("stairs_traversal", subtype)]),
                    robot_type=robot_type,
                    task_family="stairs_traversal",
                    task_subtype=subtype,
                    difficulty="medium",
                    points=points,
                    source_regions=[region],
                    tags=["atomic", "region_only", "stairs_area", subtype],
                    constraints={"authoring_mode": "region_only", "requires_slope_or_steps": True},
                )
            )


def _append_graph_paths(
    *,
    paths: list[dict[str, Any]],
    counters: Counter[tuple[str, str]],
    graph: ConnectivityGraph,
    robot_type: str,
    max_graph_regions: int,
    graph_tag: str,
) -> None:
    for region_path in _enumerate_simple_region_paths(graph, max_regions=max_graph_regions):
        family, subtype, difficulty = _graph_path_family_and_difficulty(region_path)
        labels = [region.label for region in region_path]
        connection_reasons = [
            _edge_for(graph, a, b).reason
            for a, b in zip(region_path, region_path[1:])
        ]
        route = _region_sequence_points(graph, region_path)
        unlabeled_distance = _route_unlabeled_distance_m(route, region_path)
        has_bridge = any(reason.startswith("entrance_bridge") for reason in connection_reasons)
        allowed_unlabeled_distance = (
            ENTRANCE_BRIDGE_TOLERANCE_M + ROUTE_CLEARANCE_M * 2.0
            if has_bridge
            else MAX_UNLABELED_NON_BRIDGE_M
        )
        if unlabeled_distance > allowed_unlabeled_distance:
            continue

        counters[(family, subtype)] += 1
        paths.append(
            _make_path(
                path_id=_path_id(robot_type, family, subtype, counters[(family, subtype)]),
                robot_type=robot_type,
                task_family=family,
                task_subtype=subtype,
                difficulty=difficulty,
                points=route,
                source_regions=region_path,
                tags=[graph_tag, "region_only", *labels],
                constraints={
                    "authoring_mode": "region_only",
                    "connectivity_checked": True,
                    "connection_reasons": connection_reasons,
                    "portal_transitions": True,
                    "unlabeled_distance_m": round(unlabeled_distance, 4),
                    "allowed_unlabeled_distance_m": round(allowed_unlabeled_distance, 4),
                },
            )
        )

def _connectivity_summary(graph: ConnectivityGraph) -> dict[str, Any]:
    unique_edges: list[RegionEdge] = []
    seen: set[tuple[str, str]] = set()
    for (a_id, b_id), edge in graph.edges.items():
        key = tuple(sorted((a_id, b_id)))
        if key in seen:
            continue
        seen.add(key)
        unique_edges.append(edge)
    unique_edges.sort(key=lambda edge: (edge.a.region_id, edge.b.region_id))
    return {
        "edge_count": len(unique_edges),
        "isolated_regions": [
            region_id for region_id, neighbors in graph.adjacency.items() if not neighbors
        ],
        "edges": [
            {
                "from": edge.a.region_id,
                "to": edge.b.region_id,
                "reason": edge.reason,
                "connection_point": _rounded_point(edge.connection_point),
            }
            for edge in unique_edges
        ],
    }


def _append_indoor_outdoor_warnings(
    warnings: list[str], grouped: dict[str, list[Region]], graph: ConnectivityGraph
) -> None:
    for outdoor in grouped.get("outdoor_area", []):
        for indoor in grouped.get("indoor_area", []):
            path = _find_shortest_region_path(graph, outdoor.region_id, indoor.region_id)
            if path is None:
                warnings.append(
                    "Skipped indoor_outdoor_transition "
                    f"{outdoor.region_id}->{indoor.region_id}: no connected region path."
                )


def _effective_max_graph_regions(
    planner_mode: str,
    regions: list[Region],
    override: int | None,
) -> int:
    if override is not None:
        return max(1, min(len(regions), override))
    if planner_mode == "preview":
        return min(len(regions), DEFAULT_PREVIEW_MAX_GRAPH_REGIONS)
    return len(regions)


def _sample_graph_paths(
    paths: list[dict[str, Any]],
    sample_count: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    atomic_paths = [path for path in paths if "atomic" in path.get("tags", [])]
    graph_paths = [path for path in paths if "atomic" not in path.get("tags", [])]
    if sample_count <= 0 or len(graph_paths) <= sample_count:
        return paths, {
            "atomic_paths_kept": len(atomic_paths),
            "graph_paths_before_sampling": len(graph_paths),
            "graph_paths_after_sampling": len(graph_paths),
            "sample_count_requested": sample_count,
        }

    groups: defaultdict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for path in graph_paths:
        groups[(str(path["task_family"]), str(path["difficulty"]))].append(path)

    selected: list[dict[str, Any]] = []
    remaining_budget = sample_count
    sorted_groups = sorted(groups.items(), key=lambda item: (item[0][0], item[0][1]))
    remaining_paths = sum(len(items) for _, items in sorted_groups)
    for _, group_paths in sorted_groups:
        group_paths.sort(key=lambda path: (len(path.get("source_regions", [])), path["path_id"]))
        if remaining_paths <= 0:
            break
        budget = max(1, round(sample_count * len(group_paths) / len(graph_paths)))
        budget = min(budget, remaining_budget, len(group_paths))
        if budget <= 0:
            remaining_paths -= len(group_paths)
            continue
        if budget >= len(group_paths):
            selected.extend(group_paths)
        else:
            stride = (len(group_paths) - 1) / max(1, budget - 1)
            indexes = sorted({round(index * stride) for index in range(budget)})
            selected.extend(group_paths[index] for index in indexes[:budget])
        remaining_budget -= budget
        remaining_paths -= len(group_paths)

    if len(selected) < sample_count:
        selected_ids = {path["path_id"] for path in selected}
        for path in sorted(graph_paths, key=lambda item: item["path_id"]):
            if path["path_id"] in selected_ids:
                continue
            selected.append(path)
            if len(selected) >= sample_count:
                break

    for path in selected:
        tags = list(path.get("tags", []))
        if "graph_sampled" not in tags:
            tags.insert(0, "graph_sampled")
        path["tags"] = tags

    selected.sort(key=lambda path: path["path_id"])
    return [*atomic_paths, *selected], {
        "atomic_paths_kept": len(atomic_paths),
        "graph_paths_before_sampling": len(graph_paths),
        "graph_paths_after_sampling": len(selected),
        "sample_count_requested": sample_count,
    }


def _portal_points(graph: ConnectivityGraph) -> list[dict[str, Any]]:
    portals: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for (a_id, b_id), edge in sorted(graph.edges.items()):
        key = tuple(sorted((a_id, b_id)))
        if key in seen:
            continue
        seen.add(key)
        portals.append(
            {
                "portal_id": f"portal_{len(portals) + 1:03d}",
                "regions": list(key),
                "point": _rounded_point(edge.connection_point),
                "region_points": {
                    edge.a.region_id: _rounded_point(_safe_region_point(edge.a, edge.connection_point)),
                    edge.b.region_id: _rounded_point(_safe_region_point(edge.b, edge.connection_point)),
                },
                "reason": edge.reason,
            }
        )
    return portals


def _entrance_points(regions: list[Region]) -> list[dict[str, Any]]:
    entrances = [region for region in regions if region.label in ENTRANCE_REGION_LABELS]
    return [
        {
            "entrance_id": f"entrance_{index:03d}",
            "region_id": region.region_id,
            "point": _rounded_point(_region_navigation_center(region)),
            "prim_path": region.prim_path,
        }
        for index, region in enumerate(sorted(entrances, key=lambda item: item.region_id), start=1)
    ]


def generate_catalog(
    regions: list[Region],
    robot_type: str,
    scene_usd: Path,
    *,
    planner_mode: str = "preview",
    max_graph_regions: int | None = None,
    sample_count: int = DEFAULT_SAMPLE_COUNT,
) -> dict[str, Any]:
    grouped = _regions_by_label(regions)
    graph = build_connectivity_graph(regions)
    paths: list[dict[str, Any]] = []
    counters: Counter[tuple[str, str]] = Counter()
    warnings: list[str] = []
    effective_max_graph_regions = _effective_max_graph_regions(planner_mode, regions, max_graph_regions)

    _append_atomic_paths(paths=paths, counters=counters, grouped=grouped, robot_type=robot_type)
    atomic_path_count = len(paths)
    graph_tag = "graph_preview" if planner_mode == "preview" else "graph_exhaustive"
    _append_graph_paths(
        paths=paths,
        counters=counters,
        graph=graph,
        robot_type=robot_type,
        max_graph_regions=effective_max_graph_regions,
        graph_tag=graph_tag,
    )
    graph_paths_before_sampling = len(paths) - atomic_path_count
    sampling_summary: dict[str, Any] | None = None
    if planner_mode == "sampling":
        paths, sampling_summary = _sample_graph_paths(paths, sample_count=sample_count)
    _append_indoor_outdoor_warnings(warnings, grouped, graph)

    by_task_family = Counter(path["task_family"] for path in paths)
    by_task_subtype = Counter(path["task_subtype"] for path in paths)
    by_difficulty = Counter(path["difficulty"] for path in paths)
    by_region_label = Counter(region.label for region in regions)
    block_ids = sorted({region.block_id for region in regions if region.block_id})
    block_id = block_ids[0] if len(block_ids) == 1 else None
    if len(block_ids) > 1:
        warnings.append(f"Multiple block ids found: {', '.join(block_ids)}")

    graph_paths_after_sampling = len(paths) - atomic_path_count
    coverage_stats = {
        "atomic_path_count": atomic_path_count,
        "graph_paths_before_sampling": graph_paths_before_sampling,
        "graph_paths_after_sampling": graph_paths_after_sampling,
        "effective_max_graph_regions": effective_max_graph_regions,
        "region_graph_node_count": len(regions),
        "region_graph_edge_count": len({tuple(sorted(key)) for key in graph.edges}),
    }
    if sampling_summary:
        coverage_stats["sampling"] = sampling_summary

    return {
        "schema_version": SCHEMA_VERSION,
        "robot_type": robot_type,
        "block_id": block_id,
        "source_scene_usd": str(scene_usd),
        "planner_mode": planner_mode,
        "route_kind": "region_face_graph",
        "generator": {
            "name": GENERATOR_NAME,
            "version": GENERATOR_VERSION,
            "assumptions": [
                "Region labels are read from simworld:region_label attributes or region_<label> prim names, including entrance.",
                "Atomic endpoints are inferred from region bbox edges or height extremes, then inset toward safe walkable interiors.",
                "Region footprints preserve USD mesh face polygons instead of filling bbox holes.",
                "Path preview polylines route through labeled region face graphs, not unlabeled gaps.",
                "Portal waypoints are inset from contact boundaries to reduce edge-hugging routes.",
                "Multi-region routes pass explicitly through portal or entrance-bridge transition points.",
                "Local region routes use face adjacency plus visibility graph fallback before any best-effort route.",
                "Generated paths are filtered when sampled segments leave labeled walkable regions, except bounded entrance bridge gaps.",
                "Entrance regions may bridge small same-level authoring gaps to nearby indoor/outdoor/public areas.",
                "Plaza routes are smoothed as continuous walkable coverage when the straight segment stays inside the plaza polygon union.",
                "Multi-region paths are enumerated from inferred polygon-aware adjacency.",
                "This is a lightweight navmesh-style planner, not a full Recast/Detour runtime navmesh.",
            ],
            "parameters": {
                "planner_mode": planner_mode,
                "max_graph_regions": effective_max_graph_regions,
                "sample_count": sample_count if planner_mode == "sampling" else None,
                "xy_adjacency_tolerance_m": XY_ADJACENCY_TOLERANCE_M,
                "flat_z_tolerance_m": FLAT_Z_TOLERANCE_M,
                "route_clearance_m": ROUTE_CLEARANCE_M,
                "route_inside_tolerance_m": ROUTE_INSIDE_TOLERANCE_M,
                "route_segment_sample_spacing_m": ROUTE_SEGMENT_SAMPLE_SPACING_M,
                "route_corner_smooth_m": ROUTE_CORNER_SMOOTH_M,
                "min_route_corner_angle_deg": MIN_ROUTE_CORNER_ANGLE_DEG,
                "max_unlabeled_non_bridge_m": MAX_UNLABELED_NON_BRIDGE_M,
                "entrance_bridge_tolerance_m": ENTRANCE_BRIDGE_TOLERANCE_M,
            },
            "warnings": warnings,
        },
        "summary": {
            "total": len(paths),
            "region_count": len(regions),
            "by_task_family": dict(sorted(by_task_family.items())),
            "by_task_subtype": dict(sorted(by_task_subtype.items())),
            "by_difficulty": dict(sorted(by_difficulty.items())),
            "by_region_label": dict(sorted(by_region_label.items())),
        },
        "coverage_stats": coverage_stats,
        "connectivity": _connectivity_summary(graph),
        "portal_points": _portal_points(graph),
        "entrance_points": _entrance_points(regions),
        "regions": [
            {
                "region_id": region.region_id,
                "label": region.label,
                "prim_path": region.prim_path,
                "mesh_path": region.mesh_path,
                "bbox_min": _rounded_point(region.bbox_min),
                "bbox_max": _rounded_point(region.bbox_max),
                "centroid": _rounded_point(region.centroid),
                "dimensions": _rounded_point(region.dimensions),
                "label_source": region.label_source,
                "polygons": [
                    [_rounded_point(point) for point in polygon]
                    for polygon in region.polygons
                ],
            }
            for region in regions
        ],
        "paths": paths,
    }

def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    scene_usd = args.scene_usd.expanduser().resolve()
    if not scene_usd.exists():
        raise FileNotFoundError(scene_usd)

    regions = read_regions_from_usd(scene_usd, infer_label_from_name=args.infer_label_from_name)
    if not regions:
        raise RuntimeError(
            "No scenario regions found in "
            f"{scene_usd}; expected simworld:region_label attributes or region_<label> prim names."
        )

    catalog = generate_catalog(
        regions,
        args.robot_type,
        scene_usd,
        planner_mode=args.planner_mode,
        max_graph_regions=args.max_graph_regions,
        sample_count=args.sample_count,
    )
    output = args.output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(catalog, indent=args.indent) + "\n", encoding="utf-8")

    summary = catalog["summary"]
    connectivity = catalog["connectivity"]
    print(f"[OK] Wrote training catalog: {output}")
    print(
        f"     mode={catalog['planner_mode']} regions={summary['region_count']} "
        f"paths={summary['total']} robot_type={args.robot_type}"
    )
    print(f"     graph_edges={connectivity['edge_count']} isolated={connectivity['isolated_regions']}")
    print(f"     by_task_family={summary['by_task_family']}")
    print(f"     by_region_label={summary['by_region_label']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
