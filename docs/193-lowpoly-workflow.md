# 193 · 低模流程作业指导

- 日期：2026-11-11
- 读者：在本仓库作业的 AI agent（含 DSH）
- 上游权威：`docs/148-mesh-standard.md`（网格标准）· `docs/147-smart-decimate.md`（智能减面）· `docs/159-quad-leaf-workflow.md`（方片叶）
- 本文只回答一件事：**preset 怎么走成低模，验收看哪几个数**

---

## 0. 一句话结论

低模不是「减枝减面」，是把三个杠杆**按顺序**拧：

```
截面边数 → 轴向环数 → 法线补偿 → 细圆柱换条带 → 最后才减面
```

减枝只会让冠变空（叶量暴跌、树冠稀），减面不减拓扑只会漏面加厚。这两件是最常见的错解。

**新物种默认走低模**（2026-11-12 起，细则 `docs/198`）：调研卡取植物学全量真值，低模是 L5 表现层；
precheck 前按形态档位派生低模变体。杠杆值不写死一套，按 A 木本 / B 草本 / C 无枝草本 / D 秆 分档（`docs/198 §3`）。

## 0.1 先判断，再动手

```bash
python3 tools/lowpoly_plan.py <preset> [--decimate 0.25] [--json]
```

一条命令打印四段：走哪条线（mesh / quad）· 五个杠杆各自的值 · 哪几个是 0（= 没开）· 下一条命令敲什么（含调研卡判断）。
**看不清状态就别动手** —— 这是全篇存在的理由。本文与 `AGENTS.md` §13 同口径。

---

## 1. 先选出口：两条路，互不影响

| 出口 | 叶片形态 | 命令 | 产物 | UV / 贴图 |
|---|---|---|---|---|
| **mesh** | 实体网格叶 | `plant_export.py <preset>` | `.ply`（顶点色，米制） | 无 |
| **quad** | α-cutout 方片 | `plant_export_quad.py <preset>` | `.obj` + `.mtl` + `_leaf.png` + `.quad.json` | 有 |
| 全流程 | mesh | `plant_produce.py <preset>` | 四闸 + PLY + 渲染 | 无 |

**关键事实**：`plant_produce.py` 内部只调 `plant_export.py`，**不会走 quad**。要方片叶必须显式调 `plant_export_quad.py`。两条路并行存在，互不覆盖。

### 1.0 叶 × 花 组合矩阵（2026-11-12 实测）

叶片与花朵工作流**各自独立判断**，导出器用两个覆盖参数组合出全部变体：

| 组合 | 叶片 | 花朵 | 导出覆盖参数 | 顶点 / 三角 | 样例目录 |
|---|---|---|---|---|---|
| A | QUAD 卡 | 低模 3D（顶点色） | `--leaf-mode quad --flower-workflow lowpoly`（preset 默认） | 34 458 / 50 778 | `exports/prunus_mume_seedling1y_lowflower/` |
| B | QUAD 卡 | QUAD 花卡 | `--leaf-mode quad --flower-workflow quad` | 1 752 / 2 248 | `exports/prunus_mume_seedling1y_quad_cards/` |
| C | 实体 mesh（顶点色） | QUAD 花卡 | `--leaf-mode mesh --flower-workflow quad` | 11 283 / 18 961 | `exports/prunus_mume_seedling1y_meshleaf/` |
| D | 实体 mesh | 低模 3D | PLY 线 `plant_export.py`（无 OBJ/GLB） | — | PLY 资产 |

样例口径：梅花 1 年苗 `prunus_mume_seedling1y`，seed 20261110，`--leaf-lod 12`，株高 ≈ 915–923 mm；A/B/C 均走 `plant_export_quad.py`，D 走 `plant_export.py`。

```bash
python3 tools/plant_export_quad.py <preset> --out <out_dir> --leaf-lod 12 \
    --leaf-mode quad|mesh --flower-workflow quad|lowpoly
#   --leaf-mode         缺省 quad；mesh=实体网格叶（顶点色，无贴图）
#   --flower-workflow   缺省读 preset；覆盖花朵 quad 卡 / 实体低模花
```

**OBJ/MTL 材质分组**（导出器按部件属性 / `kind` 判定，顺序不可乱）：

| 材质组 | 部件 | 颜色来源 | 贴图 |
|---|---|---|---|
| `leaf_quad` | 方片叶（`.leaf_quad`） | 叶 RGBA 贴图 | map_Kd + map_d |
| `flower_quad` | 花方片卡（`.flower_quad`） | 花 RGBA 贴图 | map_Kd + map_d |
| `flower` | 实体低模花（`kind=="flower"`） | OBJ 顶点色 `v x y z r g b` | 无 |
| `leaf` | 实体叶（`kind=="lamina"`） | OBJ 顶点色，同 flower 口径 | 无 |
| `stem` | 枝干 / 短枝 / 花梗条带 | 树皮材质（数据层 bark.*） | 可选 bark albedo |

