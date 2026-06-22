# block_generator.py / 街区生成器

## 1. Purpose / 目的

Validate the authored road-centreline input, derive the complete road network including intersections, and generate rounded road-width-adjusted block polygons.

校验人工输入的道路中心线，推导包含交叉点的完整道路网络，并生成经过道路宽度偏移与转角圆角处理的街区边界。

This module is the first generator in the pipeline. It only uses authored global input and does not require authored intersections.

本模块是流水线第一步，只读取人工全局输入，不要求人工提供道路交叉点。

## 2. Command / 命令

```powershell
python .\0_code_generator\block_generator.py --input .\0_json\urban_scene_input.json --output .\0_json\urban_scene_block_zones.json
blender --background --python .\0_code_render\block_generator.py -- .\0_json\urban_scene_block_zones.json
```

## 3. Logic / 生成逻辑

1. Validate scene metadata, road IDs, road classes, widths, and centreline coordinates.
2. Split road centrelines into source segments.
3. Derive road intersections from centreline segment intersections.
4. Build a planar road grid from sorted unique road x/y coordinates.
5. Generate candidate cells between adjacent road centreline coordinates.
6. Offset every cell inward by adjacent road half-widths.
7. Apply road-class-pair corner radii to produce rounded block corners.
8. Output generated road network, intersections, road surfaces, and blocks.

## 4. Input data schema / 输入数据要求

```text
scene_info
  scene_id
  coordinate_system = local_xy_up_z
  unit = meter

inputs
  roads[]
    id: string
    road_class: expressway | tree-lined avenue | primary | secondary | local | internal road | internal road(residential school)
    width_m: optional positive number
    centerline: [[x, y], [x, y], ...]
```

`inputs.intersections` is forbidden. Intersections are generated from roads.

禁止输入 `inputs.intersections`。交叉点由道路中心线推导。

## 5. Output data schema / 输出数据要求

```text
generated.block_zones
  road_network
    source_segments[]
    intersections[]
    road_surfaces[]
  blocks[]
    id
    polygon: closed Polyline2D ring
    raw_centerline_cell
    road_width_adjustments[]
    corner_treatments[]
    adjacent_road_ids[]
    adjacent_road_classes[]

validation.block_generator
  status
  counts
  key_parameters
  warnings[]
  errors[]
```

The output preserves the original `inputs`.

输出保留原始 `inputs`。

## 6. Implementation detail / 实现细节

### 6.1 输入约定 / Input conventions

- Coordinates are local projected metres in XY, with Z up reserved for render/3D stages.
- Road centreline points must be finite numeric `[x, y]`.
- Each road centreline segment must have positive length.
- If `width_m` is missing, the embedded road-class default is used.

### 6.2 Embedded parameters / 内置参数

| Constant | Value | Unit | Purpose |
| --- | ---: | --- | --- |
| `DEFAULT_ROAD_WIDTH_M.expressway` | 60 | m | default road corridor width |
| `DEFAULT_ROAD_WIDTH_M.tree-lined avenue` | 40 | m | default road corridor width |
| `DEFAULT_ROAD_WIDTH_M.primary` | 40 | m | default road corridor width |
| `DEFAULT_ROAD_WIDTH_M.secondary` | 24 | m | default road corridor width |
| `DEFAULT_ROAD_WIDTH_M.local` | 15 | m | default road corridor width |
| `DEFAULT_ROAD_WIDTH_M.internal road` | 15 | m | default road corridor width |
| `CORNER_RADIUS_VALUES_M` | matrix | m | radius by adjacent road-class pair |
| `EPSILON` | `1e-9` | m | numeric degeneracy threshold |

Input `road.width_m` overrides the default width. Corner radius is embedded and has no current input override.

### 6.3 Geometry rules / 几何规则

- Road width adjustment is road corridor offset, not building setback.
- Intersections are derived from line intersection.
- Block cells are clipped by shifted half-plane boundaries.
- Rounded corners store both original and rounded geometry data.
- Invalid or zero-area geometry fails clearly.

### 6.4 输出约定 / Output conventions

- Every generated object has a stable `id`.
- Blocks include enough intermediate data for audit: raw cell, road-width offsets, corner treatment records.
- Road surfaces and intersections are included for render checking.

## 7. Render in Blender / Blender 渲染

Renderer file:

```text
0_code_render/block_generator.py
```

The renderer shows:

- authored road centre lines;
- derived road surfaces;
- derived intersections;
- raw/adjusted/rounded block boundaries;
- per-object custom properties copied from JSON.

渲染器显示输入道路、推导道路面、交叉点和最终街区边界，并把 JSON 属性写入 Blender object 和 mesh data-block。
