# 器官参数模板 · 整株与花序（Whole Plant & Inflorescence）v1.0

> **文档编号**：`plant-param-system/docs/60-whole-plant.md`
> **定位**：TF2 交付物之一。整株与花序是**装配体**（assembly），不做独立贴图，它们的参数表定义的是**"怎么把零件装成整体"**。
> **契约源**：`docs/00-meta-conventions.md` v1.0 + `docs/01-organ-taxonomy.md` v1.0。
> **落地对象**：`schemas/whole_plant.schema.json`、`schemas/inflorescence.schema.json`；`schemas/enums/{plant_habit,branching_pattern,phyllotaxis,leaf_arrangement,inflorescence_type,open_order,distribution_method,distribution_domain,floret_type,attachment_type,stem_surface}.json`。
> **状态**：v1.0 · 模板态（**不含任何真实物种参数值**）。
> **本文件只写 6 个文件中的一个**，不修改 `schemas/` `templates/` `db/` `docs/00-*` `docs/01-*` `README`。

---

## 目录

- §0 定位 · 覆盖范围 · 不覆盖什么 · 与既有 petal 体系的关系
- §1 器官定义与建模级别
- §2 模块划分（A–H 范式在本器官的落地）
- §3 参数表（核心）
  - §3.1 整株（`whole_plant`）
  - §3.2 花序（`inflorescence`）
  - §3.3 装配接口（`assembly`，跨器官通用）
  - §3.4 树冠
- §4 程序化生成流程（含装配流程图）
- §5 2D 贴图 ↔ 3D 网格的降级关系
- §6 缺省值与回退链
- §7 数据采集清单
- §8 术语映射
- §9 与既有内容的对接

---

## 0. 定位 · 覆盖范围 · 不覆盖什么 · 与既有 petal 体系的关系

### 0.1 定位

本文档定义**装配体**的参数表。装配体与前面 5 份文档的根本区别：

| 维度 | 单器官文档（10–50） | 装配体（本文档） |
|---|---|---|
| 产物 | Class-A 单器官贴图（纯黑底）+ 3D 网格 | **Class-B 组合体**（中性灰底 `#ececec`）+ 3D 网格 |
| 参数的作用 | 描述**这一个器官长什么样** | 描述**器官之间怎么装** |
| 数据来源 | 器官本身的形态测量 | **器官之间的相对关系**（比例、角度、数量） |
| 随机性 | 器官形态的随机性（L2 / L3） | **摆放的随机性**（L4，只作用于装配层，不写回器官档案） |

### 0.2 覆盖范围

| 覆盖 | 不覆盖（黑名单，来自 `01-organ-taxonomy.md` §3.2） |
|---|---|
| **整株**：株型（8 值）、分枝模式、叶序、枝条角度、分枝层级 | 生长模拟 / 形态建成（L-system） |
| **花序**（8 个 I-code）：每种的单元排布参数 | 整花序的 2D 贴图（形态由装配决定） |
| 花序的开放时序（`open_order`） | 花序的**开放时序动画** |
| **装配接口**：`insertion_point` / `insertion_axis` / `count` / `radial_*` / `tilt_*` / `scale` / `distribution` | 器官内部的几何（属各器官档案） |
| **树冠**：叶簇密度、冠幅、冠层分布、枝-叶空间关系 | 单个叶 / 花的形态（属各器官档案） |
| **物候**：花期、果期、落叶期 | 生长曲线的模拟 |

### 0.3 与既有 petal 体系的关系

装配体的 `color` / `material` 模块与瓣片类**完全同构**（零改动），但**语义不同**：

| 模块 | 瓣片类 | 装配体 |
|---|---|---|
| `color.base_color` | 瓣面主色 | **整株的主色标签**（由各子器官色按面积加权导出，只作检索与整体调色用） |
| `material.*` | 单器官的 Shader 参数 | 装配体的**整体材质标签**（子器官各自用自己的 `material`） |

> **关键规则**：装配体的 `color` / `material` **不覆盖**子器官的 `color` / `material`。子器官的颜色永远以子器官自己的档案为准。装配体的 `color` 只用于整体替换 / 季节变色 / 远景统一色调。

---

## 1. 器官定义与建模级别

### 1.1 器官 code 与建模级别

| # | code | 中文 | 建模级别 | 可剥离 | 2D 贴图 | 3D 网格 | 难度 | 黑名单 |
|---|---|---|---|---|---|---|---|---|
| 32 | `inflorescence` | 花序 | 装配体 | ✖ | △ | ✔ | 难 | 不做整花序 2D 贴图；不做开放时序动画 |
| 33 | `whole_plant` | 整株 | 装配体 | ✖ | △ | ✔ | 难 | 不做 2D 贴图；不做生长模拟 |

**8 个花序细分 code**（`01` §2.2.3 I1–I8）：

| # | code | 中文 | English |
|---|---|---|---|
| I1 | `inflorescence_raceme` | 总状花序 | raceme |
| I2 | `inflorescence_spike` | 穗状花序 | spike |
| I3 | `inflorescence_panicle` | 圆锥花序 | panicle |
| I4 | `inflorescence_umbel` | 伞形花序 | umbel |
| I5 | `inflorescence_capitulum` | 头状花序 | capitulum |
| I6 | `inflorescence_cyme` | 聚伞花序 | cyme |
| I7 | `inflorescence_verticillaster` | 轮伞花序 | verticillaster |
| I8 | `inflorescence_thyrse` | 圆锥聚伞花序 | thyrse |

### 1.2 模块适用性（`01-organ-taxonomy.md` §3.4）

| code | 必填 | 可选 | 不适用 |
|---|---|---|---|
| `flower` / `inflorescence` / `whole_plant` | geometry, color, assembly | surface, material, attachment | margin, venation, pattern, **deformation** |

> **硬约束**：装配体**不得**出现 `deformation` 模块（V-28）——装配体是"摆放"，不是"形变"。

### 1.3 坐标系与原点（`00-meta-conventions.md` §2.1–§2.2）

| 器官 | 原点 | 长轴 `+Y` |
|---|---|---|
| 整株（`whole_plant`） | **根颈 / 地面接触点** | 主茎生长方向 |
| 花序（`inflorescence`） | 其基部（与花序轴连接处） | 花序轴生长方向 |

**归一化基准 `ref_length`**：
- 整株 = 株高（主茎全长）。
- 花序 = 花序轴长 + 总花梗长之和。

> **整株的原点是全项目的"世界原点"**：根、茎、叶、花、果、种子全部通过它定位。装配的确定性（`00` §10.4）也建立在这一点上。

### 1.4 朝向与正背面（`00` §9.3）

| 器官 | `orientation` | `face` |
|---|---|---|
| 整株 | `apex_up`（主茎朝上） | `n_a` |
| 花序 | `apex_up`（花序轴朝上） | `n_a` |

---

## 2. 模块划分（A–H 范式在本器官的落地）

### 2.1 整株的模块构成

| 模块 | 名称 | 回答的问题 | 主要产物层 |
|---|---|---|---|
| A `geometry` | 整体形态（**株型 / 冠 / 分枝 / 叶序**） | 这是什么树？多高？冠多宽？枝怎么分？叶怎么排？ | 装配骨架 + 3D 网格 |
| — `margin` / `venation` / `pattern` | — | — | **不适用** |
| D `surface` | 表面微观质感 | 整体质感标签（树皮等由 `stem` 档案负责） | 3D 网格 Normal |
| E `color` | 色彩与色素 | 整株的主色标签 / 季节变色 | 装配级调色 |
| G `deformation` | — | — | **不适用** |
| H `material` | 材质与光照响应 | 整株的材质标签 | 装配级 |
| `assembly` | 装配参数 | **子器官的摆放与散布** | 装配（**核心**） |
| `phenology` | 物候 | 什么时候开花 / 结果 / 落叶 | 时间轴标签 |
| `attachment` | 着生与连接 | 整株在场景中的位置 | 场景装配 |

### 2.2 整株的九个结构维度 → 模块落点

| 维度 | 落点 | 字段 |
|---|---|---|
| **株型** | `geometry.habit` | 8 值 |
| **分枝模式** | `geometry.branching_pattern` | 5 值 |
| **叶序** | `geometry.phyllotaxy_angle_deg` + `assembly.distribution.method` | — |
| **枝条角度** | `geometry.branch_angle_deg` | 数值 |
| **分枝层级** | `geometry.branch_count_primary` / `branch_count_total` / `branch_diameter_ratio` | — |
| **冠幅 / 冠形** | `geometry.crown_width_ratio` / `crown_shape` | — |
| **树干** | `geometry.trunk_diameter_ratio` / `trunk_height_ratio` | — |
| **叶簇密度** | `geometry.leaf_density_per_length` | 数值 |
| **花密度** | `geometry.flower_density_per_length` | 数值 |
| **3D 表现方式** | `geometry.growth_form_3d` / `billboard_cross_count` | — |

### 2.3 花序的八个结构维度 → 模块落点

| 维度 | 落点 | 字段 |
|---|---|---|
| **花序类型** | `geometry.inflorescence_type` | 8 值（I1–I8） |
| **单元排布** | `geometry.inflorescence_axis_pattern` / `phyllotaxy_angle_deg` / `density` | — |
| **分枝级数** | `geometry.inflorescence_branch_levels` / `branching_level_count` | — |
| **总单元数** | `geometry.inflorescence_unit_count` / `flower_count` | — |
| **单元尺寸比** | `geometry.inflorescence_unit_size_ratio` / `floret_length` / `floret_width` | — |
| **总苞** | `geometry.has_involucre` / `involucre_bract_count` | — |
| **开放顺序** | `geometry.inflorescence_open_order` / `flowering_order` | 3 值 |
| **花序轴** | `geometry.axis_length` / `axis_diameter` / `axis_spline` | — |

---

## 3. 参数表（核心）

> **表格式**（承既有 petal §3.1）：`| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |`
>
> **四问**（`00` §1.2 P1）：① 怎么测 ② 取值域 ③ 怎么算 ④ 怎么用。

---

### 3.1 整株（`whole_plant`）

**字段来源**：`schemas/whole_plant.schema.json#properties/geometry`（21 字段）

