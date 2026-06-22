# workflow_rev.md / 当前生成工作流

This document is the current project workflow contract. It describes only the active integrated pipeline in this repository.

本文档是当前项目的工作流约定，只描述本仓库正在使用的集成生成流水线。

## 1. Purpose / 目的

Generate an urban scene from simple authored inputs:

- road centre lines;
- parcel controls;
- transit/open-space/design control points or polylines.

The pipeline derives intersections, blocks, block zones, building handoff geometry, and walkable pedestrian seed points.

从简单人工输入生成城市场景：道路中心线、地块控制、交通/开放空间/城市设计控制点或线。流水线推导交叉点、街区、街区分区、建筑交付几何与步行行人种子点。

## 2. Command / 命令

Base fixture:

```powershell
python .\0_code_generator\block_generator.py --input .\0_json\urban_scene_input.json --output .\0_json\urban_scene_block_zones.json
python .\0_code_generator\block_zone_generator.py --input .\0_json\urban_scene_block_zones.json --output .\0_json\urban_scene_block_zone_prototypes.json
python .\0_code_generator\block_zone_adjustment.py --input .\0_json\urban_scene_block_zone_prototypes.json --output .\0_json\urban_scene_block_zone_adjustments.json
python .\0_code_generator\building_generator.py --input .\0_json\urban_scene_block_zone_adjustments.json --output .\0_json\urban_scene_buildings.json
python .\0_code_generator\walkable_generator.py --input .\0_json\urban_scene_block_zone_adjustments.json --output .\0_json\urban_scene_walkable.json
```

Suffix fixtures use the same chain with `_BF`, `_BO`, or `_RO` suffixes.

## 3. Logic / 生成逻辑

```text
0_json/urban_scene_input*.json
  |
  v
1. block_generator
   - validate authored roads
   - derive intersections and road network
   - generate rounded road-width-adjusted blocks
  |
  v
2. block_zone_generator
   - generate buildable zones
   - generate first-floor footprint prototypes
   - generate building / street / yard / block_entrance zones
  |
  v
3. block_zone_adjustment
   - apply arcade and public-passage controls
   - generate street_covered and public_passage
   - split and classify boundary segments
   - generate building entrance points and colonnade columns
  |
  +--> 4A. building_generator
  |      - building entrance groups
  |      - building mass layers
  |      - facade and street handoff geometry
  |
  +--> 4B. walkable_generator
         - outer-space segment walkability
         - pedestrian seed points
```

## 4. Input data schema / 输入数据要求

The authored root input is:

```text
scene_info
  scene_id
  coordinate_system = local_xy_up_z
  unit = meter
  random_seed

inputs
  roads[]
    id
    road_class
    width_m optional
    centerline[]
  parcel_controls[]
    block_id
    land_use
    footprint_prototype_mode optional
    podium_depth_m optional
  transit_nodes[] optional
  open_space_nodes[] optional
  urban_design_elements[] optional
    type = arcade | public_passage_access
```

Authored intersections are not allowed; road intersections are derived.

## 5. Output data schema / 输出数据要求

Major generated namespaces:

```text
generated.block_zones
generated.block_zone_prototypes
generated.block_zone_adjustments
generated.buildings
generated.walkable

validation.block_generator
validation.block_zone_generator
validation.block_zone_adjustment
validation.building_generator
validation.walkable_generator
```

Each module preserves existing `inputs` and appends its own generated namespace.

## 6. Implementation detail / 实现细节

### 6.1 输入约定 / Input conventions

- Coordinates are metres in local XY.
- Geometry operations are planar.
- IDs are stable strings.
- Required invalid input fails clearly.

### 6.2 Geometry convention / 几何约定

- Point: `Point2D`
- Line: `Polyline2D`
- Area: `Polygon2D` or `MultiPolygon2D`
- Polygon holes are represented under `holes`.
- 3D building handoff uses simple extruded polygon records.

### 6.3 Branching convention / 分支约定

`block_zone_adjustment` is the common source for:

- building branch;
- walkable branch.

The two branches do not silently read each other’s output.

### 6.4 Output convention / 输出约定

- Every output should contain source references where meaningful.
- Boundary segments should be unique and stable after re-splitting.
- Renderer output is for visual debugging and does not define the data contract.

## 7. Render in Blender / Blender 渲染

Each generator has a same-name renderer:

```text
0_code_render/block_generator.py
0_code_render/block_zone_generator.py
0_code_render/block_zone_adjustment.py
0_code_render/building_generator.py
0_code_render/walkable_generator.py
```

Renderers must:

- read the generated JSON;
- render relevant input and output layers;
- create only their own root collection;
- attach JSON attributes as Blender custom properties;
- use flat plan-view geometry unless the module explicitly renders massing.

## 8. Current modules / 当前模块

| Order | Module | Output |
| ---: | --- | --- |
| 1 | `block_generator.py` | `urban_scene_block_zones*.json` |
| 2 | `block_zone_generator.py` | `urban_scene_block_zone_prototypes*.json` |
| 3 | `block_zone_adjustment.py` | `urban_scene_block_zone_adjustments*.json` |
| 4A | `building_generator.py` | `urban_scene_buildings*.json` |
| 4B | `walkable_generator.py` | `urban_scene_walkable*.json` |
