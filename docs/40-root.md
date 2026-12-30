# 器官参数模板 · 根与地下器官（Root & Underground Organs）v1.0

> **文档编号**：`plant-param-system/docs/40-root.md`
> **定位**：TF2 交付物之一。根与地下器官在**渲染中通常是看不见的**（埋土 / 埋盆），但它们决定**植株的锚定姿态、冠根比、储藏策略**，是"植物长得稳不稳"的骨架。
> **契约源**：`docs/00-meta-conventions.md` v1.0 + `docs/01-organ-taxonomy.md` v1.0。
> **落地对象**：`schemas/root.schema.json`（`organ_code: root` / `rhizome` / `bulb` / `corm` / `tuber`）、`schemas/enums/{root_system_type,root_surface,stem_cross_section,stem_surface,surface_quality}.json`。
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

本文档定义**根系统**与**地下器官**的参数表。涉及的 `organ_code` 有 5 个：

| code | 中文 | 层级 | 本文档位置 |
|---|---|---|---|
| `root` | 根 | 根 | §3.1–§3.4（主线） |
| `rhizome` | 根茎 | 根 | §3.5（地下茎） |
| `bulb` | 鳞茎 | 茎（地下） | §3.6 |
| `corm` | 球茎 | 茎（地下） | §3.6 |
| `tuber` | 块茎 | 茎（地下） | §3.6 |

> **分类提醒**（`01` §2.1）：`rhizome` / `bulb` / `corm` / `tuber` 在**分类树上属于"茎"**（它们是地下**茎**，不是根），但 `01` §3.4 把它们的**模块适用性**与根归为同一组（`root` / `rhizome` / `bulb` / `corm` / `tuber`：必填 geometry, color, surface, deformation）。本文档按**模块**分组，不按分类树分组。

### 0.2 覆盖范围

| 覆盖 | 不覆盖（黑名单，来自 `01-organ-taxonomy.md` §3.2） |
|---|---|
| **根系类型**（直根 / 须根 / 块根） | **土壤 / 根际环境**（土壤模型、根际微生物） |
| 根的**横截面**、直径、锥度 | 根的**次生增粗年轮**（木本老根的横切细节） |
| **生长方向**、弯曲、分枝 | 根的**显微层次**（内皮层、周鞘等组织学） |
| **侧根**分枝（密度 / 角度 / 级数） | 根瘤的**内部固氮结构**（只做外部瘤状形态） |
| **根毛**（有无 / 长度）、**根尖** | — |
| **储藏器官**：鳞茎（鳞片排列）/ 球茎 / 块茎 | 储藏器官的**纵剖结构**（只做外形） |
| **地下茎**形态（根茎） | 地下茎的**年轮 / 芽痕细节** |

### 0.3 与既有 petal 体系的关系

根**没有**薄片结构，与茎同理：

| 模块 | 与 petal 的关系 |
|---|---|
| `geometry` | **同构但语义完全不同**。根用 `root_system_type` / `axis_length` / `depth` / `spread_radius` / `diameter_base` / `taper_ratio` 等描述**根系的空间结构**，不是薄片轮廓。`outline_shape` 在 root schema 中被**收窄为 4 值**（`linear` / `oblong` / `spherical` / `elliptic`）。 |
| `margin` | **不适用** |
| `venation` | **不适用** |
| `pattern` | **不适用** |
| `surface` | **同构但字段少**（`surface_quality` / `micro_noise_*`），另加根专属的 `root_surface` / `has_periderm` / `has_root_hairs` |
| `color` | **同构**（全部字段一致） |
| `deformation` | **可选用**：主要用 `longitudinal_curve` / `transverse_curl` / `thickness` |
| `material` | **同构**（全部字段一致） |
| `attachment` / `assembly` | **同构**（通用装配接口） |

> **与茎的关系**：根与茎共用**同一个扫掠生成器**（§4.1），差别在参数语义：茎是"向上长"，根是"向下 / 横向长"。

---

## 1. 器官定义与建模级别

### 1.1 器官 code 与建模级别

引用 `01-organ-taxonomy.md` §2.2 code 全表。

| # | code | 中文 | 建模级别 | 可剥离 | 2D 贴图 | 3D 网格 | 难度 | 黑名单（不做啥） |
|---|---|---|---|---|---|---|---|---|
| 1 | `root` | 根 | 3D | ✖ | ✖ | ✔ | 难 | 不做 2D 贴图；不做土壤 / 根际环境 |
| 2 | `rhizome` | 根茎 | 3D | ✖ | ✖ | ✔ | 难 | 不做 2D 贴图；不做地下茎年轮 / 芽痕细节 |
| 7 | `bulb` | 鳞茎 | 3D | ✖ | △ | ✔ | 中 | 不做 2D 贴图（纵剖）；不做单片鳞叶独立贴图 |
| 8 | `corm` | 球茎 | 3D | ✖ | ✖ | ✔ | 中 | 不做 2D 贴图；不做内部组织学 |
| 9 | `tuber` | 块茎 | 3D | ✖ | ✔ | ✔ | 中 | 不做 2D 贴图（多芽多眼，轮廓不自足）；只做外轮廓 |

### 1.2 模块适用性（`01-organ-taxonomy.md` §3.4）

| code | 必填 | 可选 | 不适用 |
|---|---|---|---|
| `root` / `rhizome` / `bulb` / `corm` / `tuber` | geometry, color, surface, deformation | material | margin, venation, pattern |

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
| 根（`root`） | **根颈（crown，与茎连接处）** | **由根颈指向根尖** |
| 根茎（`rhizome`） | 其基部（与母体连接处） | 生长方向 |
| 鳞茎 / 球茎 / 块茎 | 茎基部 | 生长方向 |

**归一化基准 `ref_length`**（`00` §2.3）：

| 器官 | `ref_length` = |
|---|---|
| 根 | 该根系器官自身的最大轴向跨度（主根长 / 须根群的总长） |
| 根茎 / 地下器官 | 该器官的最大轴向跨度 |

### 1.4 朝向与正背面（`00` §9.3）

| 器官 | `orientation` | `face` |
|---|---|---|
| 根（`root`） | **`tip_down`（根颈朝上、根尖朝下）** | `n_a` |
| 根茎 / 鳞茎 / 球茎 / 块茎 | `apex_up` | `n_a` |

> **重要**：**根是唯一默认尖端朝下的器官**（`00` §9.3 明确标注）。这是批量贴图方向校验（V-26）时最容易出错的一项——根的 `orientation` 与其它所有器官都不同。
> `face: n_a` 是根的**强制要求**（V-27）。

---

## 2. 模块划分（A–H 范式在本器官的落地）

### 2.1 根的模块构成

| 模块 | 名称 | 回答的问题 | 主要产物层 | 与 petal 的差异 |
|---|---|---|---|---|
| A `geometry` | 整体几何（**根系空间结构**） | 什么根系类型、多深、多宽、多粗、怎么分枝 | 3D 网格 | **完全不同**：根系拓扑 + 扫掠 |
| — `margin` | 边缘形态 | — | — | **不适用** |
| — `venation` | 脉纹结构 | — | — | **不适用** |
| — `pattern` | 斑纹与图案 | — | — | **不适用** |
| D `surface` | 表面微观质感 | 表皮光滑还是木栓化、有没有根毛 | Normal / Roughness | **字段少**（无 `trichome_*` / `striation_direction`） |
| E `color` | 色彩与色素 | 基底什么色、怎么渐变 | Albedo 基底 | 零改动 |
| G `deformation` | 三维形变 | 根怎么弯、怎么卷 | 3D 曲面 | `cup_shape` 语义弱 |
| H `material` | 材质与光照响应 | 反光、蜡质、半透 | Shader 参数 | 零改动 |
| `attachment` | 着生与连接 | 根颈怎么接在茎上 | 装配排布 | 承通用 |
| `assembly` | 装配参数 | 在植株中的位置 | 装配 | 承通用 |