**交付格式（默认 GLB）**：

- 渲染器 `plant_render_quad.py` 装配后**默认**在 OBJ 同目录写 `<name>.glb`（原生 `COLOR_0` 顶点色 + UV + 内嵌贴图）；`--no-glb` 关闭，`--save-blend` 另存装配场景。
- OBJ/MTL 仍落盘作几何互换；**Blender 5.2 OBJ 导入器不读 `v x y z r g b` 顶点色扩展**，颜色以 GLB / blend 为准。
- 顶点色口径：实体部件 albedo（线性 RGB）按 PLY 同编码线性→sRGB 写进 OBJ 顶点行；渲染器解析 OBJ 文本挂 POINT 域 Color Attribute `flower_col`，材质接 `ShaderNodeVertexColor`，无属性回落 MTL Kd。
- GLB 着色口径：合规引擎 `baseColorFactor × COLOR_0`；Blender 重开 GLB 视口可能被白顶点色覆盖显灰（导入器 vcol 直连 Base Color、不乘因子），是查看器现象，不是交付错误。

**树皮材质**（数据层 `schemas/_param_defaults.json` `blender.bark.*`，禁止写死脚本）：
`base_color=[0.153,0.081,0.067]`、`metallic=0.1`、`roughness=0.9`；MTL 落 Kd/Ks/Ns，GLB 落 baseColorFactor/metallicFactor/roughnessFactor。

quad 路径需要这几项预设：

```
leaf.leaf_mode   = "quad"                         # 切到方片
leaf.quad_planes = 1                              # 单平面（十字面写 2）
leaf.quad_cross  = false                          # 不拼十字
leaf.quad_tex    = "assets/leaf_tex/<种>_leaf.png"  # RGBA 贴图
```

`plant_export_quad.py --leaf-lod 12` 控制叶片网格细分（默认 24）。

**花朵 QUAD 与实体低模是两条互斥流程；叶片 QUAD 独立判断，不与花朵工作流绑定。**

① 花卡流程（远景/整株花量很大）：

```
flower_workflow   = "quad"                          # 花朵 α 卡
flower_quad_tex   = "assets/leaf_tex/<种>_flower_rgba.png"
flower_quad_size_mm = 60                            # 花方片边长（mm）
```

② 实体低模花流程（圆盘瓣/萼、六边花药、条带花丝、减面花托，需要近看立体结构）：

```
flower_workflow   = "lowpoly"                       # preset 顶层键，与 quad 二选一
```

整株装配统一按以下规则解析：

| 配置 | 整株实际花朵工作流 |
|---|---|
| `flower_workflow="lowpoly"` | 实体低模花，不建花卡 |
| `flower_workflow="quad"` 且未显式开 `flower_lowpoly=1` | QUAD 花卡 |
| 旧 `flower_workflow="mesh"` 或未写 | **实体低模花**（禁止高模花进入整株装配） |
| 任意 quad 配置 + 显式 `flower_lowpoly=1` | 实体低模花优先，quad 花配置不生效 |

`flower_lowpoly=1` 是网页勾选框与旧配置的快捷别名；新 preset 只写 `flower_workflow="lowpoly"`，避免两个来源互相冲突。单花页面仍可用开关对比标准实体花与低模花；上述“禁止高模”只约束整株装配。低模补丁只替换 `engine/flower/build_flower.py` 的花朵专用花瓣入口，不得替换叶片也调用的 `engine/morph/build.py` 通用入口；整株缓存指纹必须包含最终工作流。

只写 QUAD 的贴图/尺寸、漏 `flower_workflow="quad"` ⇒ 不进入花卡流程，而按整株默认使用实体低模花。

**α 卡来源（黑底 → RGBA）**：quad 贴图的最前面是一张物种叶/花黑底图，可由 AI 生图产出，也可用外部照片。

```
① PY tools/plant_card_prompt.py <preset>            # 调研卡+preset → 叶/花黑底生图提示词 + 待存路径
② 按提示词生图，存 assets/leaf_tex/<slug>_leaf_black.png / _flower_black.png
③ PY tools/plant_card_prompt.py <preset> --bake    # 链 plant_leaf_quad 出 RGBA + meta
```