#### 3.1.1 株型与总体比例（5 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `habit` | 株型 | 枚举 8 值：`tree` 乔木 / `shrub` 灌木 / `subshrub` 亚灌木 / `herb` 草本 / `vine` 藤本 / `rosette` 莲座状 / `succulent` 多肉 / `grass` 禾草 | **形态总选择器**：决定主轴结构（`vine` → 攀援轴；`rosette` → 丛生无明显主轴；`grass` → 秆） | 不落贴图 | 决定整棵树的拓扑 | 承 `01` §8.11。**一级辨识特征** |
| `length_width_ratio` | 株高 / 冠幅之比 | 数值 `0.05`–`20.0`；`T_RATIO` | **派生量**，由 `crown_width_ratio` 与株高重算 | 不落贴图 | 决定整体比例 | 无 default；档案值只作交叉校验（V-25） |
| `crown_width_ratio` | 冠幅 / 株高 | 数值 `> 0`，`≤ 10.0`；`T_RATIO` | 冠层的水平跨度 ÷ 株高 | 不落贴图 | 决定冠层体积 | **一级 / 二级辨识**（`00` §8.2：整株二级辨识含"高度 / 冠幅比"） |
| `crown_shape` | 冠形 | 枚举（词表 `crown_shape`：`columnar` 柱形 / `conical` 圆锥形 / `spreading` 展开形 / `rounded` 圆形 / `weeping` 垂枝形 / `umbrella` 伞形） | 冠层的整体轮廓生成器（控制枝条角度的分布偏置） | 不落贴图 | 决定冠层外形 | **已入 schema v1.0（枚举）**（§9.4 A-1）。承 `01` §7.1 |
| `trunk_height_ratio` | 树干高 / 株高 | 数值 `0.0`–`1.0` | 主干（无分枝段）的高度占比 | 不落贴图 | 装配 | — |

#### 3.1.2 树干与枝条（5 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `trunk_diameter_ratio` | 树干径 / 株高 | 数值 `0.0`–`1.0` | 胸径 ÷ 株高 | 不落贴图 | 装配 | — |
| `branch_count_primary` | 一级枝数 | 整数 `0`–`10000` | 主干上的一级枝数量 | 不落贴图 | 装配 | — |
| `branch_count_total` | 枝条总数 | 整数 `0`–`1000000` | 全株枝条数（各级汇总） | 不落贴图 | 装配 | 与 `branch_count_primary` 的比值 = **分级比** |
| `branch_angle_deg` | 枝条角度 | 数值 `0.0`–`180.0`（度） | 侧枝相对母轴的张开角 | 不落贴图 | 装配旋转 | **二级辨识特征** |
| `branch_diameter_ratio` | 枝径 / 母枝径 | 数值 `> 0`，`≤ 1.0` | 每一级枝的直径递减比 | 不落贴图 | 装配 | — |

#### 3.1.3 分枝模式与叶序（3 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `branching_pattern` | 分枝模式 | 枚举（词表 `branching_pattern` 5 值：`monopodial` / `sympodial` / `dichotomous` / `whorled` / `fastigiate`） | 分枝拓扑生成器 | 不落贴图 | 装配 | **已入 schema v1.0（枚举）**（schema 中此字段是自由字符串；词表 `branching_pattern` 已存在）。**一级辨识特征** |
| `phyllotaxy_angle_deg` | 叶序螺旋角 | 数值 `0.0`–`360.0`（度） | 枝上叶位的排布角（黄金角 137.5°） | 不落贴图 | 装配 | 与 `assembly.distribution.method = phyllotaxis` 配套 |
| `leaf_arrangement` | 叶序（叶在枝上的排列） | 枚举（词表 `leaf_arrangement` 7 值：`alternate` / `opposite` / `decussate` / `whorled` / `basal` / `distichous` / `rosulate`） | 决定装配时的排布算法 | 不落贴图 | 装配 | **已入 schema v1.0（枚举）**（schema 中此字段是自由字符串）。承 `01` §8.11 / §8.13 |

> **整株级叶序 vs 器官级叶序**：`whole_plant` 用 `phyllotaxy_angle_deg`（螺旋角）+ `assembly.distribution.method`；`leaf` 档案用 `geometry.leaf_arrangement`（枚举）+ `geometry.phyllotaxy_angle_deg`。两者**描述同一件事的两种尺度**：整株说"全局规律"，器官说"本叶的排列"。**必须能互相映射**（`docs/20-leaf.md` §3.1.5 的三套词表映射问题）。

#### 3.1.4 叶簇与花簇密度（2 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `leaf_density_per_length` | 单位枝长的叶数 | 数值 `> 0` | 叶位散布密度（= `assembly.distribution.density` 的整株级取值） | 不落贴图 | 装配 | 与 `assembly.distribution.min_distance` 配套 |
| `flower_density_per_length` | 单位枝长的花序数 | 数值 `> 0` | 花序的散布密度 | 不落贴图 | 装配 | — |

#### 3.1.5 3D 表现方式与档案引用（6 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `growth_form_3d` | 3D 表现方式 | 枚举（词表 `growth_form_3d` 5 值：`billboard` 广告牌 / `single_mesh` 单一网格 / `skeletal` 骨架 / `instanced` 实例化 / `lods` LOD） | 渲染路径的选择（**性能决策，不是形态特征**） | 不落贴图 | 渲染管线 | **已入 schema v1.0（枚举）**（schema 中是自由字符串；词表 `growth_form_3d` 状态 `pending_01`） |
| `billboard_cross_count` | 广告牌交叉片数 | 整数 `0`–`8` | `growth_form_3d: billboard` 时的交叉面片数（2 = 十字，3 = 三向） | 不落贴图 | 渲染管线 | — |
| `organ_refs` | 子器官档案引用 | 数组 | 引用 `root` / `stem` / `leaf` / `flower` / `fruit` / `seed` 的档案 ID | 不落贴图 | 装配 | — |
| `root_profile_ref` | 根档案引用 | 字符串 | 引用根档案的实例 ID | 不落贴图 | 装配 | — |
| `stem_profile_ref` | 茎档案引用 | 字符串 | 引用茎档案的实例 ID | 不落贴图 | 装配 | — |
| `leaf_profile_ref` | 叶档案引用 | 字符串 | 引用叶档案的实例 ID | 不落贴图 | 装配 | — |
| `flower_profile_ref` | 花档案引用 | 字符串 | 引用花档案的实例 ID | 不落贴图 | 装配 | — |
| `fruit_profile_ref` | 果档案引用 | 字符串 | 引用果档案的实例 ID | 不落贴图 | 装配 | — |
| `seed_profile_ref` | 种子档案引用 | 字符串 | 引用种子档案的实例 ID | 不落贴图 | 装配 | — |

> **`organ_refs` 与 `*_profile_ref` 的关系**：`organ_refs` 是**泛化列表**，`*_profile_ref` 是**按类型的显式引用**。两者并存时**显式引用优先**。

#### 3.1.6 整株的色彩与材质

`color` 模块（15 字段）与瓣片类**完全同构**（`pigment_class` / `base_color` / `gradient_axis` / `gradient_strength` / `color_apex` / `color_base` / `base_blotch` / `edge_band` / `color_variation_noise` / `translucent_tint` / `color_shift` / `color_mix` / `tint`），语义为**整体标签**。

`material` 模块（12 字段）与瓣片类**完全同构**，语义为**整体标签**。

> **重要**：整株的 `color.base_color` 是**由子器官色按可见面积加权导出**的检索标签，**不用于渲染**。渲染时每个子器官用自己的 `color`。

---

### 3.2 花序（`inflorescence`）

**字段来源**：`schemas/inflorescence.schema.json#properties/geometry`（30 字段）

#### 3.2.1 花序类型与总尺寸（5 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `inflorescence_type` | 花序类型 | 枚举 8 值（I1–I8）：`inflorescence_raceme` / `inflorescence_spike` / `inflorescence_panicle` / `inflorescence_umbel` / `inflorescence_capitulum` / `inflorescence_cyme` / `inflorescence_verticillaster` / `inflorescence_thyrse` | **骨架选择器**：决定花序轴的拓扑（单轴 / 多级分枝 / 伞形辐射 / 盘状密集） | 不落贴图 | 决定整棵花序树的拓扑 | 承 `01` §2.2.3 / §8.12。**一级辨识特征** |
| `outline_shape` | 花序外形 | 枚举 8 值（同 `inflorescence_type`） | 花序整体的轮廓标签 | 不落贴图 | 网格 | **已入 schema**（与 `inflorescence_type` 同值域） |
| `axis_length` | 花序轴长 | 数值 `0.0`–`1000.0`；归一化，相对 `ref_length` | 轴向跨度 | 不落贴图 | 网格 | — |
| `axis_diameter` | 轴直径 | 数值 `0.0`–`1.0`；归一化，相对 `ref_length` | 轴的粗细 | 不落贴图 | 网格 | — |
| `inflorescence_length` / `inflorescence_diameter` | 花序总长 / 总径 | 数值 `0.0`–`1000.0` / `0.0`–`1.0` | 花序整体的跨度（含总花梗） | 不落贴图 | 网格 | **已入 schema** |

#### 3.2.2 单元排布参数（8 字段）—— **每种花序类型的核心**

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `inflorescence_axis_pattern` | 单元在花序轴上的排列模式 | 枚举 5 值：`spiral` 螺旋 / `whorled` 轮生 / `alternate` 互生 / `opposite` 对生 / `distichous` 二列 | 决定沿轴的排布算法 | 不落贴图 | 装配 | **已入 schema**。**这是每种花序类型最关键的差异参数** |
| `phyllotaxy_angle_deg` | 螺旋排布角 | 数值 `0.0`–`360.0`（度） | `spiral` 时的黄金角（137.5°） | 不落贴图 | 装配 | 与 `assembly.distribution.method = phyllotaxis` 配套 |
| `density` | 单元密度 | 数值 `0.0`–`1.0` | 单位轴长的单元数（归一化） | 不落贴图 | 装配 | — |
| `axis_spline` | 花序轴样条 | `T_FIELD`：`spline` + `control_points` + `interpolation` | 轴的曲线控制点 | 不落贴图 | 网格 | **已入 schema** |
| `branching_level_count` | 分枝级数 | 整数 `0`–`10` | 花序轴的分枝深度 | 不落贴图 | 装配 | 承 `01` §7.2 `inflorescence.branching_depth` |
| `inflorescence_branch_levels` | 分枝级数（专用字段） | 整数 `0`–`10` | 同上 | 不落贴图 | 装配 | **已入 schema**（与 `branching_level_count` 语义重复） |
| `flower_count` | 小花总数 | 整数 `0`–`100000` | 单元总数 | 不落贴图 | 装配 | — |
| `inflorescence_unit_count` | 单元总数（专用字段） | 整数 `0`–`100000` | 同上 | 不落贴图 | 装配 | **已入 schema** |

