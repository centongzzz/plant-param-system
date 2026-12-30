# 器官参数模板 · 叶（Leaf）v1.0

> **文档编号**：`plant-param-system/docs/20-leaf.md`
> **定位**：TF2 交付物之一。叶片是程序化生成的主场景之一（`01-organ-taxonomy.md` §3.2 评级：`leaf` 2D ✔ / 3D ✔，难度中）。
> **契约源**：`docs/00-meta-conventions.md` v1.0 + `docs/01-organ-taxonomy.md` v1.0。
> **落地对象**：`schemas/leaf.schema.json`（含 `lamina` / `leaf` 两级；`petiole` 复用同一文件）、`schemas/enums/{leaf_outline,leaf_margin,leaf_venation,leaf_surface,leaf_texture,lobe_type,compound_type,leaf_lamina,leaf_arrangement,leaf_persistence,trichome_type,outline_shape,apex,base,margin_type,surface_quality,venation}.json`。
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

本文档定义**叶**（`organ_code: leaf`，含叶柄）与**叶片**（`organ_code: lamina`，叶身不含叶柄）的参数表。

**关键区分**（`01-organ-taxonomy.md` §4.5 命名提示）：

| 概念 | 含义 | `organ_code` |
|---|---|---|
| **瓣片类（lamina class）** | 分类概念：花瓣 / 萼片 / 苞片 / 舌片 / 小花 / 被片 六者共用一套 8 模块 | `petal` `sepal` `bract` `ligule` `floret` `tepal` |
| **叶片（叶身）** | 器官：叶片的形态描述 | `lamina` |

> 两者**不是同一个东西**。`lamina` 作为 code 指"叶片（叶身）"，而"瓣片类"指六种薄片状花器。本文档只处理前者。

**三级视图**：

| 视图 | `organ_code` | 贴图内容 | 备注 |
|---|---|---|---|
| **单叶特写** | `lamina` | 叶身本体，**去叶柄** | Class-A，纯黑底；主场景 |
| **整叶** | `leaf` | 叶身 + 叶柄 | Class-A；叶柄本身是辨识特征时出这一批 |
| **叶柄** | `petiole` | 叶柄单独 | 3D 网格为主，**不做 2D 贴图**（`01` §3.2） |

### 0.2 覆盖范围

| 覆盖 | 不覆盖（黑名单，来自 `01-organ-taxonomy.md` §3.2） |
|---|---|
| 叶片轮廓（`leaf_outline` 22 值） | 整株形态（属 `whole_plant`，见 `docs/60-whole-plant.md`） |
| 叶裂（裂片数 / 裂深 / 裂方式） | 叶的**病斑 / 虫食缺损**（属变体，不属模板） |
| 叶缘（`leaf_margin` 17 值） | 带叶柄的整叶的**独立贴图批次**（属 `leaf` 视图，可另出） |
| 叶脉（`leaf_venation` 10 值 + 主脉数 / 侧脉角 / 密度 / 网脉） | 叶脉的**显微级分支末端**（`01` §3.2 `lamina` 黑名单） |
| 叶基叶尖、叶面形态（平整 / 皱褶 / 下凹 / 脉皱） | 叶柄与叶片的**连续渐变区**（各建各的，`01` §3.2 `petiole` 黑名单） |
| 毛被、叶柄、托叶 | — |
| **异形叶与叶变态**（仙人掌叶变刺、豌豆叶变卷须） | — |

### 0.3 与既有 petal 体系的关系

叶的 `geometry` / `margin` / `venation` / `surface` / `color` / `pattern` / `material` 七模块与既有 petal v0.4 **同构**（字段名一致），但**枚举取值域不同**：

| 字段 | petal v0.4 | leaf | 关系 |
|---|---|---|---|
| `geometry.outline_shape` | 10 值（`ovate`…`oblique`） | **19–20 值**（`ovate`…`acuminate_lanceolate`） | leaf 是**超集**（`00` §9.1 规则 4「只可增不可减」） |
| `geometry.apex` | 8 值 | 8 值 + 若干 | **继承 + 扩展** |
| `geometry.base` | 7 值 | 7 值 + 若干 | **继承 + 扩展** |
| `margin.margin_type` | 11 值 | **12 值**（`leaf_margin` 子集） | 承既有值域 |
| `venation.venation` | 6 值 | **10 值**（`leaf_venation`） | 承既有值域 |
| `surface.surface_quality` | 7 值 | 7 值 + 若干 | 承既有值域 |
| `color.*` / `pattern.*` / `material.*` | 全套 | 全套 | **零改动** |

**同时，叶有 6 个 petal 没有的专属维度**（本文档 §3.1.2 / §3.2 / §3.3）：叶裂、叶面形态、叶序、叶柄、托叶、复叶。

---

## 1. 器官定义与建模级别

### 1.1 器官 code 与建模级别

引用 `01-organ-taxonomy.md` §2.2 code 全表。

| # | code | 中文 | 英文 | 建模级别 | 可剥离 | 2D 贴图 | 3D 网格 | 难度 |
|---|---|---|---|---|---|---|---|---|
| 10 | `leaf` | 叶（整叶，含叶柄） | leaf | 2D + 3D | ✔ | ✔ | ✔ | 中 |
| 11 | `lamina` | 叶片（叶身，不含叶柄） | leaf blade | 2D + 3D | ✔ | ✔ | ✔ | 易 |
| 12 | `petiole` | 叶柄 | petiole | 3D | ✔ | ✖ | ✔ | 中 |

**模块适用性**（`01-organ-taxonomy.md` §3.4）：

| code | 必填 | 可选 | 不适用 |
|---|---|---|---|
| `lamina` | geometry, margin, color, venation | surface, pattern, material, attachment | **deformation**（叶片无"杯状"概念） |
| `leaf` | geometry, color, venation | margin, surface, pattern, material, attachment, assembly | **deformation** |
| `petiole` | geometry, color, surface | deformation, material | margin, venation, pattern |

> **硬约束**：叶的档案**不得**出现 `deformation` 模块（V-28）。叶的"起伏 / 皱褶 / 下凹"表达在 `surface`（`leaf_surface` 的 `rugose` / `plicate`）与 `geometry`（轮廓 + `width_envelope`）里，**不是** `deformation`。

### 1.2 坐标系与原点（`00-meta-conventions.md` §2.1–§2.2）

```
        +Z  (normal / 正面法线 outward normal)
         ▲
         │
         └──────────▶ +X  (lateral / 横向)
        ╱
      +Y  (longitudinal / 长轴方向：基部 → 先端)
```

| 器官 | 原点 | 长轴 `+Y` |
|---|---|---|
| 叶片（`lamina`） | 叶柄与叶片连接处；无叶柄则为叶基最下端 | 叶基 → 叶尖 |
| 叶柄（`petiole`） | 叶柄基部（与茎连接处） | 叶柄基 → 叶柄端 |
| 整叶（`leaf`） | 叶柄与茎连接处 | 叶基 → 叶尖 |

**归一化基准 `ref_length`**（`00` §2.3）：

| 器官 | `ref_length` = |
|---|---|
| 叶片（含叶柄） | 沿 `+Y` 从叶基到叶尖的**最长轮廓路径** |
| 叶柄 | 叶柄长 |

### 1.3 朝向与正背面（`00` §9.3）

| 器官 | `orientation` | `face` |
|---|---|---|
| 叶片（单叶特写） | `apex_up`（**叶尖朝上、叶基朝下**） | `adaxial`（叶上面） |
| 叶片背面 | `apex_up` | `abaxial`（叶下面），文件名后缀 `_ab` |
| 整叶（含叶柄） | `apex_up` | `adaxial` |
| 叶柄 | `apex_up`（叶柄端朝上 —— 叶柄的"先端"是**离叶身的一端**） | `n_a` |

> **注意方向反转**：叶柄的先端是离叶身的一端，与叶片相反。00 §9.3 已明确。

---

## 2. 模块划分（A–H 范式在本器官的落地）

### 2.1 叶的模块构成

| 模块 | 名称 | 回答的问题 | 主要产物层 | 与 petal 的差异 |
|---|---|---|---|---|
| A `geometry` | 整体几何与轮廓 | 叶是什么形、多宽多长、哪头宽、**怎么裂** | 轮廓 Mask / 网格边界 | **+ 叶裂维度 + 叶柄 + 托叶 + 叶序** |
| B `margin` | 边缘形态 | 叶缘是全缘、锯齿、波状还是裂 | 轮廓扰动 | 枚举换用 `leaf_margin` 子集 |
| C `venation` | 脉纹结构 | 叶脉怎么长、主脉几条、侧脉角与密度、网不网 | 颜色层 + 凹凸层 | **+ 网脉 / 小眼 / 三出脉等叶片专有脉序** |
| D `surface` | 表面微观质感 | 表皮细胞、质地、**叶面起伏**、毛被 | Normal / Roughness | **+ `leaf_surface` / `leaf_texture`** |
| E `color` | 色彩与色素 | 基底什么色、怎么渐变、色素族 | Albedo 基底 | **+ 背面色 / 秋色 / 斑驳（variegation）** |
| F `pattern` | 斑纹与图案 | 有没有斑点 / 条纹 / 斑块 | Albedo 图案层 | 零改动 |
| — | **无 `deformation`** | — | — | **叶片不适用**（V-28） |
| H `material` | 材质与光照响应 | 反光、蜡质、半透、绒面 | Shader 参数 | 零改动 |
| `attachment` | 着生与连接 | 怎么长在茎上、叶柄朝向 | 装配排布 | 承通用 + 叶专属 |
| `assembly` | 装配参数 | 在枝条上的位置与散布 | 装配 | 承通用 |

### 2.2 六个叶专属维度 → 模块落点

| 维度 | 落点 | 字段 |
|---|---|---|
| 轮廓形状 | `geometry.outline_shape` | `leaf_outline` 词表（22 值） |
| **叶裂** | `geometry.lobe_type` + `geometry.lobe_count` + `geometry.lobe_depth` + `geometry.lobe_pattern` | 专有 |
| 叶缘 | `margin.margin_type` + `margin_depth` + `margin_frequency` + `margin_curl_angle_deg` + `margin_irregularity` | `leaf_margin` 词表 |
| **叶脉** | `venation.venation` + `midrib_count` + `secondary_vein_angle_deg` + `secondary_vein_count` + `secondary_vein_density` + `reticulation_density` + `areoles_present` + `vein_branch_count` | `leaf_venation` 词表（10 值） |
| **叶面形态** | `surface.leaf_surface`（`rugose` / `plicate`）+ `geometry.width_envelope` | 专有 |
| **毛被** | `surface.trichome_type` + `trichome_density` + `trichome_length` + `surface.sheen_distribution` | 承通用 |
| **叶柄** | `geometry.petiole_length` + `petiole_ratio` + `petiole_diameter` | 专有 |
| **托叶** | `geometry.has_stipules` | 专有（布尔） |
| **叶序** | `geometry.leaf_arrangement` + `phyllotaxy_angle_deg` + `leaf_angle_deg` + `internode_length` | 专有 |
| **复叶** | `geometry.lamina_type` + `leaflet_count` + `geometry.compound_type` | 专有 |

### 2.3 装配层级（叶在植株中的位置）

```
叶（lamina / leaf）
      ↓  attachment: alternate / opposite / decussate / whorl / basal
枝条（stem / branch）
      ↓  attachment: whorl / hierarchy / phyllotaxis
整株（whole_plant）        ← 见 docs/60-whole-plant.md
```

**接口参数**（`00` §10.2 / `01` §5.1）：

| 接口参数 | 语义 | 叶上的典型值 |
|---|---|---|
| `attachment_type` | 着生模式（枚举 14 值） | `alternate` / `opposite` / `decussate` / `whorl` / `basal` |
| `insertion_point` / `insertion_axis` | 着生点 / 着生轴 | 节点位置 + 茎轴方向 |
| `count` + `count_distribution` | 数量及分布 | 单节点叶数（对生 = 2） |
| `radial_start_deg` / `radial_step_deg` / `radial_jitter_deg` | 环状排列 | 轮生叶 = `360 / count` |
| `tilt_deg` / `tilt_jitter_deg` | 张开角 | 叶与茎的夹角 |
| `scale` / `scale_jitter` | 缩放 | 相对茎尺度 |
| `distribution` | 散布分布 | 沿枝条的叶位散布（`phyllotaxis` 黄金角） |

---

## 3. 参数表（核心）

> **表格式**（承既有 petal §3.1）：`| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |`
>
> **四问**（`00` §1.2 P1）：① 怎么测 ② 取值域 ③ 怎么算 ④ 怎么用。
> **2D 贴图层取值**：`Mask` / `Albedo-基底` / `Albedo-渐变` / `Albedo-图案` / `Normal` / `Roughness` / `SSS` / `不落贴图`。

---

### 3.1 模块 A · `geometry`（整体几何与轮廓）

**字段来源**：`schemas/leaf.schema.json#properties/geometry`（37 字段）

#### 3.1.1 轮廓核心（7 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `length_width_ratio` | 叶长与叶宽之比 | 数值 `0.05`–`20.0`；`T_RATIO` | 宽度包络与长轴的比例；生成器**总是由分项重算**（`00` §3.2 派生量规则） | 决定 Mask 的长宽比 | 决定参数域 `x` 跨度 | 无 default；由 `outline_shape` × `widest_point` 推导。**派生量只作交叉校验** |
| `outline_shape` | 叶片轮廓形状 | 枚举 20 值（`leaf_outline` 词表，见 §8.1）：`ovate` / `obovate` / `elliptic` / `lanceolate` / `oblanceolate` / `oblong` / `orbicular` / `spatulate` / `linear` / `reniform` / `cordate` / `sagittate` / `hastate` / `peltate` / `pinnatifid` / `palmatifid` / `palmatipartite` / `pinnatipartite` / `dissected` / `linear_lanceolate` / `trilobed` / `acuminate_lanceolate` | 每值对应一组**基准样条控制点**（左右边界）；`pinnatifid` / `palmatifid` / `palmatipartite` / `pinnatipartite` / `dissected` / `trilobed` 的控制点**自带裂口**，再由 `lobe_type` / `lobe_count` / `lobe_depth` 微调 | Mask 轮廓 | 参数域边界 | **枚举不随机**（`00` §6.4）。**注意**：`leaf_outline` 词表有 22 个值，但 leaf schema 的 `geometry.outline_shape` 实际取其中 20 个子集（不含 `linear_lanceolate` 之外的…；以 schema 为准）→ **已入 schema v1.0**（`leaf_outline` 与 `geometry.outline_shape` 的差集见 §9.4 A-1） |
| `widest_point` | 叶身最宽处沿长轴的位置 | 数值 `0.0`–`1.0`；`0` = 基部，`1` = 先端 | 调整 `width_envelope` 峰值位置 | 间接（Mask 胖瘦分布） | `width_at(t)` 峰值 | 无 default；由 `outline_shape` 基准给出 |
| `apex` | 叶尖形态 | 枚举 8 值（`apex` 词表子集）：`obtuse` / `acute` / `acuminate` / `emarginate` / `truncate` / `obcordate` / `tridentate` / `fimbriate` | 叶尖控制点组：圆弧 / 锐角 / 长尖 / 内凹 / 平截 / 倒心 / 三浅齿 / 细丝分裂 | Mask 先端收口 | 先端段法线 | 承既有 petal 值域（只可增不可减） |
| `base` | 叶基形态 | 枚举 7 值（`base` 词表子集）：`cuneate` / `rounded` / `cordate` / `truncate` / `oblique` / `attenuate` / `clawed` | 叶基控制点收窄方式 | Mask 基部收口 | 基部段法线 | `peltate`（盾形）叶需由 `outline_shape: peltate` 表达，本字段的 `peltate` 属 `base` 词表但 leaf schema 未取 → **已入 schema v1.0**（§9.4 A-2） |
| `symmetry` | 左右对称性 | 枚举 3 值：`symmetric` / `asymmetric` / `oblique_base` | `symmetric`：左右共享控制点镜像；`asymmetric`：左右各一组；`oblique_base`：共享上部、基部两角独立 | Mask 两侧 | 参数域左右边界 | 与 `symmetry_axis_x` 联动 |
| `symmetry_axis_x` | 对称轴横向偏移 | 数值 `-0.5`–`+0.5`；`0` = 恰居中 | 轮廓沿 X 平移 + 宽度包络偏置 | Mask 整体偏移 | 参数域 X 偏移 | `symmetry ≠ symmetric` 时生效 |

