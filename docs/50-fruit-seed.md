# 器官参数模板 · 果实与种子（Fruit & Seed）v1.0

> **文档编号**：`plant-param-system/docs/50-fruit-seed.md`
> **定位**：TF2 交付物之一。果实是**物种最直观的辨识载体**（"看果子认植物"），种子则是**科 / 属级分类的最后一道关**（种脐、种阜、种皮纹饰是专业鉴定的主要依据）。
> **契约源**：`docs/00-meta-conventions.md` v1.0 + `docs/01-organ-taxonomy.md` v1.0。
> **落地对象**：`schemas/fruit.schema.json`、`schemas/seed.schema.json`；`schemas/enums/{fruit_type,fruit_dehiscence,fruit_texture,surface_texture,seed_shape,seed_appendage,seed_dormancy,outline_shape,apex,base,pattern_type,spot_shape,stripe_direction,surface_quality}.json`。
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

本文档定义果实与种子的参数表。

| code | 中文 | 层级 | 本文档位置 |
|---|---|---|---|
| `fruit` | 果实（总称） | 果实 | §3.1–§3.4（主线） |
| `fruit_follicle` … `fruit_multiple` | 13 个果实类型细分 | 果实 | §3.1.1（枚举） |
| `seed` | 种子 | 种子 | §3.5–§3.7 |

**果实的三层建模**（`01-organ-taxonomy.md` §6.1）：

| 层 | 层级 | 内容 | 贴图 |
|---|---|---|---|
| **L-果体** | `fruit` | 整体外形、颜色、表面、开裂方式 | ✔ Class-A |
| **L-果皮** | `fruit.surface` | 果皮质地（革质 / 蜡质 / 绒毛 / 木质 / 膜质） | ✔（并入 Albedo + Normal） |
| **L-内含** | `seed`（独立建档） | 种子（从果实中剥离） | ✔ Class-A（**独立档案**） |

> **关键决策**：种子**不**作为果实的子对象建模，而是**独立档案**。果实的 `geometry.seed_count` 只记录数量，不记录种子的形态。

### 0.2 覆盖范围

| 覆盖 | 不覆盖（黑名单，来自 `01-organ-taxonomy.md` §3.2） |
|---|---|
| **果实类型**（13 个 F-code） | 果实**内部结构**（种子分布另见 `seed`） |
| **开裂方式**（`dehiscence` 5 值） | 果实**开裂过程**（只表达最终态 `dehiscent`） |
| **裂口方式**（棱 / 裂片 / 室数） | — |
| **果皮厚度**、肉质层 / 硬核层 | — |
| **果脐 / 果痕 / 残留花端** | — |
| **果柄** | — |
| **附属物**（翅 / 刺 / 芒 / 宿存萼） | — |
| **表面纹理**（果皮质地 + 微观） | 果皮的**深层组织学** |
| **成熟时变色**（immature → ripe） | — |
| **聚合果 / 聚花果**的子单位结构 | — |
| **种子形状**（12 值）、纹饰、种脐位置、种阜、附属物 | 种子的**胚与胚乳解剖**；**萌发过程** |

### 0.3 与既有 petal 体系的关系

果实与种子都是**实体器官**（不是薄片），因此：

| 模块 | 与 petal 的关系 |
|---|---|
| `geometry` | **同构但语义不同**。petal 的 `geometry` 描述薄片轮廓；果实的 `geometry` 描述**三维实体**（`outline_shape` 被收窄为 7 值 `spherical` / `elliptic` / `oblong` / `oblate` / `reniform` / `cordate` / `obovate`），种子的 `geometry` 收窄为 **12 值**（`seed_shape` 词表）。 |
| `margin` | **不适用**（果实 / 种子没有边缘） |
| `venation` | **不适用**（果实侧明确排除；种子侧也排除） |
| `surface` | **同构但字段不同**：果实用 `fruit_texture`（9 值）+ `has_bloom` / `gland_count` / `wart_count` / `pubescence_density`；种子用 `seed_texture`（10 值） |
| `color` | **同构** + 果实专有的 `immature_color` / `ripe_color`；种子专有的 `hilum_color` / `appendage_color` |
| `pattern` | **完全同构**，零改动 |
| `deformation` | 果实**可选用**（3D 形态），种子**可选** |
| `material` | **完全同构**，零改动 |

---

## 1. 器官定义与建模级别

### 1.1 器官 code 与建模级别

引用 `01-organ-taxonomy.md` §2.2 code 全表。

| # | code | 中文 | 建模级别 | 可剥离 | 2D 贴图 | 3D 网格 | 难度 | 黑名单 |
|---|---|---|---|---|---|---|---|---|
| 30 | `fruit` | 果实（总称） | 3D + 2D | ✔ | ✔ | ✔ | 中 | 不做内部结构；不做开裂过程 |
| 31 | `seed` | 种子 | 3D + 2D | ✔ | ✔ | ✔ | 中 | 不做胚与胚乳解剖；不做萌发过程 |

**13 个果实细分 code**（`01` §2.2.2 F1–F13）：

| # | code | 中文 | English | 果实类型 |
|---|---|---|---|---|
| F1 | `fruit_follicle` | 蓇葖果 | follicle | 单果·开裂 |
| F2 | `fruit_capsule` | 蒴果 | capsule | 单果·开裂 |
| F3 | `fruit_achene` | 瘦果 | achene | 单果·闭果 |
| F4 | `fruit_nut` | 坚果 | nut | 单果·闭果 |
| F5 | `fruit_drupe` | 核果 | drupe | 单果·闭果 |
| F6 | `fruit_berry` | 浆果 | berry | 单果·闭果 |
| F7 | `fruit_pepo` | 瓠果 | pepo | 单果·闭果 |
| F8 | `fruit_samara` | 翅果 | samara | 单果·闭果 |
| F9 | `fruit_schizocarp` | 裂果 | schizocarp | 裂果 |
| F10 | `fruit_pome` | 梨果 | pome | 假果 |
| F11 | `fruit_fig` | 隐花果 | fig | 聚花果 |
| F12 | `fruit_aggregate` | 聚合果 | aggregate fruit | 聚花果 |
| F13 | `fruit_multiple` | 复果 | multiple fruit | 聚花果 |

### 1.2 模块适用性（`01-organ-taxonomy.md` §3.4）

| code | 必填 | 可选 | 不适用 |
|---|---|---|---|
| `fruit` | geometry, color, surface, deformation | pattern, material | **venation** |
| `seed` | geometry, color, surface | pattern, material, deformation | margin, venation |

### 1.3 坐标系与原点（`00-meta-conventions.md` §2.1–§2.2）

| 器官 | 原点 | 长轴 `+Y` |
|---|---|---|
| 果实（`fruit`） | **果柄残留端（无果柄则果柄痕）** | 由果柄端指向果顶 |
| 种子（`seed`） | **种脐（hilum）** | 由种脐指向种尖（micropyle 端） |

**归一化基准 `ref_length`**（`00` §2.3）：

| 器官 | `ref_length` = |
|---|---|
| 果实 | 沿主轴的最大跨度 |
| 种子 | 长径（多数种子最长轴） |

> **原点的特殊价值**：种子的原点 = 种脐，这使**所有种子在网格里都以同一个解剖点对齐**——这正是种子鉴定（看种脐位置）所需要的对齐方式。

### 1.4 朝向与正背面（`00` §9.3）

| 器官 | `orientation` | `face` |
|---|---|---|
| 果实 | `apex_up`（**果顶朝上、果柄端朝下**；果柄在特写中去除） | `adaxial` |
| 种子 | `apex_up`（**种脐端朝下、种尖朝上**） | `adaxial` |

> **种子的朝向是硬约束**：种脐是诊断特征，朝下便于辨识（`00` §9.3）。

---

## 2. 模块划分（A–H 范式在本器官的落地）

### 2.1 果实的模块构成

| 模块 | 名称 | 回答的问题 | 主要产物层 | 与 petal 的差异 |
|---|---|---|---|---|
| A `geometry` | 整体几何（**三维实体**） | 什么果型、几棱几室、怎么开裂、几粒种 | 网格几何 | **完全不同**：实体参数（类型 / 开裂 / 室数 / 棱数） |
| — `margin` | 边缘形态 | — | — | **不适用** |
| — `venation` | 脉纹结构 | — | — | **不适用** |
| D `surface` | 表面微观质感 | 果皮是光滑 / 具棱 / 具疣 / 具刺 / 被毛 / 有蜡粉 | Normal / Roughness | **+ 果实专属 5 字段** |
| E `color` | 色彩与色素 | 基底什么色、怎么渐变、**成熟时怎么变色** | Albedo 基底 | **+ `immature_color` / `ripe_color`** |
| F `pattern` | 斑纹与图案 | 有没有斑点 / 条纹 / 斑块 | Albedo 图案层 | 零改动 |
| G `deformation` | 三维形变 | 果实怎么变形（椭圆 / 肾形 / 扁球） | 3D 曲面 | `cup_shape` 语义弱 |
| H `material` | 材质与光照响应 | 反光、蜡质、果肉感 | Shader 参数 | 零改动 |

### 2.2 果实的九个结构维度 → 模块落点

| 维度 | 落点 | 字段 |
|---|---|---|
| **果实类型** | `geometry.fruit_type` | 13 值 F1–F13 |
| **开裂方式** | `geometry.dehiscence` | 5 值 |
| **裂口方式** | `geometry.rib_count` / `lobe_count` / `locule_count` | — |
| **果皮厚度** | `geometry.pericarp_thickness` / `fleshy_layer_thickness` / `stone_thickness` | — |
| **果脐 / 果痕 / 残留花端** | `geometry.apex_feature` / `base_feature` / `umbilicus_type` | — |
| **果柄** | `geometry.pedicel_length` / `pedicel_diameter` | **已入 schema** |
| **附属物** | `geometry.appendage_type` / `appendage_length` / `has_persistent_calyx` | — |
| **表面纹理** | `surface.fruit_texture` + `wart_count` / `gland_count` / `pubescence_density` / `has_bloom` | **已入 schema** |
| **成熟变色** | `color.immature_color` / `color.ripe_color` / `color.tint` | **已入 schema** |
| **聚合果 / 聚花果子单位** | `geometry.unit_count` / `unit_fusion_type` | — |

### 2.3 种子的八个结构维度 → 模块落点

