"""Blender renderer for authored input geometry in urban_scene_input.json."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy


ROOT = "UrbanSceneInputPreview"
ROAD_CENTERLINE_WIDTH_M = 1.0
ARCADE_DEBUG_WIDTH_M = 3.0
POINT_RADIUS_M = 1.8
COLORS = {
    "road_surface": (0.24, 0.24, 0.24, 1.0),
    "road_centerline": (0.92, 0.80, 0.12, 1.0),
    "transit": (0.16, 0.74, 0.92, 1.0),
    "parcel_control": (0.92, 0.36, 0.16, 1.0),
    "arcade": (0.42, 0.78, 0.34, 1.0),
    "public_passage_access": (0.90, 0.18, 0.58, 1.0),
}


def argument_path() -> Path:
    if "--" in sys.argv:
        values = sys.argv[sys.argv.index("--") + 1:]
        if values:
            return Path(values[0]).resolve()
    return Path(__file__).resolve().parents[1] / "0_json" / "urban_scene_input.json"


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


def polyline_strip(name: str, points: list[list[float]], width: float, z: float, color: tuple[float, float, float, float], collection: bpy.types.Collection, props: dict) -> None:
    vertices, faces = [], []
    for start, end in zip(points, points[1:]):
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


def render(scene: dict) -> None:
    inputs = scene.get("inputs") or {}
    roads = inputs.get("roads") or []
    transit_nodes = inputs.get("transit_nodes") or []
    parcel_controls = ((inputs.get("planning_controls") or {}).get("parcel_controls") or [])
    urban_design_elements = inputs.get("urban_design_elements") or []
    root = reset_collection()
    road_surface_layer = child("InputRoadSurfaces", root)
    road_centerline_layer = child("InputRoadCenterlines", root)
    transit_layer = child("InputTransitNodes", root)
    parcel_layer = child("InputParcelControls", root)
    arcade_layer = child("InputArcades", root)
    public_passage_layer = child("InputPublicPassageAccess", root)

    for road in roads:
        polyline_strip(road["id"], road["centerline"], float(road["width_m"]), 0.00, COLORS["road_surface"], road_surface_layer, {**road, "geometry_role": "input_road_surface"})
        polyline_strip(f"{road['id']}_centerline", road["centerline"], ROAD_CENTERLINE_WIDTH_M, 0.02, COLORS["road_centerline"], road_centerline_layer, {**road, "geometry_role": "input_road_centerline"})
    for node in transit_nodes:
        filled_circle(node["id"], node["position"], POINT_RADIUS_M, 0.05, COLORS["transit"], transit_layer, {**node, "geometry_role": "input_transit_node"})
    for control in parcel_controls:
        filled_circle(control["id"], control["match_position"], POINT_RADIUS_M, 0.08, COLORS["parcel_control"], parcel_layer, {**control, "geometry_role": "input_parcel_control"})
    for element in urban_design_elements:
        if element["type"] == "arcade":
            polyline_strip(element["id"], element["geometry"]["points"], ARCADE_DEBUG_WIDTH_M, 0.10, COLORS["arcade"], arcade_layer, {**element, "geometry_role": "input_arcade"})
        elif element["type"] == "public_passage_access":
            filled_circle(element["id"], element["geometry"]["coordinates"], POINT_RADIUS_M, 0.12, COLORS["public_passage_access"], public_passage_layer, {**element, "geometry_role": "input_public_passage_access"})
    print(
        f"[InputRenderer] roads={len(roads)} transit_nodes={len(transit_nodes)} "
        f"parcel_controls={len(parcel_controls)} urban_design_elements={len(urban_design_elements)}"
    )


def main() -> None:
    path = argument_path()
    with path.open(encoding="utf-8") as handle:
        render(json.load(handle))
    print(f"[InputRenderer] loaded: {path}")


if __name__ == "__main__":
    main()
