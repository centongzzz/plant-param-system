# 器官参数模板 · 茎 / 枝（Stem / Branch）v1.0

> **文档编号**：`plant-param-system/docs/30-stlower-branch.md` → **实际路径**：`plant-param-system/docs/30-stem-branch.md`
> **定位**：TF2 交付物之一。茎 / 枝是整株的骨架，其横截面形状、棱数、节间比例是**科 / 属级辨识**的主要载体。
> **契约源**：`docs/00-meta-conventions.md` v1.0 + `docs/01-organ-taxonomy.md` v1.0。
> **落地对象**：`schemas/stem.schema.json`（`organ_code: stem` / `branch`）、`schemas/enums/{stem_cross_section,stem_habit,stem_orientation,stem_surface,branching_pattern,plant_habit,trichome_type,surface_quality,attachment_type}.json`。
> **状态**：v1.0 · 模板态（**不含任何真实物种参数值**）。
> **本文件只写 6 个文件中的一个**，不修改 `schemas/` `templates/` `db/` `docs/00-*` `docs/01-*` `README`。

---

## 目录

- §0 定位 · 覆盖范围 · 不覆盖什么 · 与既有 petal 体系的关系
- §1 器官定义与建模级别
- §2 模块划分（A–H 范式在本器官的落地）
- §3 参数表（核心）
- §4 程序化生成流程
- §5 2D 贴图 ↔ 3D 网格的降级关系
- §6 缺省值与回退链
- §7 数据采集清单
- §8 术语映射
- §9 与既有内容的对接

---

## 0. 定位 · 覆盖范围 · 不覆盖什么 · 与既有 petal 体系的关系

### 0.1 定位

本文档定义茎系统的参数表。茎系统的 `organ_code` 有 **9 个**，但它们**共用同一套参数结构**（`schemas/stem.schema.json` 一个文件承载）：

| code | 中文 | 定位 |
|---|---|---|
| `stem` | 茎 | 主轴 / 秆 |
| `branch` | 枝 | 分枝 |
| `culm` | 秆（禾本科） | `stem` 的细分（`01` §2.1 分类树） |
| `thorn` | 刺 | 茎的特化结构 |
| `tendril` | 卷须 | 茎 / 叶的特化攀援结构 |
| `bulb` | 鳞茎 | 地下储藏器官 |
| `corm` | 球茎 | 地下储藏器官 |
| `tuber` | 块茎 | 地下储藏器官 |

**本文档只覆盖 `stem` / `branch` 两条主线的参数表**（§3.1–§3.4）。`thorn` / `tendril` / `bulb` / `corm` / `tuber` 的参数表在 §3.6–§3.8 以**专有字段表**形式给出（它们的公共部分复用 `stem` 的模块）。

### 0.2 覆盖范围

| 覆盖 | 不覆盖（黑名单，来自 `01-organ-taxonomy.md` §3.2） |
|---|---|
| 茎的**横截面形状**（5 值）与棱数 | 茎的**次生木质部纹理**（只做外形 + 表皮） |
| **棱数**、棱深、翅 | 树皮的**深层裂解**（只做表皮纹理） |
| **节间长度 / 直径比**、锥度 | 花序轴（属 `inflorescence`，见 `docs/60-whole-plant.md`） |
| **分枝模式**（5 值）、分枝角、分枝级数 | 生长模拟 / 形态建成（L-system） |
| **节痕**（节环 / 托叶痕 / 叶痕） | 叶腋芽的显微结构 |
| **芽**（芽鳞数 / 芽形 / 芽序） | — |
| **卷须**（卷曲方向 / 分叉 / 长度） | 卷须的**搜索行为**（只做静态形态） |
| **刺**（位置 / 形态 / 基部木质化） | 刺的**分叉变体**（属实例扰动） |
| **茎表面**（光滑 / 棱 / 毛 / 木栓化） | — |
| **年轮**（横切面） | — |

### 0.3 与既有 petal 体系的关系

茎**没有**瓣片类的薄片结构，因此：

| 模块 | 与 petal 的关系 |
|---|---|
| `geometry` | **同构但语义完全不同**。petal 的 `geometry` 描述一片薄叶的外轮廓；茎的 `geometry` 描述一条**实体的三维柱体**（轴长 + 直径 + 锥度 + 截面）。因此茎**不适用** `outline_shape` / `apex` / `base` / `symmetry` 的薄片语义，改用 `cross_section` / `habit` / `axis_length` / `diameter_base` / `diameter_tip` 等。 |
| `margin` | **不适用**（茎没有边缘） |
| `venation` | **不适用** |
| `pattern` | **不适用**（茎表面纹理走 `surface`，不走 `pattern`） |
| `surface` | **同构**（`surface_quality` / `trichome_*` / `micro_noise_*` / `striation_direction`），另加茎专属的 `stem_surface` / `bark_texture` / `pubescence_*` / `has_lenticels` / `gland_dot_count` / `spine_*` |
| `color` | **同构**（全部字段一致） |
| `deformation` | **可选用**：`cup_shape` 在茎上语义弱；主要用 `longitudinal_curve` / `transverse_curl` / `thickness` |
| `material` | **同构**（全部字段一致） |
| `attachment` / `assembly` | **同构**（通用装配接口） |

> **关键设计结论**：茎的 `geometry` **不是**瓣片类的 `geometry`。生成器**不复用**薄片轮廓生成器，而用**轴向扫掠（sweep）生成器**（§4.1）。但 `surface` / `color` / `material` 三模块**完全复用**瓣片类的生成器代码。

---

## 1. 器官定义与建模级别

### 1.1 器官 code 与建模级别

引用 `01-organ-taxonomy.md` §2.2 code 全表。

| # | code | 中文 | 建模级别 | 可剥离 | 2D 贴图 | 3D 网格 | 难度 | 黑名单（不做啥） |
|---|---|---|---|---|---|---|---|---|
| 3 | `stem` | 茎 | 3D | ✔ | ✖ | ✔ | 中 | 不做 2D 贴图；不做次生木质部纹理 |
| 4 | `branch` | 枝 | 3D | ✔ | ✖ | ✔ | 中 | 不做 2D 贴图；不做树皮深层裂解 |
| 5 | `thorn` | 刺 | 3D | ✔ | ✔ | ✔ | 易 | 不做刺的分叉变体 |
| 6 | `tendril` | 卷须 | 3D | ✔ | ✖ | ✔ | 难 | 不做 2D 贴图（强三维螺旋）；不做搜索行为 |
| 7 | `bulb` | 鳞茎 | 3D | ✖ | △ | ✔ | 中 | 不做 2D 贴图（纵剖）；不做单片鳞叶独立贴图 |
| 8 | `corm` | 球茎 | 3D | ✖ | ✖ | ✔ | 中 | 不做 2D 贴图；不做内部组织学 |
| 9 | `tuber` | 块茎 | 3D | ✖ | ✔ | ✔ | 中 | 不做 2D 贴图（多芽多眼，轮廓不自足）；只做外轮廓 |
| 2 | `rhizome` | 根茎 | 3D | ✖ | ✖ | ✔ | 难 | 不做 2D 贴图；不做地下茎年轮 / 芽痕细节（→ 见 `docs/40-root.md`） |

### 1.2 模块适用性（`01-organ-taxonomy.md` §3.4）

| code | 必填 | 可选 | 不适用 |
|---|---|---|---|
| `stem` / `branch` | geometry, color, surface | deformation, material, attachment | margin, venation, pattern |
| `thorn` / `tendril` | geometry, color, surface, deformation | material | margin, venation, pattern |
| `bulb` / `corm` / `tuber` | geometry, color, surface, deformation | material | margin, venation, pattern |

> **硬约束**：茎的档案**不得**出现 `margin` / `venation` / `pattern` 模块（V-28）。

### 1.3 坐标系与原点（`00-meta-conventions.md` §2.1–§2.2）

```
        +Z  (normal / 正面法线)
         ▲
         │
         └──────────▶ +X  (lateral / 横向)
        ╱
      +Y  (longitudinal / 长轴方向：基部 → 先端)
```

| 器官 | 原点 | 长轴 `+Y` |
|---|---|---|
| 茎 / 枝（`stem` / `branch`） | **该节位（node）基部** | 生长方向 |
| 刺（`thorn`） | 与母体连接的基部 | 刺的生长方向 |
| 卷须（`tendril`） | 与母体连接的基部 | 卷须的生长方向 |
| 鳞茎 / 球茎 / 块茎 | 茎基部 | 生长方向 |

**归一化基准 `ref_length`**（`00` §2.3）：茎 / 枝节段的 `ref_length` = **该节段轴向长度**。

### 1.4 朝向与正背面（`00` §9.3）

| 器官 | `orientation` | `face` |
|---|---|---|
| 茎 / 枝节段 | `apex_up`（**节下端朝下、节上端朝上**） | `n_a` |
| 刺 | `apex_up` | `both` |
| 卷须 | `apex_up` | `n_a` |
| 鳞茎 / 球茎 / 块茎 | `apex_up` | `n_a` |

> `face: n_a` 是茎 / 根的**强制要求**（V-27）：茎没有正背面概念。

---

## 2. 模块划分（A–H 范式在本器官的落地）

### 2.1 茎的模块构成

| 模块 | 名称 | 回答的问题 | 主要产物层 | 与 petal 的差异 |
|---|---|---|---|---|
| A `geometry` | 整体几何（**三维柱体**） | 这条茎多长多粗、什么截面、几棱、怎么弯 | 网格几何 | **完全不同**：轴扫掠参数，不是薄片轮廓 |
| — `margin` | 边缘形态 | — | — | **不适用** |
| — `venation` | 脉纹结构 | — | — | **不适用** |
| D `surface` | 表面微观质感 | 表皮什么样、光滑还是木栓化、有没有毛 / 刺 / 皮孔 | Normal / Roughness | **+ 8 个茎专属字段** |
| E `color` | 色彩与色素 | 基底什么色、怎么渐变、色素族 | Albedo 基底 | 零改动 |
| — `pattern` | 斑纹与图案 | — | — | **不适用** |
| G `deformation` | 三维形变 | 茎怎么弯、怎么卷、多厚 | 3D 曲面 | `cup_shape` 语义弱；用 `longitudinal_curve` / `transverse_curl` |
| H `material` | 材质与光照响应 | 反光、蜡质、木质化程度 | Shader 参数 | 零改动 |
| `attachment` | 着生与连接 | 怎么长在母体上 | 装配排布 | 承通用 |
| `assembly` | 装配参数 | 在植株上的位置与散布 | 装配 | 承通用 |

### 2.2 茎的九个结构维度 → 模块落点

| 维度 | 落点 | 字段 |
|---|---|---|
| **横截面形状** | `geometry.cross_section` | 5 值：`terete` / `trigonous` / `quadrangular` / `angular` / `grooved` |
| **棱数** | `geometry.rib_count` + `rib_depth_ratio` | — |
| **节间长度 / 直径比** | `geometry.internode_length` + `diameter_base` / `diameter_tip` / `taper_ratio` | — |
| **分枝模式** | `geometry.branching_pattern` + `branch_angle_deg` + `branch_order` | 5 值 |
| **节痕** | `geometry.has_nodes` + `geometry.node_ring_count` + `geometry.node_trace` | 见 §2.2a |
| **芽** | `geometry.bud_count` / `bud_scale_count` / `bud_shape` / `bud_arrangement` | — |
| **卷须** | `geometry.tendril_count` / `tendril_length` / `tendril_coil_direction` / `tendril_branch_count` | — |
| **刺** | `geometry.has_thorns` + `surface.spine_count` / `spine_length` + `geometry.spine_lignified` / `spine_position` | — |
| **茎表面** | `surface.stem_surface` + `bark_texture` + `pubescence_*` + `has_lenticels` | 9 值 + 自由串 |
| **年轮** | `geometry.ring_count` + `ring_width_ratio` | — |

#
### 顶生花主干末梢（open_tip，2026-11-13 修订）

`flower_mode ∈ {terminal, both}` 时装配层把 `assembly.open_tip` 置 True，主干/顶生花枝末梢
走的是花托颈分支，**不是** `tapered_tip`。该分支旧口径 `flower_receptacle_length_ratio=0.5`
（锥长 = 0.5×半径，半角 ≈63–71°）在整株尺度下就是平头，这就是"圆管没变尖"的根因。

现行口径与普通圆管同一套：锥长 `max(r × open_tip_length_ratio, tip_cap_length_min_mm)`，
主体线性收到 `tip_cap_nose_radius_ratio`，末段余弦收 0，环数 `tip_cone_rings`。
实测枇杷（`eriobotrya_japonica_quad_low`，主干半径 ≈24 mm）：旧 8 mm 内半径回到 23.5 mm；
新半径 2.3 → 3.5(8mm) → 5.7(20mm) → 16.5(30mm) → 29.6(50mm)，主干顶点 +42.7 mm，半角 ≈30°。

> 枝末顶芽 `_terminal_bud` 同步改：旧 `cos(π/2·u)`、长度 `2.2×r`（卵形钝头）→
> 长锥 + 12% 圆鼻，长度 `bud_length_ratio=4.2×r`。