| 维度 | 落点 | 字段 |
|---|---|---|
| **形状**（12 值） | `geometry.seed_shape` | **已入 schema** |
| **纹饰**（脊 / 点 / 皱 / 网纹） | `surface.seed_texture` | **已入 schema**（10 值） |
| **种脐位置** | `geometry.hilum_position` | **已入 schema**（自由串） |
| **种阜** | `geometry.has_caruncle` | — |
| **附属物**（翅 / 冠 / 油质体 / 假种皮） | `geometry.appendage` / `appendage_length` / `appendage_width` | **已入 schema**（自由串） |
| **休眠** | `geometry.dormancy` / `viability_months` | **已入 schema**（自由串） |
| **胚形态** | `geometry.embryo_type` / `cotyledon_count` | — |
| **种孔** | `geometry.micropyle_position` | **已入 schema**（自由串） |

---

## 3. 参数表（核心）

> **表格式**（承既有 petal §3.1）：`| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |`
>
> **四问**（`00` §1.2 P1）：① 怎么测 ② 取值域 ③ 怎么算 ④ 怎么用。

---

### 3.1 模块 A · `geometry`（果实整体几何）

**字段来源**：`schemas/fruit.schema.json#properties/geometry`（22 字段）

#### 3.1.1 果实类型与轮廓（3 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `fruit_type` | 果实类型 | 枚举 13 值（F1–F13）：`fruit_follicle` / `fruit_capsule` / `fruit_achene` / `fruit_nut` / `fruit_drupe` / `fruit_berry` / `fruit_pepo` / `fruit_samara` / `fruit_schizocarp` / `fruit_pome` / `fruit_fig` / `fruit_aggregate` / `fruit_multiple` | **结构选择器**：决定果体基型 + 开裂方式 + 附属物的**默认组合**（`fruit_type` 是"一级参数"，其它字段是"修正项"） | 检索标签 + 生成器选择 | 决定整棵果树的拓扑 | **承 `01` §2.2.2 / §8.7**。**一级辨识特征**。**枚举不随机**（`00` §6.4） |
| `outline_shape` | 果实的外形 | 枚举 7 值：`spherical` / `elliptic` / `oblong` / `oblate` / `reniform` / `cordate` / `obovate` | 果体的轮廓生成器（超椭球 / 变形球体） | Mask | 网格 | **fruit schema 收窄为 7 值**（全局 `outline_shape` 词表 18 值）→ **已入 schema v1.0**（§9.4 A-1：`pyriform` 梨形 / `ampulliform` 壶形 等果实常见形未收） |
| `surface_spline` | 果体样条（精细控制） | `T_FIELD`：`spline` + `control_points[{t, value}]` + `interpolation` | 果体轮廓的精细控制（不规则果实用） | Mask | 网格 | **已入 schema** |

> **果实类型的"默认组合"表**（`fruit_type` → 默认值映射。这是生成器实现的关键）：

| `fruit_type` | 默认 `dehiscence` | 默认 `locule_count` | 默认 `fruit_texture` | 典型附属物 |
|---|---|---|---|---|
| `fruit_follicle` | `longitudinal` | 1 | `smooth` | — |
| `fruit_capsule` | `longitudinal` / `poricidal` / `transverse` | 多 | `smooth` | — |
| `fruit_achene` | `none` | 1 | `smooth` / `ribbed` | — |
| `fruit_nut` | `none` | 1 | `smooth` / `rough` | — |
| `fruit_drupe` | `none` | 1 | `smooth` / `fleshy` | — |
| `fruit_berry` | `none` | 1 | `smooth` / `fleshy` | — |
| `fruit_pepo` | `none` | 多 | `fleshy` / `smooth` | — |
| `fruit_samara` | `none` | 1 | `smooth` | **翅**（`appendage`） |
| `fruit_schizocarp` | `none` | 1 | `ribbed` | — |
| `fruit_pome` | `none` | 多（5 室典型） | `smooth` | **宿存萼** |
| `fruit_fig` | `none` | 多 | `smooth` | — |
| `fruit_aggregate` | `none` | 多（每心皮 1） | `smooth` | — |
| `fruit_multiple` | `none` | 多 | `smooth` | — |

#### 3.1.2 开裂方式（1 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `dehiscence` | 开裂方式 | 枚举 5 值：`none` 不开裂 / `poricidal` 孔裂 / `transverse` 横裂 / `longitudinal` 纵裂 / `circumscissile` 环裂 | 生成开裂缝：`longitudinal` = 沿纵轴的缝（数量 = `rib_count`）；`transverse` = 环向的盖缝；`poricidal` = 顶部的孔（数量 = `pore_count`）；`circumscissile` = 环裂盖 | Mask（裂缝）+ Albedo（缝色） | 网格裂缝 | 承 `01` §8.7。**一级辨识特征**。`none` = 闭果 |

> **开裂方式与果实类型的关系**：`dehiscence` 是**独立于 `fruit_type` 的修正项**——同一 `fruit_type`（如蒴果）可以有纵裂 / 孔裂 / 横裂三种。生成器按 `dehiscence` 覆盖 `fruit_type` 的默认值。
> **开裂的孔 / 缝数量**当前**没有独立字段** → **已入 schema v1.0**（§9.4 A-2）。

#### 3.1.3 裂口方式与内部结构（3 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `rib_count` | 棱数 / 纵脊数 | 整数 `0`–`30` | 果体上的纵棱数（也决定纵裂缝数） | Mask | 网格 | `0` 合法（无棱） |
| `lobe_count` | 裂片数（果体的瓣状分片） | 整数 `0`–`20` | 果体分片的数量 | Mask | 网格 | — |
| `locule_count` | 室数 | 整数 `0`–`50` | 内部室数（**只做外形与开裂推断，不做横切组织学**） | 不落贴图 | 网格（开裂推断） | 承 `01` §6.1 `fruit.locule_count` |

#### 3.1.4 种子数与果柄（3 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `seed_count` | 种子数 | 整数 `0`–`10000` | 果实内的种子数（**只记录数量，不建模种子形态** —— 种子是独立档案） | 不落贴图 | 装配（种子实例） | `0` 合法（无种子） |
| `pedicel_length` | 果柄长 | 数值 `0.0`–`5.0`；归一化，相对 `ref_length` | 果柄的长度（**果的 Class-A 特写中去除**） | **去除** | 网格 | **已入 schema**。`00` §9.3：果柄在特写中去除 |
| `pedicel_diameter` | 果柄径 | 数值 `0.0`–`0.2`；归一化，相对 `ref_length` | 果柄的直径 | **去除** | 网格 | **已入 schema** |

#### 3.1.5 附属物与刺（3 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `spine_count` | 刺数 | 整数 `0`–`5000` | 果面刺的数量 | Mask | 网格 | **已入 schema**（在 `geometry` 模块） |
| `spine_length` | 刺长 | 数值 `0.0`–`1.0`；归一化，相对 `ref_length` | 刺的长度 | Mask | 网格 | **已入 schema** |
| `appendage_type` | 附属物类型 | 枚举：`wing` 翅 / `awn` 芒 / `persistent_calyx` 宿存萼 / `aril` 假种皮 / `none` | 果体附属物的生成器（翅果的翅、宿存萼的萼筒） | Mask | 网格 | **已入 schema v1.0（枚举）**（§9.4 A-3）。`01` §8.8 有 `seed_appendage` 词表（`wing` / `tail` / `coma` 等），可复用 |

#### 3.1.6 果脐 / 果痕 / 残留花端（3 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `apex_feature` | 果顶特征 | 枚举 6 值：`none` / `beak` 喙 / `point` 尖 / `nipple` 乳突 / `crown` 冠 / `depressed` 凹 | 果顶的形态生成器 | Mask | 网格 | 承 `01` §6.1 `fruit.apex_feature` |
| `base_feature` | 果基特征 | 枚举 4 值：`none` / `depressed` 凹 / `umbilicate` 脐状 / `persistent_calyx` 宿存萼 | 果基的形态生成器 | Mask | 网格 | 承 `01` §6.1 `fruit.base_feature` |
| `umbilicus_type` | 果脐类型 | 枚举：`none` / `depressed` / `raised` / `perforate` | 果脐（花端残留疤痕）的形态 | Albedo（疤痕色） + Normal | 网格 | **已入 schema v1.0（枚举）**（§9.4 A-4） |

#### 3.1.7 果皮分层与聚合结构（4 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `pericarp_thickness` | 果皮厚度 | 数值 `0.0`–`1.0`；归一化，相对 `ref_length` | 果皮的径向厚度（**只在 3D 侧可见；2D 用边缘暗带降级**） | 降级：边缘暗带 | 网格壳体 | **已入 schema v1.0**（§9.4 A-5） |
| `fleshy_layer_thickness` | 肉质层厚度占比 | 数值 `0.0`–`1.0` | 果肉层的径向占比（区分核果 / 浆果 / 梨果） | 降级：边缘色带 | 网格壳体 | **已入 schema v1.0**（§9.4 A-5）。承 `01` §6.1 `fruit.fleshy_layer_thickness` |
| `stone_thickness` | 硬核层厚度占比 | 数值 `0.0`–`1.0` | 硬核层的径向占比（核果的特征） | 降级：边缘色带 | 网格壳体 | **已入 schema v1.0**（§9.4 A-5）。承 `01` §6.1 `fruit.stone_thickness` |
| `unit_count` | 聚合果 / 聚花果的子单位数 | 整数 `0`–`10000` | 聚合果的小果数 / 复果的花数 | 不落贴图 | 装配 | **已入 schema v1.0**（§9.4 A-6） |
| `unit_fusion_type` | 子单位的结合方式 | 枚举：`free` 离生 / `connate` 合生 / `embedded` 内嵌 | 子单位之间是否连合 | 不落贴图 | 网格 | **已入 schema v1.0（枚举）**（§9.4 A-7） |

---

### 3.2 模块 D · `surface`（果皮与表面）

