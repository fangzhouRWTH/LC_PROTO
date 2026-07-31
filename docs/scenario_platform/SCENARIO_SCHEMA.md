# Scenario Schema

Discussion draft. This document describes the language the dashboard, backend,
planner, batch system, and Isaac runtime adapter should share.

The first implementation should keep this schema flexible. Prefer Pydantic
models only after the team agrees on the concepts below.

## ScenarioConfig

`ScenarioConfig` represents user intent. It is the editable state of the
dashboard and the input to realtime preview generation.

Conceptual sections:

| Section | Meaning |
| --- | --- |
| `scene` | Which block, USD, and coordinate frame are being used |
| `generation` | Seeds and regeneration/locking behavior |
| `static_layout` | Fixed-asset layout candidates, selected layout, and locking behavior |
| `people` | Pedestrian count, speed range, route seed, and route mode |
| `vehicles` | Vehicle count, speed range, route seed, and route mode |
| `robot` | Robot type and task sampling request |
| `weather` | Weather and daytime settings |
| `runtime` | Isaac runtime-only switches such as sensors or recording |

### Scene

The scene section should answer:

- Which scene is selected in the UI?
- Which USD or scene summary is the source of geometry?
- Which coordinate convention is used?

The platform should use world XYZ coordinates. The 2D dashboard renders XY.

Scene ids should be stable logical ids such as `Block_0`, `Block_1`, and
`Block_2`. Source USD paths are resolved by the backend and should not be typed
manually by dashboard users.

### Generation

The generation section should carry independent seeds:

- static asset seed
- pedestrian route seed
- vehicle route seed
- robot task sampling seed

It should also say whether each layer is regenerated or locked. A locked static
asset layer means route and robot-path regeneration should keep existing static
placements stable.

### Static Layout

Static layout describes fixed-asset placement options for a block. The planner
may generate many layout candidates for preview:

- candidate id
- seed
- asset count
- layout tags or summary labels
- warning count
- placement plan artifact path when persisted

The user can preview candidates and choose one. A locked static layout means
people, vehicle, and robot generation should keep the same static placements
until the user unlocks or selects another candidate.

The dashboard should not expose asset map paths as a primary user control in the
first version. Asset resolution belongs to system configuration.

### People

People settings should expose explicit counts and seeded speed randomization:

- count
- speed range in meters per second
- route seed
- spawn behavior
- route mode

Individual pedestrian speeds may be randomized inside the range, but the result
must be reproducible for the same seed.

### Vehicles

Vehicle settings should remain separate from pedestrian settings. A scene may
have people-only, vehicle-only, or combined traffic.

Vehicle controls mirror people controls:

- count
- speed range in meters per second
- route seed
- route mode

Individual vehicle speeds may be randomized inside the range, but the result
must be reproducible for the same seed.

### Robot

Robot settings should include robot type and a task request. The first
implementation should focus on `GO2`, while `COCO` vehicle and `Drone` remain in
the vocabulary for later implementation.

Robot training settings should describe task selection and task generation, not
controller-level commands.

Important controls:

- robot type
- included task families
- included task subtypes
- excluded tags
- difficulty
- requested task count
- sampling seed

The request samples from a `TrainingCatalog`, which is the block-level inventory
of available robot training tasks.

### Weather

Weather settings should be normalized into a small set of presets plus numeric
overrides. The dashboard can expose clear, rain, fog, evening, and night before
supporting a larger weather authoring surface.

## ScenarioPlan

`ScenarioPlan` is the generated result. It should be renderable in 2D and
consumable by runtime adapters.

Conceptual sections:

| Section | Meaning |
| --- | --- |
| `scene` | Resolved scene id, source USD, and bounds |
| `public_space_regions` | Region geometry used for planning |
| `static_placements` | Fixed assets with positions, footprints, and resolved names when available |
| `static_layout_candidates` | Candidate fixed-asset layouts available for preview or selection |
| `pedestrian_routes` | Generated pedestrian route specs |
| `vehicle_routes` | Generated vehicle route specs |
| `training_catalogs` | Full robot training task inventories by robot type |
| `robot_training_paths` | Robot task/path specs |
| `dynamic_zones` | Dynamic activity zones for preview and route generation |
| `static_zones` | Static asset zones for preview and validation |
| `stats` | Counts and route class summaries |
| `artifacts` | Paths to files written for runtime or later inspection |
| `warnings` | Non-fatal issues surfaced to the UI |
| `provenance` | Seeds, generator versions, source files, and config hash |


## Block Task Authoring Inputs

The first implementation should support region-only authoring as the minimum
contract. Region labels are required; anchor labels are optional hints for
ambiguous scenes. Do not require authors to maintain a large topology or
challenge tag system in V0.

### Region Labels

Region labels are attached to areas or surfaces. They describe what kind of
space a region represents.

Initial region labels:

| Label | Meaning | Typical task mapping |
| --- | --- | --- |
| `open_street` | Open outdoor street | street traversal / open street |
| `covered_street` | Covered street | street traversal / covered street |
| `arcade_street` | Arcade street | street traversal / arcade street |
| `corridor_walkway` | Corridor or linked walkway | street traversal / corridor walkway |
| `plaza` | Plaza or open yard | plaza traversal |
| `indoor_area` | Indoor area | indoor side of transition tasks |
| `outdoor_area` | Outdoor area | outdoor side of transition tasks |
| `stairs_area` | Stair area | stair traversal |

### Anchor Labels

Anchor labels are optional point hints. They describe where a robot can start,
stop, enter, exit, or connect between regions when region geometry alone is not
clear enough. Object names, directions, and manual numbering should not carry
required semantics in V0. Authors may place several anchors with the same label,
and the parser should auto-generate stable ids and topology order from parent
region, position, and prim path. A valid authored scene may use only named
regions, or may add generic objects such as `task_anchor` with custom
properties for extra guidance.

Initial anchor labels:

| Label | Meaning |
| --- | --- |
| `spawn_point` | General start candidate |
| `goal_point` | General goal candidate |
| `street_entry` | Street endpoint or entry |
| `plaza_entry` | Plaza entry or boundary point |
| `building_entry` | Building entry point |
| `indoor_entry` | Indoor-side transition point |
| `outdoor_entry` | Outdoor-side transition point |
| `stairs_bottom` | Bottom stair anchor |
| `stairs_top` | Top stair anchor |
| `corridor_entry` | Corridor entry point |
| `transition_point` | Generic connection point |

### Catalog Generation Rule

Regions determine the task type. In the minimum contract, parser-generated
anchors come from region geometry such as endpoints, centroids, shared borders,
and height extremes. Optional authored anchors can override or clarify starts,
goals, and possible connections. Manual ids are optional.

Examples:

- an `open_street` region can produce endpoint anchors from its long axis and
  generate open street traversal candidates.
- a `stairs_area` region can produce bottom/top anchors from height extremes and
  generate upstairs/downstairs traversal candidates.
- adjacent `outdoor_area` and `indoor_area` regions can produce transition
  anchors along their nearest boundary and generate indoor/outdoor candidates.
- a `plaza` region can produce boundary/centroid anchors and generate plaza
  traversal candidates.
- authored anchor labels such as `street_entry` or `stairs_top` may be used when
  automatic inference is not specific enough.

Composite tasks are generated by connecting atomic segments through nearby or
shared anchors. For example:

```text
open street segment -> stairs segment -> corridor walkway segment
```

becomes a `composite_navigation` task whose sequence contains the three atomic
segments.

V0 should keep topology as an internal graph derived from anchor proximity,
parent region, and explicit top/bottom or indoor/outdoor pairs when present. For
low-cost authoring, parser implementations may also infer endpoint order from
coordinates and infer stair bottom/top from height when a scene uses a more
generic stair anchor label. V0 should keep challenge information as derived
`features`, not as manually authored tags.

