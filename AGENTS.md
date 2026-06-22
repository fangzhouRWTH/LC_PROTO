# Agent Instructions: JSON, Generators, and Renderers / 代理指令：JSON、生成器与渲染器

These rules apply to every JSON fixture, generator, and Blender renderer in this project unless a newer workflow specification explicitly replaces a rule.

以下规则适用于本项目后续的所有 JSON 数据、生成器和 Blender 渲染器；除非新的工作流规范明确替代某条规则。

## 1. File layout and naming / 文件布局与命名

- Generator code belongs in `0_code_generator/<module_name>.py`.
- Blender renderer code belongs in `0_code_render/<module_name>.py`.
- The generator and renderer for one module must use the **same file name**.
- Human-readable module logic belongs in `0_code_generator/<module_name>.md`, written in Chinese and English.
- Input and generated JSON fixtures belong in `0_json/`.
- When a generator's logic, input/output schema, geometry, attributes, or validation behaviour changes, update its same-name `.md` file in the same task.
- Review its same-name Blender renderer in the same task. Update the renderer whenever the changed result should be visually inspected, has new geometry/attributes, or changes an existing rendered geometry. If no renderer change is needed, state the reason in the handoff.

生成器、同名 Blender 渲染器、双语逻辑说明和 JSON 数据必须按上述目录与命名规则保存。

## 2. Scene data contract / 场景数据约定

- Keep authored data in `inputs` and generated data in `generated`; never overwrite the authored input.
- Preserve all original input fields when writing a generated JSON file.
- Every generated object needs a stable string `id` and, when applicable, source-reference IDs.
- Store units in metres and use `local_xy_up_z` coordinates.
- Add a `validation.<module_name>` result with status, key parameters, counts, warnings, and errors where applicable.

人工输入必须放在 `inputs`，生成结果必须放在 `generated`。写出结果时不得覆盖原始输入。所有生成对象需要稳定的字符串 `id`，并尽可能保留来源引用。

## 3. Validation before generation / 生成前校验

- Validate all authored inputs before generating any geometry.
- Stop with a clear error when required data is invalid; do not write a partial result as valid output.
- Keep the authored input minimal. Do not require data that can be derived reliably.
- Example: road intersections are derived from road centre lines and must not be authored in `inputs.intersections`.
- Use explicit tolerances for geometry operations and expose important tolerances through command-line arguments or generation options.

所有人工输入必须在几何生成前完成校验。必需数据无效时应明确报错，不能把部分结果作为有效输出。可以可靠推导的数据不应要求人工输入；例如道路交叉口应由道路中心线推导，而不是写入 `inputs.intersections`。

## 4. Configuration policy / 配置策略

- Reuse existing documented project rules when they still match the current workflow.
- If a small, stable rule is required by one generator, embed it as a clearly named Python constant rather than adding a YAML dependency.
- Document the source of every reused rule in the module `.md` file.
- Every embedded parameter must be listed in the same-name module `.md` file with its name, current value, unit, purpose, adjustment location, input-override precedence, and source rule where applicable.
- Input-level controls override embedded defaults when they are present and valid.

可复用的既有项目规则应被复用。单一生成器需要的小型稳定规则直接写为命名清晰的 Python 常量，不新增 YAML 依赖。输入中的有效控制参数优先于内置默认值。

## 5. Generator output geometry / 生成几何规则

- A generator must output both final geometry and enough intermediate/source geometry to audit its decision.
- When a final boundary is offset or adjusted, retain the pre-adjustment geometry and record every offset component.
- Example: a road-width-adjusted block must retain `road_centerline_polygon` and record road half-width and road-width offset for each boundary segment. Building setbacks belong to the later building-generation stage.
- Do not silently infer cross-branch data. Follow the dependencies defined in `workflow_rev.md`; only the scene assembler joins independent branches.

生成器必须输出最终几何以及足以审查其决策的中间/来源几何。最终边界经过偏移或调整时，必须保留调整前几何并记录每个偏移组成部分。不得静默读取其他工作流分支的数据；独立分支只由最终场景组装器汇合。