**字段来源**：`schemas/fruit.schema.json#properties/surface`（9 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `fruit_texture` | 果皮质地 | 枚举 9 值：`smooth` / `ribbed` / `warty` / `spiny` / `pubescent` / `glandular` / `waxy` / `rough` / `fleshy` | 选择表皮纹理生成器：`ribbed` = 纵棱纹理；`warty` = 疣状凸起；`spiny` = 硬刺；`pubescent` = 绒毛；`glandular` = 腺点；`waxy` = 蜡被；`fleshy` = 果肉光泽 | Normal + Roughness | 网格 | 词表 `fruit_texture` 状态 `pending_01` → **已入词表**。**一级辨识特征** |
| `has_bloom` | 有无白粉 / 果粉 | 布尔 | 果面的粉状层（`farinose`） | Albedo（浅色粉层）+ Roughness | 网格 | **已入 schema** |
| `gland_count` | 腺点数 | 整数 `0`–`5000` | 腺点（透明小点）的数量 | Albedo | 网格 | **已入 schema** |
| `wart_count` | 疣数 | 整数 `0`–`5000` | 疣状凸起的数量与分布 | Normal | 网格 | **已入 schema** |
| `pubescence_density` | 被毛密度 | 数值 `0.0`–`1.0`；**强度语义** | 毛发生成器的密度；`0` = 确认无毛 | Normal + Albedo | 网格 | **强度语义 → `0` 时跳过整个毛层**（`00` §3.5） |
| `micro_noise_frequency` | 微观纹理周期数 | 数值 `1.0`–`500.0` | 细胞尺度噪声频率 | Normal | 网格 Normal | 承通用 |
| `micro_noise_amplitude` | 微观凹凸强度 | 数值 `0.0`–`1.0` | 微观噪声幅度 | Normal | 网格 | 承通用 |
| `surface_quality` | 表面质感大类 | 枚举 7 值 | 映射到 `material` 的 Roughness / Clearcoat 组合 | Roughness | 网格 | 承通用 |

---

### 3.3 模块 E · `color`（色彩与色素）

**字段来源**：`schemas/fruit.schema.json#properties/color`（17 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `pigment_class` | 色素族（可多选） | 数组，元素取自 6 值 | 色域约束器；成熟果常 `anthocyanin`（红紫）或 `carotenoid`（黄橙） | Albedo | 网格 | 承通用 |
| `base_color` | 成熟果的基色 | HSL / RGB；`meta.color_space` 默认 `hsl_srgb` | 成熟态的主色 | Albedo 基底 | 网格基色 | **一级辨识特征**（`00` §8.2） |
| `gradient_axis` | 渐变方向 | 枚举 4 值 | 方向梯度场（果实常基部深、顶端浅） | Albedo 渐变层 | 网格 | 承通用 |
| `gradient_strength` | 渐变幅度 | 数值 `0.0`–`1.0` | 端色与基色的混合权重 | Albedo 渐变层 | 网格 | **schema default `0.0`** |
| `color_apex` | 果顶端色 | HSL / RGB（可空） | 端点色 | Albedo | 网格 | — |
| `color_base` | 果基端色 | HSL / RGB（可空） | 端点色 | Albedo | 网格 | — |
| `base_blotch` | 基部色晕 | 子对象：`color` / `size` / `shape` / `feather` | 基部柔边斑块 | Albedo | 网格 | 承通用 |
| `edge_band` | 边缘色带 | 子对象：`color` / `width` / `feather` | 沿轮廓法向的内缩带 | Albedo | 网格 | 承通用 |
| `color_variation_noise` | 色斑驳 | 子字段：`amplitude` `0`–`0.3` / `frequency` / `seed` | 低频场叠加 | Albedo | 网格 | `amplitude` **default `0.05`** |
| `translucent_tint` | 透光色 | HSL / RGB（可空） | 果肉透光时的背光色 | SSS 通道 | 体积散射色 | 承通用 |
| `color_shift` | 整体色彩修饰 | 子对象：`delta_l` / `delta_h` / `delta_s` | HSL 加法 | Albedo | 网格 | **不得用相对描述** |
| `color_mix` | 向另一色偏移 | 子对象：`target` + `weight` | 线性空间插值 | Albedo | 网格 | 同上 |
| `tint` | 状态色叠加 | 子对象：`state` + `color` + `weight` | 状态层（`senescent` 褐变） | Albedo | 网格 | 承通用 |
| `immature_color` | **未熟时的颜色** | HSL / RGB（可空） | 青果阶段的基色（**成熟变色的起点**） | Albedo（未熟批） | 网格 | **已入 schema**。这是果实**最有信息量的颜色参数** |
| `ripe_color` | **成熟时的颜色** | HSL / RGB（可空） | 成熟阶段的基色（**与 `base_color` 二选一或并存**） | Albedo（成熟批） | 网格 | **已入 schema**。成熟变色用 `color.tint`（`state: fruiting`）或本字段表达 |

> **成熟变色的两种表达**：
> 1. **两批贴图**（未熟批 + 成熟批）：用 `immature_color` / `ripe_color` 各出一张。
> 2. **一批贴图 + 状态层**：用 `color.tint`（`state: fruiting`）在着色器里做插值。
> 两者可以并存，但**同一批次内 `orientation` 必须一致**（V-26）。

---

### 3.4 模块 F / G / H · `pattern` / `deformation` / `material`

#### 3.4.1 `pattern`（12 字段）

**字段来源**：`schemas/fruit.schema.json#properties/pattern`

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `pattern_type` | 图案类型 | 枚举 9 值 | 选择图案生成器，裁剪在 Mask 内 | Albedo 图案层 | 网格 | 承通用 |
| `pattern_position` | 图案分布区间 | 枚举 5 值 | 沿长轴的权重区间 | Albedo | 网格 | 承通用 |
| `spot_count` | 斑点数量 | 整数 `0`–`500` | 泊松盘采样 | Albedo | 网格 | 承通用 |
| `spot_size` | 斑点大小范围 | 子对象：`min` / `max`，各 `0.0005`–`0.2` | 逐斑点采样半径 | Albedo | 网格 | 承通用 |
| `spot_shape` | 斑点形状 | 枚举 4 值 | 遮罩形状 | Albedo | 网格 | 承通用 |
| `spot_color` | 斑点颜色 | HSL / RGB（可空） | 逐斑点色 | Albedo | 网格 | 承通用 |
| `pattern_color` | 图案统一色 | HSL / RGB（可空） | 覆盖 `spot_color` | Albedo | 网格 | 承通用 |
| `stripe_direction` | 条纹走向 | 枚举 4 值 | 条纹方向场 | Albedo | 网格 | 承通用 |
| `stripe_width` | 条纹宽度 | 数值 `0.0`–`1.0` | 相对半宽 | Albedo | 网格 | 承通用 |
| `stripe_spacing` | 条纹间距 | 数值 `0.0`–`1.0` | 条纹周期 | Albedo | 网格 | 承通用 |
| `pattern_feather` | 图案边缘羽化 | 数值 `0.0`–`1.0` | 图案层 alpha 的边缘衰减 | Albedo | 网格 | 承通用 |
| `pattern_seed` | 图案随机种子 | 整数 | 覆盖路径派生值 | Albedo | 网格 | 承通用 |

#### 3.4.2 `deformation`（8 字段）

**字段来源**：`schemas/fruit.schema.json#properties/deformation`

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `cup_shape` | 三维弯曲形态 | 枚举 9 值 | 果体基型的修正（`campanulate` 可表达钟形果） | 降级：轮廓投影 | 网格 | 承通用 |
| `cup_depth` | 弯曲深度 | 数值 `0.0`–`1.0` | 弯曲幅度 | 降级 | 网格 | 承通用 |
| `longitudinal_curve` | 纵向弯曲 | 数值 `-1.0`–`1.0`；**正 = 向 +Z 拱起，负 = 向 -Z 弯垂** | 果体沿主轴的弯（弯曲果） | 降级：投影偏移 | 网格 | 符号承 `00` §3.4 |
| `transverse_curl` | 横向卷曲 | 数值 `-1.0`–`1.0` | 果体的横向弯 | 降级 | 网格 | 同 |
| `wrinkle_amount` | 褶皱强度 | 数值 `0.0`–`1.0` | 干果的收缩褶皱 | 降级：明暗斑驳 | 网格 | 承通用 |
| `wrinkle_frequency` | 褶皱频率 | 数值 `1.0`–`40.0` | 褶皱场基频 | 降级 | 网格 | 承通用 |
| `thickness` | 果皮 / 壳体厚度 | 数值 `0.0005`–`0.1`；归一化，相对 `ref_length` | 沿法线挤壳（**与 `pericarp_thickness` 区别：本字段是几何实体化，后者是结构比例**） | 降级：边缘暗带 | 网格 | 承通用。**schema default `0.015`** |
| `edge_wave_2d` | 2D 边缘起伏 | 数值 `0.0`–`1.0` | 果实轮廓的轻微不规则 | Mask 轮廓波动 | 网格 | 承通用 |

#### 3.4.3 `material`（12 字段）

**字段来源**：`schemas/fruit.schema.json#properties/material`

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `roughness` | 表面粗糙度 | 数值 `0.02`–`1.0` | Roughness 标量 | Roughness | 网格 | **schema default `0.5`**。果皮高、蜡果低 |
| `gloss_strength` | 高光强度 | 数值 `0.0`–`1.0` | 高光强度（**成熟果的高光是"新鲜感"的主要来源**） | Roughness | 网格 | 承通用 |
| `gloss_size` | 高光范围 | 数值 `0.0`–`1.0` | 高光宽散 / 窄紧 | Roughness | 网格 | 承通用 |
| `clearcoat` | 清漆层强度 | 数值 `0.0`–`1.0` | 蜡被层 | 不落贴图 | 网格 | 承通用 |
| `sss_strength` | 次表面散射强度 | 数值 `0.0`–`1.0` | 散射强度（**果肉的透光是核心光学特征**） | SSS 通道 | 体积散射 | 承通用 |
| `sss_tint` | 背光散射色 | HSL / RGB（可空） | 散射色 | SSS | 网格 | 承通用 |
| `velvet_sheen` | 绒面定向柔光 | 数值 `0.0`–`1.0` | Sheen（绒毛果） | Sheen | 网格 | 承通用 |
| `color_attenuation` | 边缘 / 厚度处颜色加深衰减 | 数值 `0.0`–`1.0` | 沿厚度方向的吸收 | Albedo 边缘衰减 | 网格 | 承通用 |
| `surface_noise_on_roughness` | 粗糙度微观变化强度 | 数值 `0.0`–`1.0` | Roughness 微观噪声 | Roughness | 网格 | 承通用 |
| `anisotropy` | 各向异性 | 数值 `0.0`–`1.0` | 沿棱 / 纵纹的定向高光 | Roughness | 网格 | 承通用 |
| `normal_strength` | 法线强度总控 | 数值 `0.0`–`2.0` | Normal 整体倍率 | Normal | 网格 | 承通用 |
| `translucency` | 整体薄透程度 | 数值 `0.0`–`1.0` | 薄透总量；**与 `sss_strength` 不同** | SSS 总量 | 网格 | 承通用 |

---

### 3.5 模块 A · `geometry`（种子整体几何）

