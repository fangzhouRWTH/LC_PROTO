# Scenario Platform API Contract

Discussion draft. This is the proposed HTTP surface for the dashboard backend.
Names and payloads are intentionally not final.

## Principles

- Preview endpoints must not launch Isaac.
- Run endpoints consume a fixed `ScenarioPlan`.
- Batch endpoints expand many `ScenarioConfig` values into many plans or run
  jobs.
- Every response that can partially fail should include warnings.

## Scene Discovery

```text
GET /api/scenes
```

Returns scenes available to the dashboard. A scene entry should include:

- scene id
- display name
- source USD path or summary path
- available public-space regions
- available training task counts by robot type when cheap to compute
- known preset artifacts
- warnings about missing local assets

```text
GET /api/scenes/{scene_id}
```

Returns detailed scene metadata and preview geometry.

```text
GET /api/scenes/{scene_id}/training-catalogs
```

Returns available robot training task catalogs for the scene. The first
implementation may support only `GO2`; later versions can add `COCO` vehicle and
`Drone`.

## Realtime Preview

```text
POST /api/scenarios/preview
```

Input: `ScenarioConfig`.

Output: `ScenarioPlan`.

This endpoint should be fast and Isaac-free. It may write preview artifacts if
needed, but it should not start a runtime process.

The returned plan should include static layout candidates, selected static
placements, pedestrian routes, vehicle routes, training catalog summaries, and
the robot training paths sampled by `RobotTaskRequest`.

## Plan Persistence

```text
POST /api/scenarios
```

Input: `ScenarioConfig`.

Output: saved `ScenarioPlan` metadata and artifact paths.

Use this when the user wants to save a generated plan before running Isaac or
creating a batch.

```text
GET /api/scenarios/{plan_id}
```

Returns a previously generated plan.

## Isaac Run Jobs

```text
POST /api/jobs/run
```

Input: plan id or embedded `ScenarioPlan`, plus optional runtime overrides.

Output: job id.

The backend should convert the plan into current LC_PROTO runtime files, launch
the appropriate script or Python entrypoint, and capture logs.

```text
GET /api/jobs/{job_id}
```

Returns job state, log tail, timestamps, exit status, and artifact links.

```text
POST /api/jobs/{job_id}/cancel
```

Requests cancellation. The first implementation may support best-effort process
termination only.

## Batch Jobs

```text
POST /api/batches
```

Input: batch spec, including base `ScenarioConfig` and parameter sweeps.

Output: batch id and expanded job count.

Batch generation may run in two modes:

- plan-only: generate many `ScenarioPlan` artifacts
- run: generate plans and launch Isaac jobs according to a concurrency limit

```text
GET /api/batches/{batch_id}
```

Returns batch status, child jobs, aggregate stats, and failures.

## Job States

Suggested states:

```text
queued
planning
planned
running
succeeded
failed
cancel_requested
cancelled
```

The split between `planning` and `running` matters because preview failures and
Isaac failures have different causes.

## Open Questions

- Should preview be stateless, or should every preview persist a plan artifact?
- Should logs stream over WebSocket/SSE, or is polling enough for the first
  version?
- Should the API expose current GPU/Isaac process status?
- How should the backend report missing local assets without blocking plan-only
  preview?
- Should training catalogs be generated during scene discovery or only during
  preview to keep discovery cheap?
