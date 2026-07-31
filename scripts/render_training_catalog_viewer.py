#!/usr/bin/env python3
"""Render a standalone 2D viewer for a robot training catalog JSON."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _argv_after_blender_separator(argv: list[str]) -> list[str]:
    if "--" in argv:
        return argv[argv.index("--") + 1 :]
    return argv[1:]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render a standalone HTML viewer for a training catalog.",
    )
    parser.add_argument("--catalog", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--title", default="Training Catalog Viewer")
    return parser.parse_args(_argv_after_blender_separator(sys.argv) if argv is None else argv)


def _json_for_script(data: object) -> str:
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")


def render_html(catalog: dict, title: str) -> str:
    catalog_json = _json_for_script(catalog)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{title}</title>
  <style>
    :root {{
      --bg: #f5f7f4;
      --panel: #ffffff;
      --ink: #18201c;
      --muted: #647067;
      --line: #d7ded7;
      --accent: #0f766e;
      --selected: #dc2626;
      --shadow: 0 10px 30px rgba(19, 37, 31, 0.08);
    }}

    * {{
      box-sizing: border-box;
    }}

    html,
    body {{
      height: 100%;
    }}

    body {{
      margin: 0;
      min-height: 100vh;
      overflow: hidden;
      background: var(--bg);
      color: var(--ink);
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      font-size: 14px;
      letter-spacing: 0;
    }}

    button,
    input {{
      font: inherit;
    }}

    .app {{
      display: grid;
      grid-template-columns: 360px minmax(0, 1fr);
      height: 100vh;
      min-height: 0;
      overflow: hidden;
    }}

    .sidebar {{
      display: flex;
      flex-direction: column;
      min-width: 0;
      min-height: 0;
      height: 100vh;
      border-right: 1px solid var(--line);
      background: var(--panel);
      overflow: hidden;
    }}

    .header {{
      padding: 20px 18px 16px;
      border-bottom: 1px solid var(--line);
    }}

    .header h1 {{
      margin: 0 0 10px;
      font-size: 18px;
      line-height: 1.25;
      font-weight: 700;
    }}

    .meta {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }}

    .pill {{
      display: inline-flex;
      align-items: center;
      min-height: 24px;
      padding: 3px 8px;
      border: 1px solid var(--line);
      border-radius: 999px;
      color: var(--muted);
      background: #fbfcfb;
      font-size: 12px;
      white-space: nowrap;
    }}

    .filters {{
      padding: 14px 18px;
      border-bottom: 1px solid var(--line);
    }}

    .filters-title,
    .detail-title {{
      margin: 0 0 10px;
      color: var(--muted);
      font-size: 12px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.08em;
    }}

    .filter-grid {{
      display: grid;
      grid-template-columns: 1fr;
      gap: 8px;
    }}

    .check-row {{
      display: flex;
      align-items: center;
      gap: 8px;
      min-height: 28px;
      color: #24312b;
    }}

    .check-row input {{
      width: 16px;
      height: 16px;
      accent-color: var(--accent);
    }}

    .list {{
      overflow: auto;
      flex: 1;
      min-height: 0;
      padding: 10px;
    }}

    .path-button {{
      width: 100%;
      border: 1px solid transparent;
      border-radius: 8px;
      background: transparent;
      color: var(--ink);
      padding: 9px 10px;
      margin: 0 0 6px;
      text-align: left;
      cursor: pointer;
    }}

    .path-button:hover {{
      background: #f1f5f2;
    }}

    .path-button.selected {{
      border-color: rgba(15, 118, 110, 0.35);
      background: #eaf6f3;
    }}

    .path-main {{
      display: flex;
      justify-content: space-between;
      gap: 10px;
      align-items: baseline;
    }}

    .path-name {{
      overflow-wrap: anywhere;
      font-weight: 650;
      line-height: 1.25;
    }}

    .path-length {{
      flex: none;
      color: var(--muted);
      font-size: 12px;
    }}

    .path-sub {{
      margin-top: 5px;
      color: var(--muted);
      font-size: 12px;
      overflow-wrap: anywhere;
    }}

    .detail {{
      padding: 14px 18px 18px;
      border-top: 1px solid var(--line);
      background: #fbfcfb;
    }}

    .detail-grid {{
      display: grid;
      grid-template-columns: 92px minmax(0, 1fr);
      row-gap: 7px;
      column-gap: 10px;
    }}

    .detail-key {{
      color: var(--muted);
    }}

    .detail-value {{
      overflow-wrap: anywhere;
    }}

    .map-wrap {{
      min-width: 0;
      min-height: 0;
      height: 100vh;
      padding: 18px;
      display: flex;
      flex-direction: column;
      gap: 12px;
      overflow: hidden;
    }}

    .map-toolbar {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      min-height: 34px;
    }}

    .map-title {{
      font-weight: 700;
      overflow-wrap: anywhere;
    }}

    .legend {{
      display: flex;
      flex-wrap: wrap;
      gap: 7px;
      justify-content: flex-end;
    }}

    .legend-item {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      color: var(--muted);
      font-size: 12px;
    }}

    .swatch {{
      width: 10px;
      height: 10px;
      border-radius: 999px;
      background: currentColor;
    }}

    .map-shell {{
      flex: 1;
      min-height: 0;
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      box-shadow: var(--shadow);
      overflow: hidden;
    }}

    svg {{
      display: block;
      width: 100%;
      height: 100%;
    }}

    .region {{
      stroke: rgba(24, 32, 28, 0.45);
      stroke-width: 1.5;
      vector-effect: non-scaling-stroke;
    }}

    .region-label {{
      fill: #233129;
      font-size: 13px;
      font-weight: 650;
      paint-order: stroke;
      stroke: rgba(255, 255, 255, 0.78);
      stroke-width: 4px;
      stroke-linejoin: round;
      pointer-events: none;
    }}

    .path-line {{
      fill: none;
      stroke-linecap: round;
      stroke-linejoin: round;
      vector-effect: non-scaling-stroke;
    }}

    .path-inactive {{
      opacity: 0.28;
      stroke-width: 2;
    }}

    .path-selected {{
      opacity: 1;
      stroke-width: 5;
    }}

    .waypoint {{
      fill: #ffffff;
      stroke: var(--selected);
      stroke-width: 2;
      vector-effect: non-scaling-stroke;
    }}

    .endpoint-start {{
      fill: #16a34a;
      stroke: #ffffff;
      stroke-width: 2;
      vector-effect: non-scaling-stroke;
    }}

    .endpoint-goal {{
      fill: #111827;
      stroke: #ffffff;
      stroke-width: 2;
      vector-effect: non-scaling-stroke;
    }}

    .endpoint-label {{
      fill: #111827;
      font-size: 12px;
      font-weight: 800;
      paint-order: stroke;
      stroke: #ffffff;
      stroke-width: 4px;
      stroke-linejoin: round;
    }}

    .empty {{
      padding: 18px;
      color: var(--muted);
    }}

    @media (max-width: 880px) {{
      body {{
        overflow: auto;
      }}

      .app {{
        grid-template-columns: 1fr;
        height: auto;
        min-height: 100vh;
        overflow: visible;
      }}

      .sidebar {{
        height: auto;
        border-right: 0;
        border-bottom: 1px solid var(--line);
        max-height: 55vh;
      }}

      .map-wrap {{
        height: 45vh;
        min-height: 420px;
      }}

      .map-shell,
      svg {{
        min-height: 420px;
      }}
    }}
  </style>
</head>
<body>
  <div class="app">
    <aside class="sidebar">
      <header class="header">
        <h1 id="title"></h1>
        <div id="meta" class="meta"></div>
      </header>
      <section class="filters">
        <div class="filters-title">Task Families</div>
        <div id="filters" class="filter-grid"></div>
      </section>
      <main id="pathList" class="list"></main>
      <section class="detail">
        <div class="detail-title">Selected Path</div>
        <div id="detail" class="detail-grid"></div>
      </section>
    </aside>
    <section class="map-wrap">
      <div class="map-toolbar">
        <div id="mapTitle" class="map-title"></div>
        <div id="legend" class="legend"></div>
      </div>
      <div class="map-shell">
        <svg id="map" viewBox="0 0 1000 700" role="img"></svg>
      </div>
    </section>
  </div>

  <script id="catalog-data" type="application/json">{catalog_json}</script>
  <script>
    const catalog = JSON.parse(document.getElementById('catalog-data').textContent);
    const paths = catalog.paths || [];
    const regions = catalog.regions || [];
    const families = Array.from(new Set(paths.map((path) => path.task_family))).sort();

    const familyColors = {{
      street_traversal: '#2563eb',
      plaza_traversal: '#d97706',
      stairs_traversal: '#7c3aed',
      indoor_outdoor_transition: '#0891b2',
      composite_navigation: '#dc2626'
    }};

    const regionColors = {{
      open_street: '#bfdbfe',
      covered_street: '#c7d2fe',
      arcade_street: '#fed7aa',
      corridor_walkway: '#bbf7d0',
      plaza: '#fde68a',
      stairs_area: '#ddd6fe',
      outdoor_area: '#a7f3d0',
      indoor_area: '#bae6fd'
    }};

    const state = {{
      enabledFamilies: new Set(families),
      selectedPathId: paths[0]?.path_id || null
    }};

    const svg = document.getElementById('map');
    const pathList = document.getElementById('pathList');
    const filters = document.getElementById('filters');
    const detail = document.getElementById('detail');

    function pointText(point) {{
      return `[${{point.map((value) => Number(value).toFixed(2)).join(', ')}}]`;
    }}

    function humanLabel(value) {{
      return String(value || '').replaceAll('_', ' ');
    }}

    function allPoints() {{
      const pts = [];
      regions.forEach((region) => {{
        if (region.bbox_min && region.bbox_max) {{
          pts.push([region.bbox_min[0], region.bbox_min[1]]);
          pts.push([region.bbox_max[0], region.bbox_max[1]]);
        }}
      }});
      paths.forEach((path) => {{
        (path.waypoints || []).forEach((point) => pts.push([point[0], point[1]]));
      }});
      return pts.length ? pts : [[0, 0], [1, 1]];
    }}

    const bounds = (() => {{
      const pts = allPoints();
      const xs = pts.map((point) => point[0]);
      const ys = pts.map((point) => point[1]);
      const minX = Math.min(...xs);
      const maxX = Math.max(...xs);
      const minY = Math.min(...ys);
      const maxY = Math.max(...ys);
      const width = Math.max(1, maxX - minX);
      const height = Math.max(1, maxY - minY);
      return {{ minX, maxX, minY, maxY, width, height }};
    }})();

    function project(point) {{
      const width = 1000;
      const height = 700;
      const pad = 54;
      const scale = Math.min((width - pad * 2) / bounds.width, (height - pad * 2) / bounds.height);
      const drawnWidth = bounds.width * scale;
      const drawnHeight = bounds.height * scale;
      const offsetX = (width - drawnWidth) / 2;
      const offsetY = (height - drawnHeight) / 2;
      return [
        offsetX + (point[0] - bounds.minX) * scale,
        height - offsetY - (point[1] - bounds.minY) * scale
      ];
    }}

    function el(name, attrs = {{}}, text = '') {{
      const node = document.createElementNS('http://www.w3.org/2000/svg', name);
      Object.entries(attrs).forEach(([key, value]) => node.setAttribute(key, value));
      if (text) node.textContent = text;
      return node;
    }}

    function dom(name, attrs = {{}}, text = '') {{
      const node = document.createElement(name);
      Object.entries(attrs).forEach(([key, value]) => {{
        if (key === 'class') node.className = value;
        else if (key === 'checked') node.checked = value;
        else node.setAttribute(key, value);
      }});
      if (text) node.textContent = text;
      return node;
    }}

    function renderHeader() {{
      document.getElementById('title').textContent = `${{catalog.block_id || 'Block'}} · ${{catalog.robot_type || 'Robot'}}`;
      const summary = catalog.summary || {{}};
      const connectivity = catalog.connectivity || {{}};
      const warnings = (catalog.generator || {{}}).warnings || [];
      const meta = document.getElementById('meta');
      meta.innerHTML = '';
      [
        `${{summary.region_count || regions.length}} regions`,
        `${{summary.total || paths.length}} paths`,
        `${{connectivity.edge_count || 0}} graph edges`,
        `${{(connectivity.isolated_regions || []).length}} isolated`,
        `${{warnings.length}} warnings`,
        catalog.schema_version || 'catalog'
      ].forEach((item) => meta.appendChild(dom('span', {{ class: 'pill' }}, item)));
    }}

    function renderFilters() {{
      filters.innerHTML = '';
      families.forEach((family) => {{
        const label = dom('label', {{ class: 'check-row' }});
        const input = dom('input', {{ type: 'checkbox', checked: state.enabledFamilies.has(family) }});
        input.addEventListener('change', () => {{
          if (input.checked) state.enabledFamilies.add(family);
          else state.enabledFamilies.delete(family);
          const visible = visiblePaths();
          if (!visible.some((path) => path.path_id === state.selectedPathId)) {{
            state.selectedPathId = visible[0]?.path_id || null;
          }}
          renderAll();
        }});
        label.appendChild(input);
        label.appendChild(dom('span', {{}}, humanLabel(family)));
        filters.appendChild(label);
      }});
    }}

    function visiblePaths() {{
      return paths.filter((path) => state.enabledFamilies.has(path.task_family));
    }}

    function selectedPath() {{
      return paths.find((path) => path.path_id === state.selectedPathId) || visiblePaths()[0] || null;
    }}

    function renderList() {{
      pathList.innerHTML = '';
      const visible = visiblePaths();
      if (!visible.length) {{
        pathList.appendChild(dom('div', {{ class: 'empty' }}, 'No paths'));
        return;
      }}
      visible.forEach((path) => {{
        const button = dom('button', {{
          class: `path-button ${{path.path_id === state.selectedPathId ? 'selected' : ''}}`,
          type: 'button'
        }});
        button.addEventListener('click', () => {{
          state.selectedPathId = path.path_id;
          renderAll();
        }});

        const main = dom('div', {{ class: 'path-main' }});
        main.appendChild(dom('span', {{ class: 'path-name' }}, humanLabel(path.task_subtype)));
        main.appendChild(dom('span', {{ class: 'path-length' }}, `${{Number(path.expected_length_m || 0).toFixed(1)}} m`));
        button.appendChild(main);
        button.appendChild(dom('div', {{ class: 'path-sub' }}, humanLabel(path.task_family)));
        pathList.appendChild(button);
      }});
    }}

    function renderDetail() {{
      detail.innerHTML = '';
      const path = selectedPath();
      if (!path) {{
        detail.appendChild(dom('div', {{ class: 'detail-value' }}, 'No path selected'));
        return;
      }}

      const rows = [
        ['ID', path.path_id],
        ['Family', humanLabel(path.task_family)],
        ['Subtype', humanLabel(path.task_subtype)],
        ['Difficulty', path.difficulty],
        ['Length', `${{Number(path.expected_length_m || 0).toFixed(2)}} m`],
        ['Start', pointText(path.start || [])],
        ['Goal', pointText(path.goal || [])],
        ['Regions', (path.source_regions || []).join(', ')]
      ];
      rows.forEach(([key, value]) => {{
        detail.appendChild(dom('div', {{ class: 'detail-key' }}, key));
        detail.appendChild(dom('div', {{ class: 'detail-value' }}, String(value || '')));
      }});
    }}

    function renderLegend() {{
      const legend = document.getElementById('legend');
      legend.innerHTML = '';
      families.forEach((family) => {{
        const item = dom('span', {{ class: 'legend-item' }});
        const swatch = dom('span', {{ class: 'swatch' }});
        swatch.style.color = familyColors[family] || '#475569';
        item.appendChild(swatch);
        item.appendChild(dom('span', {{}}, humanLabel(family)));
        legend.appendChild(item);
      }});
    }}

    function renderMap() {{
      svg.innerHTML = '';
      document.getElementById('mapTitle').textContent = selectedPath()?.path_id || 'No path selected';

      const grid = el('g', {{ opacity: '0.35' }});
      for (let i = 0; i <= 10; i += 1) {{
        const x = 54 + i * 89.2;
        grid.appendChild(el('line', {{ x1: x, y1: 38, x2: x, y2: 662, stroke: '#d7ded7', 'stroke-width': '1' }}));
        const y = 38 + i * 62.4;
        grid.appendChild(el('line', {{ x1: 38, y1: y, x2: 962, y2: y, stroke: '#d7ded7', 'stroke-width': '1' }}));
      }}
      svg.appendChild(grid);

      const regionGroup = el('g');
      regions.forEach((region) => {{
        const a = project([region.bbox_min[0], region.bbox_min[1]]);
        const b = project([region.bbox_max[0], region.bbox_max[1]]);
        const x = Math.min(a[0], b[0]);
        const y = Math.min(a[1], b[1]);
        const w = Math.abs(a[0] - b[0]);
        const h = Math.abs(a[1] - b[1]);
        regionGroup.appendChild(el('rect', {{
          class: 'region',
          x, y, width: Math.max(3, w), height: Math.max(3, h),
          rx: 4,
          fill: regionColors[region.label] || '#e5e7eb',
          opacity: '0.72'
        }}));
        const c = project([region.centroid[0], region.centroid[1]]);
        regionGroup.appendChild(el('text', {{
          class: 'region-label',
          x: c[0],
          y: c[1],
          'text-anchor': 'middle',
          'dominant-baseline': 'middle'
        }}, humanLabel(region.label)));
      }});
      svg.appendChild(regionGroup);

      const selected = selectedPath();
      const inactiveGroup = el('g');
      visiblePaths().forEach((path) => {{
        if (selected && path.path_id === selected.path_id) return;
        const pts = (path.waypoints || []).map((point) => project(point).join(',')).join(' ');
        inactiveGroup.appendChild(el('polyline', {{
          class: 'path-line path-inactive',
          points: pts,
          stroke: familyColors[path.task_family] || '#64748b'
        }}));
      }});
      svg.appendChild(inactiveGroup);

      if (selected) {{
        const pts = (selected.waypoints || []).map((point) => project(point).join(',')).join(' ');
        svg.appendChild(el('polyline', {{
          class: 'path-line path-selected',
          points: pts,
          stroke: familyColors[selected.task_family] || 'var(--selected)'
        }}));

        (selected.waypoints || []).forEach((point, index) => {{
          const p = project(point);
          svg.appendChild(el('circle', {{ class: 'waypoint', cx: p[0], cy: p[1], r: index === 0 || index === selected.waypoints.length - 1 ? 0 : 5 }}));
        }});

        const start = project(selected.start);
        const goal = project(selected.goal);
        svg.appendChild(el('circle', {{ class: 'endpoint-start', cx: start[0], cy: start[1], r: 8 }}));
        svg.appendChild(el('text', {{ class: 'endpoint-label', x: start[0] + 12, y: start[1] - 10 }}, 'S'));
        svg.appendChild(el('circle', {{ class: 'endpoint-goal', cx: goal[0], cy: goal[1], r: 8 }}));
        svg.appendChild(el('text', {{ class: 'endpoint-label', x: goal[0] + 12, y: goal[1] - 10 }}, 'G'));
      }}
    }}

    function renderAll() {{
      renderList();
      renderDetail();
      renderMap();
    }}

    renderHeader();
    renderFilters();
    renderLegend();
    renderAll();
  </script>
</body>
</html>
"""


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    catalog_path = args.catalog.expanduser().resolve()
    output_path = args.output.expanduser().resolve()
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_html(catalog, args.title), encoding="utf-8")
    print(f"[OK] Wrote viewer: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