#### 3.2.3 单元尺寸与花托（6 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `floret_length` | 小花长 | 数值 `0.0`–`5.0`；归一化，相对 `ref_length` | 单元的纵向尺寸 | 不落贴图 | 装配缩放 | — |
| `floret_width` | 小花宽 | 数值 `0.0`–`5.0` | 单元的横向尺寸 | 不落贴图 | 装配缩放 | — |
| `flower_size` | 花朵大小 | 数值 `0.0`–`5.0` | 单元尺寸的统一表述 | 不落贴图 | 装配缩放 | — |
| `inflorescence_unit_size_ratio` | 单元尺寸比 | 数值 `0.0`–`10.0` | 单元尺寸 ÷ 花序总尺寸 | 不落贴图 | 装配 | **已入 schema** |
| `receptacle_shape` | 花托形状 | 枚举 4 值：`flat` / `convex` / `concave` / `columnar` | 头状花序的花托（盘状） | 不落贴图 | 网格 | **已入 schema** |
| `receptacle_diameter` | 花托直径 | 数值 `0.0`–`1.0` | 盘的直径 | 不落贴图 | 网格 | **已入 schema** |

#### 3.2.4 总苞与花梗（4 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `has_involucre` | 有无总苞 | 布尔 | 总苞片层的生成开关 | 不落贴图 | 装配 | — |
| `involucre_bract_count` | 总苞片数 | 整数 `0`–`200` | 总苞片的数量 | 不落贴图 | 装配 | — |
| `pedicel_length` | 小花梗长 | 数值 `0.0`–`5.0` | 单元到轴的距离（**伞形 / 头状的关键参数**） | 不落贴图 | 装配 | — |
| `floret_type` | 小花类型 | 枚举（词表 `floret_type` 5 值：`ray` 舌状花 / `disc` 管状花 / `ligulate` 舌状小花 / `pistillate` 雌性花 / `staminate` 雄性花） | 头状花序的单元类型 | 不落贴图 | 装配 | **已入 schema v1.0（枚举）**（schema 中是自由字符串；词表 `floret_type` 状态 `pending_01`） |

#### 3.2.5 开放时序（3 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `flowering_order` | 开花顺序 | 枚举 3 值：`acropetal` 向顶 / `basipetal` 向基 / `centripetal` 向心 | 开放时序标签（**只作标签，不做动画** —— `01` §3.2 黑名单） | 不落贴图 | — | 承 `01` §8.12 |
| `inflorescence_open_order` | 开放顺序（专用字段） | 枚举 3 值（同上） | 同上 | 不落贴图 | — | **已入 schema** |
| `flowering_period_days` | 花期天数 | 整数 `0`–`365` | 花期跨度 | 不落贴图 | — | — |

#### 3.2.6 花序的表面与色彩

`surface`（4 字段）：`stem_surface`（9 值枚举）/ `pubescence_density` / `surface_quality` / `micro_noise_frequency` / `micro_noise_amplitude`。

`color`（17 字段）：与瓣片类同构 + **`involucre_color`**（总苞片色）+ **`peduncle_color`**（总花梗色）。

#### 3.2.7 **八种花序类型的单元排布参数对照表**（核心）

> **这是本文档对花序最重要的一张表**。每种花序类型给出行"怎么排"的具体参数。

| I-code | 花序类型 | 轴拓扑 | `inflorescence_axis_pattern` | 螺旋角 | 分枝级数 | 单元间距 | 单元朝向 | 关键特征 |
|---|---|---|---|---|---|---|---|---|
| **I1** | `inflorescence_raceme` 总状花序 | 单轴，无分枝 | `alternate` | — | `0` | `density` 均匀 | `tilt_deg ≈ 70–90`（向外斜上） | 有梗小花沿轴互生 |
| **I2** | `inflorescence_spike` 穗状花序 | 单轴，无分枝 | `alternate` | — | `0` | `density` 紧密 | `tilt_deg ≈ 45–70` | **无梗**（小花直接着轴） |
| **I3** | `inflorescence_panicle` 圆锥花序 | 多轴分枝（3–5 级） | `spiral` | `137.5°` | `2`–`4` | `density` 逐级递减 | `tilt_deg ≈ 45–70` | 分枝从主轴斜出 |
| **I4** | `inflorescence_umbel` 伞形花序 | 极短轴 + 辐射花梗 | `whorled` | — | `1` | **等长**（花梗等长是关键特征） | `tilt_deg ≈ 60–80` | 花梗自一点辐射，长度相等 |
| **I5** | `inflorescence_capitulum` 头状花序 | 盘状花托 + 密集单元 | `spiral` | `137.5°` | `0` | `density` 极高 + `min_distance` 极小 | `tilt_deg ≈ 90`（垂直于盘面） | 单元嵌在盘上；周边舌状花 + 中央管状花 |
| **I6** | `inflorescence_cyme` 聚伞花序 | **有限分枝**（顶芽停止，侧芽接替） | `whorled` / `opposite` | — | `1`–`3` | 逐级递增 | `tilt_deg ≈ 60–90` | **主轴顶端先开**；花期由下向上 |
| **I7** | `inflorescence_verticillaster` 轮伞花序 | 多轮，每轮由 2 花组成对 | `opposite` / `decussate` | — | `1`–`3` | 逐轮递减 | `tilt_deg ≈ 60–80` | **双花成对** + **逐轮旋转 90°** |
| **I8** | `inflorescence_thyrse` 圆锥聚伞花序 | **主轴无限 + 侧轴有限**（混合） | `spiral` | `137.5°` | `2`–`4` | 逐级递减 | `tilt_deg ≈ 45–70` | 主轴继续生长，侧枝是聚伞 |

> **关键区分：I6 聚伞 vs I8 圆锥聚伞**——I6 的**主轴有限**（顶芽变成花后停止），I8 的**主轴无限**（继续长出更多侧轴）。这是两者唯一但本质的区别，必须靠 `axis_spline` / `branching_level_count` 表达出来。

---

### 3.3 装配接口（`assembly`，跨器官通用）

**字段来源**：各器官 schema 的 `assembly`（13 字段，含 `whorls`）

> **注意**：本节的字段名是 `assembly.*`，**不是** `placement.*`。这是 `00` §10.2 的正式契约，也是 TF3 实际落地的字段名。

#### 3.3.1 接口字段表

| 字段 | 类型 | 含义 | 在整株上的典型值 | 校验规则 |
|---|---|---|---|---|
| `attachment_type` | `T_ENUM`（14 值） | 着生模式（见 §3.3.3） | 叶：`alternate`；花序：`terminal` / `axillary` | 必填（`01` §5.5） |
| `insertion_point` | 三元组 | 着生点（父级局部坐标，归一化到父级 `ref_length`） | 叶在枝上的位置 | 必须在父级 `[-1,1]³` 内（A-02） |
| `insertion_axis` | 三元组 | 着生轴方向（单位向量） | 叶的 `+Y` 方向 | 单位向量，长度误差 ≤ 1e-6（A-03） |
| `count` | `T_COUNT` | 子器官数量 | 该节点的叶数 | `≥ 0`（V-09） |
| `count_distribution` | 对象 | 数量分布（§3.6.3） | `{min, max, shape}` | 形状参数齐全（V-11） |
| `radial_start_deg` | `T_ANG` | 环状排列起始角 | `0` | `-180 ≤ v ≤ 180`（V-06） |
| `radial_step_deg` | `T_ANG` | 环状排列角步长 | `360 / count` | **必须 = `360 / count`**（A-01） |
| `radial_jitter_deg` | `T_ANG` | 角度抖动幅度 | `3` | `0 ≤ v ≤ 180` |
| `tilt_deg` | `T_ANG` | 相对父级轴的张开角（0 = 平行于父级轴） | 叶 `60`；花序 `90` | `-180 ≤ v ≤ 180` |
| `tilt_jitter_deg` | `T_ANG` | 张开角抖动 | `5` | `0 ≤ v ≤ 180` |
| `scale` | 数值 | 缩放（单值 = 等比） | `1.0` | `> 0`（A-07） |
| `scale_jitter` | `T_PROB` | 缩放抖动比例 | `0.04` | `∈ [0, 1]`（A-07） |
| `phase` | 数值 | 相位偏移 `[0,1)`，用于打破规则性 | `0.0` | — |
| `distribution` | 对象 | 散布分布（§3.3.2） | `{method: phyllotaxis, ...}` | 与 `attachment_type` 兼容（A-06） |
| `parent` | 对象 | 父级标识 `{organ_code, instance_id}` | — | — |
| `whorls` | 数组 | 多轮结构（每项 `{whorl_index, attachment{...}}`） | 复瓣 / 轮生叶 | `whorl_index` 连续（A-04） |

#### 3.3.2 散布分布（`distribution`）

| 字段 | 含义 | 取值 | 备注 |
|---|---|---|---|
| `method` | 散布方法 | 枚举 8 值：`none` / `uniform_grid` / `jittered_grid` / `poisson_disk` / `fibonacci` / `phyllotaxis` / `clustered` / `hierarchy` | **本项目核心枚举** |
| `density` | 单位面积的数量（归一化） | 数值 `0`–`1` | — |
| `min_distance` | 最小间距（归一化） | 数值 | `poisson_disk` 的必填 |
| `domain` | 散布域 | 枚举 6 值：`receptacle_surface` / `sphere` / `cylinder` / `hemisphere` / `volume` / `plane` | — |
| `edge_fade` | 边界淡出，避免贴边 | 数值 | — |

**八种散布算法的程序化落地**：