## StaticLayoutCandidate

`StaticLayoutCandidate` is one generated fixed-asset arrangement. It allows the
dashboard to preview and lock a layout before regenerating people, vehicles, or
robot tasks.

Core fields:

| Field | Meaning |
| --- | --- |
| `layout_id` | Stable id within the plan |
| `seed` | Static layout seed |
| `asset_count` | Number of fixed assets |
| `placements` | Placement records, or a reference to persisted placements |
| `summary_tags` | Human-readable labels such as sparse, balanced, or dense |
| `warnings` | Candidate-specific warnings |

## TrainingCatalog

`TrainingCatalog` is the full set of robot training tasks that can be generated
for a block and robot type. A selected block should be able to report how many
tasks exist per family, subtype, difficulty, and total.

The catalog is not the user's final selected training set. It is the inventory
that `RobotTaskRequest` filters and samples.

Summary fields:

| Field | Meaning |
| --- | --- |
| `robot_type` | GO2, COCO, Drone, or future robot type |
| `total` | Number of available tasks |
| `by_task_family` | Counts for stable first-level task families |
| `by_task_subtype` | Counts for extensible second-level task subtypes |
| `by_difficulty` | Counts by difficulty |
| `paths` | Optional full path records, possibly paginated later |

## RobotTaskRequest

`RobotTaskRequest` selects a training subset from a catalog.

Core fields:

| Field | Meaning |
| --- | --- |
| `robot_type` | Robot type whose catalog is sampled |
| `include_task_families` | Stable first-level task families to include |
| `include_task_subtypes` | Optional second-level task subtypes to include |
| `exclude_tags` | Tags to remove from the candidate pool |
| `difficulty` | Accepted difficulty values |
| `count` | Number of tasks to sample |
| `seed` | Sampling seed |

## RobotTrainingPath

`RobotTrainingPath` is a navigation task. It is not a low-level trajectory.

Core fields:

| Field | Meaning |
| --- | --- |
| `path_id` | Stable id within the plan |
| `robot_type` | Robot family, initially `GO2` |
| `task_family` | Stable first-level task family |
| `task_subtype` | Optional second-level task subtype |
| `difficulty` | Easy, medium, hard, or custom |
| `start` | World XYZ start point |
| `goal` | World XYZ goal point |
| `waypoints` | Optional path hints in world XYZ |
| `expected_length_m` | Approximate path length |
| `tags` | Searchable labels for preview and training analysis |
| `constraints` | Clearance, avoidance, and interaction settings |

Stable first-level task families:

- `street_traversal`: street travel
- `indoor_outdoor_transition`: indoor/outdoor transition
- `stairs_traversal`: stair traversal
- `plaza_traversal`: plaza travel
- `composite_navigation`: long-horizon task composed from multiple atomic segments

Initial street traversal subtypes:

- `open_street`: open street
- `covered_street`: covered street
- `arcade_street`: arcade street
- `corridor_walkway`: corridor or linked walkway

`task_family` is the stable primary category. `task_subtype` is extensible.
`tags` are additional descriptors and should not be the only source of primary
classification.

## Validation Principles

- A plan should be deterministic for the same config and source data.
- A plan should include warnings for skipped layers, missing source data, or
  unsupported task types.
- A robot path should not silently fall back to a trivial route if requested
  constraints cannot be satisfied.
- A `RobotTaskRequest` should report how many catalog candidates matched before
  and after filtering.
- Realtime preview should return partial plans when useful, but batch generation
  may choose stricter failure behavior.

## Open Questions

- What exact USD placeholder names should encode region labels and anchor labels?
- Should robot path generation consume dynamic routes as hard obstacles, soft
  interaction zones, or both?
- Should weather be part of preview generation, or only runtime metadata?
- Should `ScenarioPlan` embed converted runtime JSONs, or only reference
  artifact paths?
- Should static layout candidates be fully embedded in every preview response,
  or should the response return summaries plus artifact references?
