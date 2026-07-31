#!/usr/bin/env python3
"""Inspect V0 scenario region labels in a USD stage."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any


SUPPORTED_REGION_LABELS = {
    "open_street",
    "covered_street",
    "arcade_street",
    "corridor_walkway",
    "plaza",
    "stairs_area",
    "indoor_area",
    "outdoor_area",
    "ramp_area",
    "entrance",
}


def _argv_after_blender_separator(argv: list[str]) -> list[str]:
    if "--" in argv:
        return argv[argv.index("--") + 1 :]
    return argv[1:]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene-usd", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--indent", default=2, type=int)
    return parser.parse_args(_argv_after_blender_separator(sys.argv) if argv is None else argv)


def _load_pxr_modules() -> tuple[Any, Any, Any, Any]:
    try:
        from pxr import Gf, Usd, UsdGeom  # type: ignore
    except ImportError as exc:
        raise ImportError("OpenUSD Python bindings are required; run this with Blender.") from exc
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


def _numeric(value: float) -> float:
    return round(float(value), 4)


def _mesh_summary(Gf: Any, UsdGeom: Any, xform_cache: Any, mesh_prim: Any | None) -> dict[str, Any]:
    if mesh_prim is None:
        return {
            "mesh_path": None,
            "point_count": 0,
            "non_quad_mesh": False,
            "bbox_min": None,
            "bbox_max": None,
        }

    mesh = UsdGeom.Mesh(mesh_prim)
    raw_points = mesh.GetPointsAttr().Get() or []
    if not raw_points:
        return {
            "mesh_path": str(mesh_prim.GetPath()),
            "point_count": 0,
            "non_quad_mesh": False,
            "bbox_min": None,
            "bbox_max": None,
        }

    world_matrix = xform_cache.GetLocalToWorldTransform(mesh_prim)
    points = [
        tuple(float(value) for value in world_matrix.Transform(Gf.Vec3d(point[0], point[1], point[2])))
        for point in raw_points
    ]
    return {
        "mesh_path": str(mesh_prim.GetPath()),
        "point_count": len(raw_points),
        "non_quad_mesh": len(raw_points) != 4,
        "bbox_min": [_numeric(min(point[index] for point in points)) for index in range(3)],
        "bbox_max": [_numeric(max(point[index] for point in points)) for index in range(3)],
    }


def _simworld_attrs(attr_names: list[str], matching_attrs: dict[str, Any]) -> dict[str, Any]:
    return {
        name: matching_attrs.get(name)
        for name in attr_names
        if name.startswith("simworld:")
    }


def inspect_stage(scene_usd: Path) -> dict[str, Any]:
    Gf, Usd, UsdGeom, time_code = _load_pxr_modules()
    stage = Usd.Stage.Open(str(scene_usd))
    if stage is None:
        raise RuntimeError(f"Failed to open USD stage: {scene_usd}")

    xform_cache = UsdGeom.XformCache(time_code)
    regions: list[dict[str, Any]] = []
    region_named_prims: list[dict[str, Any]] = []
    simworld_attrs: list[dict[str, Any]] = []

    for prim in stage.Traverse():
        attrs = prim.GetAttributes()
        attr_names = [attr.GetName() for attr in attrs]
        label_attr = prim.GetAttribute("simworld:region_label")
        label = label_attr.Get() if label_attr else None

        matching_attrs: dict[str, Any] = {}
        for attr in attrs:
            name = attr.GetName()
            if "simworld" in name.lower() or "region" in name.lower() or "label" in name.lower():
                try:
                    matching_attrs[name] = attr.Get()
                except Exception as exc:  # noqa: BLE001
                    matching_attrs[name] = f"<ERROR {exc}>"

        if any(name.startswith("simworld:") for name in attr_names):
            simworld_attrs.append(
                {
                    "prim_path": str(prim.GetPath()),
                    "type": prim.GetTypeName(),
                    "attrs": _simworld_attrs(attr_names, matching_attrs),
                }
            )

        inferred_label = _label_from_region_name(prim.GetName())
        mesh_prim = _first_mesh_descendant(Usd, prim)
        if "region" in prim.GetName().lower() or matching_attrs:
            region_named_prims.append(
                {
                    "prim_path": str(prim.GetPath()),
                    "type": prim.GetTypeName(),
                    "attrs": matching_attrs,
                    "inferred_label_from_name": inferred_label,
                    "supported_inferred_label": inferred_label in SUPPORTED_REGION_LABELS
                    if inferred_label
                    else False,
                    **_mesh_summary(Gf, UsdGeom, xform_cache, mesh_prim),
                }
            )

        if not label:
            continue

        regions.append(
            {
                "prim_path": str(prim.GetPath()),
                "type": prim.GetTypeName(),
                "label": label,
                "supported_label": label in SUPPORTED_REGION_LABELS,
                **_mesh_summary(Gf, UsdGeom, xform_cache, mesh_prim),
                "block_id": prim.GetAttribute("simworld:block_id").Get()
                if prim.GetAttribute("simworld:block_id")
                else None,
                "authoring_role": prim.GetAttribute("simworld:authoring_role").Get()
                if prim.GetAttribute("simworld:authoring_role")
                else None,
            }
        )

    label_counts = Counter(region["label"] for region in regions)
    inferred_label_counts = Counter(
        item["inferred_label_from_name"]
        for item in region_named_prims
        if item["inferred_label_from_name"]
    )
    return {
        "scene_usd": str(scene_usd),
        "summary": {
            "region_count": len(regions),
            "supported_region_count": sum(1 for region in regions if region["supported_label"]),
            "unknown_label_count": sum(1 for region in regions if not region["supported_label"]),
            "non_quad_region_count": sum(1 for region in regions if region["non_quad_mesh"]),
            "region_named_prim_count": len(region_named_prims),
            "supported_region_named_prim_count": sum(
                1 for item in region_named_prims if item["supported_inferred_label"]
            ),
            "unsupported_region_named_prim_count": sum(
                1
                for item in region_named_prims
                if "region_" in item["prim_path"].split("/")[-1].lower()
                and not item["supported_inferred_label"]
            ),
            "non_quad_region_named_prim_count": sum(
                1 for item in region_named_prims if item["non_quad_mesh"]
            ),
            "simworld_attr_prim_count": len(simworld_attrs),
            "by_label": dict(sorted(label_counts.items())),
            "by_inferred_label_from_name": dict(sorted(inferred_label_counts.items())),
        },
        "regions": regions,
        "simworld_attrs": simworld_attrs,
        "region_named_prims": region_named_prims[:200],
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    scene_usd = args.scene_usd.expanduser().resolve()
    report = inspect_stage(scene_usd)
    if args.output:
        output = args.output.expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=args.indent) + "\n", encoding="utf-8")
        print(f"[OK] Wrote label inspection: {output}")
    summary = report["summary"]
    print(
        "[OK] "
        f"regions={summary['region_count']} "
        f"supported={summary['supported_region_count']} "
        f"unknown={summary['unknown_label_count']} "
        f"non_quad={summary['non_quad_region_count']} "
        f"simworld_attr_prims={summary['simworld_attr_prim_count']} "
        f"region_named_prims={summary['region_named_prim_count']} "
        f"supported_named={summary['supported_region_named_prim_count']} "
        f"unsupported_named={summary['unsupported_region_named_prim_count']} "
        f"non_quad_named={summary['non_quad_region_named_prim_count']}"
    )
    print(f"     by_label={summary['by_label']}")
    print(f"     by_inferred_label_from_name={summary['by_inferred_label_from_name']}")
    return 0 if summary["region_count"] or summary["supported_region_named_prim_count"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