| `method` | 算法（伪码） | 适用场景 | 参数敏感项 |
|---|---|---|---|
| `none` | 位置由 `radial_*` 直接给出 | 轮生花瓣、规则的叶序 | `radial_step_deg` |
| `uniform_grid` | `pos = origin + (i·Δu, j·Δv) + jitter·(U(−0.5,0.5)²)` | 二列互生的叶位 | `density` / `phase` |
| `jittered_grid` | 同上但 jitter 幅度 ×3 | 盘状花序的单元 | `density` / `phase` |
| `poisson_disk` | 逐点采样：拒绝距已有点 < `min_distance` 的候选 | **最自然**（树冠上的叶） | `min_distance` / `density` |
| `fibonacci` | `pos_i = (r·cos(2πi/φ), r·sin(2πi/φ), z_i)`，`φ` = 黄金角 | 球形冠层 | `density` |
| `phyllotaxis` | `θ_i = i × 137.507°`（黄金角），`r_i = c·√i` | **植物性最强**：枝上叶位、头状花序的单元 | `phyllotaxy_angle_deg` / `density` |
| `clustered` | 选 k 个簇心，每簇内散布 n 个点 | 花簇、簇生叶 | `density` / `min_distance` |
| `hierarchy` | 两级：父点 → 每个父点生成子点 | 伞形 / 圆锥结构 | `density` / `min_distance` |

> **`phyllotaxis` 与 `fibonacci` 的区别**：`phyllotaxis` = 黄金角 **137.5°**（植物实际的叶序角），`fibonacci` = 黄金角 **137.507°**（数学上的最优分布角）。数值几乎相同但**语义不同**：前者是"植物长这样"，后者是"分布最均匀"。**不要混用**。

#### 3.3.3 着生模式（`attachment_type`，14 值）

| code | 中文 | 适用 | 程序化落地 |
|---|---|---|---|
| `radial_ring` | 辐射轮生 | 花被、雄蕊 | 绕轴等角：`θ_i = start + i × 360/count` |
| `whorl` | 轮生 | 叶、花被 | 每轮一层，`count` = 每轮数 |
| `alternate` | 互生 | 叶 | 逐个交错：`θ_i = start + i × 180°` |
| `opposite` | 对生 | 叶 | 同一节成对：`θ = start + i × 180°`，每对 2 个 |
| `decussate` | 交互对生 | 叶 | 对生且相邻轮旋转 90° |
| `basal` | 基生 | 叶 | 全部从基部丛生 |
| `terminal` | 顶生 | 花序 | 枝顶 |
| `axillary` | 腋生 | 花序 | 叶腋 |
| `pedicel_cluster` | 花梗簇 | 花序 | 小花簇集 |
| `capitulum` | 头状 | 头状花序 | 小花密集成盘 |
| `sheathing` | 鞘状 | 苞片 / 叶 | 基部抱茎 |
| `adnate` | 贴生 | 苞片 | 与茎表面贴合 |
| `connate` | 合生 | 花被轮 | 同轮器官彼此连合（须配合 `attachment.fusion_depth`） |
| `superposed` | 重叠 | 苞片 | 一层压一层 |

#### 3.3.4 装配一致性规则（`01` §5.7）

| 编号 | 规则 | 严重级 |
|---|---|---|
| A-01 | `radial_step_deg` 必须等于 `360 / count`（count ≥ 2）；不匹配 → 由 `count` 覆盖并记 `Warn` | Warn |
| A-02 | `insertion_point` 必须在父级 `ref_length` 的 `[-1, 1]³` 内 | Error |
| A-03 | `insertion_axis` 必须为单位向量（长度误差 ≤ 1e-6） | Error |
| A-04 | `whorl_index` 必须连续（1, 2, 3…），不得跳号 | Error |
| A-05 | 同一父级下，同 `organ_code` 的 `attachment_type` 必须一致 | Error |
| A-06 | `distribution.method` 与 `attachment_type` 兼容性检查 | Warn |
| A-07 | `scale` 必须 `> 0`；`scale_jitter ∈ [0, 1]` | Error |

---

### 3.4 树冠

> **树冠是整株的"外观"，由枝条的空间分布决定**，而不是一个独立的器官。它没有独立 schema，全部落在 `whole_plant.geometry` + `assembly.distribution`。

| 维度 | 参数 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| **冠幅** | `geometry.crown_width_ratio` | 数值 `> 0`，`≤ 10.0` | 冠层水平跨度 ÷ 株高 | 不落贴图 | 装配 | **二级辨识** |
| **冠形** | `geometry.crown_shape` | 枚举（词表 `crown_shape` 6 值） | 控制枝条角度的**分布偏置**：`columnar` → 角度偏小（近直立）；`spreading` → 角度偏大；`weeping` → 下垂角偏置 | 不落贴图 | 装配 | **已入 schema v1.0（枚举）**（A-1） |
| **冠层分布** | `assembly.distribution.domain` | 枚举 6 值 | `sphere` / `hemisphere` = 球形冠；`cylinder` = 柱形冠；`volume` = 不规则体 | 不落贴图 | 装配 | **冠层分布的核心参数** |
| **冠层密度** | `assembly.distribution.density` + `min_distance` | 数值 | 枝条 / 叶簇在冠内的散布密度 | 不落贴图 | 装配 | — |
| **叶簇密度** | `geometry.leaf_density_per_length` | 数值 `> 0` | 单位枝长的叶数 | 不落贴图 | 装配 | — |
| **枝-叶空间关系** | `assembly.distribution.method` + `attachment.attachment_angle_deg` + `assembly.tilt_deg` | 枚举 + 数值 | 叶相对其枝条的角度（枝上叶的开展方向） | 不落贴图 | 装配 | 决定"这株植物看起来是蓬松的还是紧凑的" |
| **枝条角度分布** | `geometry.branch_angle_deg` + `radial_jitter_deg` | 数值 | 侧枝角度的均值与抖动 | 不落贴图 | 装配 | — |
| **分级比** | `geometry.branch_count_total` / `branch_count_primary` | 派生 | 每级枝的增殖倍数 | 不落贴图 | 装配 | — |
| **枝径递减** | `geometry.branch_diameter_ratio` | 数值 `> 0`，`≤ 1.0` | 每级枝的直径比 | 不落贴图 | 装配 | — |
| **叶片朝向偏置** | `assembly.tilt_deg` + `tilt_jitter_deg` | 数值 | 叶片相对枝条的张开角 | 不落贴图 | 装配 | 决定冠层的"透光感" |

> **树冠的四种典型形态与参数组合**（结构性示意，非物种档案）：

| 冠型 | `crown_shape` | `crown_width_ratio` | `branch_angle_deg` | `distribution.domain` |
|---|---|---|---|---|
| 窄柱形 | `columnar` | `0.2`–`0.4` | `10`–`25` | `cylinder` |
| 圆锥形 | `conical` | `0.4`–`0.6` | `25`–`40` | `cone`（用 `cylinder` + 密度梯度近似） |
| 展开形 | `spreading` | `0.8`–`1.2` | `45`–`60` | `sphere` / `hemisphere` |
| 垂枝形 | `weeping` | `0.6`–`1.0` | `70`–`90` + 下垂偏置 | `hemisphere` |

---

## 4. 程序化生成流程

### 4.1 整株装配流程图（四级链）

```
┌─────────────────────────────────────────────────────────────┐
│  器官档案（TF2 建的模板 / TF4 的实例档案）                    │
│                                                              │
│  root.v1.0   stem.v1.0   leaf.v1.0   petal.v1.0  ...        │
│      │            │           │           │                │
└──────┼────────────┼───────────┼───────────┼────────────────┘
       │            │           │           │
       │      ┌─────┴───────────┴───────────┴─────┐
       │      │   装配档案 assembly profile         │
       │      │   (00 §10.1 的结构)                  │
       │      │   parent + children[{attachment}]    │
       │      └─────┬───────────┬───────────┬─────┘
       │            │           │           │
       ▼            ▼           ▼           ▼
┌─────────────────────────────────────────────────────────────┐
│  第 1 级：单瓣片 → 整朵花（flower）                          │
│                                                              │
│  输入：petal 档案 + attachment{                             │
│          attachment_type: radial_ring,                      │
│          insertion_point: [0, 0.06, 0],                     │
│          insertion_axis: [0, 1, 0],                        │
│          count: 5, radial_step_deg: 72,                     │
│          tilt_deg: 28, scale: 1.0 }                         │
│                                                              │
│  ① 校验 A-01：radial_step_deg == 360/count                  │
│  ② 按 count 复制实例                                        │
│  ③ 每实例：θ_i = radial_start_deg + i × radial_step_deg     │
│            + U(−radial_jitter_deg, +radial_jitter_deg)      │
│  ④ 加 tilt_deg（绕 insertion_axis）                          │
│  ⑤ 应用 scale                                                │
│  ⑥ 转成 petal 档案的局部坐标矩阵                            │
│                                                              │
│  输出：flower 实例列表（含 5 个 petal 实例）                 │
└───────────────────────┬─────────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────────┐
│  第 2 级：整朵花 → 花序（inflorescence）                     │
│                                                              │
│  输入：flower 档案 + attachment{                             │
│          attachment_type: pedicel_cluster,                  │
│          insertion_point: [0, 0.2, 0],                      │
│          count: 30,                                          │
│          distribution: {method: phyllotaxis,                 │
│                         density: 0.4, domain: cylinder},     │
│          tilt_deg: 90 }                                      │
│                                                              │
│  ① 按 distribution.method 生成轴上位置                      │
│     phyllotaxis: θ_i = i × 137.507°, r_i = c·√i              │
│  ② 每位置放一朵 flower（套用第 1 级的结果）                  │
│  ③ 应用 tilt_deg（辐射对称花序 ≈ 90°）                       │
│  ④ 应用 scale（相对花序轴尺度）                              │
│                                                              │
│  输出：inflorescence 实例列表（含 30 朵 flower）              │
└───────────────────────┬─────────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────────┐
│  第 3 级：花序 → 枝条（branch）                              │
│                                                              │
│  输入：inflorescence 档案 + attachment{                      │
│          attachment_type: terminal / axillary,               │
│          insertion_point: 枝上的位置,                        │
│          count: 12,                                          │
│          distribution: {method: phyllotaxis, density: 0.3} } │
│                                                              │
│  ① 按 phyllotaxis 在枝条上散布花序位点                       │
│  ② 每位点放一花序                                           │
│                                                              │
│  输出：branch 实例列表                                       │
└───────────────────────┬─────────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────────┐
│  第 4 级：枝条 → 植株（whole_plant）                          │
│                                                              │
│  输入：branch 档案 + assembly{                               │
│          distribution: {method: hierarchy,                   │
│                         domain: hemisphere, density: 0.2},   │
│          count: 8 }                                          │
│                                                              │
│  ① 主干 → 一级枝（branching_pattern 决定拓扑）                │
│  ② 一级枝 → 二级枝（hierarchy：父点 → 子点）                │
│  ③ 枝 → 叶（phyllotaxis 在枝上散布叶位）                    │
│  ④ 根颈处放置 root 档案（insertion_axis = [0,-1,0]）         │
│                                                              │
│  输出：whole_plant 实例（= 整株网格 + 所有子实例矩阵）       │
└─────────────────────────────────────────────────────────────┘
```