口径：黑底 #000000、前景满幅、2048²；单片叶/单花序特写，去花梗茎枝；提示词事实只取调研卡与 preset，**几何不从图反推**。脚本与口径详见 docs/195 §3.4。
实测（木槿 7478 叶 + 多花）：漏写时 **1,281,993 三角 / 1.75 GB**；补上后 **39,913 三角 / 6.4 MB**，
**32 倍面数差、273 倍体积差**。这是「枝干满布一样的东西、浪费性能」最常见的一处漏键。

### 1.1 三条自动化链怎么选（选错会以为低模没接上）

| 场景 | 用 | 覆盖能力 |
|---|---|---|
| 有新物种调研卡 | `plant_chain.py <preset> --deliver --decimate 0.25` | 最全：按 `leaf.leaf_mode` 自动分流 mesh/quad、两条线都透传减面、末尾带 mesh_budget |
| 已有 preset 要低模化、无调研卡 | `plant_produce.py`（mesh）<br>`plant_export_quad.py --leaf-lod 12`（quad） | 只出对应线路，减面需自己带 `--decimate` |
| 只是快速看形态 | `plant_build.py` | **只出 mesh，不支持 quad / 减面**，不能当交付 |

`plant_chain.py` 缺调研卡时会在第一步返回 `needs_llm`（退出码 4）——这不是报错，是「这条路这次不适用」，换第二行。

---

## 2. 五个杠杆（按顺序，禁止跳步）

> **档位先于取值**：动手拧杠杆前先按 `docs/198 §3` 判 A/B/C/D 档。C 档（无枝草本/鳞茎/莲座）
> 杠杆 1/2/4 无作用对象，写 0 关闭；D 档（禾本科秆）不用条带、节环保留。下表 rec 值是 A/B 档口径。

### 杠杆 1 · 截面边数 `stem.twig_sides`

- 典型值 **5**（低模）；`0` = 关闭该参数（旧 preset 行为不变）
- 引擎已去掉 `order ≥ 2` 限制 ⇒ 主干与所有枝级都能吃这个值
- 越低越省，但轮廓越像棱柱：**近景主干别低于 8**

### 杠杆 2 · 轴向环数 `stem.axial_spacing_mm`

- 典型值 **200**（毫米，按目标环间距给）
- 不要全株统一环数：按「每根枝长 ÷ 目标间距」各自算（短枝 4 环、长枝加密）
- **下限 6 圈是硬夹取**：`stem.py:1124` `n_seg = clip(round(节长/间距), 6, 200)`；
  子枝在 `stem.py:1600-1607` 用 `clip(round(长度/间距), 4, 64)`。
  间距 >「节长/6」时 round 得到 <6，被夹回 6 ⇒ **杠杆 2 空转，写了等于没写**。
  - 判据：`axial_spacing_mm ≤ 节长/6`，节长 = `ref_length_mm × axis_length ÷ internode_count`
  - 空转时 `plant_precheck` 把杠杆 2 标成 `ON·空转`；此时降环只能靠 `internode_count`（改形态，慎用）
    或杠杆 4 条带（细枝走 2 顶点/环）
  - 实测：cornus_florida 节长 51.7mm、间距 100mm ⇒ round(0.52)=1 ⇒ 夹回 6 ⇒ 58 节 348 圈，
    杠杆 2 全程无效

### 杠杆 3 · 法线补偿（靠"保留"，不靠"重算"）

**结论：不需要写新代码，但需要保证两处不把理想法线覆盖掉。**

- 理想法线由 `_sweep` **解析写出**：`engine/stem/stem.py:771-773`
  `nrm = U·cosθ + V·sinθ`（径向），与截面边数无关 ⇒ 5 边截面也能有 36 边截面的法线
- **三处历史覆盖点**，必须保持"保留"语义：

| 位置 | 阶段 | 正确做法 | 错误做法（会作废杠杆 3） |
|---|---|---|---|
| `stem.py::_surface_displace` | 表面位移后 | 位移只沿**原法向**推顶点，方向不变 | 用面叉积面积加权重算 |
| `mesh/clean.py::weld_and_clean` | 焊点合并后 | 法线随焊点**组内均值合并**，缺失才兜底重算 | 无条件面叉积重算 |
| `mesh/decimate.py::decimate_arrays` | QEM 折叠 b→a | 输入法线随顶点压缩保留；折叠处**方向相反则取保留顶点 a**，同向才平均 | 折叠时把两法线线性平均（径向相反者相加抵消，归一化后变杂乱方向） |

- 一旦退回面叉积：低截面下法线沿环向是**多边形折线** ⇒ 枝干显棱角，杠杆 1 白做
- **实测（2026-11-12）**：前两处原本是面积加权重算；第三处折叠时法线被线性平均 ⇒
  **杠杆 3 从未真正生效**，文档此前写的"导出器负责、不需要改代码"是未经验证的断言。已修为"保留"语义。