## 2.2b 末梢末环啮合（2026-11-17 修订）
**条带与圆管末梢（默认行为）**

`stem.assembly.tapered_tip` 默认 **true**（数据层 `schemas/_param_defaults.json`）。
现行口径：**不新增锥环、不封极点**，只把末环已有顶点向环心按随机系数 `k` 收缩；
末环保留一圈开口小截面，相位/边数与管身一致，无焊接依赖。
- 不写该键 ⇒ 末环啮合（新资产默认形态）；
- 显式 `false` ⇒ 保留平截面（旧行为，仅用于需要平头的场合）。

```
啮合系数 k ∈ [stem.coef.tip_merge_min_ratio(0.2), stem.coef.tip_merge_max_ratio(0.5)]
         由子种子 "stem.tip.merge_scale" 派生，同 seed 可复现、换 seed 换分布
圆管     末环顶点 v = ctr + (v − ctr)·k，径向半径同步乘 k，不追加顶点/极点
条带     末段按弧长渐缩到 k；末环两点保留在原弧长处，不追加尖点
渐缩段   stem.coef.ribbon_tip_taper_frac = 0.3（条带渐缩段占枝长比例）
```

几何后果：末环残留半径 = 基环半径的 1/5 ~ 1/2（随机），不再是针尖或 12% 圆鼻；
末端开口截面属合法末端，G16 接缝检查已把末环开口边从缺陷边界中剔除。

**仍走旧锥尖的两条路径（未改）**

- `open_tip`（顶生花花托颈）：同一管内收锥环到极点，极点藏进花托，参数
  `open_tip_length_ratio` / `tip_cap_length_ratio` / `tip_cone_rings` / 圆鼻口径保留；
- `terminal_bud`（骨架枝顶芽）：独立卵形锥到极点，`_terminal_bud` 口径保留。

**顶芽（`terminal_bud`）顶点色口径**：独立卵形锥在装配时必须复用所属枝的茎色参数
走同一套 `base→apex` 渐变（`_vertex_channels`），芽基环继承枝尖轴向参数、芽顶到 `u=1`；
不另配纯色、不做跨部件颜色平均。早期版本顶芽网格未走上色通道，albedo 留零值，
渲染成与枝身脱节的异色锥段（接缝环硬切），已修。


子枝直径按 `parent_r × branch_diameter_ratio` 逐级衰减，3 级以上会掉到 1 mm 以下 ⇒ 枝干消失、叶卡看着悬空。所以必须有**下限**，且下限要跟整株尺度走，不能写死一个 mm。

**公式**（引擎 `stem.py` 子枝半径剖面处）：

```
d_min = max( min_branch_diameter_mm ,  min( min_branch_diameter_ratio × ref_length_mm , stem.coef.twig_min_diameter_cap_mm ) )
radii = max(radii, d_min / 2)
```

| 键 | 位置 | 含义 |
|---|---|---|
| `min_branch_diameter_ratio` | `stem.assembly` | 直径下限 / 株高；**默认 0.003（不写也生效）**；显式 0=关闭（旧行为） |
| `min_branch_diameter_mm` | `stem.assembly` | 绝对下限（mm）；0=关闭；与比例同时给取大 |
| `stem.coef.twig_min_diameter_cap_mm` | 数据层默认 8.0 | 比例下限的封顶，防止乔木尺度算出 30 mm 的"细枝" |

**取值口径**：默认 **0.003**（≈ 株高 / 333）——1.1 m 灌木 ⇒ 3.3 mm；3.1 m 无花果 ⇒ 9.3 mm，被 8 mm cap 截住。
物种级覆盖：蓝莓写 0.004（4.4 mm，渲染可读性）；需要更细的风格才显式调低，写到 `preset` 里。
**新物种不需要手写这个键**：数据层默认已非零，漏写不会出现"末级枝 1 mm 消失"。
判据：`stem_check` G25（任何枝最细处 ≥ 下限）。

### 2.2a 节痕口径：`node_ring_count = 0` 就是「不要节环」

`node_ring_count` 是**物种级开关**，不是精度参数：

| 值 | 几何 | 适用 |
|---|---|---|
| `0` | 每个叶痕**不加**半径凸起，管面连续光滑 | 杜鹃、多数灌木与乔木主干（真实节环不可见） |
| `1`（默认） | 每个叶痕加 1 圈凸起（高斯包络，中心偏移由 `stem.coef.node_ring_offset_frac` 控制） | 竹、甘蔗、蓼科等**节环显著**的茎 |
| `≥2` | 每节点叠加多圈 | 特殊纹理需求 |

**凸起幅度**由算法系数 `stem.coef.node_ring_depth`（默认 0.12 = 半径的 12%）给出，
**宽度**由 `stem.coef.node_ring_width_frac`（0.10 = 节间长度的 10%）。
⚠ 这两个是**算法系数**（在 `_param_defaults.json`），不属于按物种调的档案参数 ——
要改「有没有节环」请动 preset 的 `node_ring_count`，**不要**把 `node_ring_depth` 改成 0
（那会让所有物种同时失去节环，竹子/甘蔗就成光管了）。

`node_trace` 决定凸起形态：`collar`（节环）/ `ridge`（脊）/ `scar`（叶痕）/ `annular`（环带）。

**低模影响**：节环本身不增加三角（只是半径位移），但它会让低面数管在每节出现一圈同形隆起，
目视像"腊肠"。低模交付时先看这一项（`AGENTS.md` §13.2b）。

### 2.3 装配层级

```
节段 (stem segment)
      ↓  attachment: whorl / alternate / opposite
枝 (branch)
      ↓  attachment: hierarchy / phyllotaxis
植株 (whole_plant)      ← 见 docs/60-whole-plant.md
```

---

## 3. 参数表（核心）

> **表格式**（承既有 petal §3.1）：`| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |`
>
> **四问**（`00` §1.2 P1）：① 怎么测 ② 取值域 ③ 怎么算 ④ 怎么用。
> **2D 贴图层取值**：`Mask` / `Albedo-基底` / `Albedo-渐变` / `Albedo-图案` / `Normal` / `Roughness` / `SSS` / `不落贴图`。

---

### 3.1 模块 A · `geometry`（整体几何 · 三维柱体）

**字段来源**：`schemas/stem.schema.json#properties/geometry`（32 字段）

#### 3.1.1 轴向与直径（6 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `length_width_ratio` | 节段长 / 最大径之比 | 数值 `0.05`–`20.0`；`T_RATIO` | **派生量**，由 `axis_length` 与 `diameter_base` 重算（`00` §3.2） | 不落贴图 | 决定柱体长径比 | 无 default；档案值只作交叉校验（V-25） |
| `axis_length` | 该节段的轴向长度 | 数值 `0.0`–`1000.0`；归一化，相对 `ref_length` | 轴扫掠的纵向跨度（`ref_length` 本身 = 此值） | 不落贴图 | 网格长度 | — |
| `diameter_base` | 基部直径 | 数值 `0.0`–`1.0`；归一化，相对 `ref_length` | 扫掠起始截面半径（`r = diameter_base / 2`） | 不落贴图 | 网格 | — |
| `diameter_tip` | 先端直径 | 数值 `0.0`–`1.0`；归一化，相对 `ref_length` | 扫掠终止截面半径 | 不落贴图 | 网格 | — |
| `taper_ratio` | 先端径 / 基部径 | 数值 `> 0`，`≤ 1.0`；`T_RATIO` | **派生量** = `diameter_tip / diameter_base`；生成器总是重算 | 不落贴图 | 网格 | `< 1` = 渐细；`= 1` = 等粗 |
| `curvature` | 轴的弯曲程度 | 数值 `0.0`–`1.0` | 沿轴的三次贝塞尔曲线的最大挠度 ÷ 轴长 | 不落贴图 | 轴线几何 | `0` = 笔直 |

#### 3.1.2 横截面与棱（5 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `cross_section` | 横截面形状 | 枚举 5 值：`terete` 圆柱形 / `trigonous` 三棱形 / `quadrangular` 四棱形 / `angular` 多棱形 / `grooved` 有槽 | 选择截面轮廓生成器：`terete` = 圆；`trigonous` = 正三角（圆角）；`quadrangular` = 方（圆角）；`angular` = `rib_count` 棱（圆角）；`grooved` = 圆周带纵向凹槽（数量 = `rib_count`） | 不落贴图 | 扫掠截面 | **承 `01` §8.11**。这是**茎的最强一级辨识特征** |
| `rib_count` | 棱数 / 纵脊数 | 整数 `0`–`30` | `angular` 时 = 棱数；`grooved` 时 = 槽数；`terete` 时 = `0` | 不落贴图 | 截面轮廓 | `0` 合法（圆柱形） |
| `rib_depth_ratio` | 棱的深度（相对局部半径） | 数值 `0.0`–`0.5` | 棱顶相对圆弧外接圆的凸出量 ÷ 局部半径 | 不落贴图 | 截面轮廓 | `0` = 无棱（退化为 `terete`） |
| `wing_width` | 翅宽（棱的翼状延伸宽度） | 数值 `0.0`–`1.0` | 棱顶延伸成薄翅的宽度 ÷ 局部半径 | 不落贴图 | 截面轮廓 | `0` = 无翅（仅棱） |
| `is_pith_solid` | 髓心是否充实 | 布尔 | 截面的中心实心 / 中空（**只影响横切端面的着色，不做组织学**） | 不落贴图 | 端面 | — |

#### 3.1.3 节间与节点（4 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `internode_length` | 节间长（两节之间的茎段长） | 数值 `0.0`–`100.0`；归一化，相对 `ref_length` | 相邻节点间的轴向距离 | 不落贴图 | 网格分段 | **节间长 / 直径比 = `internode_length / diameter_base`**，是禾本科与部分双子叶的关键鉴别点 |
| `internode_count` | 该段上的节间数 | 整数 `0`–`10000` | 分段数量（用于程序化生成多节） | 不落贴图 | 网格分段 | `0` 合法 |
| `has_nodes` | 是否有明显节 | 布尔 | 节环 / 托叶痕 / 叶痕的生成开关 | 不落贴图 | 网格 | — |
| `node_ring_count` | 节环数（同一节上重叠的环数） | 整数 `0`–`10` | 一节上可有多圈环痕（如禾本科的"双节环"） | 不落贴图 | 网格 | — |

> **节痕的表达**：节痕（叶痕 + 托叶痕 + 环纹）在当前 schema 中**由 `has_nodes` + `node_ring_count` 表达其存在与层数**，但**叶痕 / 托叶痕的具体形状没有独立字段** → **已入 schema v1.0**（§9.4 A-1）。

#### 3.1.4 分枝（4 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `branching_pattern` | 分枝方式 | 枚举 5 值：`monopodial` 单轴分枝 / `sympodial` 合轴分枝 / `dichotomous` 二叉分枝 / `whorled` 轮生分枝 / `fastigiate` 塔形 | 选择分枝拓扑生成器：`monopodial` = 主轴持续延伸，侧枝侧出；`sympodial` = 主轴由侧枝接替，各段接力；`dichotomous` = 顶端等分为二；`whorled` = 每节多枝同生；`fastigiate` = 枝条平行上收 | 不落贴图 | 装配拓扑 | 承 `01` §8.11 |
| `branch_angle_deg` | 分枝角（侧枝与母轴夹角） | 数值 `0.0`–`180.0`（度） | 侧枝的初始旋转角（绕母轴） | 不落贴图 | 装配旋转 | — |
| `branch_order` | 分枝级数 | 整数 `0`–`10` | 该枝的级次（一级主枝 = 1） | 不落贴图 | 装配 | `0` = 主轴 |
| `branch_diameter_ratio` | 枝径 / 母枝径 | 数值 `> 0`，`≤ 1.0` | **每一级枝的直径递减比**（与长度比相互独立） | 不落贴图 | 装配 | 与 `whole_plant.geometry.branch_diameter_ratio` 同义；**长度比与直径比不得绑定**（樱花树 2026-10-31 失败经验 2：半径/锥度必须单独控制）|
| `axis_spline` | 轴线样条（精细控制） | `T_FIELD`：`kind: spline` + `control_points[{t, value}]` + `interpolation` | 轴线的三维曲线控制点（比 `curvature` + `curvature_direction_deg` 更精细） | 不落贴图 | 轴线几何 | 与 `curvature` 二选一；给了则以样条为准 |

#### 3.1.5 朝向与节位（3 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `habit` | 茎的生长姿态 | 枚举 6 值：`erect` 直立 / `ascending` 斜升 / `prostrate` 平卧 / `creeping` 匍匐 / `climbing` 攀援 / `twining` 缠绕 | 决定轴线的整体空间走向（直立 = 近垂直；攀援 / 缠绕 = 需支撑或螺旋） | 不落贴图 | 轴线几何 | **承 `01` §8.11**。`stem_habit` 词表还有 `decumbent` / `scandent`，schema 未取 → **已入 schema v1.0**（§9.4 A-2） |
| `curvature_direction_deg` | 弯曲方向 | 数值 `-180`–`180`（度） | 弯曲所在平面的方位角（绕 Z 轴） | 不落贴图 | 轴线几何 | — |
| `branch_angle`（装配侧） | — | — | — | — | — | 装配侧的张开角用 `assembly.tilt_deg`（见 §3.5） |