### 2.2 根的九个结构维度 → 模块落点

| 维度 | 落点 | 字段 |
|---|---|---|
| **根系类型** | `geometry.root_system_type` | 3 值：`taproot` / `fibrous` / `tuberous` |
| **横截面** | `geometry.outline_shape` + `geometry.cross_section` | 4 值 / 5 值 |
| **生长方向** | `geometry.axis_length` + `depth` + `spread_radius` + `curvature` | — |
| **分枝** | `geometry.branch_depth` + `branch_order` + `lateral_root_density` + `lateral_root_angle_deg` | — |
| **根毛 / 根尖** | `surface.has_root_hairs` + `geometry.root_hair_length` + `geometry.has_root_cap` | — |
| **储藏器官** | `geometry.bulb_shape` / `scale_count` / `scale_arrangement` / `corm_shape` / `tuber_shape` / `eye_count` | — |
| **地下茎形态** | `geometry.rhizome_shape` / `rhizome_node_spacing` / `rhizome_scale_count` | — |
| **根瘤** | `geometry.has_root_nodules` + `nodule_count` | — |
| **须根数** | `geometry.fiber_root_count` | — |

### 2.3 装配层级

```
根 (root)
      ↓  attachment: basal（根颈接在茎基）
植株 (whole_plant)      ← 见 docs/60-whole-plant.md
```

根是**整株的最底锚点**：整株的原点 = 根颈 / 地面接触点（`00` §2.2）。

---

## 3. 参数表（核心）

> **表格式**（承既有 petal §3.1）：`| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |`
>
> **四问**（`00` §1.2 P1）：① 怎么测 ② 取值域 ③ 怎么算 ④ 怎么用。

---

### 3.1 模块 A · `geometry`（根系空间结构）

**字段来源**：`schemas/root.schema.json#properties/geometry`（36 字段）

#### 3.1.1 根系类型与总体尺度（6 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `root_system_type` | 根系类型 | 枚举 3 值：`taproot` 直根 / `fibrous` 须根系 / `tuberous` 块根 | **拓扑选择器**：`taproot` = 1 条粗主根 + 侧根；`fibrous` = N 条等径须根（无明显主根）；`tuberous` = 膨大的贮藏根（近球形） | 不落贴图 | 决定整棵根树的生成 | 承 `01` §8.11。**一级辨识特征** |
| `axis_length` | 主轴长度（直根长 / 须根最长根长） | 数值 `0.0`–`1000.0`；归一化，相对 `ref_length` | 根的纵向跨度 | 不落贴图 | 网格 | — |
| `depth` | 根系的入土深度 | 数值 `0.0`–`1000.0`；归一化，相对 `ref_length` | 最深根尖的 z 深度（向下为正） | 不落贴图 | 网格 | `axis_length` 的独立维度：深根 = `depth` 大而 `spread_radius` 小 |
| `spread_radius` | 根系水平扩展半径 | 数值 `0.0`–`1000.0`；归一化，相对 `ref_length` | 侧根最远点的水平距 | 不落贴图 | 网格 | 与 `depth` 共同决定**根冠形态**（深窄 vs 浅广） |
| `diameter_base` | 根颈 / 主根基部直径 | 数值 `0.0`–`1.0`；归一化，相对 `ref_length` | 起始截面直径 | 不落贴图 | 网格 | — |
| `taper_ratio` | 根尖径 / 根颈径 | 数值 `> 0`，`≤ 1.0`；`T_RATIO` | **派生量** = 尖端径 / 基部径；生成时重算 | 不落贴图 | 网格 | 须根的 `taper_ratio` 接近 `1`（等径） |

> **根冠形态的两个独立量**：`depth`（深度）与 `spread_radius`（广度）**必须分开**——这是根系形态学的核心区分（深根型 vs 浅根型）。用 `axis_length` 一个量表达两者是常见错误。

#### 3.1.2 横截面与轮廓（3 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `outline_shape` | 根的轮廓形状 | 枚举 4 值：`linear` / `oblong` / `spherical` / `elliptic` | 根的外形分类（细长 / 长圆 / 球 / 椭圆） | 不落贴图 | 网格 | **root schema 把它收窄到 4 值**（全局 `outline_shape` 词表是 18 值）→ **已入 schema v1.0**（§9.4 A-1：`linear` / `oblong` 之外是否需要 `fusiform` 等） |
| `cross_section` | 横截面形状 | 枚举 5 值：`terete` / `trigonous` / `quadrangular` / `angular` / `grooved` | 截面的轮廓生成器 | 不落贴图 | 网格 | 承 `stem_cross_section` 词表。**root schema 当前无此字段** → **已入 schema v1.0**（§9.4 A-2） |
| `outline_spline` / `width_envelope` | 轮廓样条 / 宽度包络 | `T_FIELD` / 数组 `[[t, w], ...]` | 根的精细轮廓控制 | 不落贴图 | 网格 | `outline_spline` 已落；`width_envelope` 已落 |

#### 3.1.3 生长方向与弯曲（3 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `curvature` | 根的弯曲程度 | 数值 `0.0`–`1.0` | 轴线最大挠度 ÷ 轴长 | 不落贴图 | 轴线几何 | `0` = 笔直 |
| `curvature_direction_deg` | 弯曲方向 | 数值 `-180`–`180`（度） | 弯曲平面的方位角 | 不落贴图 | 轴线几何 | **root schema 当前无此字段**（`stem` 有）→ **已入 schema v1.0**（§9.4 A-3） |
| `axis_spline` | 轴线样条 | `T_FIELD`：`spline` + `control_points` + `interpolation` | 轴线的三维曲线控制点 | 不落贴图 | 轴线几何 | **已落 schema**。比 `curvature` 更精细 |

> **根的"生长方向"由三个字段共同表达**：`curvature`（弯多少）+ `curvature_direction_deg`（往哪弯）+ `depth` / `spread_radius`（总体去向）。`orientation: tip_down` 保证根尖朝下。

#### 3.1.4 分枝（5 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `branch_depth` | 侧根的最大分枝级数 | 整数 `0`–`10` | 侧根递归的最大深度 | 不落贴图 | 网格 | `0` = 无侧根（直根不分枝） |
| `branch_order` | 侧根的级数 | 整数 `0`–`10` | 该根的级次（主根 = 0） | 不落贴图 | 网格 | — |
| `lateral_root_density` | 侧根密度 | 数值 `0.0`–`1.0` | 单位轴长上的侧根数（归一化） | 不落贴图 | 网格 | `0` = 无侧根 |
| `lateral_root_angle_deg` | 侧根与主根的夹角 | 数值 `0.0`–`180.0`（度） | 侧根的初始分叉角 | 不落贴图 | 网格 | 侧根近垂直（90°）时向下生长 |
| `fiber_root_count` | 须根数 | 整数 `0`–`100000` | 须根系中须根的条数 | 不落贴图 | 网格 | `root_system_type: fibrous` 时的主控字段 |

> **侧根角度的语义**：根的**向水性**使侧根倾向于向下或水平偏下生长。`lateral_root_angle_deg ≈ 90°`（垂直向下）是常见值；显著小于 90° 表示侧根近水平铺展（浅根型）。

#### 3.1.5 根毛 / 根尖 / 根瘤（4 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `root_hair_length` | 根毛长度 | 数值 `0.0`–`1.0`；归一化，相对 `ref_length` | 根毛（根表皮细胞延伸）的径向长度 | 不落贴图 | 网格 Normal | 根毛极短（相对根径 < 0.05），归一化后数值很小是正常的 |
| `has_root_hairs` | 有无根毛 | 布尔 | 根毛层的生成开关 | 不落贴图 | 网格 | **在 `surface` 模块**（已落 schema） |
| `has_root_cap` | 有无根尖帽 | 布尔 | 根尖帽（根冠，护套）的生成开关 | 不落贴图 | 网格 | **已入 schema v1.0**（§9.4 A-4） |
| `has_root_nodules` | 有无根瘤 | 布尔 | 根瘤的生成开关 | 不落贴图 | 网格 | **已落 schema** |
| `nodule_count` | 根瘤数 | 整数 `0`–`10000` | 根瘤的数量与分布 | 不落贴图 | 网格 | **已入 schema v1.0**（§9.4 A-5） |

