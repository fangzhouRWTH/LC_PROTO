# Scenario Platform Architecture

Discussion draft.

## Intent

The platform should separate user-facing scenario generation from Isaac runtime
execution. The dashboard should speak in scenario concepts, while the runtime
adapter translates those concepts into existing LC_PROTO plans, scripts, and
Isaac command-line arguments.

## Proposed Layers

```text
apps/scenario_dashboard/frontend
  Dashboard UI and 2D preview

apps/scenario_dashboard/backend
  HTTP API, job control, artifact browsing

src/simworld/scenario
  ScenarioConfig / ScenarioPlan models
  Isaac-free planners
  robot training path generation
  batch expansion
  artifact helpers

existing simworld engine modules
  area placement bridge
  dynamic route generation
  vehicle route generation
  scene parsing contracts

existing Isaac runtime
  scripts/run_demo_*.sh
  src/simworld/main.py
  isaac_env runtime adapters
```

## Key Boundary

The preview pipeline must be Isaac-free:

```text
Dashboard parameters
  -> ScenarioConfig
  -> planner
  -> ScenarioPlan
  -> 2D preview JSON
```

The runtime pipeline consumes a fixed plan:

```text
ScenarioPlan
  -> runtime adapter
  -> placement_plan.json / dynamic_routes.json / robot_paths.json
  -> existing script or main.py args
  -> Isaac run job
```

This makes dashboard interactions fast and makes Isaac runs reproducible.

## Monorepo Decision

The first platform implementation should stay inside `LC_PROTO`.

Reasons:

- The dashboard depends on local scene assets, generated route plans, and repo
  scripts.
- Schema and engine changes will evolve together during the early phase.
- A separate repository would add version-sync work before the API is stable.

Revisit a separate frontend repository after the API and artifact layout have
settled.

## Suggested Directory Layout

```text
LC_PROTO/
  docs/scenario_platform/
  src/simworld/scenario/
  apps/scenario_dashboard/
    backend/
    frontend/
```

The exact web framework is still open, but the preferred shape is:

- frontend: React + Vite or Next.js
- backend: FastAPI
- job store: SQLite or JSON metadata for the first version
- job execution: local Python worker using subprocess

## Planner Responsibilities

The scenario planner should:

- Resolve a scene id into source assets and available public-space regions.
- Generate or load static placements.
- Generate pedestrian and vehicle routes.
- Generate robot training paths.
- Return warnings instead of hiding partial failures.
- Produce a deterministic `ScenarioPlan` for a given config and seed set.

## Runtime Adapter Responsibilities

The runtime adapter should:

- Convert a `ScenarioPlan` into current LC_PROTO runtime files.
- Launch Isaac only for explicit run jobs.
- Capture logs, exit status, screenshots, and generated artifacts.
- Avoid adding business logic to shell scripts when the logic belongs in the
  scenario planner.

## Open Questions

- Should the backend live in `apps/scenario_dashboard/backend` or directly under
  `src/simworld/scenario_api`?
- Should generated previews parse USD directly, consume pre-exported summaries,
  or support both?
- How much of `scripts/build_demo_dynamic_agent_presets.sh` should be promoted
  into Python before the dashboard depends on it?
- What is the minimum robot path contract needed by Go2 runtime in the first
  implementation?
