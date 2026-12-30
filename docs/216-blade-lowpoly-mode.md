# 216 · 片状器官低模模态（blade）与生产逻辑分轨

> 状态：需求（待实现）。上游依据 `docs/193-lowpoly-workflow.md`、`docs/198-lowpoly-default-variant.md`；
> 实测数据 `exports/低模花瓣拓扑验证.html`、`exports/lowpoly_petal_probe/`。
> 本文只定义"新模态怎么存在、参数怎么分、UI 怎么显隐"，不改现有高模路径。

> **⚠️ 2026-11-24 SDF 花器官档下线**：`organ_render="sdf"`（包围盒 + 片元 raymarch）已从
> 引擎 / 导出器 / 查看器 / schema 全链拆除。原因：96 步解析步进 + 6 次法线差分的片元开销
> 反超 POM 卡（10 步贴图采样）；解析棱纹锥近景读不出单根花丝，远景生态位由 pom_card
> 覆盖（`_tier_map.json` sea 槽回落 pom_card）。归档见 docs/197；本文 §14 相关 SDF 段落
> 仅作历史记录保留。

---

## 1. 动机（数字）

| 事实 | 数字 | 出处 |
|---|---|---|
| 现状低模花瓣单片 | 49 顶点 / 80 三角（`_RING=3`,`_SEG=16` 硬编码） | `engine/flower/lowpoly.py:21-23` |
| 同精度网格所需 | 12 顶点 / 12 三角 | 探针实测 |
| 现状形变能力 | 极端档扭转反向过冲 3.14 mm（参考 0.19） | 同上 |
| 12v 网格形变误差 | fold 0.91 / cup 0.15 / twist 0.06 mm（≤2%L） | 同上 |
| 整株量级 | 500 瓣：80 三角/瓣 40 000 → 12 三角/瓣 6 000（−85%） | 同上 |

结论：低模不该继续在"极坐标圆盘 + 顶点色实体"里堆点，而应拆成
**薄网格承载低频形变 + α 卡承载高频轮廓**。这一步与高模是两套生成算子，但物种形态、装配、材质分组都不变。

---

## 2. 模态定义（不新增平行键）

**决定：复用现有两个工作流键，各加一个第三态，不引入 `blade_mode` 之类的新顶层键。**

| 器官 | 键 | 取值 | 语义 |
|---|---|---|---|
| 叶 | `leaf.leaf_mode` | `mesh`（现状） | 实体叶，场驱动，顶点色，无卡 |
| | | `quad`（现状） | 4 顶点 α 方片 |
| | | **`blade`（新增）** | **nu×nv 薄网格 + α 卡；四参数形变** |
| 花 | `flower.flower_workflow` | `quad`（现状） | 花方片卡 |
| | | `lowpoly`（现状） | 实体低模 3D 花，顶点色 |
| | | **`blade`（新增）** | **nu×nv 薄网格 + α 卡；四参数形变** |

理由：preset 已有这两键、Web 面板已有绑定、`docs/193` 组合矩阵已按它们命名。再开一个 `blade_mode` 会形成第三套语义，
与"木槿漏写 `flower_lowpoly` 导致 32 倍面数差"同类的漏键风险直接翻倍。

`flower.flower_lowpoly=1` 旧别名继续解析为 `lowpoly`，**不映射到 `blade`**（旧产物行为必须可复现）。

模态是**派生量**，不落盘：UI 只读上面两个键，服务端算 `{leaf_mode, flower_mode}` 下发。

---

## 3. 两条生产链的文件级边界

| 环节 | 高模（现状，**零改动**） | 低模 blade（新增） |
|---|---|---|
| 叶几何 | `engine/leaf/lamina.py::build_leaf_lamina` | `engine/leaf/blade_mesh.py`（拟） |
| 花瓣几何 | `engine/flower/full.py::build_petal_mesh` / `build_flower.py` | 同上模块，换半宽源 |
| 卡几何 | `engine/leaf/quad.py::build_leaf_quad`（4 顶点） | 同文件扩展 `build_blade_card(nu,nv)` |
| 花卡 | `engine/leaf/quad.py::build_flower_quad` | 同上 |
| 装配 | `engine/assemble/*`、`engine/flower/assemble.py` | **完全复用，不许改** |
| 材质分组 | `tools/plant_render_quad.py` 的 kind→材质 | **完全复用**；blade 打 `kind="flower"`/`lamina` 同口径 |

分流点只有一处：器官生成入口按 `leaf_mode`/`flower_workflow` 三选一。下游（装配、UV、材质、导出）走同一条路。