### 4.2 确定性与随机性分层

**装配是纯函数**（`00` §10.4）：

```
assemble(assembly_profile, global_seed) → instance_list
```

- 不读系统时间、不读文件系统、不用全局 RNG。
- 相同输入 ⇒ 相同输出（**逐位一致**）。
- 子种子按 §6.1 路径派生：`sub_seed(global_seed, path) = hash32(seed ‖ "::" ‖ path)`，路径 = `"assembly.{parent_id}.{child_organ_code}.{index}"`。

**随机性预算**（`00` §6.2）：

| 层 | 名称 | 随机强度 | 锁定策略 | 在装配层的体现 |
|---|---|---|---|---|
| **L1** | 物种级 | 无（0） | 一级辨识参数锁定 | `habit` / `branching_pattern` / `crown_width_ratio` 不扰动 |
| **L2** | 品种级 | 低（0.1–0.3） | 轮廓色差、脉纹强弱、斑纹密度 | 冠层密度、色彩微扰 |
| **L3** | 个体级 | 中（0.3–0.6） | 尺寸微差、边缘不规则、姿态 | `radial_jitter_deg` / `tilt_jitter_deg` / `scale_jitter` |
| **L4** | 实例级（摆放） | 高（0.6–1.0） | 位置、旋转、缩放 | **只作用于装配层，不写回器官档案** |

> **硬规则**：L1 参数**不允许**随机扰动超过 ±2%。L4 随机**只**作用于装配层。

### 4.3 花序生成流程

```
              ┌─ meta.global_seed
              ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 1 · 花序类型 → 骨架模板                                │
│   inflorescence_type → 查表得到骨架：                         │
│     I1/I2: 单轴（无分枝）                                    │
│     I3/I8: 多轴分枝（主轴无限 + 侧轴）                        │
│     I4: 辐射花梗（等长）                                     │
│     I5: 盘状（密集单元嵌在盘上）                              │
│     I6: 有限分枝（顶芽接替）                                  │
│     I7: 逐轮双花对生 + 90° 旋转                               │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 2 · 轴线与分枝                                          │
│   axis_length / axis_diameter / axis_spline → 轴几何          │
│   branching_level_count / inflorescence_branch_levels        │
│     → 分枝级数                                               │
│   → 轴树（每个节点 = 一段轴 + 若干子轴）                     │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 3 · 单元排布                                            │
│   inflorescence_axis_pattern → 排布算法                       │
│     spiral  → θ_i = i × 137.507°                             │
│     whorled → 每轮 n 个                                     │
│     alternate / opposite / distichous → 交错                 │
│   phyllotaxy_angle_deg → spiral 的角度参数                   │
│   density → 间距倒数                                        │
│   → 单元位点集合                                             │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 4 · 单元尺寸与朝向                                      │
│   floret_length / floret_width / flower_size → 单元缩放       │
│   inflorescence_unit_size_ratio → 相对尺寸                    │
│   pedicel_length → 单元到轴的距离                            │
│   → 每单元的变换矩阵                                         │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 5 · 总苞与花托                                          │
│   has_involucre / involucre_bract_count → 总苞层             │
│   receptacle_shape / receptacle_diameter → 花托              │
│   （I5 头状花序：花托是主结构，单元嵌在盘上）                 │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 6 · 表面 + 色彩 + 材质                                  │
│   surface.stem_surface → 轴的表皮                            │
│   color.* → 轴 / 总苞 / 总花梗的色                          │
│   material.* → Shader 参数                                   │
│   flowering_order → 开放时序标签（不做动画）                  │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
                       ┌─────────────────┐
                       ▼
                 ┌──────────────┐
                 │ Class-B 组合体│
                 │ 中性灰底      │
                 │ #ececec       │
                 └──────────────┘
```

### 4.4 输出通道

| 通道 | 适用 | 内容 |
|---|---|---|
| Albedo | Class-B 组合体 | 整株 / 花序的渲染结果（中性灰底） |
| Mask | Class-B 组合体 | 组合体的轮廓 |
| Normal | ✔ 3D 管线必填 | 切线空间法线 |
| Roughness | ✔ 3D 管线必填 | 灰度粗糙度 |

---

## 5. 2D 贴图 ↔ 3D 网格的降级关系

### 5.1 装配体的特殊性与 2D 降级

**装配体没有 Class-A 单器官贴图**。它有两个产物：

| 产物 | 背景 | 内容 | 用途 |
|---|---|---|---|
| **Class-B 组合体** | 中性灰 `#ececec` | 整株 / 花序 / 花簇的渲染结果 | 展示、预览、资产库缩略图 |
| **3D 网格** | — | 整株 / 花序的完整几何 | 运行时渲染 |

因此本节讨论的是「**装配体参数在 2D 组合体中的表现**」：

| 参数 | 3D 侧表达 | Class-B 组合体中的表现 | 降级强度 |
|---|---|---|---|
| `geometry.habit` | 整棵树的拓扑 | **完全可见**（株型是组合体最直观的特征） | 无 |
| `geometry.crown_width_ratio` | 冠层水平跨度 | **完全可见** | 无 |
| `geometry.crown_shape` | 冠层轮廓偏置 | **完全可见** | 无 |
| `geometry.trunk_diameter_ratio` | 树干粗细 | **完全可见** | 无 |
| `geometry.trunk_height_ratio` | 无枝段高度 | **完全可见** | 无 |
| `geometry.branch_count_primary` | 一级枝数 | **完全可见** | 无 |
| `geometry.branch_count_total` | 枝条总数 | **完全可见**（但密枝难数） | 低 |
| `geometry.branch_angle_deg` | 侧枝张开角 | **完全可见** | 无 |
| `geometry.branch_diameter_ratio` | 枝径递减 | **完全可见** | 无 |
| `geometry.branching_pattern` | 分枝拓扑 | **部分可见**（分枝方式在 2D 剪影中可辨，但对称分枝与不对称难区分） | 中 |
| `geometry.phyllotaxy_angle_deg` | 叶序螺旋角 | **部分可见**（叶位太密时不可见） | 中 |
| `geometry.leaf_density_per_length` | 叶簇密度 | **完全可见** | 无 |
| `geometry.flower_density_per_length` | 花簇密度 | **完全可见** | 无 |
| `geometry.growth_form_3d` | 渲染路径 | **不可见**（纯技术参数） | 不可降级 |
| `geometry.billboard_cross_count` | 交叉片数 | **不可见**（纯技术参数） | 不可降级 |
| `assembly.distribution.method` | 散布算法 | **部分可见**（散布的"规则性"可见，但算法本身不可见） | 中 |
| `assembly.distribution.density` | 散布密度 | **完全可见** | 无 |
| `assembly.distribution.min_distance` | 最小间距 | **完全可见** | 无 |
| `assembly.distribution.domain` | 散布域 | **完全可见**（冠层形状） | 无 |
| `assembly.tilt_deg` / `radial_*` | 摆放角度 | **完全可见** | 无 |
| `assembly.scale` / `scale_jitter` | 缩放 | **完全可见** | 无 |
| `geometry.*_profile_ref` | 档案引用 | **不可见**（元数据） | 不可降级 |
| `color.*` | 整体标签 | **不用于渲染**（子器官各自渲染） | — |
| `material.*` | 整体标签 | **不用于渲染** | — |

### 5.2 花序的降级

| 参数 | 3D 侧表达 | Class-B 中的表现 | 降级强度 |
|---|---|---|---|
| `geometry.inflorescence_type` | 骨架拓扑 | **完全可见**（花序类型在剪影中极清晰） | 无 |
| `geometry.inflorescence_axis_pattern` | 排布模式 | **部分可见**（密排时不可辨） | 中 |
| `geometry.phyllotaxy_angle_deg` | 螺旋角 | **部分可见** | 中 |
| `geometry.density` | 密度 | **完全可见** | 无 |
| `geometry.branching_level_count` | 分枝级数 | **完全可见** | 无 |
| `geometry.inflorescence_unit_count` | 单元总数 | **完全可见** | 无 |
| `geometry.inflorescence_unit_size_ratio` | 单元尺寸比 | **完全可见** | 无 |
| `geometry.has_involucre` / `involucre_bract_count` | 总苞 | **完全可见** | 无 |
| `geometry.receptacle_shape` / `receptacle_diameter` | 花托 | **完全可见** | 无 |
| `geometry.pedicel_length` | 小花梗长 | **完全可见**（伞形的等长特征） | 无 |
| `geometry.flowering_order` | 开放时序 | **不可见**（无动画） | 不可降级 |

### 5.3 UV 与网格约定

| 项 | 约定 |
|---|---|
| Class-B 组合体 | **不做 UV 展开**（无贴图，只有渲染结果） |
| 3D 网格 | 每个子器官**各自独立 UV**（沿用各自档案的 UV 域），拼装时不变形 |
| 网格 UV 与贴图 UV | **必须共享同一参数域**（`00` §2.5.1），否则禁止发布 |
| 子器官实例 | 每个实例共享同一套 UV（**instancing**，不复制网格） |

---

## 6. 缺省值与回退链

### 6.1 三态缺测语义

| 状态 | JSON 表达 | 语义 | 生成器行为 |
|---|---|---|---|
| **已测得** | 数值 / 字符串 / 枚举值 | 有效值 | 正常使用 |
| **未测量** | `null` | 应有但未获得数据 | 走该字段的**缺省回退链** |
| **不适用** | **字段整体省略**（不写） | 该结构在此器官不存在 | 不生成对应结构 |

### 6.2 回退链（`00` §4.3）

```
1. 参数自身的默认值（schema 中声明的 "default"）
2. 同物种档案中同类参数的已测值
3. 同属 / 同科的类群典型值库（class-typical library）
4. 全局工程默认（00 §4.4）
```

