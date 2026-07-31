# Block Labeling Guide V0

本文档给建模同事使用，说明真实街区 block 需要如何打标签，才能被
Scenario Platform 自动生成机器人训练路径目录。

V0 的目标是降低标注成本：**只标区域，不标路径；只标语义，不标编号**。
系统会根据区域几何、标高、邻接关系自动推断端点、连通图和训练任务。

## 核心原则

- 只给真实可通行或任务相关的“区域面”打标签。
- 不需要手动命名 `street_1`、`street_2`、`stairs_top_1` 之类编号。
- 不需要在模型里放文字标签，界面也不会显示这些标签文字。
- 不需要手动画路线，路线由程序从区域关系里生成。
- 不同标高的区域不能直接连通，必须通过 `stairs_area` 或后续的
  `ramp_area` 这类垂直连接区域连接。
- 区域语义可以直接写在对象/prim 名称里，例如 `region_open_street_001`。
- 如果同时存在 `simworld:region_label` custom property，程序会优先使用该属性。

## 必填命名约定

每个任务区域对象必须使用以下命名格式之一：

```text
region_<supported_label>
region_<supported_label>_<suffix>
```

示例：

```text
region_open_street_001
region_plaza_001
region_stairs_area_main
```

也支持可选 custom property：

| Property | Value | 说明 |
| --- | --- | --- |
| `simworld:region_label` | 见下方标签表 | 区域语义标签；存在时优先于名称解析 |

推荐同时添加：

| Property | Value | 说明 |
| --- | --- | --- |
| `simworld:block_id` | 例如 `Block_0` | 街区 ID |
| `simworld:authoring_role` | `task_region` | 标明这是任务区域 |

如果一个 block 里有多个同类区域，可以都叫有意义的名字，例如
`region_open_street_north`、`region_open_street_south`。程序会自动生成稳定
ID，例如 `open_street_01`、`open_street_02`。

## V0 支持的 Region Labels

| Label | 用途 | 典型几何 |
| --- | --- | --- |
| `open_street` | 开敞街道行进任务 | 无顶棚室外街道、人行通道 |
| `covered_street` | 有盖街道行进任务 | 有顶棚但非骑楼的室外/半室外街道 |
| `arcade_street` | 骑楼街道行进任务 | 骑楼、柱廊街道、沿街廊下空间 |
| `corridor_walkway` | 连廊/走廊行进任务 | 连廊、架空走廊、室内外连接走道 |
| `plaza` | 广场行进任务 | 广场、院落、开敞活动场地 |
| `stairs_area` | 楼梯上下任务、跨标高连接 | 楼梯整体通行面，可用斜面近似 |
| `indoor_area` | 室内侧任务区域 | 建筑入口后的室内/半室内区域 |
| `outdoor_area` | 室外侧任务区域 | 建筑入口前的室外等候/过渡区域 |
| `entrance` | 建筑/街区入口过渡点 | 门洞、门厅前后、出入口缓冲区域 |

后续可扩展但 V0 暂不强依赖：

| Label | 用途 |
| --- | --- |
| `ramp_area` | 坡道跨标高连接 |
| `elevator_area` | 电梯/垂直交通候选区域 |
| `crosswalk` | 人行横道 |
| `vehicle_lane` | 车道 |

## 几何标注要求

### 区域面

每个 region 应该是一个 mesh 面或一组能代表通行范围的面。V0 推荐使用单个
简化 polygon 面，不需要和视觉模型完全重合。

推荐：

- 用低面数 polygon 覆盖可通行范围。
- 回字型、L 型等带洞或凹形区域可以用多个面片围出真实可通行范围；中间不可通行区域不要填面。
- 区域面放在真实通行高度上。
- 街道、广场、室内外区域尽量是水平面。
- 楼梯可用一个从底部到顶部的斜面表示。
- 连廊要放在真实连廊高度上。

不推荐：

- 给柱子、树、栏杆、屋顶、装饰面打 region 标签。
- 给完整建筑外壳打 region 标签。
- 使用大量细碎面片代表同一个逻辑区域。
- 不同标高的区域重叠在 XY 上但没有垂直连接区域。

### 楼梯和跨标高连接

`stairs_area` 是 V0 最重要的连接器。程序会根据它的最低点和最高点推断：

- `upstairs`
- `downstairs`
- 低标高区域到高标高区域的连通关系

如果低处 plaza 和高处 corridor 没有 `stairs_area` 或 `ramp_area`，程序应认为
它们不可直接连通。

### 室内外区域

`outdoor_area` 和 `indoor_area` 不会因为距离近就直接互相连通。它们必须满足以下
条件之一：

