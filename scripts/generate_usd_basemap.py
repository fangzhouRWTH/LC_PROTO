#!/usr/bin/env python3
"""Generate an automatic 2D basemap from USD geometry.

This is a scheme-2 prototype: it does not require hand-authored floor-plan
images. It projects upward-facing mesh faces into XY space and writes a compact
JSON plus an optional standalone HTML preview. Semantic names may influence
layer styling, but no source labels are rendered on the map.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable


SCHEMA_VERSION = "simworld.geometry_basemap.v0"
GENERATOR_NAME = "scripts/generate_usd_basemap.py"
GENERATOR_VERSION = "0.1.0"


def _argv_after_blender_separator(argv: list[str]) -> list[str]:
    if "--" in argv:
        return argv[argv.index("--") + 1 :]
    return argv[1:]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate a top-down 2D basemap from USD geometry.",
    )
    parser.add_argument("--scene-usd", required=True, type=Path)
    parser.add_argument("--output-json", required=True, type=Path)
    parser.add_argument("--output-html", type=Path, default=None)
    parser.add_argument("--min-area-m2", type=float, default=2.0)
    parser.add_argument("--normal-z-min", type=float, default=0.72)
    parser.add_argument("--max-polygons", type=int, default=2500)
    parser.add_argument("--max-face-vertices", type=int, default=24)
    parser.add_argument("--title", default="Geometry Basemap")
    parser.add_argument("--indent", type=int, default=2)
    return parser.parse_args(_argv_after_blender_separator(sys.argv) if argv is None else argv)


def _rounded(value: float) -> float:
    return round(float(value), 4)


def _rounded_point(point: Iterable[float]) -> list[float]:
    return [_rounded(value) for value in point]


def _shoelace_area_xy(points: list[tuple[float, float, float]]) -> float:
    area = 0.0
    for a, b in zip(points, [*points[1:], points[0]]):
        area += a[0] * b[1] - b[0] * a[1]
    return abs(area) * 0.5


def _newell_normal(points: list[tuple[float, float, float]]) -> tuple[float, float, float]:
    nx = ny = nz = 0.0
    for current, nxt in zip(points, [*points[1:], points[0]]):
        nx += (current[1] - nxt[1]) * (current[2] + nxt[2])
        ny += (current[2] - nxt[2]) * (current[0] + nxt[0])
        nz += (current[0] - nxt[0]) * (current[1] + nxt[1])
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    if length <= 1e-9:
        return (0.0, 0.0, 0.0)
    return (nx / length, ny / length, nz / length)


def _bbox_xy(points: list[tuple[float, float, float]]) -> tuple[tuple[float, float], tuple[float, float]]:
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return (min(xs), min(ys)), (max(xs), max(ys))


def _category_for_prim_path(prim_path: str) -> str:
    lower = prim_path.lower()
    if "water" in lower or "pool" in lower:
        return "water"
    if "corridor" in lower or "bridge" in lower:
        return "elevated_walkway"
    if "ground" in lower or "plaza" in lower or "floor" in lower or "road" in lower:
        return "walkable_surface"
    if "building" in lower or "tower" in lower or "podium" in lower:
        return "building_surface"
    return "other_surface"


def _load_pxr_modules() -> tuple[Any, Any, Any, Any]:
    try:
        from pxr import Gf, Usd, UsdGeom  # type: ignore
    except ImportError as exc:
        raise ImportError(
            "OpenUSD Python bindings are required. Run with Blender, e.g. "
            "`blender --background --python scripts/generate_usd_basemap.py -- ...`."
        ) from exc
    return Gf, Usd, UsdGeom, Usd.TimeCode.Default()


def _extract_polygons(args: argparse.Namespace) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    Gf, Usd, UsdGeom, time_code = _load_pxr_modules()
    scene_usd = args.scene_usd.expanduser().resolve()
    stage = Usd.Stage.Open(str(scene_usd))
    if stage is None:
        raise RuntimeError(f"Failed to open USD stage: {scene_usd}")

    xform_cache = UsdGeom.XformCache(time_code)
    polygons: list[dict[str, Any]] = []
    mesh_count = 0
    skipped_faces = Counter()
    total_faces = 0

    for prim in stage.Traverse():
        if prim.GetTypeName() != "Mesh":
            continue
        mesh_count += 1
        mesh = UsdGeom.Mesh(prim)
        points_attr = mesh.GetPointsAttr().Get() or []
        counts = list(mesh.GetFaceVertexCountsAttr().Get() or [])
        indices = list(mesh.GetFaceVertexIndicesAttr().Get() or [])
        if not points_attr or not counts or not indices:
            skipped_faces["empty_mesh"] += 1
            continue

        world = xform_cache.GetLocalToWorldTransform(prim)
        prim_path = str(prim.GetPath())
        category = _category_for_prim_path(prim_path)
        cursor = 0
        for face_index, count in enumerate(counts):
            total_faces += 1
            face_indices = indices[cursor : cursor + count]
            cursor += count
            if count < 3:
                skipped_faces["small_vertex_count"] += 1
                continue
            if count > args.max_face_vertices:
                skipped_faces["too_many_vertices"] += 1
                continue

            try:
                world_points = [
                    tuple(float(value) for value in world.Transform(Gf.Vec3d(points_attr[index][0], points_attr[index][1], points_attr[index][2])))
                    for index in face_indices
                ]
            except IndexError:
                skipped_faces["bad_indices"] += 1
                continue

            normal = _newell_normal(world_points)
            if normal[2] < args.normal_z_min:
                skipped_faces["not_upward"] += 1
                continue
            area = _shoelace_area_xy(world_points)
            if area < args.min_area_m2:
                skipped_faces["small_area"] += 1
                continue

            z_values = [point[2] for point in world_points]
            bbox_min, bbox_max = _bbox_xy(world_points)
            polygons.append(
                {
                    "polygon_id": f"poly_{len(polygons) + 1:05d}",
                    "category": category,
                    "source_prim_path": prim_path,
                    "source_face_index": face_index,
                    "area_m2": _rounded(area),
                    "z_mean": _rounded(sum(z_values) / len(z_values)),
                    "z_min": _rounded(min(z_values)),
                    "z_max": _rounded(max(z_values)),
                    "normal": _rounded_point(normal),
                    "bbox_min": [_rounded(bbox_min[0]), _rounded(bbox_min[1])],
                    "bbox_max": [_rounded(bbox_max[0]), _rounded(bbox_max[1])],
                    "points": [[_rounded(point[0]), _rounded(point[1])] for point in world_points],
                }
            )

    polygons.sort(key=lambda item: (item["category"], -float(item["area_m2"]), item["source_prim_path"]))
    clipped = polygons[: args.max_polygons]
    bounds = _bounds_for_polygons(clipped)
    summary = {
        "source_scene_usd": str(scene_usd),
        "mesh_count": mesh_count,
        "total_faces": total_faces,
        "accepted_polygons": len(polygons),
        "written_polygons": len(clipped),
        "clipped_by_max_polygons": len(polygons) > len(clipped),
        "by_category": dict(sorted(Counter(item["category"] for item in clipped).items())),
        "skipped_faces": dict(sorted(skipped_faces.items())),
        "bounds_xy": bounds,
    }
    return clipped, summary


def _bounds_for_polygons(polygons: list[dict[str, Any]]) -> dict[str, list[float]]:
    if not polygons:
        return {"min": [0.0, 0.0], "max": [1.0, 1.0]}
    xs: list[float] = []
    ys: list[float] = []
    for polygon in polygons:
        for x, y in polygon["points"]:
            xs.append(float(x))
            ys.append(float(y))
    return {
        "min": [_rounded(min(xs)), _rounded(min(ys))],
        "max": [_rounded(max(xs)), _rounded(max(ys))],
    }


def build_basemap(args: argparse.Namespace) -> dict[str, Any]:
    polygons, summary = _extract_polygons(args)
    return {
        "schema_version": SCHEMA_VERSION,
        "generator": {
            "name": GENERATOR_NAME,
            "version": GENERATOR_VERSION,
            "parameters": {
                "min_area_m2": args.min_area_m2,
                "normal_z_min": args.normal_z_min,
                "max_polygons": args.max_polygons,
                "max_face_vertices": args.max_face_vertices,
            },
        },
        "summary": summary,
        "polygons": polygons,
    }


def _json_for_script(data: object) -> str:
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")


def render_html(basemap: dict[str, Any], title: str) -> str:
    data_json = _json_for_script(basemap)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{title}</title>
  <style>
    html, body {{
      height: 100%;
    }}
    body {{
      margin: 0;
      overflow: hidden;
      background: #f5f7f4;
      color: #18201c;
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      font-size: 14px;
      letter-spacing: 0;
    }}
    .app {{
      display: grid;
      grid-template-columns: 320px minmax(0, 1fr);
      height: 100vh;
      min-height: 0;
    }}
    aside {{
      min-height: 0;
      overflow: auto;
      border-right: 1px solid #d7ded7;
      background: #ffffff;
      padding: 18px;
    }}
    h1 {{
      margin: 0 0 14px;
      font-size: 18px;
      line-height: 1.25;
    }}
    .meta {{
      display: flex;
      flex-wrap: wrap;
      gap: 7px;
      margin-bottom: 18px;
    }}
    .pill {{
      display: inline-flex;
      border: 1px solid #d7ded7;
      border-radius: 999px;
      padding: 4px 8px;
      color: #647067;
      font-size: 12px;
      white-space: nowrap;
    }}
    .section-title {{
      margin: 18px 0 8px;
      color: #647067;
      font-size: 12px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.08em;
    }}
    .row {{
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 10px;
      padding: 7px 0;
      border-bottom: 1px solid #edf1ed;
    }}
    .row span:first-child {{
      color: #647067;
    }}
    .map-wrap {{
      min-width: 0;
      min-height: 0;
      padding: 18px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}
    .toolbar {{
      min-height: 32px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
    }}
    .toolbar-title {{
      font-weight: 700;
      overflow-wrap: anywhere;
    }}
    .map-shell {{
      flex: 1;
      min-height: 0;
      background: #ffffff;
      border: 1px solid #d7ded7;
      border-radius: 8px;
      overflow: hidden;
      box-shadow: 0 10px 30px rgba(19, 37, 31, 0.08);
    }}
    svg {{
      width: 100%;
      height: 100%;
      display: block;
    }}
    .poly {{
      stroke: rgba(24, 32, 28, 0.26);
      stroke-width: 1;
      vector-effect: non-scaling-stroke;
    }}
    @media (max-width: 880px) {{
      body {{
        overflow: auto;
      }}
      .app {{
        grid-template-columns: 1fr;
        height: auto;
      }}
      .map-wrap {{
        height: 70vh;
      }}
    }}
  </style>
</head>
<body>
  <div class="app">
    <aside>
      <h1 id="title"></h1>
      <div id="meta" class="meta"></div>
      <div class="section-title">Extraction</div>
      <div id="stats"></div>
      <div class="section-title">Layer Counts</div>
      <div id="counts"></div>
    </aside>
    <main class="map-wrap">
      <div class="toolbar">
        <div id="toolbarTitle" class="toolbar-title"></div>
        <div>No source labels rendered</div>
      </div>
      <div class="map-shell">
        <svg id="map" viewBox="0 0 1000 700"></svg>
      </div>
    </main>
  </div>
  <script id="basemap-data" type="application/json">{data_json}</script>
  <script>
    const basemap = JSON.parse(document.getElementById('basemap-data').textContent);
    const polygons = basemap.polygons || [];
    const summary = basemap.summary || {{}};
    const bounds = summary.bounds_xy || {{ min: [0, 0], max: [1, 1] }};
    const colors = {{
      walkable_surface: '#c7ead6',
      elevated_walkway: '#b7d7f0',
      building_surface: '#d9dde2',
      water: '#9dd7f2',
      other_surface: '#eee7c8'
    }};

    function dom(name, className, text) {{
      const node = document.createElement(name);
      if (className) node.className = className;
      if (text !== undefined) node.textContent = text;
      return node;
    }}
    function svgEl(name, attrs) {{
      const node = document.createElementNS('http://www.w3.org/2000/svg', name);
      Object.entries(attrs).forEach(([key, value]) => node.setAttribute(key, value));
      return node;
    }}
    function project(point) {{
      const minX = bounds.min[0];
      const minY = bounds.min[1];
      const maxX = bounds.max[0];
      const maxY = bounds.max[1];
      const width = Math.max(1, maxX - minX);
      const height = Math.max(1, maxY - minY);
      const canvasW = 1000;
      const canvasH = 700;
      const pad = 34;
      const scale = Math.min((canvasW - pad * 2) / width, (canvasH - pad * 2) / height);
      const drawnW = width * scale;
      const drawnH = height * scale;
      const offX = (canvasW - drawnW) / 2;
      const offY = (canvasH - drawnH) / 2;
      return [
        offX + (point[0] - minX) * scale,
        canvasH - offY - (point[1] - minY) * scale
      ];
    }}
    function row(key, value) {{
      const r = dom('div', 'row');
      r.appendChild(dom('span', '', key));
      r.appendChild(dom('strong', '', String(value)));
      return r;
    }}
    document.getElementById('title').textContent = 'Block 0 Geometry Basemap';
    document.getElementById('toolbarTitle').textContent = summary.source_scene_usd || 'USD basemap';
    const meta = document.getElementById('meta');
    [
      `${{summary.mesh_count || 0}} meshes`,
      `${{summary.written_polygons || 0}} polygons`,
      basemap.schema_version || 'basemap'
    ].forEach((text) => meta.appendChild(dom('span', 'pill', text)));
    const stats = document.getElementById('stats');
    stats.appendChild(row('Total faces', summary.total_faces || 0));
    stats.appendChild(row('Accepted faces', summary.accepted_polygons || 0));
    stats.appendChild(row('Written faces', summary.written_polygons || 0));
    stats.appendChild(row('Clipped', summary.clipped_by_max_polygons ? 'yes' : 'no'));
    const counts = document.getElementById('counts');
    Object.entries(summary.by_category || {{}}).forEach(([key, value]) => counts.appendChild(row(key.replaceAll('_', ' '), value)));

    const svg = document.getElementById('map');
    polygons.forEach((poly) => {{
      const points = (poly.points || []).map((point) => project(point).join(',')).join(' ');
      svg.appendChild(svgEl('polygon', {{
        class: 'poly',
        points,
        fill: colors[poly.category] || colors.other_surface,
        opacity: poly.category === 'building_surface' ? '0.72' : '0.82'
      }}));
    }});
  </script>
</body>
</html>
"""


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    basemap = build_basemap(args)
    output_json = args.output_json.expanduser().resolve()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(basemap, indent=args.indent) + "\n", encoding="utf-8")
    print(f"[OK] Wrote basemap JSON: {output_json}")
    summary = basemap["summary"]
    print(
        f"     meshes={summary['mesh_count']} faces={summary['total_faces']} "
        f"accepted={summary['accepted_polygons']} written={summary['written_polygons']}"
    )
    print(f"     by_category={summary['by_category']}")

    if args.output_html is not None:
        output_html = args.output_html.expanduser().resolve()
        output_html.parent.mkdir(parents=True, exist_ok=True)
        output_html.write_text(render_html(basemap, args.title), encoding="utf-8")
        print(f"[OK] Wrote basemap HTML: {output_html}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