#### 3.1.2 对称 / 朝向 / 精细轮廓（10 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `base_asymmetry_deg` | 叶基两角不对称角差 | 数值 `-180`–`180`（度） | 仅 `oblique_base`：左右基角与中轴的夹角差 | Mask 基部两角 | 基部段切线 | 与 `symmetry: oblique_base` 配套 |
| `asymmetry_amount` | 不对称程度 | 数值 `0.0`–`1.0`；强度语义 | 左右控制点组的横向分离比例 | Mask | 参数域 | **schema default `0.0`** |
| `face` | 正背面声明 | 枚举 4 值：`adaxial` / `abaxial` / `both` / `n_a` | 选采贴面 / 双面策略 | 决定本批是正面还是背面 | 壳体内外表面材质 | **schema default `adaxial`**；薄片器官**必须**有（V-27） |
| `uv_mode` | UV 布局模式 | 枚举 2 值：`full` / `mirrored_half` | `full` 全矩形域；`mirrored_half` 只存右半，左半 `u → 1-u` | 决定 UV 采样 | 网格 UV 与贴图 UV 共享同一参数域 | **schema default `full`** |
| `orientation` | 朝向 | 枚举 6 值 | 贴图与网格的默认摆放 | 决定图中指向 | 网格按同一 `orientation` 生成 | **schema default `apex_up`**；批量表内必须唯一（V-26）。**注意**：这是 `00` §11.2 的改名字段（旧 `geometry.orientation`），新名在 `meta.orientation`，schema 同时保留两处（`meta.orientation` + `geometry.orientation`） |
| `outline_spline` | 轮廓样条 | `T_FIELD`（`$ref` `_common#/$defs/splineSpec`）：`kind: spline` + `control_points[{t, value}]` + `interpolation` + `closed` | `t` 沿轮廓弧长 `[0,1]`（严格递增、首 0 末 1），`value` = 该点法向位移 | Mask 边界精修 | 参数域边界精修 | 与 `outline_shape` **二选一生效**；给了样条则以样条为准（`outline_shape` 仅作检索标签） |
| `width_envelope` | 宽度包络采样点 | 数组：每项 `[[t, w], ...]`，`t ∈ [0,1]`，`w` = 归一化半宽；`minItems: 1`，每项 `minItems: 2` / `maxItems: 2` | 逐 `t` 插值半宽，`x = ±w(t)`；**这是叶的主要轮廓表达**（叶形变化比瓣更依赖包络） | Mask 胖瘦 | `x = (s - 0.5) * width_at(t)` | 给了则优先于 `outline_shape` 推导 |
| `outline_noise` | — | **叶 schema 无此字段** | — | — | — | **已入 schema v1.0**（§9.4 A-3）：`petal` 有 `geometry.outline_noise`，叶应有同名同构字段（叶缘自然不规则同样需要） |
| `lamina_type` | 叶身类型 | 字符串（`leaf_lamina` 词表，5 值：`simple` / `compound` / `pinnately_compound` / `palmately_compound` / `trifoliate`） | 决定是单叶身还是多小叶；复叶时切换到多小叶装配模式 | Mask（单叶身或整复叶） | 网格 | **已入 schema v1.0（枚举）**（schema 中此字段是自由字符串 `type: string`；`leaf_lamina` 词表状态 `pending_01`） |
| `leaflet_count` | 小叶数 | 整数 `0`–`100` | 复叶的小叶数量 | Mask | 网格 | **已入 schema v1.0**（复叶类型枚举：羽状 / 掌状 / 三出） |
| `is_pinnate_venation` | 是否羽状脉 | 布尔 | 复叶的小叶脉序简化判定 | 不落贴图 | 网格 | 承既有 petal 字段名 |

#### 3.1.3 **叶裂**（4 字段，专有）

> **叶裂是叶片最容易被混淆的维度**：裂 vs 缺刻 vs 齿，是三件事。`01-organ-taxonomy.md` §8.13 把它单列。

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `lobe_type` | 叶片分裂类型 | 枚举 5 值（`lobe_type` 词表）：`palmate` 掌状分裂 / `pinnate` 羽状分裂 / `palmatifid` 掌状深裂 / `pinnatifid` 羽状深裂 / `pinnatisect` 全缘羽裂 | 选择裂口生成器：`pinnate` = 裂口沿主脉两侧对称排列；`palmate` = 裂口自基部放射；`*_fid` = 裂口深达近中脉 / 近基部 | Mask 轮廓 | 参数域边界 | 词表 `lobe_type` 状态 `confirmed`。**与 `margin.margin_type` 的 `lobed` 区别**：`lobed` 是**边缘浅裂**（轮廓不规则），`lobe_type` 是**叶片主轮廓的深裂**（改变整叶形状） |
| `lobe_count` | 裂片数 | 整数 `0`–`50` | 单侧裂片数（掌状裂则按裂口总数计） | Mask | 参数域 | **已入 schema v1.0**（§9.4 A-4） |
| `lobe_depth` | 裂深（裂口深入叶片的比例） | 数值 `0.0`–`1.0` | 裂口法向深入量 ÷ 局部半宽；`0` = 无裂，`1` = 裂至中脉 | Mask 裂口深度 | 参数域 | **已入 schema v1.0**（§9.4 A-4）。与 `margin.margin_depth` 的区别：后者是**边缘齿深**（局部浅），本字段是**主轮廓裂深**（整体深） |
| `lobe_pattern` | 裂片排列方式 | 枚举：`opposite` 对生 / `alternate` 互生 / `pinnatifid` 羽状全裂 / `decurrent` 羽状延伸 | 决定裂片在主轴上的间距规律 | Mask | 参数域 | **已入 schema v1.0（枚举）**（§9.4 A-5） |

> **术语来源**（`01` §8.13）：掌状分裂 `palmate` / 羽状分裂 `pinnate` / 掌状深裂 `palmatifid` / 羽状深裂 `pinnatifid` / 全缘羽裂 `pinnatisect`。

#### 3.1.4 **叶柄 / 托叶**（4 字段，专有）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `petiole_length` | 叶柄长度 | 数值 `0.0`–`5.0`；归一化，相对 `ref_length` | 叶柄段的轴向长度（相对叶长；>1 表示柄比叶身长） | **单叶特写不落贴图**（去柄） | 网格 | **单叶贴图默认去叶柄**（`00` §9.3）。若叶柄本身是辨识特征，另出「叶 + 叶柄」整叶特写 |
| `petiole_ratio` | 叶柄长 / 叶长 | 数值 `> 0`，`≤ 10.0`；`T_RATIO` | 柄长比（叶柄长 ÷ 叶身长） | 不落贴图 | 网格 | **派生量**：生成时由 `petiole_length` 与叶长重算，档案值只作交叉校验（V-25） |
| `petiole_diameter` | 叶柄直径 | 数值 `0.0`–`0.2`；归一化，相对 `ref_length` | 柄的直径 | 不落贴图 | 网格 | — |
| `has_stipules` | 有无托叶 | 布尔 | `true` → 在叶基生成一对托叶（独立小叶状结构） | 单叶特写**不落贴图**（托叶随柄去除）；整叶特写落贴图 | 网格 | 对应 `01` §8.13「无托叶 `exstipulate` / 托叶 `stipule`」。**托叶的具体形态参数（大小 / 形状 / 位置）当前无字段** → **已入 schema v1.0**（§9.4 A-6） |

> **叶柄网格拓扑（低模）**：叶柄不是封盖圆管，而是沿 +Y 的**平面条带**（3 环 × 2 顶点 = 6 顶点 / 4 三角），
> 宽度 = `petiole_diameter`；法线按圆管两侧补偿（左缘 −X / 右缘 +X，相差 180°），正反两面都受光。
> 条带落在叶面 XY 平面，两端不封盖，水密性由叶基嵌入（C-12-4）与宿主遮挡保证。
> quad 方片叶不建 3D 叶柄（贴图自带叶柄）。
>
> **叶柄 / 托叶颜色与归组**：柄、托叶复用叶的 `color.base_*` 作基色，与叶身同属一个叶器官；
> 装配层把三者 `merge` 成一个 `lamina` 部件并套用同一套 per-leaf 抖动，导出归入 leaf 材质组
> （不进 stem 树皮组）。颜色逐顶点保留，不与茎/树皮做跨部件平均。

#### 3.1.5 **叶序与着生角度**（4 字段，专有）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `leaf_arrangement` | 叶序（叶在茎上的排列） | 枚举 7 值（`leaf_arrangement` 词表）：`alternate` 互生 / `opposite` 对生 / `decussate` 交互对生 / `whorled` 轮生 / `basal` 基生 / `distichous` 二列互生 / `rosulate` 莲座状 | 决定装配时的排布算法：`alternate` 逐个交错（步长 180°）；`opposite` 同一节成对（步长 180°，成 2 个一组）；`decussate` 相邻轮旋转 90°；`whorled` 每节 n 叶（步长 360/n）；`basal` / `rosulate` 全部从基部丛生 | 不落贴图 | 装配排布 | 词表 `leaf_arrangement` 状态 `pending_01` → **已入词表**。另 `phyllotaxis` 词表（5 值 `alternate` / `opposite` / `whorled` / `distichous` / `spiral`）对应 `01` §8.11 的整株级叶序，两表分工见 §3.1.6 备注 |
| `phyllotaxy_angle_deg` | 叶序螺旋角 | 数值 `0.0`–`360.0`（度） | 螺旋叶序的黄金角（`01` §8.11：137.5°） | 不落贴图 | 装配排布 | `leaf_arrangement` 为互生 / 螺旋时的排布角 |
| `leaf_angle_deg` | 叶与茎的夹角 | 数值 `-180`–`180`（度） | 叶面法线与茎轴的夹角（叶的张开程度） | 不落贴图 | 装配旋转 | 与 `assembly.tilt_deg` 区别：本字段是解剖固定角，`tilt_deg` 是装配抖动 |
| `internode_length` | 节间长（相邻两叶之间的茎段长） | 数值 `0.0`–`3.0`；归一化，相对 `ref_length` | 节间在茎上的分布长度 | 不落贴图 | 装配 | 与 `stem.geometry.internode_length`（`0.0`–`100.0`）是**同概念不同基准**：叶侧是相对叶长，茎侧是相对茎长 |

> **两套叶序词表的关系**（`01` §8.11 vs `01` §8.13）：

| 词表 | 层级 | 值 | 用在哪 |
|---|---|---|---|
| `phyllotaxis` | **整株级**（§8.11） | `alternate` / `opposite` / `whorled` / `distichous` / `spiral` | `whole_plant.geometry.phyllotaxis`（见 `docs/60-whole-plant.md`） |
| `leaf_arrangement` | **器官级**（§8.13 + `leaf_arrangement.json`） | 7 值，含 `basal` / `rosulate` / `decussate` | `leaf.geometry.leaf_arrangement`（本文档） |
| `attachment_type` | 装配级（`01` §5.5） | `alternate` / `opposite` / `decussate` / `whorl` / `basal` | 装配排布算法 |

> **一致性要求**：三处取值必须能映射（`alternate`↔`alternate`↔`alternate`，`whorled`↔`whorl`，`rosulate`↔`basal`）。**TODO：待 architect 定义映射表**（§9.4 B-x）。

---

### 3.2 模块 B · `margin`（叶缘）

**字段来源**：`schemas/leaf.schema.json#properties/margin`（6 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `margin_type` | 叶缘类型 | 枚举 17 值（`leaf_margin` 词表）：`entire` 全缘 / `serrate` 锯齿 / `serrulate` 细锯齿 / `crenate` 圆齿 / `crenulate` 细钝齿 / `dentate` 齿状 / `doubly_serrate` 重锯齿 / `undulate` 波状 / `sinuate` 深波状 / `lobed` 浅裂 / `incised` 深裂 / `revolute` 反卷 / `involute` 内卷 / `ciliate` 缘毛 / `spinose` 具刺 / `crisped` 皱波 / `dentate` 等 | 边界位移函数：齿形三角波 / 圆齿正弦波 / 波浪低频正弦 / 重锯齿（双频叠加）/ 缘毛（高频细毛）/ 具刺（稀疏硬凸起） | Mask 边界 + 边缘明暗带 | 边缘卷曲段 | **注意**：叶的 `margin_type` 用 `leaf_margin` 词表（17 值），与 petal 的 `margin_type`（11 值）**不是同一个词表**。叶独有：`doubly_serrate` / `sinuate` / `incised` / `ciliate` / `spinose` / `crenulate` |
| `margin_depth` | 齿 / 波 / 缺刻深入局部半宽的比例 | 数值 `0.0`–`0.4` | 边界扰动振幅相对局部半宽（`00` §3.2 `margin_depth` 度量定义） | Mask 边界深度 | 边缘起伏幅度 | 全缘 = `0`；与 `margin_type` 联动 |
| `margin_frequency` | 沿边缘一周的齿 / 波周期数 | 数值 `1.0`–`80.0` | 扰动函数的周期数参数 | Mask 齿密度 | 边缘周期 | 细锯齿高频；大波低频 |
| `margin_curl_angle_deg` | 叶缘内卷 / 反卷角度 | 数值 `-180`–`180`（度）；**负 = 内卷（朝背面），正 = 反卷（朝正面）**（`00` §3.4） | 3D 网格边缘截面角度；2D 贴图通过边缘明暗带近似降级 | **降级**：边缘 1–3 px 明暗渐变带 | 边缘卷曲段法线 | `0` = 不卷；布尔语义由符号承载。`margin_type: revolute` / `involute` 时本字段是主控 |
| `margin_irregularity` | 齿 / 波大小的随机不一致度 | 数值 `0.0`–`1.0` | 每个齿 / 波振幅乘随机扰动；`0` = 规则重复 | Mask 齿形变化 | 同 | **schema default `0.25`**（`00` §4.4） |
| `seed` | 叶缘扰动随机种子 | 整数 | 覆盖 §6.1 路径派生值 | 全部边缘层 | 同 | 显式覆盖优先 |

> **叶缘 vs 叶裂的边界**（易错点）：

| 现象 | 用哪个字段 | 为什么 |
|---|---|---|
| 边缘细齿（锯齿 / 圆齿 / 重锯齿） | `margin.margin_type` + `margin_depth` | 齿浅，不改变主轮廓 |
| 边缘浅裂 / 深裂（轮廓不规则但非主形状） | `margin.margin_type: lobed` / `incised` | 浅裂是边缘性质 |
| 主轮廓深裂（羽状 / 掌状分裂，整叶形状改变） | `geometry.lobe_type` + `lobe_count` + `lobe_depth` | 改变**整叶形状**，不只是边缘 |
| 羽状全裂（裂至中脉） | `geometry.outline_shape: pinnatipartite` 或 `lobe_type: pinnatisect` | 裂太深，轮廓本身就是裂片 |