#### 3.1.6 芽（4 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `bud_count` | 该节位上的芽数 | 整数 `0`–`50` | 芽的生成数量 | 不落贴图 | 网格 | `0` 合法 |
| `bud_scale_count` | 芽鳞数 | 整数 `0`–`50` | 芽外层包被的鳞片数（**用表面纹理表达，不单独建模每片芽鳞**） | 不落贴图 | 网格 + Normal | — |
| `bud_shape` | 芽形 | 枚举：`ovoid` / `conical` / `globose` / `cylindrical` / `acuminate` | 芽的几何生成器 | 不落贴图 | 网格 | **已入 schema v1.0（枚举）**（§9.4 A-3） |
| `bud_arrangement` | 芽序（芽在节上的排列） | 枚举：`alternate` / `opposite` / `whorled` / `superposed` | 芽在节位上的排布 | 不落贴图 | 网格 | **已入 schema v1.0（枚举）**（§9.4 A-4） |

#### 3.1.7 卷须与刺（6 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `has_thorns` | 是否具刺 | 布尔 | 刺的生成开关（`surface.spine_count > 0` 时也应置 `true`） | 不落贴图 | 网格 | — |
| `spine_count` | 刺数 | 整数 `0`–`5000` | 该节段上的刺数 | 不落贴图 | 网格 | 字段在 `surface` 模块（承既有结构） |
| `spine_length` | 刺长 | 数值 `0.0`–`1.0`；归一化，相对 `ref_length` | 刺的长度 | 不落贴图 | 网格 | 字段在 `surface` 模块 |
| `spine_lignified` | 刺基部是否木质化 | 布尔 | 刺基部材质（活刺 = 肉质 / 木栓化刺 = 木质） | 不落贴图 | 网格材质 | **已入 schema v1.0**（§9.4 A-5） |
| `spine_position` | 刺的着生位置 | 枚举：`node` 节部 / `internode` 节间 / `scattered` 散布 | 刺沿轴的分布模式 | 不落贴图 | 网格 | **已入 schema v1.0（枚举）**（§9.4 A-6） |
| `tendril_count` | 卷须数 | 整数 `0`–`10000` | 卷须的生成数量 | 不落贴图 | 网格 | **已入 schema v1.0**（§9.4 A-7） |

> **卷须的完整参数表**见 §3.7（`tendril` 器官）。

#### 3.1.8 年轮（2 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `ring_count` | 年轮数（横切面上的同心环数） | 整数 `0`–`500` | 端面同心圆的圈数 | 不落贴图（仅端面） | 网格端面 | **已入 schema v1.0**（§9.4 A-8） |
| `ring_width_ratio` | 年轮宽（相对半径） | 数值 `0.0`–`1.0` | 相邻年轮的间距 ÷ 半径 | 不落贴图 | 网格端面 | **已入 schema v1.0**（§9.4 A-8） |

---

### 3.2 模块 D · `surface`（茎表面）

**字段来源**：`schemas/stem.schema.json#properties/surface`（14 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `stem_surface` | 茎的表面类型 | 字符串（自由；`stem_surface` 词表 9 值：`smooth` / `ribbed` / `fissured` / `glandular_dotted` / `glabrous` / `pubescent` / `spiny` / `waxy` / `papery`） | 选择表皮纹理生成器：`smooth` = 平滑；`ribbed` = 纵棱纹理；`fissured` = 纵向深裂（树皮）；`glandular_dotted` = 腺点；`glabrous` = 无毛光洁；`pubescent` = 被毛；`spiny` = 具刺；`waxy` = 蜡被；`papery` = 膜质剥落 | 不落贴图 | 网格 Normal / Roughness | 词表 `stem_surface` 状态 `pending_01` → **已入词表**。**schema 中此字段是自由字符串** → **已入 schema v1.0**（收窄为枚举，§9.4 A-9） |
| `bark_texture` | 树皮纹理 | 字符串（自由；`01` §7.1 的 `surface_texture` 词表含 `smooth` / `reticulate` / `tuberculate` / `verrucose` / `spiny` / `ribbed` / `maculate` / `striate` / `foveolate` / `rugose`） | 树皮的宏观开裂模式（纵裂 / 横裂 / 片状剥落 / 鳞片状） | 不落贴图 | 网格 Normal | **已入 schema v1.0（枚举）**（§9.4 A-10）。**树皮只做表皮纹理，不做深层裂解**（`01` §3.2 黑名单） |
| `pubescence_density` | 被毛密度 | 数值 `0.0`–`1.0`；**强度语义** | 毛发生成器的密度；`0` = 确认无毛 | 不落贴图 | 网格 Normal | **强度语义 → `0` 时跳过整个毛层**（`00` §3.5） |
| `pubescence_length` | 毛长 | 数值 `0.0`–`1.0`；归一化，相对 `ref_length` | 毛的径向偏移长度 | 不落贴图 | 网格 | 与 `pubescence_density` 配套 |
| `trichome_type` | 毛的类型 | 枚举 9 值：`none` / `glabrous` / `pubescent` / `villous` / `tomentose` / `glandular_hairy` / `hispid` / `stellate` / `lepidote` | 选择毛发几何生成器 | 不落贴图 | 网格 | 承既有 petal 值域 |
| `has_lenticels` | 有无皮孔 | 布尔 | 皮孔（椭圆小点，透气孔）的生成开关 | 不落贴图 | 网格 Normal | — |
| `gland_dot_count` | 腺点数 | 整数 `0`–`500` | 腺点（半透明小点）的数量 | 不落贴图 | 网格 | — |
| `spine_count` | 刺数 | 整数 `0`–`5000` | 刺的生成数量 | 不落贴图 | 网格 | 与 `geometry.has_thorns` 配套 |
| `spine_length` | 刺长 | 数值 `0.0`–`1.0`；归一化，相对 `ref_length` | 刺的长度（尖端锥形） | 不落贴图 | 网格 | — |
| `micro_noise_frequency` | 微观纹理周期数 | 数值 `1.0`–`500.0` | 细胞尺度噪声频率 | 不落贴图 | 网格 Normal | 承通用 |
| `micro_noise_amplitude` | 微观凹凸强度 | 数值 `0.0`–`1.0` | 微观噪声幅度 | 不落贴图 | 网格 Normal | 承通用 |
| `striation_direction` | 条纹方向 | 枚举 5 值：`none` / `parallel` / `radiate` / `random` / `transverse` | 条纹法线方向（树皮纵纹用 `parallel`） | 不落贴图 | 网格 Normal | 承通用 |
| `surface_quality` | 表面质感大类 | 枚举 7 值：`waxy` / `glossy` / `velvety` / `succulent` / `thin_membranous` / `translucent` / `wrinkled` | 映射到 `material` 的 Roughness / Clearcoat 组合 | 不落贴图 | 网格 Roughness | 承通用。**木质化程度另由 `whole_plant.geometry.lignification` 表达**（见 `docs/60-whole-plant.md`） |
| `epidermal_cell` | 表皮细胞类型 | 枚举 4 值 | 微观法线生成器 | 不落贴图 | 网格 Normal | 承通用 |

---

### 3.3 模块 E · `color`（色彩与色素）

**字段来源**：`schemas/stem.schema.json#properties/color`（15 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `pigment_class` | 色素族（可多选） | 数组，元素取自 6 值：`anthocyanin` / `carotenoid` / `flavonoid` / `betalain` / `chlorophyll` / `achromatic` | 色域约束器；茎以 `chlorophyll` 为主，嫩茎可含 `anthocyanin`（红枝） | 不落贴图 | 网格基色 | 承既有 petal 值域 |
| `base_color` | 茎的基色 | HSL（`h` `0`–`360`，`s`/`l` `0`–`1`）或 RGB；`meta.color_space` 默认 `hsl_srgb` | 基底色 | 不落贴图 | 网格基色 | 不得混用 HSL 与 RGB（V-13） |
| `gradient_axis` | 渐变方向 | 枚举 4 值 | 方向性梯度场 | 不落贴图 | 网格 | 承通用 |
| `gradient_strength` | 渐变幅度 | 数值 `0.0`–`1.0` | 端色与基色的混合权重 | 不落贴图 | 网格 | **schema default `0.0`** |
| `color_apex` | 先端端色 | HSL / RGB（可空） | 沿轴的端点色 | 不落贴图 | 网格 | — |
| `color_base` | 基部端色 | HSL / RGB（可空） | 沿轴的另一端点色 | 不落贴图 | 网格 | — |
| `base_blotch` | 基部色晕 | 子对象：`color` / `size` / `shape` / `feather` | 基部柔边斑块 | 不落贴图 | 网格 | 承通用 |
| `edge_band` | 边缘色带 | 子对象：`color` / `width` / `feather` | 沿轮廓法向的内缩带 | 不落贴图 | 网格 | 承通用 |
| `color_variation_noise` | 色斑驳 | 子字段：`amplitude` `0`–`0.3` / `frequency` / `seed` | 低频场叠加 | 不落贴图 | 网格 | `amplitude` **default `0.05`** |
| `translucent_tint` | 透光色 | HSL / RGB（可空） | 薄茎 / 幼茎的透射色 | 不落贴图 | 体积散射色 | 承通用 |
| `color_shift` | 整体色彩修饰 | 子对象：`delta_l` / `delta_h` / `delta_s` | HSL 加法 | 不落贴图 | 网格 | **不得用相对描述** |
| `color_mix` | 向另一色偏移 | 子对象：`target` + `weight` | 线性空间插值 | 不落贴图 | 网格 | 同上 |
| `tint` | 状态色叠加 | 子对象：`state` + `color` + `weight` | 状态层（嫩茎红 / 老茎褐） | 不落贴图 | 网格 | 承通用 |

---

### 3.4 模块 G / H · `deformation` 与 `material`

#### 3.4.1 `deformation`（8 字段）

**字段来源**：`schemas/stem.schema.json#properties/deformation`

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `cup_shape` | 三维弯曲形态 | 枚举 9 值：`flat` / `cup` / `revolute` / `galeate` / `campanulate` / `folded` / `reflexed` / `involute` / `conduplicate` | 茎上语义弱（主要用 `geometry.curvature`）；`cup_shape: campanulate` 可表达钟形弯曲 | 不落贴图 | 轴线 z 位移 | 承通用 |
| `cup_depth` | 弯曲深度 | 数值 `0.0`–`1.0` | 弯曲幅度 | 不落贴图 | z 位移 | 承通用 |
| `longitudinal_curve` | 纵向弯曲（绕 X 轴） | 数值 `-1.0`–`1.0`；**正 = 向 +Z 拱起，负 = 向 -Z 弯垂**（`00` §3.4） | 轴线的纵向弯（与 `geometry.curvature` 二选一） | 不落贴图 | z 位移 | 符号承 `00` §3.4 |
| `transverse_curl` | 横向卷曲（绕 Y 轴） | 数值 `-1.0`–`1.0`；**正 = 向 +X 侧内卷** | 茎的横向弯（攀援 / 缠绕茎用） | 不落贴图 | z 位移 | 同 |
| `wrinkle_amount` | 褶皱强度 | 数值 `0.0`–`1.0` | 树皮 / 膜质茎的表面褶皱 | 不落贴图 | z 位移 | 承通用 |
| `wrinkle_frequency` | 褶皱频率 | 数值 `1.0`–`40.0` | 褶皱场基频 | 不落贴图 | z 位移 | 承通用 |
| `thickness` | 茎的壁厚 / 实体厚度 | 数值 `0.0005`–`0.1`；归一化，相对 `ref_length` | 茎的实体化半径（**对实心茎 = 截面半径；对中空茎 = 壁厚**） | 不落贴图 | 网格 | **schema default `0.015`**（`00` §4.4） |
| `edge_wave_2d` | 2D 边缘起伏 | 数值 `0.0`–`1.0` | 茎不做 2D 贴图，本字段**仅在需要茎的剪影图时**用 | 不落贴图 | — | 承通用（实际不使用） |

#### 3.4.2 `material`（14 字段）