- decimate 后探针（6 边圆管枝）：法线 vs 理想径向 中位 0.0° / 90 分位 0.01° / 最大 0.02°。
- **边界**：法线只能补偿光照，轮廓仍是多边形。所以杠杆 1 不能压到 3–4 边还指望圆

### 杠杆 4 · 细圆柱器官换条带

- 花柄 / 花梗这类「细长但数量巨大」的器官：每环只取 `±U·r` 两个顶点，相邻环 2 个三角
- 实测：单根从 144 面降到 18 面；556 根省约 7 万面
- 保留弯柄曲线；无 `leaf` / `flower_quad` 属性会自动归 stem 材质，**不用改导出脚本**
- 实现入口：`build_pedicel_ribbon`（2 顶点/环）
- 枝干条带：`stem.ribbon_diameter_mm`（直径 ≤ 该值 ⇒ 条带）+ `stem.ribbon_axial_spacing_mm`（条带单独环距）
- **法线补偿（杠杆 3，无参数）**：条带左右缘写圆管径向法线（左缘 −U / 右缘 +U），着色插值出体积感；
  OBJ 里 `vn` 应等于 `v`（蓝莓 26,903 / 26,903），不等就是补偿没写
- **末梢末环啮合（默认开）**：`stem.assembly.tapered_tip` 默认 `true`，末段沿弧长渐缩，
  末环不追加顶点/极点，宽度啮合到随机残留系数 `k ∈ [0.2, 0.5]`（docs/30 §2.2b）；
  显式 `false` ⇒ 平截面（旧行为）。系数：`stem.coef.ribbon_tip_taper_frac=0.3`、
  `stem.coef.tip_merge_min_ratio=0.2` / `tip_merge_max_ratio=0.5`。

### 杠杆 5 · QEM 智能减面（最后做）

- `--decimate 0.25`（或 HTTP `?decimate=`、web 滑杆）
- 拓扑安全版：边界边锁定 + 边界顶点不合并 + link condition + 翻面/退化拒绝
- 顺序错了会出事：**先减面再改截面**，或减面后二次减面（payload 会被重复减），特征就被削掉了

---

### 2.11 自适应密度（哨兵 `-1`，没手调过的物种生成期默认走它，2026-11-24）

> 背景：杠杆 1/2/4 的默认值是写死的比例——截面按「弦高 ≤1% 直径」⇒ 23 边，轴向按「每段转角 ≤3°」或每枝固定 32 环。
> 这两个判据都不看枝在画面上有多宽：细枝和主干一个标准，笔直长枝顶到 64 环全是浪费。
> 实测白玉兰：旧默认茎 216,646 顶点 / 417,291 三角，手调低模（5 / 40 / 8）19,926 / 35,176 —— 默认值高了 11 倍。

**取值域**

| 键 | `-1` 自动 | `0` | `>0` | 数据层默认 |
|---|---|---|---|---|
| `twig_sides` | 主干固定五边形；分枝按半径反算且 ≤ 主干边数 | 旧行为（弦高 1%） | 全株统一边数 | `-1` |
| `axial_spacing_mm` | 每根枝按曲率反算环位 | 旧行为（每枝 32 环） | 环数 = 枝长 ÷ 间距 | `-1` |
| `trunk_axial_spacing_mm` | 主干按曲率反算环位 | **沿用 `axial_spacing_mm`** | 主干环数 = 干长 ÷ 间距 | `0`（保持「沿用」语义，作者显式写了枝环距时不被接管） |
| `ribbon_diameter_mm` | 阈值 = `ribbon_px ÷ 画布比例` | 关闭条带 | 细于该直径的枝走条带 | `-1` |

显式值优先级最高；`lowpoly_variant.py` A/B 档写的是显式值（5 / 200 / 8），不受默认值变化影响。

**怎么算**（唯一判据：几何误差投到整株取景画面上不超过容差像素；系数全部在数据层 `stem.auto.*`）