**字段来源**：`schemas/seed.schema.json#properties/geometry`（27 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `seed_shape` | 种子形状 | 枚举 12 值：`reniform` 肾形 / `spherical` 圆形 / `elliptic` 椭圆形 / `oblong` 长圆形 / `oblate` 扁球形 / `lenticular` 透镜形 / `cordate` 心形 / `obovate` 倒卵形 / `pyramidal` 三角锥形 / `banana` 香蕉形 / `discoid` 圆盘状 / `acicular` 针状 | 种子的轮廓生成器（承 `01` §8.8） | Mask | 网格 | **已入 schema**。**一级辨识特征**（`00` §8.2） |
| `outline_shape` | 种子轮廓（与 `seed_shape` 同值域） | 枚举 12 值（与 `seed_shape` 相同） | 轮廓生成器 | Mask | 网格 | **已入 schema**。`01` §6.2 规则：两者**可同时存在**——`outline_shape` 用于生成轮廓，`seed_shape` 用于检索与分类 |
| `thickness` | 种子厚度 | 数值 `0.0`–`1.0`；归一化，相对 `ref_length` | 种子的扁 / 厚程度（透镜形 vs 球形） | 降级：边缘暗带 | 网格 | **已入 schema**。**种子厚度的形态学意义极大**（扁平 vs 球状是鉴定特征） |
| `volume_ratio` | 体积 / 长径比 | 数值 | 体积系数（由 `thickness` 与 `length_width_ratio` 推导） | 不落贴图 | 网格 | **已入 schema** |
| `shape_spline` | 种子形状样条 | `T_FIELD`：`spline` + `control_points` + `interpolation` | 种子的精细轮廓控制 | Mask | 网格 | **已入 schema** |
| `hilum_position` | 种脐位置 | 字符串（自由；词表 `hilum_type` 5 值 `punctate` / `linear` / `oval` / `raised` / `sunken`） | 种脐在种子上的位置 / 形态 | Albedo（种脐色）+ Normal | 网格 | **已入 schema**（自由串）。**词表待入**（§9.4 B-1）。**种脐位置是种子鉴定的第一判据** |
| `micropyle_position` | 种孔位置 | 字符串（自由；词表 `micropyle_type` 2 值 `distinct` / `covered`） | 种孔的可见性 | Albedo | 网格 | **已入 schema**（自由串）。**词表待入**（§9.4 B-2） |
| `has_raphe` | 有无种脊 | 布尔 | 种脊（珠柄遗迹的隆起）的生成 | Normal | 网格 | **已入 schema** |
| `dormancy` | 休眠类型 | 字符串（自由；词表 `seed_dormancy` 6 值 `none` / `orthodox` / `recalcitrant` / `viability_short` / `viability_long`） | 休眠策略标签（不直接影响外观，但影响采集后的保存） | 不落贴图 | — | **已入 schema**（自由串）。**词表待入**（§9.4 B-3） |
| `viability_months` | 种子寿命（月） | 整数 `0`–`600` | 种子保持发芽能力的时间 | 不落贴图 | — | **已入 schema** |
| `seed_count_per_fruit` | 每果种子数 | 整数 `0`–`10000` | 单个果实内的种子数（**从果实档案引用**） | 不落贴图 | 装配 | **已入 schema** |
| `appendage` | 附属物类型 | 字符串（自由；词表 `seed_appendage` 8 值 `none` / `aril` / `caruncle` / `coma` / `wing` / `tail` / `elaiosome` / `strophiole`） | 附属物的生成器（翅 / 冠毛 / 假种皮 / 油质体 / 种阜） | Mask | 网格 | **已入 schema**（自由串）。**词表待入**（§9.4 B-4） |
| `appendage_length` | 附属物长度 | 数值 `0.0`–`5.0`；归一化，相对 `ref_length` | 附属物的长度（冠毛 / 翅） | Mask | 网格 | **已入 schema** |
| `appendage_width` | 附属物宽度 | 数值 `0.0`–`5.0`；归一化，相对 `ref_length` | 附属物的宽度（翅宽） | Mask | 网格 | **已入 schema** |

#### 3.5.1 种子专有字段（待补）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `has_caruncle` | 有无种阜 | 布尔 | 种阜（种脐旁的附属物）的生成开关 | Mask + Albedo | 网格 | **已入 schema v1.0**（§9.4 A-8）。承 `01` §6.2 `seed.has_caruncle` |
| `caruncle_size` | 种阜大小 | 数值 `0.0`–`1.0` | 种阜的相对大小 | Mask | 网格 | **已入 schema v1.0**（§9.4 A-8） |
| `rib_count` | 种子的脊 / 肋数 | 整数 `0`–`50` | 种子表面棱脊的数量（与 `surface.seed_texture: ribbed` 配套） | Normal | 网格 | **已入 schema v1.0**（§9.4 A-9）。承 `01` §6.2 `seed.rib_count` |
| `rib_height_ratio` | 脊高（相对种子半径） | 数值 `0.0`–`0.5` | 棱脊的凸出量 | Normal | 网格 | **已入 schema v1.0**（§9.4 A-9） |
| `embryo_type` | 胚的形态 | 枚举：`monocot` 单子叶 / `dicot` 双子叶 / `curved` 弯胚 / `horseshoe` 马蹄形胚 | 胚的类型标签（**不做胚的解剖建模**，只做检索标签） | 不落贴图 | — | **已入 schema v1.0（枚举）**（§9.4 A-10）。承 `01` §3.2：种子黑名单含「不做种子的胚与胚乳解剖」 |
| `cotyledon_count` | 子叶数 | 整数 `0`–`4` | 子叶数（0 = 无胚粒） | 不落贴图 | — | **已入 schema v1.0**（§9.4 A-10） |
| `endosperm_type` | 胚乳类型 | 枚举：`none` 无胚乳 / `starchy` 淀粉质 / `oily` 油质 / `horny` 角质 | 胚乳类型标签（不直接影响外观） | 不落贴图 | — | **已入 schema v1.0（枚举）**（§9.4 A-11） |
| `aril_present` | 有无假种皮 | 布尔 | 假种皮（外被肉质层）的生成 | Albedo + SSS | 网格 | **已入 schema v1.0**（§9.4 A-12） |

---

### 3.6 模块 D / E / F · 种子的 `surface` / `color` / `pattern`

#### 3.6.1 `surface`（4 字段）

**字段来源**：`schemas/seed.schema.json#properties/surface`

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `seed_texture` | 种皮纹理 | 枚举 10 值：`smooth` 光滑 / `reticulate` 网纹 / `tuberculate` 具瘤 / `verrucose` 具疣 / `spiny` 具刺 / `ribbed` 具棱 / `maculate` 斑点状 / `striate` 条纹状 / `foveolate` 蜂窝状 / `rugose` 皱缩 | 选择种皮纹理生成器：`reticulate` = 网纹（细胞壁网）；`tuberculate` = 瘤状凸起；`verrucose` = 疣；`foveolate` = 蜂窝小凹；`rugose` = 皱缩 | Normal + Albedo | 网格 | 承 `01` §8.9。**一级辨识特征**（`00` §8.2：种子二级辨识含"脊 / 肋类型"） |
| `surface_quality` | 表面质感 | 枚举 7 值 | 映射到 `material` | Roughness | 网格 | 承通用 |
| `micro_noise_frequency` | 微观频率 | 数值 `1.0`–`500.0` | 微观噪声频率 | Normal | 网格 | 承通用 |
| `micro_noise_amplitude` | 微观幅度 | 数值 `0.0`–`1.0` | 微观噪声幅度 | Normal | 网格 | 承通用 |
| `striation_direction` | 条纹方向 | 枚举 5 值 | 条纹方向场 | Normal | 网格 | 承通用 |

#### 3.6.2 `color`（17 字段）

**字段来源**：`schemas/seed.schema.json#properties/color`

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `pigment_class` | 色素族 | 数组，6 值 | 色域约束器 | Albedo | 网格 | 承通用 |
| `base_color` | 种皮基色 | HSL / RGB | 主色（**一级辨识特征**） | Albedo 基底 | 网格 | 承通用 |
| `gradient_axis` | 渐变方向 | 枚举 4 值 | 方向梯度场 | Albedo | 网格 | 承通用 |
| `gradient_strength` | 渐变幅度 | 数值 `0.0`–`1.0` | 端色混合权重 | Albedo | 网格 | **default `0.0`** |
| `color_apex` / `color_base` | 端色 | HSL / RGB | 端点色（种脐端 vs 种尖端） | Albedo | 网格 | 承通用 |
| `base_blotch` | 基部色晕 | 子对象 | 基部斑块 | Albedo | 网格 | 承通用 |
| `edge_band` | 边缘色带 | 子对象 | 内缩色带 | Albedo | 网格 | 承通用 |
| `color_variation_noise` | 色斑驳 | 子字段 | 低频场 | Albedo | 网格 | `amplitude` **default `0.05`** |
| `translucent_tint` | 透光色 | HSL / RGB | 薄种皮的透射色 | SSS | 网格 | 承通用 |
| `color_shift` / `color_mix` | 色彩修饰 | 子对象 | HSL 加法 / 线性插值 | Albedo | 网格 | 承通用 |
| `tint` | 状态色叠加 | 子对象 | 状态层 | Albedo | 网格 | 承通用 |
| `hilum_color` | **种脐颜色** | HSL / RGB（可空） | 种脐疤的独立色（**通常比种皮深，是识别种脐的视觉锚点**） | Albedo | 网格 | **已入 schema**。种脐是鉴定第一判据，因此需要独立色 |
| `appendage_color` | **附属物颜色** | HSL / RGB（可空） | 冠毛 / 翅 / 假种皮的独立色（**常与种皮显著不同**） | Albedo | 网格 | **已入 schema** |

#### 3.6.3 `pattern`（12 字段）

**字段来源**：`schemas/seed.schema.json#properties/pattern` —— **与通用 `pattern` 完全同构，零改动**（`pattern_type` / `pattern_position` / `spot_count` / `spot_size` / `spot_shape` / `spot_color` / `pattern_color` / `stripe_direction` / `stripe_width` / `stripe_spacing` / `pattern_feather` / `pattern_seed`）。

> 种皮的斑点 / 条纹（如某些豆科种子的彩色斑纹）是**稳定的种源特征**，因此走 `pattern` 模块，而不是"变体"。

---

### 3.7 `attachment` / `assembly` / `absolute`