---

### 3.3 模块 C · `venation`（叶脉）

**字段来源**：`schemas/leaf.schema.json#properties/venation`（15 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `venation` | 叶脉序类型 | 枚举 10 值（`leaf_venation` 词表）：`pinnate` 羽状脉 / `palmate` 掌状脉 / `parallel` 平行脉 / `arcuate` 弧形脉 / `brochidodromous` 网状脉 / `craspedodromous` 直出脉 / `campylodromous` 弧曲脉 / `dichotomous` 二叉脉 / `invisible` 隐脉 / `triplinerved` 三出脉（另见 `pinnatifid` / `palmatifid`） | 选择脉线生成器：`pinnate` 中脉 + 两侧羽状侧脉；`palmate` 自基部放射多主脉；`parallel` 近平行纵向；`arcuate` 侧脉弧形向前；`brochidodromous` 侧脉末端相接成网；`craspedodromous` 侧脉直达叶缘；`campylodromous` 侧脉弯曲成弧；`dichotomous` 二叉等分；`triplinerved` 三出脉（基部三条主脉） | Albedo 脉线 + Normal 凸起 | 网格表面脉纹 | 叶 schema 的 `venation.venation` 取 `leaf_venation` 的 9 值（`pinnate` / `palmate` / `parallel` / `arcuate` / `brochidodromous` / `craspedodromous` / `campylodromous` / `dichotomous` / `invisible`）；`01` §8.5 另列 `triplinerved` / `pinnatifid` / `palmatifid` → **已入 schema v1.0**（§9.4 A-7） |
| `midrib_count` | 主脉条数 | 整数 `0`–`15` | 主脉数量：`pinnate` = 1，`palmate` / `triplinerved` = 3–5，`parallel` = 多条等宽 | Albedo 脉线宽度分级 | 同 | `0` 合法（无主脉） |
| `secondary_vein_angle_deg` | 侧脉与主脉夹角 | 数值 `0.0`–`90.0`（度） | 侧脉分叉角 | Albedo 脉线走向 | 同 | 羽状脉常用；掌状脉不适用 |
| `secondary_vein_count` | **单侧**侧脉条数 | 整数 `0`–`120` | 显式指定单侧侧脉数（与 `secondary_vein_density` 二选一优先） | Albedo | 同 | schema description 明示"单侧侧脉条数" → 总侧脉数 = 2×（对 `pinnate`） |
| `secondary_vein_density` | 侧脉疏密 | 数值 `0.0`–`1.0` | 侧脉间距的倒数映射 | Albedo | 同 | `0` = 无侧脉。与 `secondary_vein_count` 冲突时**显式 count 优先** |
| `vein_color_mode` | 脉线与叶面的色差方向 | 枚举 3 值：`darker` / `lighter` / `same` | 脉线色 = 叶面主色按 HSL 明度偏移 | Albedo 脉线层 | 同 | `same` = 同色仅靠凹凸 |
| `vein_width` | 脉线宽度 | 数值 `0.0005`–`0.1`（归一化，相对 `ref_length`） | 主脉 / 侧脉分两级（侧脉 = 0.4×） | Albedo 脉线宽度 | 同 | — |
| `vein_opacity` | 脉线不透明度 | 数值 `0.0`–`1.0` | 脉线层 alpha | Albedo 脉线 alpha | — | **schema default `0.35`**（`00` §4.4）；`venation: invisible` → `0` |
| `vein_bump_strength` | 脉纹在法线层的凸起强度 | 数值 `0.0`–`1.0` | 脉线作为 Normal 高度场（`vein_width` 为宽度的高斯剖面） | Normal 通道 | 表面微起伏 | 叶脉通常**下凹**（支脉陷入叶面）；本字段的符号约定为"凸起强度"，故叶脉应取**低值或 0**并靠 Albedo 表达 → **已入 schema v1.0**（缺"脉下凹"负值语义，§9.4 A-8） |
| `vein_branching` | 脉线是否分叉 | 布尔 | 侧脉末端是否生二级分叉 | Albedo + Normal | 同 | 承既有 petal 字段名 |
| `vein_branch_count` | 侧脉分叉次数 | 整数 `0`–`12` | 分叉递归深度 | Albedo + Normal | 同 | schema description 明示 |
| `vein_color` | 脉线绝对颜色 | HSL / RGB（可空） | 显式脉线色；给了则覆盖 `vein_color_mode` 的计算结果 | Albedo 脉线层 | 同 | 与 `vein_color_mode` 冲突时**显式色优先** |
| `reticulation_density` | **网脉密度** | 数值 `0.0`–`1.0` | 在主 / 侧脉之间插入细网脉，构成网状脉络 | Albedo 细网线 | 同 | 网状脉（`brochidodromous`）的主力参数 |
| `areoles_present` | **是否具蜂窝状小室（穿孔）** | 布尔 | 脉交点处生成小眼（网眼） | Albedo 小眼 | 同 | schema description：「是否具蜂窝状小室（穿孔）」。网状脉的次级特征 |

> **叶脉 vs 花瓣脉纹的两处关键差异**：
> 1. 叶脉**常下凹**（脉陷入叶面），花瓣脉纹常**微凸**。这是同一个 `vein_bump_strength` 字段在两器官的**取值方向相反**——叶取低值 / 0。
> 2. 叶脉**必须有主脉**（叶的运输骨架），花瓣脉纹可以没有（`venation: invisible`）。

---

### 3.4 模块 D · `surface`（表面微观质感）

**字段来源**：`schemas/leaf.schema.json#properties/surface`（12 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `epidermal_cell` | 表皮细胞类型 | 枚举 4 值：`conical` / `flat_striated` / `smooth` / `trichome` | 微观 Normal 生成器（半球 / 圆锥点阵 / 平行条纹 / 低幅噪声 / 发丝） | Normal（微观） | 表面微几何 | 承既有 petal 值域 |
| `surface_quality` | 表面质感大类 | 枚举 7 值：`waxy` / `glossy` / `velvety` / `succulent` / `thin_membranous` / `translucent` / `wrinkled` | 映射到 `material` 的 Roughness / Clearcoat / SSS 组合 | Normal + Roughness | 同 | 叶 schema 取 7 值（`surface_quality` 词表 14 值中的子集，缺 `rough` / `ribbed` / `warty` / `farinose` / `viscid` / `coriaceous` / `membranous`）→ **已入 schema v1.0**（§9.4 A-9；`01` §8.6 已把 `coriaceous` 革质 / `membranous` 膜质标注为「新增（叶）」，理应可用） |
| `micro_noise_frequency` | 微观纹理周期数 | 数值 `1.0`–`500.0` | 细胞尺度噪声频率 | Normal | 表面微起伏 | — |
| `micro_noise_amplitude` | 微观凹凸强度 | 数值 `0.0`–`1.0` | 微观噪声幅度 | Normal | 同 | — |
| `striation_direction` | 条纹纹理方向 | 枚举 5 值：`none` / `parallel` / `radiate` / `random` / `transverse` | 条纹法线方向（叶的纵向条纹常见） | Normal | 同 | 叶 schema 比 petal 多 `transverse` |
| `trichome_density` | 毛被密度 | 数值 `0.0`–`1.0`；**强度语义** | 毛发生成器的密度；`0` = 确认无毛 | Normal + Albedo | 发丝几何 | **schema default `0.0`**。强度语义 → `0` 时**跳过整个毛层**（`00` §3.5） |
| `trichome_length` | 毛长 | 数值 `0.0`–`1.0`（相对 `ref_length`） | 毛的法向偏移长度 | Normal | 同 | 与 `trichome_density` 配套 |
| `trichome_type` | **毛的类型** | 枚举 9 值（`trichome_type` 词表）：`none` / `glabrous` / `pubescent` / `villous` / `tomentose` / `glandular_hairy` / `hispid` / `stellate` / `lepidote` | 选择毛发几何生成器（长软毛 / 密毡毛 / 腺毛 / 硬毛 / 星状毛 / 鳞片） | Normal | 同 | 与 `trichome_density` 配套；`density = 0` 时无意义。**`01` §8.6 的毛被术语全部落在这里** |
| `abaxial_difference` | 背面与正面的差异度 | 数值 `0.0`–`1.0` | 背面（`abaxial`）资产的独立偏差幅度（色 / 粗糙度 / 毛密度） | 背面资产独立生成 | 壳体内表面材质 | `face: both` 时用；`0` = 双面一致 |
| `leaf_surface` | **叶面被毛 / 纹理状态** | 字符串（`leaf_surface` 词表 9 值：`glabrous` / `pubescent` / `villous` / `hispid` / `glaucous` / `punctate` / `rugose` / `plicate`） | 叶片整体表面状态标签 + 对应的宏观纹理（`glaucous` → 白粉层；`punctate` → 透明腺点；`rugose` → 皱缩起伏；`plicate` → 折叠状褶） | Normal（宏观起伏）+ Roughness（白粉） | 表面微起伏 | 词表 `leaf_surface` 状态 `pending_01` → **已入词表**。schema 中此字段是自由字符串 `type: string` |
| `leaf_texture` | **叶片质地** | 字符串（`leaf_texture` 词表 5 值：`herbaceous` / `coriaceous` / `succulent` / `membranous` / `papery`） | 质地图标：影响 `thickness` 建议值、`roughness` 建议值、SSS 强度 | Roughness + SSS | 网格厚度 | 词表 `leaf_texture` 状态 `pending_01` → **已入词表**。schema 中此字段是自由字符串 `type: string` |

> **叶面形态的四个表达位**（易错点）：

| 形态 | 表达位 | 字段 |
|---|---|---|
| **平整** | 默认 | `surface.leaf_surface` 不取 `rugose` / `plicate`；`surface_quality` 不取 `wrinkled` |
| **皱褶（皱缩）** | 表面起伏 | `surface.leaf_surface: rugose` + `surface.surface_quality: wrinkled` + `surface.micro_noise_amplitude` 提高 |
| **下凹（叶面凹陷）** | 宽度包络 + 轮廓 | `geometry.width_envelope` 沿长轴的中间段收窄（形成两侧上翘的槽状） |
| **脉皱（脉间皱缩）** | 脉纹 + 皱褶场 | `venation.vein_bump_strength` 低值（脉下凹）+ `surface.micro_noise_frequency` 调到与脉间距同频（形成沿脉的皱） |

> **叶的 `thickness`**：叶 schema **无 `deformation` 模块**（叶无"杯状"概念），因此**叶片厚度当前无独立字段**。`leaf_texture` 的质地（`coriaceous` / `succulent` / `papery`）是厚度的**唯一**间接表达。→ **已入 schema v1.0**（§9.4 A-10：叶需要 `thickness` 字段；否则革质叶与膜质叶在 3D 上无法区分）

---

### 3.5 模块 E · `color`（色彩与色素）

**字段来源**：`schemas/leaf.schema.json#properties/color`（17 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `pigment_class` | 色素族（可多选） | 数组，元素取自 6 值：`anthocyanin` / `carotenoid` / `flavonoid` / `betalain` / `chlorophyll` / `achromatic` | **色域约束器**：叶以 `chlorophyll` 为主，秋季变 `carotenoid` / `anthocyanin` | 约束 Albedo | 同 | 承既有 petal 值域。**叶的 `base_color` 必须落在绿色域**（除非已转色） |
| `base_color` | 叶面主色 | HSL（`h` `0`–`360`，`s`/`l` `0`–`1`）或 RGB；顶层 `meta.color_space` 声明，**默认 `hsl_srgb`** | Albedo 基底层主色 | Albedo 基底 | 基底色 | 不得混用 HSL 与 RGB（V-13） |
| `gradient_axis` | 渐变方向 | 枚举 4 值：`none` / `base_to_apex` / `margin_to_center` / `apex_to_base` | 方向性梯度场 | Albedo 渐变层 | 同 | 承既有 petal 值域 |
| `gradient_strength` | 渐变幅度 | 数值 `0.0`–`1.0` | 端色与基色的混合权重 | Albedo 渐变层 | 同 | **schema default `0.0`** |
| `color_apex` | 叶尖端色 | HSL / RGB（可空） | 渐变端点色 | Albedo 渐变层 | 同 | — |
| `color_base` | 叶基端色 | HSL / RGB（可空） | 渐变端点色 | Albedo 渐变层 | 同 | — |
| `base_blotch` | 叶基色晕 | 子对象：`color` / `size` `0`–`1` / `shape`（`round` / `triangle` / `cloud`）/ `feather` `0`–`1` | 叶基柔边斑块（常为异色斑） | Albedo 色晕层 | 同 | — |
| `edge_band` | 叶缘色带 | 子对象：`color` / `width` `0`–`0.5` / `feather` `0`–`1` | 沿轮廓法向的内缩带 | Albedo 色带层 | 同 | — |
| `color_variation_noise` | 色斑驳 | 子字段：`amplitude` `0`–`0.3` / `frequency` / `seed` | 低频场叠加在 `(u,v)` 上 | Albedo 基底 | 同 | `amplitude` **default `0.05`** |
| `translucent_tint` | 透光色 | HSL / RGB（可空） | 薄叶背光时的透射色 | SSS 通道 | 体积散射色 | 与 `material.sss_tint` 语义不同（贴图层 vs 材质层） |
| `color_shift` | 整体色彩修饰 | 子对象：`delta_l` / `delta_h` / `delta_s` | HSL 加法，`l` 夹取 `[0,1]` | Albedo 全局偏移 | 同 | **不得用相对描述** |
| `color_mix` | 向另一色偏移 | 子对象：`target` + `weight` | 线性空间插值 | Albedo 全局混合 | 同 | 同上 |
| `tint` | 状态色叠加 | 子对象：`state`（`bud` / `half_open` / `full_open` / `aging` / `senescent` / `dormant` / `fruiting`）+ `color` + `weight` | 状态层（嫩叶偏红 / 衰老转黄 / 秋季转色） | Albedo 状态层 | 同 | 叶的 `tint` 是**秋色 / 嫩叶色**的主通道 |
| `abaxial_color` | **叶背面颜色** | HSL / RGB（可空） | 背面资产的独立基色（常比正面浅） | 背面资产 Albedo | 壳体内表面色 | 承通用 |
| `autumn_color` | **秋色** | HSL / RGB（可空） | 落叶期的变色（`tint` 的专用槽位） | Albedo（落叶批） | 同 | 承通用 |
| `variegation` | **斑驳（异色斑）** | 子对象：`type`（字符串）/ `color` / `coverage` `0.0`–`1.0` | 沿叶脉或叶缘的异色斑带；`coverage` = 斑驳面积占比 | Albedo 斑驳层 | 同 | `type` 当前是**自由字符串** → **已入词表**（`schemas/README.md` §4 已标注） |

---

### 3.6 模块 F · `pattern`（斑纹与图案）

