# Scenario Platform Handoff

Last updated: 2026-07-31.

## Current Objective

Build a 2D-first scenario planning and preview platform inside `LC_PROTO`.
The current phase turns labeled USD regions into route catalogs and lets users
inspect and filter those catalogs in a browser. Isaac execution and persistent
job management are intentionally deferred to the backend phase.

Current data flow:

```text
Labeled block USD
  -> Isaac-free catalog generator
  -> preview / sampling / coverage catalogs
  -> React dashboard filters and 2D preview
  -> future ScenarioPlan and Isaac job API
```

## Current Implementation

Frontend:

- React, TypeScript, and Vite app at `apps/scenario_dashboard/`.
- Dynamic scene and planner-mode catalog loading.
- Route filters for planner mode, length, complexity, task family, subtype,
  difficulty, and required region labels.
- Route sorting and configurable visible-path count, capped at 5,000.
- 2D preview layers for rendered basemap, labeled polygons, connectivity,
  routes, selected route, start/goal points, portals, and entrances.
- North/east/south/west view direction and a building-style north arrow.
- Catalog overview with path totals, length distribution, region types,
  difficulty, task families, and selected-route details.
- People, vehicle, robot, static seed, weather, date, time, and location inputs.
- Collapsible basemap calibration for offset, independent X/Y scale, rotation,
  flips, and opacity.

Planner and catalog generation:

- Main generator: `scripts/generate_training_catalog_from_usd.py`.
- Labels are read from `simworld:region_label` or `region_<label>` prim names.
- USD mesh face polygons are preserved, including holes in ring-shaped regions.
- Connectivity is inferred from polygon contact with elevation constraints.
- Entrances can bridge small authoring gaps between indoor and outdoor regions.
- Routes use labeled mesh-face connectivity and local visibility checks instead
  of direct centroid-to-centroid lines.
- Portal points are inset from boundaries and route corners are smoothed only
  when the replacement remains inside traversable labeled polygons.
- Route validation rejects ordinary segments that pass through unlabeled space;
  bounded entrance bridges are the explicit exception.

## Labeling Contract

The author creates traversable region meshes, preferably under `TaskRegions`,
and names each mesh:

```text
region_<supported_label>_<suffix>
```

Optional custom properties take precedence:

```text
simworld:region_label = <supported_label>
simworld:block_id = Block_01
simworld:authoring_role = task_region
```

Currently used labels include:

- `open_street`
- `covered_street`
- `arcade_street`
- `corridor_walkway`
- `plaza`
- `stairs_area`
- `indoor_area`
- `outdoor_area`
- `entrance`

Different elevations are not connected unless an explicit vertical connector,
such as `stairs_area`, joins them. See
[BLOCK_LABELING_GUIDE_V0.md](BLOCK_LABELING_GUIDE_V0.md).

## Planner Modes

- `preview`: compact catalog for quick dashboard inspection.
- `sampling`: atomic tasks plus a stable stratified sample of longer graph paths.
- `coverage`: all simple region paths admitted by the current graph rules.

For `block_01`, the latest generated catalogs contain:

| Mode | Paths | Regions | Edges | Entrances | Length range |
| --- | ---: | ---: | ---: | ---: | ---: |
| preview | 608 | 19 | 28 | 3 | 0.63-388.29 m |
| sampling | 538 | 19 | 28 | 3 | 0.63-610.61 m |
| coverage | 9,340 | 19 | 28 | 3 | 0.63-610.61 m |

Canonical files are under `outputs/scenario_platform/block_01/`:

- `training_catalog_go2_preview.json`
- `training_catalog_go2_sampling.json`
- `training_catalog_go2_coverage.json`
- `render_topdown.png`
- `label_inspection.json`

## Basemap Calibration

Project defaults live in:

```text
apps/scenario_dashboard/src/data/basemapCalibrations.json
```

The dashboard loads project defaults first and then applies a browser-local
override when one exists. During Vite development, the Basemap Calibration
Save button writes both the browser override and the project JSON through a
development-only endpoint. A production static build can only save locally.

## What Is Verified

- `block_01` labels parse from authored region names.
- Non-rectangular and ring-shaped region geometry is preserved in previews.
- Plaza faces can act as continuous coverage when their polygon union permits it.
- Entrance transitions are represented in connectivity and task generation.
- The dashboard builds successfully with `npm run build`.
- Catalogs load by selected block and planner mode rather than all at startup.
- The rendered top-down PNG can be calibrated against catalog world coordinates.

## Known Limitations

- This remains a V0 polygon/face-graph planner, not a production navmesh engine.
- Entrance gap tolerances and inferred connectivity still need validation on
  more labeled blocks.
- Coverage catalogs grow combinatorially; `block_01` is already about 28.5 MB
  as JSON and should eventually be served by a backend with query/pagination.
- Project-level basemap writes are available only through the Vite development
  server; a static deployment has no filesystem write capability.
- No scenario backend, persistent database, job queue, or Isaac launch API exists.
- `FRONTEND_SKELETON_PLAN.md` is retained as the original plan and is no longer
  the source of truth for implementation status.

## Version-Control Scope

Keep source code, docs, canonical catalogs, label inspection, and basemap PNGs.
Do not commit frontend dependencies/build output, large Blender intermediates,
standalone generated viewers, section dumps, or duplicate catalog aliases. The
rules are documented in `outputs/scenario_platform/.gitignore` and the app's
local `.gitignore`.

## Useful Commands

Start the dashboard for access from another machine on the same network:

```bash
cd apps/scenario_dashboard
npm run dev
```

Build the dashboard:

```bash
cd apps/scenario_dashboard
npm run build
```

Generate the `block_01` preview catalog:

```bash
/snap/bin/blender --background --python scripts/generate_training_catalog_from_usd.py -- \
  --scene-usd assets/blocks/test/block_01.usd \
  --output outputs/scenario_platform/block_01/training_catalog_go2_preview.json \
  --robot-type GO2 \
  --planner-mode preview
```

Use the same command with `sampling` or `coverage` and the corresponding output
filename to regenerate the other planner modes.

## Next Phase

Pause frontend feature work after this handoff. The next backend phase should
start with read-only block/catalog metadata and filtered route APIs, then add
ScenarioPlan persistence and asynchronous Isaac job execution only after those
contracts are stable.