**字段来源**：`schemas/stem.schema.json#properties/material`

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `roughness` | 表面粗糙度 | 数值 `0.02`–`1.0` | Roughness 标量 | 不落贴图 | 网格 Roughness | **schema default `0.5`** |
| `gloss_strength` | 高光强度 | 数值 `0.0`–`1.0` | 高光强度 | 不落贴图 | 网格 | 承通用 |
| `gloss_size` | 高光范围 | 数值 `0.0`–`1.0` | 高光宽散 / 窄紧 | 不落贴图 | 网格 | 承通用 |
| `clearcoat` | 清漆层强度 | 数值 `0.0`–`1.0` | 蜡被 / 角质层 | 不落贴图 | 网格 | 蜡质茎（`stem_surface: waxy`）高 |
| `sss_strength` | 次表面散射强度 | 数值 `0.0`–`1.0` | 散射强度 | 不落贴图 | 体积散射 | 嫩茎透光高 |
| `sss_tint` | 背光散射色 | HSL / RGB（可空） | 散射色 | 不落贴图 | 网格 | 承通用 |
| `velvet_sheen` | 绒面定向柔光 | 数值 `0.0`–`1.0` | Sheen | 不落贴图 | 网格 | 密毡毛茎高 |
| `color_attenuation` | 边缘 / 厚度处颜色加深衰减 | 数值 `0.0`–`1.0` | 沿厚度方向的吸收 | 不落贴图 | 网格 | 承通用 |
| `surface_noise_on_roughness` | 粗糙度微观变化强度 | 数值 `0.0`–`1.0` | Roughness 微观噪声 | 不落贴图 | 网格 | 承通用 |
| `anisotropy` | 各向异性 | 数值 `0.0`–`1.0` | 沿木纹 / 纵纹的定向高光 | 不落贴图 | 网格 | 木质茎高 |
| `normal_strength` | 法线强度总控 | 数值 `0.0`–`2.0` | Normal 整体倍率 | 不落贴图 | 网格 | 承通用 |
| `translucency` | 整体薄透程度 | 数值 `0.0`–`1.0` | 薄透总量；**与 `sss_strength` 不同** | 不落贴图 | 网格 | 承通用 |
| `bark_uv_map` | 是否生成树皮贴图 UV | 布尔，默认 **`false`** | 开关判断隔离：仅 `true` 才走 bark 贴图工作流；`false` 时完全走旧流程、`uvs=None`，不受影响。开后 sweep 出 UV：`U=周向 θ/2π`、`V=轴向 u`，两分量均在 `[0,1]`。**贴图重复倍率不烘进引擎 UV**，由 Blender 材质 Mapping 节点 Scale（X=周向、Y=轴向）在材质侧控制 | Albedo（可选） | 网格 UV | 可选项，需手动开启；`false` 时引擎不挂树皮 albedo |
| `bark_albedo_tex` | 树皮 albedo 贴图路径 | 字符串（仓库相对路径），默认 `""` | 四方连续树皮贴图；仅在 `bark_uv_map=true` 时由导出/装配层消费，引擎不读路径 | Albedo | — | 空串 = 不挂贴图，stem 维持数值 bark |

**可选 bark 贴图通道（默认关，工作流口径）**

- **开关隔离**：`bark_uv_map=false`（默认）完全走旧流程，`uvs=None`，不出贴图通道；只有 `true` 才进 bark 工作流。引擎不读 `bark_albedo_tex` 路径，该键由导出/装配层消费。
- **UV 生成与透传**：sweep 层出管面连续 UV——周向 `U=θ/2π`、轴向 `V=u`，两分量压在 `[0,1]`，引擎 UV **不烘重复倍率**。UV 必须沿 `weld_meshes_batch → merge → clean → decimate` 链透传：批量焊接拼接位置/法线/颜色时同步拼 UV，缺 UV 部件补 0，焊点按组内均值；任一环节漏拼都会在装配末端静默丢 UV。
- **消费路径（quad/OBJ 线）**：导出器读 preset 的 bark 开关与贴图路径，拷 bark png 为 `<base>_bark.png`，MTL stem 段写 `map_Kd`，manifest 记 `bark_uv_map / bark_albedo_tex / bark_png`；装配层 `_apply_stem_bark` 定位 stem 槽位，用 `_make_bark_material` 原位重建树皮 Principled 材质。
- **Blender 材质链**：`Texture Coordinate(UV) → Mapping(Scale X=周向, Y=轴向) → Image Texture(Extension=Repeat) → Principled Base Color`。重复倍率（tiling）只在 Blender Mapping 节点 Scale 上调，默认 `1,1,1`；不在引擎 UV 与 Mapping 两层同时乘，避免相乘重复。
- **边界**：`spur` 短枝、`pedicel_ribbon` 花柄条带不走 stem sweep，不出 bark UV；quad 渲染器直接吃 MTL 导入材质，不带 Mapping 节点（MTL 交换格式带不动 Scale），Mapping 控制只在装配线材质重建处生效。

---

### 3.5 `attachment` / `assembly` / `absolute`

**字段来源**：`schemas/stem.schema.json#properties/{attachment,assembly,absolute}`

#### 3.5.1 `attachment`（8 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `attachment_type` | 着生方式 | 字符串（自由；stem schema 未收窄枚举） | 决定装配排布算法 | 不落贴图 | 装配 | **已入 schema v1.0**（应收窄为 `attachment_type` 14 值枚举，§9.4 A-11） |
| `insertion_point` | 着生点 | 三元组，归一化到父级 `ref_length` | 子器官原点在父级局部坐标中的位置 | 不落贴图 | 装配 | 必须在父级 `[-1,1]³` 内（A-02） |
| `insertion_axis` | 着生轴方向 | 三元组，单位向量 | 子器官 `+Y` 的默认方向 | 不落贴图 | 装配 | 单位向量（A-03） |
| `parent_organ_code` | 母体器官 code | 字符串 | 装配图父节点标识 | 不落贴图 | — | — |
| `attachment_angle_deg` | 与母体的夹角 | 数值 `-180`–`180`（度） | 器官相对母体轴的固定倾角 | 不落贴图 | 装配旋转 | 与 `geometry.branch_angle_deg` 区别：解剖固定角 vs 分枝角 |
| `is_free` | 是否游离 | 布尔 | 自然状态下是否脱离母体 | 不落贴图 | — | — |
| `is_detachable` | 是否可剥离 | 布尔 | 能否单片剥离 | 不落贴图 | — | 茎通常 `true`（可切段） |
| `detachment_notes` | 剥离说明 | 自由文本 | 记录剥离手法 | 不落贴图 | — | 元数据（`T_STR`） |

#### 3.5.2 `assembly`（13 字段，含 `whorls`）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `count` | 子器官数 | 整数 `0`–`100000` | 侧枝数 / 叶数 / 节数 | 不落贴图 | 装配 | — |
| `count_distribution` | 数量分布 | 对象（`min` / `max` / `shape`） | 按 §3.6.3 采样 | 不落贴图 | 装配 | — |
| `radial_start_deg` | 环状排列起始角 | 数值 `-180`–`180`（度） | 起始方位 | 不落贴图 | 装配 | — |
| `radial_step_deg` | 环状排列角步长 | 数值 `-180`–`180`（度） | 轮生 = `360 / count`（A-01） | 不落贴图 | 装配 | **由 `count` 推导** |
| `radial_jitter_deg` | 角度抖动幅度 | 数值 `0`–`180`（度） | 个体变异 | 不落贴图 | 装配 | L3 层 |
| `tilt_deg` | 相对父级轴的张开角 | 数值 `-180`–`180`（度） | 侧枝相对母轴的张开角 | 不落贴图 | 装配 | 与 `geometry.branch_angle_deg` 区别：后者是解剖固定角 |
| `tilt_jitter_deg` | 张开角抖动 | 数值 `0`–`180`（度） | 个体变异 | 不落贴图 | 装配 | — |
| `scale` | 缩放 | 数值 | 相对母体尺度 | 不落贴图 | 装配 | `> 0`（A-07） |
| `scale_jitter` | 缩放抖动比例 | 数值 `0`–`1` | 个体变异 | 不落贴图 | 装配 | — |
| `phase` | 相位偏移 | 数值 `0`–`1` | 打破规则性 | 不落贴图 | 装配 | — |
| `distribution` | 散布分布 | 对象（`method` / `density` / `min_distance` / `domain` / `edge_fade`） | 枝条在树冠上的散布（`method: phyllotaxis` = 137.5° 黄金角） | 不落贴图 | 装配 | `method` 8 值 |
| `parent` | 父级 | 对象 `{organ_code, instance_id}` | 该枝所属母枝 | 不落贴图 | 装配 | — |
| `whorls` | 多轮结构 | 数组：每项 `{whorl_index, attachment{...}}` | 多轮分枝 / 多轮着生（`01` §5.6） | 不落贴图 | 装配 | **已入 schema v1.0**。`whorl_index` 必须连续（A-04） |

#### 3.5.3 `absolute`（5 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `ref_length_mm` | 参考长度（毫米） | 数值 `> 0`；唯一顶层 `_mm` 锚点（V-07 / V-30） | 换算基准 | 不落贴图 | 换算 | — |
| `length_mm` | 实测长（毫米） | 数值 `> 0` | 校验用 | 不落贴图 | 换算 | V-24 |
| `width_mm` | 实测径（毫米） | 数值 `> 0` | 校验用 | 不落贴图 | 换算 | V-24 |
| `height_mm` | 实测高（毫米） | 数值 `> 0` | 校验用 | 不落贴图 | 换算 | V-24 |
| `mass_mg` | 干重（毫克） | 数值 `> 0` | 体量参考 | 不落贴图 | — | 辅助检索 |

---

### 3.6 刺（`thorn`）

> **模块适用性**：必填 `geometry` `color` `surface` `deformation`；可选 `material`；不适用 `margin` `venation` `pattern`。
> **黑名单**（`01` §3.2）：不做刺的分叉变体（属实例扰动）。
> **产品形态**：Class-A，**刺是少数能做 2D 贴图的茎系器官**（尖锥形平铺后轮廓仍自足）。

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `geometry.length_width_ratio` | 刺长 / 刺基宽之比 | 数值 `0.05`–`20.0` | 锥形体的长径比 | Mask | 网格 | 尖刺通常 > 5 |
| `geometry.axis_length` | 刺长 | 数值 `0.0`–`1000.0`；归一化，相对 `ref_length` | 刺的轴向长度 | Mask | 网格 | — |
| `geometry.diameter_base` | 刺基直径 | 数值 `0.0`–`1.0` | 基部截面直径 | Mask | 网格 | — |
| `geometry.diameter_tip` | 刺尖直径 | 数值 `0.0`–`1.0`；尖端通常 `0` | 尖端截面直径（`0` = 完全尖） | Mask | 网格 | — |
| `geometry.taper_ratio` | 刺尖径 / 基径 | 数值 `> 0`，`≤ 1.0` | 派生量 = `diameter_tip / diameter_base` | — | 网格 | 派生量只作校验 |
| `geometry.spine_lignified` | 刺基是否木质化 | 布尔 | 基部材质（活刺肉质 / 木刺木质） | Albedo / Roughness | 网格材质 | **已入 schema v1.0**（§9.4 A-5） |
| `geometry.spine_position` | 刺的着生位置 | 枚举：`node` / `internode` / `scattered` | 沿轴的分布模式 | 不落贴图 | 网格 | **已入 schema v1.0**（§9.4 A-6） |
| `geometry.spine_shape` | 刺的形态 | 枚举：`straight` 直刺 / `curved` 弯刺 / `hooked` 钩刺 / `recurved` 反曲刺 / `flat` 扁刺 | 刺的轴线几何 | Mask | 网格 | **已入 schema v1.0**（§9.4 A-12）。这是刺的**一级辨识特征** |
| `surface.spine_count` | 刺数 | 整数 `0`–`5000` | 该节段上的刺数 | — | 网格 | — |
| `surface.spine_length` | 刺长 | 数值 `0.0`–`1.0` | 刺长 | Mask | 网格 | — |
| `surface.stem_surface` | 刺表面 | 字符串 | 刺的表皮（多光滑） | Albedo / Normal | 网格 | 承通用 |
| `surface.surface_quality` | 表面质感 | 枚举 7 值 | 木刺粗糙 / 肉刺光滑 | Roughness | 网格 | 承通用 |
| `color.base_color` | 刺的基色 | HSL / RGB | 刺色（常与枝同色或更褐） | Albedo | 网格 | — |
| `color.gradient_axis` / `gradient_strength` | 渐变 | 枚举 / 数值 | 沿刺长的色泽变化 | Albedo | 网格 | 承通用 |
| `deformation.thickness` | 刺的壁厚 | 数值 `0.0005`–`0.1` | 刺的实体化 | — | 网格 | 承通用 |
| `deformation.longitudinal_curve` | 刺的弯 | 数值 `-1.0`–`1.0` | 与 `spine_shape` 配合 | Mask | 网格 | — |
| `attachment.attachment_type` | 着生方式 | 字符串 | `adnate` 贴生 / `sheathing` 鞘状 / `basal` 基生 | — | 装配 | 承通用 |

---

### 3.7 卷须（`tendril`）

