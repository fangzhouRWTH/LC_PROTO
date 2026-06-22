# Urban Scene Generation Pipeline / 城市场景生成流水线

This repository contains a staged local-XY urban scene generation pipeline. It starts from authored road centrelines and parcel controls, then generates blocks, block zones, adjusted public-space/building zones, building handoff geometry, and walkable pedestrian seed points.

本仓库是一个基于本地 XY 米制坐标的城市场景生成流水线。从人工道路中心线与地块控制开始，逐步生成街区、街区分区、调整后的公共空间/建筑空间、建筑交付几何和步行行人种子点。

## Folder layout / 目录结构

```text
0_json/              input fixtures and generated JSON outputs
0_code_generator/    generator Python files and same-name markdown docs
0_code_render/       same-name Blender renderers
AGENTS.md            repository engineering rules
workflow_rev.md      current workflow contract
workflow.md          short pointer to workflow_rev.md
```

## Current generator order / 当前生成顺序

```text
urban_scene_input.json
  -> block_generator.py
  -> block_zone_generator.py
  -> block_zone_adjustment.py
      -> building_generator.py
      -> walkable_generator.py
```

The two final branches are independent consumers of `block_zone_adjustment` output:

- `building_generator.py` prepares building entrance, facade, street handoff, and massing data.
- `walkable_generator.py` prepares outer-space walkability attributes and pedestrian seed points.

## Main commands / 主要命令

Run the full current fixture chain:

```powershell
python .\0_code_generator\block_generator.py --input .\0_json\urban_scene_input.json --output .\0_json\urban_scene_block_zones.json
python .\0_code_generator\block_zone_generator.py --input .\0_json\urban_scene_block_zones.json --output .\0_json\urban_scene_block_zone_prototypes.json
python .\0_code_generator\block_zone_adjustment.py --input .\0_json\urban_scene_block_zone_prototypes.json --output .\0_json\urban_scene_block_zone_adjustments.json
python .\0_code_generator\building_generator.py --input .\0_json\urban_scene_block_zone_adjustments.json --output .\0_json\urban_scene_buildings.json
python .\0_code_generator\walkable_generator.py --input .\0_json\urban_scene_block_zone_adjustments.json --output .\0_json\urban_scene_walkable.json
```

Render one output in Blender:

```powershell
blender --background --python .\0_code_render\walkable_generator.py -- .\0_json\urban_scene_walkable.json
```

## JSON contract / JSON 约定

- Authored data stays under `inputs`.
- Generated data is appended under `generated`.
- Validation reports are stored under `validation.<module_name>`.
- Coordinates are metres in `local_xy_up_z`.
- Generated objects must keep stable string IDs and source references where applicable.
- Geometry is stored as `Point2D`, `Polyline2D`, `Polygon2D`, `MultiPolygon2D`, or simple extruded handoff records.

## Documentation contract / 文档约定

Each generator has a same-name markdown file in `0_code_generator/` with:

1. purpose / 目的
2. command / 命令
3. logic / 生成逻辑
4. input data schema / 输入数据要求
5. output data schema / 输出数据要求
6. implementation detail / 实现细节
7. render in Blender / Blender 渲染

## Verification / 验证

Recommended checks after generator edits:

```powershell
python -m py_compile .\0_code_generator\<module>.py .\0_code_render\<module>.py
python .\0_code_generator\<module>.py --input <input.json> --output <output.json>
blender --background --python .\0_code_render\<module>.py -- <output.json>
```

Some modules also have unit tests in `0_code_generator/test_*.py`.
