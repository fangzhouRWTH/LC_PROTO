# block_zone_generator.py / 街区分区与首层原型生成器

## 1. Purpose / 目的

Generate buildable zones, first-floor footprint prototypes, public corner zones, building zones, and street zones from `block_generator.py` output.

从 `block_generator.py` 的街区结果生成可建设范围、首层建筑原型、角部公共空间、建筑区和街道区。

This module owns block-level generation before later adjustment and building/walkable branches.

本模块负责后续调整、建筑与步行分支之前的街区级生成。

## 2. Command / 命令

```powershell
python .\0_code_generator\block_zone_generator.py --input .\0_json\urban_scene_block_zones.json --output .\0_json\urban_scene_block_zone_prototypes.json
blender --background --python .\0_code_render\block_zone_generator.py -- .\0_json\urban_scene_block_zone_prototypes.json
```

## 3. Logic / 生成逻辑

1. Read rounded blocks and parcel controls.
2. Classify block frontage from adjacent road classes.
3. Generate setback/buildable boundaries.
4. Classify corners as normal, transit, or open-plaza.
5. Select `footprint_prototype_mode` by parcel control or default.
6. Generate first-floor prototype footprint geometry.
7. Apply normal/transit/open-plaza corner treatment.
8. Generate `building`, `yard`, `block_entrance`, and residual `street` block zones.
9. Export canonical `footprints[]` as polygon features for downstream building generation.

## 4. Input data schema / 输入数据要求

```text
generated.block_zones
  blocks[]
    id
    polygon
    adjacent_road_ids[]
    adjacent_road_classes[]

inputs
  parcel_controls[]
    block_id
    land_use: R | B | B1 | B2
    footprint_prototype_mode: optional O_shape | C_shape | L_shape | II_shape | I_shape | mall_bigbox
    podium_depth_m: optional positive number
    corner_treatment_modes: optional map
  transit_nodes[]: optional point controls
  open_space_nodes[]: optional point controls
```

## 5. Output data schema / 输出数据要求

```text
generated.block_zone_prototypes
  corner_types[]
  corner_treatments[]
  public_zones[]
  buildable_zones[]
  mass_prototypes[]
    id
    block_id
    land_use
    footprint_prototype_mode
    first_floor_components[]
  block_zones[]
    id
    block_id
    zone_type: building | street | yard | block_entrance
    geometry: Polygon2D | MultiPolygon2D
  footprints[]
    id
    feature_type = PolygonFeature2D
    geometry_role = canonical_first_floor_footprint_area
    geometry: Polygon2D | MultiPolygon2D, holes supported

validation.block_zone_generator
```

## 6. Implementation detail / 实现细节

### 6.1 输入约定 / Input conventions

- Block polygons are local projected metre polygons.
- Current buildable-zone generation expects four-edge convex block envelopes.
- `land_use = R` supports `O_shape`, `C_shape`, `L_shape`, `II_shape`, `I_shape`.
- `land_use = B/B1/B2` supports `O_shape`, `C_shape`, `L_shape`, `II_shape`, `I_shape`, and `mall_bigbox`.
- `multi_box` is reserved and not dispatched.

### 6.2 Frontage and setback / 沿街面与退距

| Road class | Frontage type |
| --- | --- |
| `tree-lined avenue`, `primary` | `primary_frontage` |
| `secondary` | `secondary_frontage` |
| `local`, `internal road`, `internal road(residential school)` | `back_frontage` |
| `expressway` | `back_expressway_frontage` |

Default setbacks:

| Frontage | Setback |
| --- | ---: |
| `primary_frontage` | 10 m |
| `secondary_frontage` | 8 m |
| `back_frontage` | 6 m |
| `back_expressway_frontage` | uses primary-frontage setback currently |

### 6.3 Footprint prototype modes / 首层原型类型

- `O_shape`: perimeter band around all sides.
- `C_shape`: three-sided band.
- `L_shape`: two adjacent sides.
- `II_shape`: two opposite sides.
- `I_shape`: one side.
- `mall_bigbox`: commercial footprint based on buildable zone before corner/public clipping.

R uses default podium depth `12 m`; B/B1/B2 use default podium depth `24 m`. Valid parcel `podium_depth_m` overrides defaults.

### 6.4 Corner treatment / 转角处理

- Normal corners use chamfer treatment tied to podium depth.
- Transit and open-plaza corners can generate chamfer or rectangular yard depending on the block/control mode.
- Corner-created public space is output as `yard` or `block_entrance` according to the generation rule.

### 6.5 输出约定 / Output conventions

- `block_zones[]` partitions the rounded block into non-overlapping public/building/street zones.
- `footprints[]` is the canonical downstream handoff and may contain holes.
- Generated geometry uses Shapely/GEOS overlay and fails if invalid, empty, or non-polygonal.

## 7. Render in Blender / Blender 渲染

Renderer file:

```text
0_code_render/block_zone_generator.py
```

The renderer shows:

- input rounded blocks;
- buildable zones;
- block zones by `zone_type`;
- first-floor prototype components;
- canonical footprint polygons with holes;
- corner treatment zones.
