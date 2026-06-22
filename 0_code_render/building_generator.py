"""Blender renderer for building_generator.py output."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import bpy


ROOT = "BuildingGeneratorPreview"
COLORS = {
    "footprint_fill": (0.08, 0.65, 0.95, 0.28),
    "footprint_outline": (0.02, 0.85, 1.0, 1.0),
    "footprint_hole": (1.0, 0.05, 0.05, 1.0),
    "street_geometry": (0.20, 0.38, 0.62, 0.65),
    "facade_segment": (1.0, 0.62, 0.12, 1.0),
    "entrance_segment": (1.0, 0.0, 0.85, 1.0),
    "residential_model": (0.72, 0.78, 0.92, 0.42),
    "commercial_model": (0.88, 0.72, 0.38, 0.42),
    "residential_mass": (0.45, 0.58, 0.95, 0.55),
    "commercial_base_mass": (0.95, 0.62, 0.18, 0.55),
    "commercial_upper_mass": (0.98, 0.82, 0.32, 0.45),
}


def argument_path() -> Path:
    if "--" in sys.argv:
        values = sys.argv[sys.argv.index("--") + 1:]
        if values:
            return Path(values[0]).resolve()
    return Path(__file__).resolve().parents[1] / "0_json" / "urban_scene_buildings.json"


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


def material(name: str, color: tuple[float, float, float, float]) -> bpy.types.Material:
    value = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    value.diffuse_color = color
    return value


def attach_properties(obj: bpy.types.Object, values: dict) -> None:
    for key, value in values.items():
        stored = value if isinstance(value, (str, float, int, bool)) else json.dumps(value, ensure_ascii=False)
        obj[key] = stored
        if obj.data:
            obj.data[key] = stored


def ring_strip(
    name: str,
    ring: list[list[float]],
    width: float,
    z: float,
    color: tuple[float, float, float, float],
    collection: bpy.types.Collection,
    props: dict,
) -> None:
    import math

    vertices: list[tuple[float, float, float]] = []
    faces: list[list[int]] = []
    for start, end in zip(ring, ring[1:]):
        dx = float(end[0]) - float(start[0])
        dy = float(end[1]) - float(start[1])
        length = math.hypot(dx, dy)
        if length <= 1e-9:
            continue
        nx = -dy / length * width * 0.5
        ny = dx / length * width * 0.5
        base = len(vertices)
        vertices.extend(
            [
                (float(start[0]) + nx, float(start[1]) + ny, z),
                (float(end[0]) + nx, float(end[1]) + ny, z),
                (float(end[0]) - nx, float(end[1]) - ny, z),
                (float(start[0]) - nx, float(start[1]) - ny, z),
            ]
        )
        faces.append([base, base + 1, base + 2, base + 3])
    if not vertices:
        return
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(material(f"{name}_material", color))
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    attach_properties(obj, props)


def flat_polygon(
    name: str,
    ring: list[list[float]],
    z: float,
    color: tuple[float, float, float, float],
    collection: bpy.types.Collection,
    props: dict,
) -> None:
    vertices = [(float(point[0]), float(point[1]), z) for point in ring[:-1]]
    if len(vertices) < 3:
        return
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], [list(range(len(vertices)))])
    mesh.materials.append(material(f"{name}_material", color))
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    attach_properties(obj, props)


def extruded_polygon(
    name: str,
    ring: list[list[float]],
    height: float,
    color: tuple[float, float, float, float],
    collection: bpy.types.Collection,
    props: dict,
) -> None:
    points = [(float(point[0]), float(point[1])) for point in ring[:-1]]
    if len(points) < 3:
        return
    bottom = [(x, y, 0.0) for x, y in points]
    top = [(x, y, height) for x, y in points]
    vertices = bottom + top
    n = len(points)
    faces = [list(range(n)), list(range(n, 2 * n))]
    for index in range(n):
        faces.append([index, (index + 1) % n, n + (index + 1) % n, n + index])
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(material(f"{name}_material", color))
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    attach_properties(obj, props)


def render(scene: dict) -> None:
    buildings = ((scene.get("generated") or {}).get("buildings") or {})
    if not buildings:
        raise ValueError("generated.buildings is required")
    root = reset_collection()
    footprint_layer = child("Footprints", root)
    street_layer = child("StreetGeometry", root)
    facade_layer = child("FacadeSegments", root)
    entrance_layer = child("BuildingEntranceSegments", root)
    model_layer = child("RelatedBuildingModels", root)
    mass_layer = child("BlockBuildingMassModels", root)

    for footprint in buildings.get("footprints") or []:
        geometry = footprint.get("geometry") or {}
        for polygon_index, polygon in enumerate(geometry.get("polygons") or [], start=1):
            flat_polygon(
                f"{footprint['id']}_fill_{polygon_index:02d}",
                polygon["outer"],
                0.05,
                COLORS["footprint_fill"],
                footprint_layer,
                {**footprint, "geometry_role": "building_generator_source_footprint_fill"},
            )
            ring_strip(
                f"{footprint['id']}_outline_{polygon_index:02d}",
                polygon["outer"],
                0.5,
                0.08,
                COLORS["footprint_outline"],
                footprint_layer,
                {**footprint, "geometry_role": "building_generator_source_footprint_outline"},
            )
            for hole_index, hole in enumerate(polygon.get("holes") or [], start=1):
                ring_strip(
                    f"{footprint['id']}_hole_{polygon_index:02d}_{hole_index:02d}",
                    hole,
                    0.7,
                    0.12,
                    COLORS["footprint_hole"],
                    footprint_layer,
                    {
                        **footprint,
                        "geometry_role": "building_generator_source_footprint_hole",
                        "footprint_polygon_index": polygon_index,
                        "footprint_hole_index": hole_index,
                    },
                )

    for street in buildings.get("street_geometry") or []:
        for polygon_index, polygon in enumerate((street.get("geometry") or {}).get("polygons") or [], start=1):
            flat_polygon(
                f"{street['id']}_{polygon_index:02d}",
                polygon["outer"],
                0.02,
                COLORS["street_geometry"],
                street_layer,
                {**street, "geometry_role": "building_generator_street_geometry"},
            )

    for facade in buildings.get("building_facade_geometry") or []:
        points = ((facade.get("geometry") or {}).get("points") or [])
        if len(points) == 2:
            ring_strip(
                facade["id"],
                points,
                0.45,
                0.18,
                COLORS["facade_segment"],
                facade_layer,
                {**facade, "geometry_role": "building_generator_facade_segment"},
            )

    for group in buildings.get("building_entrance_groups") or []:
        segment = group.get("building_entrance_segment") or {}
        points = ((segment.get("geometry") or {}).get("points") or [])
        if len(points) == 2:
            ring_strip(
                segment["id"],
                points,
                1.0,
                0.35,
                COLORS["entrance_segment"],
                entrance_layer,
                {**group, "geometry_role": "building_generator_building_entrance_segment"},
            )
        models = group.get("related_building_models") or [group.get("related_building_model") or {}]
        for model in models:
            geometry = model.get("base_geometry") or {}
            height = float(model.get("height_m") or 0.0)
            z_base = float(model.get("z_base_m") or 0.0)
            color = COLORS["commercial_model"] if group.get("land_use") in {"B", "B1", "B2"} else COLORS["residential_model"]
            for polygon_index, polygon in enumerate(geometry.get("polygons") or [], start=1):
                points = [(float(point[0]), float(point[1])) for point in polygon["outer"][:-1]]
                if len(points) < 3:
                    continue
                bottom = [(x, y, z_base) for x, y in points]
                top = [(x, y, z_base + height) for x, y in points]
                vertices = bottom + top
                n = len(points)
                faces = [list(range(n)), list(range(n, 2 * n))]
                for index in range(n):
                    faces.append([index, (index + 1) % n, n + (index + 1) % n, n + index])
                name = f"{model['id']}_{polygon_index:02d}"
                mesh = bpy.data.meshes.new(name)
                mesh.from_pydata(vertices, [], faces)
                mesh.materials.append(material(f"{name}_material", color))
                obj = bpy.data.objects.new(name, mesh)
                model_layer.objects.link(obj)
                attach_properties(obj, {**group, **model, "geometry_role": "building_generator_related_building_context_model"})

    for group in buildings.get("building_mass_groups") or []:
        for model in group.get("models") or []:
            geometry = model.get("base_geometry") or {}
            height = float(model.get("height_m") or 0.0)
            z_base = float(model.get("z_base_m") or 0.0)
            color = COLORS["residential_mass"]
            if group.get("land_use") in {"B", "B1", "B2"}:
                color = COLORS["commercial_upper_mass"] if z_base > 0.0 else COLORS["commercial_base_mass"]
            for polygon_index, polygon in enumerate(geometry.get("polygons") or [], start=1):
                shifted = [
                    [point[0], point[1], z_base]
                    if len(point) > 2
                    else point
                    for point in polygon["outer"]
                ]
                # extruded_polygon expects XY rings and starts at z=0. Create the mesh
                # directly here so stacked commercial upper floors sit above the base.
                points = [(float(point[0]), float(point[1])) for point in shifted[:-1]]
                if len(points) < 3:
                    continue
                bottom = [(x, y, z_base) for x, y in points]
                top = [(x, y, z_base + height) for x, y in points]
                vertices = bottom + top
                n = len(points)
                faces = [list(range(n)), list(range(n, 2 * n))]
                for index in range(n):
                    faces.append([index, (index + 1) % n, n + (index + 1) % n, n + index])
                name = f"{model['id']}_{polygon_index:02d}"
                mesh = bpy.data.meshes.new(name)
                mesh.from_pydata(vertices, [], faces)
                mesh.materials.append(material(f"{name}_material", color))
                obj = bpy.data.objects.new(name, mesh)
                mass_layer.objects.link(obj)
                attach_properties(obj, {**group, **model, "geometry_role": "building_generator_block_building_mass_model"})


def main() -> None:
    path = argument_path()
    scene = json.loads(path.read_text(encoding="utf-8"))
    render(scene)
    print(f"Rendered building generator output from {path}")


if __name__ == "__main__":
    main()
