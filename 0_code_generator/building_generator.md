# building_generator.py / 建筑生成器

## 1. Purpose / 目的

Generate the building-branch handoff from adjusted block-zone output. It creates building entrance groups, simple extruded context models, block-level mass models, street handoff geometry, and facade segment handoff geometry.

从调整后的街区分区生成建筑分支交付数据，包括建筑入口组、简化拉伸上下文模型、街区建筑体量模型、街道几何交付和立面边界段交付。

## 2. Command / 命令

```powershell
python .\0_code_generator\building_generator.py --input .\0_json\urban_scene_block_zone_adjustments.json --output .\0_json\urban_scene_buildings.json
blender --background --python .\0_code_render\building_generator.py -- .\0_json\urban_scene_buildings.json
```

## 3. Logic / 生成逻辑

1. Read `generated.block_zone_adjustments`.
2. Validate canonical `footprints[]`.
3. Collect `building_entrance_main` boundary segments from `building` zones.
4. Match each entrance segment to the nearest same-block canonical footprint.
5. For each entrance segment, output a `building_entrance` group with the segment and related context building layers.
6. Output street/public handoff geometry from `street`, `street_covered`, and `public_passage`.
7. Output facade handoff geometry from all building boundary segments.
8. Generate block-level building mass layers from canonical footprints.

## 4. Input data schema / 输入数据要求

```text
generated.block_zone_adjustments
  adjusted_zones[]
    zone_type
    geometry
    boundary_segments[]
      boundary_type
      geometry: Polyline2D
      adjacent_zone_type
      building_entrance_ids[]
  footprints[]
    feature_type = PolygonFeature2D
    block_id
    land_use
    geometry: Polygon2D | MultiPolygon2D
  building_entrances[]
```

## 5. Output data schema / 输出数据要求

```text
generated.buildings
  footprints[]
  building_entrance
    group_name
    groups[]
  building_entrance_groups[]
    building_entrance_segment
    related_building_models[]
  building_mass
    group_name
    groups[]
  building_mass_groups[]
    models[]
  street_geometry[]
  building_facade_geometry[]
  building_list[]
  generation_reports[]

validation.building_generator
```

## 6. Implementation detail / 实现细节

### 6.1 输入约定 / Input conventions

- Footprints are canonical polygon features copied from block-zone generation.
- Holes and MultiPolygons are supported.
- Boundary segments use two-point `Polyline2D`.
- Invalid geometry fails fast.

### 6.2 Building entrance groups

- Entrance groups are created from `boundary_type = building_entrance_main`.
- If the entrance segment faces `street_covered` or `public_passage`, the related context model has one layer.
- Otherwise the related context model has three layers.
- R floor height is `3 m`; B/B1/B2 floor height is `5 m`.

### 6.3 Building mass layers

For R:

- 3 layers;
- each layer uses canonical footprint geometry;
- each layer height is `3 m`.

For B/B1/B2:

- layer 1 uses footprint clipped by same-block `public_passage` and `street_covered`;
- layer 2 uses footprint clipped by same-block `public_passage` only;
- layer 3 uses original footprint;
- each layer height is `5 m`.

### 6.4 Handoff branches

- `street_geometry[]` is for later street-scape work.
- `building_facade_geometry[]` is for facade work.
- `building_entrance_groups[]` is for entrance-specific generation.

### 6.5 Embedded parameters / 内置参数

| Constant | Value | Unit | Purpose |
| --- | ---: | --- | --- |
| `RESIDENTIAL_FLOOR_HEIGHT_M` | 3 | m | R layer height |
| `COMMERCIAL_FLOOR_HEIGHT_M` | 5 | m | B/B1/B2 layer height |
| `DEFAULT_CONTEXT_LEVEL_COUNT` | 3 | floor | default entrance context height |
| `LOW_COVERED_CONTEXT_LEVEL_COUNT` | 1 | floor | entrance context beside street-covered/public-passage |
| `LAYER_CLIP_ZONE_TYPES_BY_LAYER[1]` | public_passage, street_covered | enum | first-layer clipping |
| `LAYER_CLIP_ZONE_TYPES_BY_LAYER[2]` | public_passage | enum | second-layer clipping |

### 6.6 输出约定 / Output conventions

- Each 3D model is represented as `ExtrudedMultiPolygon3D` with base polygon, `z_base_m`, and `height_m`.
- No mesh triangulation is performed in generator output.
- Source footprint and source zone IDs are preserved.

## 7. Render in Blender / Blender 渲染

Renderer file:

```text
0_code_render/building_generator.py
```

The renderer shows:

- source footprints;
- street/public handoff geometry;
- facade source segments;
- building entrance segments;
- entrance context models;
- block mass models as independent layers.