```
画布比例   s = stem.auto.ref_px ÷ 整株取景高度mm；H = max(axis_length, 1.0) × ref_length_mm（茎短于参考株高时按整株参考长度取景）；ref_px = 1080
截面边数   主干：n = stem.auto.sides（默认 5，固定五边形）。主干粗、整株取景下轮廓占比小，
           法线由杠杆 3 写理想圆管法线兜着色，周向分段不承担平滑任务。
           分枝：弦高 r·(1−cos π/n) 投到画面 ≤ sag_px，按枝基部半径反算 n，
           夹到 [min_sides, 主干边数]——分枝只能比主干少、不能更多；
           最细的枝由条带（2 顶点）接管，不走圆管。
轴向环位   贪心：从当前环沿密折线往后逐点扩展，只要
             ① 区间内每个密点到弦的距离 ≤ axis_px ÷ s
             ② 区间总转角 ≤ max_turn_deg        ③ 区间弧长 ≤ max_seg_frac × 枝长
           就继续；第一次超差时在上一处落环 ⇒ 弯处密、直处疏，**不均匀**，容差是硬保证
           环数夹到 [min_rings, max_rings]；环直接落在密折线顶点上，不插值
条带阈值   D* = stem.auto.ribbon_px ÷ s
```

| 系数 | 默认 | 说明 |
|---|---|---|
| `stem.auto.ref_px` | 1080 | **唯一的质量旋钮**：整株取景 1080（低模口径）、近景 2048 |
| `stem.auto.axis_px` | 0.5 | 轴线弦偏差容差 |
| `stem.auto.sides` | 5 | 主干固定截面边数（五边形；法线补偿兜着色） |
| `stem.auto.sag_px` | 0.5 | 分枝截面弦高投到画面的容差（按半径反算边数） |
| `stem.auto.ribbon_px` | 2.0 | 投影宽 ≤ 2 px 的枝只是一条线，圆管截面不可辨 |
| `stem.auto.min_sides` / `min_rings` / `max_rings` | 4 / 6 / 256 | 夹取（256 留给长缠绕藤；超此上限才等间隔抽稀，容差不再保证） |
| `stem.auto.max_turn_deg` / `max_seg_frac` | 15 / 0.25 | 单环转角上限、单段弧长上限 |

**两条走错过的路**（别再试）：

- 按圆弧矢高 `R·(1−cos θ/2)` 给每个环区间算转角预算：枝的弯曲集中在基部呈 **V 形**，同样转角下顶点离弦的距离是圆弧的 2 倍，实测弦偏差 0.94 px > 容差。现改为直接量「密点到弦的距离」。
- `ribbon_px` 取 1.5：白玉兰阈值 Ø7.6 mm 恰好落在枝径下限（Ø8 mm）之下，原来走条带的 341 根枝全部翻成圆管。条带/圆管是二值开关，阈值差 0.4 mm 成本翻倍。

**怎么测**（`python3 tools/stem_density_probe.py <preset>`，数值探针，不看图）

同一 preset 三种口径并排：preset 原值 / 旧默认（全 0）/ 自动（全 −1），输出整株与茎的顶点、三角、花数，以及自动档的实测投影误差。
判定：`轴线弦偏差 ≤ axis_px`、花数与花柄数不变；截面边数仅报告（主干固定 5，分枝反算），不做弦高判据；超差退出码 1。

白玉兰实测（主轴 5.5 m，s = 0.196 px/mm，条带阈值 Ø10.2 mm）：

| 口径 | 茎顶点 | 茎三角 | 主干 | 分枝边数中位/最大 | 圆管环数中位 |
|---|---|---|---|---|---|
| 旧默认 | 216,646 | 417,291 | 23 边 | 23 / 23 | 32 |
| 手调 5/40/8 | 22,804 | 40,546 | 5 边 | 5 / 5 | 25 |
| 自动 | 16,325 | 26,708 | 5 边 × 19 环 | 5 / 5 | 10 |

自动相对手调：茎三角 −34%；相对旧默认：茎三角 −93.6%。主干固定五边形（法线补偿兜着色），分枝反算后夹到 ≤5 边，最细退条带。

**引擎落点与边界**

- `engine/stem/stem.py::_auto_trunk_sides`（主干固定五边形）/ `_auto_sides`（分枝反算，上界=主干边数）/ `_adaptive_arc`；读哨兵处：`build_stem`（主干）、`_build_branch_system_once`（枝）、`build_child_branch`（花柄 / 细长分枝）、`_build_branch_system_envelope`。自动档分枝边数不再被主干边数夹住（旧 `min(n_theta, …)` 只保留给显式 `twig_sides`），但反算结果上界仍是主干边数。
- 主干有节点时节点弧长位并入环位，着生站仍落在节上；短枝（spur）走 `stem.coef.spur_rings`，不参与自动。
- 着生站按弧长插值，不依赖环均匀 ⇒ 环不均匀不会把叶/花挤成一簇。
- 服务端 `_apply_stem` 把负值归一成 `-1`；`STEM_PARAM_META` 四键下限为 `-1`。
- 换挡 = 改 `stem.auto.ref_px`，不是回到手调四个数。

## 3. 标准命令序列

