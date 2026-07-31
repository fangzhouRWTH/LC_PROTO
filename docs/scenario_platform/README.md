# Scenario Platform

Discussion draft for a 2D-first scenario scheduling platform on top of
LC_PROTO.

The platform goal is to turn the current script-driven simulation workflow into
a configurable, previewable, repeatable pipeline:

```text
ScenarioConfig
  -> Isaac-free planning
  -> ScenarioPlan
  -> 2D dashboard preview
  -> Isaac runtime job or batch generation
```

## Current Decisions

- Keep the platform inside `LC_PROTO` for the first implementation phase.
- Start with a 2D dashboard before adding richer 3D or Isaac viewport previews.
- Treat Isaac runs as asynchronous jobs, not as realtime slider callbacks.
- Include robot training paths in the first scenario vocabulary.
- Support realtime regeneration for Isaac-free planning results.
- Treat batch generation as a first-class future workflow.
- Use logical scene ids such as `Block_0`, `Block_1`, and `Block_2`.
- Model pedestrian and vehicle controls as counts plus seeded speed ranges.
- Treat robot training paths as a catalog that can be filtered by task labels.

## Platform Documents

| Document | Purpose |
| --- | --- |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Proposed module boundaries and runtime flow |
| [BLOCK_LABELING_GUIDE_V0.md](BLOCK_LABELING_GUIDE_V0.md) | Blender/USD block region-labeling guide for model authors |
| [FRONTEND_SKELETON_PLAN.md](FRONTEND_SKELETON_PLAN.md) | First dashboard skeleton scope and mock-data plan |
| [HANDOFF_CURRENT_STATE.md](HANDOFF_CURRENT_STATE.md) | Current progress, decisions, artifacts, and next work |
| [SCENARIO_SCHEMA.md](SCENARIO_SCHEMA.md) | Natural-language schema for config, plan, and robot paths |
| [API_CONTRACT.md](API_CONTRACT.md) | Draft API surface for preview, jobs, and batches |
| [JOB_AND_ARTIFACTS.md](JOB_AND_ARTIFACTS.md) | Output layout, provenance, and job states |
| [ROADMAP.md](ROADMAP.md) | Incremental development plan |

## Vocabulary

- **ScenarioConfig**: User intent and tunable parameters from the dashboard.
- **ScenarioPlan**: Generated, Isaac-free result that can be rendered in 2D and
  consumed by runtime adapters.
- **StaticLayoutCandidate**: One generated fixed-asset layout option for a
  selected block.
- **TrainingCatalog**: The full set of robot training tasks available for a
  block and robot type.
- **RobotTaskRequest**: A filtered request that samples tasks from the training
  catalog by task family, subtype, difficulty, and seed.
- **RobotTrainingPath**: A robot navigation task specification, not a low-level
  control trajectory.
- **Preview**: Fast planning response that does not launch Isaac.
- **RunJob**: A concrete Isaac execution request that consumes a fixed plan.
- **BatchJob**: A sweep over many configs or seeds.

## Discussion Rules

These documents are design notes, not final contracts. When a concept is still
uncertain, prefer prose and examples over locking down a strict JSON schema. Once
the team agrees on the vocabulary, the stable parts should move into Pydantic
models under `src/simworld/scenario/`.

## Non-Goals For The First Pass

- Do not rewrite the area placement algorithm yet.
- Do not require Isaac to be open for basic preview.
- Do not split the frontend into a separate repository yet.
- Do not make the dashboard responsible for shell command details.