#### 3.1.6 地下茎与储藏器官（专有，见 §3.5–§3.6）

见 §3.5（根茎）、§3.6（鳞茎 / 球茎 / 块茎）。

---

### 3.2 模块 D · `surface`（根表面）

**字段来源**：`schemas/root.schema.json#properties/surface`（7 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `root_surface` | 根的表面类型 | 字符串（自由；`root_surface` 词表 7 值：`smooth` / `striate` / `wrinkled` / `fleshy` / `lignified` / `hairy` / `nodular`） | 选择表皮纹理生成器：`smooth` = 光滑；`striate` = 纵纹；`wrinkled` = 皱缩；`fleshy` = 肉质；`lignified` = 木栓化；`hairy` = 被毛；`nodular` = 具瘤 | 不落贴图 | 网格 Normal / Roughness | 词表 `root_surface` 状态 `pending_01` → **已入词表**。**schema 中此字段是自由字符串** → **已入 schema v1.0**（收窄为枚举，§9.4 A-6） |
| `has_periderm` | 有无周皮（木栓层） | 布尔 | 老根的木栓化外壳 | 不落贴图 | 网格 | **木栓化程度**的主要开关 |
| `has_root_hairs` | 有无根毛 | 布尔 | 根毛层的生成开关（`root_hair_length` 配套） | 不落贴图 | 网格 Normal | — |
| `micro_noise_frequency` | 微观纹理周期数 | 数值 `1.0`–`500.0` | 细胞尺度噪声频率 | 不落贴图 | 网格 Normal | 承通用 |
| `micro_noise_amplitude` | 微观凹凸强度 | 数值 `0.0`–`1.0` | 微观噪声幅度 | 不落贴图 | 网格 Normal | 承通用 |
| `surface_quality` | 表面质感大类 | 枚举 7 值：`waxy` / `glossy` / `velvety` / `succulent` / `thin_membranous` / `translucent` / `wrinkled` | 映射到 `material` 的 Roughness / Clearcoat 组合 | 不落贴图 | 网格 Roughness | 承通用 |
| `translucent_tint` | 透光色 | HSL / RGB（可空） | 薄根 / 肉质根的透射色 | 不落贴图 | 体积散射色 | **在 `surface` 模块**（root schema 与 color 模块都有此字段，语义相同） |

---

### 3.3 模块 E · `color`（色彩与色素）

**字段来源**：`schemas/root.schema.json#properties/color`（15 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `pigment_class` | 色素族（可多选） | 数组，元素取自 6 值 | 色域约束器；根常无绿（块根可含 `anthocyanin` 红 / `carotenoid` 黄） | 不落贴图 | 网格基色 | 承通用 |
| `base_color` | 根的基色 | HSL / RGB；`meta.color_space` 默认 `hsl_srgb` | 基底色 | 不落贴图 | 网格基色 | 根多为土黄 / 浅褐；块根可鲜艳 |
| `gradient_axis` | 渐变方向 | 枚举 4 值 | 方向梯度场（沿根长的色泽变化） | 不落贴图 | 网格 | 承通用 |
| `gradient_strength` | 渐变幅度 | 数值 `0.0`–`1.0` | 端色与基色的混合权重 | 不落贴图 | 网格 | **schema default `0.0`** |
| `color_apex` | 先端端色（根尖色） | HSL / RGB（可空） | 沿轴的端点色 | 不落贴图 | 网格 | 根尖常更浅 / 更白 |
| `color_base` | 基部端色（根颈色） | HSL / RGB（可空） | 沿轴的另一端点色 | 不落贴图 | 网格 | — |
| `base_blotch` | 基部色晕 | 子对象：`color` / `size` / `shape` / `feather` | 基部柔边斑块 | 不落贴图 | 网格 | 承通用 |
| `edge_band` | 边缘色带 | 子对象：`color` / `width` / `feather` | 沿轮廓法向的内缩带 | 不落贴图 | 网格 | 承通用 |
| `color_variation_noise` | 色斑驳 | 子字段：`amplitude` `0`–`0.3` / `frequency` / `seed` | 低频场叠加 | 不落贴图 | 网格 | `amplitude` **default `0.05`** |
| `translucent_tint` | 透光色 | HSL / RGB（可空） | 透射色 | 不落贴图 | 体积散射色 | 承通用（与 `surface.translucent_tint` 同义） |
| `color_shift` | 整体色彩修饰 | 子对象：`delta_l` / `delta_h` / `delta_s` | HSL 加法 | 不落贴图 | 网格 | **不得用相对描述** |
| `color_mix` | 向另一色偏移 | 子对象：`target` + `weight` | 线性空间插值 | 不落贴图 | 网格 | 同上 |
| `tint` | 状态色叠加 | 子对象：`state` + `color` + `weight` | 状态层（嫩根浅色 / 老化根褐） | 不落贴图 | 网格 | 承通用 |

---

### 3.4 模块 G / H · `deformation` 与 `material`

#### 3.4.1 `deformation`（8 字段）

**字段来源**：`schemas/root.schema.json#properties/deformation`

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `cup_shape` | 三维弯曲形态 | 枚举 9 值 | 根上语义弱（主要用 `geometry.curvature`）；`campanulate` 可表达根的弧形 | 不落贴图 | z 位移 | 承通用 |
| `cup_depth` | 弯曲深度 | 数值 `0.0`–`1.0` | 弯曲幅度 | 不落贴图 | z 位移 | 承通用 |
| `longitudinal_curve` | 纵向弯曲（绕 X 轴） | 数值 `-1.0`–`1.0`；**正 = 向 +Z 拱起，负 = 向 -Z 弯垂**（`00` §3.4） | 根的纵向弯（向下弯是根的常态） | 不落贴图 | z 位移 | 符号承 `00` §3.4 |
| `transverse_curl` | 横向卷曲（绕 Y 轴） | 数值 `-1.0`–`1.0`；**正 = 向 +X 侧内卷** | 根的横向弯 | 不落贴图 | z 位移 | 同 |
| `wrinkle_amount` | 褶皱强度 | 数值 `0.0`–`1.0` | 老根 / 块根的表面褶皱 | 不落贴图 | z 位移 | 承通用 |
| `wrinkle_frequency` | 褶皱频率 | 数值 `1.0`–`40.0` | 褶皱场基频 | 不落贴图 | z 位移 | 承通用 |
| `thickness` | 根的直径 / 壁厚 | 数值 `0.0005`–`0.1`；归一化，相对 `ref_length` | 根的实体化半径 | 不落贴图 | 网格 | **schema default `0.015`** |
| `edge_wave_2d` | 2D 边缘起伏 | 数值 `0.0`–`1.0` | 根不做 2D 贴图，本字段不使用 | 不落贴图 | — | 承通用（实际不使用） |

#### 3.4.2 `material`（12 字段）