`PY` = `/opt/homebrew/bin/python3`（引擎需 numpy）；涉及 schema / db 校验时用 `tools/plant-venv/bin/python`。

```bash
# ⓪-1 低模变体派生（默认低模；工具落地前按 docs/198 §3 档位手工写变体）
PY tools/lowpoly_variant.py <preset> --apply

# ⓪ 静态预检（**不启动引擎**，0.4 秒）—— 写完 preset 的第一条命令
PY tools/plant_precheck.py <preset>
#   查：线路三键是否成套 / 关键键是否引擎真读 / 合法性（未知键·类型·枚举）/ 五杠杆 / 节环
#   不过 ⇒ 连闸都不用跑。这类错现在 0.4 秒可见，不再等导出后炸 820 MB

# ① 闸（形态自检会卡死，必须 --no-shape）
PY tools/plant_check_all.py <preset> --no-shape

# ①.5 真实装配规模（**装配口径**，不落盘、秒级）—— 与 ② 的模板口径是两件事
PY tools/plant_measure.py <preset> --leaf-lod 12
#   J1 每个叶方片必须是 2 三角（远超 ⇒ 叶没走方片）
#   J2 quad 线必须存在 flower_quad 部件（没有 ⇒ 漏写 flower_workflow，花静默走实体网格）
#   J3 装配三角 / OBJ 体积超预算 ⇒ 拒绝落盘
#   不过就不要出资产。实测：漏 flower_workflow 时它报 280 朵 × 75,938 = 21,329,272 三角 / 820 MB

# ② 面数体检（7 条硬指标，见 §4）—— **模板口径**，只判单器官网格质量，不代表整株规模
PY engine/qa/mesh_budget_check.py <preset>

# ③ 出资产（二选一；组合矩阵见 §1.0）
PY tools/plant_export.py       <preset>                  # mesh 叶 → PLY（顶点色，无 UV）
PY tools/plant_export_quad.py  <preset> --leaf-lod 12 \
    --leaf-mode quad|mesh --flower-workflow quad|lowpoly --out <dir>
#   quad 线产物：OBJ + MTL + 贴图（花/叶按工作流）+ manifest；渲染器默认再出 GLB

# ④ 减面（可选，放最后）
PY tools/plant_export.py <preset> --decimate 0.25

# ⑤ 出图（quad 线渲染器装配后默认同目录写 GLB；--no-glb 关闭）
./tools/plant_view.sh --render --cinematic --framing full --device metal exports/<preset>.ply
```

---


### 3.0 闸门递进：三个时间尺度，越靠前越便宜（2026-11-12）

| 序 | 工具 | 耗时 | 判什么 | 不过意味着 |
|---|---|---|---|---|
| ⓪ | `plant_precheck.py` | **0.4 s** | 配置写对没有（线路配对/生效性/合法性/五杠杆/节环） | 配置白写，连生成都不用开始 |
| ① | `plant_check_all.py --no-shape` | 十几秒 | 四闸（完备性/合法性/冲突/形态） | preset 不合格 |
| ①.5 | `plant_measure.py` | 秒级 | 闭式估算规模（不生成模型、不落盘） | 资产会大到不可用 |
| ② | `mesh_budget_check.py` | 秒级 | 单器官网格质量（模板口径） | 网格建得不对 |
| ③ | 导出 | 几分钟 | 落盘 | — |

**⓪ 与 ① 已内置进 `tools/plant_chain.py::produce()`**（2026-11-12）——走 `plant_chain --deliver` 时自动执行，
不通过即 `return False` 并在 `rep["steps"]` 里记下是哪一级拦的（`step: "precheck"` / `"measure"`）。
实测故障 preset 全程 **1.2 秒**停在 precheck，没有进入导出。排查单点问题可用 `--skip-measure` 跳过 ①。

原则：**能在 ⓪ 拦住的，不要拖到 ③**。低模的反复返工几乎都发生在"配置写了但没生效"这一层，而它本来 0.4 秒就能查出来。

### 3.1 两套规模口径，不能混用（2026-11-12 实测）

| 口径 | 工具 | 量什么 | 典型数字 | 用途 |
|---|---|---|---|---|
| **模板** | `mesh_budget_check.py` | 单个器官模板的网格质量（V/F 比、最小角、重复面） | 叶 24,312 / 茎 15,773 / 整株 30,747 | 判"网格建得对不对" |
| **装配** | `plant_measure.py` | 实例化后的实数（每片叶、每朵花各算一遍） | 叶片 16,641 × 2 = 33,282；花 280 × 2 = 560；合计 67,192 | 判"资产大不大" |

