# Jobs And Artifacts

Discussion draft.

The platform should make generated data inspectable and reproducible. A user
should be able to open a run directory later and understand which config,
planner outputs, runtime files, logs, and screenshots produced it.

## Output Root

Recommended root:

```text
outputs/scenario_runs/
```

This directory should be treated as generated runtime output. It should not be a
source-of-truth config directory.

## Single Plan Layout

```text
outputs/scenario_runs/
  plan_<timestamp>_<short_hash>/
    scenario_config.json
    scenario_plan.json
    static_layout_candidates.json
    placement_plan.json
    dynamic_routes.json
    training_catalogs.json
    robot_training_paths.json
    preview_summary.json
    warnings.json
```

Notes:

- `scenario_config.json` stores user intent.
- `scenario_plan.json` stores the unified plan.
- `static_layout_candidates.json` stores previewable fixed-asset layout options
  when candidates are generated.
- `placement_plan.json` and `dynamic_routes.json` are compatibility artifacts
  for existing LC_PROTO runtime paths.
- `training_catalogs.json` stores the full robot task inventory used for
  filtering and sampling.
- `robot_training_paths.json` is the runtime-facing robot path layer.

## Isaac Run Layout

```text
outputs/scenario_runs/
  run_<timestamp>_<short_hash>/
    scenario_config.json
    scenario_plan.json
    runtime_manifest.json
    run.log
    stdout.log
    stderr.log
    screenshots/
    sensor_debug/
    videos/
```

The runtime manifest should record:

- command
- environment variables
- source plan id
- Isaac launcher path
- exit code
- start and end time
- detected local asset roots

## Batch Layout

```text
outputs/scenario_runs/
  batch_<timestamp>/
    batch_spec.json
    batch_manifest.json
    aggregate_stats.json
    jobs/
      job_0001/
      job_0002/
```

The batch manifest should record expanded configs, child job ids, status, and
failure reasons.

## Provenance

Every generated plan should include enough provenance to reproduce it:

- config hash
- source scene id and USD path
- static seed
- pedestrian route seed
- vehicle route seed
- robot seed
- selected static layout id
- robot task request filters
- planner version or git commit
- source generated plan paths when reused
- warnings

## Git Hygiene

Generated runtime artifacts should stay out of normal source diffs. Curated
fixtures may live under `configs/` or `tests/fixtures/`, but ad hoc dashboard
outputs should live under `outputs/scenario_runs/`.

The current repository already has runtime outputs under `outputs/`; before the
platform writes large batches, decide whether to ignore `outputs/scenario_runs/`
or move dashboard outputs to another ignored runtime directory.

## Open Questions

- Should plan-only artifacts be kept forever, or should the UI support cleanup?
- Should screenshots and videos be optional per run profile?
- Should batch generation produce one manifest per job or one global manifest
  with child records?