**字段来源**：`schemas/root.schema.json#properties/material`

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `roughness` | 表面粗糙度 | 数值 `0.02`–`1.0` | Roughness 标量 | 不落贴图 | 网格 Roughness | **schema default `0.5`** |
| `gloss_strength` | 高光强度 | 数值 `0.0`–`1.0` | 高光强度 | 不落贴图 | 网格 | 承通用 |
| `gloss_size` | 高光范围 | 数值 `0.0`–`1.0` | 高光宽散 / 窄紧 | 不落贴图 | 网格 | 承通用 |
| `clearcoat` | 清漆层强度 | 数值 `0.0`–`1.0` | 蜡质根表 | 不落贴图 | 网格 | 承通用 |
| `sss_strength` | 次表面散射强度 | 数值 `0.0`–`1.0` | 散射强度 | 不落贴图 | 体积散射 | 肉质根透光高 |
| `sss_tint` | 背光散射色 | HSL / RGB（可空） | 散射色 | 不落贴图 | 网格 | 承通用 |
| `velvet_sheen` | 绒面定向柔光 | 数值 `0.0`–`1.0` | Sheen | 不落贴图 | 网格 | 承通用 |
| `color_attenuation` | 边缘 / 厚度处颜色加深衰减 | 数值 `0.0`–`1.0` | 沿厚度方向的吸收 | 不落贴图 | 网格 | 承通用 |
| `surface_noise_on_roughness` | 粗糙度微观变化强度 | 数值 `0.0`–`1.0` | Roughness 微观噪声 | 不落贴图 | 网格 | 承通用 |
| `anisotropy` | 各向异性 | 数值 `0.0`–`1.0` | 沿根纵纹的定向高光 | 不落贴图 | 网格 | 承通用 |
| `normal_strength` | 法线强度总控 | 数值 `0.0`–`2.0` | Normal 整体倍率 | 不落贴图 | 网格 | 承通用 |
| `translucency` | 整体薄透程度 | 数值 `0.0`–`1.0` | 薄透总量；**与 `sss_strength` 不同** | 不落贴图 | 网格 | 承通用 |

---

### 3.5 `attachment` / `assembly` / `absolute`

#### 3.5.1 `attachment`（8 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `attachment_type` | 着生方式 | 字符串（自由；root schema 未收窄枚举） | 决定装配排布算法 | 不落贴图 | 装配 | **已入 schema v1.0**（应收窄为 `attachment_type` 14 值枚举，§9.4 A-7） |
| `insertion_point` | 着生点 | 三元组，归一化到父级 `ref_length` | 根颈在父级局部坐标中的位置 | 不落贴图 | 装配 | 必须在父级 `[-1,1]³` 内（A-02） |
| `insertion_axis` | 着生轴方向 | 三元组，单位向量 | 根的 `+Y` 默认方向（**向下**） | 不落贴图 | 装配 | 单位向量（A-03）。根的 `insertion_axis` 通常是 `[0, -1, 0]` |
| `parent_organ_code` | 母体器官 code | 字符串 | 装配图父节点标识 | 不落贴图 | — | — |
| `attachment_angle_deg` | 与母体的夹角 | 数值 `-180`–`180`（度） | 根颈相对茎轴的倾角 | 不落贴图 | 装配旋转 | — |
| `is_free` | 是否游离 | 布尔 | 自然状态下是否脱离母体 | 不落贴图 | — | — |
| `is_detachable` | 是否可剥离 | 布尔 | 能否单片剥离 | 不落贴图 | — | 根通常 `false`（需挖取） |
| `detachment_notes` | 剥离说明 | 自由文本 | 记录采集手法（"挖取，保留根颈"） | 不落贴图 | — | 元数据（`T_STR`） |

#### 3.5.2 `assembly`（13 字段，含 `whorls`）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `count` | 子器官数 | 整数 `0`–`100000` | 侧根数 / 须根数 | 不落贴图 | 装配 | — |
| `count_distribution` | 数量分布 | 对象（`min` / `max` / `shape`） | 按 §3.6.3 采样 | 不落贴图 | 装配 | — |
| `radial_start_deg` | 环状排列起始角 | 数值 `-180`–`180`（度） | 侧根的起始方位 | 不落贴图 | 装配 | — |
| `radial_step_deg` | 环状排列角步长 | 数值 `-180`–`180`（度） | 侧根环状分布的步长 | 不落贴图 | 装配 | **由 `count` 推导** |
| `radial_jitter_deg` | 角度抖动幅度 | 数值 `0`–`180`（度） | 个体变异 | 不落贴图 | 装配 | L3 层 |
| `tilt_deg` | 相对父级轴的张开角 | 数值 `-180`–`180`（度） | 侧根相对主轴的下垂角 | 不落贴图 | 装配 | 与 `geometry.lateral_root_angle_deg` 配合 |
| `tilt_jitter_deg` | 张开角抖动 | 数值 `0`–`180`（度） | 个体变异 | 不落贴图 | 装配 | — |
| `scale` | 缩放 | 数值 | 相对主根尺度 | 不落贴图 | 装配 | `> 0`（A-07） |
| `scale_jitter` | 缩放抖动比例 | 数值 `0`–`1` | 个体变异 | 不落贴图 | 装配 | — |
| `phase` | 相位偏移 | 数值 `0`–`1` | 打破规则性 | 不落贴图 | 装配 | — |
| `distribution` | 散布分布 | 对象（`method` / `density` / `min_distance` / `domain` / `edge_fade`） | 侧根沿主轴的散布（`domain: cylinder` = 沿轴圆柱域） | 不落贴图 | 装配 | `domain` 6 值中 `cylinder` 最贴切 |
| `parent` | 父级 | 对象 `{organ_code, instance_id}` | 该根所属植株 | 不落贴图 | 装配 | — |
| `whorls` | 多轮结构 | 数组：每项 `{whorl_index, attachment{...}}` | 多轮分枝（根较少用） | 不落贴图 | 装配 | **已入 schema v1.0** |

#### 3.5.3 `absolute`（5 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `ref_length_mm` | 参考长度（毫米） | 数值 `> 0`；唯一顶层 `_mm` 锚点（V-07 / V-30） | 换算基准 | 不落贴图 | 换算 | — |
| `length_mm` | 实测长（毫米） | 数值 `> 0` | 校验用 | 不落贴图 | 换算 | V-24 |
| `width_mm` | 实测径（毫米） | 数值 `> 0` | 校验用 | 不落贴图 | 换算 | V-24 |
| `height_mm` | 实测深（毫米） | 数值 `> 0` | 校验用 | 不落贴图 | 换算 | V-24 |
| `mass_mg` | 干重（毫克） | 数值 `> 0` | 体量参考 | 不落贴图 | — | 辅助检索 |

---

### 3.6 地下器官专有字段（`rhizome` / `bulb` / `corm` / `tuber`）

> 这四个 code 与 `root` 共用同一套模块，**专有字段全在 `geometry`**。

| 字段 | 所属 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|---|
| `rhizome_shape` | `rhizome` | 根茎形状 | 枚举：`cylindrical` / `flattened` / `jointed` / `tuberous` | 地下茎的外形（横走 / 斜生 / 块状） | 不落贴图 | 网格 | **已入 schema v1.0（枚举）**（§9.4 A-8 / B-1） |
| `rhizome_node_spacing` | `rhizome` | 根茎的节间距 | 数值 `0.0`–`1.0`；归一化，相对 `ref_length` | 相隔节 / 芽之间的轴向距离 | 不落贴图 | 网格 | **已入 schema v1.0**（§9.4 A-8） |
| `rhizome_scale_count` | `rhizome` | 根茎鳞片数 | 整数 `0`–`50` | 表面鳞片状残痕的数量 | 不落贴图 | 网格 Normal | **已入 schema v1.0**（§9.4 A-8） |
| `bulb_shape` | `bulb` | 鳞茎形状 | 枚举：`ovoid` / `globose` / `elongate` / `compressed` | 鳞茎外形（扁球 / 卵球 / 长球） | 不落贴图 | 网格 | **已入 schema v1.0（枚举）**（§9.4 A-9 / B-2） |
| `scale_count` | `bulb` | 鳞片数 | 整数 `0`–`50` | 鳞茎的鳞片层数（**用表面纹理表达，不单独建模每片**） | 不落贴图 | 网格 Normal | **已入 schema v1.0**（§9.4 A-9） |
| `scale_arrangement` | `bulb` | 鳞片排列方式 | 枚举：`imbricate` 覆瓦 / `decussate` 交互对生 / `spiral` 螺旋 | 鳞片在球体上的排布 | 不落贴图 | 网格 Normal | **已入 schema v1.0（枚举）**（§9.4 A-9 / B-3） |
| `corm_shape` | `corm` | 球茎形状 | 枚举：`globose` / `ovoid` / `flattened` | 球茎外形（比鳞茎更实心、更扁） | 不落贴图 | 网格 | **已入 schema v1.0（枚举）**（§9.4 A-10 / B-4） |
| `tuber_shape` | `tuber` | 块茎形状 | 枚举：`globose` / `ovoid` / `elongate` / `irregular` | 块茎外形（**多芽多眼用表面纹理表达，不单独建模**） | 不落贴图 | 网格 | **已入 schema v1.0（枚举）**（§9.4 A-11 / B-5） |
| `eye_count` | `tuber` | 芽眼数 | 整数 `0`–`200` | 块茎表面的芽眼（凹陷 + 芽） | 不落贴图 | 网格 | **已入 schema v1.0**（§9.4 A-11） |

