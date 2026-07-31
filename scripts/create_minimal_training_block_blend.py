"""Create a minimal Blender block for scenario-platform task labels.

Run with Blender:

    blender --background --python scripts/create_minimal_training_block_blend.py

The generated .blend contains V0 task-region and task-anchor labels using
custom properties:

    simworld:region_label
    simworld:anchor_label

Manual region/anchor ids are intentionally omitted so the future parser can
test stable automatic id generation.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import bpy
REPO_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = (
    REPO_ROOT
    / "outputs"
    / "scenario_platform"
    / "minimal_block"
    / "minimal_training_block.blend"
)
BLOCK_ID = "Block_Test_Minimal"


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()


def make_collection(name: str) -> bpy.types.Collection:
    collection = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(collection)
    return collection


def link_to_collection(obj: bpy.types.Object, collection: bpy.types.Collection) -> None:
    for existing in list(obj.users_collection):
        existing.objects.unlink(obj)
    collection.objects.link(obj)


def make_material(name: str, color: tuple[float, float, float, float]) -> bpy.types.Material:
    material = bpy.data.materials.new(name)
    material.diffuse_color = color
    return material


def assign_props(obj: bpy.types.Object, props: dict[str, object]) -> None:
    for key, value in props.items():
        obj[key] = value


def create_region(
    name: str,
    label: str,
    points: Iterable[tuple[float, float, float]],
    material: bpy.types.Material,
    collection: bpy.types.Collection,
) -> bpy.types.Object:
    vertices = list(points)
    mesh = bpy.data.meshes.new(f"{name}_mesh")
    mesh.from_pydata(vertices, [], [list(range(len(vertices)))])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(material)
    assign_props(
        obj,
        {
            "simworld:block_id": BLOCK_ID,
            "simworld:region_label": label,
            "simworld:authoring_role": "task_region",
        },
    )
    collection.objects.link(obj)
    return obj


def create_anchor(
    name: str,
    label: str,
    location: tuple[float, float, float],
    material: bpy.types.Material,
    collection: bpy.types.Collection,
    parent: bpy.types.Object | None = None,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, radius=0.35, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.data.name = f"{name}_mesh"
    obj.data.materials.append(material)
    assign_props(
        obj,
        {
            "simworld:block_id": BLOCK_ID,
            "simworld:anchor_label": label,
            "simworld:authoring_role": "task_anchor",
        },
    )
    if parent is not None:
        obj.parent = parent
    link_to_collection(obj, collection)
    return obj


def create_box(
    name: str,
    location: tuple[float, float, float],
    scale: tuple[float, float, float],
    material: bpy.types.Material,
    collection: bpy.types.Collection,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(material)
    link_to_collection(obj, collection)
    return obj


def create_label(
    text: str,
    location: tuple[float, float, float],
    collection: bpy.types.Collection,
    size: float = 0.8,
) -> bpy.types.Object:
    bpy.ops.object.text_add(location=location, rotation=(1.5708, 0.0, 0.0))
    obj = bpy.context.object
    obj.name = f"label_{text}"
    obj.data.body = text
    obj.data.align_x = "CENTER"
    obj.data.align_y = "CENTER"
    obj.data.size = size
    link_to_collection(obj, collection)
    return obj


def setup_camera_and_light() -> None:
    bpy.ops.object.light_add(type="SUN", location=(0.0, 0.0, 20.0))
    sun = bpy.context.object
    sun.name = "sun_overview"
    sun.data.energy = 2.0

    bpy.ops.object.camera_add(location=(18.0, -42.0, 38.0), rotation=(1.05, 0.0, 0.42))
    camera = bpy.context.object
    bpy.context.scene.camera = camera
    camera.data.lens = 28


def main() -> None:
    clear_scene()

    region_collection = make_collection("TaskRegions")
    visual_collection = make_collection("VisualContext")

    mat_open_street = make_material("region_open_street", (0.18, 0.20, 0.23, 1.0))
    mat_covered_street = make_material("region_covered_street", (0.22, 0.28, 0.34, 1.0))
    mat_arcade_street = make_material("region_arcade_street", (0.30, 0.34, 0.39, 1.0))
    mat_plaza = make_material("region_plaza", (0.63, 0.54, 0.38, 1.0))
    mat_stairs = make_material("region_stairs_area", (0.85, 0.66, 0.22, 1.0))
    mat_corridor = make_material("region_corridor_walkway", (0.24, 0.50, 0.38, 1.0))
    mat_indoor = make_material("region_indoor_area", (0.42, 0.34, 0.56, 1.0))
    mat_outdoor = make_material("region_outdoor_area", (0.20, 0.42, 0.55, 1.0))
    mat_context = make_material("visual_context", (0.12, 0.12, 0.12, 1.0))

    open_street = create_region(
        "region_open_street",
        "open_street",
        [(-18, -2, 0), (18, -2, 0), (18, 2, 0), (-18, 2, 0)],
        mat_open_street,
        region_collection,
    )
    covered_street = create_region(
        "region_covered_street",
        "covered_street",
        [(-18, -8, 0), (0, -8, 0), (0, -4, 0), (-18, -4, 0)],
        mat_covered_street,
        region_collection,
    )
    arcade_street = create_region(
        "region_arcade_street",
        "arcade_street",
        [(0, -8, 0), (18, -8, 0), (18, -4, 0), (0, -4, 0)],
        mat_arcade_street,
        region_collection,
    )
    plaza = create_region(
        "region_plaza",
        "plaza",
        [(18, -6, 0), (30, -6, 0), (30, 6, 0), (18, 6, 0)],
        mat_plaza,
        region_collection,
    )
    stairs = create_region(
        "region_stairs_area",
        "stairs_area",
        [(30, 0.2, 0), (36, 0.2, 2), (36, 3.8, 2), (30, 3.8, 0)],
        mat_stairs,
        region_collection,
    )
    corridor = create_region(
        "region_corridor_walkway",
        "corridor_walkway",
        [(36, 0.5, 2), (48, 0.5, 2), (48, 3.5, 2), (36, 3.5, 2)],
        mat_corridor,
        region_collection,
    )
    outdoor = create_region(
        "region_outdoor_area",
        "outdoor_area",
        [(44, -4, 0), (50, -4, 0), (50, 0, 0), (44, 0, 0)],
        mat_outdoor,
        region_collection,
    )
    indoor = create_region(
        "region_indoor_area",
        "indoor_area",
        [(48, 0, 2), (58, 0, 2), (58, 7, 2), (48, 7, 2)],
        mat_indoor,
        region_collection,
    )

    # Visual stair treads are context geometry; the tagged task region is the
    # sloped quad above.
    step_count = 6
    for index in range(step_count):
        x = 30.5 + index
        z = (index + 0.5) * (2.0 / step_count)
        create_box(
            "visual_stair_step",
            (x, 2.0, z - 0.08),
            (0.95, 3.4, 0.16),
            mat_context,
            visual_collection,
        )

    # Visual covers/columns are context only; semantic region labels carry the
    # task meaning.
    create_box(
        "visual_covered_street_roof",
        (-9, -6, 2.8),
        (18.5, 4.5, 0.15),
        mat_context,
        visual_collection,
    )
    for index, x in enumerate((2.0, 6.0, 10.0, 14.0), start=1):
        create_box(
            "visual_arcade_column",
            (x, -7.4, 1.15),
            (0.25, 0.25, 2.3),
            mat_context,
            visual_collection,
        )

    # V0 reference block intentionally uses region-only authoring.
    # The future parser should infer endpoints, ordering, and connections from
    # region labels and geometry. Explicit task_anchor markers remain optional
    # for ambiguous real scenes, but are not required in this reference file.

    setup_camera_and_light()
    bpy.context.scene.unit_settings.system = "METRIC"
    bpy.context.scene.unit_settings.scale_length = 1.0

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUTPUT_PATH))
    print(f"[OK] Wrote {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
