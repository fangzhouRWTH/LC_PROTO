# block_zone_adjustment.py / 街区分区调整生成器

## 1. Purpose / 目的

Adjust block-zone geometry using authored urban design controls, add public passages and covered streets, generate building entrance points, split/label boundary segments, and output colonnade columns.

根据输入的城市设计控制调整街区分区，生成公共通道和骑楼覆盖街道，生成建筑入口点，重切分并标注边界段，同时输出柱廊柱点/柱体。

## 2. Command / 命令

```powershell
python .\0_code_generator\block_zone_adjustment.py --input .\0_json\urban_scene_block_zone_prototypes.json --output .\0_json\urban_scene_block_zone_adjustments.json
blender --background --python .\0_code_render\block_zone_adjustment.py -- .\0_json\urban_scene_block_zone_adjustments.json
```

## 3. Logic / 生成逻辑

1. Read `generated.block_zone_prototypes.block_zones[]`.
2. Merge named building-hole zones into parent building geometry when present.
3. Apply `public_passage_access` controls to generate paired `public_passage` and related `block_entrance` zones.
4. Apply `arcade` controls to generate `street_covered` zones against valid outer building edges.
5. Clip affected source zones with inserted/covered zones.
6. Generate building entrance candidate points and final building entrance points.
7. Split boundary segments so each segment represents one directional relation from its owner zone to one adjacent zone.
8. Split building-entrance segments around entrance points.
9. Assign `boundary_type` to every segment.
10. Ensure boundary segment IDs are unique after all re-splitting.
11. Generate colonnade columns between `street` and `street_covered`.
12. Copy canonical `footprints[]` from upstream.

## 4. Input data schema / 输入数据要求

```text
generated.block_zone_prototypes
  block_zones[]
    id
    block_id
    zone_type
    geometry: Polygon2D | MultiPolygon2D
  footprints[]
  corner_types[]

generated.block_zones
  blocks[]

inputs
  urban_design_elements[]
    type: arcade | public_passage_access
    geometry: Polyline2D or Point2D
    pair_group: optional for public passage access
```

## 5. Output data schema / 输出数据要求

```text
generated.block_zone_adjustments
  selected_zone_types[]
  adjusted_zones[]
    id
    block_id
    zone_type: building | street | street_covered | block_entrance | yard | public_passage
    geometry: Polygon2D | MultiPolygon2D
    boundary_segments[]
      id
      boundary_segment_base_id
      zone_id
      block_id
      zone_type
      boundary_type
      adjacent_zone_id
      adjacent_zone_type
      related_zone_types[]
      geometry: Polyline2D
      start
      end
      length_m
      orientation_deg
  footprints[]
  building_entrance_candidates[]
  building_entrances[]
  colonnade_columns[]

validation.block_zone_adjustment
```

## 6. Implementation detail / 实现细节

### 6.1 输入约定 / Input conventions

- All polygon inputs are local projected metres.
- `building` zones are valid polygonal areas.
- `arcade` is authored as a polyline and only affects valid outer building edges facing the arcade.
- `public_passage_access` points are paired by `pair_group`.

### 6.2 Arcade / street_covered

- A 5 m one-sided strip is generated from the full arcade polyline.
- The strip is translated to matching parallel outer building segments.
- It clips only building geometry and creates `street_covered`.
- It does not apply to inner courtyard edges or short depth edges.

### 6.3 Public passage

- Public passage access points generate paired `block_entrance` zones.
- A rectangular `public_passage` connects paired entrances.
- Public passage clips `street_covered` where they overlap.
- Residential blocks ignore public-passage access controls.

### 6.4 Building entrance points

- Entrance points are generated per individual building polygon.
- R blocks use at most two entrances.
- B/B1/B2 blocks classify candidates into main, service, and secondary.
- Entrance segments are marked by splitting boundary segments around entrance points.

### 6.5 Boundary type enum / 边界类型

Supported `boundary_type` values:

```text
block_entrance
street_boundary_primary
street_boundary_secondary
block_boundary_primary
block_boundary_secondary
block_boundary_other
building_entrance_main
building_wall
yard_boundary
other_type
```

### 6.6 Segment ID uniqueness / Segment ID 唯一性

After all re-splitting, duplicate boundary segment IDs are resolved deterministically. The first occurrence keeps its ID; later occurrences get `_part_02`, `_part_03`, etc. These records remain separate segments.

### 6.7 输出约定 / Output conventions

- `footprints[]` is copied directly from upstream canonical polygon features.
- Boundary segments are grouped inside their owner zone.
- A segment should describe one owner-zone to one adjacent-zone relationship.
- Renderer-only midpoint layers are not output.

## 7. Render in Blender / Blender 渲染

Renderer file:

```text
0_code_render/block_zone_adjustment.py
```

The renderer shows:

- adjusted zones;
- boundary segments;
- building entrance candidates and final entrances;
- colonnade columns;
- copied canonical footprints as polygon meshes with holes;
- authored arcade and public-passage-access input controls.