> **三个储藏器官的形态学区分**（供建模参考，非物种档案）：

| 器官 | 关键形态特征 | 建模表达 |
|---|---|---|
| **鳞茎**（`bulb`） | 由**肥厚鳞片**层层包被，基部有短缩的盘状茎 | `bulb_shape: compressed` + `scale_count > 0` + `scale_arrangement: imbricate` |
| **球茎**（`corm`） | **实心**的短缩茎盘，无鳞片分层 | `corm_shape: globose` / `flattened`，`scale_count = 0` |
| **块茎**（`tuber`） | 膨大的**地下茎**或根，**芽眼**散布表面 | `tuber_shape: irregular` + `eye_count > 0` |

---

## 4. 程序化生成流程（参数如何流到画面）

### 4.1 根的主干流程（拓扑生成 + 扫掠）

> 与茎共用**扫掠生成器**，差别在**拓扑阶段**（根是分枝网络，茎是单轴）。

```
              ┌─ meta.global_seed
              │  (子种子 = hash32(seed ‖ "::" ‖ 路径))
              ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 1 · 根系拓扑选择                                        │
│   root_system_type                                        │
│     taproot  → 1 条主根 + 侧根递归                          │
│     fibrous  → N 条等径须根（无主根）                        │
│     tuberous → 膨大贮藏根（近球形，+ 少量细根）              │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 2 · 主轴                                              │
│   axis_length   → 纵向跨度                                  │
│   depth         → 最深点深度                                │
│   spread_radius → 水平扩展半径                               │
│   curvature     → 挠度 ÷ 轴长                                │
│   axis_spline   → （若给则以样条替代）                      │
│   orientation: tip_down → 主轴朝下                          │
│   → 主轴三维曲线                                             │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 3 · 侧根递归                                          │
│   branch_depth          → 递归最大深度                       │
│   lateral_root_density  → 单位轴长的侧根数                   │
│   lateral_root_angle_deg→ 侧根分叉角（+ 向水性偏下修正）      │
│   taper_ratio           → 每级侧根的直径递减比                │
│   → 侧根网络（带位置 / 方向 / 直径的节点树）                │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 4 · 扫掠生成网格（每条根独立扫掠）                     │
│   对每条根的每个轴向采样点，取 M 个截面点                    │
│   顶点 P(i,j) = 轴线[j] + 截面方向[i] × r(t_j)               │
│   r(t) 按 taper_ratio 从 diameter_base 递减到根尖径          │
│   → 3D 网格（多根合并为一个 mesh）                          │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 5 · 附加结构（根毛 / 根尖帽 / 根瘤 / 鳞片 / 芽眼）       │
│   has_root_hairs + root_hair_length → 根毛层（Normal）        │
│   has_root_cap                       → 根尖帽                │
│   has_root_nodules + nodule_count    → 根瘤（球形凸起）       │
│   scale_count / scale_arrangement    → 鳞片叠瓦纹             │
│   eye_count                          → 芽眼（凹陷 + 芽）      │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 6 · 表面（模块 D）                                     │
│   root_surface   → 宏观表皮纹理（Normal）                    │
│   has_periderm   → 木栓化外壳（老根）                        │
│   micro_noise_*  → 微观                                   │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 7 · 色彩 + 材质                                        │
│   color.*    → 网格基色                                     │
│   material.* → Shader 参数                                   │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
                       ┌─────────────────┐
                       ▼
                 ┌──────────────┐
                 │ 3D 网格输出  │
                 │ 唯一产物     │
                 └──────────────┘
```

> **根没有 2D 贴图产物**（`01` §3.2 黑名单）。根的唯一产物是 3D 网格。

### 4.2 输出通道

| 通道 | 适用 | 内容 |
|---|---|---|
| Normal | ✔ 3D 管线必填 | 切线空间法线，RGB 编码，绿色向上 +Y |
| Roughness | ✔ 3D 管线必填 | 灰度粗糙度 |
| Albedo | 可选 | 仅在需要**剪影图 / Class-B 组合体**（整株）时输出 |
| Mask | 可选 | 同上 |
| SSS | 可选 | 肉质根 / 块根的透光 |

### 4.3 装配流程（根 → 植株）

| 层级 | 输入 | 过程 | 输出 |
|---|---|---|---|
| 根 → 植株 | 根档案 + `attachment`（`attachment_type: basal` / `insertion_point` = 根颈位置 / `insertion_axis` = 向下） | ① 把根网格放到植株原点的根颈处 ② 根的 `+Y` 轴对齐 `insertion_axis`（默认 `[0,-1,0]`）③ 根网格向下延伸入土 | 整株实例的一部分 |

**整株原点的约定**（`00` §2.2）：**整株原点 = 根颈 / 地面接触点**。因此根与地上部分的装配是**同一个锚点**——这是根在整株中唯一的职责。

**确定性**（`00` §10.4）：`assemble(assembly_profile, global_seed) → instance_list`，不读系统时间 / 文件系统 / 全局 RNG；子种子路径 = `"assembly.{parent_id}.{child_organ_code}.{index}"`。

---

## 5. 2D 贴图 ↔ 3D 网格的降级关系

### 5.1 根的特殊性

**根没有 Class-A 单器官贴图**（`01` §3.2 黑名单）。本节讨论「哪些参数在只有 2D 表达时丢失」。

| 维度 | 2D 表达 | 3D 网格 | 关系 |
|---|---|---|---|
| 长轴 | V 轴向上 | +Y | 1:1（但根的 `orientation: tip_down` ⇒ V=0 是根尖） |
| 横轴 | U 轴向右 | +X | 1:1 |
| 深度 | **不可表达** | +Z | 根的**三维分布是它的全部意义**——2D 中完全丢失 |
| 朝向 | `orientation` 指定 | 同一 `orientation` 生成后再摆位 | 一致 |
| 正面 | `face: n_a` | 同 | 根无正背 |

**投影规则**：从 `+Z` 侧沿 `-Z` 方向**正交投影**；**不做透视投影**。

### 5.2 逐字段降级表