> **模块适用性**：必填 `geometry` `color` `surface` `deformation`；可选 `material`；不适用 `margin` `venation` `pattern`。
> **黑名单**（`01` §3.2）：不做 2D 贴图（强三维螺旋）；不做触须搜索行为（静态形态）。
> **难度"难"**（`01` §3.3 规则 4）：建议首版降低参数精度，先保证几何骨架成立。

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `geometry.tendril_length` | 卷须长 | 数值 `0.0`–`1.0`；归一化，相对 `ref_length` | 螺旋轴的总长 | 不落贴图 | 网格 | — |
| `geometry.tendril_coil_direction` | 卷曲方向 | 枚举：`clockwise` / `counterclockwise` / `none` | 螺旋的手性（**攀援方向的关键**） | 不落贴图 | 网格 | **已入 schema v1.0**（§9.4 A-13） |
| `geometry.tendril_coil_count` | 卷圈数 | 数值 `0.0`–`20.0` | 螺旋的圈数 | 不落贴图 | 网格 | **已入 schema v1.0**（§9.4 A-14） |
| `geometry.tendril_coil_radius` | 圈半径 | 数值 `0.0`–`1.0`；归一化，相对 `ref_length` | 每圈的半径 | 不落贴图 | 网格 | **已入 schema v1.0**（§9.4 A-14） |
| `geometry.tendril_coil_tightness` | 卷曲紧密度 | 数值 `0.0`–`1.0` | 螺距 ÷ 圈径 | 不落贴图 | 网格 | **已入 schema v1.0**（§9.4 A-14） |
| `geometry.tendril_branch_count` | 分叉数 | 整数 `0`–`20` | 卷须的分叉（复卷须） | 不落贴图 | 网格 | — |
| `geometry.tendril_branch_angle_deg` | 分叉角 | 数值 `0.0`–`180.0`（度） | 分叉的张开角 | 不落贴图 | 网格 | — |
| `geometry.tendril_diameter` | 卷须直径 | 数值 `0.0`–`0.1` | 丝的直径 | 不落贴图 | 网格 | — |
| `geometry.habit` | 生长姿态 | 枚举 6 值 | `climbing` 攀援 / `twining` 缠绕 | 不落贴图 | 网格 | 承通用 |
| `geometry.axis_length` | 轴长 | 数值 `0.0`–`1000.0` | 螺旋轴的纵向跨度 | 不落贴图 | 网格 | — |
| `surface.stem_surface` | 卷须表面 | 字符串 | 卷须表皮 | 不落贴图 | 网格 | 承通用 |
| `surface.trichome_type` / `trichome_density` / `trichome_length` | 毛被 | 枚举 / 数值 / 数值 | 卷须上的毛（常具吸附盘或腺毛） | 不落贴图 | 网格 | 承通用 |
| `color.base_color` | 基色 | HSL / RGB | 卷须色 | 不落贴图 | 网格 | — |
| `deformation.thickness` | 壁厚 | 数值 `0.0005`–`0.1` | 丝的实体化 | 不落贴图 | 网格 | 承通用 |
| `deformation.transverse_curl` | 横向卷曲 | 数值 `-1.0`–`1.0` | 螺旋的主参数（粗略版） | 不落贴图 | 网格 | 精细控制用 `tendril_coil_*` |
| `attachment.attachment_type` | 着生方式 | 字符串 | `adnate` 贴生（叶柄变卷须） / `basal` 基生 | 不落贴图 | 装配 | 承通用 |

> **概念示例（非物种参数档案）**：豌豆类植物的叶变卷须，**不建 `leaf` 档案**，改建 `tendril` 档案（见 `docs/20-leaf.md` §3.9）。

---

### 3.8 地下储藏器官（`bulb` / `corm` / `tuber`）

> **模块适用性**：必填 `geometry` `color` `surface` `deformation`；可选 `material`；不适用 `margin` `venation` `pattern`。
> **黑名单**（`01` §3.2）：`bulb` 不做 2D 贴图（纵剖结构）；不做单片鳞叶的独立贴图（并入 `lamina` 变体）。`corm` 不做 2D 贴图。`tuber` 不做 2D 贴图（多芽多眼，轮廓不自足）。

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `geometry.bulb_shape` | 鳞茎形状 | 枚举：`ovoid` / `globose` / `elongate` / `compressed` | 鳞茎的外形生成器 | 不落贴图 | 网格 | **已入 schema v1.0**（§9.4 A-15） |
| `geometry.scale_count` | 鳞片数 | 整数 `0`–`50` | 鳞茎的鳞片层数（**用表面纹理表达，不单独建模每片**） | 不落贴图 | 网格 Normal | **已入 schema v1.0**（§9.4 A-15） |
| `geometry.scale_arrangement` | 鳞片排列 | 枚举：`imbricate` 覆瓦 / `decussate` 交互对生 / `spiral` 螺旋 | 鳞片在球体上的排布 | 不落贴图 | 网格 Normal | **已入 schema v1.0**（§9.4 A-16） |
| `geometry.corm_shape` | 球茎形状 | 枚举：`globose` / `ovoid` / `flattened` | 球茎外形 | 不落贴图 | 网格 | **已入 schema v1.0**（§9.4 A-17） |
| `geometry.tuber_shape` | 块茎形状 | 枚举：`globose` / `ovoid` / `elongate` / `irregular` | 块茎外形（**多芽多眼用表面纹理表达，不单独建模**） | 不落贴图 | 网格 | **已入 schema v1.0**（§9.4 A-18） |
| `geometry.eye_count` | 芽眼数 | 整数 `0`–`200` | 块茎表面的芽眼（凹陷 + 芽） | 不落贴图 | 网格 | **已入 schema v1.0**（§9.4 A-18） |
| `geometry.axis_length` | 纵向跨度 | 数值 `0.0`–`1000.0` | 器官的纵向尺寸 | 不落贴图 | 网格 | — |
| `geometry.diameter_base` | 最大径 | 数值 `0.0`–`1.0` | 横截面最大跨度 | 不落贴图 | 网格 | — |
| `geometry.cross_section` | 横截面 | 枚举 5 值 | 截面轮廓 | 不落贴图 | 网格 | 承通用 |
| `surface.stem_surface` | 表皮 | 字符串 | 膜质 / 蜡质 / 纤维质 | 不落贴图 | 网格 | 承通用 |
| `surface.bark_texture` | 表皮纹理 | 字符串 | 环状膜质纹理（洋葱鳞茎的横纹） | 不落贴图 | 网格 Normal | **已入 schema v1.0**（§9.4 A-10） |
| `color.base_color` | 基色 | HSL / RGB | 器官基色（常为褐 / 紫 / 白） | 不落贴图 | 网格 | — |
| `deformation.thickness` | 壁厚 / 厚度 | 数值 `0.0005`–`0.1` | 实体化 | 不落贴图 | 网格 | 承通用 |
| `attachment.attachment_type` | 着生方式 | 字符串 | 地下着生于根颈 | 不落贴图 | 装配 | 承通用 |

---

## 4. 程序化生成流程（参数如何流到画面）

### 4.1 茎的主干流程（轴扫掠生成器）

> **与瓣片类完全不同**：瓣片类用「轮廓样条 → 参数域填充」，茎用「**截面轮廓 + 轴线 → 扫掠**」。

```
              ┌─ meta.global_seed
              │  (子种子 = hash32(seed ‖ "::" ‖ 路径))
              ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 1 · 截面轮廓                                          │
│   cross_section  → 选择截面生成器                            │
│   rib_count      → 棱 / 槽数                                │
│   rib_depth_ratio→ 棱凸出量 ÷ 局部半径                       │
│   wing_width     → 翅宽                                     │
│   → 截面多边形（圆 / 圆角多边形 / 带槽圆）                   │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 2 · 轴线                                              │
│   habit                → 轴线的整体空间走向                  │
│   axis_length          → 轴向跨度                            │
│   curvature            → 挠度 ÷ 轴长                          │
│   curvature_direction_deg → 弯曲平面方位                    │
│   axis_spline          → （若给则以样条替代上面两项）        │
│   → 三维轴线（等弧长参数化的 N 个采样点）                    │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 3 · 径向分布                                          │
│   diameter_base   → 起始半径                                │
│   diameter_tip    → 终止半径                                │
│   taper_ratio     → （派生；生成时重算）                    │
│   internode_count / internode_length → 分段                  │
│   → 每个轴向采样点的半径 r(t)                               │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 4 · 扫掠生成网格                                      │
│   对每个轴向采样点，沿截面轮廓取 M 个点                      │
│   顶点 P(i,j) = 轴线[j] + 截面方向[i] × r(t_j)               │
│   （截面按 Frenet 标架定向，避免扭转）                        │
│   → 3D 网格                                                  │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 5 · 节点 / 芽 / 刺 / 卷须（附加结构）                   │
│   has_nodes / node_ring_count → 节环（缩径 + 环纹）          │
│   bud_count / bud_scale_count → 芽（球 + 叠瓦鳞纹）          │
│   surface.spine_count / spine_length → 刺（锥体 + 弯曲）     │
│   geometry.tendril_*        → 卷须（螺旋扫掠）               │
│   → 附加到主网格                                           │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 6 · 表面（模块 D）                                     │
│   stem_surface / bark_texture → 宏观表皮纹理（Normal）        │
│   pubescence_* / trichome_type → 毛层（density=0 则跳过）    │
│   has_lenticels / gland_dot_count → 皮孔 / 腺点              │
│   micro_noise_* / striation_direction → 微观                 │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 7 · 色彩 + 材质                                        │
│   color.* → 网格基色（pigment_class 色域约束）               │
│   material.* → Shader 参数                                   │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
        ┌─────────────────┴─────────────────┐
        ▼                                   ▼
  ┌──────────────┐                   ┌──────────────┐
  │ 剪影图（可选）│                   │ 3D 网格输出  │
  │ 仅 Class-B   │                   │ 主产物       │
  │ 或刺的 Class-A│                  │              │
  └──────────────┘                   └──────────────┘
```

> **注意**：茎**没有** 2D 贴图产物（`01` §3.2 黑名单）。Class-B 组合体（整株 / 花簇）中出现的茎是**装配结果**，不是单器官贴图。

### 4.2 输出通道

| 通道 | 适用 | 内容 |
|---|---|---|
| Normal | ✔ 3D 管线必填 | 切线空间法线，RGB 编码，绿色向上 +Y |
| Roughness | ✔ 3D 管线必填 | 灰度粗糙度（含树皮 / 毛的微观变化） |
| Albedo | 可选 | 仅在需要**剪影图 / Class-B 组合体**时输出；茎本身不做 Class-A |
| Mask | 可选 | 同上 |
| SSS | 可选 | 嫩茎 / 膜质茎的透光 |

### 4.3 装配流程（节段 → 枝 → 植株）

| 层级 | 输入 | 过程 | 输出 |
|---|---|---|---|
| 节段 → 枝 | 茎档案 + `assembly`（`count` / `radial_*` / `tilt_*` / `scale` / `distribution`） | ① 校验 `radial_step_deg = 360 / count`（A-01）② 按 `count` 复制节段实例 ③ 每实例算方位角 + `tilt_deg` + `scale` | 枝上的节段实例列表 |
| 枝 → 植株 | 枝档案 + `assembly.distribution` | ① 按 `distribution.method` 在冠层散布 ② 每处放一枝 ③ 递归装配子枝 | 整株实例（见 `docs/60-whole-plant.md`） |

**分枝拓扑生成**（`branching_pattern`）：

| 模式 | 拓扑规则 |
|---|---|
| `monopodial` | 主轴继续延伸；侧枝从 `branch_order` 对应的节点侧出 |
| `sympodial` | 主轴在每个节点由侧枝接替（原轴终止） |
| `dichotomous` | 顶端等分为二，两枝等长等粗 |
| `whorled` | 每节 n 枝同生，方位角 = `360 / n` |
| `fastigiate` | 分枝全部近平行上收，冠型收窄 |

**确定性**（`00` §10.4）：

```
assemble(assembly_profile, global_seed) → instance_list
```

不读系统时间 / 文件系统 / 全局 RNG；相同输入 ⇒ 逐位相同输出。子种子路径 = `"assembly.{parent_id}.{child_organ_code}.{index}"`。

---

## 5. 2D 贴图 ↔ 3D 网格的降级关系

### 5.1 茎的特殊性

**茎没有 Class-A 单器官贴图**（`01` §3.2 黑名单）。因此本节讨论的是「**哪些参数在只有 2D 表达时丢失**」，用于剪影图与 Class-B 组合体。

| 维度 | 2D 表达 | 3D 网格 | 关系 |
|---|---|---|---|
| 长轴 | V 轴向上 | +Y | 1:1 |
| 横轴 | U 轴向右 | +X | 1:1 |
| 深度 | **不可表达** | +Z | 茎的立体性（圆柱 vs 扁）**在 2D 中完全丢失** |
| 朝向 | `orientation` 指定 | 同一 `orientation` 生成后再摆位 | 一致 |
| 正面 | `face: n_a` | 同 | 茎无正背 |

**投影规则**：从 `+Z` 侧沿 `-Z` 方向**正交投影**；**不做透视投影**。

### 5.2 逐字段降级表

