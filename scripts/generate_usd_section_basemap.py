#!/usr/bin/env python3
"""Generate a section-cut style 2D basemap from USD geometry.

This follows the modeling-tool idea of a horizontal cut plane. It extracts
polyline segments where mesh faces cross ``z`` and projects near-horizontal
surfaces in a small slab around the plane for context. Source labels and prim
names are not rendered in the HTML preview.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable


SCHEMA_VERSION = "simworld.section_basemap.v0"
GENERATOR_NAME = "scripts/generate_usd_section_basemap.py"
GENERATOR_VERSION = "0.1.0"


def _argv_after_blender_separator(argv: list[str]) -> list[str]:
    if "--" in argv:
        return argv[argv.index("--") + 1 :]
    return argv[1:]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a section-cut basemap from USD geometry.")
    parser.add_argument("--scene-usd", required=True, type=Path)
    parser.add_argument("--output-json", required=True, type=Path)
    parser.add_argument("--output-html", type=Path, default=None)
    parser.add_argument("--z", type=float, default=1.2)
    parser.add_argument("--surface-slab-m", type=float, default=0.08)
    parser.add_argument("--normal-z-min", type=float, default=0.86)
    parser.add_argument("--min-surface-area-m2", type=float, default=1.0)
    parser.add_argument("--min-segment-length-m", type=float, default=0.15)
    parser.add_argument("--max-exact-faces-per-mesh", type=int, default=150_000)
    parser.add_argument("--max-segments", type=int, default=30_000)
    parser.add_argument("--max-surfaces", type=int, default=2500)
    parser.add_argument(
        "--include-regex",
        default="construction|ground|plaza|corridor|bridge|road|podium|tower|building|water|pool",
    )
    parser.add_argument("--exclude-regex", default="")
    parser.add_argument("--title", default="Section Basemap")
    parser.add_argument("--indent", type=int, default=2)
    return parser.parse_args(_argv_after_blender_separator(sys.argv) if argv is None else argv)


def _load_pxr_modules() -> tuple[Any, Any, Any, Any]:
    try:
        from pxr import Gf, Usd, UsdGeom  # type: ignore
    except ImportError as exc:
        raise ImportError(
            "OpenUSD Python bindings are required. Run with Blender, e.g. "
            "`blender --background --python scripts/generate_usd_section_basemap.py -- ...`."
        ) from exc
    return Gf, Usd, UsdGeom, Usd.TimeCode.Default()


def _rounded(value: float) -> float:
    return round(float(value), 4)


def _rounded_point(point: Iterable[float]) -> list[float]:
    return [_rounded(value) for value in point]


def _distance_xy(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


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


def _category_for_path(path: str) -> str:
    lower = path.lower()
    if "water" in lower or "pool" in lower:
        return "water"
    if "roadmark" in lower or "road_mark" in lower:
        return "road_mark"
    if "corridor" in lower or "bridge" in lower:
        return "elevated_walkway"
    if "ground" in lower or "plaza" in lower or "road" in lower or "floor" in lower:
        return "walkable_surface"
    if "building" in lower or "tower" in lower or "podium" in lower:
        return "building_cut"
    return "other_cut"


def _should_include(path: str, include_re: re.Pattern[str], exclude_re: re.Pattern[str] | None) -> bool:
    if not include_re.search(path):
        return False
    return not (exclude_re and exclude_re.search(path))


def _face_plane_intersections(
    points: list[tuple[float, float, float]],
    z: float,
    eps: float = 1e-5,
) -> list[tuple[float, float]]:
    hits: list[tuple[float, float]] = []
    for a, b in zip(points, [*points[1:], points[0]]):
        za = a[2] - z
        zb = b[2] - z
        if abs(za) <= eps and abs(zb) <= eps:
            continue
        if abs(za) <= eps:
            hits.append((a[0], a[1]))
            continue
        if abs(zb) <= eps:
            hits.append((b[0], b[1]))
            continue
        if za * zb > 0.0:
            continue
        t = -za / (b[2] - a[2])
        hits.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))

    unique: list[tuple[float, float]] = []
    for hit in hits:
        if all(_distance_xy(hit, existing) > eps for existing in unique):
            unique.append(hit)
    return unique


def _bbox_fallback_segment(bbox_min: Any, bbox_max: Any, z: float) -> dict[str, Any]:
    x0, y0 = float(bbox_min[0]), float(bbox_min[1])
    x1, y1 = float(bbox_max[0]), float(bbox_max[1])
    return {
        "method": "bbox_fallback_large_mesh",
        "z": _rounded(z),
        "points": [
            [_rounded(x0), _rounded(y0)],
            [_rounded(x1), _rounded(y0)],
            [_rounded(x1), _rounded(y1)],
            [_rounded(x0), _rounded(y1)],
            [_rounded(x0), _rounded(y0)],
        ],
    }


def _bounds_for_items(segments: list[dict[str, Any]], surfaces: list[dict[str, Any]]) -> dict[str, list[float]]:
    xs: list[float] = []
    ys: list[float] = []
    for item in [*segments, *surfaces]:
        for x, y in item["points"]:
            xs.append(float(x))
            ys.append(float(y))
    if not xs:
        return {"min": [0.0, 0.0], "max": [1.0, 1.0]}
    return {"min": [_rounded(min(xs)), _rounded(min(ys))], "max": [_rounded(max(xs)), _rounded(max(ys))]}


def build_section_basemap(args: argparse.Namespace) -> dict[str, Any]:
    Gf, Usd, UsdGeom, time_code = _load_pxr_modules()
    scene_usd = args.scene_usd.expanduser().resolve()
    stage = Usd.Stage.Open(str(scene_usd))
    if stage is None:
        raise RuntimeError(f"Failed to open USD stage: {scene_usd}")

    include_re = re.compile(args.include_regex, re.IGNORECASE)
    exclude_re = re.compile(args.exclude_regex, re.IGNORECASE) if args.exclude_regex else None
    xform_cache = UsdGeom.XformCache(time_code)
    bbox_cache = UsdGeom.BBoxCache(time_code, ["default", "render", "proxy"], useExtentsHint=True)

    segments: list[dict[str, Any]] = []
    surfaces: list[dict[str, Any]] = []
    stats = Counter()
    by_category = Counter()

    for prim in stage.Traverse():
        if prim.GetTypeName() != "Mesh":
            continue
        prim_path = str(prim.GetPath())
        if not _should_include(prim_path, include_re, exclude_re):
            stats["skipped_by_name"] += 1
            continue
        stats["visited_meshes"] += 1
        category = _category_for_path(prim_path)
        bbox = bbox_cache.ComputeWorldBound(prim).ComputeAlignedBox()
        if bbox.IsEmpty():
            stats["empty_bbox"] += 1
            continue
        bbox_min = bbox.GetMin()
        bbox_max = bbox.GetMax()
        crosses_plane = float(bbox_min[2]) <= args.z <= float(bbox_max[2])
        near_surface_slab = float(bbox_min[2]) <= args.z + args.surface_slab_m and float(bbox_max[2]) >= args.z - args.surface_slab_m
        if not crosses_plane and not near_surface_slab:
            stats["outside_z_range"] += 1
            continue

        mesh = UsdGeom.Mesh(prim)
        points_attr = mesh.GetPointsAttr().Get() or []
        counts = list(mesh.GetFaceVertexCountsAttr().Get() or [])
        indices = list(mesh.GetFaceVertexIndicesAttr().Get() or [])
        stats["candidate_faces"] += len(counts)
        if not points_attr or not counts or not indices:
            stats["empty_mesh"] += 1
            continue
        if len(counts) > args.max_exact_faces_per_mesh:
            if crosses_plane and len(segments) < args.max_segments:
                item = _bbox_fallback_segment(bbox_min, bbox_max, args.z)
                item.update(
                    {
                        "segment_id": f"seg_{len(segments) + 1:05d}",
                        "category": category,
                        "source_prim_path": prim_path,
                        "source_face_index": None,
                    }
                )
                segments.append(item)
                by_category[category] += 1
            stats["large_mesh_bbox_fallback"] += 1
            continue

        world = xform_cache.GetLocalToWorldTransform(prim)
        cursor = 0
        for face_index, count in enumerate(counts):
            face_indices = indices[cursor : cursor + count]
            cursor += count
            if count < 3:
                stats["small_face"] += 1
                continue
            if count > 48:
                stats["large_ngon"] += 1
                continue
            try:
                world_points = [
                    tuple(
                        float(value)
                        for value in world.Transform(
                            Gf.Vec3d(points_attr[index][0], points_attr[index][1], points_attr[index][2])
                        )
                    )
                    for index in face_indices
                ]
            except IndexError:
                stats["bad_indices"] += 1
                continue

            z_values = [point[2] for point in world_points]
            if min(z_values) <= args.z <= max(z_values) and len(segments) < args.max_segments:
                hits = _face_plane_intersections(world_points, args.z)
                if len(hits) >= 2:
                    for a, b in zip(hits[0::2], hits[1::2]):
                        if _distance_xy(a, b) < args.min_segment_length_m:
                            stats["short_segment"] += 1
                            continue
                        segments.append(
                            {
                                "segment_id": f"seg_{len(segments) + 1:05d}",
                                "category": category,
                                "source_prim_path": prim_path,
                                "source_face_index": face_index,
                                "method": "exact_section",
                                "z": _rounded(args.z),
                                "points": [_rounded_point(a), _rounded_point(b)],
                            }
                        )
                        by_category[category] += 1
                        if len(segments) >= args.max_segments:
                            break

            if len(surfaces) >= args.max_surfaces:
                continue
            if max(abs(value - args.z) for value in z_values) > args.surface_slab_m:
                continue
            normal = _newell_normal(world_points)
            if normal[2] < args.normal_z_min:
                continue
            area = _shoelace_area_xy(world_points)
            if area < args.min_surface_area_m2:
                continue
            surfaces.append(
                {
                    "surface_id": f"surf_{len(surfaces) + 1:05d}",
                    "category": category,
                    "source_prim_path": prim_path,
                    "source_face_index": face_index,
                    "method": "near_plane_surface",
                    "area_m2": _rounded(area),
                    "z_mean": _rounded(sum(z_values) / len(z_values)),
                    "points": [[_rounded(point[0]), _rounded(point[1])] for point in world_points],
                }
            )

    return {
        "schema_version": SCHEMA_VERSION,
        "generator": {
            "name": GENERATOR_NAME,
            "version": GENERATOR_VERSION,
            "parameters": {
                "z": args.z,
                "surface_slab_m": args.surface_slab_m,
                "normal_z_min": args.normal_z_min,
                "max_exact_faces_per_mesh": args.max_exact_faces_per_mesh,
                "max_segments": args.max_segments,
                "max_surfaces": args.max_surfaces,
                "include_regex": args.include_regex,
                "exclude_regex": args.exclude_regex,
            },
        },
        "summary": {
            "source_scene_usd": str(scene_usd),
            "section_z": args.z,
            "segment_count": len(segments),
            "surface_count": len(surfaces),
            "by_category": dict(sorted(by_category.items())),
            "stats": dict(sorted(stats.items())),
            "bounds_xy": _bounds_for_items(segments, surfaces),
        },
        "segments": segments,
        "surfaces": surfaces,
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
    html, body {{ height: 100%; }}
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
      background: #fff;
      padding: 18px;
    }}
    h1 {{ margin: 0 0 12px; font-size: 18px; line-height: 1.25; }}
    .meta {{ display: flex; flex-wrap: wrap; gap: 7px; margin-bottom: 16px; }}
    .pill {{
      border: 1px solid #d7ded7;
      border-radius: 999px;
      padding: 4px 8px;
      color: #647067;
      font-size: 12px;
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
    .row span:first-child {{ color: #647067; overflow-wrap: anywhere; }}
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
    .toolbar-title {{ font-weight: 700; overflow-wrap: anywhere; }}
    .map-shell {{
      flex: 1;
      min-height: 0;
      background: #fff;
      border: 1px solid #d7ded7;
      border-radius: 8px;
      overflow: hidden;
      box-shadow: 0 10px 30px rgba(19, 37, 31, 0.08);
    }}
    svg {{ width: 100%; height: 100%; display: block; }}
    .surface {{
      stroke: rgba(24, 32, 28, 0.18);
      stroke-width: 1;
      vector-effect: non-scaling-stroke;
    }}
    .segment {{
      fill: none;
      stroke-linecap: round;
      stroke-linejoin: round;
      vector-effect: non-scaling-stroke;
    }}
    @media (max-width: 880px) {{
      body {{ overflow: auto; }}
      .app {{ grid-template-columns: 1fr; height: auto; }}
      .map-wrap {{ height: 70vh; }}
    }}
  </style>
</head>
<body>
  <div class="app">
    <aside>
      <h1 id="title"></h1>
      <div id="meta" class="meta"></div>
      <div class="section-title">Section Cut</div>
      <div id="stats"></div>
      <div class="section-title">Layer Counts</div>
      <div id="counts"></div>
    </aside>
    <main class="map-wrap">
      <div class="toolbar">
        <div id="toolbarTitle" class="toolbar-title"></div>
        <div>labels hidden</div>
      </div>
      <div class="map-shell"><svg id="map" viewBox="0 0 1000 700"></svg></div>
    </main>
  </div>
  <script id="basemap-data" type="application/json">{data_json}</script>
  <script>
    const basemap = JSON.parse(document.getElementById('basemap-data').textContent);
    const summary = basemap.summary || {{}};
    const segments = basemap.segments || [];
    const surfaces = basemap.surfaces || [];
    const bounds = summary.bounds_xy || {{ min: [0, 0], max: [1, 1] }};
    const lineColors = {{
      building_cut: '#111827',
      elevated_walkway: '#2563eb',
      walkable_surface: '#0f766e',
      water: '#0284c7',
      road_mark: '#b45309',
      other_cut: '#475569'
    }};
    const fillColors = {{
      building_cut: '#d9dde2',
      elevated_walkway: '#b7d7f0',
      walkable_surface: '#c7ead6',
      water: '#9dd7f2',
      road_mark: '#f4f0b4',
      other_cut: '#eee7c8'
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
      const minX = bounds.min[0], minY = bounds.min[1], maxX = bounds.max[0], maxY = bounds.max[1];
      const worldW = Math.max(1, maxX - minX), worldH = Math.max(1, maxY - minY);
      const canvasW = 1000, canvasH = 700, pad = 34;
      const scale = Math.min((canvasW - pad * 2) / worldW, (canvasH - pad * 2) / worldH);
      const drawnW = worldW * scale, drawnH = worldH * scale;
      const offX = (canvasW - drawnW) / 2, offY = (canvasH - drawnH) / 2;
      return [offX + (point[0] - minX) * scale, canvasH - offY - (point[1] - minY) * scale];
    }}
    function row(key, value) {{
      const item = dom('div', 'row');
      item.appendChild(dom('span', '', key));
      item.appendChild(dom('strong', '', String(value)));
      return item;
    }}
    document.getElementById('title').textContent = 'Block 0 Section Basemap';
    document.getElementById('toolbarTitle').textContent = summary.source_scene_usd || 'section basemap';
    const meta = document.getElementById('meta');
    [`z=${{summary.section_z}}`, `${{summary.segment_count || 0}} segments`, `${{summary.surface_count || 0}} surfaces`]
      .forEach((text) => meta.appendChild(dom('span', 'pill', text)));
    const stats = document.getElementById('stats');
    Object.entries(summary.stats || {{}}).forEach(([key, value]) => stats.appendChild(row(key.replaceAll('_', ' '), value)));
    const counts = document.getElementById('counts');
    Object.entries(summary.by_category || {{}}).forEach(([key, value]) => counts.appendChild(row(key.replaceAll('_', ' '), value)));
    const svg = document.getElementById('map');
    surfaces.forEach((surface) => {{
      svg.appendChild(svgEl('polygon', {{
        class: 'surface',
        points: (surface.points || []).map((p) => project(p).join(',')).join(' '),
        fill: fillColors[surface.category] || fillColors.other_cut,
        opacity: '0.58'
      }}));
    }});
    segments.forEach((segment) => {{
      svg.appendChild(svgEl('polyline', {{
        class: 'segment',
        points: (segment.points || []).map((p) => project(p).join(',')).join(' '),
        stroke: lineColors[segment.category] || lineColors.other_cut,
        'stroke-width': segment.method === 'bbox_fallback_large_mesh' ? 1.2 : 0.8,
        opacity: segment.method === 'bbox_fallback_large_mesh' ? 0.42 : 0.86
      }}));
    }});
  </script>
</body>
</html>
"""


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    basemap = build_section_basemap(args)
    output_json = args.output_json.expanduser().resolve()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(basemap, indent=args.indent) + "\n", encoding="utf-8")
    summary = basemap["summary"]
    print(f"[OK] Wrote section basemap JSON: {output_json}")
    print(
        f"     z={summary['section_z']} segments={summary['segment_count']} "
        f"surfaces={summary['surface_count']} by_category={summary['by_category']}"
    )
    print(f"     stats={summary['stats']}")
    if args.output_html:
        output_html = args.output_html.expanduser().resolve()
        output_html.parent.mkdir(parents=True, exist_ok=True)
        output_html.write_text(render_html(basemap, args.title), encoding="utf-8")
        print(f"[OK] Wrote section basemap HTML: {output_html}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