**字段来源**：`schemas/leaf.schema.json#properties/pattern`（12 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `pattern_type` | 图案类型 | 枚举 9 值：`none` / `spots` / `stripes` / `radial_lines` / `blotch` / `bullseye` / `band` / `speckle` / `cluster` | 选择图案生成器，裁剪在 Mask 内 | Albedo 图案层 | 同 | 承既有 petal 值域 |
| `pattern_position` | 图案沿长轴的分布区间 | 枚举 5 值：`base` / `middle` / `apex` / `margin` / `whole` | 图案分布的权重区间 | Albedo | 同 | 承既有 petal 值域 |
| `spot_count` | 斑点数量 | 整数 `0`–`500` | 泊松盘采样 | Albedo | 同 | — |
| `spot_size` | 斑点大小范围 | 子对象：`min` / `max`，各 `0.0005`–`0.2` | 逐斑点采样半径 | Albedo | 同 | — |
| `spot_shape` | 斑点形状 | 枚举 4 值：`round` / `oval` / `irregular` / `elongated` | 遮罩形状 | Albedo | 同 | 承既有 petal 值域 |
| `spot_color` | 斑点颜色 | HSL / RGB（可空） | 逐斑点色 | Albedo | 同 | — |
| `pattern_color` | 图案统一色 | HSL / RGB（可空） | 覆盖 `spot_color` 的统一色 | Albedo | 同 | 与 `spot_color` 冲突时**统一色优先** |
| `stripe_direction` | 条纹走向 | 枚举 4 值：`parallel` / `radial` / `diagonal` / `transverse` | 条纹方向场（叶的条纹常顺脉走向） | Albedo | 同 | 承既有 petal 值域 + `transverse` |
| `stripe_width` | 条纹宽度 | 数值 `0.0`–`1.0` | 相对半宽 | Albedo | 同 | — |
| `stripe_spacing` | 条纹间距 | 数值 `0.0`–`1.0` | 条纹周期 | Albedo | 同 | — |
| `pattern_feather` | 图案边缘羽化 | 数值 `0.0`–`1.0` | 图案层 alpha 的边缘衰减 | Albedo | 同 | — |
| `pattern_seed` | 图案随机种子 | 整数 | 覆盖路径派生值 | Albedo | 同 | 显式覆盖优先 |

---

### 3.7 模块 H · `material`（材质与光照响应）

**字段来源**：`schemas/leaf.schema.json#properties/material`（12 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `roughness` | 表面粗糙度 | 数值 `0.02`–`1.0` | Roughness Map 标量 / 梯度 | Roughness 通道 | 同 | **schema default `0.5`** |
| `gloss_strength` | 高光强度 | 数值 `0.0`–`1.0` | 高光强度 | Roughness 反相 | 同 | 叶面蜡质常有定向柔高光 |
| `gloss_size` | 高光范围 | 数值 `0.0`–`1.0` | 高光宽散 / 窄紧 | Roughness | 同 | — |
| `clearcoat` | 清漆层强度 | 数值 `0.0`–`1.0` | 角质层 | 不落贴图 | 同 | 革质叶高 |
| `sss_strength` | 次表面散射强度 | 数值 `0.0`–`1.0` | 散射强度 | SSS 通道 | 体积散射 | 薄叶透光高 |
| `sss_tint` | 背光散射色 | HSL / RGB（可空） | 散射色 | SSS | 同 | — |
| `velvet_sheen` | 绒面定向柔光 | 数值 `0.0`–`1.0` | Sheen | Sheen | 同 | 被绒毛的叶 |
| `color_attenuation` | 边缘 / 厚度处颜色加深衰减 | 数值 `0.0`–`1.0` | 沿厚度方向的吸收 | Albedo 边缘衰减 | 同 | — |
| `surface_noise_on_roughness` | 粗糙度微观变化强度 | 数值 `0.0`–`1.0` | Roughness 微观噪声 | Roughness | 同 | — |
| `anisotropy` | 各向异性 | 数值 `0.0`–`1.0` | 定向高光（沿脉走向） | Roughness | 同 | 叶的各向异性来自脉纹 |
| `normal_strength` | 法线强度总控 | 数值 `0.0`–`2.0` | Normal 整体倍率 | Normal | 同 | — |
| `translucency` | 整体薄透程度 | 数值 `0.0`–`1.0` | 薄透总量；**与 `sss_strength` 不同** | SSS 总量 | 同 | 叶的透光是最重要的光学特征 |

---

### 3.8 `attachment` / `assembly` / `absolute`

**字段来源**：`schemas/leaf.schema.json#properties/{attachment,assembly,absolute}`

#### 3.8.1 `attachment`（8 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `attachment_type` | 着生方式 | 字符串（自由；leaf schema 未收窄枚举） | 决定装配排布算法 | 不落贴图 | 装配 | **已入 schema v1.0**（leaf schema 中此字段是 `type: string`，应收窄为 `attachment_type` 14 值枚举，§9.4 A-11） |
| `insertion_point` | 着生点 | 三元组，归一化到父级 `ref_length` | 子器官原点在父级局部坐标中的位置 | 不落贴图 | 装配 | 必须在父级 `[-1,1]³` 内（A-02） |
| `insertion_axis` | 着生轴方向 | 三元组，单位向量 | 子器官 `+Y` 的默认方向 | 不落贴图 | 装配 | 必须是单位向量（A-03） |
| `parent_organ_code` | 母体器官 code | 字符串 | 装配图父节点标识 | 不落贴图 | — | — |
| `attachment_angle_deg` | 与母体的夹角 | 数值 `-180`–`180`（度） | 器官相对母体轴的固定倾角 | 不落贴图 | 装配旋转 | 与 `geometry.leaf_angle_deg` 配套（解剖角 vs 装配角） |
| `is_free` | 是否游离 | 布尔 | 自然状态下是否脱离母体 | 不落贴图 | — | — |
| `is_detachable` | 是否可剥离 | 布尔 | 能否单片剥离成自足 2D 单元 | 不落贴图 | — | 决定能否进 Class-A 批量贴图表 |
| `detachment_notes` | 剥离说明 | 自由文本 | 记录剥离手法（如"沿叶柄基部切断"） | 不落贴图 | — | 元数据（`T_STR`） |

#### 3.8.2 `assembly`（12 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `count` | 节点上的叶数 | 整数 `0`–`100000` | 单节点叶数（对生 = 2，轮生 = n） | 不落贴图 | 装配 | `0` 合法 |
| `count_distribution` | 数量分布 | 对象（`$ref` `_common#/$defs/countDistribution`）：`min` / `max` / `shape` | 按 §3.6.3 分布采样 | 不落贴图 | 装配 | — |
| `radial_start_deg` | 环状排列起始角 | 数值 `-180`–`180`（度） | 起始方位 | 不落贴图 | 装配 | — |
| `radial_step_deg` | 环状排列角步长 | 数值 `-180`–`180`（度） | 轮生叶 = `360 / count`（A-01） | 不落贴图 | 装配 | **由 `count` 推导，不独立手填** |
| `radial_jitter_deg` | 角度抖动幅度 | 数值 `0`–`180`（度） | 个体变异 | 不落贴图 | 装配 | L3 层随机 |
| `tilt_deg` | 相对父级轴的张开角 | 数值 `-180`–`180`（度） | 叶与枝的张开角 | 不落贴图 | 装配 | — |
| `tilt_jitter_deg` | 张开角抖动 | 数值 `0`–`180`（度） | 个体变异 | 不落贴图 | 装配 | — |
| `scale` | 缩放 | 数值 | 相对茎的尺度 | 不落贴图 | 装配 | `> 0`（A-07） |
| `scale_jitter` | 缩放抖动比例 | 数值 `0`–`1` | 个体变异 | 不落贴图 | 装配 | — |
| `phase` | 相位偏移 | 数值 `0`–`1` | 打破规则性 | 不落贴图 | 装配 | — |
| `distribution` | 散布分布 | 对象（`$ref` `_common#/$defs/distribution`）：`method` / `density` / `min_distance` / `domain` / `edge_fade` | 沿枝条的叶位散布；`method: phyllotaxis` = 137.5° 黄金角 | 不落贴图 | 装配 | `method` 8 值见 §4.3 |
| `parent` | 父级 | 对象 `{organ_code, instance_id}` | 该叶所属枝条 | 不落贴图 | 装配 | — |

#### 3.8.3 `absolute`（5 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|
| `ref_length_mm` | 参考长度（毫米） | 数值 `> 0`；**唯一**允许的顶层 `_mm` 锚点（V-07 / V-30） | 换算基准：`某归一化长度 L 的毫米值 = L × ref_length_mm` | 不落贴图 | 换算 | 若 `absolute` 缺失，其它模块内不得出现 `_mm` 字段 |
| `length_mm` | 实测长（毫米） | 数值 `> 0` | 校验用 | 不落贴图 | 换算 | V-24 校验：`length_mm / ref_length_mm` 落在归一化区间 ±2% |
| `width_mm` | 实测宽（毫米） | 数值 `> 0` | 校验用 | 不落贴图 | 换算 | 同 |
| `height_mm` | 实测厚（毫米） | 数值 `> 0` | 校验用 | 不落贴图 | 换算 | 同 |
| `mass_mg` | 干重（毫克） | 数值 `> 0` | 物种档案的体量参考 | 不落贴图 | — | 辅助检索 |

---

### 3.9 **异形叶与叶变态**

> 本节把"叶不再是叶"的特例整理成**结构化的建模决策**，而不是新增一堆孤立字段。
> **概念示例，非物种参数档案**：下表只说明**概念类别**与**对应的建模路径**，不含任何物种的参数值。

| 概念类别 | 现象（概念示例，非物种档案） | 建模决策 | 用哪些字段 |
|---|---|---|---|
| **叶变刺** | 叶退化成刺，代替蒸腾与防御功能 | **不建 `leaf` 档案** → 改建 `thorn` 档案（`organ_code: thorn`，见 `docs/30-stem-branch.md` §3.6） | 刺的字段全在 `stem` / `thorn` 体系 |
| **叶变卷须** | 叶（部分叶柄或叶身）卷曲成攀援器官 | **不建 `leaf` 档案** → 改建 `tendril` 档案（见 `docs/30-stem-branch.md` §3.5） | 卷须字段全在 `stem` / `tendril` 体系 |
| **叶变鳞片** | 叶退化成膜质鳞片（包裹茎基） | 改建 `bulb`（鳞茎）体系的**鳞片变体**，并入 `lamina`（`01` §3.2 `bulb` 黑名单：「不做单片鳞叶的独立贴图（并入 `lamina` 变体）」） | 用 `lamina` 的 `geometry` + `surface.leaf_texture: papery` |
| **叶变托叶刺** | 托叶硬化成刺 | 仍建 `leaf` 档案（`geometry.has_stipules: true`）+ `stem` 档案的刺参数 | 叶档案用 `has_stipules`；刺用 `stem.surface.spine_count` / `spine_length` |
| **叶变捕虫器** | 叶卷成捕虫瓶状 | 仍建 `leaf` 档案，用 `geometry.width_envelope` 表达瓶形 | `width_envelope` + `geometry.outline_shape` |
| **盾状叶（叶柄着生于叶面内）** | 叶柄接在叶片背面而非边缘 | 仍建 `leaf` 档案 | `geometry.outline_shape: peltate` + `geometry.base: peltate`（**注意 `base: peltate` 在 leaf schema 中未取** → TODO A-2） |
| **穿孔叶** | 叶面有规则穿孔 | 仍建 `leaf` 档案 | `venation.areoles_present: true`（网眼）+ `pattern.pattern_type`（穿孔作为图案层） |
| **异形叶（heterophylly）** | 同一植株上不同位置的叶形不同 | **建多个 `leaf` 档案**，在 `assembly` 层按位置引用 | 档案本身不变；由整株的装配档案选择不同 `leaf` 实例 |
| **叶序变态（cladophylly）** | 叶状枝代替叶 | 改建 `stem` / `branch` 档案 | 见 `docs/30-stem-branch.md` |

> **规则**：叶变态**不新增 `leaf` 模块**。要么映射到既有器官 code（`thorn` / `tendril` / `bulb`），要么映射到既有字段组合。这条规则保证 `00` §7.2「模块白名单」不被破坏。

---

## 4. 程序化生成流程（参数如何流到画面）

### 4.1 主干流程

```
              ┌─ meta.global_seed
              │  (子种子 = hash32(seed ‖ "::" ‖ 路径))
              ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 1 · 叶轮廓骨架                                         │
│   outline_shape   → 基准样条控制点（含深裂型自带裂口）         │
│   lobe_type       → 裂口生成器（掌状 / 羽状 / 深裂变体）       │
│   lobe_count      → 裂片数                                    │
│   lobe_depth      → 裂深（深入局部半宽的比例）                 │
│   width_envelope  → 逐 t 的归一化半宽（主表达）                │
│   widest_point    → 包络峰值位置                              │
│   apex / base     → 端部控制点                                │
│   symmetry*       → 左右控制点共享 or 独立                    │
│   length_width_ratio → 参数域 x 跨度                          │
│   → 2D 轮廓 (x, y)                                            │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 2 · 叶缘（模块 B）                                      │
│   margin_type      → 边界位移函数                             │
│   margin_depth     → 振幅                                    │
│   margin_frequency → 周期数                                  │
│   margin_irregularity → 逐齿随机扰动                          │
│   margin_curl_angle_deg → 卷曲角（3D 主控 / 2D 降级为明暗带）  │
│   → 叠加到阶段 1 的轮廓上                                     │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 3 · 叶脉场（模块 C）                                    │
│   venation              → 脉线生成器                           │
│   midrib_count          → 主脉                                │
│   secondary_vein_count  → 单侧侧脉条数                         │
│   secondary_vein_angle_deg → 侧脉分叉角                        │
│   reticulation_density  → 细网脉                              │
│   areoles_present       → 网眼                                │
│   → 2D 坐标 (u,v) 上的脉线场 F_vein                           │
│   vein_width / vein_opacity / vein_bump_strength / vein_color │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 4 · 叶面起伏（模块 D 的宏观部分）                         │
│   leaf_surface: rugose / plicate → 中尺度起伏场                │
│   leaf_surface: glaucous       → 白粉层（Roughness + Albedo） │
│   leaf_surface: punctate       → 透明腺点（图案层）            │
│   surface.surface_quality: wrinkled → 微观皱缩                │
│   → Normal（宏观起伏）+ Albedo（白粉）                        │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 5 · 色彩层（模块 E + F）                                │
│   base_color → Albedo 基底（受 pigment_class 色域约束）        │
│   gradient_* → 方向梯度场                                    │
│   base_blotch / edge_band → 柔边叠加                          │
│   variegation → 异色斑带                                    │
│   color_variation_noise → 低频斑驳                             │
│   pattern_* → 图案层（裁剪在 Mask 内）                        │
│   tint / autumn_color → 状态色（嫩叶 / 秋色）                  │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 6 · 微观（模块 D 的微观部分）                            │
│   epidermal_cell → 微观法线生成器                             │
│   micro_noise_* → 微观凹凸                                   │
│   trichome_* → 毛层（density = 0 则跳过）                     │
│   → Normal / Roughness / SSS 通道                            │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────┐
│ 阶段 7 · 材质（模块 H）                                      │
│   roughness / gloss / clearcoat / sss / velvet_sheen /        │
│   anisotropy / normal_strength / translucency                 │
└──────────────────────┬───────────────────────────────────────┘
                       ▼
        ┌─────────────────┴─────────────────┐
        ▼                                   ▼
  ┌──────────────┐                   ┌──────────────┐
  │ 2D 贴图输出  │                   │ 3D 网格输出  │
  │ 沿 -Z 正交   │                   │ nu×nv 顶点阵 │
  │ 投影         │                   │ u = x + 0.5  │
  │ (u,v) =      │                   │ v = t        │
  │  (X,Y)/ref   │                   │ 同参数域     │
  └──────────────┘                   └──────────────┘
```