两者可以**同时成立**：门禁报 30,747 通过 ✅，实际导出 128 万三角 1.75 GB。这不是任何一方算错，是量错了对象。
⇒ **规模结论一律以装配口径为准**；模板口径只用来判网格质量。

---

## 4. 验收：7 条硬指标（`mesh_budget_check.py`）

| 编号 | 判据 | 阈值 | 超了说明什么 |
|---|---|---|---|
| R1 | 重复顶点比例 | ≤ 0.1% | 输出前没焊点，接缝处藏空洞 |
| R2 | 零面积面比例 | ≤ 0.01% | 有退化面，减面或采样出了问题 |
| R3 | 非流形边 | **= 0** | 漏面 / 加厚度的直接来源 |
| R4 | 三角形质量 | 最小角 5% 分位 ≥ 5°；最短/最长边中位 ≥ 0.2 | 有针状三角形 |
| R5 | 尺度 | 中位边长 ≤ 2% 包围盒对角线 | 无谓细分，该降密 |
| R6 | V/F | ≤ 0.6（α-card 工作流 ≤ 2.0） | 接缝重复顶点顶高了；>2.0 才是真浪费 |
| R7 | 整株每叶顶点 | ≤ 1200（LOD 24×32 ⇒ 768） | 单叶太密 |

退出码 `0` = 全过；`1` = 有违规。**违规时只改它点名的那一项**。

---

## 5. 症状 → 根因对照

| 看到什么 | 先查哪里 |
|---|---|
| 枝干显多边形棱角 | 杠杆 3：导出器有没有写 `vn` 理想法线 |
| 枝干每节一圈同形凸起 | 不是低模问题：查 `stem.node_ring_count`（该物种应设 0）。**不要**改 `stem.coef.node_ring_depth`，那是全局算法系数 |
| 枝干表面满布不规则锯齿 | 是不是拿 `--decimate` 当主手段了 —— QEM 保不住环状拓扑，回到杠杆 1/2 |
| 局部漏面、看起来变厚 | R3 非流形边；是不是减面后二次减面 |
| 树冠变空、叶量暴跌 | 是不是靠减枝降面了 —— 回到杠杆 1/2 |
| 细枝细到看不见 | 不是「细」，是最细直径没有下限；先设 `stem.min_branch_diameter_ratio`（比例口径，docs/30 §2.2b），仍太细再改条带 |
| 面数还是降不下来 | 先查花柄/花梗是不是还在用实体圆管（杠杆 4） |
| 叶缘波浪被削平 | 减面优先级用纯 QEM，别用「曲率×密度」加权 |

---

## 6. 现成范例（照着抄，别从零写）

| preset | 用途 | 关键值 |
|---|---|---|
| `presets/ginkgo_ancient_low.json` | 古树低模 | `twig_sides 5` · `axial_spacing_mm 200` · `branch_order 3` |
| `presets/acer_pictum_quad_low.json` | 方片叶低模 | quad 路径 |
| `presets/ginkgo_young_low.json` | 幼树低模 | 同上口径 |
| `presets/malus_halliana_low.json` | 海棠低模 | 同上口径 |
| `presets/prunus_mume_seedling1y.json` | 梅花 1 年苗，叶×花三组合样例 | 产物目录与数字见 §1.0 矩阵 A/B/C |

出问题回退到提交 `50a226c`。

---

## 7. 不许做的事

1. **不许靠减枝降面** —— 用户明确「叶量不计成本」，冠空了就是错的
2. **不许把 `twig_sides` 压到 1–2** —— 会变成卡片，不是低模
3. **不许在减面之后再改截面/环数** —— 顺序固定，反了要重来
4. **不许手写 preset 结构** —— 走 `tools/plant_recipe.py --family <科>`，物种差量用 `--set`
5. **不许跳过 R3 非流形 = 0** —— 这是「漏面加厚度」的唯一硬判据

---

## 8. 与用户口径的对应

| 用户原话 | 落到哪个参数 / 判据 |
|---|---|
| 「细长枝控制在 3000 个左右」 | `stem.branch_order` + `leader_ratio`，别靠加层级堆数量 |
| 「细长枝应该有个最小值，现在太细了」 | 查 `stem.min_branch_diameter_ratio`（默认 0.003，被显式写 0 才关）；仍低于阈值再改条带（杠杆 4） |
| 「叶子是互生的，不该是一簇」 | `leaf.count` + `leaf.phyllotaxy_angle_deg`（按 trait 配置给，不要手填） |
| 「叶量不计成本」 | 降面只动几何分段，不动叶数 |
| 「低模」 | 本文全部杠杆；出口选 mesh 还是 quad 由是否需要贴图决定 |

### 2.9 Web 端快捷组「茎枝生成密度（sweep 段数）」（2026-11-14）