## 6. Blender renderer requirements / Blender 渲染器要求

- Each generator must have a same-name renderer in `0_code_render`.
- The renderer reads the generated JSON, which also contains the original `inputs`, and renders **both** the relevant input data and the generated result for visual comparison.
- Put each semantic layer in a separately named Blender collection, for example `InputRoadNetwork`, `DerivedRoadSegments`, `Blocks`, `BlockBoundaries`, and `Intersections`.
- Delete and recreate only the renderer's own root collection. Never delete unrelated scene objects or collections.
- Use flat geometry for plan-view debugging:
  - represent road/path/line areas with flat quadrilateral meshes;
  - represent points with flat filled circles;
  - do not use cubes, spheres, tubes, or other volumetric primitives unless a later specification explicitly requests 3D volume.
- Use distinct colours and small Z offsets so input, derived, and final geometry can be compared without z-fighting.

每个生成器都必须有同名 Blender 渲染器。渲染器读取包含原始 `inputs` 的生成 JSON，并同时渲染相关输入数据与生成结果。每个语义层使用独立 Blender Collection。只删除本渲染器自己的根 Collection，不能删除无关场景对象。

平面调试时：线/道路使用平面四边形网格，点使用平面实心圆；除非后续规范明确要求三维体量，否则不得使用立方体、球体、管状曲线或其他体积图元。输入、推导和最终几何必须使用不同颜色和微小 Z 偏移。

## 7. Geometry attributes in Blender / Blender 几何属性

- Attach the source and generated attributes to every rendered object as Blender custom properties.
- Attach the same properties to the geometry datablock (`obj.data`) when it exists.
- Store scalar values as native custom-property values.
- Store arrays and nested objects as UTF-8 JSON strings.
- Add a `geometry_role` property that identifies why the geometry exists, such as `input_road_surface`, `derived_road_segment`, `road_width_adjusted_block`, `rounded_block_corner`, or `derived_intersection`.

每个渲染对象都必须附带来源和生成属性的 Blender 自定义属性，并在可用时同步附加到 `obj.data` 几何数据块。标量使用原生属性值；数组和嵌套对象使用 UTF-8 JSON 字符串。必须增加 `geometry_role` 来说明几何用途。

## 8. Verification / 验证

For every generator change:

1. Run the generator against its fixture JSON.
2. Parse the output JSON and check expected counts and required fields.
3. Run `python -m py_compile` on generator and renderer Python files.
4. Run the Blender renderer in background mode when Blender is available.

每次修改生成器后：运行 JSON fixture、解析输出并检查数量和字段、执行 Python 编译检查；如果 Blender 可用，则以后台模式运行渲染器。

Example command from `C:\total` / 在 `C:\total` 中的示例命令：

```powershell
python .\0_code_generator\block_generator.py --input .\0_json\urban_scene_input.json --output .\0_json\urban_scene_block_zones.json
blender --background --python .\0_code_render\block_generator.py -- .\0_json\urban_scene_block_zones.json
```

---

## 9. Engineering Role and Correctness / 工程角色与正确性

Act as a senior software engineer. The goal is not merely to make code run; implement the requested logic correctly, cleanly, and maintainably enough for strict code review.

Follow the user's specified logic first. Do not replace it with generic fallback behaviour, simplified approximations, fake implementations, guessed coordinates, fake IDs, or placeholder rules.

正确性优先于表面上的“鲁棒性”。错误结果比清晰失败更糟。必须优先实现用户指定的逻辑，不得用泛化回退、简化近似、伪造数据或占位规则替代。

### Fail-fast policy / 快速失败策略

For core computation, stop with a clear error when required input is missing, CRS is unknown, geometry is unsafe or invalid, configuration is incomplete, a dependency is missing, or the requested algorithm cannot be implemented correctly.

Do not use catch-all `try/except Exception`, silent `pass`, empty/dummy return values, or hidden best-effort behaviour to keep a core pipeline running.