#### 3.7.1 `attachment`（8 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `attachment_type` | 着生方式 | 字符串（自由；fruit schema 未收窄枚举） | 决定装配排布算法 | 不落贴图 | 装配 | **已入 schema v1.0**（应收窄为 `attachment_type` 14 值枚举，§9.4 A-13） |
| `insertion_point` | 着生点 | 三元组，归一化到父级 `ref_length` | 子器官原点在父级局部坐标中的位置 | 不落贴图 | 装配 | 必须在父级 `[-1,1]³` 内（A-02） |
| `insertion_axis` | 着生轴方向 | 三元组，单位向量 | 子器官 `+Y` 的默认方向 | 不落贴图 | 装配 | 单位向量（A-03） |
| `parent_organ_code` | 母体器官 code | 字符串 | 装配图父节点标识 | 不落贴图 | — | — |
| `attachment_angle_deg` | 与母体的夹角 | 数值 `-180`–`180`（度） | 器官相对母体轴的固定倾角 | 不落贴图 | 装配旋转 | — |
| `is_free` | 是否游离 | 布尔 | 自然状态下是否脱离母体 | 不落贴图 | — | 果实成熟后通常 `true` |
| `is_detachable` | 是否可剥离 | 布尔 | 能否单片剥离 | 不落贴图 | — | 果实 / 种子 `true` |
| `detachment_notes` | 剥离说明 | 自由文本 | 记录剥离手法（如"沿果柄痕切下，保留果脐"） | 不落贴图 | — | 元数据（`T_STR`） |

#### 3.7.2 `assembly`（13 字段，含 `whorls`）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `count` | 子器官数 | 整数 `0`–`100000` | 果实数 / 种子数 | 不落贴图 | 装配 | — |
| `count_distribution` | 数量分布 | 对象 | 按 §3.6.3 采样 | 不落贴图 | 装配 | — |
| `radial_start_deg` / `radial_step_deg` / `radial_jitter_deg` | 环状排列 | 数值 | 果实 / 种子的簇集排布 | 不落贴图 | 装配 | `radial_step_deg` 由 `count` 推导 |
| `tilt_deg` / `tilt_jitter_deg` | 张开角 | 数值 | 果实下垂角 | 不落贴图 | 装配 | — |
| `scale` / `scale_jitter` | 缩放 | 数值 | 相对母枝尺度 | 不落贴图 | 装配 | `> 0`（A-07） |
| `phase` | 相位偏移 | 数值 `0`–`1` | 打破规则性 | 不落贴图 | 装配 | — |
| `distribution` | 散布分布 | 对象（`method` / `density` / `min_distance` / `domain` / `edge_fade`） | 果实 / 种子在簇内的散布 | 不落贴图 | 装配 | `method` 8 值；果簇常用 `clustered` |
| `parent` | 父级 | 对象 `{organ_code, instance_id}` | 所属果序 / 果实 | 不落贴图 | 装配 | — |
| `whorls` | 多轮结构 | 数组 | 多轮着生 | 不落贴图 | 装配 | **已入 schema v1.0** |

#### 3.7.3 `absolute`（5 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `ref_length_mm` | 参考长度（毫米） | 数值 `> 0`；唯一顶层 `_mm` 锚点（V-07 / V-30） | 换算基准 | 不落贴图 | 换算 | — |
| `length_mm` | 实测长（毫米） | 数值 `> 0` | 校验用 | 不落贴图 | 换算 | V-24 |
| `width_mm` | 实测宽（毫米） | 数值 `> 0` | 校验用 | 不落贴图 | 换算 | V-24 |
| `height_mm` | 实测厚（毫米） | 数值 `> 0` | 校验用 | 不落贴图 | 换算 | V-24 |
| `mass_mg` | 干重（毫克） | 数值 `> 0` | 体量参考（**种子的大小与重量是鉴定辅助信息**） | 不落贴图 | — | 辅助检索 |

---

## 4. 程序化生成流程（参数如何流到画面）

### 4.1 果实的主干流程（类型驱动的参数化实体）

```
              ┌─ meta.global_seed
              │  (子种子 = hash32(seed ‖ "::" ‖ 路径))
              ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 1 · 果实类型 → 默认参数集                              │
│   fruit_type   → 查表得到默认组合：                          │
│                  dehiscence / locule_count / fruit_texture /  │
│                  附属物 / 室壁结构                           │
│   → 后续各阶段的初始值                                      │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 2 · 果体基型                                          │
│   outline_shape  → 轮廓生成器（球 / 椭球 / 长圆 / 扁球 /      │
│                    肾形 / 心形 / 倒卵形）                    │
│   surface_spline → 精细轮廓修正                             │
│   → 果体的三维母体（超椭球族）                              │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 3 · 裂口结构                                          │
│   rib_count    → 纵棱数（同时决定纵裂缝数）                  │
│   lobe_count   → 瓣状分片                                  │
│   locule_count → 内部室（只用于开裂推断与体积）              │
│   → 在母体上叠加棱与瓣的凹凸场                              │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 4 · 端部特征                                          │
│   apex_feature → 果顶（喙 / 尖 / 乳突 / 冠 / 凹）            │
│   base_feature → 果基（凹 / 脐 / 宿存萼）                   │
│   umbilicus_type → 果脐疤痕                                │
│   pedicel_length / pedicel_diameter → 果柄                 │
│   （Class-A 特写中果柄与附属萼被切除）                       │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 5 · 开裂方式                                          │
│   dehiscence → 决定裂缝 / 孔 / 环裂盖的生成                 │
│   （none = 不生成任何开裂结构）                              │
│   → 裂缝从顶端 / 缝线 / 孔口延伸                            │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 6 · 果皮与表面（模块 D）                               │
│   fruit_texture  → 选择表皮纹理生成器                       │
│   wart_count / gland_count → 疣与腺点                       │
│   pubescence_density → 绒毛层（=0 则跳过）                   │
│   has_bloom → 白粉层（Albedo + Roughness）                   │
│   → Normal / Roughness                                    │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 7 · 色彩（模块 E + F）                                 │
│   immature_color → 未熟批 Albedo 基底                        │
│   ripe_color / base_color → 成熟批 Albedo 基底              │
│   gradient_* → 渐变；base_blotch / edge_band → 柔边叠加      │
│   color.tint (state: fruiting) → 状态插值层                 │
│   pattern_* → 图案层                                        │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 8 · 形变 + 材质                                       │
│   deformation.* → 果体形变（弯曲 / 褶皱）                    │
│   thickness → 沿法线挤壳（果皮实体）                        │
│   material.* → Shader 参数                                  │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
        ┌─────────────────┴─────────────────┐
        ▼                                   ▼
  ┌──────────────┐                   ┌──────────────┐
  │ 2D 贴图输出  │                   │ 3D 网格输出  │
  │ (u,v) =      │                   │ nu×nv 顶点阵 │
  │  (X,Y)/ref   │                   │ 同参数域     │
  └──────────────┘                   └──────────────┘
```

### 4.2 种子与果实的流程差异

种子的流程**少了阶段 1、5**（无类型默认值、无开裂），**增加了附属物阶段**：

```
种子流程 = 果实流程 - [类型默认值, 开裂] + [附属物生成, 种脐/种孔定位]
```

**附属物生成**（`appendage`）：

| `appendage` 值 | 生成物 | 位置 |
|---|---|---|
| `wing` | 翅（薄的膜质延伸） | 沿种子的两侧或周缘 |
| `coma` | 冠毛（丛生的细毛） | 种子的一端（常为种脐端） |
| `tail` | 尾（喙状延伸） | 种子的一端 |
| `aril` | 假种皮（肉质外被） | 包裹种子的一部分 |
| `caruncle` | 种阜（种脐旁的瘤状附属物） | 种脐附近 |
| `elaiosome` | 油质体（蚂蚁搬运的油质附属物） | 种脐附近 |
| `strophiole` | 假种皮（种孔上的盖状物） | 种孔处 |
| `none` | 无 | — |

### 4.3 输出通道

| 通道 | 适用 | 内容 |
|---|---|---|
| Albedo | ✔ 必填 | 固有色（基色 + 渐变 + 色晕 + 斑纹） |
| Mask | ✔ 必填 | 严格二值（0 / 255），所有其他层的裁剪域 |
| Normal | ✔ 3D 管线必填 | 切线空间法线，RGB 编码，绿色向上 +Y |
| Roughness | ✔ 3D 管线必填 | 灰度粗糙度 |
| SSS / Translucency | ✔ 果实关键 | 果肉的透光 |

### 4.4 装配流程（种子 → 果实 → 植株）

| 层级 | 输入 | 过程 | 输出 |
|---|---|---|---|
| 种子 → 果实 | 种子档案 + `assembly.count` = `fruit.seed_count` | ① 在果实内部按 `locule_count` / `placenta_type` 的位置散布种子 ② 每粒种子随机取向 | 果实内的种子实例列表 |
| 果实 → 植株 | 果实档案 + `attachment`（`insertion_point` = 果柄着生点 / `count` / `distribution`） | ① 按 `distribution.method` 在果簇内散布 ② 每处放一果 ③ 应用 `tilt_deg`（下垂） | 果簇实例列表 |

**确定性**（`00` §10.4）：`assemble(assembly_profile, global_seed) → instance_list`；子种子路径 = `"assembly.{parent_id}.{child_organ_code}.{index}"`。

---

## 5. 2D 贴图 ↔ 3D 网格的降级关系

### 5.1 统一坐标

**2D 与 3D 共用同一局部坐标系，不做二次转换**（`00` §2.6）。

| 维度 | 2D 贴图 | 3D 网格 | 关系 |
|---|---|---|---|
| 长轴 | V 轴向上 | +Y | 1:1 |
| 横轴 | U 轴向右 | +X | 1:1 |
| 深度 | 不可表达 | +Z | 2D 是 3D 在 Z=0 平面的投影 |
| 朝向 | `orientation` 指定 | 同一 `orientation` 生成后再摆位 | 一致 |
| 正面 | `face: adaxial` | 同 | 一致 |

**投影规则**：从 `+Z` 侧沿 `-Z` 方向**正交投影**；**不做透视投影**。

```
u_uv = s = x_geom + 0.5        // 几何横坐标 [-0.5, 0.5] → 贴图 U [0,1]
v_uv = t = y_geom             // 长轴，两边一致，V=0 为基部
```

### 5.2 逐字段降级表

