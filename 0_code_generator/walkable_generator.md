# walkable_generator.py / 步行生成器

## 1. Purpose / 目的

Generate outer-space walkability attributes and pedestrian seed points from adjusted block zones.

从调整后的街区分区生成外部空间步行属性与行人种子点。

This module excludes `zone_type = building`. It currently outputs segment attributes and pedestrian points only. Walking-flow lines and dynamic/static walkable areas are later steps.

本模块排除 `zone_type = building`。当前只输出 segment 属性和 pedestrian points；walking flow 与 dynamic/static 区域属于后续步骤。

## 2. Command / 命令

```powershell
python .\0_code_generator\walkable_generator.py --input .\0_json\urban_scene_block_zone_adjustments.json --output .\0_json\urban_scene_walkable.json
blender --background --python .\0_code_render\walkable_generator.py -- .\0_json\urban_scene_walkable.json
```

## 3. Logic / 生成逻辑

1. Read `generated.block_zone_adjustments`.
2. Remove `building` zones.
3. Append `walkable_priority` and `walkable` to every remaining boundary segment.
4. Mark corner segments: `boundary_type` is in `BLOCK_BOUNDARY_TYPES` and segment angle is not within `±2°` of `0°`, `90°`, `180°`, or `270°`.
5. Skip non-walkable and corner segments for pedestrian-point generation.
6. Treat colonnade column centers as arcade-column split controls.
7. Generate pedestrian points by arcade-column split rule when applicable.
8. Otherwise generate pedestrian points by length rule.

## 4. Input data schema / 输入数据要求

```text
generated.block_zone_adjustments
  adjusted_zones[]
    zone_type
    boundary_segments[]
      id
      zone_id
      block_id
      zone_type
      boundary_type
      geometry: two-point Polyline2D
      length_m
      orientation_deg
  colonnade_columns[]
    id
    center_point: Point2D
    source_street_covered_zone_id
```

## 5. Output data schema / 输出数据要求

```text
generated.walkable
  adjusted_zones[]                 # non-building zones only
    boundary_segments[]
      walkable_priority
      walkable
      walkability_rule
      is_corner_segment
      pedestrian_point_skip_reason
  pedestrian_points[]
    id
    geometry: Point2D
    source_boundary_segment_id
    source_zone_id
    block_id
    zone_type
    boundary_type
    walkable_priority
    source: arcade_column_split | length_based
    ratio_on_segment
    segment_length_m
    subsegment_length_m
    arcade_column_ids[]
  arcade_columns[]
  boundary_type_priority{}
  non_walkable_boundary_types[]
  excluded_zone_types[]
  supported_boundary_types[]
  counts{}

validation.walkable_generator
```

## 6. Implementation detail / 实现细节

### 6.1 输入约定 / Input conventions

- Coordinates are local projected metres.
- Segment geometry must be two-point `Polyline2D`.
- Segment `orientation_deg` is provided by `block_zone_adjustment.py`.
- Colonnade columns are read from `generated.block_zone_adjustments.colonnade_columns[]`.

### 6.2 Priority and walkability / 优先级与可步行性

| boundary_type | priority | walkable |
| --- | ---: | --- |
| `block_entrance` | 0 | yes |
| `building_entrance_main` | 0 | yes |
| `street_boundary_primary` | 2 | yes |
| `yard_boundary` | 4 | yes |
| `block_boundary_secondary` | 4 | yes |
| `block_boundary_primary` | 6 | yes |
| `street_boundary_secondary` | 6 | yes |
| `building_other_type` | 8 | yes |
| `block_other_type` | 8 | yes |
| `block_boundary_other` | 8 | yes |
| `other_type` | 8 | yes |
| `building_wall` | 15 | no |

Only `building_wall` is non-walkable.

### 6.3 Corner segment rule / 转角 segment 规则

```text
is_corner_segment =
  boundary_type in {
    block_boundary_primary,
    block_boundary_secondary,
    block_boundary_other,
    other_type
  }
  and orientation_deg is not within ±2° of 0°, 90°, 180°, or 270°
```

Corner segments do not generate pedestrian points.

### 6.4 Pedestrian point generation / 行人点生成

Arcade/colonnade split rule:

- column center must be within `1 m` of the segment;
- project matched columns to the segment;
- split by projected ratios;
- each sub-segment longer than `3 m` gets one midpoint pedestrian point.

Length rule if no valid arcade split point is produced:

- `< 50 m`: one midpoint;
- `50–150 m`: two points at `1/3` and `2/3`;
- `> 150 m`: three points at `1/4`, `2/4`, `3/4`.

### 6.5 Embedded parameters / 内置参数

| Constant | Value | Unit | Purpose |
| --- | ---: | --- | --- |
| `ARCADE_COLUMN_MATCH_DISTANCE_M` | 1 | m | column-to-segment match distance |
| `ARCADE_COLUMN_MIN_SUBSEGMENT_LENGTH_M` | 3 | m | minimum subsegment length |
| `SHORT_SEGMENT_LENGTH_M` | 50 | m | one-point threshold |
| `LONG_SEGMENT_LENGTH_M` | 150 | m | two-point threshold |
| `AXIS_ALIGNED_ANGLE_TOLERANCE_DEG` | 2 | degree | axis-alignment tolerance |
| `BLOCK_BOUNDARY_TYPES` | block_boundary_primary, block_boundary_secondary, block_boundary_other, other_type | enum | block-boundary types for corner detection |
| `EXCLUDED_ZONE_TYPES` | building | enum | zones excluded from this module |

### 6.6 输出约定 / Output conventions

- Output keeps original scene data and appends `generated.walkable`.
- `adjusted_zones[]` is a filtered copy of non-building adjusted zones.
- Pedestrian points keep source boundary segment IDs.
- No walking lines or dynamic/static areas are generated yet.

## 7. Render in Blender / Blender 渲染

Renderer file:

```text
0_code_render/walkable_generator.py
```

The renderer shows:

- adjusted zone boundaries;
- boundary segments grouped by `zone_type`;
- green/red segment coloring for walkable/non-walkable;
- pedestrian points;
- arcade column points used for split logic.