| 参数 | 3D 侧表达 | 2D 侧降级 | 降级强度 |
|---|---|---|---|
| `geometry.axis_length` | 网格长度 | **无损** | 无 |
| `geometry.diameter_base` / `diameter_tip` / `taper_ratio` | 半径分布 | **无损**（剪影宽度） | 无 |
| `geometry.cross_section` | 截面轮廓 | **有损** → 只剩剪影宽度；`terete` / `trigonous` / `quadrangular` / `angular` 在正投影下**几乎无法区分** | **高** |
| `geometry.rib_count` / `rib_depth_ratio` / `wing_width` | 截面棱 | **有损** → 只在剪影边缘产生微弱起伏 | **高** |
| `geometry.curvature` / `curvature_direction_deg` / `axis_spline` | 轴线弯曲 | **部分** → 弯曲在 +Z 分量可见，横向弯曲不可见 | 高 |
| `geometry.habit` | 轴线走向 | **有损** → 需从姿态判断 | 中 |
| `geometry.internode_count` / `internode_length` | 节点分段 | **无损**（轴向位置可见） | 无 |
| `geometry.has_nodes` / `node_ring_count` | 节点缩径 + 环纹 | **部分** → 环纹在 Normal 层可见 | 中 |
| `geometry.branching_pattern` / `branch_angle_deg` / `branch_order` | 分枝拓扑 | **有损** → 剪影中分枝角可见，拓扑不可见 | 中 |
| `geometry.bud_*` | 芽几何 | **部分** → 芽的剪影可见 | 中 |
| `surface.spine_count` / `spine_length` | 刺几何 | **无损**（剪影中刺可见） | 无 |
| `surface.stem_surface` / `bark_texture` | 表皮纹理 | **有损** → Normal 层 | 中 |
| `surface.pubescence_*` / `trichome_type` | 毛几何 | **有损** → Normal + 边缘毛 | 高 |
| `surface.has_lenticels` / `gland_dot_count` | 皮孔 / 腺点 | **无损**（Albedo + Normal） | 无 |
| `geometry.is_pith_solid` | 端面实心 / 中空 | **不可表达**（仅端面） | 不可降级 |
| `geometry.ring_count` / `ring_width_ratio` | 端面年轮 | **不可表达**（仅横切面） | 不可降级 |
| `geometry.tendril_*` | 螺旋几何 | **完全不可表达**（强三维螺旋） | 不可降级 |
| `color.*` | 网格基色 | **无损** | 无 |
| `material.*` | Shader 参数 | **部分** → Roughness / SSS | 低 |

### 5.3 UV 一致性

| 项 | 约定 |
|---|---|
| UV 域 | 网格 UV 沿**扫掠方向**展开（U = 截面周长方向，V = 轴向） |
| 轴向起点 | `v = 0` = 该节段的**基部**（`00` §2.2：原点 = 该节位基部） |
| 圆柱 UV 缝 | 截面周长的接缝放在**背向观察者的一侧**（`+X` 侧），避免可见接缝 |
| 贴图规格 | 茎不做 Class-A 贴图；需要时输出 2048×2048，主体占画幅 70% |

---

## 6. 缺省值与回退链

### 6.1 三态缺测语义

| 状态 | JSON 表达 | 语义 | 生成器行为 |
|---|---|---|---|
| **已测得** | 数值 / 字符串 / 枚举值 | 有效值 | 正常使用 |
| **未测量** | `null` | 应有但未获得数据 | 走该字段的**缺省回退链** |
| **不适用** | **字段整体省略**（不写） | 该结构在此器官不存在 | 不生成对应结构 |

> **严禁**用 `0` 表示"未测量"。`pubescence_density: 0` = "确认无毛"，与"没查"是不同的事实。

### 6.2 回退链（`00` §4.3）

```
1. 参数自身的默认值（schema 中声明的 "default"）
2. 同物种档案中同类参数的已测值
3. 同属 / 同科的类群典型值库（class-typical library）
4. 全局工程默认（00 §4.4）
```

**每一次回退都必须被记录**（写进运行时日志 / 元数据 `resolved_from`）。

### 6.3 本器官的 schema default 清单

| 字段 | 默认值 | 层级 | 备注 |
|---|---|---|---|
| `geometry.asymmetry_amount` | `0.0` | 1 | 默认对称 |
| `geometry.face` | `adaxial` | 1 | **茎必须显式改为 `n_a`**（V-27） |
| `geometry.uv_mode` | `full` | 1 | — |
| `geometry.orientation` | `apex_up` | 1 | 节下端朝下；批量表内必须唯一（V-26） |
| `color.gradient_strength` | `0.0` | 1 | 默认纯色 |
| `color.color_variation_noise.amplitude` | `0.05` | 1 | 弱斑驳 |
| `deformation.thickness` | `0.015` | 1 | 中等厚 |
| `material.roughness` | `0.5` | 1 | 中性 |

> **注意**：茎的 `surface` 模块**没有** `trichome_density` 的 default（那是瓣片类的字段）。茎用 `pubescence_density` 表达被毛，**无 schema default** → 走回退链。

### 6.4 置信度分级与强制要求

| 级别 | code | 判定标准 | 强制要求 |
|---|---|---|---|
| **A** 实测标定 | `A` | 采集台 / 标本测量直接得出 | 必须带 `evidence`，`source_type ∈ {capture_rig, measurement, herbarium_specimen}` |
| **B** 志书转写 | `B` | 志书 / Flora 文字描述转写 | 必须带 `evidence`，`source_type ∈ {flora, monograph, database}` |
| **C** 工程估计 | `C` | 依据近缘种 / 类群典型值估计 | 必须带 `estimate_basis` |
| **D** 占位 | `D` | 尚未填写 | **不得进入正式产物** |

> **发布检查**：`D` 级计数必须为 0 才可发布（V-19）。

### 6.5 茎 / 枝的辨识优先级（`00` §8.2）

| 级别 | 字段 |
|---|---|
| **一级（必须正确）** | `geometry.cross_section` 截面形状 + `color.base_color` + `surface.stem_surface` 树皮类型 |
| **二级（强辨识）** | 棱 / 刺的有无（`geometry.rib_count` / `geometry.has_thorns`） |
| **三级（细节真实）** | 节间长度、髓心颜色（`geometry.is_pith_solid`）、年轮（`geometry.ring_count`） |

> 一级字段的 confidence 必须 ≥ B（V-18）；一级参数**禁止**随机扰动超过 ±2%。

---

## 7. 数据采集清单

> **本项目只建模板，不填物种数据**（`01` §1.3）。本节定义**采什么、怎么测**，不含任何物种参数值。

### 7.1 采集方法与等级

| 方法 | `source_type` | 可支撑等级 | 采集内容 | 局限 |
|---|---|---|---|---|
| **仪器实测** | `measurement` | **A** | 卡尺量茎径、节间长、刺长；卷尺量枝长 | 破坏性；需多点重复 |
| **标准采集台实拍** | `capture_rig` | **A** | 横截面照片（证明棱数）+ 侧视整段照片 | 需切段；只覆盖可切下的器官 |
| **腊叶标本扫描** | `herbarium_specimen` | **A**（限轮廓与节间） | 扫描件量节间长、节痕 | 压制改变立体形态 |
| **志书文字** | `flora` / `monograph` | **B** | 形态描述（截面形状、"具棱"、"四棱"、"无毛"） | 文字转写有歧义 |
| **结构化数据库** | `database` | **B** | POWO / eFloras 条目 | 字段名不同，需转写 |
| **野外照片** | `photo` | C（限轮廓与比例） | 形态参照 | 光照与角度不可控 |
| **文献量化数据** | `literature` | 视原始性 | 论文中的量测表 | 需核对测量方法 |
| **类群典型值** | `template` / `engineering_estimate` | 最高 C | 同科近缘种的典型值 | 必须带 `estimate_basis` |

### 7.2 茎 / 枝的逐字段采集清单

| 字段 | 采什么 | 怎么测 | 归一化基准 | 典型等级 |
|---|---|---|---|---|
| `axis_length` | 节段轴长 | 卷尺 / 卡尺量节基到节顶 | `ref_length` | A |
| `diameter_base` / `diameter_tip` | 基 / 先端直径 | 卡尺量（避开节部与芽位） | `ref_length` | A |
| `taper_ratio` | 锥度 | 派生（`diameter_tip / diameter_base`） | — | A |
| `cross_section` | 截面形状 | **横切面照片** + 卡尺比对（圆 / 三棱 / 四棱 / 多棱 / 有槽） | — | A / B |
| `rib_count` | 棱数 | 横切面数棱 | — | A / B |
| `rib_depth_ratio` | 棱深 | 横切面量棱顶到内接圆的距 ÷ 半径 | `ref_length` | A |
| `wing_width` | 翅宽 | 横切面量翅的伸出宽度 ÷ 半径 | `ref_length` | A |
| `is_pith_solid` | 髓心实 / 空 | 横切面观察（茎中央是否中空） | — | A / B |
| `internode_length` | 节间长 | 卷尺量相邻两节痕之间的茎长 | `ref_length` | A |
| `internode_count` | 节数 | 数节痕 | — | A |
| `has_nodes` / `node_ring_count` | 节明显度 / 环数 | 目视数同一节的环纹层数 | — | A / B |
| `curvature` | 轴弯曲度 | 侧视照片量轴线最大挠度 ÷ 轴长 | `ref_length` | A |
| `curvature_direction_deg` | 弯曲方位 | 侧视照片量弯曲平面的方位 | 度 | A |
| `habit` | 生长姿态 | 观察整株的茎走向（直立 / 斜升 / 平卧 / 匍匐 / 攀援 / 缠绕） | — | A / B |
| `branching_pattern` | 分枝方式 | 观察分枝拓扑（主轴是否持续延伸） | — | A / B |
| `branch_angle_deg` | 分枝角 | 量侧枝轴与母轴的夹角 | 度 | A |
| `branch_order` | 分枝级数 | 数分枝的级次（一级主枝 = 1） | — | A |
| `stem_surface` | 表面类型 | 目视 / 放大镜判读 | — | A / B |
| `bark_texture` | 树皮纹理 | 近摄照片判读（纵裂 / 横裂 / 片状 / 鳞片） | — | A / B |
| `pubescence_density` | 被毛密度 | 显微视野内毛的根数 / 面积 | 单位面积 | A |
| `pubescence_length` | 毛长 | 显微测微尺量毛长 ÷ 茎径 | `ref_length` | A |
| `trichome_type` | 毛型 | 显微观察 | — | A / B |
| `has_lenticels` | 有无皮孔 | 近摄照片判读 | — | A / B |
| `gland_dot_count` | 腺点数 | 近摄计数 | — | A |
| `spine_count` / `spine_length` | 刺数 / 刺长 | 计数 + 卡尺量刺长 | `ref_length` | A |
| `base_color` | 基色 | 采集台照片 + 标准色卡校正 | — | A |
| `gradient_axis` / `gradient_strength` | 渐变 | 沿轴取多点色样 | — | A |
| `roughness` | 粗糙度 | 反射光高光形态判读 | — | A / C |

### 7.3 刺 / 卷须 / 地下器官采集清单

| 器官 | 采什么 | 怎么测 | 典型等级 |
|---|---|---|---|
| `thorn` | 刺长 / 基宽 / 形态 / 位置 / 是否木质化 | 卡尺量刺长与基宽；显微判读刺基组织；观察刺着生位置 | A |
| `tendril` | 卷须长 / 圈数 / 卷曲方向 / 分叉 | 侧视照片数圈；观察手性（顺 / 逆时针） | A |
| `bulb` / `corm` / `tuber` | 形状 / 尺寸 / 鳞片排列 / 芽眼数 | 挖取测量（破坏性）；观察鳞片排列方式 | A |

### 7.4 自建标准采集台（最小配置）

| 项 | 要求 |
|---|---|
| 光源 | 均匀柔和漫射光 |
| 背景 | 纯黑 `#000000`（Class-A） |
| 参照物 | 标准色卡 + 毫米比例尺 |
| 视角 | 茎**不做 Class-A 贴图**；若需剪影图用正侧视，无透视倾斜 |
| 朝向 | 全部统一（`apex_up`：节下端朝下） |
| 分辨率 | 2048×2048 |
| 禁止 | 文字、编号、标签、水印、品牌标识；卡通化 / 奇幻配色 / 虚构植物 |

---

## 8. 术语映射

> **来源**：`01-organ-taxonomy.md` §8 术语映射表（148 条，全项目枚举的权威语义来源）。
> **规则**（T-01）：任何枚举值必须能在 §8 找到条目。

### 8.1 茎的横截面（`01` §8.11 / `stem_cross_section` 词表）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 圆柱形 | terete | `geometry.cross_section: terete` | — |
| 三棱形 | trigonous | `geometry.cross_section: trigonous` | — |
| 四棱形 | quadrangular | `geometry.cross_section: quadrangular` | — |
| 多棱形 | angular | `geometry.cross_section: angular` | 棱数 = `rib_count` |
| 有槽 | grooved | `geometry.cross_section: grooved` | 槽数 = `rib_count` |

### 8.2 茎的生长姿态（`01` §8.11 / `stem_habit` / `stem_orientation` 词表）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 直立 | erect | `geometry.habit: erect` | — |
| 斜升 | ascending | `geometry.habit: ascending` | — |
| 平卧 | prostrate | `geometry.habit: prostrate` | — |
| 匍匐 | creeping | `geometry.habit: creeping` | — |
| 攀援 | climbing | `geometry.habit: climbing` | — |
| 缠绕 | twining | `geometry.habit: twining` | — |
| 匍匐（另一词表） | decumbent | `stem_habit: decumbent` | **已入 schema v1.0**（schema 的 `geometry.habit` 未取此值） |
| 攀援（另一词表） | scandent | `stem_habit: scandent` | **已入 schema v1.0** |