> **叶无 `deformation` 阶段**：瓣片类的形变管线（轮廓 → 边缘 → 纵向弯曲 → 横向卷曲 → 褶皱 → 厚度 → 微观）在叶上**没有对应阶段**。叶的"起伏"全部由阶段 4（叶面起伏）+ 阶段 2 的 `margin_curl_angle_deg` 承担；叶的"厚度"由 `leaf_texture` 间接决定（→ TODO A-10）。

### 4.2 输出通道与断言

| 通道 | 文件名后缀 | 必填 | 内容 |
|---|---|---|---|
| Albedo | `_albedo` | ✔ | 基色 + 渐变 + 色晕 + 斑纹 + 斑驳 |
| Mask | `_mask` | ✔ | **严格二值**（0 / 255），其他层的裁剪域 |
| Normal | `_normal` | ✖（3D 管线必填） | 切线空间法线，RGB 编码，绿色向上 +Y |
| Roughness | `_roughness` | ✖（3D 管线必填） | 灰度粗糙度（含白粉层） |
| SSS / Translucency | `_sss` | ✖ | 透光色 / 厚度（叶的关键通道） |

**CI 断言**（`00` §9.6）：T-1 轮廓 ±3% / T-2 长宽比 ±5% / T-3 主色色相差 ≤8° / T-4 渐变端色 ≤10° / T-5 朝向 / T-6 占画幅 70%±5% / T-7 背景纯黑 / T-8 无水印。

### 4.3 散布分布算法（`distribution.method`，8 值）

| `method` | 算法 | 叶上的典型用途 |
|---|---|---|
| `none` | 规则排列 | 轮生叶（`360 / count`） |
| `uniform_grid` | 规则网格 + 小抖动 | 二列互生 |
| `jittered_grid` | 网格 + 大幅抖动 | — |
| `poisson_disk` | 最少间距采样（最自然） | 树冠上的叶片散布 |
| `fibonacci` | 黄金角立体均匀散布 | 球形冠层的叶 |
| `phyllotaxis` | **137.5° 黄金角螺旋（植物性最强）** | 互生 / 螺旋叶序的枝上叶位 |
| `clustered` | 数个中心 + 局部散布 | 短枝簇生叶 |
| `hierarchy` | 两级（父点 → 子点） | 主枝 → 小枝 → 叶 |

**`distribution` 子字段**：

| 字段 | 含义 | 取值 |
|---|---|---|
| `method` | 散布方法 | 枚举 8 值（`distribution_method` 词表） |
| `density` | 单位面积数量（归一化） | 数值 `0`–`1` |
| `min_distance` | 最小间距（归一化） | 数值 |
| `domain` | 散布域 | 枚举 6 值：`receptacle_surface` / `sphere` / `cylinder` / `hemisphere` / `volume` / `plane` |
| `edge_fade` | 边界淡出，避免贴边 | 数值 |

### 4.4 装配流程（叶 → 枝 → 植株）

| 层级 | 输入 | 过程 | 输出 |
|---|---|---|---|
| 叶 → 枝 | 叶档案 + `attachment`（`attachment_type` / `insertion_point` / `insertion_axis` / `count` / `radial_*` / `tilt_*` / `scale`） | ① 校验 `radial_step_deg = 360 / count`（A-01）② 按 `count` 复制实例 ③ 每实例算方位角 ④ 加 `tilt_deg` ⑤ 应用 `scale` | 枝上的叶实例列表 |
| 枝 → 植株 | 枝档案 + `assembly.distribution` | ① 按 `distribution.method` 在冠层上散布枝条 ② 每枝放一串叶 | 整株实例（见 `docs/60-whole-plant.md`） |

**确定性**（`00` §10.4）：

```
assemble(assembly_profile, global_seed) → instance_list
```

不读系统时间 / 文件系统 / 全局 RNG；相同输入 ⇒ 逐位相同输出。子种子路径 = `"assembly.{parent_id}.{child_organ_code}.{index}"`。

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
| 正面 | `face: adaxial`（叶上面） | 同 | 一致 |

**投影规则**：从 `+Z` 侧沿 `-Z` 方向**正交投影**；**不做透视投影**。

```
u_uv = s = x_geom + 0.5        // 几何横坐标 [-0.5, 0.5] → 贴图 U [0,1]
v_uv = t = y_geom             // 长轴，两边一致，V=0 为基部
```

### 5.2 逐字段降级表

| 参数 | 3D 侧表达 | 2D 侧降级 | 降级强度 |
|---|---|---|---|
| `geometry.outline_shape` / `widest_point` / `apex` / `base` | 参数域边界 | **无损** | 无 |
| `geometry.width_envelope` | 参数域 `width_at(t)` | **无损** | 无 |
| `geometry.lobe_type` / `lobe_count` / `lobe_depth` | 参数域边界（裂口） | **无损** | 无 |
| `geometry.symmetry_axis_x` / `base_asymmetry_deg` / `asymmetry_amount` | 参数域左右边界 | **无损** | 无 |
| `geometry.outline_spline` | 参数域边界精修 | **无损** | 无 |
| `geometry.outline_noise` | — | — | **叶 schema 无此字段**（TODO A-3） |
| `margin.margin_type` / `margin_depth` / `margin_frequency` / `margin_irregularity` | 边缘卷曲段 | **部分**（2D 只剩轮廓起伏） | 中 |
| `margin.margin_curl_angle_deg` | 边缘卷曲角 | **有损** → 边缘 1–3 px 明暗渐变带 | 高 |
| `venation.vein_bump_strength` | 表面微起伏 | **有损** → Normal 高度场（信息保留，深度丢失） | 低 |
| `venation.vein_color_mode` / `vein_color` | 表面色 | **无损**（Albedo 层） | 无 |
| `venation.reticulation_density` / `areoles_present` | 细网脉 / 小眼 | **无损**（Albedo 层） | 无 |
| `surface.epidermal_cell` | 表面微几何 | **有损** → Normal 通道 | 中 |
| `surface.trichome_density` / `trichome_length` / `trichome_type` | 发丝几何 | **有损** → Normal + Albedo 边缘毛 | 高 |
| `surface.leaf_surface`（`rugose` / `plicate`） | 宏观起伏场 | **有损** → Normal（宏观起伏保留，深度丢失） | 中 |
| `surface.leaf_surface`（`glaucous`） | 白粉层 | **无损** → Roughness + Albedo | 无 |
| `surface.leaf_surface`（`punctate`） | 腺点 | **无损** → Albedo 图案层 | 无 |
| `color.*`（含 `abaxial_color` / `autumn_color` / `variegation`） | 网格基色 | **无损**（Albedo 层） | 无 |
| `pattern.*` | 表面图案 | **无损**（Albedo 层） | 无 |
| `material.*` | Shader 参数 | **部分** → Roughness / SSS 通道 | 低 |
| **叶片厚度** | 壳体挤壳 | **不可表达** | **叶 schema 无 `thickness` 字段**（TODO A-10） |

### 5.3 叶的形变表达（与瓣片类的关键差异）

瓣片类有 `deformation` 模块（7 个阶段的形变管线），**叶没有**。对照：

| 瓣片类的形变 | 叶的对应表达 |
|---|---|
| `deformation.cup_shape` / `cup_depth`（杯状 / 兜起） | `geometry.width_envelope`（叶缘上翘形成槽状） |
| `deformation.longitudinal_curve`（纵向弯曲） | `geometry.width_envelope` + `geometry.outline_shape`（叶本身多平展；弯曲由装配姿态承担） |
| `deformation.transverse_curl`（横向卷曲） | `geometry.width_envelope` |
| `deformation.wrinkle_amount` / `wrinkle_frequency` | `surface.leaf_surface: rugose` / `plicate` + `surface.micro_noise_*` |
| `deformation.thickness` | `surface.leaf_texture`（间接）→ **TODO A-10** |
| `deformation.edge_wave_2d` | `margin.margin_type: undulate` / `sinuate` + `margin_depth` |
| `deformation.twist` | 无对应（叶不扭） |

### 5.4 UV 一致性

| 项 | 约定 |
|---|---|
| UV 域 | `[0,1]²`（贴图坐标），几何横坐标 `x ∈ [-0.5, +0.5]` |
| UV 原点 | `(0,0)` = 贴图左下角（OpenGL 约定），`v` 向上 |
| 器官占位 | 主体居中，最大跨度占画幅 **70%**（内容边界 `0.15`–`0.85`） |
| 网格顶点 | `nu` 默认 16（横向）、`nv` 默认 32（长轴），`v = 0` 为基部、`v = 1` 为先端 |
| 镜像 UV | `uv_mode: mirrored_half` → 只存右半 `u ∈ [0, 0.5]`，左半 `u → 1 - u`；**离瓣器官一律 `full`**，叶通常 `full`（除非明确做单侧叶） |

> **硬约束**：3D 网格 UV 与烘焙贴图 UV **必须共享同一参数域定义**；不一致 = 禁止发布（`00` §2.5.1）。

---

## 6. 缺省值与回退链

### 6.1 三态缺测语义

| 状态 | JSON 表达 | 语义 | 生成器行为 |
|---|---|---|---|
| **已测得** | 数值 / 字符串 / 枚举值 | 有效值 | 正常使用 |
| **未测量** | `null` | 应有但未获得数据 | 走该字段的**缺省回退链** |
| **不适用** | **字段整体省略**（不写） | 该结构在此器官不存在 | 不生成对应结构 |

> **严禁**用 `0` 表示"未测量"。`trichome_density: 0` = "确认无毛"，与"没查"是不同的事实。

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
| `geometry.face` | `adaxial` | 1 | 薄片器官必须有 |
| `geometry.uv_mode` | `full` | 1 | — |
| `geometry.orientation` | `apex_up` | 1 | 叶尖朝上；批量表内必须唯一（V-26） |
| `margin.margin_irregularity` | `0.25` | 1 | 中等不规则 |
| `venation.vein_opacity` | `0.35` | 1 | 弱可见 |
| `surface.trichome_density` | `0.0` | 1 | 默认无毛（**强度语义**，`0` = 跳过毛层） |
| `color.gradient_strength` | `0.0` | 1 | 默认纯色 |
| `color.color_variation_noise.amplitude` | `0.05` | 1 | 弱斑驳 |
| `material.roughness` | `0.5` | 1 | 中性 |

> **叶的全局工程默认**（`00` §4.4 中与叶相关的项）：`outline_noise.amplitude: 0.01` / `outline_noise.frequency: 4` / `margin_irregularity: 0.25` / `asymmetry_amount: 0.0` / `color_variation_noise.amplitude: 0.05` / `gradient_strength: 0.0` / `thickness: 0.015` / `roughness: 0.5` / `trichome_density: 0.0` / `vein_opacity: 0.35`。
> 其中 `thickness: 0.015` 是**全局默认**，但**叶 schema 无 `thickness` 字段** → **TODO A-10**。

### 6.4 置信度分级与强制要求

| 级别 | code | 判定标准 | 强制要求 |
|---|---|---|---|
| **A** 实测标定 | `A` | 采集台 / 标本测量直接得出 | 必须带 `evidence`，`source_type ∈ {capture_rig, measurement, herbarium_specimen}` |
| **B** 志书转写 | `B` | 志书 / Flora 文字描述转写 | 必须带 `evidence`，`source_type ∈ {flora, monograph, database}` |
| **C** 工程估计 | `C` | 依据近缘种 / 类群典型值估计 | 必须带 `estimate_basis`（`family_typical` / `congeneric` / `aesthetic_default` / …） |
| **D** 占位 | `D` | 尚未填写 | **不得进入正式产物**；渲染管线必须过滤 |

> **发布检查**：`D` 级计数必须为 0 才可发布（`00` §9.5 / V-19）。
> `ai_generated` / `artist_reference` / `community` / `engineering_estimate` / `template` 五类来源**永远不能支撑 A 或 B 级**。

### 6.5 叶的辨识优先级（`00` §8.2）

| 级别 | 字段 |
|---|---|
| **一级（必须正确）** | `geometry.outline_shape` + `geometry.length_width_ratio` + `color.base_color` |
| **二级（强辨识）** | `geometry.apex` + `geometry.base` + `venation.venation`（**脉序是最强叶特征**） |
| **三级（细节真实）** | `margin.margin_type` + `surface.*` + `pattern.*` |

> 一级字段的 confidence 必须 ≥ B（V-18）；一级参数**禁止**参与随机扰动超过 ±2%（`00` §6.2 L1 层）。

---

## 7. 数据采集清单

> **本项目只建模板，不填物种数据**（`01` §1.3）。本节定义**采什么、怎么测**，不含任何物种参数值。

### 7.1 采集方法与等级

| 方法 | `source_type` | 可支撑等级 | 采集内容 | 局限 |
|---|---|---|---|---|
| **标准采集台实拍** | `capture_rig` | **A** | 统一光源 + 色卡 + 比例尺的正俯视微距照片 | 需搭建采集台；只覆盖可平铺的器官 |
| **仪器实测** | `measurement` | **A** | 卡尺量叶长 / 叶宽 / 柄长 / 柄径、目镜测微尺量毛长 | 破坏性；需多点重复 |
| **腊叶标本扫描** | `herbarium_specimen` | **A**（限轮廓与脉序） | 扫描件的轮廓提取、脉序判读 | 标本压制会改变厚度与立体形态 |
| **志书文字** | `flora` / `monograph` | **B** | 形态描述段落（轮廓、裂、缘、脉序、毛被、质地） | 文字转写有歧义；须写明转写规则 |
| **结构化数据库** | `database` | **B** | POWO / eFloras 条目 | 字段名不同，需转写 |
| **野外照片** | `photo` | C（限轮廓与比例）/ A（若有同框比例尺） | 形态参照 | 光照与角度不可控 |
| **文献量化数据** | `literature` | 视原始性 | 论文中的量测表 | 需核对测量方法 |
| **类群典型值** | `template` / `engineering_estimate` | 最高 C | 同科近缘种的典型值 | 必须带 `estimate_basis` |
| **AI 生图 / 图库参考** | `ai_generated` / `artist_reference` | 最高 C | 视觉参照 | 不得支撑 A / B |

### 7.2 叶的逐字段采集清单