| 参数 | 3D 侧表达 | 2D 侧降级 | 降级强度 |
|---|---|---|---|
| `geometry.outline_shape` / `surface_spline` | 果体轮廓 | **无损** | 无 |
| `geometry.fruit_type` | 结构选择器 | **有损** → 2D 中只体现为轮廓 + 表面纹理的组合；**类型信息需靠元数据保留** | 高 |
| `geometry.dehiscence` | 裂缝几何 | **部分** → 裂缝在 2D 中可见（Mask 上的缺口），但裂缝深度丢失 | 中 |
| `geometry.rib_count` / `lobe_count` | 棱与瓣 | **部分** → 棱在 2D 中表现为轮廓的波状起伏 | 中 |
| `geometry.locule_count` | 内部室 | **不可表达**（内部结构） | 不可降级 |
| `geometry.seed_count` | 种子实例 | **不可表达**（内部） | 不可降级 |
| `geometry.pedicel_length` / `pedicel_diameter` | 果柄 | **去除**（Class-A 特写中不生成） | 去除 |
| `geometry.apex_feature` / `base_feature` | 端部形态 | **无损** | 无 |
| `geometry.umbilicus_type` | 果脐 | **无损**（Albedo + Normal） | 无 |
| `geometry.pericarp_thickness` / `fleshy_layer_thickness` / `stone_thickness` | 壳体分层 | **有损** → 边缘色带 / 暗带 | 高 |
| `geometry.appendage_type` | 附属物 | **无损**（Mask + 网格） | 无 |
| `geometry.unit_count` / `unit_fusion_type` | 聚合结构 | **有损** → 2D 中子单位边界可见，融合方式不可见 | 中 |
| `surface.fruit_texture` | 表皮纹理 | **有损** → Normal 层 | 中 |
| `surface.has_bloom` / `wart_count` / `gland_count` | 表皮特征 | **无损**（Albedo + Normal） | 无 |
| `surface.pubescence_density` | 毛几何 | **有损** → Normal + 边缘毛 | 高 |
| `color.base_color` / `immature_color` / `ripe_color` | 网格基色 | **无损**（Albedo 层） | 无 |
| `color.hilum_color` / `appendage_color` | 局部色 | **无损**（Albedo 层） | 无 |
| `pattern.*` | 表面图案 | **无损**（Albedo 层） | 无 |
| `material.*` | Shader 参数 | **部分** → Roughness / SSS | 低 |
| `geometry.seed_shape` / `thickness` | 种子轮廓与扁度 | **部分** → 厚度在 2D 中只体现为边缘暗带 | 中 |
| `surface.seed_texture` | 种皮纹理 | **有损** → Normal 层 | 中 |
| `geometry.hilum_position` / `micropyle_position` | 种脐与种孔 | **无损**（Albedo + Normal） | 无 |
| `geometry.appendage` / `appendage_length` / `appendage_width` | 附属物 | **无损** | 无 |

### 5.3 UV 一致性

| 项 | 约定 |
|---|---|
| UV 域 | `[0,1]²`（贴图坐标），几何横坐标 `x ∈ [-0.5, +0.5]` |
| UV 原点 | `(0,0)` = 贴图左下角（OpenGL 约定），`v` 向上 |
| 器官占位 | 主体居中，最大跨度占画幅 **70%**（内容边界 `0.15`–`0.85`） |
| 网格顶点 | `nu` 默认 16（横向）、`nv` 默认 32（长轴），`v = 0` 为基部 |
| 种子的 UV 旋转 | **种子常需旋转到种脐朝下**；因为原点就在种脐，`orientation: apex_up` 天然满足，无需额外旋转 |
| 果实的 UV 旋转 | 果子的 UV 缝（接缝）放在背向观察者一侧 |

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

> **果实特有的回退层**：**`fruit_type` 的默认值表**（§3.1.1）是**类型派生的默认值**——当 `dehiscence` / `locule_count` / `fruit_texture` 为 `null` 时，先查 `fruit_type` 的默认组合，再走上面的四层链。这是 §4.3 的**领域扩展**，需在实现时显式声明。

### 6.3 本器官的 schema default 清单

| 字段 | 默认值 | 层级 | 备注 |
|---|---|---|---|
| `geometry.asymmetry_amount` | `0.0` | 1 | 默认对称 |
| `geometry.face` | `adaxial` | 1 | 果实 / 种子必须有 |
| `geometry.uv_mode` | `full` | 1 | — |
| `geometry.orientation` | `apex_up` | 1 | 果顶 / 种尖朝上；批量表内必须唯一（V-26） |
| `color.gradient_strength` | `0.0` | 1 | 默认纯色 |
| `color.color_variation_noise.amplitude` | `0.05` | 1 | 弱斑驳 |
| `deformation.thickness` | `0.015` | 1 | 中等厚 |
| `material.roughness` | `0.5` | 1 | 中性 |

### 6.4 置信度分级与强制要求

| 级别 | code | 判定标准 | 强制要求 |
|---|---|---|---|
| **A** 实测标定 | `A` | 采集台 / 标本测量直接得出 | 必须带 `evidence`，`source_type ∈ {capture_rig, measurement, herbarium_specimen}` |
| **B** 志书转写 | `B` | 志书 / Flora 文字描述转写 | 必须带 `evidence`，`source_type ∈ {flora, monograph, database}` |
| **C** 工程估计 | `C` | 依据近缘种 / 类群典型值估计 | 必须带 `estimate_basis` |
| **D** 占位 | `D` | 尚未填写 | **不得进入正式产物** |

> **发布检查**：`D` 级计数必须为 0 才可发布（V-19）。

### 6.5 果实 / 种子的辨识优先级（`00` §8.2）

| 器官 | 一级（必须正确） | 二级（强辨识） | 三级（细节真实） |
|---|---|---|---|
| **果实** | `geometry.fruit_type` + `geometry.outline_shape` + `color.base_color` | `geometry.dehiscence` 裂开方式 + `surface.fruit_texture` 表面纹理类型 | `surface.*` + `pattern.*` |
| **种子** | `geometry.seed_shape` + `surface.seed_texture` | `color.base_color` + 脊 / 肋类型 | `pattern.*` + 微纹 |

> 一级字段的 confidence 必须 ≥ B（V-18）；一级参数**禁止**随机扰动超过 ±2%。

---

## 7. 数据采集清单

> **本项目只建模板，不填物种数据**（`01` §1.3）。本节定义**采什么、怎么测**，不含任何物种参数值。

### 7.1 采集方法与等级

| 方法 | `source_type` | 可支撑等级 | 采集内容 | 局限 |
|---|---|---|---|---|
| **标准采集台实拍** | `capture_rig` | **A** | 果实 / 种子的正俯视微距照片（纯黑底） | 需固定；仅限可剥离的成熟器官 |
| **仪器实测** | `measurement` | **A** | 卡尺量果长 / 果宽 / 果厚 / 柄长；数种子数 / 室数 | 破坏性；果实需干燥后量 |
| **种子解剖镜检** | `measurement` / `capture_rig` | **A** | 解剖镜下观察种脐、种孔、附属物、种皮纹饰 | 需逐粒观察；耗时 |
| **腊叶标本** | `herbarium_specimen` | **A**（限轮廓） | 标本上的果实（常被压扁） | 压制改变立体形态与颜色 |
| **志书文字** | `flora` / `monograph` | **B** | 形态描述（果实类型、"蓇葖果"、"蒴果"、"宿存萼"） | 文字转写有歧义 |
| **结构化数据库** | `database` | **B** | POWO / eFloras 条目 | 字段名不同，需转写 |
| **野外照片** | `photo` | C（限轮廓与比例） | 形态参照 | 颜色不可靠 |
| **类群典型值** | `template` / `engineering_estimate` | 最高 C | 同科近缘种的典型值 | 必须带 `estimate_basis` |

### 7.2 果实的逐字段采集清单

| 字段 | 采什么 | 怎么测 | 归一化基准 | 典型等级 |
|---|---|---|---|---|
| `fruit_type` | 果实类型 | 解剖 + 判读（对照 F1–F13 定义） | — | A / B |
| `outline_shape` | 外形 | 采集台照片 + 卡尺比对 | — | A / B |
| `dehiscence` | 开裂方式 | 观察成熟果的开裂状态（横裂缝 / 纵裂缝 / 顶孔 / 环裂盖） | — | A / B |
| `rib_count` | 棱数 | 环绕数棱 | — | A |
| `lobe_count` | 裂片数 | 数瓣状分片 | — | A |
| `locule_count` | 室数 | 横切计数（**破坏性**） | — | A / B |
| `seed_count` | 种子数 | 剖果计数 | — | A |
| `pedicel_length` / `pedicel_diameter` | 柄长 / 柄径 | 卡尺量 | `ref_length` | A |
| `appendage_type` | 附属物类型 | 判读（翅 / 芒 / 宿存萼） | — | A / B |
| `apex_feature` / `base_feature` | 顶 / 基特征 | 判读 | — | A / B |
| `umbilicus_type` | 果脐类型 | 判读 | — | A / B |
| `pericarp_thickness` / `fleshy_layer_thickness` / `stone_thickness` | 果皮分层厚度 | 剖面量测（**破坏性**） | `ref_length` | A |
| `unit_count` / `unit_fusion_type` | 聚合果子单位 | 计数 + 判读结合方式 | — | A / B |
| `fruit_texture` | 果皮质地 | 放大镜 / 显微判读 | — | A / B |
| `has_bloom` | 有无白粉 | 近摄照片判读（**注意与霉变区分**） | — | A / B |
| `wart_count` / `gland_count` | 疣数 / 腺点数 | 近摄计数 | — | A |
| `pubescence_density` | 被毛密度 | 显微视野内毛的根数 / 面积 | 单位面积 | A |
| `base_color` / `ripe_color` | 成熟色 | 采集台照片 + 标准色卡校正 | — | A |
| `immature_color` | 未熟色 | 田间青果期采集台照片 | — | A |
| `pattern_type` / `pattern_position` | 图案类型 / 位置 | 判读 + 定位 | — | A / B |
| `roughness` | 粗糙度 | 反射光高光形态判读 | — | A / C |

### 7.3 种子的逐字段采集清单