振东：「我要的是**生成时** sweep 的段数，不是生成后再减面」——所以杠杆 1/2 必须有独立入口，
不能埋进 44 个 `assembly` 参数里。

- 位置：`web/index.html`，`茎` tab 面板顶部；`整株` tab 面板顶部也放一份（`groupStemDensity()`）。
- 四个控件：`stem.twig_sides`（截面边数，周向段数）、`stem.axial_spacing_mm`（轴向环距 = 纵向段数）、
  `stem.trunk_axial_spacing_mm`（主干专属环距）、`stem.ribbon_diameter_mm`（细枝转条带阈值）。
- 这些是**扫掠生成期**的段数：改完网格直接少段，装配整株复用同一份（不是生成后的 QEM 再砍一刀）。
- 实测（portulaca_oleracea_low，`/api/stem` 与 `/api/plant`）：

| 调整 | 茎 tris | 整株 tris |
|---|---|---|
| 基线（twig_sides 5 / axial 0） | 8,180 | 139,497 |
| `twig_sides=3` | 4,908 | 136,225 |
| `twig_sides=8` | 13,088 | — |
| `axial_spacing_mm=200` | 1,910 | 131,624 |

- 空转提醒：`axial_spacing_mm` 大于「节长/6」会被 `clip(...,6,200)` 夹回 6 环/节，
  实测 200 与 40 都得 1,910 面（正是夹回同一档）；此时降环只能改 `internode_count` 或走条带。

### 2.10 低模叶：圆盘拓扑 + 默认网格降 80%（2026-11-14）

振东三连：「叶子默认面数太高，降低 80% 作默认」「低模叶要和花瓣一样的低模（圆形的）」「低模叶进不了整株，会自动回退高模」。

1. **默认网格降 80%**：`engine/leaf/lamina.py` 的 `_GRID_NU/_GRID_NV` 由 `96×128` 改 `42×56`。
   单片叶 24,128 → **4,512 三角（−81.3%）**。特写要更高精度仍可 `build_leaf_lamina(p, nu=, nv=)` 覆盖。
2. **圆盘低模叶**：新增 `engine/leaf/lowpoly.py::build_leaf_lowpoly(p)`，与花瓣低模
   （`engine/flower/lowpoly.py::build_disk_petal`）同一套拓扑：1 中心 + 3 环 × 16 边 = **80 面 / 49 顶点**。
   轮廓按本叶每行的实际宽度/中心收放（叶缘卷曲也算进去），宽度/颜色/厚度通道从 24×32 参考网格最近邻取样。
3. **进整株不再回退**：开关 `?leaf_lowpoly=1`（web 勾选框「低模叶（圆盘 · 80F）」）由 `_leaf_lowpoly_on(qs)`
   统一判定，`generate_leaf` 与 `generate_plant` **两条分支都真的调用** `build_leaf_lowpoly`；
   前者之前只改 tab、整株分支没有该判断，所以整株永远走网格叶 = 「自动回退高模」。
   `web/index.html` 的 `chainQS()` 把 `leaf_lowpoly` 与 `flower_lowpoly` 一起下发，四个 tab 共用。

实测（portulaca_oleracea_low）：

| 入口 | tris | verts |
|---|---|---|
| 叶片 tab（新默认网格） | 4,512 | 2,316 |
| 叶片 tab + `leaf_lowpoly=1` | 84 | 55 |
| 整株（默认） | 139,497 | 77,157 |
| 整株 + `leaf_lowpoly=1` | 63,184 | 36,806 |

注：整株的叶片分辨率另由 `leaf_lod`（缺省 24）控制，所以整株默认值不受 `_GRID_NU` 影响。

## 骨架整形键不属于低模杠杆（2026-11-21）

`stem.assembly` 的骨架整形族（`limb_len_ratio / scaffold_band / apex_damp_scale / apex_clearance_scale / tilt_taper / length_taper / length_peak_u / limb_droop_deg`）与 `stem.geometry.crown_profile`
只改**冠形轮廓**（主枝长度/角度/顶端优势/下垂），不改面数，**不能拿来降模**：

- 它们全部默认中性（0 / -1 / false），低模变体派生（`tools/lowpoly_variant.py`）只覆写 L5 五杠杆 + 节环，不动这组键；
- 想降面仍按五杠杆顺序：`twig_sides` → `axial_spacing_mm` → 法线补偿 → 条带 → `--decimate`；
- 骨架整形改了冠形 ⇒ `snap_geo` 会报 stem/leaf 基线漂移，属预期，与本文件 §2 的减面口径无关（判据见 docs/30 骨架整形族一节）。
