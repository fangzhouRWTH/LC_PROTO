"""Blender renderer for block_zone_generator.py output.

Run from C:/total:
  blender --python ./0_code_render/block_zone_generator.py -- ./0_json/urban_scene_block_zone_prototypes.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import bpy


ROOT = "BlockZonePrototypePreview"
COLORS = {
    "input_block": (0.15, 0.35, 0.75, 1.0),
    "buildable_zone": (0.18, 0.75, 0.32, 1.0),
    "building": (0.86, 0.86, 0.86, 1.0),
    "street": (0.30, 0.42, 0.58, 1.0),
    "residential_podium": (0.96, 0.56, 0.12, 1.0),
    "commercial_podium": (0.78, 0.30, 0.78, 1.0),
    "mall_bigbox": (0.75, 0.22, 0.82, 1.0),
    "commercial_box": (0.75, 0.22, 0.82, 1.0),
    "footprint": (0.05, 0.95, 0.95, 0.35),
    "footprint_outline": (0.0, 1.0, 1.0, 1.0),
    "footprint_hole": (1.0, 0.05, 0.05, 1.0),
    "block_entrance": (0.12, 0.85, 0.88, 1.0),
    "yard": (0.45, 0.82, 0.30, 1.0),
}


def argument_path() -> Path:
    if "--" in sys.argv:
        values = sys.argv[sys.argv.index("--") + 1:]
        if values:
            return Path(values[0]).resolve()
    return Path(__file__).resolve().parents[1] / "0_json" / "urban_scene_block_zone_prototypes.json"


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
        length = (dx * dx + dy * dy) ** 0.5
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


def filled_polygon(name: str, ring: list[list[float]], z: float, color: tuple[float, float, float, float], collection: bpy.types.Collection, props: dict) -> None:
    vertices = [(float(point[0]), float(point[1]), z) for point in ring[:-1]]
    if len(vertices) < 3:
        return
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], [list(range(len(vertices)))])
    mesh.materials.append(mat(f"{name}_material", color))
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    attributes(obj, props)


def filled_polygon_with_holes(
    name: str,
    polygon: dict,
    z: float,
    color: tuple[float, float, float, float],
    collection: bpy.types.Collection,
    props: dict,
) -> None:
    """Create a filled Blender mesh for a Polygon2D polygon preserving holes.

    Blender's simple face creation fills only an outer ring. For O-shape and
    courtyard footprints, use Blender's tessellator with the outer ring and all
    interior rings so the rendered area mesh has an actual void, not just a red
    outline drawn over a filled face.
    """
    from mathutils import Vector
    from mathutils.geometry import tessellate_polygon

    rings = [polygon.get("outer") or []] + (polygon.get("holes") or [])
    if not rings[0] or len(rings[0]) < 4:
        return
    vertices_2d: list[tuple[float, float]] = []
    tessellation_input = []
    for ring in rings:
        open_ring = ring[:-1] if len(ring) > 1 and ring[0] == ring[-1] else ring
        if len(open_ring) < 3:
            continue
        ring_vectors = []
        for point in open_ring:
            xy = (float(point[0]), float(point[1]))
            vertices_2d.append(xy)
            ring_vectors.append(Vector((xy[0], xy[1], z)))
        tessellation_input.append(ring_vectors)
    if not tessellation_input:
        return
    faces = tessellate_polygon(tessellation_input)
    vertices = [(x, y, z) for x, y in vertices_2d]
    if not faces:
        return
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(mat(f"{name}_material", color))
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    attributes(obj, props)


def render(scene: dict) -> None:
    generated = scene.get("generated") or {}
    blocks = (generated.get("block_zones") or {}).get("blocks") or []
    prototype_data = generated.get("block_zone_prototypes") or {}
    if not blocks or not prototype_data:
        raise ValueError("generated.block_zones and generated.block_zone_prototypes are required")
    root = reset_collection()
    input_layer = child("InputBlocks", root)
    buildable_layer = child("BuildableZones", root)
    prototype_layer = child("FirstFloorPrototypes", root)
    footprint_layer = child("CanonicalFootprints", root)
    building_zone_layer = child("BuildingBlockZones", root)
    street_zone_layer = child("StreetBlockZones", root)
    public_zone_layer = child("CornerPublicZones", root)
    for block in blocks:
        ring_strips(block["id"], block["polygon"], 0.55, 0.05, COLORS["input_block"], input_layer, {**block, "geometry_role": "input_block_boundary"})
    for zone in prototype_data.get("buildable_zones", []):
        for polygon in zone["polygon"]["polygons"]:
            ring_strips(zone["id"], polygon["outer"], 0.45, 0.10, COLORS["buildable_zone"], buildable_layer, {**zone, "geometry_role": "buildable_zone_boundary"})
            for hole in polygon["holes"]:
                ring_strips(f"{zone['id']}_hole", hole, 0.35, 0.10, COLORS["buildable_zone"], buildable_layer, {**zone, "geometry_role": "buildable_zone_hole"})
    for zone in prototype_data.get("building_zones", []):
        for polygon in zone["geometry"]["polygons"]:
            ring_strips(zone["id"], polygon["outer"], 0.60, 0.13, COLORS["building"], building_zone_layer, {**zone, "geometry_role": "residential_building_block_zone"})
            for hole in polygon["holes"]:
                ring_strips(f"{zone['id']}_hole", hole, 0.45, 0.13, COLORS["building"], building_zone_layer, {**zone, "geometry_role": "residential_building_block_zone_hole"})
    for zone in prototype_data.get("street_zones", []):
        for polygon in zone["geometry"]["polygons"]:
            ring_strips(zone["id"], polygon["outer"], 0.40, 0.12, COLORS["street"], street_zone_layer, {**zone, "geometry_role": "residual_street_block_zone"})
            for hole in polygon["holes"]:
                ring_strips(f"{zone['id']}_hole", hole, 0.35, 0.12, COLORS["street"], street_zone_layer, {**zone, "geometry_role": "residual_street_block_zone_hole"})
    for prototype in prototype_data.get("mass_prototypes", []):
        for component in prototype["first_floor_components"]:
            color = COLORS[component["component_type"]]
            for polygon in component["geometry"]["polygons"]:
                ring_strips(f"{prototype['id']}_{component['component_type']}", polygon["outer"], 0.7, 0.15, color, prototype_layer, {**prototype, **component, "geometry_role": "first_floor_mass_prototype"})
                for hole in polygon["holes"]:
                    ring_strips(f"{prototype['id']}_{component['component_type']}_hole", hole, 0.55, 0.15, color, prototype_layer, {**prototype, **component, "geometry_role": "first_floor_mass_prototype_hole"})
    for footprint in prototype_data.get("footprints", []):
        for polygon_index, polygon in enumerate(footprint["geometry"]["polygons"], start=1):
            props = {**footprint, "geometry_role": "canonical_first_floor_footprint", "footprint_polygon_index": polygon_index}
            filled_polygon_with_holes(
                f"{footprint['id']}_footprint_area_{polygon_index:02d}",
                polygon,
                0.235,
                COLORS["footprint"],
                footprint_layer,
                {**props, "geometry_role": "canonical_first_floor_footprint_area"},
            )
            ring_strips(f"{footprint['id']}_footprint_outline_{polygon_index:02d}", polygon["outer"], 0.95, 0.24, COLORS["footprint_outline"], footprint_layer, props)
            for hole_index, hole in enumerate(polygon.get("holes") or [], start=1):
                ring_strips(
                    f"{footprint['id']}_footprint_{polygon_index:02d}_hole_{hole_index:02d}",
                    hole,
                    1.1,
                    0.28,
                    COLORS["footprint_hole"],
                    footprint_layer,
                    {**props, "geometry_role": "canonical_first_floor_footprint_hole", "footprint_hole_index": hole_index},
                )
    for zone in prototype_data.get("public_zones", []):
        color = COLORS[zone["zone_type"]]
        for polygon in zone["geometry"]["polygons"]:
            ring_strips(zone["id"], polygon["outer"], 0.65, 0.20, color, public_zone_layer, {**zone, "geometry_role": f"corner_{zone['zone_type']}"})
            for hole in polygon["holes"]:
                ring_strips(f"{zone['id']}_hole", hole, 0.50, 0.20, color, public_zone_layer, {**zone, "geometry_role": f"corner_{zone['zone_type']}_hole"})
    print(f"[BlockZoneRenderer] blocks={len(blocks)} zones={len(prototype_data.get('buildable_zones', []))} prototypes={len(prototype_data.get('mass_prototypes', []))}")


def main() -> None:
    path = argument_path()
    with path.open(encoding="utf-8") as handle:
        render(json.load(handle))
    print(f"[BlockZoneRenderer] loaded: {path}")


if __name__ == "__main__":
    main()