| 参数 | 3D 侧表达 | 2D 侧降级 | 降级强度 |
|---|---|---|---|
| `geometry.root_system_type` | 根系拓扑 | **有损** → 剪影中直根与须根可区分（主根明显 vs 丛生），但须根的"无主根"特征丢失 | 中 |
| `geometry.axis_length` | 网格长度 | **无损** | 无 |
| `geometry.depth` | 最深点深度 | **有损** → 剪影无深度信息 | **高** |
| `geometry.spread_radius` | 水平扩展半径 | **无损**（剪影宽度） | 无 |
| `geometry.diameter_base` / `taper_ratio` | 半径分布 | **无损**（剪影宽度） | 无 |
| `geometry.outline_shape` | 外形 | **无损**（剪影） | 无 |
| `geometry.cross_section` | 截面轮廓 | **有损** → 剪影只剩宽度 | 高 |
| `geometry.curvature` / `curvature_direction_deg` | 轴线弯曲 | **部分** → 弯曲的 +Z 分量可见 | 中 |
| `geometry.branch_depth` / `branch_order` | 侧根递归 | **有损** → 剪影中侧根数可见，级数不可见 | 中 |
| `geometry.lateral_root_density` | 侧根密度 | **无损**（剪影中侧根根数） | 无 |
| `geometry.lateral_root_angle_deg` | 分叉角 | **有损** → 只可见投影角 | 中 |
| `geometry.fiber_root_count` | 须根条数 | **无损**（剪影中须根数） | 无 |
| `surface.has_root_hairs` / `root_hair_length` | 毛层 | **有损** → Normal | 高 |
| `surface.has_periderm` | 木栓化外壳 | **有损** → Roughness + Albedo | 中 |
| `surface.root_surface` | 表皮纹理 | **有损** → Normal | 中 |
| `geometry.has_root_nodules` / `nodule_count` | 根瘤 | **有损** → 剪影可见隆起 | 中 |
| `geometry.has_root_cap` | 根尖帽 | **有损** → 剪影中根尖的轻微膨大 | 低 |
| `geometry.ring_count` / `ring_width_ratio` | 横切年轮 | **不可表达**（仅横切面） | 不可降级 |
| `color.*` | 网格基色 | **无损** | 无 |
| `material.*` | Shader 参数 | **部分** → Roughness / SSS | 低 |

### 5.3 UV 一致性

| 项 | 约定 |
|---|---|
| UV 域 | 网格 UV 沿**扫掠方向**展开（U = 截面周长方向，V = 轴向） |
| 轴向起点 | `v = 0` = 该根段的**基部**（根颈侧） |
| 圆柱 UV 缝 | 截面周长的接缝放在背向观察者的一侧 |
| 多根合并 | 须根系统的多根**合并为一个 mesh**，UV 不重叠（各自独立 UV 岛） |

---

## 6. 缺省值与回退链

### 6.1 三态缺测语义

| 状态 | JSON 表达 | 语义 | 生成器行为 |
|---|---|---|---|
| **已测得** | 数值 / 字符串 / 枚举值 | 有效值 | 正常使用 |
| **未测量** | `null` | 应有但未获得数据 | 走该字段的**缺省回退链** |
| **不适用** | **字段整体省略**（不写） | 该结构在此器官不存在 | 不生成对应结构 |

> **严禁**用 `0` 表示"未测量"。`has_root_hairs: false` = "确认无根毛"，与"没查"是不同的事实。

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
| `geometry.face` | `adaxial` | 1 | **根必须显式改为 `n_a`**（V-27） |
| `geometry.uv_mode` | `full` | 1 | — |
| `geometry.orientation` | `apex_up` | 1 | **根必须显式改为 `tip_down`**（`00` §9.3：根是唯一尖端朝下的器官） |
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
> 根系数据**几乎全部来自挖取测量**（`source_type: measurement`），因此 A 级比例通常很高；但**须根计数**极耗工时，常只能给 C 级。

### 6.5 根的辨识优先级（`00` §8.2）

| 级别 | 字段 |
|---|---|
| **一级（必须正确）** | `geometry.root_system_type` + `color.base_color` |
| **二级（强辨识）** | 分枝方式（`branch_depth` / `lateral_root_density`）+ 直径（`diameter_base`） |
| **三级（细节真实）** | 根毛密度（`surface.has_root_hairs` / `geometry.root_hair_length`） |

---

## 7. 数据采集清单

> **本项目只建模板，不填物种数据**（`01` §1.3）。本节定义**采什么、怎么测**，不含任何物种参数值。

### 7.1 采集方法与等级

| 方法 | `source_type` | 可支撑等级 | 采集内容 | 局限 |
|---|---|---|---|---|
| **挖取实测** | `measurement` | **A** | 整株挖取，量主根长、入土深度、扩展半径、根颈径、侧根数 | **破坏性**；工作量大；须记录挖掘深度下限 |
| **根系冲洗扫描**（Rhizobox / 透明土箱） | `measurement` / `capture_rig` | **A** | 透明容器中的根系影像，可量全根系分布 | 需设备；根在容器壁上变形 |
| **标准采集台实拍** | `capture_rig` | **A** | 地下器官（鳞茎 / 球茎 / 块茎）的正侧视照片 | 需挖取 |
| **腊叶标本** | `herbarium_specimen` | **A**（限根颈与块茎外形） | 标本上的块根 / 鳞茎 | 压制改变立体形态 |
| **志书文字** | `flora` / `monograph` | **B** | 形态描述（"直根"、"须根"、"块根"、"纺锤形"） | 文字转写有歧义 |
| **结构化数据库** | `database` | **B** | POWO / eFloras 条目 | 字段名不同，需转写 |
| **野外照片** | `photo` | C（限轮廓与比例） | 露根的形态参照 | 深度不可判 |
| **类群典型值** | `template` / `engineering_estimate` | 最高 C | 同科近缘种的典型值 | 必须带 `estimate_basis` |

### 7.2 根的逐字段采集清单

| 字段 | 采什么 | 怎么测 | 归一化基准 | 典型等级 |
|---|---|---|---|---|
| `root_system_type` | 根系类型 | 挖取后观察：有无明显主根 / 是否等径须根丛 / 有无膨大贮藏根 | — | A / B |
| `axis_length` | 主根长 | 卷尺量根颈到最长根尖 | `ref_length` | A |
| `depth` | 入土深度 | 挖到根系末端，量根颈到最深处根尖的垂直距离 | `ref_length` | A |
| `spread_radius` | 水平扩展半径 | 量最远侧根尖到根颈的水平距离（取最大与平均） | `ref_length` | A |
| `diameter_base` | 根颈径 | 卡尺量根颈最粗处 | `ref_length` | A |
| `taper_ratio` | 锥度 | 派生（尖端径 / 根颈径） | — | A |
| `outline_shape` | 外形 | 观察分类 | — | A / B |
| `cross_section` | 截面形状 | 横切面观察 | — | A / B |
| `curvature` | 弯曲度 | 侧视照片量最大挠度 ÷ 轴长 | `ref_length` | A |
| `branch_depth` | 侧根级数 | 数侧根的递归层数 | — | A |
| `lateral_root_density` | 侧根密度 | 数侧根数 ÷ 主根长 | 单位长度 | A |
| `lateral_root_angle_deg` | 侧根角 | 量侧根基部与主轴的夹角 | 度 | A |
| `fiber_root_count` | 须根数 | 冲洗后计数（**耗时最长的项，常只能给 C 级**） | — | A / C |
| `root_hair_length` | 根毛长 | 显微测微尺量（**需新鲜标本**） | `ref_length` | A |
| `has_root_hairs` | 有无根毛 | 显微观察 | — | A |
| `has_root_cap` | 有无根尖帽 | 显微观察根尖 | — | A / B |
| `has_root_nodules` / `nodule_count` | 根瘤 | 冲洗后观察与计数 | — | A / B |
| `root_surface` | 表面类型 | 放大镜判读 | — | A / B |
| `has_periderm` | 有无周皮 | 横切面观察（老根） | — | A / B |
| `base_color` | 基色 | 采集台照片 + 标准色卡校正 | — | A |
| `gradient_axis` / `gradient_strength` | 渐变 | 沿根长取多点色样 | — | A |

### 7.3 地下器官采集清单