| 字段 | 采什么 | 怎么测 | 归一化基准 | 典型等级 |
|---|---|---|---|---|
| `length_width_ratio` | 叶长 / 叶宽 | 卡尺量叶基→叶尖的**轮廓路径长**（非直线）与垂直长轴的最大跨度 | `ref_length` | A / B |
| `outline_shape` | 轮廓形状类别 | 采集台正俯视照片 → 与基准轮廓模板比对 → 归类 | — | A / B |
| `widest_point` | 最宽处位置 | 照片上量最宽处距叶基的距离 ÷ 叶长 | `ref_length` | A |
| `apex` / `base` | 叶尖 / 叶基形态 | 照片 + 放大镜判读；志书描述转写 | — | A / B |
| `symmetry` / `asymmetry_amount` | 对称性 | 左右轮廓叠加比对；不对称量 = 左右边界横向差的均值 ÷ 半宽 | `ref_length` | A |
| `width_envelope` | 宽度包络 | 沿长轴取 9–13 个测点，量各点的横向半宽，归一化 | `ref_length` | A |
| `lobe_type` | 分裂类型 | 判读裂口走向（掌状自基部放射 / 羽状沿主脉两侧） | — | A / B |
| `lobe_count` | 裂片数 | 数裂片 | — | A |
| `lobe_depth` | 裂深 | 裂口谷底到叶缘的距离 ÷ 局部半宽 | `ref_length` | A |
| `petiole_length` / `petiole_ratio` / `petiole_diameter` | 柄长 / 柄比 / 柄径 | 卡尺量柄长、柄径；柄比 = 柄长 ÷ 叶身长 | `ref_length` | A |
| `has_stipules` | 有无托叶 | 观察叶基两侧 | — | A / B |
| `leaf_arrangement` | 叶序 | 观察一段枝上叶的排列（同节数 / 相邻节旋转角） | — | A / B |
| `phyllotaxy_angle_deg` | 螺旋角 | 量相邻叶的方位角差 | 度 | A |
| `leaf_angle_deg` | 叶与茎夹角 | 量叶面与枝轴的夹角 | 度 | A |
| `internode_length` | 节间长 | 量相邻两叶着生点之间的枝段长 ÷ 叶长 | `ref_length` | A |
| `margin_type` | 叶缘类型 | 放大镜 / 显微判读边缘形态 | — | A / B |
| `margin_depth` | 齿深 | 齿尖到齿谷的垂直距离 ÷ 局部半宽 | `ref_length` | A |
| `margin_frequency` | 齿数 / 周期数 | 沿轮廓一周数齿 | 沿轮廓一周 | A |
| `margin_curl_angle_deg` | 叶缘卷曲角 | 采集台**侧视**照片量边缘与主平面的夹角 | 度 | A |
| `venation` | 脉序类型 | 透光观察 / 显微判读 | — | A / B |
| `midrib_count` / `secondary_vein_count` | 主脉数 / 单侧侧脉数 | 透光计数（分左右两侧数） | — | A |
| `secondary_vein_angle_deg` | 侧脉夹角 | 照片上量侧脉与主脉的夹角 | 度 | A |
| `secondary_vein_density` | 侧脉疏密 | 量相邻侧脉间距（倒数映射） | `ref_length` | A |
| `vein_width` | 脉宽 | 显微测微尺量主脉宽 ÷ 叶宽 | `ref_length` | A |
| `vein_opacity` / `vein_bump_strength` | 脉可见度 / 凹凸 | 照片比色 + 侧视光影判读 | — | A |
| `reticulation_density` | 网脉密度 | 量单位面积内的网眼数 | 单位面积 | A |
| `areoles_present` | 有无网眼 | 透光观察脉交点 | — | A / B |
| `vein_branch_count` | 脉分叉次数 | 数侧脉的分叉级数 | — | A |
| `epidermal_cell` | 表皮细胞类型 | 显微（撕取表皮或反射光） | — | A / B |
| `surface_quality` | 质感大类 | 反射光 / 透射光判读 | — | A / B |
| `leaf_surface` | 叶面状态 | 判读被毛 / 白粉 / 腺点 / 皱缩 / 折叠 | — | A / B |
| `leaf_texture` | 叶片质地 | 折弯 / 撕裂测试 + 手感判读（草质 / 革质 / 肉质 / 膜质 / 纸质） | — | A / B |
| `trichome_density` | 毛密度 | 显微视野内毛的根数 / 面积，归一化 | 单位面积 | A |
| `trichome_length` | 毛长 | 显微测微尺量毛长 ÷ 叶长 | `ref_length` | A |
| `trichome_type` | 毛型 | 显微观察毛的形态（长软毛 / 毡毛 / 腺毛 / 硬毛 / 星状毛 / 鳞片） | — | A / B |
| `base_color` | 基色 | 采集台照片 + 标准色卡校正（转 HSL 或线性 RGB） | — | A |
| `gradient_axis` / `gradient_strength` | 渐变方向 / 幅度 | 沿长轴取多点色样，量 HSL 变化率 | — | A |
| `abaxial_color` | 背面色 | 翻面后同法采集 | — | A |
| `autumn_color` / `tint` | 秋色 | 落叶期采集台照片 | — | A |
| `variegation` | 斑驳 | 测异色斑面积占比 + 取色 | — | A |
| `pattern_type` / `pattern_position` | 图案类型 / 位置 | 判读 + 沿长轴定位 | — | A / B |
| `roughness` | 粗糙度 | 反射光高光形态判读 + 标准球比对 | — | A / C |
| `sss_strength` / `translucency` | 散射 / 透光 | 透射光照片量背光区的亮度衰减 | — | A |

### 7.3 叶柄（`petiole`）采集清单

| 字段 | 采什么 | 怎么测 | 典型等级 |
|---|---|---|---|
| `geometry.length_width_ratio` | 柄长 / 柄径 | 卡尺 | A |
| `geometry.outline_shape` | 柄截面形 | 横切观察（圆 / 扁 / 三角 / 沟槽） | A |
| `geometry.width_envelope` | 柄的粗细变化 | 沿柄取 3–5 点量径 | A |
| `deformation.longitudinal_curve` | 柄的弯曲 | 侧视照片量弧度 | A |
| `surface.trichome_*` | 柄被毛 | 显微 | A |
| `color.base_color` | 柄色 | 采集台取色（柄常与叶异色） | A |

### 7.4 自建标准采集台（最小配置）

| 项 | 要求 |
|---|---|
| 光源 | 均匀柔和漫射光（不用单侧硬光 / 舞台光 / 轮廓光） |
| 背景 | 纯黑 `#000000`（Class-A） |
| 参照物 | 标准色卡 + 毫米比例尺（与器官同框） |
| 视角 | 正俯视，无透视倾斜 / 俯仰 / 侧转；**背面资产单独一批**，文件名后缀 `_ab` |
| 朝向 | 全部统一（叶尖朝上，`apex_up`） |
| 分辨率 | 2048×2048（N×N 网格等比放大，格子边数不变形） |
| 尺寸控制 | 等距网格，每格居中一片，大小相近、互不重叠，格间纯黑间隔 |
| 禁止 | 文字、编号、标签、水印、品牌标识；卡通化 / 奇幻配色 / 虚构植物 |

### 7.5 单叶贴图的硬约束（重要）

沿用既有 SOP 对"瓣基残留绿管"的经验，**叶片有对应的三类残留问题**：

| 残留类型 | 现象 | 处理 | 建模落点 |
|---|---|---|---|
| **叶柄残留** | 叶基拖着半截柄 | **单叶特写必须去柄**，叶基边缘是切割干净的自然收窄端 | `geometry.petiole_length` 只在**整叶视图**使用；单叶特写不生成柄几何 |
| **叶鞘 / 托叶残留** | 叶基带一圈膜质鞘或托叶 | 单叶特写去除；整叶视图保留并单独表达 | `geometry.has_stipules` |
| **病斑 / 虫食缺损** | 叶面有斑点或缺口 | **不做进模板**（`01` §3.2 黑名单）；属变体层 | `pattern` 只表达**种源稳定的**斑纹，不表达病斑 |

> **禁止**：在单叶贴图里保留半截断柄（`00` §9.3 明文）。这与瓣基残留绿管是同一类硬约束。

---

## 8. 术语映射

> **来源**：`01-organ-taxonomy.md` §8 术语映射表（148 条，全项目枚举的权威语义来源）。本节只摘叶相关条目。
> **规则**（T-01）：任何枚举值必须能在 §8 找到条目。

### 8.1 叶片轮廓（`leaf_outline` 词表，22 值）

> **注意**：`01` §8.1 的**通用**轮廓表是 19 值（含 `flabellate` / `semicircular` / `triangular` / `rhombic` / `obtriangular` / `oblong` 等）。`leaf_outline` 词表是**叶片专属的 22 值**子集（把 `linear` / `reniform` / `pinnatifid` / `palmatifid` 等叶片形态单列）。两者**并存**：`geometry.outline_shape` 用 `leaf_outline` 子集，`petal` 用通用 10 值。

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 卵形 | ovate | `geometry.outline_shape: ovate` | 最宽处中部偏基部 |
| 倒卵形 | obovate | `geometry.outline_shape: obovate` | 最宽处中部偏先端 |
| 椭圆形 | elliptic | `geometry.outline_shape: elliptic` | 最宽处居中 |
| 披针形 | lanceolate | `geometry.outline_shape: lanceolate` | 狭长，下部最宽 |
| 倒披针形 | oblanceolate | `geometry.outline_shape: oblanceolate` | 狭长，上部最宽 |
| 长圆形 | oblong | `geometry.outline_shape: oblong` | 两侧近平行 |
| 圆形 | orbicular | `geometry.outline_shape: orbicular` | 近圆 |
| 匙形 | spatulate | `geometry.outline_shape: spatulate` | 上部圆阔基部收窄 |
| 线形 | linear | `geometry.outline_shape: linear` | 极狭长，宽度近等 |
| 肾形 | reniform | `geometry.outline_shape: reniform` | 肾状凹入基部 |
| 心形 | cordate | `geometry.outline_shape: cordate` | 基部心形凹 |
| 箭形 | sagittate | `geometry.outline_shape: sagittate` | 基部箭头状 |
| 戟形 | hastate | `geometry.outline_shape: hastate` | 戟状基部 |
| 盾形 | peltate | `geometry.outline_shape: peltate` | 叶柄着生于叶面内 |
| 羽状深裂 | pinnatifid | `geometry.outline_shape: pinnatifid` | 羽状裂达近中脉 |
| 掌状深裂 | palmatifid | `geometry.outline_shape: palmatifid` | 掌状裂 |
| 掌状全裂 | palmatipartite | `geometry.outline_shape: palmatipartite` | 掌状裂至基部 |
| 羽状全裂 | pinnatipartite | `geometry.outline_shape: pinnatipartite` | 羽状裂至中脉 |
| 全裂 | dissected | `geometry.outline_shape: dissected` | 多回深裂 |
| 线披针形 | linear_lanceolate | `geometry.outline_shape: linear_lanceolate` | 狭长渐尖 |
| 三裂 | trilobed | `geometry.outline_shape: trilobed` | 叶片分三裂 |
| 渐尖披针形 | acuminate_lanceolate | `geometry.outline_shape: acuminate_lanceolate` | 披针形且先端渐尖 |

### 8.2 叶裂（`01` §8.13）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 掌状分裂 | palmately lobed | `geometry.lobe_type: palmate` | — |
| 羽状分裂 | pinnately lobed | `geometry.lobe_type: pinnate` | — |
| 掌状深裂 | palmatifid | `geometry.lobe_type: palmatifid` | — |
| 羽状深裂 | pinnatifid | `geometry.lobe_type: pinnatifid` | — |
| 全缘羽裂 | pinnatisect | `geometry.lobe_type: pinnatisect` | — |

### 8.3 叶缘（`leaf_margin` 词表，17 值）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 全缘 | entire | `margin.margin_type: entire` | 边缘平滑 |
| 锯齿 | serrate | `margin.margin_type: serrate` | 尖齿朝先端 |
| 细锯齿 | serrulate | `margin.margin_type: serrulate` | 细密尖齿 |
| 钝齿 | crenate | `margin.margin_type: crenate` | 钝圆齿 |
| 细钝齿 | crenulate | `margin.margin_type: crenulate` | 细密钝齿 |
| 齿状 | dentate | `margin.margin_type: dentate` | 齿尖朝基部 |
| 重锯齿 | doubly_serrate | `margin.margin_type: doubly_serrate` | 大齿上再生小齿 |
| 波状 | undulate | `margin.margin_type: undulate` | 边缘起伏 |
| 深波状 | sinuate | `margin.margin_type: sinuate` | 波状起伏深 |
| 浅裂 | lobed | `margin.margin_type: lobed` | 浅裂 |
| 深裂 | incised | `margin.margin_type: incised` | 深裂刻 |
| 反卷 | revolute | `margin.margin_type: revolute` | 边缘下卷 |
| 内卷 | involute | `margin.margin_type: involute` | 边缘上卷 |
| 缘毛 | ciliate | `margin.margin_type: ciliate` | 边缘具细毛 |
| 具刺 | spinose | `margin.margin_type: spinose` | 边缘生刺 |
| 皱波 | crisped | `margin.margin_type: crisped` | 边缘强皱缩 |

> 通用 `margin_type` 词表（`01` §8.4）的 18 值与 `leaf_margin` 是**两个词表**：petal 用通用表，leaf 用 `leaf_margin` 表。**重叠部分取值拼写一致**（`entire` / `serrate` / `serrulate` / `crenate` / `crenulate` / `dentate` / `undulate` / `sinuolate`↔`sinuate` 除外 / `involute` / `revolute` / `lobed` / `crisped`）。

### 8.4 叶脉（`leaf_venation` 词表，9 值 + `01` §8.5 补充）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 羽状脉 | pinnate | `venation.venation: pinnate` | 一条主脉两侧生侧脉 |
| 掌状脉 | palmate | `venation.venation: palmate` | 数条主脉自基部放射 |
| 平行脉 | parallel | `venation.venation: parallel` | 叶脉近平行 |
| 弧形脉 | arcuate | `venation.venation: arcuate` | 侧脉弧形向前 |
| 脉端聚集（网状脉） | brochidodromous | `venation.venation: brochidodromous` | 侧脉末端网状相接 |
| 直出脉 | craspedodromous | `venation.venation: craspedodromous` | 侧脉直达叶缘 |
| 弧曲脉 | campylodromous | `venation.venation: campylodromous` | 侧脉弯曲成弧 |
| 二叉脉 | dichotomous | `venation.venation: dichotomous` | 脉序二叉分枝 |
| 隐脉 | invisible | `venation.venation: invisible` | 叶脉不明显 |
| 网状脉 | reticulate | `venation.venation: reticulate` | **叶片新增**（`01` §8.5）→ **已入 schema v1.0**（A-7） |
| 三出脉 | triplinerved | `venation.venation: triplinerved` | **叶片新增** → **已入 schema v1.0**（A-7） |
| 羽状半裂脉 | pinnatifid | `venation.venation: pinnatifid` | **叶片新增** → **已入 schema v1.0**（A-7） |
| 掌状半裂脉 | palmatifid | `venation.venation: palmatifid` | **叶片新增** → **已入 schema v1.0**（A-7） |
| 中脉 | midrib | `venation.midrib_count` | 数量 |
| 侧脉 | lateral vein | `venation.secondary_vein_count` | 数量（**单侧**条数） |
| 网眼 | areoles | `venation.areoles_present` | 蜂窝状小室（穿孔） |

### 8.5 叶面与质地（`leaf_surface` / `leaf_texture`）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 无毛 | glabrous | `surface.leaf_surface: glabrous` | 叶面无毛 |
| 被毛 | pubescent | `surface.leaf_surface: pubescent` | 被柔毛 |
| 被长柔毛 | villous | `surface.leaf_surface: villous` | 被长密柔毛 |
| 被刚毛 | hispid | `surface.leaf_surface: hispid` | 被硬毛 |
| 被白粉 | glaucous | `surface.leaf_surface: glaucous` | 表面覆白粉 |
| 有腺点 | punctate | `surface.leaf_surface: punctate` | 散布透明腺点 |
| 皱缩 | rugose | `surface.leaf_surface: rugose` | 叶面皱缩 |
| 折叠状 | plicate | `surface.leaf_surface: plicate` | 叶面呈褶 |
| 草质 | herbaceous | `surface.leaf_texture: herbaceous` | 薄而软 |
| 革质 | coriaceous | `surface.leaf_texture: coriaceous` | 硬而有韧性 |
| 肉质 | succulent | `surface.leaf_texture: succulent` | 厚而多汁 |
| 膜质 | membranous | `surface.leaf_texture: membranous` | 薄而干 |
| 纸质 | papery | `surface.leaf_texture: papery` | 干而脆 |

