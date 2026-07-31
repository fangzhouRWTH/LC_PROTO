# Frontend Skeleton Plan

This plan describes a first usable dashboard skeleton before real block labels
arrive.

## Location

Create the frontend inside the LC_PROTO monorepo:

```text
apps/scenario_dashboard/
```

Rationale:

- Shares generated prototype artifacts and schemas with LC_PROTO.
- Avoids a second repo while the platform contract is still evolving.
- Can be split later if it becomes an independent product.

## Suggested Stack

Use a lightweight React + TypeScript + Vite app.

The first dashboard does not need a backend server. It can load checked-in or
generated mock JSON artifacts and render them locally.

## First Screen

The first screen should be the actual scenario workbench, not a landing page.

Layout:

```text
┌─────────────────────┬───────────────────────────────────┐
│ Controls / Filters  │ 2D Map Preview                    │
│                     │                                   │
│ Scene               │ Basemap PNG/SVG                   │
│ People              │ Region layer                      │
│ Vehicles            │ Connectivity graph layer          │
│ Robot task filters  │ Robot training path layer         │
│ Static layout       │                                   │
│ Weather             │                                   │
├─────────────────────┤                                   │
│ Stats / Warnings    │                                   │
└─────────────────────┴───────────────────────────────────┘
```

## Initial Data

Use the existing prototype artifacts as mock data:

- `outputs/scenario_platform/minimal_block/training_catalog_go2_from_usd.json`
- `outputs/scenario_platform/minimal_block/training_catalog_viewer.html`
- `outputs/scenario_platform/block_0/blender_section_z1p2_from_blend.png`

The app can start with static imports or public-file fetches. A backend API can
come later.

## V0 Controls

Scene:

- `Block_Test_Minimal`
- `Block_0` mock entry

People:

- count
- min/max speed
- seed

Vehicles:

- count
- min/max speed
- seed

Robot:

- robot type, initially `GO2`
- task family filter
- task subtype filter
- difficulty filter
- requested count
- seed

Static layout:

- selected layout candidate placeholder
- lock/unlock toggle

Weather:

- preset selector

## V0 Map Layers

The map should support:

- basemap image layer
- region polygon layer
- connectivity graph layer
- robot training path layer
- selected path highlight
- start/goal markers
- warning/isolated-region markers

## Near-Term Milestones

1. Scaffold app and run dev server.
2. Build static dashboard layout.
3. Load mock training catalog JSON.
4. Render path list, summary counts, and filters.
5. Render map layer from existing catalog geometry.
6. Add optional basemap image overlay.
7. Add mock ScenarioConfig state panel.
8. Replace mock artifacts with backend/API outputs later.

## Non-Goals For Skeleton

- No authentication.
- No persistent job database.
- No Isaac launch button yet.
- No full static asset placement UI yet.
- No real-time backend regeneration yet.