**硬约束：`engine/leaf/lamina.py`、`engine/flower/full.py` 的现有函数签名与输出契约不动**，
新模块只被新增分支调用。回滚=删分支。

---

## 4. 参数体系

### 4.1 新增参数（三件套逐条落点）

定义位置：`schemas/_blade_lowpoly.schema.json`（新），被 `leaf.schema.json` 与 `flower.schema.json` 以 `$ref` 引用，
preset 分别写在 `leaf.lowpoly.*` 与 `flower.lowpoly.*`（默认值相同，各自可覆写）。

| 键 | 类型/域 | 默认 | ① 引擎落点（拟） | ② 门禁 | ③ 数据层默认值 |
|---|---|---|---|---|---|
| `topology` | `grid`\|`disk` | `grid` | `blade_mesh.py` 采样分支 | `plant_precheck` K 组 | `_param_defaults.json` |
| `nu` | int 2–32 | 3 | 同上 | `mesh_budget_check` R6/R7 | 同上 |
| `nv` | int 2–32 | 4 | 同上 | 同上 | 同上 |
| `fold_deg` | float −45…45 | 派生 | `_blade_surface` z 项 | `param3d_check` 扰动 | 同上 |
| `curl` | float 0…0.30 | 0.10 | 同上 | 同上 | 同上 |
| `cup` | float 0…0.95 | 0.06 | 同上 | 同上 | 同上 |
| `twist` | float −1…1 | 0.06 | 同上 | 同上 | 同上 |
| `derive` | bool | `true` | 派生表查询开关 | `param_exec_check` 活性 | 同上 |
| `single_sided` | bool | `true` | 背面复制分支 | R6 V/F | 同上 |

`disk` 保留只为复现旧产物；新 preset 一律 `grid`。`_RING/_SEG/_R_EXP` 改为从 `topology=disk` 的
`nu/nv` 反解，不再是我模块级常量（铁律 3：魔法数字）。

### 4.2 派生（高模 → 低模初值）

`derive=true` 时四参数由高模参数换算，系数写数据层 `_param_defaults.json → blade.lowpoly.derive.*`：

| 低模 | 来源 | 说明 |
|---|---|---|
| `fold_deg` | `margin_curl_angle_deg` 绝对值 + `z_mid` 中脊抬升 | 符号约定沿用 `docs/00 §3.4` |
| `curl` | `exp_tip` + `z_curl` 沿 v 二次项 | 尖部随长度变化 |
| `cup` | `dy_curl` 环卷 + 横向 `z_mid` | 杯深 |
| `twist` | `twist_gradient` | 扭转 |

派生是**单向只读**：低模读高模参数，高模不读低模。避免双向耦合。

### 4.3 覆写

`derive=false` 时才读手填四参数；面板上每个滑杆带锁图标，解锁即写入 `derive=false` + 该键。
**不允许**只解锁一项却整体关掉 derive（否则另外三项掉回默认值，形态断裂）——实现上按"逐项覆写表"存，
`derive` 保留为总开关，单项 override 优先。

### 4.4 blade 材质口径（`blade_surface`）

blade 薄网格并列两种口径，由低模段子键 `blade_surface` 选择（不新开顶层工作流枚举）：

| 值 | 含义 | 几何口径 | 材质段 |
|---|---|---|---|
| `color`（默认） | 薄网格 + 顶点色（现状低模冻结） | 四参数全形变，端部行允许位移 | 回落 shader `leaf` / `flower` |
| `card` | 薄网格 + 真 α 卡 | 轮廓/锯齿/脉纹/斑点归贴图，网格只表达中段曲面弯曲 | `leaf_quad` / `petal_quad` 卡段 |

card 口径形变公式：静止位 `P0=(u·H0, v·L, 0)`，形变位 `P1` 现行四参数曲面，
`P = P0 + w·a(v)·(P1−P0)`；端部权重 `a(v)=sin(πv)`（基部 v=0、顶部 v=1 两行锁死，邻边静止边距不漂移），
还原系数 `w = leaf.blade.card.restore_weight`（默认 0.6，数据层，不写代码字面量）。
card 网格用**常量半宽矩形**（与花瓣卡同口径）：半宽取包络最宽处（有卡贴图时按 `瓣长/(2·aspect)`），
端部行不再被包络压向中脉、相邻点保持规则网格边距；收窄/尖刺/裂片剪影全部由卡的 α 裁出，
包络剖面仅保留给卡↔包络校验。
card 的 Z 被端部权重 + 还原系数缩放后，解析导数不再对应最终曲面 ⇒ 顶点法线按最终位置面面积加权重算；
color 口径仍走解析法线。缓存指纹必须含 `blade_surface`，否则 color/card 互相串缓存。
本轮范围仅 8770 web 预览；GLB 导出管线后续对齐。