- 位于同一标高且几何邻接。
- 通过 `stairs_area` / `ramp_area` 等连接器连通。
- 通过 `entrance` 区域明确入口连接。

`entrance` 是入口语义连接器。为了容忍手工标注时留出的很小缝隙，程序允许
`entrance` 在同一标高下桥接附近的 `indoor_area`、`outdoor_area`、街道或广场区域。
桥接距离由生成器参数 `entrance_bridge_tolerance_m` 控制，默认 2.0m。超过这个距离仍视为不连通。

这可以避免生成“从室外地面直接飞到二层室内”的错误路径，同时也避免因为小缝导致入口断图。

## 自动推断规则

程序会从 region 几何中推断：

| 推断项 | 来源 |
| --- | --- |
| 区域编号 | 解析出的 label + 稳定排序 |
| 街道起终点 | 区域长轴两端 |
| 广场穿越路径 | 区域横向/纵向穿越 |
| 楼梯上下点 | `stairs_area` 的高度最低/最高端 |
| 区域内部路径 | 沿已标注 mesh face 的邻接图生成折线，避免穿过未标注洞/建筑 |
| 区域邻接 | 实际 mesh face polygon 接触/重叠 + 标高一致 |
| 跨标高连通 | `stairs_area` / `ramp_area` |
| 长时序任务 | 连通图上的多区域路径枚举 |
| 入口识别 | `entrance` region 的安全中心点，用于入口过渡任务与 dashboard marker |

因此同事只需要标清“什么区域是什么类型”，不用标完整 topology。

## 可选 Anchor（V0 暂不要求）

如果某些真实 block 只靠区域几何推断不稳定，后续可以加 anchor 作为提示。
但当前 V0 不要求同事标 anchor。

可能的可选 anchor：

| Label | 用途 |
| --- | --- |
| `spawn_point` | 起点候选 |
| `goal_point` | 终点候选 |
| `building_entry` | 建筑入口 |
| `stairs_bottom` | 楼梯底部 |
| `stairs_top` | 楼梯顶部 |
| `transition_point` | 通用连接点 |

如果使用 anchor，也不要手动编号。可以多个对象都使用同一个
`simworld:anchor_label`，程序会自动编号。

## Blender 操作建议

1. 新建一个 collection，例如 `TaskRegions`。
2. 在该 collection 下创建简化区域面。
3. 按 `region_<supported_label>_<suffix>` 命名每个区域对象，例如：

```text
region_open_street_001
region_plaza_001
region_stairs_area_001
region_entrance_main
```

4. 可选添加 custom properties，例如：

```text
simworld:block_id = Block_0
simworld:authoring_role = task_region
```

5. 视觉模型保留原样，不需要给视觉模型打 region 标签。
6. 不需要在场景里添加文字标签。

## 最小合格示例

一个可测试的最小 block 可以包含：

```text
region_open_street_001
region_plaza_001
region_stairs_area_001
region_corridor_walkway_001
region_indoor_area_001
```

如果 `open_street -> plaza -> stairs_area -> corridor_walkway -> indoor_area`
几何上相邻且标高合理，程序应生成：

- 单一区域街道/广场/楼梯任务
- 上楼梯/下楼梯任务
- 多区域长时序任务

## 生成模式

训练目录生成支持三种模式：

| Mode | 用途 |
| --- | --- |
| `preview` | Dashboard 快速预览，默认最多 4 个 region 的组合路径 |
| `coverage` | 覆盖测试，枚举当前 region graph 上所有 simple region path |
| `sampling` | 训练批次候选，保留 atomic task，并从 coverage graph path 中分层抽样 |

`plaza` 会尽量按完整连续覆盖面处理：如果起终点直线完全落在 plaza 的标注面并且不穿洞，会生成平滑直线路径。

## 检查标准

一个 block 交付前应满足：

- USD 中能读到所有 `region_<supported_label>` 区域名称，或 `simworld:region_label`。
- region 数量和同事预期一致。
- 未知 label 数量为 0。
- 关键区域没有意外孤立。
- 跨标高路径必须经过 `stairs_area` / `ramp_area`。
- viewer 中不显示标签文字，但路径能叠加到正确区域。

## 当前已知限制

- V0 不是完整 navmesh/pathfinding；当前路径是沿标注 face graph 的预览折线，不保证最短或最平滑。
- 区域邻接会使用 mesh face polygon，避免把回字型区域的洞当成可通行面；复杂入口仍可能需要后续 anchor。
- 大型真实 block 建议用简化 region 面，不要直接把视觉 mesh 当 region。
- 视觉底图可以从 Blender 截平面或正交渲染生成，但路径生成仍以 region
  标签为准。