### 8.3 分枝模式（`01` §8.11 / `branching_pattern` 词表）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 单轴分枝 | monopodial | `geometry.branching_pattern: monopodial` | — |
| 合轴分枝 | sympodial | `geometry.branching_pattern: sympodial` | — |
| 二叉分枝 | dichotomous | `geometry.branching_pattern: dichotomous` | — |
| 轮生分枝 | whorled | `geometry.branching_pattern: whorled` | — |
| 塔形 | fastigiate | `geometry.branching_pattern: fastigiate` | — |

### 8.4 茎表面（`stem_surface` 词表，9 值 · 状态 `pending_01`）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 平滑 | smooth | `surface.stem_surface: smooth` | — |
| 具棱 | ribbed | `surface.stem_surface: ribbed` | — |
| 龟裂 | fissured | `surface.stem_surface: fissured` | — |
| 具腺点 | glandular_dotted | `surface.stem_surface: glandular_dotted` | — |
| 无毛 | glabrous | `surface.stem_surface: glabrous` | — |
| 被毛 | pubescent | `surface.stem_surface: pubescent` | — |
| 具刺 | spiny | `surface.stem_surface: spiny` | — |
| 蜡质 | waxy | `surface.stem_surface: waxy` | — |
| 膜质 | papery | `surface.stem_surface: papery` | — |

### 8.5 毛被（`01` §8.6 / `trichome_type` 词表）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 无毛 | glabrous | `surface.trichome_type: glabrous` | — |
| 被毛 | pubescent | `surface.trichome_type: pubescent` | — |
| 柔毛 | villous | `surface.trichome_type: villous` | 长软毛 |
| 绒毛 | tomentose | `surface.trichome_type: tomentose` | 密毡毛 |
| 腺毛 | glandular_hairy | `surface.trichome_type: glandular_hairy` | — |
| 糙毛 | hispid | `surface.trichome_type: hispid` | 硬毛 |
| 星状毛 | stellate | `surface.trichome_type: stellate` | — |
| 鳞片 | lepidote | `surface.trichome_type: lepidote` | — |

### 8.6 树皮与果皮纹理（`01` §8.9 / `surface_texture` 词表）

> `bark_texture` 当前是**自由字符串**；下表是 `surface_texture` 词表中可复用的取值。

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 光滑 | smooth | `surface_texture: smooth` | — |
| 网纹 | reticulate | `surface_texture: reticulate` | — |
| 具瘤 | tuberculate | `surface_texture: tuberculate` | — |
| 具疣 | verrucose | `surface_texture: verrucose` | — |
| 具棱 | ribbed | `surface_texture: ribbed` | — |
| 条纹状 | striate | `surface_texture: striate` | 树皮纵纹 |
| 皱缩 | rugose | `surface_texture: rugose` | — |

### 8.7 着生模式（`01` §5.5 / `attachment_type` 词表）

| code | 中文 | 适用 | 说明 |
|---|---|---|---|
| `alternate` | 互生 | 叶 | 茎上逐个交错 |
| `opposite` | 对生 | 叶 | 同一节上成对 |
| `decussate` | 交互对生 | 叶 | 对生且相邻轮旋转 90° |
| `whorl` | 轮生 | 叶、花被 | 每一轮一层 |
| `basal` | 基生 | 叶 | 全部从基部丛生 |
| `sheathing` | 鞘状 | 苞片 / 叶 | 基部抱茎 |
| `adnate` | 贴生 | 苞片 | 与茎表面贴合 |
| `superposed` | 重叠 | 苞片 | 一层压一层 |
| `radial_ring` | 辐射轮生 | 花被、雄蕊 | 绕轴等角分布 |
| `terminal` / `axillary` | 顶生 / 腋生 | 花序 | 枝顶 / 叶腋 |

### 8.8 本文档引入的术语（不在 `01` §8，需 architect 补入）

| 本文档用到的术语 | 拟用 code | 状态 |
|---|---|---|
| 芽形 | `bud_shape` | **已入 schema v1.0（枚举）** |
| 芽序 | `bud_arrangement` | **已入 schema v1.0（枚举）** |
| 刺形态（直 / 弯 / 钩 / 反曲 / 扁） | `spine_shape` | **已入 schema v1.0（枚举）** |
| 刺着生位置 | `spine_position` | **已入 schema v1.0（枚举）** |
| 卷曲方向 | `tendril_coil_direction` | **已入 schema v1.0（枚举）** |
| 鳞茎形状 | `bulb_shape` | **已入 schema v1.0（枚举）** |
| 鳞片排列 | `scale_arrangement` | **已入 schema v1.0（枚举）** |
| 球茎形状 | `corm_shape` | **已入 schema v1.0（枚举）** |
| 块茎形状 | `tuber_shape` | **已入 schema v1.0（枚举）** |
| 节痕（叶痕 / 托叶痕）形态 | — | **已入 schema v1.0**（当前只有 `has_nodes` / `node_ring_count`） |
| 年轮（数量 / 宽度） | `ring_count` / `ring_width_ratio` | **已入 schema v1.0** |
| 木栓化（周皮） | — | **已入 schema v1.0**（当前由 `stem_surface: papery` / `bark_texture` 间接表达） |

---

## 9. 与既有内容的对接

### 9.1 与既有 petal 体系的对接

| 既有资产 | 本体系位置 | 迁移动作 |
|---|---|---|
| `petal-procedural-parameter-system.md` v0.4 §6（模块 D 表面） | §3.2 | 字段名一致；茎**无** `epidermal_cell` 的薄片语义但字段保留 |
| 同上 §7（模块 E 色彩） | §3.3 | **完全同构**，零改动 |
| 同上 §10（模块 H 材质） | §3.4.2 | **完全同构**，零改动 |
| 同上 §9（模块 G 形变） | §3.4.1 | 同构；茎的 `cup_shape` 语义弱 |
| `petal-texture-production-standard.md` v1.2 §1 硬规格 | `00` §9.1 | 继承；但茎不做 Class-A |
| 同上 §2.3 黑名单 B-1…B-4 | `01` §10.3 | 转化为结构性建模限制；茎系无对应黑名单项 |

### 9.2 与 TF3（JSON Schema）的对接

| 本文档内容 | schema 落点 | 状态 |
|---|---|---|
| §3.1–§3.5 茎 / 枝 | `schemas/stem.schema.json` | **已落**（geometry 32 / surface 14 / color 15 / deformation 8 / material 12 / attachment 8 / assembly 13 / absolute 5） |
| §3.6 刺 | `stem.schema.json` 的 `geometry.spine_*` + `surface.spine_*` | **部分已落**（`spine_count` / `spine_length` 已落；`spine_lignified` / `spine_position` / `spine_shape` 待补） |
| §3.7 卷须 | `stem.schema.json` 的 `geometry.tendril_*` | **部分已落**（`tendril_count` 待补；`tendril_coil_*` 待补） |
| §3.8 地下器官 | `stem.schema.json` | **部分已落**（公共模块已落；专有字段待补） |
| `assembly.whorls` | `stem.schema.json` | **已入 schema v1.0** |
| `geometry.symmetry` 5 值 | `stem.schema.json` | **已入 schema v1.0** |

### 9.3 与 TF4（数据库 / 模板）的对接

| 对象 | 落点 | 键 |
|---|---|---|
| 茎 / 枝参数档案 | `templates/stem.template.json` | `organ_code` |
| 刺 / 卷须档案 | 同一模板的 `organ_code` 取 `thorn` / `tendril` | — |
| 枚举词表 | 查找表 + CHECK 约束 | `stem_cross_section` / `stem_habit` / `stem_orientation` / `stem_surface` / `branching_pattern` / `trichome_type` |
| 置信度 / 证据 | 独立列 / 独立表 | `confidence` / `field` 路径 |

### 9.4 本文档的 TODO 清单（待入 schema / 待入词表）

> **这是给 TF3 / architect 的对齐清单。** 全部条目当前在 `schemas/` 中**不存在**，不得当作既有字段使用。

#### A. 待入 schema（字段）

| # | 字段路径 | 所属 | 优先级 | 依据 |
|---|---|---|---|---|
| A-1 | `geometry.node_*`（叶痕 / 托叶痕形态 / 环纹宽度） | `stem` / `branch` | 中 | 节痕是**枝上叶序的定位标志**，当前只有 `has_nodes` / `node_ring_count` |
| A-2 | `geometry.habit` 追加 `decumbent` / `scandent` | `stem` | 低 | `stem_habit` 词表已含这 2 值；`stem_orientation` 词表是另一套 6 值 |
| A-3 | `geometry.bud_shape` | `stem` | 中 | `01` §3.2 要求芽有独立 code 级别的参数 |
| A-4 | `geometry.bud_arrangement`（芽序） | `stem` | 中 | `01` §3.2「芽（芽鳞 / 芽形 / 芽序）」明确要求 |
| A-5 | `geometry.spine_lignified` | `thorn` / `stem` | 中 | `01` §3.2「刺（位置 / 形态 / 基部是否木质化）」明确要求 |
| A-6 | `geometry.spine_position` | `thorn` / `stem` | 中 | 同上 |
| A-7 | `geometry.tendril_count` / `tendril_length` / `tendril_coil_direction` / `tendril_coil_count` / `tendril_coil_radius` / `tendril_coil_tightness` / `tendril_branch_count` / `tendril_branch_angle_deg` / `tendril_diameter` | `tendril` | **高** | `01` §3.2「卷须（卷曲方向 / 分叉 / 长度）」明确要求；`tendril` 是独立 code 但当前**没有任何专有字段** |
| A-8 | `geometry.ring_count` / `ring_width_ratio` | `stem` | 中 | `01` §3.2「年轮」明确要求 |
| A-9 | `surface.stem_surface` 收窄为 `stem_surface` 9 值枚举 | `stem` | 中 | 当前是自由字符串；词表已存在（`pending_01`） |
| A-10 | `surface.bark_texture` 收窄为 `surface_texture` 10 值枚举 | `stem` | 中 | 当前是自由字符串；词表已存在（`surface_texture`） |
| A-11 | `attachment.attachment_type` 收窄为 `attachment_type` 14 值枚举 | `stem` | 中 | 当前是自由字符串 |
| A-12 | `geometry.spine_shape` | `thorn` | **高** | 刺形态是**一级辨识特征**（钩刺 vs 直刺 vs 扁刺） |
| A-13 | `geometry.tendril_coil_direction` | `tendril` | **高** | 卷曲手性是攀援方向的关键 |
| A-14 | `geometry.tendril_coil_count` / `tendril_coil_radius` / `tendril_coil_tightness` | `tendril` | **高** | 圈数 / 圈径 / 紧密度是卷须形态的三个独立量 |
| A-15 | `geometry.bulb_shape` / `scale_count` / `scale_arrangement` | `bulb` | 中 | `01` §3.2「鳞茎」是独立 code |
| A-16 | `geometry.scale_arrangement` 词表 | `bulb` | 中 | 覆瓦 / 交互对生 / 螺旋 |
| A-17 | `geometry.corm_shape` | `corm` | 中 | `01` §3.2「球茎」是独立 code |
| A-18 | `geometry.tuber_shape` / `eye_count` | `tuber` | 中 | `01` §3.2「块茎」是独立 code；芽眼是块茎的特征 |
| A-19 | `geometry.has_tendrils` | `stem` | 低 | 与 `tendril_count` 配套的布尔开关 |
| A-20 | `geometry.woodiness`（茎的木质化程度） | `stem` | 低 | 当前由 `whole_plant.geometry.lignification` 表达；单茎档案需要时可引用 |

#### B. 待入词表（枚举值）

| # | 词表 | 拟新增 / 变更 | 依据 |
|---|---|---|---|
| B-1 | `stem_surface` | 状态 `pending_01` → `confirmed` | `schemas/enums/stem_surface.json`；术语已在 `01` §8.6 / §8.11 有对应 |
| B-2 | `stem_habit` | 状态 `pending_01` → `confirmed`；并与 `stem_orientation`（6 值）统一 | 两个词表描述同一概念却不同名 → 违反 `00` §12.3「禁止同义 code」 |
| B-3 | `bud_shape` | 新词表：`ovoid` / `conical` / `globose` / `cylindrical` / `acuminate` | 本文档 §3.1.6 |
| B-4 | `bud_arrangement` | 新词表：`alternate` / `opposite` / `whorled` / `superposed` | 本文档 §3.1.6；`superposed` 已在 `attachment_type` 中 |
| B-5 | `spine_shape` | 新词表：`straight` / `curved` / `hooked` / `recurved` / `flat` | 本文档 §3.6 |
| B-6 | `spine_position` | 新词表：`node` / `internode` / `scattered` | 本文档 §3.6 |
| B-7 | `tendril_coil_direction` | 新词表：`clockwise` / `counterclockwise` / `none` | 本文档 §3.7 |
| B-8 | `bulb_shape` | 新词表：`ovoid` / `globose` / `elongate` / `compressed` | 本文档 §3.8 |
| B-9 | `scale_arrangement` | 新词表：`imbricate` / `decussate` / `spiral` | 本文档 §3.8 |
| B-10 | `corm_shape` | 新词表：`globose` / `ovoid` / `flattened` | 本文档 §3.8 |
| B-11 | `tuber_shape` | 新词表：`globose` / `ovoid` / `elongate` / `irregular` | 本文档 §3.8 |
| B-12 | `node_trace`（节痕形态） | 新词表：`collar` / `ridge` / `scar` / `annular` | 本文档 §8.8 |
| B-13 | `woodiness` | 新词表：`herbaceous` / `semi_woody` / `woody` | `01` §7.1 已有 `lignification` 三值，需统一命名 |
| B-14 | `tendril_coil_*` 的量纲说明 | 圈数 / 圈径 / 紧密度的定义写入词表 `program_hint` | 本文档 §3.7 |