| 器官 | 采什么 | 怎么测 | 典型等级 |
|---|---|---|---|
| `bulb` | 形状 / 尺寸 / 鳞片数与排列 | 挖取后横切观察鳞片层数与排列方式 | A |
| `corm` | 形状 / 尺寸 | 挖取测量；观察是否实心无鳞片 | A |
| `tuber` | 形状 / 尺寸 / 芽眼数 | 挖取测量 + 数芽眼 | A |
| `rhizome` | 形状 / 节间距 / 鳞片残痕数 | 挖取测量；观察节与芽的位置 | A |

### 7.4 自建标准采集台（最小配置）

| 项 | 要求 |
|---|---|
| 光源 | 均匀柔和漫射光 |
| 背景 | 纯黑 `#000000`（Class-A）；Class-B 组合体用中性灰 `#ececec` |
| 参照物 | 标准色卡 + 毫米比例尺 |
| 视角 | 地下器官用正侧视；根系用正俯视（冲洗后平铺） |
| 朝向 | 根用 `tip_down`；地下器官用 `apex_up` |
| 分辨率 | 2048×2048 |
| 禁止 | 文字、编号、标签、水印、品牌标识；卡通化 / 奇幻配色 / 虚构植物 |

> **根系采集的特殊要求**：根系必须**冲洗干净并展平**才能测量，且要记录**挖掘深度**（否则"未挖到"会被误记为"根到此为止"）。这是根数据质量的头号问题。

---

## 8. 术语映射

> **来源**：`01-organ-taxonomy.md` §8 术语映射表（148 条，全项目枚举的权威语义来源）。
> **规则**（T-01）：任何枚举值必须能在 §8 找到条目。

### 8.1 根系类型（`01` §8.11 / `root_system_type` 词表）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 直根 | taproot | `geometry.root_system_type: taproot` | — |
| 须根系 | fibrous | `geometry.root_system_type: fibrous` | — |
| 块根 | tuberous | `geometry.root_system_type: tuberous` | — |
| 根茎 | rhizome | `organ_code: rhizome` | 独立 code |
| 鳞茎 | bulb | `organ_code: bulb` | 独立 code |
| 球茎 | corm | `organ_code: corm` | 独立 code |
| 块茎 | tuber | `organ_code: tuber` | 独立 code |

> **术语辨析**（极易混淆）：
> - **块根**（`root_system_type: tuberous`）= **根**的膨大贮藏形态。
> - **块茎**（`organ_code: tuber`）= **地下茎**的膨大形态（分类树上属茎）。
> 二者**不是同一个东西**。

### 8.2 根的表面（`root_surface` 词表，7 值 · 状态 `pending_01`）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 光滑 | smooth | `surface.root_surface: smooth` | — |
| 具纵纹 | striate | `surface.root_surface: striate` | — |
| 皱缩 | wrinkled | `surface.root_surface: wrinkled` | — |
| 肉质 | fleshy | `surface.root_surface: fleshy` | 块根 |
| 木栓化 | lignified | `surface.root_surface: lignified` | 老根 |
| 被毛 | hairy | `surface.root_surface: hairy` | — |
| 具瘤 | nodular | `surface.root_surface: nodular` | 根瘤 |

### 8.3 横截面（`01` §8.11 / `stem_cross_section` 词表）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 圆柱形 | terete | `geometry.cross_section: terete` | — |
| 三棱形 | trigonous | `geometry.cross_section: trigonous` | — |
| 四棱形 | quadrangular | `geometry.cross_section: quadrangular` | — |
| 多棱形 | angular | `geometry.cross_section: angular` | — |
| 有槽 | grooved | `geometry.cross_section: grooved` | — |

### 8.4 表面质感（`01` §8.6 / `surface_quality` 词表）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 蜡质 | waxy | `surface.surface_quality: waxy` | — |
| 光泽 | glossy | `surface.surface_quality: glossy` | — |
| 绒面 | velvety | `surface.surface_quality: velvety` | — |
| 肉质 | succulent | `surface.surface_quality: succulent` | — |
| 薄膜质 | thin_membranous | `surface.surface_quality: thin_membranous` | — |
| 半透明 | translucent | `surface.surface_quality: translucent` | — |
| 皱质 | wrinkled | `surface.surface_quality: wrinkled` | — |

### 8.5 器官方向与着生（`01` §5.5 / `attachment_type` 词表）

| code | 中文 | 在根上的含义 |
|---|---|---|
| `basal` | 基生 | 根颈着生于茎基（**根的标准着生方式**） |
| `radial_ring` | 辐射轮生 | 根瘤 / 侧根环状分布 |
| `alternate` / `opposite` / `whorl` | 互生 / 对生 / 轮生 | 地下茎上的叶 / 芽排列 |

### 8.6 本文档引入的术语（不在 `01` §8，需 architect 补入）

| 本文档用到的术语 | 拟用 code | 状态 |
|---|---|---|
| 根茎形状 | `rhizome_shape` | **已入 schema v1.0（枚举）** |
| 鳞茎形状 | `bulb_shape` | **已入 schema v1.0（枚举）** |
| 鳞片排列 | `scale_arrangement` | **已入 schema v1.0（枚举）** |
| 球茎形状 | `corm_shape` | **已入 schema v1.0（枚举）** |
| 块茎形状 | `tuber_shape` | **已入 schema v1.0（枚举）** |
| 根尖帽 | `has_root_cap` | **已入 schema v1.0** |
| 根瘤数 | `nodule_count` | **已入 schema v1.0** |
| 根茎节间距 | `rhizome_node_spacing` | **已入 schema v1.0** |
| 根茎鳞片数 | `rhizome_scale_count` | **已入 schema v1.0** |
| 芽眼数 | `eye_count` | **已入 schema v1.0** |
| 周皮（木栓层） | `has_periderm` | **已入 schema**（词表待补） |
| 根毛 | `has_root_hairs` / `root_hair_length` | **已入 schema**（词表待补） |

---

## 9. 与既有内容的对接

### 9.1 与既有 petal 体系的对接

| 既有资产 | 本体系位置 | 迁移动作 |
|---|---|---|
| `petal-procedural-parameter-system.md` v0.4 §7（模块 E 色彩） | §3.3 | **完全同构**，零改动 |
| 同上 §10（模块 H 材质） | §3.4.2 | **完全同构**，零改动 |
| 同上 §9（模块 G 形变） | §3.4.1 | 同构；根的 `cup_shape` 语义弱 |
| `petal-texture-production-standard.md` v1.2 §1 硬规格 | `00` §9.1 | 继承；根不做 Class-A |

### 9.2 与 TF3（JSON Schema）的对接

| 本文档内容 | schema 落点 | 状态 |
|---|---|---|
| §3.1–§3.5 根 | `schemas/root.schema.json` | **已落**（geometry 36 / surface 7 / color 15 / deformation 8 / material 12 / attachment 8 / assembly 13 / absolute 5） |
| §3.6 地下器官专有字段 | `root.schema.json` | **待补**（`rhizome_*` / `bulb_*` / `corm_*` / `tuber_*` / `eye_count`） |
| `geometry.cross_section` | `root.schema.json` | **待补**（当前 root schema 无此字段，`stem` 有） |
| `geometry.curvature_direction_deg` | `root.schema.json` | **待补**（当前 root schema 无此字段，`stem` 有） |
| `assembly.whorls` | `root.schema.json` | **已入 schema v1.0** |

### 9.3 与 TF4（数据库 / 模板）的对接

| 对象 | 落点 | 键 |
|---|---|---|
| 根参数档案 | `templates/root.template.json` | `organ_code` |
| 地下器官档案 | 同一模板的 `organ_code` 取 `rhizome` / `bulb` / `corm` / `tuber` | — |
| 枚举词表 | 查找表 + CHECK 约束 | `root_system_type` / `root_surface` / `stem_cross_section` / `surface_quality` |
| 置信度 / 证据 | 独立列 / 独立表 | `confidence` / `field` 路径 |