### 4.4 锯齿/脉纹不新增参数

叶缘锯齿、缺刻、叶脉、网眼、斑点全部由 α 卡像素承载，`docs/216` 不为它们增加任何几何参数。
它们在低模模态下从"形状"区移出，归入"卡"区（见 §5）。半宽曲线仍由 `outline_shape` 决定——
**卡必须与半宽曲线配套**，换 `outline_shape` 必须换卡（校验见 §6.3）。

---

## 5. UI：模态驱动的显隐

原则：当前模态由 `{leaf_mode, flower_mode}` 推出，**不适用组直接从 DOM 移除**（不是置灰，用户要求"自动隐藏"），
只剩一个"诊断模式"开关可以把隐藏组临时显示出来（只读，不参与生成）。

### 5.1 服务端契约

`tools/web_preview_server.py` 新增只读端点：

```
GET /api/preset/<name>/mode
→ {
    "leaf":   {"mode":"blade", "verts":12, "tris":12},
    "flower": {"mode":"lowpoly", "verts":49, "tris":80},
    "groups": {                      # 由引擎 applicable_* 派生，前端不判
      "shape_field":   {"leaf":false,"flower":false},
      "deform_params": {"leaf":true ,"flower":false},
      "topology":      {"leaf":true ,"flower":false},
      "card":          {"leaf":true ,"flower":false},
      "readouts":      {"leaf":true ,"flower":true }
    }
  }
```

`groups` 的计算源头必须是引擎的适用性声明（`applicable_params` / `applicable_leaf_params` / `applicable_stem_params` 同族），
前端只按布尔渲染。**禁止前端另写一套判据**（`docs/10 §5.2` 单一事实源）。

### 5.2 可见性矩阵

| 控件组 | `mesh`/高模花 | `quad` | `lowpoly` | **`blade`** |
|---|---|---|---|---|
| 叶缘锯齿 / 缺刻 / 叶脉起伏 / 网眼 / 斑点 | 显示 | 隐藏（在卡里） | — | **隐藏（在卡里）** |
| `z_mid` / `edge_dx` / `dx_curl` / `z_curl` / `dy_curl` / `z_bump` | 显示 | 隐藏 | — | **隐藏** |
| 形变四参数（fold/curl/cup/twist） | 隐藏 | 隐藏 | 隐藏 | **显示** |
| 拓扑档（topology/nu/nv/single_sided） | 隐藏 | 隐藏 | 隐藏 | **显示** |
| 共享形态（长度/宽长比/`outline_shape`/叶尖指数） | 显示 | 显示 | 显示 | **显示** |
| α 卡选择 + 卡提示词 + 卡↔包络校验读数 | 隐藏 | 显示 | 隐藏 | **显示** |
| 读数（顶点/三角/单片 RMS 估算） | 显示 | 显示 | 显示 | **显示** |

切换模态时，被隐藏组的取值**保留在 preset 里不动**（隐藏 ≠ 清空），切回高模原样恢复。

### 5.3 分区标题

面板顶层加一行状态条：`叶：blade 12v/12f ｜ 花：lowpoly 49v/80f ｜ 整株 34 458 v / 50 778 tri`
——让"当前走哪套生产逻辑"一眼可见，不用翻配置。

---

## 6. 验收判据

### 6.1 高模零回归（硬门）

改动前后，同一 preset + 同 seed：

```bash
python3 tools/plant_export.py <preset> --leaf-mode mesh        # 前后各一次
sha256sum exports/<preset>/*.obj                                # 必须完全一致
python3 tools/snap_geo.py --check                               # 退出码 0
```

三个冻结文件必须 `git diff` 为空：`engine/leaf/lamina.py`、`engine/flower/full.py`、`engine/assemble/*`。

### 6.2 低模判据

| 项 | 阈值 | 工具 |
|---|---|---|
| 单片三角（12v 档） | =12 | `plant_measure` |
| RMS 形变误差（常态档） | ≤1.5%L | `exports/lowpoly_petal_probe/petal_verify.py` |
| R1 重复顶点 | ≤0.1% | `mesh_budget_check` |
| R3 非流形边 | =0 | 同上 |
| R6 V/F（α 卡） | ≤2.0 | 同上 |
| R7 每叶顶点 | ≤1200 | 同上 |
| 法线 | 解析场求导，非面叉积 | 新增断言：相邻面法线夹角中位 ≤3° |