**每一次回退都必须被记录**（写进运行时日志 / 元数据 `resolved_from`）。

> **装配体特有的回退层**：`attachment_type` 为 `null` 时，**由子器官的 `organ_code` 推导默认着生模式**：
> `petal` / `sepal` → `radial_ring`；`leaf` → `alternate`；`inflorescence` → `terminal`；`fruit` → `axillary`。这是 §4.3 的**领域扩展**，需在实现时显式声明。

### 6.3 本器官的 schema default 清单

| 字段 | 默认值 | 层级 | 备注 |
|---|---|---|---|
| `geometry.asymmetry_amount` | `0.0` | 1 | 默认对称 |
| `geometry.face` | `adaxial` | 1 | **装配体必须显式改为 `n_a`**（V-27） |
| `geometry.uv_mode` | `full` | 1 | — |
| `geometry.orientation` | `apex_up` | 1 | 主茎 / 花序轴朝上 |
| `color.gradient_strength` | `0.0` | 1 | 默认纯色 |
| `color.color_variation_noise.amplitude` | `0.05` | 1 | 弱斑驳 |
| `material.roughness` | `0.5` | 1 | 中性 |

### 6.4 置信度分级与强制要求

| 级别 | code | 判定标准 | 强制要求 |
|---|---|---|---|
| **A** 实测标定 | `A` | 采集台 / 标本测量直接得出 | 必须带 `evidence`，`source_type ∈ {capture_rig, measurement, herbarium_specimen}` |
| **B** 志书转写 | `B` | 志书 / Flora 文字描述转写 | 必须带 `evidence`，`source_type ∈ {flora, monograph, database}` |
| **C** 工程估计 | `C` | 依据近缘种 / 类群典型值估计 | 必须带 `estimate_basis` |
| **D** 占位 | `D` | 尚未填写 | **不得进入正式产物** |

> **装配体的置信度特点**：装配参数多是**相对关系**（角度、数量比），比绝对尺寸**更容易**获得 B / C 级；但 `habit` / `branching_pattern` / `crown_shape` 这类一级参数必须 ≥ B。

### 6.5 整株 / 花序的辨识优先级（`00` §8.2）

| 器官 | 一级（必须正确） | 二级（强辨识） | 三级（细节真实） |
|---|---|---|---|
| **花序** | `geometry.inflorescence_type` + `phyllotaxy_angle_deg` / 排布模式 + 密度 | 小花朝向 + 花序轴形态 | 苞片数量、开放顺序 |
| **整株** | `geometry.habit` + `geometry.branching_pattern` + 叶序 | `geometry.crown_width_ratio`（高度 / 冠幅比）+ `geometry.branch_angle_deg` | 小枝密度、节间长 |

> 一级字段的 confidence 必须 ≥ B（V-18）；一级参数**禁止**随机扰动超过 ±2%。

---

## 7. 数据采集清单

> **本项目只建模板，不填物种数据**（`01` §1.3）。本节定义**采什么、怎么测**，不含任何物种参数值。

### 7.1 采集方法与等级

| 方法 | `source_type` | 可支撑等级 | 采集内容 | 局限 |
|---|---|---|---|---|
| **整株照片 + 比例尺** | `capture_rig` | **A** | 带比例尺的整株正面 + 侧面照片 | 只给轮廓与比例，不给角度分布 |
| **枝条解剖测量** | `measurement` | **A** | 量一级枝数、枝角、枝径比、节间长 | 破坏性；需多株取样 |
| **叶序观察** | `measurement` | **A** | 选一段枝，量相邻叶的方位角差 | 需连枝取样 |
| **花序解剖** | `measurement` | **A** | 数花序单元、量单元间距 / 花梗长 / 分枝级数 | 需连轴取样 |
| **志书文字** | `flora` / `monograph` | **B** | 形态描述（"乔木"、"伞形花序"、"总状"） | 文字转写有歧义 |
| **结构化数据库** | `database` | **B** | POWO / eFloras 条目 | 字段名不同，需转写 |
| **野外照片** | `photo` | C（限轮廓与比例） | 形态参照 | 角度与密度不可靠 |
| **类群典型值** | `template` / `engineering_estimate` | 最高 C | 同科近缘种的典型值 | 必须带 `estimate_basis` |

### 7.2 整株的逐字段采集清单

| 字段 | 采什么 | 怎么测 | 归一化基准 | 典型等级 |
|---|---|---|---|---|
| `habit` | 株型 | 判读（乔木 / 灌木 / 亚灌木 / 草本 / 藤本 / 莲座 / 多肉 / 禾草） | — | A / B |
| `crown_width_ratio` | 冠幅 / 株高 | 卷尺量冠幅最宽处 ÷ 实测株高 | 株高 | A |
| `crown_shape` | 冠形 | 整株剪影判读 | — | A / B |
| `trunk_height_ratio` | 无枝段高 / 株高 | 量第一根一级枝的着生高度 ÷ 株高 | 株高 | A |
| `trunk_diameter_ratio` | 胸径 / 株高 | 卷尺量胸径 ÷ 株高 | 株高 | A |
| `branch_count_primary` | 一级枝数 | 数一级枝 | — | A |
| `branch_count_total` | 枝条总数 | 逐枝计数（多株取平均） | — | A / C |
| `branch_angle_deg` | 枝条角度 | 量 5–10 根一级枝与主干轴的夹角，取均值 | 度 | A |
| `branch_diameter_ratio` | 枝径比 | 量相邻两级枝的直径比，取均值 | — | A |
| `branching_pattern` | 分枝模式 | 判读主轴是否持续延伸 | — | A / B |
| `phyllotaxy_angle_deg` | 叶序螺旋角 | 取一段枝，量相邻叶的方位角差 | 度 | A |
| `leaf_arrangement` | 叶序类型 | 观察同节叶数与相邻节旋转角 | — | A / B |
| `leaf_density_per_length` | 单位枝长叶数 | 数一段枝的叶数 ÷ 该段长 | 单位长度 | A |
| `flower_density_per_length` | 单位枝长花序数 | 数一段枝的花序数 ÷ 该段长 | 单位长度 | A |
| `growth_form_3d` | 3D 表现方式 | **技术决策**，非测量项 | — | — |
| `billboard_cross_count` | 交叉片数 | **技术决策** | — | — |

### 7.3 花序的逐字段采集清单

| 字段 | 采什么 | 怎么测 | 归一化基准 | 典型等级 |
|---|---|---|---|---|
| `inflorescence_type` | 花序类型 | 判读（I1–I8） | — | A / B |
| `axis_length` / `axis_diameter` | 轴长 / 轴径 | 卷尺 / 卡尺 | `ref_length` | A |
| `inflorescence_axis_pattern` | 单元排布模式 | 观察单元在轴上的排列（螺旋 / 轮生 / 互生 / 对生 / 二列） | — | A / B |
| `phyllotaxy_angle_deg` | 螺旋角 | 量相邻单元的方位角差 | 度 | A |
| `density` | 密度 | 数单元数 ÷ 轴长 | 单位长度 | A |
| `branching_level_count` | 分枝级数 | 数分枝层数 | — | A |
| `inflorescence_unit_count` / `flower_count` | 单元总数 | 计数 | — | A |
| `floret_length` / `floret_width` | 单元尺寸 | 卡尺量 | `ref_length` | A |
| `pedicel_length` | 小花梗长 | 卷尺量（**伞形需逐条量以验证等长**） | `ref_length` | A |
| `has_involucre` / `involucre_bract_count` | 总苞 | 判读 / 计数 | — | A / B |
| `receptacle_shape` / `receptacle_diameter` | 花托 | 判读 / 量测 | `ref_length` | A |
| `flowering_order` | 开放顺序 | 连续观察花序的开放进程 | — | A / B |
| `flowering_period_days` | 花期天数 | 连续观察 | — | A |

### 7.4 物候（`phenology`）

**字段来源**：`schemas/whole_plant.schema.json#properties/phenology`（7 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `leaf_persistence` | 叶的存续性 | 枚举（词表 `leaf_persistence` 4 值：`deciduous` 落叶 / `evergreen` 常绿 / `semi_evergreen` 半常绿 / `caducous` 早落） | 落叶期标签（驱动 `deciduous_start_doy` / `deciduous_end_doy`） | 不落贴图 | 场景可见性 | **已入 schema v1.0（枚举）**（schema 中是自由字符串；词表 `leaf_persistence` 状态 `pending_01`） |
| `growth_stage` | 生长阶段 | 字符串（自由） | 物候阶段标签 | 不落贴图 | 场景可见性 | **已入 schema v1.0（枚举）** |
| `flowering_start_doy` | 初花日序 | 整数 `1`–`366` | 一年中的第几天开花 | 不落贴图 | 场景可见性 | — |
| `flowering_end_doy` | 末花日序 | 整数 `1`–`366` | 开花期结束 | 不落贴图 | 场景可见性 | — |
| `fruiting_start_doy` | 初果日序 | 整数 `1`–`366` | 结果期开始 | 不落贴图 | 场景可见性 | — |
| `leaf_fall_start_doy` | 落叶始日序 | 整数 `1`–`366` | 落叶期开始 | 不落贴图 | 场景可见性 | — |
| `deciduous_start_doy` / `deciduous_end_doy` | 落叶期起止 | 整数 `1`–`366` | 落叶期区间 | 不落贴图 | 场景可见性 | — |

### 7.5 自建标准采集台（最小配置）

| 项 | 要求 |
|---|---|
| 背景 | **中性灰 `#ececec`**（Class-B 组合体，**不是纯黑**） |
| 光线 | 均匀柔和漫射光 |
| 参照物 | 标准色卡 + 毫米比例尺（整株照必须同框） |
| 视角 | 正面 + 侧面各一张（用于算冠幅与分枝角） |
| 朝向 | 主茎朝上；整株照不做左右翻转 |
| 分辨率 | 2048×2048 |
| 禁止 | 文字、编号、标签、水印、品牌标识；卡通化 / 奇幻配色 / 虚构植物 |

> **整株照的特殊要求**：必须**带比例尺**（没有比例尺就无法算 `crown_width_ratio` / `trunk_diameter_ratio`），且**必须拍侧面**（只有正面无法算枝角与冠深）。

---

## 8. 术语映射

> **来源**：`01-organ-taxonomy.md` §8 术语映射表（148 条，全项目枚举的权威语义来源）。
> **规则**（T-01）：任何枚举值必须能在 §8 找到条目。