### 8.6 毛被（`01` §8.6 / `trichome_type` 词表）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 无毛 | glabrous | `surface.trichome_density: 0` | — |
| 被毛 | pubescent | `surface.trichome_density > 0` | — |
| 柔毛 | villous | `surface.trichome_type: villous` | 长软毛 |
| 绒毛 | tomentose | `surface.trichome_type: tomentose` | 密毡毛 |
| 腺毛 | glandular_hairy | `surface.trichome_type: glandular_hairy` | — |
| 糙毛 | hispid | `surface.trichome_type: hispid` | 硬毛 |
| 星状毛 | stellate | `surface.trichome_type: stellate` | — |
| 鳞片 | lepidote | `surface.trichome_type: lepidote` | — |

### 8.7 复叶与托叶（`01` §8.13）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 复叶 | compound | `geometry.lamina_type: compound` | 多枚小叶组成 |
| 羽状复叶 | pinnate_compound | `geometry.compound_type: pinnate_compound` | — |
| 掌状复叶 | palmate_compound | `geometry.compound_type: palmate_compound` | — |
| 三出复叶 | trifoliate | `geometry.compound_type: trifoliate` | — |
| 单叶 | simple | `geometry.lamina_type: simple` | — |
| 无托叶 | exstipulate | `geometry.has_stipules: false` | — |
| 托叶 | stipule | `geometry.has_stipules: true` | — |
| 叶轴 | rachis | `geometry.has_rachis` | 复叶 → **已入 schema v1.0**（A-12） |
| 叶柄长度比 | petiole ratio | `geometry.petiole_ratio` | 相对叶长 |

> **`compound_type` 与 `leaf_lamina` 是两个词表**：`leaf_lamina`（5 值 `simple` / `compound` / `pinnately_compound` / `palmately_compound` / `trifoliate`）是 schema 用的 `lamina_type` 字段的候选域；`compound_type`（4 值 `simple` / `pinnate_compound` / `palmate_compound` / `trifoliate`）是 `01` §8.13 的术语来源。**两者拼写不一致**（`pinnately_compound` vs `pinnate_compound`）→ **TODO：待 architect 统一**（§9.4 B-x）。

### 8.8 叶序（`01` §8.11 / `leaf_arrangement` 词表）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 互生 | alternate | `geometry.leaf_arrangement: alternate` | — |
| 对生 | opposite | `geometry.leaf_arrangement: opposite` | — |
| 交互对生 | decussate | `geometry.leaf_arrangement: decussate` | — |
| 轮生 | whorled | `geometry.leaf_arrangement: whorled` | — |
| 基生 | basal | `geometry.leaf_arrangement: basal` | — |
| 二列互生 | distichous | `geometry.leaf_arrangement: distichous` | — |
| 莲座状 | rosulate | `geometry.leaf_arrangement: rosulate` | — |
| 螺旋 | spiral | `phyllotaxis: spiral` | 137.5°（整株级） |

### 8.9 本文档引入的术语（不在 `01` §8，需 architect 补入）

| 本文档用到的术语 | 拟用 code | 状态 |
|---|---|---|
| 裂片数 | `lobe_count` | **已入 schema v1.0**（字段） |
| 裂深 | `lobe_depth` | **已入 schema v1.0**（字段） |
| 裂片排列 | `lobe_pattern` | **已入 schema v1.0（枚举）** |
| 复叶类型（羽状 / 掌状 / 三出） | `compound_type`（已有 4 值词表） | **已入 schema v1.0（枚举）**（字段）+ 词表拼写统一 |
| 叶轴（复叶） | `has_rachis` | **已入 schema v1.0** |
| 托叶形态（大小 / 形状 / 位置） | — | **已入 schema v1.0** |
| 叶片厚度 | `thickness` | **已入 schema v1.0**（叶无 `deformation`，需独立字段） |
| 叶脉下凹语义 | — | **已入 schema v1.0**（`vein_bump_strength` 缺负值语义） |
| 斑驳类型 | `variegation.type` | **已入词表**（现为自由字符串） |

---

## 9. 与既有内容的对接

### 9.1 与既有 petal 体系的对接

| 既有资产 | 本体系位置 | 迁移动作 |
|---|---|---|
| `petal-procedural-parameter-system.md` v0.4 §3–§10 | `docs/10-flower-parts.md` §3.1.1–§3.1.8 | 瓣片类零改动；叶复用其中 7 个模块 |
| `petal-texture-production-standard.md` v1.2 §1 硬规格 | `00` §9.1 | 完全继承 |
| 同上 §1.1 单片 / 整株区分 | `00` §9.2 | 单叶特写 = Class-A（纯黑底） |
| 同上 §2.3 黑名单 | `01` §10.3 | 转化为结构性建模限制；叶的对应黑名单是"病斑 / 虫食缺损" |
| **瓣基残留绿管的经验** | §7.5 | 迁移为**叶柄残留 / 叶鞘残留 / 病斑缺损**三条硬约束 |

### 9.2 与 TF3（JSON Schema）的对接

| 本文档内容 | schema 落点 | 状态 |
|---|---|---|
| §3.1.1–§3.8 的七模块 | `schemas/leaf.schema.json` | **已落**（几何 37 / 边缘 6 / 脉纹 15 / 表面 12 / 色彩 17 / 图案 12 / 材质 12 / attachment 8 / assembly 12 / absolute 5） |
| §3.9 异形叶与叶变态 | 无独立 schema | **设计决策**：映射到既有器官 code，不新增模块（§9.4 无 TODO） |
| §3.1.3 叶裂 4 字段 | — | **已入 schema v1.0**（A-4 / A-5） |
| §3.1.4 托叶形态 | — | **已入 schema v1.0**（A-6） |
| §3.4 叶片厚度 | — | **已入 schema v1.0**（A-10） |
| §3.5 `variegation.type` | `leaf.schema.json` | 字段存在，**值域待入词表**（B-x） |
| `surface.leaf_surface` / `leaf_texture` / `geometry.lamina_type` | `leaf.schema.json` | 字段存在但为自由字符串 → **已入词表** |
| `attachment.attachment_type` | `leaf.schema.json` | 自由字符串 → **已入 schema v1.0**（A-11，收窄为 14 值枚举） |
| 三个叶片专有词表 `leaf_surface` / `leaf_texture` / `leaf_arrangement` / `leaf_lamina` | `schemas/enums/` | 状态 `pending_01` → **已入词表**（architect 确认后转 `confirmed`） |

### 9.3 与 TF4（数据库 / 模板）的对接

| 对象 | 落点 | 键 |
|---|---|---|
| 叶参数档案 | `templates/leaf.template.json` | `organ_code` |
| 叶身 / 叶柄 / 整叶三级视图 | 同一模板的 `organ_code` 字段取 `lamina` / `petiole` / `leaf` | — |
| 分类专有字段 | `geometry` 表的 JSONB 列 | `field` 路径 |
| 装配档案 | 装配表：接口参数 + `parent.instance_id` | — |
| 枚举词表 | 查找表 + CHECK 约束 | `leaf_outline` / `leaf_margin` / `leaf_venation` / `leaf_surface` / `leaf_texture` / `leaf_arrangement` / `leaf_lamina` / `lobe_type` / `compound_type` / `trichome_type` |
| 置信度 / 证据 | 独立列 / 独立表 | `confidence` / `field` 路径 |

### 9.4 本文档的 TODO 清单（待入 schema / 待入词表）

> **这是给 TF3 / architect 的对齐清单。** 全部条目当前在 `schemas/` 中**不存在**，不得当作既有字段使用。

#### A. 待入 schema（字段）

| # | 字段路径 | 所属 | 优先级 | 依据 |
|---|---|---|---|---|
| A-1 | `geometry.outline_shape` 的 `leaf_outline` 全 22 值 | `leaf` | 低 | `leaf_outline.json` 词表有 22 值，leaf schema 的 `geometry.outline_shape` 只取 20 值；差集需确认（`00` §9.1 规则 4「只可增不可减」） |
| A-2 | `geometry.base` 的 `peltate` 值 | `leaf` | 中 | `01` §8.3「盾形 `peltate` — 全叶着生」；盾状叶的叶柄着生位置是辨识特征 |
| A-3 | `geometry.outline_noise`（`amplitude` / `frequency` / `seed`） | `leaf` | 中 | `petal` 有同构字段；叶缘自然不规则同样需要；且 `00` §4.4 的全局默认表含 `outline_noise.*` |
| A-4 | `geometry.lobe_count` / `geometry.lobe_depth` | `leaf` | **高** | `01` §8.13 把叶裂单列；`lobe_type` 已有字段但**无数量与深度**，导致叶裂只有类型没有度量 |
| A-5 | `geometry.lobe_pattern`（裂片排列） | `leaf` | 中 | `01` §8.13 有 `pinnatisect` 等术语，裂片排列是裂的完整描述 |
| A-6 | 托叶形态字段（大小 / 形状 / 位置，如 `stipule_length` / `stipule_shape`） | `leaf` | 中 | `01` §8.13 有「托叶 `stipule`」；当前只有布尔 `has_stipules` |
| A-7 | `venation.venation` 追加 `reticulate` / `triplinerved` / `pinnatifid` / `palmatifid` | `leaf` | 中 | `01` §8.5 明确标注这 4 值为「叶片新增」 |
| A-8 | `venation.vein_bump_strength` 的负值语义（叶脉下凹） | `leaf` | 中 | 叶脉常**下凹**，与花瓣脉纹方向相反；当前字段 `0`–`1` 无法表达下凹 |
| A-9 | `surface.surface_quality` 追加 `coriaceous` / `membranous` / `rough` / `viscid` / `farinose` | `leaf` | 中 | `01` §8.6 已把 `coriaceous` 革质 / `membranous` 膜质标注为「新增（叶）」，但 leaf schema 只取 7 值 |
| A-10 | `geometry.thickness`（叶片厚度） | `leaf` | **高** | 叶**无 `deformation` 模块**，当前**没有任何厚度字段**；革质叶与膜质叶在 3D 上无法区分。`00` §4.4 的全局默认表含 `thickness: 0.015` |
| A-11 | `attachment.attachment_type` 收窄为 `attachment_type` 14 值枚举 | `leaf` | 中 | leaf schema 中是自由字符串；`01` §5.5 定义了 14 值枚举 |
| A-12 | `geometry.has_rachis` / `geometry.compound_type` | `leaf` | 中 | `01` §8.13「叶轴 `rachis` — 复叶」 |
| A-13 | `geometry.leaflet_*`（小叶排列 / 小叶间距 / 顶小叶是否退化） | `leaf` | 低 | `01` §8.13 有 `compound_type` 三值；复叶的小叶排布需参数 |

#### B. 待入词表（枚举值）

| # | 词表 | 拟新增 / 变更 | 依据 |
|---|---|---|---|
| B-1 | `leaf_surface` | 状态 `pending_01` → `confirmed` | `schemas/enums/leaf_surface.json`；术语已在 `01` §8.6 有对应（`glabrous` / `pubescent` / `villous` / `hispid` / `glaucous` / `punctate` / `rugose` / `plicate`） |
| B-2 | `leaf_texture` | 状态 `pending_01` → `confirmed` | `schemas/enums/leaf_texture.json`；术语对应 `01` §8.6 的 `coriaceous` / `membranous` |
| B-3 | `leaf_arrangement` | 状态 `pending_01` → `confirmed` | `schemas/enums/leaf_arrangement.json`；术语对应 `01` §8.11 / §8.13 |
| B-4 | `leaf_lamina` | 状态 `pending_01` → `confirmed` | `schemas/enums/leaf_lamina.json` |
| B-5 | `leaf_outline` / `leaf_margin` / `leaf_venation` | 状态 `pending_01` → `confirmed` | `schemas/enums/leaf_outline.json` 等三个文件均标 `pending_01` |
| B-6 | `compound_type` 与 `leaf_lamina` 的**拼写统一** | `pinnately_compound` ↔ `pinnate_compound`；`palmately_compound` ↔ `palmate_compound` | 两词表描述同一概念却拼写不同；按 `00` §12.3「禁止同义 code」必须统一 |
| B-7 | `lobe_pattern`（裂片排列） | 新词表：`opposite` / `alternate` / `decurrent` | 本文档 §3.1.3 |
| B-8 | `variegation.type` | 从自由字符串转词表（如 `margin` / `vein_band` / `blotch` / `central` / `speckle`） | `schemas/README.md` §4 已标注该问题 |
| B-9 | 三套叶序词表的**映射表** | `phyllotaxis`（5 值）/ `leaf_arrangement`（7 值）/ `attachment_type`（含 5 值叶序）三者对应关系 | 本文档 §3.1.5 备注 |
| B-10 | `leaf_outline` 与 `outline_shape` 的**子集声明** | 在 schema 中标注 `x-vocabulary-source` 与差集说明 | `00` §9.1 落地方式 |

### 9.5 稳定引用编号（供 TF3 / TF4 交叉引用）

| 编号 | 含义 |
|---|---|
| **§3.1.1** | 叶轮廓核心参数 |
| **§3.1.2** | 对称 / 朝向 / 精细轮廓参数 |
| **§3.1.3** | 叶裂参数（专有） |
| **§3.1.4** | 叶柄 / 托叶参数（专有） |
| **§3.1.5** | 叶序与着生角度参数（专有） |
| **§3.2** | 叶缘参数 |
| **§3.3** | 叶脉参数 |
| **§3.4** | 叶面与毛被参数 |
| **§3.5** | 色彩参数 |
| **§3.6** | 斑纹参数 |
| **§3.7** | 材质参数 |
| **§3.8** | attachment / assembly / absolute |
| **§3.9** | 异形叶与叶变态 |
| **§4.1** | 生成流程（叶的七阶段） |
| **§4.3** | 散布分布算法 |
| **§5.2** | 逐字段降级表 |
| **§5.3** | 叶的形变表达对照（瓣片类 → 叶） |
| **§6.3** | schema default 清单 |
| **§6.5** | 叶的辨识优先级 |
| **§7.2** | 叶的逐字段采集清单 |
| **§7.5** | 单叶贴图硬约束（三类残留） |
| **表 20-1** | 器官 code 与建模级别 |
| **表 20-2** | 模块适用性 |
| **表 20-3** | 坐标系与原点 |
| **表 20-4** | 朝向与正背面 |
| **表 20-5** | 叶的模块构成 |
| **表 20-6** | 六个叶专属维度落点 |
| **表 20-7** | 三套叶序词表的关系 |
| **表 20-8** | 叶缘 vs 叶裂的边界 |
| **表 20-9** | 叶面形态的四个表达位 |
| **表 20-10** | 异形叶与叶变态 |
| **表 20-11** | 输出通道 |
| **表 20-12** | 散布分布算法 |
| **表 20-13** | 逐字段降级表 |
| **表 20-14** | schema default 清单 |
| **表 20-15** | 采集方法与等级 |
| **表 20-16** | 叶的逐字段采集清单 |
| **表 20-17** | 叶柄采集清单 |
| **表 20-18** | 采集台配置 |
| **表 20-19** | 单叶贴图三类残留 |
| **表 20-20** | 术语映射 |
| **表 20-21** | 与既有 petal 体系的对接 |
| **表 20-22** | 与 TF3 的对接 |
| **表 20-23** | 与 TF4 的对接 |
| **表 20-24** | TODO 清单 · 待入 schema |
| **表 20-25** | TODO 清单 · 待入词表 |

---