### 6.3 卡与包络配套

新增只读检查 `tools/card_envelope_match.py`：取卡的 α 包络 4 个归一化半宽，与 `outline_shape` 的
`hw(v)` 曲线比对，偏差 >8% 报警。理由：锯齿在卡上，包络一变锯齿就跑位（§4.4）。

### 6.4 UI

切到 `blade` 后：`shape_field` 组的 DOM 节点数 = 0（`document.querySelectorAll` 断言），
且 `param_exec_check` 对这批键报 `⚪ 条件·不适用`，**不是** `❌ 死参数`。

---

## 7. 实施阶段（每阶段独立可回滚）

| 阶段 | 内容 | 产出 | 回滚 |
|---|---|---|---|
| P0 | 本文 + `_blade_lowpoly.schema.json` + 默认值 + 门禁映射登记 | 参数三件套齐 | 删 schema 段 |
| P1 | `engine/leaf/blade_mesh.py`：grid 采样 + 四参数 + 解析法线；叶与花两处调用 | 12v/12f 几何 | 删模块 + 删分支 |
| P2 | 卡路径：`build_blade_card`、UV 跟半宽、`DITHERED` 材质确认、卡↔包络校验 | 可交付 blade 产物 | 删函数 |
| P3 | UI：`/api/.../mode` + 显隐矩阵 + 状态条 | 面板 | 删端点 |
| P4 | 门禁与基线：R 组、`card_envelope_match`、`snap_geo` 重录（仅几何语义真变时） | 通过清单 | 恢复基线 |

每个阶段结束跑 L1 档验证（`docs/AGENTS.md §9`），不做全量门禁。

---

## 8. 风险

| 风险 | 表现 | 拦法 |
|---|---|---|
| 卡与包络不配套 | 锯齿跑进叶肉 | §6.3 检查 |
| 法线走面叉积 | 12 顶点折面在 hightlight 上出棱 | §6.2 解析法线断言 |
| 双面复制 | 12v/12f 变 12v/24f，性价比归零 | R6 + `single_sided` 默认 true |
| 漏键 | 新增 preset 忘写 `lowpoly` 段，回落默认后形态与高模不一致 | `plant_check` 完备性闸 |
| 语义漂移 | 有人再引第三套工作流键 | 本文 §2 + 评审 |

---

## 9. 不做的事

- 不改装配、不改材质分组、不改导出链的既有分支。
- 不给低模另立一套"物种形态参数"（长度/宽长比/半宽只有一份）。
- 不把 `LOD 连续塌缩`（听雨园 `tlMorph`/`tlFlat`）搬进来：本项目输出静态 OBJ/GLB，
  只能在生成期按档位烘焙，运行时插值不在范围内。
- 不为锯齿/脉纹新增几何参数。

---

## 10. 实现记录与实测（2026-11-23）

> 本节只记**已落地的事实与数字**；需求与判据仍以 §1–§9 为准。

### 10.1 落地清单（文件级）

| 层 | 文件 | 内容 |
|---|---|---|
| 引擎 | `engine/leaf/blade.py`（新） | 四参数解析曲面、解析法线、`derive_fit` 最小二乘反解、`build_blade_leaf_mesh` / `build_blade_petal`（叶花共用） |
| 引擎 | `engine/leaf/params.py` | `LeafParams` + `lowpoly_topology/nu/nv/fold_deg/curl_ratio/cup_ratio/twist_deg/derive/single_sided` |
| 引擎 | `engine/flower/lowpoly.py` | `set_blade_params` / `set_workflow(high\|lowpoly\|blade)` / `fingerprint()`（缓存键必须区分三种模态） |
| 引擎 | `engine/flower/build_flower.py` | `pm_key` 的 `"lp"` 改为 `lowpoly.fingerprint()`（此前 lowpoly 与 blade 同为 True 会串味） |
| 数据 | `schemas/leaf.schema.json`、`flower.schema.json` | `geometry.lowpoly` 块（topology / nu / nv / 四参数 / derive / single_sided） |
| 数据 | `schemas/enums/leaf_mode.json`、`enums/lowpoly_topology.json` | 新增 `blade` 值；拓扑词表 grid12 / grid20 / disk |
| 数据 | `schemas/_param_defaults.json` | 18 个形态键 + `leaf.blade.coef.cup_edge|min_half_ratio` + `fallback.albedo_rgb|rough|trans|thickness`（代码里不再有字面默认） |
| 数据 | `_preset_top_level.json` | `flower_workflow` 四态 `mesh / quad / lowpoly / blade` |
| 服务 | `tools/web_preview_server.py` | 叶 tab 与整株的 blade 分支；**卡类不叠 3D 叶柄/托叶**（卡自带叶柄）；blade 跳过器官减面；`/api/mode` 下发模态与可见性矩阵；低模参数进 `LEAF_PARAM_META` |
| UI | `web/index.html` | `groupLeaf()` 按 `leaf_mode` 分流 → `groupLeafBlade()`：模态横幅 + 拓扑 + 四参数 + 派生开关 + 宏观外形 + α 卡；**高模组不进 DOM**（不是置灰） |
| 导出 | `tools/plant_export_quad.py`、`plant_export.py` | 接受 `blade`；MTL `leaf_quad` 保留 `map_Kd/map_d`，注释改 `DITHERED`；PLY 明确拒绝 blade |
| 门禁 | `engine/qa/mesh_budget_check.py` | R6 平面卡口径对 `blade` 同样生效（上限 2.0） |
| 门禁 | `db/gen_seed_parameter_defs.py` | 递归登记嵌套对象块的子属性（此前 `geometry.lowpoly.*` 只登记了 `lowpoly` 本身） |

