"""Blender renderer for block_zone_adjustment.py output."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy


ROOT = "BlockZoneAdjustmentPreview"
BUILDING_ENTRANCE_POINT_RADIUS_M = 1.0
COLORS = {
    "building": (0.88, 0.88, 0.88, 1.0),
    "street": (0.28, 0.44, 0.66, 1.0),
    "street_covered": (0.95, 0.72, 0.18, 1.0),
    "block_entrance": (0.12, 0.82, 0.90, 1.0),
    "public_passage": (0.78, 0.38, 0.95, 1.0),
    "yard": (0.42, 0.82, 0.32, 1.0),
    "segment": (0.98, 0.54, 0.10, 1.0),
    "matched_segment": (0.95, 0.18, 0.18, 1.0),
    "building_entrance_segment": (1.0, 0.0, 0.85, 1.0),
    "arcade": (0.30, 0.85, 0.35, 1.0),
    "public_passage_access": (0.92, 0.18, 0.55, 1.0),
    "colonnade_column": (0.08, 0.08, 0.08, 1.0),
    "colonnade_point": (1.0, 1.0, 1.0, 1.0),
    "footprint_fill": (0.05, 0.95, 0.95, 0.35),
    "residential_entrance": (1.0, 0.15, 0.15, 1.0),
    "residential_entrance_candidate": (1.0, 0.72, 0.12, 1.0),
    "entrance_main": (0.95, 0.10, 0.10, 1.0),
    "entrance_service": (0.18, 0.35, 0.95, 1.0),
    "entrance_secondary": (0.98, 0.78, 0.12, 1.0),
}


def argument_path() -> Path:
    if "--" in sys.argv:
        values = sys.argv[sys.argv.index("--") + 1:]
        if values:
            return Path(values[0]).resolve()
    return Path(__file__).resolve().parents[1] / "0_json" / "urban_scene_block_zone_adjustments.json"


def reset_collection() -> bpy.types.Collection:
    old = bpy.data.collections.get(ROOT)
    if old:
        for obj in list(old.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(old)
    root = bpy.data.collections.new(ROOT)
    bpy.context.scene.collection.children.link(root)
    return root


def child(name: str, parent: bpy.types.Collection) -> bpy.types.Collection:
    result = bpy.data.collections.new(name)
    parent.children.link(result)
    return result


def mat(name: str, color: tuple[float, float, float, float]) -> bpy.types.Material:
    value = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    value.diffuse_color = color
    return value


def attributes(obj: bpy.types.Object, values: dict) -> None:
    for key, value in values.items():
        stored = value if isinstance(value, (str, float, int, bool)) else json.dumps(value, ensure_ascii=False)
        obj[key] = stored
        obj.data[key] = stored


def ring_strips(name: str, ring: list[list[float]], width: float, z: float, color: tuple[float, float, float, float], collection: bpy.types.Collection, props: dict) -> None:
    vertices, faces = [], []
    for start, end in zip(ring, ring[1:]):
        dx, dy = float(end[0]) - float(start[0]), float(end[1]) - float(start[1])
        length = math.hypot(dx, dy)
        if length <= 1e-9:
            continue
        nx, ny = -dy / length * width * 0.5, dx / length * width * 0.5
        index = len(vertices)
        vertices.extend([
            (float(start[0]) + nx, float(start[1]) + ny, z),
            (float(end[0]) + nx, float(end[1]) + ny, z),
            (float(end[0]) - nx, float(end[1]) - ny, z),
            (float(start[0]) - nx, float(start[1]) - ny, z),
        ])
        faces.append([index, index + 1, index + 2, index + 3])
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(mat(f"{name}_material", color))
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    attributes(obj, props)


def filled_circle(name: str, centre: list[float], radius: float, z: float, color: tuple[float, float, float, float], collection: bpy.types.Collection, props: dict, sides: int = 20) -> None:
    vertices = [(float(centre[0]), float(centre[1]), z)]
    for index in range(sides):
        angle = 2.0 * math.pi * index / sides
        vertices.append((float(centre[0]) + math.cos(angle) * radius, float(centre[1]) + math.sin(angle) * radius, z))
    faces = [[0, *range(1, sides + 1)]]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(mat(f"{name}_material", color))
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    attributes(obj, props)


def filled_polygon(name: str, ring: list[list[float]], z: float, color: tuple[float, float, float, float], collection: bpy.types.Collection, props: dict) -> None:
    vertices = [(float(point[0]), float(point[1]), z) for point in ring[:-1]]
    faces = [list(range(len(vertices)))]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(mat(f"{name}_material", color))
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    attributes(obj, props)


def filled_polygon_with_holes(name: str, polygon: dict, z: float, color: tuple[float, float, float, float], collection: bpy.types.Collection, props: dict) -> None:
    from mathutils import Vector
    from mathutils.geometry import tessellate_polygon

    rings = [polygon.get("outer") or []] + (polygon.get("holes") or [])
    if len(rings[0]) < 4:
        return
    vertices_2d = []
    tessellation_input = []
    for ring in rings:
        open_ring = ring[:-1] if len(ring) > 1 and ring[0] == ring[-1] else ring
        if len(open_ring) < 3:
            continue
        ring_vectors = []
        for point in open_ring:
            x, y = float(point[0]), float(point[1])
            vertices_2d.append((x, y))
            ring_vectors.append(Vector((x, y, z)))
        tessellation_input.append(ring_vectors)
    faces = tessellate_polygon(tessellation_input)
    if not faces:
        return
    vertices = [(x, y, z) for x, y in vertices_2d]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(mat(f"{name}_material", color))
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    attributes(obj, props)


def render(scene: dict) -> None:
    adjustment = ((scene.get("generated") or {}).get("block_zone_adjustments") or {})
    adjusted_zones = adjustment.get("adjusted_zones") or []
    if not adjusted_zones:
        raise ValueError("generated.block_zone_adjustments.adjusted_zones is required")
    urban_design_elements = ((scene.get("inputs") or {}).get("urban_design_elements") or [])
    root = reset_collection()
    zone_layer = child("AdjustedZones", root)
    segment_layer = child("BoundarySegments", root)
    arcade_layer = child("InputArcades", root)
    public_passage_layer = child("InputPublicPassageAccess", root)
    building_candidate_layer = child("BuildingEntranceCandidates", root)
    building_entrance_layer = child("BuildingEntrances", root)
    colonnade_layer = child("ColonnadeColumns", root)
    colonnade_point_layer = child("ColonnadeColumnPoints", root)
    footprint_layer = child("Footprints", root)
    for element in urban_design_elements:
        if element.get("type") == "arcade":
            ring_strips(element["id"], element["geometry"]["points"], 3.0, 0.04, COLORS["arcade"], arcade_layer, {**element, "geometry_role": "input_arcade"})
        elif element.get("type") == "public_passage_access":
            filled_circle(element["id"], element["geometry"]["coordinates"], 1.2, 0.06, COLORS["public_passage_access"], public_passage_layer, {**element, "geometry_role": "input_public_passage_access"})
    for zone in adjusted_zones:
        color = COLORS[zone["zone_type"]]
        for polygon in zone["geometry"]["polygons"]:
            ring_strips(zone["id"], polygon["outer"], 0.7, 0.10, color, zone_layer, {**zone, "geometry_role": f"adjusted_{zone['zone_type']}_boundary"})
            for hole in polygon["holes"]:
                ring_strips(f"{zone['id']}_hole", hole, 0.5, 0.10, color, zone_layer, {**zone, "geometry_role": f"adjusted_{zone['zone_type']}_hole"})
        for segment in zone["boundary_segments"]:
            segment_color = (
                COLORS["building_entrance_segment"]
                if segment.get("boundary_type") == "building_entrance_main"
                else COLORS["matched_segment"] if segment["global_input_match_ids"] else COLORS["segment"]
            )
            ring_strips(segment["id"], segment["geometry"]["points"], 0.45, 0.18, segment_color, segment_layer, {**segment, "geometry_role": "adjustment_boundary_segment"})
    for candidate in adjustment.get("building_entrance_candidates") or []:
        point = candidate.get("geometry", {}).get("coordinates")
        if point:
            filled_circle(candidate["id"], point, BUILDING_ENTRANCE_POINT_RADIUS_M, 0.28, COLORS["residential_entrance_candidate"], building_candidate_layer, {**candidate, "geometry_role": "building_entrance_candidate"})
    for entrance in adjustment.get("building_entrances") or []:
        point = entrance.get("geometry", {}).get("coordinates")
        if point:
            role = entrance.get("entry_role")
            color = COLORS["entrance_main"] if role == "main" else COLORS["entrance_service"] if role == "service" else COLORS["entrance_secondary"] if role == "secondary" else COLORS["residential_entrance"]
            filled_circle(entrance["id"], point, BUILDING_ENTRANCE_POINT_RADIUS_M, 0.32, color, building_entrance_layer, {**entrance, "geometry_role": "building_entrance"})
    for footprint in adjustment.get("footprints") or []:
        for polygon_index, polygon in enumerate(footprint["geometry"]["polygons"], start=1):
            props = {**footprint, "geometry_role": "canonical_footprint_area", "footprint_polygon_index": polygon_index}
            filled_polygon_with_holes(f"{footprint['id']}_footprint_{polygon_index:02d}", polygon, 0.34, COLORS["footprint_fill"], footprint_layer, props)
    for column in adjustment.get("colonnade_columns") or []:
        for polygon in column["geometry"]["polygons"]:
            filled_polygon(column["id"], polygon["outer"], 0.36, COLORS["colonnade_column"], colonnade_layer, {**column, "geometry_role": "colonnade_column_polygon"})
        point = column.get("center_point", {}).get("coordinates")
        if point:
            filled_circle(f"{column['id']}_point", point, 0.35, 0.38, COLORS["colonnade_point"], colonnade_point_layer, {**column, "geometry_role": "colonnade_column_point"})
    print(f"[BlockZoneAdjustmentRenderer] adjusted_zones={len(adjusted_zones)} building_entrances={len(adjustment.get('building_entrances') or [])}")


def main() -> None:
    path = argument_path()
    with path.open(encoding="utf-8") as handle:
        render(json.load(handle))
    print(f"[BlockZoneAdjustmentRenderer] loaded: {path}")


if __name__ == "__main__":
    main()
