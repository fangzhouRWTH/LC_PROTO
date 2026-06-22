"""Blender renderer for walkable_generator.py output."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy


ROOT = "WalkableGeneratorPreview"
COLORS = {
    "building": (0.72, 0.72, 0.72, 1.0),
    "street": (0.28, 0.44, 0.66, 1.0),
    "street_covered": (0.95, 0.72, 0.18, 1.0),
    "block_entrance": (0.12, 0.82, 0.90, 1.0),
    "public_passage": (0.78, 0.38, 0.95, 1.0),
    "yard": (0.42, 0.82, 0.32, 1.0),
    "walkable_segment": (0.05, 0.85, 0.18, 1.0),
    "non_walkable_segment": (0.95, 0.08, 0.08, 1.0),
    "pedestrian_point": (1.0, 0.95, 0.05, 1.0),
    "arcade_column": (0.02, 0.02, 0.02, 1.0),
}


def argument_path() -> Path:
    if "--" in sys.argv:
        values = sys.argv[sys.argv.index("--") + 1:]
        if values:
            return Path(values[0]).resolve()
    return Path(__file__).resolve().parents[1] / "0_json" / "urban_scene_walkable.json"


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
    material = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    material.diffuse_color = color
    return material


def attributes(obj: bpy.types.Object, values: dict) -> None:
    for key, value in values.items():
        stored = value if isinstance(value, (str, float, int, bool)) else json.dumps(value, ensure_ascii=False)
        obj[key] = stored
        if obj.data:
            obj.data[key] = stored


def strip_mesh(
    name: str,
    points: list[list[float]],
    width: float,
    z: float,
    color: tuple[float, float, float, float],
    collection: bpy.types.Collection,
    props: dict,
) -> None:
    vertices, faces = [], []
    for start, end in zip(points, points[1:]):
        dx, dy = float(end[0]) - float(start[0]), float(end[1]) - float(start[1])
        length = math.hypot(dx, dy)
        if length <= 1e-9:
            continue
        nx, ny = -dy / length * width * 0.5, dx / length * width * 0.5
        index = len(vertices)
        vertices.extend(
            [
                (float(start[0]) + nx, float(start[1]) + ny, z),
                (float(end[0]) + nx, float(end[1]) + ny, z),
                (float(end[0]) - nx, float(end[1]) - ny, z),
                (float(start[0]) - nx, float(start[1]) - ny, z),
            ]
        )
        faces.append([index, index + 1, index + 2, index + 3])
    if not faces:
        return
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(mat(f"{name}_material", color))
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    attributes(obj, props)


def filled_circle(
    name: str,
    centre: list[float],
    radius: float,
    z: float,
    color: tuple[float, float, float, float],
    collection: bpy.types.Collection,
    props: dict,
    sides: int = 24,
) -> None:
    vertices = [(float(centre[0]), float(centre[1]), z)]
    for index in range(sides):
        angle = 2.0 * math.pi * index / sides
        vertices.append((float(centre[0]) + math.cos(angle) * radius, float(centre[1]) + math.sin(angle) * radius, z))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], [[0, *range(1, sides + 1)]])
    mesh.materials.append(mat(f"{name}_material", color))
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    attributes(obj, props)


def render(scene: dict) -> None:
    walkable = ((scene.get("generated") or {}).get("walkable") or {})
    adjusted_zones = walkable.get("adjusted_zones") or []
    if not adjusted_zones:
        raise ValueError("generated.walkable.adjusted_zones is required")

    root = reset_collection()
    zone_layer = child("AdjustedZoneBoundaries", root)
    segment_root = child("BoundarySegmentsByZoneType", root)
    pedestrian_layer = child("PedestrianPoints", root)
    column_layer = child("ArcadeColumns", root)
    segment_layers: dict[str, bpy.types.Collection] = {}

    for zone in adjusted_zones:
        color = COLORS.get(zone.get("zone_type"), (0.65, 0.65, 0.65, 1.0))
        for polygon in (zone.get("geometry") or {}).get("polygons") or []:
            strip_mesh(
                zone["id"],
                polygon.get("outer") or [],
                0.5,
                0.05,
                color,
                zone_layer,
                {**zone, "geometry_role": f"walkable_source_{zone.get('zone_type')}_boundary"},
            )
        for segment in zone.get("boundary_segments") or []:
            zone_type = segment.get("zone_type") or zone.get("zone_type") or "unknown_zone_type"
            layer = segment_layers.get(zone_type)
            if layer is None:
                layer = child(zone_type, segment_root)
                segment_layers[zone_type] = layer
            color = COLORS["walkable_segment"] if segment.get("walkable") else COLORS["non_walkable_segment"]
            strip_mesh(
                segment["id"],
                (segment.get("geometry") or {}).get("points") or [],
                0.55,
                0.12,
                color,
                layer,
                {**segment, "geometry_role": "walkability_boundary_segment"},
            )

    for point in walkable.get("pedestrian_points") or []:
        coords = (point.get("geometry") or {}).get("coordinates")
        if coords:
            filled_circle(
                point["id"],
                coords,
                0.7,
                0.22,
                COLORS["pedestrian_point"],
                pedestrian_layer,
                {**point, "geometry_role": "pedestrian_point_seed"},
            )

    for column in walkable.get("arcade_columns") or []:
        coords = (column.get("geometry") or {}).get("coordinates")
        if coords:
            filled_circle(
                column["id"],
                coords,
                0.35,
                0.28,
                COLORS["arcade_column"],
                column_layer,
                {**column, "geometry_role": "arcade_column_split_control"},
            )

    counts = walkable.get("counts") or {}
    print(
        f"[WalkableRenderer] zones={len(adjusted_zones)} "
        f"segments={counts.get('boundary_segment_count')} "
        f"pedestrian_points={counts.get('pedestrian_point_count')}"
    )


def main() -> None:
    path = argument_path()
    with path.open(encoding="utf-8") as handle:
        render(json.load(handle))
    print(f"[WalkableRenderer] loaded: {path}")


if __name__ == "__main__":
    main()
