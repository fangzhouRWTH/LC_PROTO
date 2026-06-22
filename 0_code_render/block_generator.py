"""Blender renderer for 0_code_generator/block_generator.py output.

Run from C:/total:
  blender --python ./0_code_render/block_generator.py -- ./0_json/urban_scene_block_zones.json
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy


ROOT_COLLECTION_NAME = "BlockGeneratorPreview"


def input_path_from_argv() -> Path:
    arguments = sys.argv
    if "--" in arguments:
        trailing = arguments[arguments.index("--") + 1:]
        if trailing:
            return Path(trailing[0]).resolve()
    return Path(__file__).resolve().parents[1] / "0_json" / "urban_scene_block_zones.json"


def delete_existing_collection(name: str) -> None:
    collection = bpy.data.collections.get(name)
    if collection is None:
        return
    for child in list(collection.children):
        collection.children.unlink(child)
    for obj in list(collection.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.collections.remove(collection)


def create_collection(name: str, parent: bpy.types.Collection) -> bpy.types.Collection:
    collection = bpy.data.collections.new(name)
    parent.children.link(collection)
    return collection


def material(name: str, color: tuple[float, float, float, float]) -> bpy.types.Material:
    existing = bpy.data.materials.get(name)
    if existing is not None:
        existing.diffuse_color = color
        return existing
    result = bpy.data.materials.new(name)
    result.diffuse_color = color
    return result


def append_attributes(obj: bpy.types.Object, attributes: dict) -> None:
    """Store source/generated attributes on both the Blender object and geometry."""
    for key, value in attributes.items():
        if key.startswith("_"):
            continue
        stored_value = value if isinstance(value, (str, int, float, bool)) else json.dumps(value, ensure_ascii=False)
        obj[key] = stored_value
        if obj.data is not None:
            obj.data[key] = stored_value


def create_polyline(
    name: str,
    coordinates: list[list[float]],
    collection: bpy.types.Collection,
    color: tuple[float, float, float, float],
    width: float,
    z: float,
    attributes: dict | None = None,
) -> bpy.types.Object:
    curve = bpy.data.curves.new(name, type="CURVE")
    curve.dimensions = "3D"
    curve.resolution_u = 1
    curve.bevel_depth = width * 0.5
    curve.bevel_resolution = 2
    spline = curve.splines.new("POLY")
    spline.points.add(len(coordinates) - 1)
    for point, coordinate in zip(spline.points, coordinates):
        point.co = (float(coordinate[0]), float(coordinate[1]), z, 1.0)
    obj = bpy.data.objects.new(name, curve)
    collection.objects.link(obj)
    obj.data.materials.append(material(f"{name}_material", color))
    append_attributes(obj, attributes or {})
    return obj


def create_road_quad(
    name: str,
    coordinates: list[list[float]],
    collection: bpy.types.Collection,
    width: float,
    color: tuple[float, float, float, float],
    z: float,
    attributes: dict | None = None,
) -> bpy.types.Object:
    """Render one straight road segment as a flat rectangular quadrilateral."""
    start = coordinates[0]
    end = coordinates[-1]
    dx = float(end[0]) - float(start[0])
    dy = float(end[1]) - float(start[1])
    length = math.hypot(dx, dy)
    if length <= 1e-9:
        raise ValueError(f"road segment {name} has zero length")
    nx = -dy / length * width * 0.5
    ny = dx / length * width * 0.5
    vertices = [
        (float(start[0]) + nx, float(start[1]) + ny, z),
        (float(end[0]) + nx, float(end[1]) + ny, z),
        (float(end[0]) - nx, float(end[1]) - ny, z),
        (float(start[0]) - nx, float(start[1]) - ny, z),
    ]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], [[0, 1, 2, 3]])
    mesh.materials.append(material(f"{name}_material", color))
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    append_attributes(obj, attributes or {})
    return obj


def create_block_polygon(
    name: str,
    ring: list[list[float]],
    collection: bpy.types.Collection,
    attributes: dict,
) -> bpy.types.Object:
    vertices = [(float(point[0]), float(point[1]), 0.03) for point in ring[:-1]]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], [list(range(len(vertices)))])
    mesh.materials.append(material("block_fill", (0.16, 0.58, 0.22, 0.55)))
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    append_attributes(obj, attributes)
    return obj


def create_intersection(
    name: str,
    position: list[float],
    collection: bpy.types.Collection,
    attributes: dict,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_circle_add(vertices=24, radius=1.2, fill_type="TRIFAN", location=(position[0], position[1], 0.03))
    obj = bpy.context.active_object
    obj.name = name
    for linked_collection in list(obj.users_collection):
        linked_collection.objects.unlink(obj)
    collection.objects.link(obj)
    obj.data.materials.append(material("intersection", (0.9, 0.18, 0.12, 1.0)))
    append_attributes(obj, attributes)
    return obj


def create_block_corner(
    name: str,
    position: list[float],
    collection: bpy.types.Collection,
    attributes: dict,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_circle_add(vertices=24, radius=0.8, fill_type="TRIFAN", location=(position[0], position[1], 0.05))
    obj = bpy.context.active_object
    obj.name = name
    for linked_collection in list(obj.users_collection):
        linked_collection.objects.unlink(obj)
    collection.objects.link(obj)
    obj.data.materials.append(material("block_corner", (0.20, 0.82, 0.95, 1.0)))
    append_attributes(obj, attributes)
    return obj


def render(scene: dict) -> None:
    block_zones = ((scene.get("generated") or {}).get("block_zones") or {})
    if not block_zones:
        raise ValueError("generated.block_zones is missing; run the generator first")

    delete_existing_collection(ROOT_COLLECTION_NAME)
    root = bpy.data.collections.new(ROOT_COLLECTION_NAME)
    bpy.context.scene.collection.children.link(root)
    input_roads_collection = create_collection("InputRoadNetwork", root)
    derived_roads_collection = create_collection("DerivedRoadSegments", root)
    blocks_collection = create_collection("Blocks", root)
    boundaries_collection = create_collection("BlockBoundaries", root)
    corners_collection = create_collection("BlockCorners", root)
    intersections_collection = create_collection("Intersections", root)

    for road in ((scene.get("inputs") or {}).get("roads") or []):
        centerline = road.get("centerline") or []
        width_m = float(road.get("width_m", 6.0))
        for index, (start, end) in enumerate(zip(centerline, centerline[1:])):
            attributes = dict(road)
            attributes.update({
                "geometry_role": "input_road_surface",
                "source_segment_index": index,
                "source_segment_centerline": [start, end],
            })
            create_road_quad(
                name=f"input_{road['id']}_{index + 1:02d}",
                coordinates=[start, end],
                collection=input_roads_collection,
                width=width_m,
                color=(0.10, 0.20, 0.32, 1.0),
                z=0.0,
                attributes=attributes,
            )

    for segment in (block_zones.get("road_network") or {}).get("road_segments", []):
        attributes = dict(segment)
        attributes["geometry_role"] = "derived_road_segment"
        create_road_quad(
            name=f"derived_{segment['id']}",
            coordinates=segment["centerline"],
            collection=derived_roads_collection,
            width=0.35,
            color=(0.98, 0.72, 0.12, 1.0),
            z=0.015,
            attributes=attributes,
        )

    for block in block_zones.get("blocks", []):
        block_attributes = dict(block)
        block_attributes["geometry_role"] = "road_width_adjusted_block"
        create_block_polygon(block["id"], block["polygon"], blocks_collection, block_attributes)
        create_polyline(
            name=f"{block['id']}_boundary",
            coordinates=block["polygon"],
            collection=boundaries_collection,
            color=(0.95, 0.82, 0.12, 1.0),
            width=0.35,
            z=0.08,
            attributes={
                "geometry_role": "road_width_adjusted_block_boundary",
                "block_id": block["id"],
                "area_sqm": block.get("area_sqm"),
                "boundary_offset_source": block.get("boundary_offset_source"),
            },
        )

    for intersection in block_zones.get("intersections", []):
        attributes = dict(intersection)
        attributes["geometry_role"] = "derived_intersection"
        create_intersection(intersection["id"], intersection["position"], intersections_collection, attributes)

    for corner in block_zones.get("corners", []):
        attributes = dict(corner)
        attributes["geometry_role"] = "rounded_block_corner"
        create_block_corner(corner["id"], corner["position"], corners_collection, attributes)

    print(
        "[BlockGeneratorRenderer] "
        f"input_roads={len((scene.get('inputs') or {}).get('roads', []))} "
        f"roads={len((block_zones.get('road_network') or {}).get('road_segments', []))} "
        f"blocks={len(block_zones.get('blocks', []))} "
        f"intersections={len(block_zones.get('intersections', []))} "
        f"corners={len(block_zones.get('corners', []))}"
    )


def main() -> None:
    input_path = input_path_from_argv()
    if not input_path.exists():
        raise FileNotFoundError(f"Generated scene JSON not found: {input_path}")
    with input_path.open("r", encoding="utf-8") as handle:
        render(json.load(handle))
    print(f"[BlockGeneratorRenderer] loaded: {input_path}")


if __name__ == "__main__":
    main()