### 10.2 实测数字（可复算）

- **单片**：grid12 = 12 v / 12 tri；grid20 = 20 v / 24 tri。对 161×101 参考曲面 RMS：grid12 1.25%L、grid20 0.74%L（枫叶 L=100mm）。
- **四参数有效性**（`derive=0`，阈值 0.5mm z 跨度差分，枫叶）：fold 7.5°→25° Δz **11.24mm**；curl 0.10→0.35 **+22.32mm**；cup 0.06→1.0 **+41.37mm**；twist 3.4°→20° **+4.50mm**。旧 4v 卡 fold/cup 恒 0 的结构性失效消失。
- **派生模式**（`derive=1`，默认）：枫叶拟合 fold 4.07° / curl 0.347 / cup 0.044 / twist −0.003，残差 **0.57mm**；blade vs 高模 LOD33 中面 RMS **1.83mm = 1.8%L**。派生耗时 10ms（高模 LOD33 lamina 26ms）。
- **整株**（`acer_pictum_blade`，2587 叶，seed 547）：叶段 46,566 v / **31,044 tri（12/叶）**，整株 67,414 v / 102,311 tri，株高 6,054mm；同 preset 高模叶段 415,970 v ⇒ 叶段三角降约 **13×**。
- **导出产物**：`exports/acer_pictum_blade/`（OBJ 12.0MB、GLB、叶卡 2.7MB、manifest 带 topology/n_tri/derive/四参数）。

### 10.3 门禁现状

| 门禁 | 结果 |
|---|---|
| `schemas/validate.py` | 326 通过 / 0 失败 |
| `db/verify.py` | 42/42 通过（参数 700→716：嵌套块展开登记） |
| `param_driven_check` | 47 处，**blade 模块 0 处**（其余为既有基线） |
| `plant_check acer_pictum_blade` | ①②③ 全通过 |
| `plant_precheck` | 配置可用（仅杠杆 2/4 提示） |
| `mesh_budget_check` | 通过（R6 走 α-card 上限；整株零面积 4.32%，高模同株 14.3%，为既有基线） |

### 10.4 还没做的（已知缺口，别当成已完成）

1. `param_exec_check` 尚未给 blade 模态声明 `applicable_params` ⇒ 会报「死参数」而不是「条件·不适用」；UI 已隐藏，但检查器口径未对齐。
2. `tools/card_envelope_match.py`（卡↔包络 8% 偏差检查）未建。
3. 花瓣 blade 的 `derive` 走 33×33 场 z 拟合，叶走 lamina LOD33 拟合，两者残差口径未统一。
4. `disk` 档位目前回落 grid12（旧 `_RING/_SEG/_R_EXP` 未按 nu/nv 反解）。


---

## 11. 修复记录：默认自转角 / 调参空转（2026-11-23）

用户报「花瓣默认带一个自转角，任何数值调试都去不掉；另有多项数值调试无效」。逐项定位到
**4 个独立根因**（都不是调参技巧问题）：