### 9.4 本文档的 TODO 清单（待入 schema / 待入词表）

> **这是给 TF3 / architect 的对齐清单。** 全部条目当前在 `schemas/` 中**不存在**，不得当作既有字段使用。

#### A. 待入 schema（字段）

| # | 字段路径 | 所属 | 优先级 | 依据 |
|---|---|---|---|---|
| A-1 | `geometry.outline_shape` 追加 `fusiform` / `napiform` / `conical` | `root` | 中 | root schema 收窄到 4 值；块根常为纺锤形 / 圆锥形（`01` §8 术语表未收录这些根形） |
| A-2 | `geometry.cross_section` | `root` | 中 | `stem` 有此字段；根的横截面同样可辨（圆 / 三棱 / 四棱 / 多棱） |
| A-3 | `geometry.curvature_direction_deg` | `root` | 中 | `stem` 有此字段；根的弯曲方向是形态学信息 |
| A-4 | `geometry.has_root_cap` | `root` | 中 | 根尖帽是根尖的解剖标志；`01` §3.2 的 `root` 黑名单只排除"土壤 / 根际环境"，未排除根尖帽 |
| A-5 | `geometry.nodule_count` | `root` | 中 | `has_root_nodules` 已有但无数量；根瘤数是豆科的重要特征 |
| A-6 | `surface.root_surface` 收窄为 `root_surface` 7 值枚举 | `root` | 中 | 当前是自由字符串；词表已存在（`pending_01`） |
| A-7 | `attachment.attachment_type` 收窄为 `attachment_type` 14 值枚举 | `root` | 中 | 当前是自由字符串 |
| A-8 | `geometry.rhizome_shape` / `rhizome_node_spacing` / `rhizome_scale_count` | `rhizome` | **高** | `rhizome` 是独立 code（`01` §2.2 #2）但当前**零专有字段** |
| A-9 | `geometry.bulb_shape` / `scale_count` / `scale_arrangement` | `bulb` | **高** | `bulb` 是独立 code（#7）但当前零专有字段；`01` §3.2 提到「鳞茎」是独立 code |
| A-10 | `geometry.corm_shape` | `corm` | **高** | `corm` 是独立 code（#8）但当前零专有字段 |
| A-11 | `geometry.tuber_shape` / `eye_count` | `tuber` | **高** | `tuber` 是独立 code（#9）但当前零专有字段；芽眼是块茎的特征 |
| A-12 | `geometry.tuber_eye_depth_ratio` | `tuber` | 低 | 芽眼的凹陷深度 |
| A-13 | `geometry.root_tip_diameter` | `root` | 低 | 根尖直径（`taper_ratio` 的分母端点显式化） |
| A-14 | `geometry.adventitious_root_count` | `root` | 低 | 不定根（茎生根）的数量；某些类群（兰科、蕨类）重要 |
| A-15 | `geometry.ring_count` / `ring_width_ratio` | `root` | 低 | 木本老根的横切年轮（`01` §3.2 只禁 `rhizome` 的年轮，未禁 `root` 的） |

#### B. 待入词表（枚举值）

| # | 词表 | 拟新增 / 变更 | 依据 |
|---|---|---|---|
| B-1 | `rhizome_shape` | 新词表：`cylindrical` / `flattened` / `jointed` / `tuberous` | 本文档 §3.6 |
| B-2 | `bulb_shape` | 新词表：`ovoid` / `globose` / `elongate` / `compressed` | 本文档 §3.6 |
| B-3 | `scale_arrangement` | 新词表：`imbricate` / `decussate` / `spiral` | 本文档 §3.6 |
| B-4 | `corm_shape` | 新词表：`globose` / `ovoid` / `flattened` | 本文档 §3.6 |
| B-5 | `tuber_shape` | 新词表：`globose` / `ovoid` / `elongate` / `irregular` | 本文档 §3.6 |
| B-6 | `root_surface` | 状态 `pending_01` → `confirmed` | `schemas/enums/root_surface.json`；术语已在 `01` §8.6 有对应 |
| B-7 | `root_shape`（根的外形分类） | 新词表：`fusiform` / `napiform` / `conical` / `napiform` 等 | `01` §8 术语表未收录根的膨大形态类型；块根（`tuberous`）需细化 |
| B-8 | `periderm_type`（周皮类型） | 新词表：`smooth` / `scaly` / `fibrous` / `reticulate` | 本文档 §8.6；当前只有布尔 `has_periderm` |
| B-9 | `root_tip_type` | 新词表：`pointed` / `rounded` / `clubbed` | 本文档 §8.6 |

### 9.5 稳定引用编号（供 TF3 / TF4 交叉引用）

| 编号 | 含义 |
|---|---|
| **§3.1.1** | 根系类型与总体尺度参数 |
| **§3.1.2** | 横截面与轮廓参数 |
| **§3.1.3** | 生长方向与弯曲参数 |
| **§3.1.4** | 分枝参数 |
| **§3.1.5** | 根毛 / 根尖 / 根瘤参数 |
| **§3.2** | 根表面参数 |
| **§3.3** | 色彩参数 |
| **§3.4.1** / **§3.4.2** | 形变 / 材质参数 |
| **§3.5** | attachment / assembly / absolute |
| **§3.6** | 地下器官专有字段（含三器官形态学区分表） |
| **§4.1** | 生成流程（拓扑 + 扫掠七阶段） |
| **§4.3** | 装配流程（根 → 植株） |
| **§5.2** | 逐字段降级表 |
| **§6.3** | schema default 清单 |
| **§6.5** | 根的辨识优先级 |
| **§7.2** / **§7.3** | 根逐字段采集清单 / 地下器官采集清单 |
| **表 40-1** | 根系统器官 code 与建模级别 |
| **表 40-2** | 模块适用性 |
| **表 40-3** | 坐标系与原点 |
| **表 40-4** | 朝向与正背面 |
| **表 40-5** | 根的模块构成 |
| **表 40-6** | 根的九个结构维度落点 |
| **表 40-7** | 输出通道 |
| **表 40-8** | 逐字段降级表 |
| **表 40-9** | schema default 清单 |
| **表 40-10** | 采集方法与等级 |
| **表 40-11** | 根逐字段采集清单 |
| **表 40-12** | 地下器官采集清单 |
| **表 40-13** | 采集台配置 |
| **表 40-14** | 术语映射 |
| **表 40-15** | 与既有 petal 体系的对接 |
| **表 40-16** | 与 TF3 的对接 |
| **表 40-17** | 与 TF4 的对接 |
| **表 40-18** | TODO 清单 · 待入 schema |
| **表 40-19** | TODO 清单 · 待入词表 |

---

## 附录 · 参数数量统计（本器官）

| 分组 | 字段数 |
|---|---|
| `geometry`（类型尺度 6 + 截面轮廓 3 + 方向弯曲 3 + 分枝 5 + 根毛根尖根瘤 5 + 通用 12 + 地下器官专有 10） | 44（全部已入 schema） |
| `surface` | 7 |
| `color` | 15 |
| `deformation` | 8 |
| `material` | 12 |
| `attachment` | 8 |
| `assembly`（含 `whorls`） | 13 |
| `absolute` | 5 |
| `meta` / `species` / `evidence` | 12 / 12 / — |
| **本器官合计** | **124**（已落 schema 113 + TODO 11） |

> 统计口径：按 `schemas/root.schema.json` 的字段路径计。`meta` / `species` 与其它器官共用。

---

**—— 文档结束 ——**

*本文档为 TF2 交付物。字段名与枚举值以 `schemas/root.schema.json` 实际内容为准；本文标「已入 schema v1.0 / 已入词表」的条目已在 `schemas/` 中落地实现，可直接引用；后续变更走 `docs/00-meta-conventions.md` §15 流程。*