| 字段 | 采什么 | 怎么测 | 归一化基准 | 典型等级 |
|---|---|---|---|---|
| `seed_shape` | 种子形状 | 解剖镜观察 + 照片比对 | — | A / B |
| `thickness` | 种子厚度 | 卡尺量（**薄种子用显微测微尺**） | `ref_length` | A |
| `seed_texture` | 种皮纹理 | 解剖镜 / 显微判读（网纹 / 瘤 / 疣 / 蜂窝 / 皱缩） | — | A / B |
| `hilum_position` | 种脐位置 / 形态 | 解剖镜观察种脐的形状与位置 | — | A / B |
| `micropyle_position` | 种孔 | 解剖镜观察（可见 / 被盖） | — | A / B |
| `has_raphe` | 有无种脊 | 解剖镜观察 | — | A / B |
| `appendage` | 附属物类型 | 解剖镜判读（翅 / 冠毛 / 尾 / 假种皮 / 种阜 / 油质体） | — | A / B |
| `appendage_length` / `appendage_width` | 附属物尺寸 | 卡尺 / 显微量测 | `ref_length` | A |
| `dormancy` | 休眠类型 | 萌发试验（**耗时长**） | — | A / B |
| `viability_months` | 种子寿命 | 定期发芽试验 | — | A / C |
| `embryo_type` / `cotyledon_count` | 胚形态 / 子叶数 | 解剖镜（**只做粗判，不做显微解剖**） | — | A / B |
| `endosperm_type` | 胚乳类型 | 解剖镜 | — | A / B |
| `base_color` | 种皮基色 | 采集台照片 + 标准色卡校正 | — | A |
| `hilum_color` | 种脐色 | 采集台局部取色 | — | A |
| `appendage_color` | 附属物色 | 采集台局部取色 | — | A |
| `rib_count` / `rib_height_ratio` | 脊数 / 脊高 | 显微量测 | `ref_length` | A |
| `mass_mg` | 千粒重 | 称量（100 粒 × 10 组） | 毫克 | A |

### 7.4 自建标准采集台（最小配置）

| 项 | 要求 |
|---|---|
| 光源 | 均匀柔和漫射光 |
| 背景 | 纯黑 `#000000`（Class-A） |
| 参照物 | 标准色卡 + 毫米比例尺 |
| 视角 | 正俯视，无透视倾斜 / 俯仰 / 侧转 |
| 朝向 | 果顶朝上 / 种尖朝上；**种子额外要求种脐朝下** |
| 分辨率 | 2048×2048 |
| 禁止 | 文字、编号、标签、水印、品牌标识；卡通化 / 奇幻配色 / 虚构植物 |

> **果实贴图的两个硬约束**：
> 1. **果柄去除**（`00` §9.3）——与瓣基 / 叶柄残留同类问题。
> 2. **成熟度统一**——同一批次内果实必须处于同一成熟阶段，否则 `base_color` 失去可比性（V-26 精神延伸）。

> **种子贴图的三个硬约束**：
> 1. **种脐朝下**（诊断特征）。
> 2. **一粒一格**——种子很小，必须保证每格一粒、大小相近、互不重叠。
> 3. **附属物完整**——冠毛 / 翅不能被切掉，否则 `appendage` 信息丢失。

---

## 8. 术语映射

> **来源**：`01-organ-taxonomy.md` §8 术语映射表（148 条，全项目枚举的权威语义来源）。
> **规则**（T-01）：任何枚举值必须能在 §8 找到条目。

### 8.1 果实类型（`01` §8.7 / `fruit_type` 词表，13 值）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 蓇葖果 | follicle | `geometry.fruit_type: fruit_follicle` | 单心皮，一缝开裂 |
| 蒴果 | capsule | `geometry.fruit_type: fruit_capsule` | 多心皮，多缝开裂 |
| 瘦果 | achene | `geometry.fruit_type: fruit_achene` | 小型闭果 |
| 坚果 | nut | `geometry.fruit_type: fruit_nut` | 硬壳 |
| 核果 | drupe | `geometry.fruit_type: fruit_drupe` | 有硬核 |
| 浆果 | berry | `geometry.fruit_type: fruit_berry` | 多汁无硬核 |
| 瓠果 | pepo | `geometry.fruit_type: fruit_pepo` | 葫芦科 |
| 翅果 | samara | `geometry.fruit_type: fruit_samara` | 带翅 |
| 裂果 | schizocarp | `geometry.fruit_type: fruit_schizocarp` | 分离成小果 |
| 梨果 | pome | `geometry.fruit_type: fruit_pome` | 苹果属 |
| 隐花果 | fig | `geometry.fruit_type: fruit_fig` | — |
| 聚合果 | aggregate fruit | `geometry.fruit_type: fruit_aggregate` | 单花多心皮 |
| 复果 | multiple fruit | `geometry.fruit_type: fruit_multiple` | 多花合生 |

### 8.2 开裂方式（`01` §8.7 / `fruit_dehiscence` 词表，5 值）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 不开裂 | indehiscent | `geometry.dehiscence: none` | — |
| 蒴果·孔裂 | poricidal | `geometry.dehiscence: poricidal` | — |
| 蒴果·横裂 | transverse | `geometry.dehiscence: transverse` | — |
| 蒴果·纵裂 | longitudinal | `geometry.dehiscence: longitudinal` | — |
| 环裂 | circumscissile | `geometry.dehiscence: circumscissile` | — |

### 8.3 果实表面与果皮（`01` §8.9 / `fruit_texture` + `surface_texture` 词表）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 光滑 | smooth | `surface.fruit_texture: smooth` | — |
| 具棱 | ribbed | `surface.fruit_texture: ribbed` | — |
| 具疣 | warty | `surface.fruit_texture: warty` | — |
| 具刺 | spiny | `surface.fruit_texture: spiny` | — |
| 被毛 | pubescent | `surface.fruit_texture: pubescent` | — |
| 具腺毛 | glandular | `surface.fruit_texture: glandular` | — |
| 蜡质 | waxy | `surface.fruit_texture: waxy` | — |
| 粗糙 | rough | `surface.fruit_texture: rough` | — |
| 肉质 | fleshy | `surface.fruit_texture: fleshy` | — |
| 网纹 | reticulate | `surface_texture: reticulate` | 种皮用 `seed_texture` |
| 具瘤 | tuberculate | `surface_texture: tuberculate` | — |
| 具疣 | verrucose | `surface_texture: verrucose` | — |
| 具棱 | ribbed | `surface_texture: ribbed` | — |
| 斑点状 | maculate | `surface_texture: maculate` | — |
| 条纹状 | striate | `surface_texture: striate` | — |
| 蜂窝状 | foveolate | `surface_texture: foveolate` | — |
| 皱缩 | rugose | `surface_texture: rugose` | — |

### 8.4 种子形状（`01` §8.8 / `seed_shape` 词表，12 值）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 肾形 | reniform | `geometry.seed_shape: reniform` | — |
| 圆形 | spherical | `geometry.seed_shape: spherical` | — |
| 椭圆形 | elliptic | `geometry.seed_shape: elliptic` | — |
| 长圆形 | oblong | `geometry.seed_shape: oblong` | — |
| 扁球形 | oblate | `geometry.seed_shape: oblate` | — |
| 透镜形 | lenticular | `geometry.seed_shape: lenticular` | — |
| 心形 | cordate | `geometry.seed_shape: cordate` | — |
| 倒卵形 | obovate | `geometry.seed_shape: obovate` | — |
| 三角锥形 | pyramidal | `geometry.seed_shape: pyramidal` | — |
| 香蕉形 | banana | `geometry.seed_shape: banana` | — |
| 圆盘状 | discoid | `geometry.seed_shape: discoid` | — |
| 针状 | acicular | `geometry.seed_shape: acicular` | — |

### 8.5 种子结构（`01` §8.8）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 种子脐 | hilum | `geometry.hilum_position` | 疤痕 |
| 种孔 | micropyle | `geometry.micropyle_position` | — |
| 种阜 | caruncle | `geometry.has_caruncle` | **已入 schema v1.0** |
| 种翅 | wing | `geometry.appendage` | 词表 `seed_appendage: wing` |
| 冠毛 | pappus | `geometry.appendage` | 词表 `seed_appendage: coma` |

### 8.6 果实专有结构（`01` §6.1）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 假隔膜 | false septum | `fruit.has_false_septum` | **新增**（`01` §8.10）→ **已入 schema v1.0** |

### 8.7 本文档引入的术语（不在 `01` §8，需 architect 补入）

| 本文档用到的术语 | 拟用 code | 状态 |
|---|---|---|
| 果实附属物类型 | `appendage_type` | **已入 schema v1.0（枚举）** |
| 果脐类型 | `umbilicus_type` | **已入 schema v1.0（枚举）** |
| 聚合果子单位结合方式 | `unit_fusion_type` | **已入 schema v1.0（枚举）** |
| 种子胚形态 | `embryo_type` | **已入 schema v1.0（枚举）** |
| 种子胚乳类型 | `endosperm_type` | **已入 schema v1.0（枚举）** |
| 开裂孔 / 缝数量 | `pore_count` / `dehiscence_count` | **已入 schema v1.0** |
| 种脐类型词表 | `hilum_type`（5 值） | **已入词表**（schema 中为自由串） |
| 种孔类型词表 | `micropyle_type`（2 值） | **已入词表** |
| 种子休眠类型词表 | `seed_dormancy`（6 值） | **已入词表**（schema 中为自由串） |
| 种子附属物词表 | `seed_appendage`（8 值） | **已入词表**（schema 中为自由串） |
| 果皮质地词表 | `fruit_texture`（9 值） | **已入词表**（状态 `pending_01`） |
| 果实外形（梨形 / 壶形等） | `outline_shape` 扩展 | **已入 schema v1.0** |

---

## 9. 与既有内容的对接

### 9.1 与既有 petal 体系的对接

| 既有资产 | 本体系位置 | 迁移动作 |
|---|---|---|
| `petal-procedural-parameter-system.md` v0.4 §8（模块 F 斑纹） | §3.4.1 | **完全同构**，零改动 |
| 同上 §7（模块 E 色彩） | §3.3 | **完全同构**，零改动 |
| 同上 §10（模块 H 材质） | §3.4.3 | **完全同构**，零改动 |
| 同上 §9（模块 G 形变） | §3.4.2 | 同构 |
| `petal-texture-production-standard.md` v1.2 §1 硬规格 | `00` §9.1 | 继承；果实 / 种子都做 Class-A |

### 9.2 与 TF3（JSON Schema）的对接

| 本文档内容 | schema 落点 | 状态 |
|---|---|---|
| §3.1–§3.4 果实 | `schemas/fruit.schema.json` | **已落**（geometry 22 / surface 9 / color 17 / pattern 12 / deformation 8 / material 12 / attachment 8 / assembly 13 / absolute 5） |
| §3.5–§3.6 种子 | `schemas/seed.schema.json` | **已落**（geometry 27 / surface 5 / color 19 / pattern 12 / material 12 / attachment 8 / assembly 13 / absolute 5） |
| §3.5.1 种子专有字段 | `seed.schema.json` | **待补**（`has_caruncle` / `rib_count` / `embryo_type` / `endosperm_type` 等） |
| `assembly.whorls` | 两个 schema | **已入 schema v1.0** |
| 果实 → 装配层（卡/柄/挂树） | `docs/201-quad-fruit-workflow.md` | **接线图**（本文只定义器官参数，装配与 QUAD 果卡在 201） |