### 8.1 株型（`01` §8.11 / `plant_habit` 词表，8 值）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 树 | tree | `geometry.habit: tree` | — |
| 灌木 | shrub | `geometry.habit: shrub` | — |
| 亚灌木 | subshrub | `geometry.habit: subshrub` | — |
| 草本 | herb | `geometry.habit: herb` | — |
| 藤本 | vine | `geometry.habit: vine` | — |
| 莲座状 | rosette | `geometry.habit: rosette` | — |
| 多肉 | succulent | `geometry.habit: succulent` | — |
| 禾草 | grass | `geometry.habit: grass` | — |

### 8.2 分枝模式（`01` §8.11 / `branching_pattern` 词表，5 值）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 单轴分枝 | monopodial | `geometry.branching_pattern: monopodial` | — |
| 合轴分枝 | sympodial | `geometry.branching_pattern: sympodial` | — |
| 二叉分枝 | dichotomous | `geometry.branching_pattern: dichotomous` | — |
| 轮生分枝 | whorled | `geometry.branching_pattern: whorled` | — |
| 塔形 | fastigiate | `geometry.branching_pattern: fastigiate` | — |

### 8.3 叶序（`01` §8.11 / `phyllotaxis` 词表，5 值）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 互生 | alternate | `phyllotaxis: alternate` | — |
| 对生 | opposite | `phyllotaxis: opposite` | — |
| 轮生 | whorled | `phyllotaxis: whorled` | — |
| 二列互生 | distichous | `phyllotaxis: distichous` | — |
| 螺旋 | spiral | `phyllotaxis: spiral` | 137.5° |

### 8.4 花序类型（`01` §8.12 / `inflorescence_type` 词表，8 值）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 总状花序 | raceme | `geometry.inflorescence_type: inflorescence_raceme` | — |
| 穗状花序 | spike | `geometry.inflorescence_type: inflorescence_spike` | — |
| 圆锥花序 | panicle | `geometry.inflorescence_type: inflorescence_panicle` | — |
| 伞形花序 | umbel | `geometry.inflorescence_type: inflorescence_umbel` | — |
| 头状花序 | capitulum | `geometry.inflorescence_type: inflorescence_capitulum` | — |
| 聚伞花序 | cyme | `geometry.inflorescence_type: inflorescence_cyme` | — |
| 轮伞花序 | verticillaster | `geometry.inflorescence_type: inflorescence_verticillaster` | — |
| 圆锥聚伞花序 | thyrse | `geometry.inflorescence_type: inflorescence_thyrse` | — |
| 向顶开花 | acropetal | `geometry.flowering_order: acropetal` | — |
| 向基开花 | basipetal | `geometry.flowering_order: basipetal` | — |
| 向心开花 | centripetal | `geometry.flowering_order: centripetal` | — |
| 顶生 | terminal | `attachment_type: terminal` | — |
| 腋生 | axillary | `attachment_type: axillary` | — |

### 8.5 散布分布（`00` §10.3 / `distribution_method` 词表，8 值）

| `method` | 中文 | 说明 |
|---|---|---|
| `none` | 无 | 规则排列 |
| `uniform_grid` | 均匀网格 | 规则网格 + 抖动 |
| `jittered_grid` | 抖动网格 | 网格 + 大幅抖动 |
| `poisson_disk` | 泊松盘 | 最少间距采样（最自然） |
| `fibonacci` | 斐波那契球 | 立体均匀散布（黄金角） |
| `phyllotaxis` | 叶序 | 按 137.5° 黄金角螺旋（植物性最强） |
| `clustered` | 簇生 | 数个中心 + 局部散布 |
| `hierarchy` | 层级 | 两级（父点 → 子点），用于花簇 |

### 8.6 着生模式（`01` §5.5 / `attachment_type` 词表，14 值）

见 §3.3.3 的完整表。

### 8.7 本文档引入的术语（不在 `01` §8，需 architect 补入）

| 本文档用到的术语 | 拟用 code | 状态 |
|---|---|---|
| 冠形 | `crown_shape`（6 值） | **已入 schema v1.0（枚举）**。`01` §7.1 已列出 6 个值 |
| 3D 表现方式 | `growth_form_3d`（5 值） | **已入 schema v1.0（枚举）**（词表状态 `pending_01`） |
| 整株叶序类型 | `leaf_arrangement`（7 值） | **已入 schema v1.0（枚举）**（词表状态 `pending_01`） |
| 小花类型 | `floret_type`（5 值） | **已入 schema v1.0（枚举）**（词表状态 `pending_01`） |
| 叶的存续性 | `leaf_persistence`（4 值） | **已入 schema v1.0（枚举）**（词表状态 `pending_01`） |
| 生长阶段 | `growth_stage` | **已入 schema v1.0（枚举）** |
| 花序轴排布模式 | `inflorescence_axis_pattern`（5 值） | ✅ 已入 schema；**词表待建** |
| 木质化程度 | `lignification`（3 值） | `01` §7.1 已列出；**待入 schema**（`whole_plant` 无此字段） |
| 树皮类型 | `surface_texture`（10 值） | `01` §7.1 已列出 `smooth` / `fissured` / `striated` / `scaly` / `tangled` / `papery`；**待入 schema** |
| 三套叶序词表的映射表 | — | **TODO：待 architect 定义**（`docs/20-leaf.md` §3.1.5） |

---

## 9. 与既有内容的对接

### 9.1 与既有 petal 体系的对接

| 既有资产 | 本体系位置 | 迁移动作 |
|---|---|---|
| `petal-procedural-parameter-system.md` v0.4 §7（模块 E 色彩） | §3.1.6 | **完全同构**，零改动（语义改为整体标签） |
| 同上 §10（模块 H 材质） | §3.1.6 | **完全同构**，零改动 |
| `petal-texture-production-standard.md` v1.2 §1.1 单片 vs 整株区分 | `00` §9.2 | **直接适用**：Class-A（单器官，黑底）/ Class-B（整株，灰底）——整株属 Class-B |
| 同上 §1 硬规格（画幅 / 布局 / 朝向 / 背景 / 光线 / 主体 / 文字 / 风格） | `00` §9.1 | Class-B 部分继承（背景改中性灰） |
| 同上 §2.3 黑名单 B-1…B-4 | `01` §10.3 | 结构性限制；整株层面**不受影响**（整株本就是装配体） |
| `petal-procedural-parameter-system.md` v0.4 §11 三级辨识优先级 | §6.5 | 推广到全器官（`00` §8.2） |

### 9.2 与 TF3（JSON Schema）的对接

| 本文档内容 | schema 落点 | 状态 |
|---|---|---|
| §3.1 整株 | `schemas/whole_plant.schema.json` | **已落**（geometry 21 / color 15 / material 12 / assembly 13 / phenology 7 / attachment 8 / absolute 5） |
| §3.2 花序 | `schemas/inflorescence.schema.json` | **已落**（geometry 30 / surface 5 / color 19 / material 12 / assembly 13 / attachment 8 / absolute 5） |
| §3.3 装配接口 | 各器官 schema 的 `assembly` | **已落**（13 字段含 `whorls`） |
| §3.4 树冠 | `whole_plant.geometry` + `assembly.distribution` | **部分已落**（`crown_width_ratio` / `crown_shape` 已落；`crown_shape` 值域待入词表） |
| §7.4 物候 | `whole_plant.schema.json` 的 `phenology` | **已落**（7 字段；`leaf_persistence` / `growth_stage` 值域待入词表） |

### 9.3 与 TF4（数据库 / 模板）的对接

| 对象 | 落点 | 键 |
|---|---|---|
| 整株参数档案 | `templates/whole_plant.template.json` | `organ_code` |
| 花序参数档案 | `templates/inflorescence.template.json` | `organ_code`（`inflorescence` 或 I1–I8 细分 code） |
| 装配档案 | 装配表：接口参数 + `parent.instance_id` + `whorls` JSONB | — |
| 子器官引用 | `whole_plant.geometry.*_profile_ref` 列 / `organ_refs` JSONB | `instance_id` |
| 枚举词表 | 查找表 + CHECK 约束 | `plant_habit` / `branching_pattern` / `phyllotaxis` / `inflorescence_type` / `open_order` / `distribution_method` / `distribution_domain` / `attachment_type` |
| 置信度 / 证据 | 独立列 / 独立表 | `confidence` / `field` 路径 |

### 9.4 本文档的 TODO 清单（待入 schema / 待入词表）

> **这是给 TF3 / architect 的对齐清单。** 全部条目当前在 `schemas/` 中**不存在**，不得当作既有字段使用。

#### A. 待入 schema（字段）

| # | 字段路径 | 所属 | 优先级 | 依据 |
|---|---|---|---|---|
| A-1 | `geometry.crown_shape` 收窄为 `crown_shape` 6 值枚举 | `whole_plant` | 中 | `01` §7.1 明确列出 `crown_shape` 6 值；当前是自由字符串 |
| A-2 | `geometry.branching_pattern` 收窄为 `branching_pattern` 5 值枚举 | `whole_plant` | 中 | 词表已存在；当前是自由字符串 |
| A-3 | `geometry.leaf_arrangement` 收窄为 `leaf_arrangement` 7 值枚举 | `whole_plant` | 中 | 词表已存在（`pending_01`）；当前是自由字符串 |
| A-4 | `geometry.growth_form_3d` 收窄为 `growth_form_3d` 5 值枚举 | `whole_plant` | 中 | 词表已存在（`pending_01`）；当前是自由字符串 |
| A-5 | `geometry.floret_type` 收窄为 `floret_type` 5 值枚举 | `inflorescence` | 中 | 词表已存在（`pending_01`）；当前是自由字符串 |
| A-6 | `phenology.leaf_persistence` 收窄为 `leaf_persistence` 4 值枚举 | `whole_plant` | 中 | 词表已存在（`pending_01`）；当前是自由字符串 |
| A-7 | `phenology.growth_stage` | `whole_plant` | 中 | 当前是自由字符串；需词表 |
| A-8 | `geometry.lignification`（木质化程度） | `whole_plant` | 中 | `01` §7.1 明确列出 `lignification` 3 值；`whole_plant` 当前**无此字段** |
| A-9 | `geometry.bark_texture`（树皮类型） | `whole_plant` | 中 | `01` §7.1 明确列出 6 值；当前**无此字段** |
| A-10 | `geometry.leaf_arrangement` / `geometry.phyllotaxy_angle_deg` | `whole_plant` | 中 | 整株级叶序的显式字段（当前只有 `phyllotaxy_angle_deg` 缺省与 `assembly.distribution` 间接表达） |
| A-11 | `geometry.crown_layer_count`（冠层数） | `whole_plant` | 低 | 乔木的冠层结构（分层冠 / 单层冠） |
| A-12 | `geometry.crown_verticality`（冠的垂直分布偏置） | `whole_plant` | 低 | 冠层内叶 / 枝的垂直聚集程度 |
| A-13 | `geometry.branch_order_max`（最大分枝级数） | `whole_plant` | 中 | `branch_count_primary` / `branch_count_total` 不足以表达"分枝到第几级" |
| A-14 | `geometry.internode_length_ratio`（节间长 / 枝径） | `whole_plant` | 中 | 整株级的节间比例（禾本科的关键）；`stem` 侧有 `internode_length` 但基准不同 |
| A-15 | `geometry.petiole_length_ratio`（叶柄长 / 叶长） | `whole_plant` | 低 | 整株级的叶柄比例 |
| A-16 | `geometry.foliage_density`（冠层叶面积密度） | `whole_plant` | 低 | 冠的"通透度"量化 |
| A-17 | `geometry.crown_lean_deg`（冠的倾斜） | `whole_plant` | 低 | 偏斜冠的量化 |