### 9.5 稳定引用编号（供 TF3 / TF4 交叉引用）

| 编号 | 含义 |
|---|---|
| **§3.1.1** | 轴向与直径参数 |
| **§3.1.2** | 横截面与棱参数 |
| **§3.1.3** | 节间与节点参数 |
| **§3.1.4** | 分枝参数 |
| **§3.1.5** | 朝向参数 |
| **§3.1.6** | 芽参数 |
| **§3.1.7** | 卷须与刺参数（茎侧） |
| **§3.1.8** | 年轮参数 |
| **§3.2** | 茎表面参数 |
| **§3.3** | 色彩参数 |
| **§3.4.1** / **§3.4.2** | 形变 / 材质参数 |
| **§3.5** | attachment / assembly / absolute |
| **§3.6** / **§3.7** / **§3.8** | 刺 / 卷须 / 地下器官参数表 |
| **§4.1** | 生成流程（轴扫掠七阶段） |
| **§4.3** | 装配流程与分枝拓扑 |
| **§5.2** | 逐字段降级表 |
| **§6.3** | schema default 清单 |
| **§6.5** | 茎 / 枝的辨识优先级 |
| **§7.2** / **§7.3** | 茎 / 枝逐字段采集清单 / 刺卷须采集清单 |
| **表 30-1** | 茎系统器官 code 与建模级别 |
| **表 30-2** | 模块适用性 |
| **表 30-3** | 坐标系与原点 |
| **表 30-4** | 朝向与正背面 |
| **表 30-5** | 茎的模块构成 |
| **表 30-6** | 茎的九个结构维度落点 |
| **表 30-7** | 输出通道 |
| **表 30-8** | 分枝拓扑规则 |
| **表 30-9** | 逐字段降级表 |
| **表 30-10** | schema default 清单 |
| **表 30-11** | 采集方法与等级 |
| **表 30-12** | 茎 / 枝逐字段采集清单 |
| **表 30-13** | 刺 / 卷须 / 地下器官采集清单 |
| **表 30-14** | 采集台配置 |
| **表 30-15** | 术语映射 |
| **表 30-16** | 与既有 petal 体系的对接 |
| **表 30-17** | 与 TF3 的对接 |
| **表 30-18** | 与 TF4 的对接 |
| **表 30-19** | TODO 清单 · 待入 schema |
| **表 30-20** | TODO 清单 · 待入词表 |

---

## 附录 · 参数数量统计（本器官）

| 分组 | 字段数 |
|---|---|
| `geometry`（轴向直径 6 + 截面棱 5 + 节间节点 4 + 分枝 4 + 朝向 3 + 芽 4 + 卷须刺 6 + 年轮 2 + 通用 12） | 46（全部已入 schema） |
| `surface` | 14 |
| `color` | 15 |
| `deformation` | 8 |
| `material` | 12 |
| `attachment` | 8 |
| `assembly`（含 `whorls`） | 13 |
| `absolute` | 5 |
| `meta` / `species` / `evidence` | 12 / 12 / — |
| **本器官合计** | **133**（已落 schema 117 + TODO 16） |

> 统计口径：按 `schemas/stem.schema.json` 的字段路径计。`meta` / `species` 与其它器官共用。

---

**—— 文档结束 ——**

*本文档为 TF2 交付物。字段名与枚举值以 `schemas/stem.schema.json` 实际内容为准；本文标「已入 schema v1.0 / 已入词表」的条目已在 `schemas/` 中落地实现，可直接引用；后续变更走 `docs/00-meta-conventions.md` §15 流程。*


## 茎的弯曲：向性（tropism）+ 自然噪声（2026-11-07 新增）

振东：「调研一下茎的弯曲算法，给我引入植物学意义上的弯曲方法。同时引入噪声种子，
每次生成都不一样，避免每次生成的茎都相同，但变化要符合植物学已有特点，不可以太离谱。」

**调研结论（采用的成熟模型）**：植物茎的三维走向 = 沿轴累积的**曲率向量**，其来源是三组
向性（tropism）项 + 自然不直：
1. **向重力性 gravitropism**：茎在近水平/斜生时向下弯（向地向量投影到法平面）；
2. **向光性 phototropism**：把偏离竖直的部分拉向上方（光向量投影到法平面）；
3. **固有弯曲 / 回旋转头（circumnutation）**：不是完全笔直，低频、小幅的自然摆动；
4. 既有 `curvature` / `curvature_direction_deg` 仍作为**种级固有弧弯**保留（解析圆弧）。
实现即「direction = normalize(direction + κ·ds)」逐步积分（Prusinkiewicz 的 tropism-based
生长模型 / L-system 里的向性机制），每步把曲率向量投影到切线的**法平面**，不会拉长/翻折轴。

**数据层参数**（`schemas/_param_defaults.json`，全可调，不写死）：

| 参数 | 默认 | 口径 |
|---|---|---|
| `stem.tropism.gravity_total_deg` | 6.0 | 整段的向重力总弯角（非直立茎才生效；直立时重力投影≈0） |
| `stem.tropism.light_total_deg` | 3.0 | 整段的向光性总弯角（把倾斜部分往竖直拉） |
| `stem.tropism.noise_deg` | 3.0 | 自然不直的总噪声幅度（±，1/f 低频谱） |
| `stem.tropism.noise_wavelength` | 0.45 | 噪声波长（相对茎长，2 波为主） |
| `stem.tropism.noise_octaves` | 2 | 噪声八度数（低频为主，符合植物自然弯曲） |
| `stem.tropism.max_total_turn_deg` | 40.0 | 总转角上限（防止离谱形态） |

**噪声种子**：相位由 `StemParams.global_seed` 派生（`rng.sub_rng(seed, "stem.tropism")`）⇒
**同 seed 完全可复现**；web 每次页面加载在 URL 里生成随机 `seed`（`?seed=123` 可定格），
所以「每次生成的茎都不同」，但幅度被 `noise_deg` / `max_total_turn_deg` 夹住。

**实测（`/api/stem`，tulip 茎 400mm；横向 = 顶端相对基部最大横向偏移）**：

| seed | 高 | 横向 | 横向/高 |
|---|---|---|---|
| 1 | 400.0 mm | 17.0 mm | 4.24% |
| 2 | 400.0 mm | 13.9 mm | 3.47% |
| 3 | 400.0 mm | 16.2 mm | 4.04% |
| 4 | 400.0 mm | 17.0 mm | 4.25% |

⇒ 每次不同（±0.4%H），但都在 **3–5% 株高** 的植物学合理范围（真实草本茎轻微弯曲，不会像软件随机数那样乱甩）。
花梗（nelumbo_flower，900mm）同样 3.5–4.0%H。

**顺带修掉的三个静默 bug**：
1. **茎 tab 不读 preset**（`generate_stem` 漏了 `_load_preset`）⇒ 茎 tab 一直用默认值（200mm 茎）而不是 preset 的 400/900mm；
2. **节点位置未覆盖轴顶** ⇒ 采样只到 u=1/3，900mm 花梗被静默截成 300mm（`_sample_u` 已补轴顶节 + 下游统一用 `mesh._uu`）；
3. 请求 `seed` 没传给 `StemParams.global_seed` ⇒ 茎细节永远相同（已在 `_apply_stem` 补传）。

## 茎-叶着生站密度（2026-11-08 新增）

`host_stations(stem_params, branch_info, leaf_spacing_mm=None)` 的侧枝段：
- 站数 `n = clip(round(枝长 / 叶间距), min_stations, max_stations)`；
- 叶间距缺省 = 主干 `internode_length × ref_length_mm × branch_leaf_spacing_gain`；
- 沿枝 `start_frac → end_frac` 均匀铺站；
- 系数：`stem.coef.branch_leaf_{min_stations,max_stations,start_frac,end_frac,spacing_gain}`（数据层）。

**影响面**：所有带侧枝的物种（乔木/灌木/竹）叶片数与花着生站都会增加；
改后必须重跑 `leaf_check` / `stem_check` / `param_driven` / 受影响 preset 的 `plant_check`，
并重录一次 `snap_geo`（若整株几何算进去）。山茶实测：站点 414→**1974**、叶 830→**1975**、叶密度 **25.2 片/m**。


## 树冠形态：裸干段与圆锥冠（2026-11-08）

| 参数 | 语义 | 默认 | 取值带 |
|---|---|---|---|
| `assembly.start_ratio` | 分枝/着叶起始高度比例（0=基部即出枝；0.35=下部 35% 为裸干） | 0.0 | 0–0.95 |
| `assembly.length_taper` | 侧枝长沿主轴递减（0=等长；0.45=顶端枝长≈55% ⇒ 圆锥冠） | 0.0 | 0–1.0 |

两者默认 0 ⇒ **既有物种几何逐字节不变**（snap_geo 只报 stem 基线差异，见 docs/158 P-07，与本次改动无关）。
银杏（`presets/ginkgo_biloba.json`）取 `0.32 / 0.45`：叶从 919 mm 起、冠半径 512→432 mm 逐层收窄。

## 骨架整形族（2026-11-21 新增，6 开关 + 3 档案键）

作用：让"分枝角/枝长/顶端优势/主枝带宽/下垂"变成**可配的骨架整形手柄**，不再只能靠 `crown_form` 反解一档高度。
全部默认中性（`-1 / 0 / false`）⇒ 既有物种几何逐字节不变（桃 v27 实测 2074 mm / 2050 叶未变）。

| 键 | 模块 | 语义 | 默认 | 取值带 | 备注 |
|---|---|---|---|---|---|
| `crown_profile` | `geometry` | 是否启用冠形档案（按 `crown_form` 铺整套骨架梯度） | `false` | 布尔 | 打开且 `crown_form=none` ⇒ 空转（INV-13 报 FAIL）；preset 显式值优先于档案 |
| `limb_len_ratio` | `assembly` | 一级主枝长度 = `ref_length_mm × 该值`（按株高给，不按主干长） | `0.0` | 0–1.2 | `>0` 时跳过 `crown_calib` 反解（`crown_height_ratio` 不再参与）；短干长枝靠它 |
| `scaffold_band` | `assembly` | 主枝带：一级枝只从 `[start_ratio, start_ratio+band]` 窗口出生 | `0.0` | 0–1.0 | `0`=不限制；窄带+多 count ⇒ 基部一坨、中段拥挤 |
| `apex_damp_scale` | `assembly` | 顶端优势衰减倍率 | `-1.0` | -1 / 0–2 | `-1`=用数据层 coef；`0`=关闭 ⇒ 宽顶而非尖锥冠 |
| `apex_clearance_scale` | `assembly` | 侧枝不越主干顶端的净距倍率 | `-1.0` | -1 / ≥0 | `>0` 过大 ⇒ 细柱 + 干顶裸桩；`0` ⇒ 主枝可越顶（单枝跑飞风险） |
| `tilt_taper` | `assembly` | 张开角随着生高度渐变：`k = 1 + tilt_taper×(0.5−u)` | `0.0` | -1–1 | 负值=下部更平展；sympodial 与 monopodial 均生效 |
| `length_taper` | `assembly` | 侧枝长随高度递减（见上节） | `0.0` | 0–1 | `0.45` ⇒ 顶端枝 ≈55% 长 |
| `length_peak_u` | `assembly` | 最长枝出现在哪个高度（钟形梯度） | `0.0` | 0–1 | `0`=底部最长（圆锥）；`0.42–0.45`=中部最长（卵圆/圆球） |
| `limb_droop_deg` | `assembly` | 普通侧枝世界系下垂角（与 `leader_droop_deg` 分工：后者只管顶芽延长枝） | `0.0` | 0–180 | weeping 冠靠它；常数角会把最宽点推到 0.80–0.95 高度 |

**`radial_step_deg` 单枚递进（2026-11-21 修正）**：`count=1` 且显式把 `radial_step_deg` 调到 `<360`（如 137.5）时，`alternate` 芽序下**方位随节递进**
（`az0 + 节号×step`）；缺省 360 时与旧行为逐字节一致。用途：单枚侧枝的物种（合轴多干灌木）把主干四周均分，避免所有主枝同一方位（实测各向异性 1.9 → 1.05）。

**冠形档案**：`engine/stem/crown/data/crown_form_profile.json` 六个形态（`conical / columnar / ovoid / rounded / vase / weeping`）各给
`tilt_deg / tilt_taper / length_taper / length_peak_u / limb_len_ratio / apex_damp_scale / limb_droop_deg / droop_override_deg`。
档案只铺"空缺"：preset 值与 dataclass 缺省不同即视为人工指定，保留不动。