## 附录 · 参数数量统计（本器官）

| 分组 | 字段数 |
|---|---|
| `geometry`（轮廓 7 + 对称朝向 10 + 叶裂 4 + 叶柄托叶 4 + 叶序 4） | 37（全部已入 schema） |
| `margin`（叶缘） | 6 |
| `venation`（叶脉） | 15 |
| `surface`（叶面与毛被） | 12 |
| `color`（色彩） | 17 |
| `pattern`（斑纹） | 12 |
| `material`（材质） | 12 |
| `attachment` | 8 |
| `assembly` | 12 |
| `absolute` | 5 |
| `meta` / `species` / `evidence` | 12 / 12 / — |
| **本器官合计** | **146**（已落 schema 137 + TODO 9） |

> 统计口径：按 `schemas/leaf.schema.json` 的字段路径计。`meta` 与 `species` 与瓣片类共用。

### 3.10 **盾形叶（荷叶 / peltate leaf）生成流程**（2026-11-07）

> 振东：「荷叶的叶柄是在中心……叶柄是需要垂直于荷叶的。
> 包括这种叶脉生成流程、包括卷曲流程，其实都可以复用花瓣的。」

**植物学要点**（`base=peltate` + `outline_shape=orbicular`）：
1. **叶柄着生于叶片下表面中心**（盾形/盾状着生），不是叶基；
2. **叶柄垂直于叶面**（荷叶是"伞"：柄竖直、叶片水平），不是沿叶面伸入；
3. 叶片是**正圆盘**（辐射对称，无叶基/叶尖之分）；
4. 叶脉**从叶心向叶缘放射**（actinodromous / radiate），不是一条中脉 + 侧脉；
5. 叶面常呈**浅漏斗/伞面**（叶缘上翘），叶缘可**内卷**（荷叶边）。

**实现（复用已有能力，不另造一套）**：

| 环节 | 做法 | 代码 |
|---|---|---|
| 轮廓 | 盾形 + orbicular ⇒ **正圆盘**：`Y=(2t−1)·R`，`X=u·√(R²−Y²)`（替换"平移后的卵形叶"，否则下方会切出楔形缺口） | `engine/leaf/lamina.py::_outline` |
| 生长场 | 仍复用**花瓣内核** `build_petal_mesh`（Sources → 中面/厚度/拓扑） | `_outline` → `_make_sources` |
| 径向展平 | 生长场沿"长轴"下垂；圆盘不需要 ⇒ 按半径分箱去掉径向趋势（保留局部起伏） | `_outline`（peltate 分支） |
| 叶脉 | `venation=actinodromous/radiate/palinactinodromous/acrodromous` ⇒ 从叶心放射 `2×secondary_vein_count`（≥6）条主脉 + `midrib_count+1` 圈同心弧脉 | `_veins` 的 `radiate` 模型 |
| 径向拱垂（伞面） | `assembly.curvature_deg` 在盾形叶上**改作用到径向**（正=叶缘上翘），不再沿 Y 拱垂 | `_cup_radial` |
| 环形卷边 | `margin.curl_angle_deg` 在盾形叶上**按角度**卷边（负=内卷，`docs/00` §3.4） | `_margin`（peltate 分支，新增 `dy_curl`） |
| 叶柄方向 | 装配层把**叶面法线 +Z 转到叶柄轴 +Y**，叶心接在叶柄顶端 ⇒ 柄垂直叶面 | `tools/web_preview_server.py::generate_leaf` / `generate_plant` |

**实测（`presets/nelumbo.json`，叶 ref 400mm / 柄 800mm）**：
- 圆盘直径 **367.8mm**，12 方向边界半径 **184mm 全部相等（圆度极差 0.0mm）**
- 叶心到局部原点 **0.00mm**（叶柄着生点 = 叶心）
- 叶柄轴 · 叶面法线 = **1.000**（叶片⊥叶柄）
- 伞面：叶缘比叶心高 **+14.6mm**（curvature 25°）；单叶 bbox X/Z 各 **735.6mm**（水平圆盘）
- 叶脉：`secondary_vein_count=8` ⇒ **16 条放射主脉** + 5 圈弧脉
- 门禁：`leaf_check` **22 通过 / 1 失败**（仅 G15 存量；原本红的 **G18「peltate 偏离 orbicular」因圆盘化转绿**）


**补充（2026-11-07 第二轮，振东提出三点）**：

1. **拓扑要按造型选**：矩形 UV 网格压进圆里 ⇒ v=0/1 两行被挤成一个点（扇面 + 接缝），
   顶点沿弦长分布（叶心极稀、两端极密）。盾形叶改为**极坐标拓扑**：
   `t`=半径参数（0 叶心 → 1 叶缘）× `u`=环向参数（−π…π，接缝末列与首列焊同一点）。
   密度**按目标边长自适应**（结构常数 `_POLAR_EDGE_DIV=32`）：扇区 ≈ 2πR/ℓ、环数 ≈ R/ℓ，
   ℓ=R/32 ⇒ 184mm 半径的荷叶 = **193 扇区 × 33 环 = 6369 顶点 / 12288 面**（原 12288 顶点/24129 面，
   顶点 −48%，且叶缘为整圈正圆）。整株 LOD（显式 `nu/nv`）优先，不被自适应覆盖。
2. **叶缘卷边/放射脉必须按环向算**：极坐标下 `_boundary_poly` 取**最外环**（不是矩形网格 4 条边，
   否则把"接缝列 + 叶心点"当边界 ⇒ 环向卷边错、叶片下方折出三角翻边，实测叶缘 z 极差 0.06mm 才正常）。
3. **荷叶不与花共茎**：荷叶叶柄是**独立器官**（每叶一根长叶柄，从根状茎长出）。
   preset 侧：`stem.axis_length` 0.02（根状茎 16mm）、`leaf.petiole_length` 1.9（760mm）、
   `flower_mode="none"`（荷花花梗另计，**已知缺口**）。装配侧：`leaf_arrangement ∈ {basal, rosulate}`
   **豁免 A-08 夹取**（叶柄不在节间里；否则 760mm 柄被节间 133mm 夹到 0.28 倍，实测株高 215mm→720mm）。


**荷叶边（环向皱波 margin）—— 为什么之前调不出来**：

1. **叶缘带方向错了**：`_margin` 的波浪沿长轴 `t` 算、位移按横向 `u` 的 |u|>0.6 取带。
   极坐标拓扑下 `u` 是**角度**，只有接缝附近落进带里 ⇒ 实测叶缘半径极差 **1.2mm**，
   滑杆怎么拉都没有波浪。
2. **`entire` 也在被正弦扰动**：极坐标分支的 else 缺省把 `family="none"` 也按正弦算 ⇒
   不写叶缘类型也有 13.5mm 振幅（假波浪）。
3. **等幅等距 = 齿轮**：第一版 21 个等幅波，视觉上像 cog（锯齿裙边），不是荷叶。

**实现（盾形叶专用环向皱波）**：`_margin` 的 peltate/polar 分支按 **θ** 施加
- 环向周期数 = `margin_frequency`（`undulate` 族系数 0.35 ⇒ 44 对应 **18 波**）
- 进/出振幅 = `margin_depth × R × 0.45`；上/下起伏 = `margin_depth × R × 1.0`
- 有机感：相位扭曲（`irr×0.06`）+ 逐波振幅调制（`irr×(0.6·sin1.7 + 0.4·sin4.3)`）
  ⇒ 波浪不再等幅等距；`margin_irregularity` 直接可调

**实测（`presets/nelumbo.json`，叶 ref 400mm）**：

| 参数 | 叶缘进/出振幅 | 环向波数 | 叶缘 z 起伏 |
|---|---|---|---|
| `depth=0.02/0.04/0.08/0.12` | **5.0 / 8.4 / 13.5 / 20.3 mm** | 18 | 14 / 23 / 36 / 53 mm |
| `depth=0.04, freq=8/14/22/30/44` | 8.4 mm | **3 / 5 / 8 / 11 / 15** | 23 mm |

当前 preset：`margin_type=undulate`、`depth=0.04`、`freq=44`、`irregularity=0.40`、
`curvature=15°`（伞面放平）、`margin_curl=−22°` ⇒ **直径 396mm · 18 波 · 叶缘进/出 4.3mm(2.2%R) · 上/下 23mm**。


### 3.11 网格密度分布：中脉带过度加密（2026-11-07 实测）

振东：「除了盾状的叶子，我看到网格分布的密度集中在叶子的中间，这合理吗？」

**实测（默认 ovate 叶，96×128 网格）**：

| 区域 | 列占比 | 列间距 | 承担几何变化（\|∂z/∂u\| 占比） |
|---|---|---|---|
| **中脉带 \|u\|<0.16** | **35 %**（35/96） | **0.0091**（中部的 **29 %**） | **21.8 %** |
| 中部 \|u\|∈(0.3,0.7) | 25 % | 0.0320 | **32.6 %** |
| 边缘 \|u\|>0.85 | 17 % | 0.0200 | 16.9 % |

纵向：叶基/叶尖前 12 行间距 **0.0018** vs 中部 **0.0124**（7× 密）——**这部分合理**（端部轮廓曲率大）。

**结论**：中脉带的 3.5× 加密是**花瓣内核** `engine/morph/build.py::_warp_u` 直接继承来的
（花瓣中线纵沟窄而深，必须加密；叶片中脉沟浅得多）⇒ **对叶片偏多**，但不影响正确性，只是浪费面。
两条处理路径：
1. **按实际几何变化重分布列**（自适应 u-warp）：会改变所有叶片的默认几何 ⇒ 需重录 `snap_geo` 基线，属结构改动；
2. **误差预算减面**（已实现，见 `docs/147`）：把"密但平"的中脉带点直接减掉，
   0.5% 包围盒对角线预算 ⇒ 荷叶单叶 12,504 → **1,733 面**，形状保持（平均曲面偏差 0.31mm）。

**网格线渲染模式**（web 端，快捷键 `W` / 渲染设置「网格线（拓扑检查）」）：
叠加 `WireframeGeometry` 线框，用来直接看三角面走向、密度分布、极区是否退化、边缘是否锯齿 ——
本次三个缺陷（扇面接缝、密度不均、卷边翻边）都是先靠线框看出来的。

**preset 范式**（`presets/nelumbo.json`）：`leaf.base=peltate`、`outline_shape=orbicular`、
`venation=actinodromous`、`curvature_deg=25`、`margin_curl_angle_deg=-35`（内卷）、`leaf_arrangement=basal`。


---

**—— 文档结束 ——**

*本文档为 TF2 交付物。字段名与枚举值以 `schemas/leaf.schema.json` 实际内容为准；本文标「已入 schema v1.0 / 已入词表」的条目已在 `schemas/` 中落地实现，可直接引用；后续变更走 `docs/00-meta-conventions.md` §15 流程。*


### 3.12 基生 / 二列叶的装配口径（2026-11-07）

* `leaf_arrangement ∈ {basal, rosulate, distichous, decussate}` ⇒ **叶只长在最基部一个着生站**，
  `assembly.count` 是**总叶数**（不是"每节叶数"）；不要让花葶中段/顶端也长叶。
* `distichous`（二列，君子兰/鸢尾/竹）：方位角固定 **0°/180° 交替**；写成 `360/count` 会变成辐射状。
* 短缩茎（根状茎）的物种：`host_stations` 在极短轴上会返回 0 站 ⇒ 装配层必须**在基部合成站**
  （否则整株一片叶都没有，实测 `axis_length=0.05` 时叶 0 → 修复后 12）。
* A-08 跨器官夹取的豁免包含 `basal / rosulate / distichous / decussate`（否则叶会被节间夹到近 0）。


### 3.13 叶尖卷曲（复用花瓣「卷尺式」能力，2026-11-07）

> 振东：「把花瓣相关的弯曲能力给到叶子」

花瓣的卷曲（`flower.curl_*`：卷尺式平面螺旋、圈数精确、不穿插）现在也给了叶片：

| 参数（`leaf.assembly`） | 默认 | 口径 |
|---|---|---|
| `curl_radius_ratio` | 0（关） | 卷曲半径 / 叶长，0–0.9；**只是下限**，会被叶长容量收紧 |
| `curl_turns` | 0 | 圈数 −2.5…2.5；**符号=卷向**（正=向正面 +Z 卷，负=向背面 −Z 翻） |
| `curl_start_ratio` | 0.35 | 起卷位置（叶长占比），之前保持平直 |
| `curl_gap_ratio` | 0.3 | 圈间净间隙 × 叶厚（紧卷时防自穿） |

算法系数（数据层）：`leaf.coef.curl_entry_ratio=0.35`（起卷 smoothstep 过渡）、
`leaf.coef.curl_capacity=1.0`（可用弧长占比）。

实现：`engine/leaf/lamina.py::_curl_tip()` —— 与 `_arch_lamina` 同一套「中心线数值积分 + 逐顶点局部标架」，
把「拱垂角沿全长增长」换成「从 start 起以固定曲率卷到 n 圈」，法线绕 X 轴同角旋转。
与整体拱垂**叠加**（先拱垂、后卷尖）；盾形叶（peltate）不适用（圆盘走 `margin_curl` 环向卷边）。

实测（君子兰叶 ref 450mm，`?curl_turns=`）：
| 设置 | 叶尖 Y | Z 幅度 | 说明 |
|---|---|---|---|
| 关 | 113 | 90 | 默认不变（snap_geo ALL_SAME） |
| +1.5 圈 / R=0.2L | 128 | **153** | 向正面卷 |
| −1.0 圈 / R=0.25L | **80** | 53 | 向背面翻（叶尖缩短） |

web：叶 tab · 「装配」组新增 4 个滑杆（手册 275→**279** 控件）。
门禁：leaf_check **23/0** · stem_check **30/0** · param_driven **19** · snap_geo **ALL_SAME** · mesh_budget 通过。

## 10. 侧枝叶站密度：按枝长自适应（2026-11-08 新增）

**问题**（山茶实测）：旧实现侧枝叶站固定为枝梢 `0.72/0.92` 两点
⇒ 每根侧枝 **72% 长度无叶**，177 根枝 : 830 叶（≈4.7 叶/枝），视觉"枝多叶少"。

**规则**：侧枝叶站数由**枝长 ÷ 叶间距**决定，全程均匀铺开。

| 数据层键（`schemas/_param_defaults.json`） | 默认 | 含义 |
|---|---|---|
| `stem.coef.branch_leaf_min_stations` | 2 | 每枝最少站数 |
| `stem.coef.branch_leaf_max_stations` | 24 | 每枝最多站数（防爆网格） |
| `stem.coef.branch_leaf_start_frac` | 0.15 | 第一站的位置（归一化枝长） |
| `stem.coef.branch_leaf_end_frac` | 0.95 | 最后一站的位置 |
| `stem.coef.branch_leaf_spacing_gain` | 1.0 | 叶间距 = 主干节间物理长度 × 本系数 |

**数据端配套（必须成对）**：
- `leaf.count` = **每节叶片数**：互生 = **1**、对生 = 2、轮生 = 轮生数。
  旧 preset 用 `count=2` 补偿"站点太少"是错误做法（叶堆在两点）。
- 叶密度验收口径：`叶密度(片/m) = 1000 ÷ 叶间距(mm) × leaf.count`。
  例：山茶节间 40mm、互生 ⇒ 25 片/m；实测站点自适应后 **25.2 片/m**（对齐）。

**实现**：`engine/stem/hosts.py::host_stations()`（侧枝段）；系数全数据层，代码无魔法数字。