### 9.3 与 TF4（数据库 / 模板）的对接

| 对象 | 落点 | 键 |
|---|---|---|
| 果实参数档案 | `templates/fruit.template.json` | `organ_code`（`fruit` 或 F1–F13 细分 code） |
| 种子参数档案 | `templates/seed.template.json` | `organ_code` |
| 枚举词表 | 查找表 + CHECK 约束 | `fruit_type` / `fruit_dehiscence` / `fruit_texture` / `seed_shape` / `seed_appendage` / `seed_dormancy` / `surface_texture` |
| 置信度 / 证据 | 独立列 / 独立表 | `confidence` / `field` 路径 |

### 9.4 本文档的 TODO 清单（待入 schema / 待入词表）

> **这是给 TF3 / architect 的对齐清单。** 全部条目当前在 `schemas/` 中**不存在**，不得当作既有字段使用。

#### A. 待入 schema（字段）

| # | 字段路径 | 所属 | 优先级 | 依据 |
|---|---|---|---|---|
| A-1 | `geometry.outline_shape` 追加 `pyriform` / `ampulliform` / `urceolate` / `truncate` | `fruit` | 中 | 果实常见外形未收；全局 `outline_shape` 词表 18 值 |
| A-2 | `geometry.dehiscence_count` / `geometry.pore_count` | `fruit` | **高** | 开裂的**缝 / 孔数量**是蒴果分类的关键（3 缝 / 5 缝 / 孔数） |
| A-3 | `geometry.appendage_type` | `fruit` | **高** | 翅果的翅、宿存萼是**一级辨识特征**；`01` §6.1 未列出但果实要求「附属物（翅 / 刺 / 芒 / 宿存萼）」 |
| A-4 | `geometry.umbilicus_type` | `fruit` | 中 | 果脐形态是果实鉴定要素 |
| A-5 | `geometry.pericarp_thickness` / `fleshy_layer_thickness` / `stone_thickness` | `fruit` | **高** | `01` §6.1 明确列出 `fruit.fleshy_layer_thickness` / `fruit.stone_thickness`；**核果 / 浆果 / 梨果的区分靠这三个量** |
| A-6 | `geometry.unit_count` | `fruit` | **高** | 聚合果 / 聚花果的子单位数；`01` §6 明确要求「聚合果 / 聚花果的子单位结构」 |
| A-7 | `geometry.unit_fusion_type` | `fruit` | 中 | 子单位的结合方式 |
| A-8 | `geometry.has_caruncle` / `caruncle_size` | `seed` | **高** | `01` §6.2 明确列出 `seed.has_caruncle`；种阜是鉴定特征 |
| A-9 | `geometry.rib_count` / `rib_height_ratio` | `seed` | **高** | `01` §6.2 明确列出 `seed.rib_count`；`00` §8.2 把「脊 / 肋类型」列为种子二级辨识项 |
| A-10 | `geometry.embryo_type` / `cotyledon_count` | `seed` | 中 | `01` §3.2 的种子黑名单只排除「胚与胚乳**解剖**」，胚的类型标签仍应保留 |
| A-11 | `geometry.endosperm_type` | `seed` | 低 | 胚乳类型标签 |
| A-12 | `geometry.aril_present` | `seed` | 中 | 假种皮的有无（词表 `seed_appendage: aril`） |
| A-13 | `attachment.attachment_type` 收窄为 `attachment_type` 14 值枚举 | `fruit` / `seed` | 中 | 当前是自由字符串 |
| A-14 | `geometry.has_false_septum` | `fruit` | 低 | `01` §8.10「假隔膜 `false_septum` — `fruit.has_false_septum`」明确列出 |
| A-15 | `geometry.seed_appendage`（种皮附属物的细分） | `seed` | 低 | 当前 `appendage` 是自由串，缺类型化 |
| A-16 | `surface.pore_texture` / `surface.ripple_pattern` | `fruit` | 低 | 果面细纹（桔皮纹 / 网状凹）的宏观表现 |

#### B. 待入词表（枚举值）

| # | 词表 | 拟新增 / 变更 | 依据 |
|---|---|---|---|
| B-1 | `hilum_type` | 新词表（5 值 `punctate` / `linear` / `oval` / `raised` / `sunken`）并把 `geometry.hilum_position` 收窄 | `01` §6.2 明确列出 `seed.hilum_type` 5 值；schema 中是自由串 |
| B-2 | `micropyle_type` | 新词表（2 值 `distinct` / `covered`）并把 `geometry.micropyle_position` 收窄 | `01` §6.2 明确列出 `seed.micropyle_type` 2 值 |
| B-3 | `seed_dormancy` | 状态 `pending_01` → `confirmed` 并把 `geometry.dormancy` 收窄 | `schemas/enums/seed_dormancy.json` |
| B-4 | `seed_appendage` | 状态 `pending_01` → `confirmed` 并把 `geometry.appendage` 收窄 | `schemas/enums/seed_appendage.json` |
| B-5 | `fruit_texture` | 状态 `pending_01` → `confirmed` | `schemas/enums/fruit_texture.json`；术语已在 `01` §8.9 有对应 |
| B-6 | `fruit_appendage` | 新词表：`none` / `wing` / `awn` / `persistent_calyx` / `aril` | 本文档 §3.1.5 |
| B-7 | `umbilicus_type` | 新词表：`none` / `depressed` / `raised` / `perforate` | 本文档 §3.1.6 |
| B-8 | `unit_fusion_type` | 新词表：`free` / `connate` / `embedded` | 本文档 §3.1.7 |
| B-9 | `embryo_type` | 新词表：`monocot` / `dicot` / `curved` / `horseshoe` | 本文档 §3.5.1 |
| B-10 | `endosperm_type` | 新词表：`none` / `starchy` / `oily` / `horny` | 本文档 §3.5.1 |
| B-11 | `dehiscence_count` 的量纲说明 | 缝 / 孔数量的定义写入词表 `program_hint` | 本文档 §3.1.2 |

### 9.5 稳定引用编号（供 TF3 / TF4 交叉引用）

| 编号 | 含义 |
|---|---|
| **§3.1.1** | 果实类型与轮廓参数（含类型默认值表） |
| **§3.1.2** | 开裂方式参数 |
| **§3.1.3** | 裂口方式与内部结构参数 |
| **§3.1.4** | 种子数与果柄参数 |
| **§3.1.5** | 附属物与刺参数 |
| **§3.1.6** | 果脐 / 果痕 / 残留花端参数 |
| **§3.1.7** | 果皮分层与聚合结构参数 |
| **§3.2** | 果皮与表面参数 |
| **§3.3** | 色彩参数（含成熟变色两种表达） |
| **§3.4.1**–**§3.4.3** | 斑纹 / 形变 / 材质参数 |
| **§3.5** | 种子几何参数 |
| **§3.5.1** | 种子专有字段（待补） |
| **§3.6.1**–**§3.6.3** | 种子表面 / 色彩 / 斑纹参数 |
| **§3.7** | attachment / assembly / absolute |
| **§4.1** | 果实生成流程（八阶段） |
| **§4.2** | 种子流程与果实流程的差异（含附属物生成表） |
| **§4.4** | 装配流程（种子 → 果实 → 植株） |
| **§5.2** | 逐字段降级表 |
| **§6.2** | 回退链（含类型派生默认值层） |
| **§6.3** | schema default 清单 |
| **§6.5** | 果实 / 种子的辨识优先级 |
| **§7.2** / **§7.3** | 果实 / 种子逐字段采集清单 |
| **§7.4** | 采集台配置（含果实 / 种子的硬约束） |
| **表 50-1** | 果实 code 与建模级别 |
| **表 50-2** | 13 个果实细分 code（F1–F13） |
| **表 50-3** | 模块适用性 |
| **表 50-4** | 坐标系与原点 |
| **表 50-5** | 朝向与正背面 |
| **表 50-6** | 果实的模块构成 |
| **表 50-7** | 果实的九个结构维度落点 |
| **表 50-8** | 种子的八个结构维度落点 |
| **表 50-9** | 果实类型默认值表 |
| **表 50-10** | 果皮与表面参数 |
| **表 50-11** | 色彩参数 |
| **表 50-12** | 斑纹 / 形变 / 材质参数 |
| **表 50-13** | 种子几何参数 |
| **表 50-14** | 种子专有字段 |
| **表 50-15** | 种子表面 / 色彩 / 斑纹参数 |
| **表 50-16** | attachment / assembly / absolute |
| **表 50-17** | 附属物生成表 |
| **表 50-18** | 输出通道 |
| **表 50-19** | 逐字段降级表 |
| **表 50-20** | schema default 清单 |
| **表 50-21** | 采集方法与等级 |
| **表 50-22** | 果实逐字段采集清单 |
| **表 50-23** | 种子逐字段采集清单 |
| **表 50-24** | 采集台配置 |
| **表 50-25** | 术语映射 |
| **表 50-26** | 与既有 petal 体系的对接 |
| **表 50-27** | 与 TF3 的对接 |
| **表 50-28** | 与 TF4 的对接 |
| **表 50-29** | TODO 清单 · 待入 schema |
| **表 50-30** | TODO 清单 · 待入词表 |

---

## 附录 · 参数数量统计（本器官）

| 分组 | 字段数 |
|---|---|
| **果实** `geometry`（22）+ `surface`（9）+ `color`（17）+ `pattern`（12）+ `deformation`（8）+ `material`（12） | 80 |
| **种子** `geometry`（27）+ `surface`（5）+ `color`（19）+ `pattern`（12）+ `material`（12） | 75 |
| `attachment`（8）+ `assembly`（13）+ `absolute`（5） | 26 |
| `meta` / `species` / `evidence` | 12 / 12 / — |
| **本器官合计** | **193**（已落 schema 180 + TODO 13） |

> 统计口径：按 `schemas/fruit.schema.json` + `schemas/seed.schema.json` 的字段路径计（两者公共字段去重）。`meta` / `species` 与其它器官共用。

---

**—— 文档结束 ——**

*本文档为 TF2 交付物。字段名与枚举值以 `schemas/fruit.schema.json` / `schemas/seed.schema.json` 实际内容为准；本文标「已入 schema v1.0 / 已入词表」的条目已在 `schemas/` 中落地实现，可直接引用；后续变更走 `docs/00-meta-conventions.md` §15 流程。*