| # | 根因 | 现象 | 修法 |
|---|---|---|---|
| 1 | `flower_cache` 键写 `"lp": int(ENABLED)` | 高模/低模/片状三态共用同一条缓存：先出一次片状，之后换 fold/twist/拓扑仍返回上一份网格（实测 twist 0/20、grid12/grid20 逐顶点 Δ=0.000） | `engine/flower/full.py` 与 `tools/web_preview_server.py::_petal_cached` 的键改为 `lowpoly.fingerprint()`（含四参数 + 拓扑） |
| 2 | `solve_cache` 键不含低模形变 | 同上，命中的是 placements | `build_flower.py::solve_key` 增 `"lowpoly": fingerprint()` |
| 3 | `apply_margin_roll` 在 3 列网格上退化成整片刚转 | grid12 只有 左缘/中脉/右缘 三列，「边缘带」不存在，左缘 +d、右缘 −d ⇒ 整片绕长轴转一个角（≈5–7°）；叠加 preset `self_rotation_deg=20°` 就是用户看到的「去不掉的自转角」 | 片状工作流（`lowpoly.is_blade()`）直接跳过 margin roll：瓣缘卷曲属高频 ⇒ 归 α 卡；`presets/tulip_blade.json` 的 `self_rotation_deg` 归 0 |
| 4 | 花瓣层参数不下发 + 0 值被当尺寸 | 花瓣 tab 的 query 里没有 `lowpoly_*`；且 `lparams.lowpoly_nu/nv` 默认 `0` 被解析成 0×0 网格 ⇒ `/api/petal` 返回 0 顶点；`m.thickness` 标量在 `for x in scalar` 处抛 `numpy.float32 is not iterable` | 花瓣 tab 下发 `lowpoly_*` + 拓扑；`nu/nv=0` 视为「未给」（服务端与 `resolve_blade` 两处）；`thick` 打包改 `np.atleast_1d` |

### 11.1 修后实测（`flower_workflow=blade`，`tulip_blade`，全花 270v/328tri）

| 变更 | 顶点 | 三角 | Δmax |
|---|---|---|---|
| 基线（`self_rotation_deg=0`） | 270 | 328 | — |
| `self_rotation_deg=0`（与基线同值） | 270 | 328 | **0.00 mm**（证明默认 20° 已清） |
| `self_rotation_deg=30` | 270 | 328 | 4.05 mm |
| `lowpoly_fold_deg=30`（派生关） | 270 | 328 | 2.97 mm |
| `lowpoly_twist_deg=25`（派生关） | 270 | 328 | 4.80 mm |
| `lowpoly_cup_ratio=0.6`（派生关） | 270 | 328 | 5.20 mm |
| `lowpoly_curl_ratio=0.4`（派生关） | 270 | 328 | 12.00 mm |
| `lowpoly_topology=grid20` | **318** | **400** | 拓扑真切换 |

叶片回归：`/api/leaf?preset=acer_pictum_blade&leaf_mode=blade` 仍是 12v/12tri，未受影响。

### 11.2 UI 变化

- 花瓣 tab 在片状模态下**整块换面板**：`花朵/花瓣模态` 卡（下拉切 高模/圆盘/片状）→ `片状低模形变（花瓣·四参数）`（fold/curl/cup/twist + 拓扑档 + 派生开关）→ 颜色 → 减面；
  「花瓣形态」37 项高模高频参数**不进 DOM**（不是置灰隐藏），切回高模/圆盘后原样恢复。
- 高模/圆盘模态下不出现片状卡，两套逻辑互不干扰；装配层（枚数/轮数/排列/张开角）两态共用。
- `buildPanel()` 先 `fetchLeafMode()` 再分派，避免面板按旧模态建出来（此前花瓣 tab 会闪一下高模面板）。

## 12 花器官减面与花瓣端部口径（2026-11-24）

白玉兰实测暴露：花瓣降到 24 顶点以后，单花 2,742 三角里花瓣只占 108（3.9%），
**雄蕊 108 枚 × 20 三角 = 2,160 才是最大面源**。于是补两处：

### 12.1 `blade_stamens`（每枚 6 三角）

`engine/flower/lowpoly.py` 新增，`set_workflow("blade")` 时替换 `organs/full.build_stamens`：

| 部件 | 旧 low_stamens | blade_stamens |
|---|---|---|
| 花丝 | 5 点条带 → 4 段 × 2 = 8 三角 | 2 点条带 → 1 段 × 2 = 2 三角 |
| 花药 | 六棱柱 6 段 × 2 面 = 12 三角 | 正交双片 2 × 2 = 4 三角 |
| 每枚合计 | 20 三角 | 6 三角 |

枚数/角度/长度/颜色仍读同一批参数（植物学语义不变，只降分辨率）。切回 `lowpoly` / `high`
时分别还原成 `low_stamens` / 原生成器。