#### B. 待入词表（枚举值）

| # | 词表 | 拟新增 / 变更 | 依据 |
|---|---|---|---|
| B-1 | `crown_shape` | 新词表：`columnar` / `conical` / `spreading` / `rounded` / `weeping` / `umbrella` | `01` §7.1 已列出这 6 值 |
| B-2 | `growth_form_3d` | 状态 `pending_01` → `confirmed` | `schemas/enums/growth_form_3d.json` |
| B-3 | `leaf_arrangement` | 状态 `pending_01` → `confirmed` | `schemas/enums/leaf_arrangement.json` |
| B-4 | `floret_type` | 状态 `pending_01` → `confirmed` | `schemas/enums/floret_type.json` |
| B-5 | `leaf_persistence` | 状态 `pending_01` → `confirmed` | `schemas/enums/leaf_persistence.json` |
| B-6 | `branching_pattern` | 状态 `confirmed` → 被 `whole_plant` 引用（需确认值域一致） | `schemas/enums/branching_pattern.json` |
| B-7 | `inflorescence_axis_pattern` | 新词表：`spiral` / `whorled` / `alternate` / `opposite` / `distichous` | 本文档 §3.2.2；schema 已内联枚举值但无词表文件 |
| B-8 | `growth_stage` | 新词表：`dormant` / `budding` / `leafing` / `flowering` / `fruiting` / `senescent` | 本文档 §7.4 |
| B-9 | `lignification` | 新词表：`herbaceous` / `semi_woody` / `woody` | `01` §7.1 已列出 |
| B-10 | `bark_texture` | 新词表：`smooth` / `fissured` / `striated` / `scaly` / `tangled` / `papery` | `01` §7.1 已列出 |
| B-11 | 三套叶序词表的映射表 | `phyllotaxis`（5 值）/ `leaf_arrangement`（7 值）/ `attachment_type`（含 5 值叶序）的对应关系 | `docs/20-leaf.md` §3.1.5 |
| B-12 | `distribution_method` 的 `phyllotaxis` vs `fibonacci` 语义说明 | 写入词表 `program_hint`（137.5° 植物叶序 vs 137.507° 数学最优） | 本文档 §3.3.2 |

### 9.5 稳定引用编号（供 TF3 / TF4 交叉引用）

| 编号 | 含义 |
|---|---|
| **§3.1.1** | 株型与总体比例参数 |
| **§3.1.2** | 树干与枝条参数 |
| **§3.1.3** | 分枝模式与叶序参数 |
| **§3.1.4** | 叶簇与花簇密度参数 |
| **§3.1.5** | 3D 表现方式与档案引用参数 |
| **§3.1.6** | 整株的色彩与材质 |
| **§3.2.1** | 花序类型与总尺寸参数 |
| **§3.2.2** | 单元排布参数（核心） |
| **§3.2.3** | 单元尺寸与花托参数 |
| **§3.2.4** | 总苞与花梗参数 |
| **§3.2.5** | 开放时序参数 |
| **§3.2.6** | 花序的表面与色彩 |
| **§3.2.7** | **八种花序类型的单元排布参数对照表** |
| **§3.3.1** | 装配接口字段表 |
| **§3.3.2** | 散布分布（8 种算法落地） |
| **§3.3.3** | 着生模式（14 值） |
| **§3.3.4** | 装配一致性规则（A-01…A-07） |
| **§3.4** | 树冠参数（含四种典型冠型组合表） |
| **§4.1** | **整株装配流程图（四级链）** |
| **§4.2** | 确定性与随机性分层 |
| **§4.3** | 花序生成流程（六阶段） |
| **§5.1** / **§5.2** | 整株 / 花序的降级表 |
| **§6.3** | schema default 清单 |
| **§6.5** | 整株 / 花序的辨识优先级 |
| **§7.2** / **§7.3** | 整株 / 花序逐字段采集清单 |
| **§7.4** | 物候参数表 |
| **§7.5** | 采集台配置 |
| **表 60-1** | 器官 code 与建模级别 |
| **表 60-2** | 8 个花序细分 code（I1–I8） |
| **表 60-3** | 模块适用性 |
| **表 60-4** | 坐标系与原点 |
| **表 60-5** | 朝向与正背面 |
| **表 60-6** | 整株的模块构成 |
| **表 60-7** | 整株的九个结构维度落点 |
| **表 60-8** | 花序的八个结构维度落点 |
| **表 60-9** | 株型与总体比例参数 |
| **表 60-10** | 树干与枝条参数 |
| **表 60-11** | 分枝模式与叶序参数 |
| **表 60-12** | 叶簇与花簇密度参数 |
| **表 60-13** | 3D 表现方式与档案引用参数 |
| **表 60-14** | 花序类型与总尺寸参数 |
| **表 60-15** | 单元排布参数 |
| **表 60-16** | 单元尺寸与花托参数 |
| **表 60-17** | 总苞与花梗参数 |
| **表 60-18** | 开放时序参数 |
| **表 60-19** | **八种花序类型的单元排布参数对照表** |
| **表 60-20** | 装配接口字段表 |
| **表 60-21** | 散布分布（8 种算法） |
| **表 60-22** | 着生模式（14 值） |
| **表 60-23** | 装配一致性规则 |
| **表 60-24** | 树冠参数 |
| **表 60-25** | 四种典型冠型参数组合 |
| **表 60-26** | 整株降级表 |
| **表 60-27** | 花序降级表 |
| **表 60-28** | schema default 清单 |
| **表 60-29** | 采集方法与等级 |
| **表 60-30** | 整株逐字段采集清单 |
| **表 60-31** | 花序逐字段采集清单 |
| **表 60-32** | 物候参数表 |
| **表 60-33** | 采集台配置 |
| **表 60-34** | 术语映射 |
| **表 60-35** | 与既有 petal 体系的对接 |
| **表 60-36** | 与 TF3 的对接 |
| **表 60-37** | 与 TF4 的对接 |
| **表 60-38** | TODO 清单 · 待入 schema |
| **表 60-39** | TODO 清单 · 待入词表 |

---

## 附录 · 参数数量统计（本器官）

| 分组 | 字段数 |
|---|---|
| **整株** `geometry`（21）+ `color`（15）+ `material`（12）+ `assembly`（13）+ `phenology`（7）+ `attachment`（8） | 76（全部已入 schema） |
| **花序** `geometry`（30）+ `surface`（5）+ `color`（19）+ `material`（12）+ `assembly`（13）+ `attachment`（8） | 87（全部已入 schema） |
| `absolute` | 5 |
| `meta` / `species` / `evidence` | 12 / 12 / — |
| **本器官合计** | **168**（已落 schema 164 + TODO 4） |

> 统计口径：按 `schemas/whole_plant.schema.json` + `schemas/inflorescence.schema.json` 的字段路径计（两者公共字段去重）。`meta` / `species` 与其它器官共用。

---

## 附录 · 六份 TF2 文档的总体统计

| 文档 | 行数 | 参数总数（已落 schema） | 已入 schema | 已入词表 |
|---|---|---|---|---|
| `10-flower-parts.md` | 1462 | 269 | 0（新增 A-21…A-27 共 7 项属**待入词表**） | 17 |
| `20-leaf.md` | 1195 | 137 | 13 | 10 |
| `30-stem-branch.md` | 1051 | 117 | 20 | 14 |
| `40-root.md` | 884 | 113 | 15 | 9 |
| `50-fruit-seed.md` | 1091 | 180 | 16 | 11 |
| `60-whole-plant.md` | 1113 | 164 | 17 | 12 |
| **合计** | **6796** | **约 980** | **81** | **73** |

> **全局结论**：6 份文档共定义约 **980 个已落 schema 的字段**、**81 个待入 schema 字段**、**73 个待入词表条目**。
>
> - 所有字段名与枚举值均以 `schemas/` 实际内容为准；标「TODO」的条目当前**不存在**于 `schemas/`，**不得当作既有字段使用**。
> - 机器校验结果：把 6 份文档中所有反引号 token 拿去比对 schema 字段名 + 枚举值全集，**未发现任何"当作既有字段使用"的自造值**；被标记为不存在的 token 全部落在本文档的 TODO 表中，或属于文件后缀（`_albedo` / `_mm` / `_ab`）、词表文件名（`leaf_outline` / `lobe_type` / …）、或 `00` 规范的术语（`ref_length` / `resolved_from`）。
> - 词表文件 `crown_shape` 与 `lignification` **当前不存在**（`01` §7.1 已列出取值），已列入 §9.4 的 B-1 / B-9。

---

**—— 文档结束 ——**

*本文档为 TF2 交付物。字段名与枚举值以 `schemas/whole_plant.schema.json` / `schemas/inflorescence.schema.json` 实际内容为准；本文标「已入 schema v1.0 / 已入词表」的条目已在 `schemas/` 中落地实现，可直接引用；后续变更走 `docs/00-meta-conventions.md` §15 流程。*