If an explicitly authorised fallback is necessary, document why it exists, when it triggers, the correctness lost, and the removal path.

## 10. Implementation and Maintainability / 实现与可维护性

Before editing code:

1. Inspect the relevant files, architecture, data flow, similar utilities, models, tests, and conventions.
2. State a short plan, changed files, and correctness-relevant assumptions.

During implementation:

- Keep changes minimal but complete; modify the right abstraction layer.
- Use clear names, small single-responsibility functions, explicit types/schemas, deterministic behaviour, named constants, and stable public APIs unless change is required.
- Keep core computation out of command-line entry points, UI, routes, notebooks, and low-level I/O.
- Do not add dead code, commented-out obsolete code, debug prints, unused imports, unused dependencies, hidden global state, or hardcoded absolute paths.
- Prefer mature dependencies when they solve a real correctness problem better than custom code; add them to the proper dependency file and document their use.

After implementation, report changed files, logic, tests/commands run, covered edge cases, and remaining limitations honestly.

## 11. Geometry Engineering Rules / 几何工程规则

Geometry correctness is more important than short code.

### Non-negotiable rules / 不可协商规则

1. Never use axis-aligned bounding-box overlap as the final implementation of polygon intersection/containment, point-in-polygon, segment intersection, collision detection, layout validity, accessibility, visibility/obstruction, offset/buffer/clipping, spatial adjacency, or placement feasibility.
2. Bounding boxes, envelopes, R-trees, and STRtrees are allowed only for broad-phase candidate filtering.
3. Every final geometric decision must use a robust geometry kernel or robust predicate implementation.
4. For Python 2D planar geometry, prefer Shapely/GEOS unless a documented, strong reason requires a different mature kernel.
5. For C++ use CGAL, GEOS, Boost.Geometry, or OpenCascade as appropriate. For JavaScript/TypeScript, use a reliable geometry/polygon-clipping library rather than hand-written bbox logic.
6. Geographic longitude/latitude coordinates must be reprojected before metric area, distance, buffer, or clearance operations; otherwise reject the request clearly.
7. Any `.bounds`, `bbox`, `xmin`, `xmax`, `ymin`, or `ymax` code must clearly identify itself as broad-phase only.

Required broad/narrow-phase structure:

```text
spatial index or bbox -> candidate filtering
robust geometry predicate/kernel -> final decision
```

Forbidden structure:

```text
bbox overlap -> final decision
```

### Geometry semantics / 几何语义

Every new geometry function must document accepted geometry types, coordinate/CRS/unit assumptions, boundary semantics, tolerance or precision model, invalid-geometry handling, support for holes and multipolygons, whether touching is collision, and whether boundary points count as inside.

Handle duplicate points, unclosed rings, orientation, self-intersections, zero/tiny area, slivers, near-collinearity, and empty geometry deliberately: validate and reject, repair through a documented kernel method, or normalise through a tested preprocessing function. Never silently continue.

### Geometry testing / 几何测试

Every new geometry function must test at least:

- rotated rectangles and diagonal intersections;
- concave polygons, polygons with holes, and multipolygons;
- boundary touching, edge overlap, collinear and near-collinear segments;
- duplicate vertices, zero/tiny-area geometry, and self-intersecting polygons;
- large coordinate magnitudes;
- cases where bounding boxes overlap but the actual geometries do not, including concavity or holes.

At least one test must fail under a bbox-only implementation.

## 12. Testing and Review / 测试与审查

Every non-trivial change needs deterministic tests for normal, boundary, invalid, degenerate, regression, and naive-implementation-failure cases. Prefer `pytest` for Python unless the repository already uses another framework.

Before completion verify:

- the requested logic is implemented without fake or broad fallback behaviour;
- core errors fail clearly;
- geometry decisions follow the robust-kernel rule;
- APIs, types, names, and module boundaries are readable;
- relevant tests and render checks have run, or the reason they could not run is stated;
- limitations are documented honestly.