**实测（`magnolia_denudata_blade`，seed 20261115）**：

| 项 | 改造前 | 改造后 |
|---|---|---|
| 单花 | 2,364 v / 2,742 tri | 1,716 v / 1,230 tri（−55%） |
| 整株 | 157,072 v / 233,894 tri | 165,726 v / 124,366 tri（**tri −46.8%**） |
| 郁金香整花 | 328 tri | 72 tri |

顶点反升是雄蕊改成独立双片后小件增多、跨部件不再共享顶点所致；三角数是交付口径。

### 12.2 `leaf.blade.coef.petal_tip_half_ratio`（0.22）

`clamp_half` 原来只按叶口径把包络端部夹到 3% 最大半宽 ⇒ 花瓣尖端被压成针尖三角，
玉兰/郁金香看起来像"雪花刺"。参数进数据层 `leaf.blade.coef.petal_tip_half_ratio = 0.22`，
`build_blade_petal` 传 `tip_ratio`，叶仍用 3%（叶尖要尖）。

### 12.3 仍未落地：花瓣 α 卡

花瓣轮廓目前仍是**几何包络**，α 卡只给了 UV，没有材质接线。原因在装配口径：
`build_full_flower` 把花瓣与花器官 `merge` 成单网格（`kind="flower"`），导出器按
**部件级** usemtl 分组，因此贴图花需要先把花瓣拆成独立部件（或给合并网格加
`petal_quad` 面掩码 + 全局 UV），并同步 `flower_cache` / `plant_cache` 键与渲染器
材质分支。该步会动装配层，按"装配逻辑不变"的约束需单独决策后再做。

## 13 花瓣 α 卡接线（2026-11-24，雪球模式）

§12.3 说的"装配层会动"最终用**不拆装配**的方式落地：花瓣卡信息随合并花朵网格上传，
导出器按"花瓣面 / 花器官面"拆材质组。

### 13.1 数据流（关键：不改装配顺序）

| 步骤 | 代码 | 做什么 |
|---|---|---|
| ① 卡片几何 | `engine/leaf/blade.py::build_blade_petal` | `par["petal_quad_tex"]` 存在时，半宽改为常量 `瓣长/(2·aspect)`，UV 0..1 正好铺满卡；四参数仍作用于矩形网格 |
| ② 卡信息上传 | 同上 → `PetalMesh.petal_quad = {tex,size_mm,aspect}` | |
| ③ 花朵聚合 | `engine/flower/build_flower.py` | `FlowerMesh.petal_quad` 随花朵网格传递 |
| ④ 转器官网格 | `engine/flower/full.py::_from_petal_mesh` | 带上 `petal_quad` + `uvs`（原来 OrganMesh 构造会丢 UV） |
| ⑤ 合并 | `engine/flower/organs.py::merge` | 记录 `petal_quad["face_mask"]`：只有花瓣面为真 |
| ⑥ 导出 | `tools/plant_export_quad.py` | 面掩码有效就直接切 `usemtl petal_quad`；装配后经过克隆/减面导致面数变化时，退化为"uv≠0 即花瓣"判定 |
| ⑦ 材质 | 同上 MTL | `newmtl petal_quad` + `map_Kd/map_d`，注释 DITHERED；卡拷进导出目录 `<name>_petal.png` |
| ⑧ 渲染 | `tools/plant_render_quad.py` | 材质名含 `quad` 即走 α 卡分支（DITHERED，不写 CLIP/BLEND） |

缓存：`lowpoly.fingerprint()` 加入 `petal_quad_tex`，换卡/换宽必重建花瓣与花朵。
`resolve_blade` 只认四参数键 ⇒ 卡路径由 `_blade_petal_patch` 单独透传。

### 13.2 卡片资产与口径

单片花瓣卡 = 单张 RGBA PNG（人类可读 meta 同目录）：

- `assets/leaf_tex/<种>_petal_rgba.png`：透明底，已按 alpha bbox 裁到最小，**不留空白边**
- `<种>_petal_rgba.meta.json`：`aspect_h_over_w`、UV 约定（v=0 瓣基、v=1 瓣尖）
- preset：`flower.petal_quad_tex` + `flower.petal_quad_model`（来源登记，追溯用）

白玉兰实测卡：`magnolia_denudata_petal_rgba.png`，582×1213 px，aspect 2.084
（等于瓣长/瓣宽），seedream_5.5 透明底生成。

### 13.3 视觉与成本（`magnolia_denudata_blade`）

| 版本 | 花瓣表现 | 整株 tri |
|---|---|---|
| 无卡（几何包络） | 尖刺状折面，"雪花"感 | 124,350 |
| 有卡（本节） | 宽瓣、软边、真实瓣形与脉纹 | 124,350（不变） |

三角数不变：卡只换"轮廓来源"，不增加几何；成本差异只在多一张贴图（1 MB 级）。

## 14 花朵实例化与「生长点侧车 JSON」（2026-11-24）

### 14.1 为什么必须写侧车

GLB 用 `EXT_mesh_gpu_instancing` 存 N 个 TRS，但**外部引擎不一定支持该扩展**（Blender 导出器根本不写、
部分引擎导入后只出一朵）。花朵/叶片的**生长点**（位置、朝向、缩放）必须是可读数据，不能只藏在扩展里。

导出器 `tools/plant_glb_export.py` 因此对每个实例化节点同时写一份：

```
<out>/<name>_instances.json
```

结构（`units=m`，矩阵**行主序**、列向量约定 `p' = M @ [x,y,z,1]`）：

```json
{
  "version": 1, "asset": "magnolia_denudata_blade", "units": "m",
  "organ_render": "pom_card", "tris": 91086,
  "nodes": {
    "flower": { "mesh": "flower", "count": 133, "residual_mm": 0.0,
                "instances": [ {"p":[..],"q":[x,y,z,w],"s":[..],"matrix":[16 个数]} ] },
    "leaf":   { "mesh": "leaf", "count": 2587, "base_verts": 12, ...
                "instances": [ ... ] }
  }
}
```

viewer `web/glb_preview/index.html` 先取侧车；有则**按数据重摆**（`applyInstanceData`），
否则退回 GLB 自带扩展。加载后 stats 显示「flower 实例 133 个（侧车 JSON，残差 0 mm）」。

### 14.2 叶片实例化（同形才可实例）

`plant_glb_export` 用并查集切连通分量（`_components`），**所有分量顶点数一致**才走实例化：

| 资产 | 叶片数 | 每片顶点 | Kabsch 残差 | 结果 |
|---|---|---|---|---|
| acer_pictum_blade | 2,587 | 12 | 0.0000 mm | 只存 1 片 + 2,587 矩阵 |

异形叶（叶裂不同、顶点数不同）自动退回整片合并写，不强行实例化。

### 14.3 实测（magnolia_denudata_blade，133 朵）

| 档 | GLB 体积 | 整株 tri（viewer 计实例） | 单花 tri |
|---|---|---|---|
| mesh | 3.68 MB | 204,136 | 1,230 |
| pom_card | 3.61 MB | 91,086 | 380 |
| sdf | 3.81 MB | 91,884 | 386 |

侧车：`magnolia_blade_<tier>/magnolia_denudata_blade_instances.json`，flower×133，残差 0.0000 mm。
校验方法：用 JSON 矩阵把基线网格中心变换到世界，与真实花心逐朵比较，最大误差 **3.1e-08 m**。

### 14.4 浮空的四个真因（都是实测踩出来的）

| # | 症状 | 真因 | 修法 |
|---|---|---|---|
| 1 | 整丛花飞到 13 m 高 | Kabsch 在 mm 解，GLB 顶点按 m 写 | 平移 `/1000`（`_to_m`） |
| 2 | 部分花翻转到 14 m 外（中位 3.68 m） | `_decompose` 写死 `x` 为主轴的四元数分支，180° 附近整朵翻掉；且旋转按**行**归一 | 通用四分支（取最大对角项所在轴）；`A / [sx,sy,sz][None,:]` 按列归一 |
| 3 | 侧车矩阵全挤在原点 | `_inst_trs` 又除了一次 1000（双重换算） | 侧车只接受米制矩阵，换算只在 `_to_m` 一处 |
| 4 | 叶片乱飞（大片叶在天上） | viewer 用 `Matrix4.set` 时把行主序矩阵**转置**传入 | 按行主序顺序传参 |

第 4 条只影响 viewer；GLB 扩展本身的矩阵一直是对的 —— 所以「几何没错、画面错」时先查加载端。

### 14.5 验收口径

- 侧车必须与 GLB 同目录同名（`<name>_instances.json`），缺失 = 产物不完整；
- `residual_mm` 应 ≤ 0.01；花朵/叶片中心与真实生长点的最大误差 ≤ 1e-6 m；
- 整株包围盒与不开实例化时一致（mag：4.78 × 6.52 × 5.20 m）。
