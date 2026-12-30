# 器官参数模板 · 花部器官（Flower Parts）v1.0

> **文档编号**：`plant-param-system/docs/10-flower-parts.md`
> **定位**：TF2 交付物之一。把 TF1 已冻结的「瓣片类统一 + 分类保留」双层方案（`01-organ-taxonomy.md` §4）落成**人类可读的参数表**，并补齐花部其余器官（雄蕊 / 雌蕊 / 花托 / 花梗 / 花蕾 / 花冠筒 / 整朵 / 花序）的参数表。
> **契约源**：`docs/00-meta-conventions.md` v1.0（坐标 / 类型 / 缺测 / 置信度 / 证据 / 装配）+ `docs/01-organ-taxonomy.md` v1.0（器官 code / 模块适用性 / 术语映射表）。
> **落地对象**：`schemas/petal.schema.json` 的 `$defs/lamina_*`（瓣片类共享定义）、`schemas/{sepal,bract,ligule,floret,tepal}.schema.json`（`$ref` 复用）、`schemas/inflorescence.schema.json`。
> **状态**：v1.0 · 模板态（**不含任何真实物种参数值**）。
> **本文件只写 6 个文件中的一个**，不修改 `schemas/` `templates/` `db/` `docs/00-*` `docs/01-*` `README`。

---

## 目录

- §0 定位 · 覆盖范围 · 不覆盖什么 · 与既有 petal 体系的关系
- §1 器官定义与建模级别
- §2 模块划分（A–H 范式在本器官的落地）
- §3 参数表（核心）
  - §3.1 瓣片类统一参数层（模块 A–H，8 节）
  - §3.2 瓣片类分类专有字段（`attachment`）
  - §3.3 雄蕊群（`stamen` / `filament` / `anther`）
  - §3.4 雌蕊群（`carpel` / `ovary` / `style` / `stigma`）
  - §3.5 花托 / 花梗 / 花冠筒 / 花蕾
  - §3.6 整朵花（`flower`，装配体）
  - §3.7 花序（`inflorescence`，装配体）
- §4 程序化生成流程
- §5 2D 贴图 ↔ 3D 网格的降级关系
- §6 缺省值与回退链
- §7 数据采集清单
- §8 术语映射（taxonomy §8 摘录）
- §9 与既有内容的对接

---

## 0. 定位 · 覆盖范围 · 不覆盖什么 · 与既有 petal 体系的关系

### 0.1 定位

本文档回答一个问题：**「一朵花」在程序化生成里，被拆成哪些可独立建档的零件，每个零件的参数表长什么样。**

结论（承 `01-organ-taxonomy.md` §4.2）：花部被拆成 **两层**：

| 层 | 组成 | 参数结构 |
|---|---|---|
| **瓣片类（lamina class）** | `petal` `sepal` `bract` `ligule` `floret` `tepal` | **完全共用**同一套 8 模块 A–H，与既有 petal v0.4 逐字段零改动 |
| **非瓣片器官** | `stamen` `filament` `anther` `carpel` `ovary` `style` `stigma` `receptacle` `pedicel` `corolla_tube` `bud` `flower` `inflorescence` | 各自独立参数表（§3.3–§3.7） |

### 0.2 覆盖范围

| 覆盖 | 不覆盖（黑名单，来自 `01-organ-taxonomy.md` §3.2） |
|---|---|
| 单片瓣片类器官的完整参数表（A–H 八模块 + `attachment`） | 花冠裂片与花冠筒之间的**连续形变插值**（`corolla_tube` 是独立器官） |
| 雄蕊的三个层次（花丝 / 花药 / 整体）的参数表 | 花丝的**微观细胞纹理**；**花粉粒形态**（`01` §3.2 黑名单） |
| 雌蕊的四个层次（心皮 / 子房 / 花柱 / 柱头）的参数表 | 柱头表面的**乳突显微形态**；花粉附着后的状态 |
| 花托 / 花梗 / 花冠筒 / 花蕾的参数表 | 花托的横切组织学；花梗的次生增粗年轮 |
| 整朵花 / 花序的**装配参数表**（不做独立贴图） | 花序整体 2D 贴图；开放时序动画；重瓣的**逐瓣计数**（属花级装配） |

### 0.3 与既有 petal 体系的关系

既有 `petal-procedural-parameter-system.md` v0.4 的模块 A–H **一比一映射**到本体系的瓣片类 8 模块，**零改动**。详细逐节对照见 **§3.1.9**。

| 既有模块 | 既有文档章节 | 本体系模块 | 变化 |
|---|---|---|---|
| A 整体几何与轮廓 | §3 | `geometry` | 无（+ `face` / `symmetry_axis_x` / `base_asymmetry_deg` / `uv_mode`） |
| B 边缘形态 | §4 | `margin` | 无 |
| C 脉纹结构 | §5 | `venation` | 无（+ 5 个字段，见 §3.1.4） |
| D 表面微观质感 | §6 | `surface` | 无（+ `trichome_type` / `abaxial_difference`） |
| E 色彩与色素 | §7 | `color` | 无（+ `color_shift` / `color_mix` / `tint` / `meta.color_space`） |
| F 斑纹与蜜导 | §8 | `pattern` | 无（+ `pattern_color`） |
| G 三维形变 | §9 | `deformation` | 无（+ `cup_depth` / `twist`） |
| H 材质与光照 | §10 | `material` | 无（+ `anisotropy` / `normal_strength` / `translucency`） |

> **兼容性保证**：既有 petal v0.4 档案（`species-parameter-cards.json`）迁移时**只补** `meta` / `organ_code` / `face` / `uv_mode`，**不动任何既有数值**。见 `00-meta-conventions.md` §11.5。

---

## 1. 器官定义与建模级别

### 1.1 器官 code 与建模级别

引用 `01-organ-taxonomy.md` §2.2 code 全表。

| # | code | 中文 | 英文 | 建模级别 | 可剥离 | 2D 贴图 | 3D 网格 | 难度 |
|---|---|---|---|---|---|---|---|---|
| 13 | `flower` | 花（整朵） | flower | 装配体 | ✖ | △ | ✔ | 难 |
| 14 | `petal` | 花瓣 | petal | 2D + 3D | ✔ | ✔ | ✔ | 易 |
| 15 | `sepal` | 萼片 | sepal | 2D + 3D | ✔ | ✔ | ✔ | 易 |
| 16 | `ligule` | 舌片 | ligule | 2D + 3D | ✔ | ✔ | ✔ | 易 |
| 17 | `floret` | 小花 | floret | 2D + 3D | ✔ | ✔ | △ | 中 |
| 18 | `tepal` | 被片 | tepal | 2D + 3D | ✔ | ✔ | ✔ | 易 |
| 19 | `corolla_tube` | 花冠筒 | corolla tube | 3D | ✖ | ✖ | ✔ | 难 |
| 20 | `bract` | 苞片 | bract | 2D + 3D | ✔ | ✔ | ✔ | 中 |
| 21 | `stamen` | 雄蕊（花丝 + 花药） | stamen | 3D | △ | △ | ✔ | 中 |
| 22 | `filament` | 花丝 | filament | 3D | ✔ | ✖ | ✔ | 中 |
| 23 | `anther` | 花药 | anther | 3D + 2D | ✔ | ✔ | ✔ | 中 |
| 24 | `carpel` | 心皮 | carpel | 3D | ✖ | ✖ | ✔ | 难 |
| 25 | `ovary` | 子房 | ovary | 3D | ✖ | △ | ✔ | 难 |
| 26 | `style` | 花柱 | style | 3D | ✖ | ✖ | ✔ | 中 |
| 27 | `stigma` | 柱头 | stigma | 3D | ✔ | ✔ | ✔ | 中 |
| 28 | `receptacle` | 花托 | receptacle | 3D | ✖ | △ | ✔ | 中 |
| 29 | `pedicel` | 花梗 | pedicel | 3D | ✖ | ✖ | ✔ | 易 |
| 34 | `bud` | 花蕾 | bud | 3D + 2D | ✔ | ✔ | ✔ | 中 |
| 32 | `inflorescence` | 花序 | inflorescence | 装配体 | ✖ | △ | ✔ | 难 |

### 1.2 模块适用性（`01-organ-taxonomy.md` §3.4）

| code | 必填模块 | 可选模块 | 不适用 |
|---|---|---|---|
| `petal` / `sepal` / `bract` / `ligule` / `floret` / `tepal` | geometry, margin, color | venation, surface, pattern, deformation, material, attachment, assembly | — |
| `corolla_tube` | geometry, color, deformation | surface, material | margin, venation, pattern | — |
| `stamen` / `filament` | geometry, color, deformation | surface, material, attachment | margin, venation, pattern |
| `anther` | geometry, color, surface | deformation, material | margin, venation, pattern | — |
| `carpel` / `ovary` | geometry, color, deformation | surface, material | margin, venation, pattern |
| `style` | geometry, color, deformation | surface | margin, venation, pattern, material | — |
| `stigma` | geometry, color, surface | deformation, material | margin, venation, pattern | — |
| `receptacle` / `pedicel` | geometry, color, surface, deformation | material, attachment | margin, venation, pattern |
| `bud` | geometry, color, deformation | surface, material, attachment | margin, venation, pattern | — |
| `flower` / `inflorescence` | geometry, color, assembly | surface, material, attachment | margin, venation, pattern, deformation |

> **硬约束（`01` §3.3 规则 2）**：黑名单项**不得**设计参数。例如 `petal` 档案里不出现"花冠筒长度"字段。

### 1.3 坐标系与原点（`00-meta-conventions.md` §2.1–§2.2）

所有花部器官共用同一套局部坐标系：

```
        +Z  (normal / 正面法线)
         ▲
         └──────────▶ +X  (lateral / 横向)
        ╱
      +Y  (longitudinal / 长轴：基部 → 先端)
```

| 器官 | 原点 | 长轴 `+Y` |
|---|---|---|
| 瓣片类 | 瓣基最下端（瓣与花托或花筒的交界） | 基部 → 先端 |
| 花丝 | 与花冠 / 花萼的着生处 | 花丝生长方向 |
| 花药 | 与花丝的连接处 | 药轴方向 |
| 雌蕊 / 子房 | 心皮基部（与花托连接处） | 心皮生长方向 |
| 花托 / 花梗 | 其基部 | 生长方向 |
| 果实 | — | 见 `docs/50-fruit-seed.md` |

**归一化基准 `ref_length`**（`00` §2.3）：

| 器官 | `ref_length` = |
|---|---|
| 瓣片类 | 沿 `+Y` 的轮廓最大跨度（基部到先端的最远距离，沿曲面计） |
| 雄蕊（花丝 + 花药） | 花丝长 + 花药长之和（沿 Y 的复合跨度） |
| 雌蕊（子房 + 花柱 + 柱头） | 子房高 + 花柱长 + 柱头高 |

### 1.4 朝向与正背面（`00` §9.3）

| 器官 | `orientation` | `face` |
|---|---|---|
| 花瓣 / 萼片 / 苞片 / 舌片 / 被片 | `apex_up`（瓣尖朝上） | `adaxial` |
| 小花（`floret`） | `apex_up` | `adaxial` |
| 花药 | `apex_up`（花药朝上，花药是诊断特征） | `both` |
| 柱头 | `apex_up`（柱头朝上、子房朝下） | `adaxial` |
| 花托 / 花梗 / 花冠筒 | `apex_up` | `n_a` |
| 花蕾 | `apex_up` | `both` |
| 雄蕊 / 雌蕊整体 | `free`（由装配参数决定） | `n_a` |
| 整朵 / 花序 | `apex_up` | `n_a` |

> **硬规则（`00` §2.4.1）**：同一张批量贴图表内所有单元的 `orientation` **必须相同**。`radial` / `free` 只能用于程序化装配场景，不能进批量贴图表。

---

## 2. 模块划分（A–H 范式在本器官的落地）

### 2.1 瓣片类的八模块

| 模块 | 名称 | 回答的问题 | 主要产物层 | 既有模块 |
|---|---|---|---|---|
| A `geometry` | 整体几何与轮廓 | 这片瓣整体是什么形状、多宽多长、哪头宽 | 轮廓 Mask / 网格边界 | A |
| B `margin` | 边缘形态 | 边缘是光滑、锯齿、波浪还是流苏 | 轮廓扰动 | B |
| C `venation` | 脉纹结构 | 脉怎么长、主脉几条、走向与深浅 | 颜色层 + 凹凸层 | C |
| D `surface` | 表面微观质感 | 表皮是锥形细胞、扁平条纹还是绒毛，表面蜡不蜡 | Normal / Roughness | D |
| E `color` | 色彩与色素 | 基底什么色、怎么渐变、色素族是什么 | Albedo 基底 | E |
| F `pattern` | 斑纹与蜜导 | 有没有斑点 / 条纹 / 斑块，长在哪里 | Albedo 图案层 | F |
| G `deformation` | 三维形变 | 平展、杯状、反卷、褶皱、多厚 | 3D 曲面 / 2D 边缘投影 | G |
| H `material` | 材质与光照响应 | 反光、蜡质、半透、绒面怎么表现 | Shader 参数 | H |

**新增三个模块**（`00` §7.2）：

| 模块 | 用途 | 瓣片类是否出现 |
|---|---|---|
| `attachment` | 着生与连接 | ✔（+ 分类专有字段，见 §3.2） | — |
| `assembly` | 装配参数（位置 / 朝向 / 缩放 / 分布） | ✔（可选） | — |
| `absolute` | 绝对尺度锚（`ref_length_mm`） | 可选 | — |

### 2.2 非瓣片器官的模块划分

| 器官 | 模块构成 | 与瓣片类的差异 |
|---|---|---|
| `stamen` | `geometry`（花丝 + 花药的复合几何）+ `color` + `deformation` + `surface`（可选）+ `material`（可选） | 无 `margin` / `venation` / `pattern`；几何是**双段**（丝 + 药） | — |
| `filament` | `geometry`（丝状体）+ `color` + `deformation` | 不出 2D 贴图（丝状体平铺无意义） | — |
| `anther` | `geometry`（药囊形态）+ `color` + `surface`（花粉）+ `deformation` | 出 2D 贴图（可剥离）；`surface` 承载花粉 | — |
| `ovary` | `geometry`（子房外形）+ `color` + `deformation` | 只做外形轮廓，不做内部结构 | — |
| `style` | `geometry`（柱长 + 分裂数）+ `color` + `deformation` | 不出 2D 贴图；无 `material` | — |
| `stigma` | `geometry`（形态）+ `color` + `surface` | 出 2D 贴图；`surface` 承载柱头乳突的宏观表现 | — |
| `receptacle` / `pedicel` | `geometry` + `color` + `surface` + `deformation` | `face: n_a`；不出 2D 贴图 |
| `corolla_tube` | `geometry`（管形）+ `color` + `deformation` | 不出 2D 贴图；无 `margin` / `venation` / `pattern` | — |
| `bud` | `geometry`（未展开的复合体）+ `color` + `deformation` | 是**复合体**，内部器官不单独建模 | — |
| `flower` / `inflorescence` | `geometry` + `color` + `assembly` | 装配体，不出单器官贴图（Class-B 中性灰底） |

### 2.3 装配层级

```
单瓣片 (lamina instance)
      ↓  attachment: radial_ring / whorl / …
整朵花 (flower)
      ↓  attachment: pedicel + distribution
花序 (inflorescence)
      ↓  attachment: hierarchy / phyllotaxis
植株 (whole_plant)          ← 见 docs/60-whole-plant.md
```

**每级装配只暴露 6 类接口参数**（`00` §10.2 / `01` §5.1）：

| 接口参数 | 语义 |
|---|---|
| `insertion_point` / `insertion_axis` | 着生点 / 着生轴（父级局部坐标，归一化） |
| `attachment_type` | 着生模式（枚举，14 值） | — |
| `count` + `count_distribution` | 数量及分布 |
| `radial_start_deg` / `radial_step_deg` / `radial_jitter_deg` | 环状排列 |
| `tilt_deg` / `tilt_jitter_deg` | 张开角 |
| `scale` / `scale_jitter` | 缩放 |
| `distribution` | 散布分布（`method` / `density` / `min_distance` / `domain` / `edge_fade`） | — |

---

## 3. 参数表（核心）

> **表格式约定**（承既有 petal §3.1）：`| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |`
>
> **每个字段必须满足「四问」**（`00` §1.2 P1 + §3.2）：
> 1. **怎么测** —— 量哪个物理量、单位、归一化基准
> 2. **取值域** —— 枚举还是连续量、分布形状
> 3. **怎么算** —— 程序化算法（样条控制点 / 噪声频率振幅 / 场函数 / 混合权重 / 投影降级）
> 4. **怎么用** —— 落到哪张贴图哪一层；2D 与 3D 的关系
>
> **2D 贴图层取值**：`Mask`（轮廓）/ `Albedo-基底` / `Albedo-渐变` / `Albedo-图案` / `Normal` / `Roughness` / `SSS` / `不落贴图`（仅 3D）。

---

### 3.1 瓣片类统一参数层（模块 A–H）

> **适用 code**：`petal` `sepal` `bract` `ligule` `floret` `tepal`（6 个）。
> **同构声明**：这 6 个 code 的这 8 个模块**字段名、取值域、程序化实现、缺省行为完全一致**。差异只在 `attachment` 模块（§3.2）。

---

#### 3.1.1 模块 A · `geometry`（整体几何与轮廓）

**字段来源**：`schemas/petal.schema.json#/$defs/lamina_geometry`（15 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|---|
| `length_width_ratio` | 瓣长与瓣宽之比 | 数值 `0.05`–`20.0`；`T_RATIO`（>0）。归一化基准 = `ref_length` 自身 | 由 `outline_spline` / `width_envelope` 的横纵比例直接给出；生成器**总是由分项重算**（`00` §3.2 派生量规则） | 决定 Mask 的长宽比 | 决定参数域 `x` 跨度 | 无 schema default；由 `outline_shape` 基准形状 × `widest_point` 推导；派生量只作交叉校验 | **虞美人～1.1；百合～2.8；向日葵舌状瓣～3.2** |
| `outline_shape` | 整体轮廓形 | 枚举 10 值：`ovate` 卵形 / `obovate` 倒卵形 / `lanceolate` 披针形 / `oblanceolate` 倒披针形 / `elliptic` 椭圆形 / `orbicular` 圆形 / `spatulate` 匙形 / `ligulate` 舌状 / `cordate` 心形 / `oblique` 斜卵形 | 每值对应一组**基准样条控制点**（左右边界），再由 `widest_point` + `apex` + `base` 微调 | Mask 轮廓 | 参数域边界 | 枚举值**继承既有 petal v0.4，值不得改动**（`00` §11.1）。**枚举永不随机**（`00` §6.4） | **玫瑰 `obovate`；百合 `lanceolate`；栀子花 `elliptic`；秋海棠 `oblique`** |
| `widest_point` | 瓣身最宽处沿长轴的位置 | 数值 `0.0`–`1.0`；`0` = 基部，`1` = 先端，`0.5` = 居中 | 调整 `width_envelope`（宽度包络样条）的峰值位置 | 间接（决定 Mask 胖瘦分布） | 决定 `width_at(t)` 峰值 | 无 default；由 `outline_shape` 基准值给出 | **卵形～0.35；倒卵形～0.65；椭圆形～0.5** |
| `apex` | 先端（瓣尖）形态 | 枚举 8 值：`obtuse` 钝圆 / `rounded` 圆形 / `acute` 急尖 / `acuminate` 渐尖 / `caudate` 尾状 / `cuspidate` 骤尖 / `mucronate` 短凸尖 / `emarginate` 微凹 / `retuse` 微缺 / `truncate` 截形 / `obcordate` 倒心形 / `tridentate` 三浅齿 / `bifid` 二裂 / `fimbriate` 流苏状 / `erose` 啮蚀状（瓣片类取子集） | 先端控制点组：圆弧 / 锐角 / 长尖 / 尾 / 骤尖 / 短凸 / 内凹 / 浅凹 / 平截 / 倒心 / 三浅齿 / 二裂 / 细丝分裂 / 啮蚀 | Mask 先端收口 | 先端段法线 | 枚举**不随机**；`tridentate` 是舌片的典型值（`01` §8.2 备注） | **郁金香 `obtuse`；朱顶红 `acute`；向日葵 `tridentate`；流苏品种 `fimbriate`** |
| `base` | 基部（瓣基）形态 | 枚举 12 值：`cuneate` 楔形 / `rounded` 圆形 / `cordate` 心形 / `truncate` 截形 / `oblique` 偏斜 / `attenuate` 渐狭 / `clawed` 爪状 / `auriculate` 耳状 / `hastate` 戟形 / `sagittate` 箭形 / `acuminate` 渐尖 / `peltate` 盾形 / `cucullate` 兜状 | 基部控制点收窄方式；`clawed` 额外生成一段细爪再展开瓣片 | Mask 基部收口 | 基部段法线 | `clawed` 的爪长**参数化截断到贴图边界内**（既有 petal §3.1 约定） | **棉花 `rounded`；秋海棠 `oblique`；六出花 `attenuate`** |
| `symmetry` | 左右对称性 | 枚举 3 值：`symmetric` 两侧对称 / `asymmetric` 不对称 / `oblique_base` 仅基部偏斜 | `symmetric`：左右共享同一组控制点，镜像生成；`asymmetric`：左右各一组；`oblique_base`：共享上部控制点，基部两角独立 | Mask 两侧 | 参数域左右边界 | 与 `symmetry_axis_x` 联动 | **百合 `symmetric`；秋海棠 `asymmetric`** |
| `symmetry_axis_x` | 对称轴横向偏移 | 数值 `-0.5`–`+0.5`；`0` = 恰居中 | 整体轮廓沿 X 平移 + 宽度包络偏置 | Mask 整体偏移 | 参数域 X 偏移 | `symmetry ≠ symmetric` 时生效 | — |
| `base_asymmetry_deg` | 基部两角不对称角差 | 数值 `-180`–`180`（度） | 仅 `oblique_base`：左右基角与中轴的夹角差 | Mask 基部两角 | 基部段切线 | 与 `symmetry: oblique_base` 配套 | — |
| `asymmetry_amount` | 不对称程度 | 数值 `0.0`–`1.0`；强度语义 | 左右控制点组的横向分离比例 | Mask | 参数域 | **schema default `0.0`**（= 默认对称） | — |
| `face` | 正背面声明 | 枚举 4 值：`adaxial` 腹面/正面 / `abaxial` 背面 / `both` 双面 / `n_a` 不适用 | 选择采贴面 / 材质双面策略 | 决定本表是正面还是背面资产 | 决定壳体内外表面材质 | **schema default `adaxial`**；薄片器官**必须**有（V-27） | — |
| `uv_mode` | UV 布局模式 | 枚举 2 值：`full` 完整域 / `mirrored_half` 镜像半域 | `full`：全矩形域 `[0,1]²`；`mirrored_half`：只存右半 `[0,0.5]×[0,1]`，左半由 `u → 1-u` 镜像采样 | 决定 UV 采样方式 | 网格 UV 与贴图 UV 必须共享同一参数域（`00` §2.5.1） | **schema default `full`**；离瓣器官一律 `full` | — |
| `orientation` | 朝向 | 枚举 6 值：`apex_up` 先端朝上 / `base_up` 基部朝上 / `tip_down` 尖端朝下 / `horizontal` 水平 / `radial` 放射 / `free` 自由 | 贴图与网格的默认摆放 | 决定图中器官指向 | 网格按同一 `orientation` 生成后再摆位 | **schema default `apex_up`**；批量表内必须唯一（V-26）。**这是 `00` §11.2 的改名字段**（旧 `geometry.orientation`） | **全部贴图资产固定值 `apex_up`** |
| `outline_spline` | 轮廓样条（可选精细控制） | `T_FIELD`：`kind: spline` + `control_points[{t, value}]` + `interpolation` + `closed` | `t` 沿轮廓弧长 `[0,1]`（**必须递增**，首 0 末 1），`value` = 该点法向位移 | Mask 边界精修 | 参数域边界精修 | 与 `outline_shape` **二选一生效**：给了 `outline_spline` 则以它为准（`outline_shape` 仅作检索标签） | — |
| `width_envelope` | 宽度包络数组 | 数组，元素为 `{t, value}`，`value` = 归一化半宽 `[0,1]` | 逐 `t` 给出半宽，`x = ±w(t)` | Mask 胖瘦 | `x = (s - 0.5) * width_at(t)` | 可选；给了则优先于 `outline_shape` 推导 | — |
| `outline_noise` | 轮廓自然不规则度 | 子对象：`amplitude` `0`–`0.08` / `frequency` `1`–`12` / `seed` 整数 | 沿轮廓弧长参数 `t` 叠加低频位移噪声；`amplitude = 0` = 完美几何形 | Mask 边缘 | 参数域边界 | `amplitude` **default `0.01`**，`frequency` **default `4`**（`00` §4.4）。`seed` 可被路径派生覆盖（`00` §6.1） | **肉质厚瓣接近 0；薄软皱质瓣较高** |

---

#### 3.1.2 模块 B · `margin`（边缘形态）

**字段来源**：`$defs/lamina_margin`（6 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `margin_type` | 边缘整体类型 | 枚举 12 值：`entire` 全缘 / `serrate` 锯齿 / `serrulate` 细锯齿 / `crenate` 圆齿 / `crenulate` 钝齿 / `dentate` 牙齿状 / `undulate` 波形 / `crisped` 皱波 / `sinuolate` 微波 / `involute` 内卷 / `revolute` 反卷 / `lobed` 浅裂 / `cleft` 深裂 / `parted` 全裂 / `lacerate` 撕裂状 / `fimbriate` 流苏 / `ruffled` 微皱 / `glandular` 具腺毛（瓣片类取子集） | 边界位移函数：齿形三角波 / 圆齿正弦波 / 波浪低频正弦 / 流苏细丝簇；`involute`/`revolute` 主要作用在 3D 形变，2D 投影表现为边缘轻微阴影带 | Mask 边界 + 边缘明暗带 | 边缘卷曲截面 | **继承既有 petal v0.4 值域，值不得改动**（`00` §11.1） | **栀子花 `entire`；月季 `serrulate`；蜀葵 `undulate`；虞美人 `ruffled`** |
| `margin_depth` | 齿 / 波 / 缺刻深入宽度的比例 | 数值 `0.0`–`0.4` | 边界扰动振幅相对局部半宽的比例（`00` §3.2 `margin_depth` 度量定义） | Mask 边界深度 | 边缘起伏幅度 | 全缘 = `0`；与 `margin_type` 联动 | **全缘 = 0；浅锯齿 0.03–0.08；深裂 > 0.15** |
| `margin_frequency` | 沿边缘一周的齿 / 波周期数 | 数值 `1.0`–`80.0` | 扰动函数的周期数参数 | Mask 齿密度 | 边缘周期 | 细锯齿高频；大波浪低频 | **细锯齿高频；大波浪低频** |
| `margin_curl_angle_deg` | 边缘内卷 / 反卷角度 | 数值 `-180`–`180`（度）；**负 = 内卷（朝背面），正 = 反卷（朝正面）**（`00` §3.4 沿用既有约定） | 3D 网格边缘截面角度；2D 贴图通过边缘明暗带近似降级 | **降级**：边缘 1–3 px 的明暗渐变带 | 边缘卷曲段法线 | `0` = 不卷；布尔语义由符号承载（`00` §3.4） | **木槿 `involute` 小角度；反卷品种大角度** |
| `margin_irregularity` | 齿 / 波大小的随机不一致度 | 数值 `0.0`–`1.0` | 每个齿 / 波振幅乘以随机扰动；`0` = 规则重复 | Mask 齿形变化 | 同 | **schema default `0.25`**（`00` §4.4） | **自然花瓣多为 0.3–0.8；园艺品种可接近 0** |
| `seed` | 边缘扰动随机种子 | 整数 | 覆盖 §6.1 路径派生值（`margin.seed`）；显式覆盖优先 | 全部边缘层 | 同 | 显式覆盖优先于派生值（`00` §6.1） | — |

---

#### 3.1.3 模块 C · `venation`（脉纹结构）— 附 §3.1.4 的 5 个新增字段

**字段来源**：`$defs/lamina_venation`（15 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `venation` | 脉序类型 | 枚举 6 值：`parallel` 平行脉 / `pinnate` 羽状脉 / `palmate` 掌状脉 / `radiate` 放射脉 / `longitudinal` 纵向粗脉 / `invisible` 隐脉 | 选择脉线生成器：`parallel` 从基部放射后趋平行；`pinnate` 中央主脉 + 两侧羽状分叉；`palmate` 基部放射多主脉；`radiate` 扇形散开；`longitudinal` 纵向粗线无侧脉；`invisible` 不生成结构脉线 | Albedo 脉线 + Normal 凸起 | 网格表面脉纹 | 瓣片类取 6 值子集（`reticulate` / `triplinerved` / `pinnatifid` / `palmatifid` / `brochidodromous` / `eucamptodromous` 属叶片专用，见 `docs/20-leaf.md`）。**继承既有值域** | — |
| `midrib_count` | 主脉条数 | 整数 `0`–`15` | 主脉数量；`pinnate` 通常 1，`palmate`/`radiate` 3–7 | Albedo 脉线宽度分级 | 同 | `0` 合法（无主脉，如 `radiate` 全等宽） | — |
| `secondary_vein_angle_deg` | 侧脉与中脉夹角 | 数值 `0.0`–`90.0`（度） | 侧脉分叉角（羽状脉） | Albedo 脉线走向 | 同 | 承既有 petal §5.2 | — |
| `secondary_vein_density` | 侧脉疏密 | 数值 `0.0`–`1.0` | 侧脉间距的倒数映射（疏 → 稀） | Albedo | 同 | `0` = 无侧脉 | — |
| `secondary_vein_count` | 侧脉条数 | 整数 `0`–`120` | 显式指定侧脉数量（与 `secondary_vein_density` 二选一优先） | Albedo | 同 | 与 `secondary_vein_density` 冲突时**显式 count 优先** | — |
| `vein_color_mode` | 脉线与瓣面的色差方向 | 枚举 3 值：`darker` 深于瓣面 / `lighter` 浅于瓣面 / `same` 同色仅凹凸 | 脉线颜色 = 瓣面主色按 HSL 明度偏移（`darker` → `delta_l < 0`；`lighter` → `delta_l > 0`） | Albedo 脉线层 | 同 | `same` = 同色仅靠凹凸表现 | — |
| `vein_width` | 脉线宽度 | 数值 `0.0005`–`0.1`（归一化，相对 `ref_length`） | 主脉 / 侧脉分两级宽度（主脉 = `vein_width`，侧脉 = 0.4×） | Albedo 脉线宽度 | 同 | — | — |
| `vein_opacity` | 脉线不透明度 | 数值 `0.0`–`1.0` | 脉线层 alpha | Albedo 脉线 alpha | — | **schema default `0.35`**（`00` §4.4）；`venation: invisible` → `0` | — |
| `vein_bump_strength` | 脉纹在法线层的凸起强度 | 数值 `0.0`–`1.0` | 脉线作为 Normal 图的高度场（`vein_width` 为宽度的高斯剖面） | Normal 通道 | 表面微起伏 | — | — |
| `vein_branching` | 脉线是否分叉 | 布尔 | 是否在侧脉末端生二级分叉 | Albedo + Normal | 同 | 承既有 petal §5.2 | — |
| `vein_branch_count` | 脉线分叉级数 | 整数 `0`–`12` | 分叉递归深度 | Albedo + Normal | 同 | 与 `vein_branching` 配套 | — |
| `vein_color` | 脉线绝对颜色 | HSL / RGB 对象（可空） | 显式指定脉线色；给了则覆盖 `vein_color_mode` 的计算结果 | Albedo 脉线层 | 同 | 与 `vein_color_mode` 冲突时**显式色优先** | — |
| `reticulation_density` | 网状脉络密度 | 数值 `0.0`–`1.0` | 在主 / 侧脉之间插入细网脉（用于花瓣细网脉） | Albedo 细网线 | 同 | 瓣片类较少用；`0` = 无网脉 | — |
| `areoles_present` | 是否具网眼 | 布尔 | 脉交点处生成小眼（网眼） | Albedo 小眼 | 同 | 瓣片类少用（`01` §8.5 标注 `areoles_present` 为叶片新增）；**花瓣通常 `false`** | — |

---

#### 3.1.4 模块 D · `surface`（表面微观质感）

**字段来源**：`$defs/lamina_surface`（10 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `epidermal_cell` | 表皮细胞类型 | 枚举 4 值：`conical` 锥形乳头状 / `flat_striated` 扁平条纹状 / `smooth` 平滑 / `trichome` 表皮毛 | 微观 Normal 生成器：`conical` = 半球 / 圆锥点阵；`flat_striated` = 平行条纹；`smooth` = 低幅噪声；`trichome` = 发丝状法线 | Normal（微观） | 表面微几何 | **继承既有值域** | — |
| `surface_quality` | 表面质感大类 | 枚举 7 值：`waxy` 蜡质 / `glossy` 光泽 / `velvety` 绒面 / `succulent` 肉质 / `thin_membranous` 薄膜质 / `translucent` 半透明 / `wrinkled` 皱质 | 映射到 `material` 的 Roughness / Clearcoat / SSS 组合，并选择对应微观纹理 | Normal + Roughness | 同 | **继承既有值域** | — |
| `micro_noise_frequency` | 微观纹理周期数 | 数值 `1.0`–`500.0` | 细胞尺度噪声频率 | Normal | 表面微起伏 | 锥形细胞中高频；蜡质层低频 | — |
| `micro_noise_amplitude` | 微观凹凸强度 | 数值 `0.0`–`1.0` | 微观噪声幅度 | Normal | 同 | 蜡质接近 0；绒面 / 皱质较高 | — |
| `striation_direction` | 条纹纹理方向 | 枚举 4 值：`none` 无 / `parallel` 纵向 / `radiate` 放射 / `random` 随机 | 条纹法线方向；与脉序可独立 | Normal | 同 | **继承既有值域** | — |
| `trichome_density` | 表皮毛密度 | 数值 `0.0`–`1.0`；**强度语义** | 毛发生成器的密度；`0` = 确认无毛 | Normal + Albedo（边缘毛） | 表面发丝几何 | **schema default `0.0`**（`00` §4.4）。强度语义 → `0` 时**跳过整个毛层**（`00` §3.5） | — |
| `trichome_length` | 表皮毛长度 | 数值 `0.0`–`1.0`（相对 `ref_length`） | 毛发的法向偏移长度（`00` §11.2：基准由"瓣长"改为 `ref_length`，瓣片类数值等价） | Normal | 同 | 与 `trichome_density` 配套 | — |
| `sheen_distribution` | 光泽在瓣面上的分布 | 枚举 3 值：`uniform` 均匀 / `base` 集中基部 / `margin` 集中边缘 | 光泽强度在瓣面上的位置权重场 | Roughness | 同 | **继承既有值域** | — |
| `trichome_type` | 毛的类型 | 枚举 9 值：`none` 无毛 / `glabrous` 无毛 / `pubescent` 被毛 / `villous` 柔毛 / `tomentose` 绒毛 / `glandular_hairy` 腺毛 / `hispid` 糙毛 / `stellate` 星状毛 / `lepidote` 鳞片 | 选择毛发几何生成器（长软毛 / 密毡毛 / 腺毛 / 硬毛 / 星状毛 / 鳞片） | Normal | 同 | 与 `trichome_density` 配套；`density = 0` 时本字段无意义 | — |
| `abaxial_difference` | 背面与正面的差异度 | 数值 `0.0`–`1.0` | 背面（`abaxial`）资产的独立参数偏差幅度（色 / 粗糙度 / 毛密度） | 背面资产独立生成 | 壳体内表面材质 | `face: both` 时用；`0` = 双面一致 | — |

---

#### 3.1.5 模块 E · `color`（色彩与色素）

**字段来源**：`$defs/lamina_color`（14 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `pigment_class` | 色素族（可多选） | 数组，元素取自枚举 6 值：`anthocyanin` 花青素 / `carotenoid` 类胡萝卜素 / `flavonoid` 黄酮/黄酮醇/查耳酮 / `betalain` 甜菜色素 / `chlorophyll` 叶绿素 / `achromatic` 无色素 | **色域约束器**：色素族决定可选色相范围（`anthocyanin` → 红紫蓝粉；`carotenoid` → 黄橙橙红暖红，**不产生蓝**；`flavonoid` → 浅黄奶油白；`betalain` → 红紫红黄；`chlorophyll` → 绿；`achromatic` → 白） | 约束 Albedo 生成 | 同 | **继承既有值域**。`00` §3.7.3：不得用相对描述 | — |
| `base_color` | 瓣面主色 | HSL（`h` `0`–`360`，`s`/`l` `0`–`1`）或 RGB（三通道 `0`–`1`）；顶层 `meta.color_space` 声明色彩空间，**默认 `hsl_srgb`** | Albedo 基底层的主色；所有后续层以它为混合基准 | Albedo 基底 | 基底色 | **档案内不得混用 HSL 与 RGB**（V-13） | — |
| `gradient_axis` | 渐变方向 | 枚举 4 值：`none` 均匀 / `base_to_apex` 基→顶 / `margin_to_center` 边缘→中心 / `apex_to_base` 顶→基 | 生成一个方向性梯度场（`base_to_apex` 最常见） | Albedo 渐变层 | 同 | **继承既有值域** | — |
| `gradient_strength` | 渐变幅度 | 数值 `0.0`–`1.0` | 端色与基色的混合权重 | Albedo 渐变层 | 同 | **schema default `0.0`**（= 纯色） | — |
| `color_apex` | 先端端色 | HSL / RGB（可空） | `gradient_strength > 0` 时生效；`gradient_axis: base_to_apex` / `apex_to_base` 的端点色 | Albedo 渐变层 | 同 | — | — |
| `color_base` | 基部端色 | HSL / RGB（可空） | 同上，另一端点色 | Albedo 渐变层 | 同 | — | — |
| `base_blotch` | 基部色晕 / 斑块 | 子对象：`color` / `size` `0`–`1` / `shape`（`round` / `triangle` / `cloud`）/ `feather` `0`–`1` | 基部柔边斑块层，叠加在基底之上；`shape: cloud` → fbm 遮罩 | Albedo 色晕层 | 同 | — | — |
| `edge_band` | 边缘色带 | 子对象：`color` / `width` `0`–`0.5` / `feather` `0`–`1` | 沿轮廓法向的内缩带（宽度相对半宽） | Albedo 色带层 | 同 | — | — |
| `color_variation_noise` | 色相 / 明度自然斑驳 | 子字段：`amplitude` `0`–`0.3` / `frequency` / `seed` | 低频场叠加在 `(u,v)` 上，避免平涂塑料感 | Albedo 基底 | 同 | `amplitude` **default `0.05`**（`00` §4.4） | — |
| `translucent_tint` | 透光色 | HSL / RGB（可空） | 薄质瓣背光时的透射色 | SSS 通道 | 体积散射色 | 与 `material.sss_tint` **均保留**，语义不同：贴图层 vs 材质层（`00` §11.4） | — |
| `color_shift` | 整体色彩修饰 | 子对象：`delta_l` / `delta_h` / `delta_s` | 在 HSL 空间做加法，`l` 夹取到 `[0,1]`（`00` §3.7.3） | Albedo 全局偏移 | 同 | **不得用"比主色深一点"这类相对描述** | — |
| `color_mix` | 向另一色偏移 | 子对象：`target`（颜色）+ `weight` | 线性空间插值（先转 `linear_srgb` 再混） | Albedo 全局混合 | 同 | 同上 | — |
| `tint` | 状态色叠加 | 子对象：`state`（`bud` / `half_open` / `full_open` / `aging` / `senescent` / `dormant` / `fruiting`）+ `color` + `weight` | 状态层（未开 / 衰老转黄 / 结实期变色） | Albedo 状态层 | 同 | 承 `00` §3.7.3 | — |

---

#### 3.1.6 模块 F · `pattern`（斑纹与蜜导图案）

**字段来源**：`$defs/lamina_pattern`（12 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `pattern_type` | 图案类型 | 枚举 9 值：`none` 无 / `spots` 斑点 / `stripes` 条纹 / `radial_lines` 放射纹 / `blotch` 基部斑块 / `bullseye` 靶心环 / `band` 边缘色带 / `speckle` 溅射细点 / `cluster` 斑点簇 | 选择图案生成器；结果作为 Albedo 上层，裁剪在 Mask 内 | Albedo 图案层 | 同 | **继承既有值域** | — |
| `pattern_position` | 图案沿长轴的分布区间 | 枚举 5 值：`base` 基部 / `middle` 中部 / `apex` 先端 / `margin` 边缘 / `whole` 全瓣 | 图案分布沿长轴的权重区间（蜜导多集中在基部 / 中部） | Albedo 图案层 | 同 | **继承既有值域** | — |
| `spot_count` | 斑点数量 | 整数 `0`–`500` | 泊松盘采样（在 `pattern_position` 区间内） | Albedo | 同 | — | — |
| `spot_size` | 斑点大小范围 | 子对象：`min` / `max`，各 `0.0005`–`0.2`（相对 `ref_length`） | 逐斑点按区间采样半径 | Albedo | 同 | — | — |
| `spot_shape` | 斑点形状 | 枚举 4 值：`round` 圆形 / `oval` 椭圆形 / `irregular` 不规则 / `elongated` 长形 | 遮罩形状 | Albedo | 同 | **继承既有值域** | — |
| `spot_color` | 斑点颜色 | HSL / RGB（可空） | 逐斑点色（不给则由 `pattern_color` 统一） | Albedo | 同 | — | — |
| `pattern_color` | 图案统一色 | HSL / RGB（可空） | 覆盖 `spot_color` 的统一色 | Albedo | 同 | 与 `spot_color` 冲突时**统一色优先** | — |
| `stripe_direction` | 条纹走向 | 枚举 4 值：`parallel` 平行长轴 / `radial` 放射 / `diagonal` 斜向 / `transverse` | 条纹方向场 | Albedo | 同 | **继承既有值域**（3 值 + `transverse`） | — |
| `stripe_width` | 条纹宽度 | 数值 `0.0`–`1.0` | 条纹宽度（相对半宽） | Albedo | 同 | — | — |
| `stripe_spacing` | 条纹间距 | 数值 `0.0`–`1.0` | 条纹周期 | Albedo | 同 | — | — |
| `pattern_feather` | 图案边缘羽化 | 数值 `0.0`–`1.0`；`0` = 硬边，`1` = 柔化融入 | 图案层 alpha 的边缘衰减 | Albedo | 同 | 自然斑点多为中高羽化 | — |
| `pattern_seed` | 图案随机种子 | 整数 | 覆盖路径派生值；保证同物种可复现 | Albedo | 同 | 显式覆盖优先（`00` §6.1） | — |

> **蜜导（nectar guide）说明**（承既有 petal §8）：自然花瓣上引导传粉者的斑点 / 条纹 / 靶心属于本模块；UV 蜜导不在可见贴图体系内。

---

#### 3.1.7 模块 G · `deformation`（三维形变）

**字段来源**：`$defs/lamina_deformation`（9 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `cup_shape` | 三维弯曲形态 | 枚举 4 值：`flat` 平展 / `cup` 杯状 / `revolute` 反卷 / `galeate` 盔状 | 网格纵向 / 横向弯曲权重 | **降级**：正俯视仅见轻微投影 | z 位移场（`z_outline`） | **继承既有值域** | — |
| `cup_depth` | 杯状 / 兜起的深度 | 数值 `0.0`–`1.0` | 沿长轴的纵向曲率幅度（`z_outline` 的二次项系数） | 降级：轮廓投影的轻微椭圆化 | z 位移场 | 与 `cup_shape` 配套；`cup_shape: flat` 时无意义 | — |
| `longitudinal_curve`（引擎名 `longitudinal_growth_bias`）| 纵向生长差（绕 X 轴） | 数值 `-1.0`–`1.0`；**正 = 向 +Z（正面）拱起，负 = 向 -Z（背面）弯垂**（`00` §3.4） | 绕 X 轴旋转的长轴曲线 | 降级：先端投影位置偏移 | z 位移场（`z_longitudinal`） | 符号语义承 `00` §3.4 | — |
| `longitudinal_curve_spec` | ⚠ **已下线（2026-11-06）** | — | 读进来但**不生效** | — | — | 曲线模式下线：① 曲线的基部段会形成折角（郁金香 v∈[0,0.0615] 从 0 掉到 −0.708 ⇒ 基部 ~70° 转角，「花瓣扭着插进花心」）；② 它把 `longitudinal_growth_bias` / `lateral_growth_bias` 判成「不适用」⇒ **两个生长差功能整体失效**。纵向弯曲改用 **`longitudinal_growth_bias` + `longitudinal_bend_pos`** 滑杆（基部切线恒水平） | — |
| `transverse_curve_spec` | ⚠ **已下线（2026-11-06）** | — | 读进来但**不生效** | — | — | 同上：横向弯曲改用 **`lateral_growth_bias`** 滑杆（圆弧弯，弧长守恒、左右对称） | — |
| `transverse_curl` | 横向卷曲（绕 Y 轴） | 数值 `-1.0`–`1.0`；**正 = 向 +X 侧内卷，负 = 向 -X 侧内卷** | 绕 Y 轴的横向弯 | 降级：边缘明暗带 | z 位移场（`z_transverse`） | 承 `00` §3.4 | — |
| `twist` | 扭转（绕长轴） | 数值 `-1.0`–`1.0` | 沿长轴的累计旋转角（先端相对基部的扭转量） | **不可见**（正交俯视无扭转信息） | 网格顶点绕 Y 轴的旋转 | 3D 网格专有；**2D 贴图无法表达** | — |
| `wrinkle_amount` | 褶皱强度 | 数值 `0.0`–`1.0` | 褶皱场函数（`fractal_noise` / `worley`）振幅 | 降级：明暗斑驳 | z 位移场（`z_wrinkle`） | 褶皱必须在横向卷曲**之后**（`00` §2.6.2 管线顺序强制） | — |
| `wrinkle_frequency` | 褶皱频率 | 数值 `1.0`–`40.0` | 褶皱场的基频 | 降级 | 同 | — | — |
| `thickness` | 局部厚度 | 数值 `0.0005`–`0.1`（相对 `ref_length`） | 沿法线挤壳生成双面网格；**不在 z 累加中** | 不落贴图（但影响 SSS 与边缘暗带） | 壳体内表面基面 | **schema default `0.015`**（`00` §4.4）。厚度在褶皱之后、微观之前确定内表面基面 | — |
| `edge_wave_2d` | 2D 边缘起伏 | 数值 `0.0`–`1.0` | 无 3D 网格时，用此参数在 2D 中保留边缘上下起伏的轮廓 / 明暗波动 | Mask 轮廓波动 + 边缘明暗 | 由 3D 形变投影自动得出（此时此字段被忽略） | 2D 专有降级参数 |

---

#### 3.1.8 模块 H · `material`（材质与光照响应）

**字段来源**：`$defs/lamina_material`（12 字段）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `roughness` | 表面粗糙度 | 数值 `0.02`–`1.0` | Roughness Map 标量 / 梯度 | Roughness 通道 | 同 | **schema default `0.5`**（`00` §4.4）；蜡质低、绒面高 | — |
| `gloss_strength` | 高光强度 | 数值 `0.0`–`1.0` | 高光强度 | Roughness 反相 + 材质参数 | 同 | 承既有 petal §10 | — |
| `gloss_size` | 高光范围 | 数值 `0.0`–`1.0` | 高光宽散 / 窄紧 | Roughness | 同 | 锥形细胞形成柔和定向高光 | — |
| `clearcoat` | 清漆层强度 | 数值 `0.0`–`1.0` | 蜡质层清漆（次表面涂层） | 不落贴图（材质参数） | 同 | 蜡质瓣表皮角质层 | — |
| `sss_strength` | 次表面散射强度 | 数值 `0.0`–`1.0` | 散射强度 | SSS 通道 | 体积散射 | 薄软膜质瓣透光高；肉质瓣低 | — |
| `sss_tint` | 背光散射色 | HSL / RGB（可空） | 散射色 | SSS 通道 | 同 | 与 `color.translucent_tint` 联动但语义不同 | — |
| `velvet_sheen` | 绒面定向柔光 | 数值 `0.0`–`1.0` | Sheen（各向异性柔光） | Sheen 通道 | 同 | 锥形乳头状细胞 + 深色底色产生绒感 | — |
| `color_attenuation` | 边缘 / 厚度处颜色加深衰减 | 数值 `0.0`–`1.0` | 沿厚度方向的吸收 | Albedo 边缘衰减 | 同 | 厚瓣边缘略深 | — |
| `surface_noise_on_roughness` | 粗糙度微观变化强度 | 数值 `0.0`–`1.0` | Roughness 微观噪声 | Roughness | 同 | 避免均匀塑料感 | — |
| `anisotropy` | 各向异性 | 数值 `0.0`–`1.0` | 定向高光 / 纤维拉伸（沿 `striation_direction` 或脉纹走向） | Roughness | 同 | 沿 `surface.striation_direction` 定向 | — |
| `normal_strength` | 法线强度总控 | 数值 `0.0`–`2.0` | Normal 图整体强度倍率 | Normal 通道 | 同 | 统一缩放 `epidermal_cell` / `vein_bump_strength` / 微观噪声 | — |
| `translucency` | 整体薄透程度 | 数值 `0.0`–`1.0` | 薄透总量；**与 `sss_strength` 不同**：本字段是器官整体透光程度，SSS 是散射的强度与色 | SSS 通道总量 | 同 | 两者可独立（薄而少散射 vs 厚而强散射） | — |

---

#
### 3.1.10 花被卷叠式（aestivation）—— 植物学含义与 3D 实现口径

> 2026-11-07 振东：「我不知道对应的植物学意义是什么，web 形态上我也没懂；
> 但我看到除了镊合状，其他都会有一个花瓣脱离中心位置。」⇒ 先补口径，再修 bug。

**卷叠式**（aestivation）= **芽中**花被片边缘的相互压叠关系。它**不改花瓣形状**，
只改两件事：① 每片花瓣的**着生半径层级**（谁在外、谁在内）；② 边缘**卷压方向**。

| 值 | 中文 | 植物学含义 | 3D 实现（本引擎） |
|---|---|---|---|
| `auto` | 自动 | 按枚数×轮数选：n≤4 ⇒ 镊合状；n≥5 ⇒ 覆瓦状 | 只决定下面哪一种生效 |
| `valvate` | 镊合状 | 边缘**相接不重叠**（郁金香、百合、锦葵） | 层差=0、边缘卷压=0；`overlap_amount` 不适用 |
| `imbricate` | 覆瓦状 | 像屋瓦**依次压叠**：一片全在外、一片全在内、其余居中 | 层差 `s=[+1,-1,0…]` + 层序倾角 + 微小半径步进 |
| `contorted` | 旋转状 | 每片**一缘在外一缘在内**，整体风车（棉花、夹竹桃） | 各片等价；方位角错开 180°/n·0.5；边缘 roll=±overlap |
| `quincuncial` | 五数覆瓦状 | 5 枚特例：**2 外、2 内、1 两缘被压**（蔷薇科部分） | 层差按 `[+1,+1,-1,-1,0]` 循环（n 非 5 倍数会截断） |
| `cochlear` | 螺卷状 | **一片最大全在外**，其余依次被压、逐片内卷（豌豆、旱金莲） | 层差 `linspace(+1…−1)` 单调递减；方位角仍 **360/n 等分** |

**两个作用通道（`overlap_mode()`）**：
- `radial`（imbricate / quincuncial / cochlear）：叠压走**着生半径层级**——
  层差 `Δr = clip(±overlap_amount, ±cap)`，`cap = min(0.045, 0.5×insertion_radius)`
  （数据层 `flower.coef.overlap_radial_max` / `..._max_of_insertion`），
  并附**层序倾角** `±overlap_amount×overlap_layer_tilt_gain`（数据层，默认 40°/单位）
  ⇒ 外层那片躺得更平，画面上能看出「谁压谁」。
- `edge`（contorted）：同层无半径可用 ⇒ 叠压走**边缘卷压** `±overlap_amount×瓣长×overlap_edge_roll_gain`。
- `none`（valvate）：两者都为 0。

**2026-11-07 修的两个缺陷（数字）**：
1. **「有一片花瓣脱离中心」**：旧实现 `radius = insertion_radius + signs×overlap_amount`，
   无上限 ⇒ 30mm 瓣、`overlap_amount=0.16` 时外层那片半径 **0.195（≈5.9mm，基准的 5.6 倍）**，
   内层那片被压到 **−0.05（负半径 ⇒ 基部穿过花轴）**。现在夹到
   `0.018…0.053`（极差 **1.05mm**，瓣长的 3.5%）且永不为负。
2. **cochlear 用叶序螺旋角**：旧实现把方位角按 `spiral_angle_deg`（137.5°）递进 ⇒
   5 枚时间隔变成 137.5/82.5°，形态不成立。现在 cochlear **只改层差**，方位角仍 360/n。

**UI**：花朵 tab 的「花被卷叠式」下拉下方**现场回显**该值的植物学含义与数值口径
（`/api/schema-flower` 的 `aestivation_info`，单一事实源在
`tools/web_preview_server.py::AESTIVATION_INFO`）。

### 3.1.9 与既有 petal v0.4 §3–§10 的逐节对照（零改动声明）

| 既有章节 | 既有模块 | 本文档节 | 本体系模块 | 字段差异 | 结论 |
|---|---|---|---|---|---|
| 既有 §3 | A 整体几何与轮廓 | §3.1.1 | `geometry` | 既有 8 字段（`length_width_ratio` / `outline_shape` / `widest_point` / `apex` / `base` / `symmetry` / `asymmetry_amount` / `outline_noise`）+ `orientation` | **既有字段全在**；新增 `face` / `symmetry_axis_x` / `base_asymmetry_deg` / `uv_mode` / `outline_spline` / `width_envelope`；`orientation` 改名到 `meta.orientation`（保留 deprecated 别名） |
| 既有 §4 | B 边缘形态 | §3.1.2 | `margin` | 既有 6 字段全在 | **零改动** |
| 既有 §5 | C 脉纹结构 | §3.1.3 | `venation` | 既有 9 字段全在 | 既有字段**零改动**；新增 `secondary_vein_count` / `vein_branch_count` / `vein_color` / `reticulation_density` / `areoles_present` |
| 既有 §6 | D 表面微观质感 | §3.1.4 | `surface` | 既有 8 字段全在 | 既有字段**零改动**；新增 `trichome_type` / `abaxial_difference` |
| 既有 §7 | E 色彩与色素 | §3.1.5 | `color` | 既有 11 字段全在 | 既有字段**零改动**；新增 `color_shift` / `color_mix` / `tint`；`base_color` 语义不变（新增顶层 `meta.color_space`） |
| 既有 §8 | F 斑纹与蜜导 | §3.1.6 | `pattern` | 既有 11 字段全在 | 既有字段**零改动**；新增 `pattern_color` |
| 既有 §9 | G 三维形变 | §3.1.7 | `deformation` | 既有 7 字段全在 | 既有字段**零改动**；新增 `cup_depth` / `twist` |
| 既有 §10 | H 材质与光照 | §3.1.8 | `material` | 既有 9 字段全在 | 既有字段**零改动**；新增 `anisotropy` / `normal_strength` / `translucency` |

**结论**：既有 petal v0.4 的 8 模块、**全部字段名、全部枚举取值、全部数值区间**在瓣片类 6 个 code 上 **100% 适用，零改动**。既有档案迁移只补 `meta` / `organ_code` / `face` / `uv_mode`（`00` §11.5）。

---

### 3.2 瓣片类分类专有字段（`attachment` 模块）

**字段来源**：`$defs/lamina_attachment`（8 字段）+ 各 code 的 `attachment` 扩展。

#### 3.2.1 通用 `attachment` 字段（8 个，所有瓣片类 code 都有）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `attachment_type` | 着生方式 | 枚举 14 值：`radial_ring` / `whorl` / `alternate` / `opposite` / `decussate` / `basal` / `terminal` / `axillary` / `pedicel_cluster` / `capitulum` / `sheathing` / `adnate` / `connate` / `superposed` | 决定装配时的排布算法：`radial_ring` 绕轴等角；`whorl` 每轮一层；`connate` 触发融合深度处理 | 不落贴图 | 装配排布算法 | **必填**（`01` §5.5）。`connate` 须配合 `fusion_depth` | — |
| `insertion_point` | 着生点 | 三元组，归一化到父级 `ref_length` | 装配时子器官原点在父级局部坐标中的位置 | 不落贴图 | 直接作为装配平移 | 必须在父级 `ref_length` 的 `[-1,1]³` 内（A-02） | — |
| `insertion_axis` | 着生轴方向 | 三元组，单位向量 | 子器官 `+Y` 的默认方向（`00` §2.7） | 不落贴图 | 装配旋转基准 | 必须是单位向量（长度误差 ≤ 1e-6，A-03） | — |
| `parent_organ_code` | 母体器官 code | 字符串（`organ_code` 词表内） | 装配图的父节点标识 | 不落贴图 | 同 | — | — |
| `attachment_angle_deg` | 与母体的夹角 | 数值 `-180`–`180`（度） | 器官自身相对母体轴的固定倾角 | 不落贴图 | 装配旋转 | 与 `assembly.tilt_deg` 区别：前者是解剖固定角，后者是装配抖动 | — |
| `is_free` | 是否游离 | 布尔 | 该器官是否在自然状态下脱离母体 | 不落贴图 | — | — | — |
| `is_detachable` | 是否可剥离 | 布尔 | 能否单片剥离成自足 2D 单元（`01` §1.1 判据 C1） | 不落贴图 | — | 决定能否进 Class-A 批量贴图表 | — |
| `detachment_notes` | 剥离说明 | 自由文本 | 记录剥离手法 / 残留处理（如"瓣基残留绿管需切除"） | 不落贴图 | — | 元数据字段（`T_STR`） | — |

#### 3.2.2 分类专有字段（`01-organ-taxonomy.md` §4.7）

> **规则**：专有字段**只在对应 code 下有效**；出现在其它 code 下 → **Error**（V-28 扩展）。

| code | 专有字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 |
|---|---|---|---|---|---|---|---|
| `petal` | `attachment.whorl_index` | 花被轮次 | 整数，从 1 开始**由外向内**递增（1 = 最外轮 = 萼片；2 = 花瓣） | 决定该瓣片属于第几轮；重瓣 = 多轮 | 不落贴图 | 装配分层 | **已入 schema v1.0**（`petal.schema.json#/$defs/lamina_attachment`）：`whorl_index` 整数 ≥ 0（`0` = 最外轮）。**A-04**：`whorl_index` 必须连续，不得跳号 | — |
| `petal` | `attachment.petal_role` | 瓣在花冠中的角色 | 枚举 4 值：`standard` / `wing` / `keel` / `lip` | 蝶形花：`standard` 旗瓣 / `wing` 翼瓣 / `keel` 龙骨瓣；唇形花：`lip` 唇瓣 | 不落贴图 | 装配时的相对位置 | **已入 schema v1.0**：词表 `petal_role`（4 值 `standard` / `wing` / `keel` / `lip`） | — |
| `petal` | `attachment.fusion_mode` | 花冠离瓣 / 合瓣 | 枚举 4 值：`polypetalous` / `sympetalous` / `polysepalous` / `gamosepalous` | 决定是否生成与花冠筒的融合区；合瓣需配合 `fusion_depth` | 不落贴图 | 融合区几何 | **已入 schema v1.0**：词表 `fusion_mode`（4 值 `polypetalous` / `sympetalous` / `polysepalous` / `gamosepalous`） | — |
| `sepal` | `attachment.fusion_depth` | 与花萼筒的融合深度 | 数值 `0.0`–`1.0`（归一化，相对瓣长） | 沿基部向上生成 `fusion_depth` 长度内的融合带；`0` = 完全离萼 | 不落贴图 | 融合带几何（与花冠筒/花萼筒衔接） | **已入 schema v1.0**。`01` §4.7 明确列出 | — |
| `ligule` | `attachment.throat_length` | 与管状花冠的连接喉部长度 | 数值 `0.0`–`1.0`（归一化，相对舌片长） | 生成舌片基部与管状花冠之间的过渡段；过渡段是"不可剥离区"，不进 Class-A 贴图 | 不落贴图 | 过渡段几何 | **已入 schema v1.0**。`01` §4.7 明确列出 | — |
| `floret` | `attachment.rays_count` | 舌状花数（头状花序单元） | 整数 `0`–`10000` | 装配时该头状花序外围舌状花的数量 | 不落贴图 | 装配排布 | 与 `inflorescence.geometry.rays_count`（§3.7）语义不同：本字段是**单个 floret 档案**上的声明值；花序级才是真实数量。**已入 schema v1.0**：整数 ≥ 0 | — |
| `bract` | `attachment.bract_position` | 苞片位置 | 枚举 2 值：`subtend` / `involucre` | `subtend` = 小苞片（着生于花梗下）；`involucre` = 总苞片（着生于花序轴外） | 不落贴图 | 装配排布 | **已入 schema v1.0**：词表 `bract_position`（2 值 `subtend` / `involucre`） | — |
| `tepal` | — | — | — | — | — | — | 与 `petal` / `sepal` 同结构，**无专有字段**（`01` §4.7） | — |

> **schema v1.0 状态**：`01-organ-taxonomy.md` §4.7 列出的 **7 个瓣片类分类专有字段已全部落入** `schemas/petal.schema.json#/$defs/lamina_attachment`（13 字段）。
>
> | 字段 | 类型 | 域 | 词表 |
> |---|---|---|---|
> | `whorl_index` | integer | ≥ 0（`0` = 最外轮） | — |
> | `whorl_count` | integer | ≥ 0 | — |
> | `whorl_arrangement` | enum | — | `leaf_arrangement` |
> | `petal_role` | enum | — | `petal_role` |
> | `fusion_mode` | enum | — | `fusion_mode` |
> | `fusion_depth` | number | `0`–`1` | — |
> | `throat_length` | number | `0`–`1` | — |
> | `rays_count` | integer | ≥ 0 | — |
> | `bract_position` | enum | — | `bract_position` |
> | `opening_degree` | number | `0`–`1` | — |
> | `ovary_position` | enum | — | `ovary_position`（新建） |
> | `placenta_type` | enum | — | `placenta_type`（新建） |
> | `pollen_presence` | enum | — | `pollen_presence`（新建） |

---

### 3.3 雄蕊群（`stamen` / `filament` / `anther`）

> **适用范围**：`stamen`（花丝 + 花药的复合器官）、`filament`（花丝）、`anther`（花药）。
> **模块适用性**（`01` §3.4）：
> - `stamen` / `filament`：必填 `geometry` `color` `deformation`；可选 `surface` `material` `attachment`；不适用 `margin` `venation` `pattern`
> - `anther`：必填 `geometry` `color` `surface`；可选 `deformation` `material`；不适用 `margin` `venation` `pattern`

#### 3.3.1 雄蕊几何（`geometry`）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `length_width_ratio` | 雄蕊总长与最大宽之比 | 数值 `0.05`–`20.0`；`T_RATIO` | 花丝长 + 花药长 vs 花药最大宽 | 不出 2D 贴图（`filament`）/ 花药可出 | 决定丝 / 药的比例 | — | **虞美人～1.1；百合～2.8；向日葵舌状瓣～3.2** |
| `filament_length` | 花丝长度 | 数值 `0.0`–`1.0`（相对 `ref_length` = 花丝长 + 花药长，`00` §2.3） | 沿 `+Y` 的丝状段长度 | 不落贴图 | 线段 / 曲线长度 | **已入 schema v1.0**（`stamen.schema.json`） | — |
| `filament_diameter` | 花丝直径 | 数值 `0.0`–`0.1`（相对 `ref_length`） | 丝状段的半径 | 不落贴图 | 圆柱 / 锥台半径 | **已入 schema v1.0**（`stamen.schema.json`） | — |
| `filament_curvature` | 花丝弯曲度 | 数值 `0.0`–`1.0` | 绕 X 轴的丝状曲线曲率（**不模拟螺旋 / 盘曲的连续变化**，用曲率近似 —— `01` §3.2 `filament` 黑名单） | 不落贴图 | 曲线控制点 | **已入 schema v1.0** | — |
| `filament_curvature_direction_deg` | 花丝弯曲方向 | 数值 `-180`–`180`（度） | 弯曲平面内的朝向角 | 不落贴图 | 同 | **已入 schema v1.0** | — |
| `anther_length` | 花药长度 | 数值 `0.0`–`1.0`（相对 `ref_length`） | 药囊段长度 | 花药 2D 贴图 | 网格 | **已入 schema v1.0** | — |
| `anther_width` | 花药最大宽 | 数值 `0.0`–`1.0` | 药囊横截面最大跨度 | 花药 2D 贴图 | 网格 | **已入 schema v1.0** | — |
| `anther_shape` | 花药形状 | 枚举：`globose` / `ovoid` / `elongate` / `sagittate` / `reniform` / `bilobed` | 药囊的截面与轮廓生成器 | 花药 2D 贴图 Mask | 网格 | **已入 schema v1.0**：枚举 `globose` / `ovoid` / `elongate` / `sagittate` / `reniform` / `bilobed`（**词表待入 `01` §8`**） | — |
| `anther_position` | 花药着生于花丝的位置 | 枚举：`basifixed` / `versatile` / `dorsifixed` | 花药与丝顶端的连接方式（基部固定 /  versatile 活动中摆动 / 背部固定） | 不落贴图 | 网格连接处 | **已入 schema v1.0**：枚举 `basifixed` / `versatile` / `dorsifixed`（**词表待入 `01` §8`**） | — |
| `dehiscence_mode` | 药室开裂方式 | 枚举：`poricidal` / `longitudinal` / `transverse` / `apical` / `circumscissile` | 开裂缝的走向（纵向裂缝 / 顶孔 / 横裂 / 环裂） | 花药 2D 贴图 Mask（裂缝） | 网格 | **已入 schema v1.0**：`stamen` 用 `dehiscence_mode`，`anther` 用 `anther_dehiscence`；枚举 `poricidal` / `longitudinal` / `transverse` / `apical` / `circumscissile`（词表 `pollen_release_mode` 已建） | — |
| `pollen_presence` | 是否含花粉 | 布尔 | 决定花药内是否生成花粉团（不做花粉粒形态 —— `01` §3.2 黑名单） | 花药 2D 贴图（药面黄色粉层） | 网格内腔 | **已入 schema v1.0**：枚举 `absent` / `present` / `sterile`（词表 `pollen_presence` 已建） | — |
| `pollen_color` | 花粉颜色 | HSL / RGB | 药面粉层的颜色（多为黄色 / 褐色 / 橙色） | 花药 2D 贴图 Albedo | 同 | **已入 schema v1.0** | — |
| `pollen_texture` | 花粉层纹理 | 枚举：`granular` / `smooth` | 粉层微观（颗粒感 / 均匀） | 花药 2D 贴图 Normal | 同 | **已入 schema v1.0**：枚举 `granular` / `smooth`（词表 `pollen_texture` 已建） | — |
| `dehiscent_stage` | 开裂状态 | 枚举：`closed` / `open` / `discharged` | 开裂缝的张开程度 | 花药 2D 贴图 | 网格 | **已入 schema v1.0**：枚举 `closed` / `open` / `discharged` | — |

#### 3.3.2 雄蕊色彩与表面（`color` / `surface`）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `color.base_color` | 雄蕊基色 | HSL / RGB | 花丝色 + 花药色的混合基准 | 花药 2D 贴图 Albedo | 网格基色 | — |
| `color.filament_color` | 花丝颜色 | HSL / RGB（可空） | 花丝段的独立色（常与花药不同） | 不出 2D | 网格 | **已入 schema v1.0** |
| `color.anther_color` | 花药颜色 | HSL / RGB（可空） | 花药囊的独立色 | 花药 2D 贴图 Albedo | 网格 | **已入 schema v1.0** |
| `color.gradient_axis` | 渐变方向 | 枚举 4 值 | 同瓣片类 | Albedo | 同 | 承通用 |
| `color.gradient_strength` | 渐变幅度 | 数值 `0`–`1` | 同瓣片类 | Albedo | 同 | 同 |
| `color.color_apex` / `color.color_base` | 端色 | HSL / RGB | 丝 → 药的过渡色 | Albedo | 同 | 同 |
| `surface.surface_quality` | 表面质感 | 枚举 7 值 | 同瓣片类 | 花药 Normal / Roughness | 同 | 承通用 |
| `surface.micro_noise_frequency` | 微观频率 | 数值 `1`–`500` | 同瓣片类 | Normal | 同 | 同 |
| `surface.micro_noise_amplitude` | 微观幅度 | 数值 `0`–`1` | 同瓣片类 | Normal | 同 | 同 |
| `surface.trichome_density` | 毛密度 | 数值 `0`–`1` | 花丝上的稀疏毛 | Normal | 发丝几何 | 强度语义，`0` 跳过毛层 |
| `surface.trichome_length` | 毛长 | 数值 `0`–`1` | 同瓣片类 | Normal | 同 | 同 |
| `surface.trichome_type` | 毛型 | 枚举 9 值 | 同瓣片类 | Normal | 同 | 同 |

#### 3.3.3 雄蕊的 `deformation` / `material` / `attachment`

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `deformation.longitudinal_curve` | 花丝整体弯曲 | 数值 `-1`–`1` | 丝 → 药整体相对花托轴的弯垂 | 不落贴图 | z 位移 | 符号承 `00` §3.4 |
| `deformation.transverse_curl` | 花丝横向卷曲 | 数值 `-1`–`1` | 丝的横向弯 | 不落贴图 | z 位移 | 同 |
| `deformation.thickness` | 花丝厚度 | 数值 `0.0005`–`0.1` | 丝状段的实体厚度 | 不落贴图 | 网格 | 同通用 |
| `material.roughness` | 粗糙度 | 数值 `0.02`–`1.0` | 同通用 | Roughness | 同 | **default `0.5`** |
| `material.sss_strength` | 散射强度 | 数值 `0`–`1` | 花丝半透 | SSS | 同 | 同 |
| `material.sss_tint` | 散射色 | HSL / RGB | 同通用 | SSS | 同 | 同 |
| `material.translucency` | 整体薄透 | 数值 `0`–`1` | 同通用 | SSS | 同 | 与 `sss_strength` 不同 |
| `attachment.attachment_type` | 着生方式 | 枚举 14 值 | 花丝着生于花托 / 花筒内壁 | 不落贴图 | 装配排布 | 必填 |
| `attachment.insertion_point` | 着生点 | 三元组 | 花丝在花托上的位置 | 不落贴图 | 装配 | A-02 |
| `attachment.insertion_axis` | 着生轴 | 三元组 | 花丝生长方向 | 不落贴图 | 装配 | A-03 |
| `assembly.count` | 雄蕊数 | 整数 `0`–`100000` | 雄蕊群的数量 | 不落贴图 | 装配 | `0` 合法（无雄蕊） |
| `assembly.count_distribution` | 数量分布 | 对象（`min` / `max` / `shape`） | 同 `00` §3.6.3 | 不落贴图 | 装配 | — |
| `assembly.radial_start_deg` / `radial_step_deg` / `radial_jitter_deg` | 环状排列 | 数值 `-180`–`180` / `0`–`180` | 绕花托轴的排布 | 不落贴图 | 装配 | `radial_step_deg` 由 `360 / count` 推导（A-01） |
| `assembly.tilt_deg` / `tilt_jitter_deg` | 张开角 | 数值 `-180`–`180` / `0`–`180` | 雄蕊相对花轴的张角 | 不落贴图 | 装配 | — |
| `assembly.scale` / `scale_jitter` | 缩放 | 数值 / 数值 `0`–`1` | 雄蕊相对花托尺度 | 不落贴图 | 装配 | A-07 |
| `assembly.distribution` | 散布分布 | 对象（`method` / `density` / `min_distance` / `domain` / `edge_fade`） | 子分布（见 §4） | 不落贴图 | 装配 | — |

---

### 3.4 雌蕊群（`carpel` / `ovary` / `style` / `stigma`）

> **模块适用性**（`01` §3.4）：
> - `carpel` / `ovary`：必填 `geometry` `color` `deformation`；可选 `surface` `material`；不适用 `margin` `venation` `pattern`
> - `style`：必填 `geometry` `color` `deformation`；可选 `surface`；**不适用 `margin` `venation` `pattern` `material`**
> - `stigma`：必填 `geometry` `color` `surface`；可选 `deformation` `material`；不适用 `margin` `venation` `pattern`

#### 3.4.1 雌蕊几何（`geometry`）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `ovary_shape` | 子房形状 | 枚举：`globose` / `ovoid` / `ellipsoid` / `cylindrical` / `linear` / `lobed` / `flattened` | 子房外轮廓生成器（由 `outline_shape` + 专用形覆盖） | 不出 2D 贴图（`ovary` 2D 为 △，只做外形剪影） | 网格 | **已入 schema v1.0**：`globose` / `ovoid` / `ellipsoid` / `cylindrical` / `linear` / `lobed` / `flattened`（**词表待入 `01` §8`**） | — |
| `ovary_length` | 子房高 | 数值 `0.0`–`1.0`（相对 `ref_length` = 子房高 + 花柱长 + 柱头高） | 子房段高度 | 不落贴图 | 网格 | **已入 schema v1.0** | — |
| `ovary_width` | 子房最大宽 | 数值 `0.0`–`1.0` | 子房横截面最大跨度 | 剪影 | 网格 | **已入 schema v1.0** | — |
| `locule_count` | 子房室数 | 整数 `0`–`50` | 内部室数（`01` §6.1 `fruit.locule_count` 的同源概念） | 不落贴图 | 网格（仅外形，不做横切组织学） | **已入 schema v1.0**（`ovary` / `carpel` 均有 `locule_count`） | — |
| `placenta_type` | 胎座类型 | 枚举：`marginal` / `axile` / `parietal` / `free` / `basal` / `superficial` | 胎座在子房壁上的分布（影响种子着生位置计算） | 不落贴图 | 网格（不做内部细节，仅决定种子着生位） | **已入 schema v1.0**：枚举 `marginal` / `axile` / `parietal` / `free` / `basal` / `superficial`（词表 `placenta_type` 已建） | — |
| `style_length` | 花柱长度 | 数值 `0.0`–`1.0`（相对 `ref_length`） | 子房顶 → 柱头底的柱段长度 | 不落贴图 | 网格 | **已入 schema v1.0** | — |
| `style_split_count` | 花柱分裂数 | 整数 `0`–`50` | 柱头裂片数 / 花柱分支数（唇形花二叉、禾本科三叉） | 不落贴图 | 网格分支 | **已入 schema v1.0**。`01` §8.2 三级辨识表把「`style` / `stigma` 分裂数」列为雌蕊一级辨识项 | — |
| `style_diameter` | 花柱直径 | 数值 `0.0`–`0.1` | 柱段半径 | 不落贴图 | 网格 | **已入 schema v1.0** | — |
| `stigma_shape` | 柱头形态 | 枚举：`capitate` / `globose` / `clavate` / `oblique` / `peltate` / `branched` / `lamellate` / `cleft` / `partite` / `stellate` | 柱头几何生成器 | 柱头 2D 贴图 Mask | 网格 | **已入 schema v1.0**：枚举 `capitate` / `globose` / `clavate` / `oblique` / `peltate` / `branched` / `lamellate` / `cleft` / `partite` / `stellate`（**词表待入 `01` §8`**）。`01` §8.2 列为雌蕊二级辨识项 | — |
| `stigma_papillae` | 柱头是否具乳突 | 布尔 | 宏观乳突（**不做显微形态** —— `01` §3.2 `style` 黑名单） | 柱头 2D 贴图 Normal | 网格 | **已入 schema v1.0** | — |
| `stigma_position` | 柱头位置 | 枚举：`terminal` / `lateral` / `subterminal` | 柱头在花柱上的位置 | 不落贴图 | 网格 | **已入 schema v1.0**：枚举 `terminal` / `lateral` / `subterminal` | — |
| `ovary_position` | 子房位置 | 枚举：`superior` / `inferior` / `half_inferior` | 上位 / 下位 / 半下位（决定子房在整朵花中的上下关系） | 不落贴图 | 装配位置 | **已入 schema v1.0**：枚举 `superior` / `inferior` / `half_inferior`（词表 `ovary_position` 已建）。`01` §8.2 列为雌蕊一级辨识项 | — |
| `carpel_count` | 心皮数 | 整数 `0`–`50` | 组成雌蕊的心皮数 | 不落贴图 | 网格 | **已入 schema v1.0** | — |
| `carpel_fusion` | 心皮合生程度 | 枚举：`free` / `connate` / `apocarpous` | 心皮之间是否连合（决定子房是 1 室还是多室） | 不落贴图 | 网格 | **已入 schema v1.0**：枚举 `free` / `connate` / `apocarpous` | — |

#### 3.4.2 雌蕊色彩与表面（`color` / `surface`）

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `color.base_color` | 雌蕊基色 | HSL / RGB | 子房 / 花柱 / 柱头的混合基准 | 柱头 2D 贴图 Albedo | 网格基色 | — |
| `color.ovary_color` | 子房颜色 | HSL / RGB（可空） | 子房段独立色 | 不落贴图 | 网格 | **已入 schema v1.0** |
| `color.style_color` | 花柱颜色 | HSL / RGB（可空） | 柱段独立色 | 不落贴图 | 网格 | **已入 schema v1.0** |
| `color.stigma_color` | 柱头颜色 | HSL / RGB（可空） | 柱头独立色（常鲜亮） | 柱头 2D 贴图 Albedo | 网格 | **已入 schema v1.0** |
| `surface.surface_quality` | 表面质感 | 枚举 7 值 | 柱头常 `viscid` 感（黏性） | Roughness | 同 | 承通用 |
| `surface.micro_noise_frequency` | 微观频率 | 数值 `1`–`500` | 同通用 | Normal | 同 | 同 |
| `surface.micro_noise_amplitude` | 微观幅度 | 数值 `0`–`1` | 同通用 | Normal | 同 | 同 |
| `surface.striation_direction` | 条纹方向 | 枚举 4 值 | 柱头表面纵向条纹 | Normal | 同 | 同 |

#### 3.4.3 雌蕊的 `deformation` / `attachment`

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `deformation.longitudinal_curve` | 花柱弯曲 | 数值 `-1`–`1` | 柱段的弯垂（重瓣花柱常向外弯） | 不落贴图 | z 位移 | 符号承 `00` §3.4 |
| `deformation.transverse_curl` | 柱头卷曲 | 数值 `-1`–`1` | 柱头末端的横向弯 | 不落贴图 | z 位移 | 同 |
| `deformation.thickness` | 器官厚度 | 数值 `0.0005`–`0.1` | 子房壁 / 柱径的实体化 | 不落贴图 | 网格 | 同 |
| `attachment.attachment_type` | 着生方式 | 枚举 14 值 | 雌蕊着生于花托顶 | 不落贴图 | 装配 | 必填 |
| `attachment.insertion_point` | 着生点 | 三元组 | 心皮基部位置 | 不落贴图 | 装配 | A-02 |
| `attachment.insertion_axis` | 着生轴 | 三元组 | 心皮生长方向 | 不落贴图 | 装配 | A-03 |
| `assembly.count` | 雌蕊数 | 整数 `0`–`100000` | 通常 1（由多个心皮组成） | 不落贴图 | 装配 | — |

---

### 3.5 花托 / 花梗 / 花冠筒 / 花蕾

#### 3.5.1 花托（`receptacle`）与花梗（`pedicel`）

> **模块适用性**：必填 `geometry` `color` `surface` `deformation`；可选 `material` `attachment`；不适用 `margin` `venation` `pattern`。
> `face` 必须为 `n_a`（V-27）。

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `geometry.length_width_ratio` | 长 / 宽比 | 数值 `0.05`–`20.0` | 花托：顶面径 / 高；花梗：长 / 径 | 不出 2D 贴图 | 网格 | — |
| `geometry.outline_shape` | 外形 | 字符串（`outline_shape` 词表子集） | 花托顶面轮廓（圆盘 / 半球 / 锥形等） | 不落贴图 | 网格 | 花梗可复用 `outline_shape` 的 `linear` / `oblong` |
| `geometry.width_envelope` | 宽度包络 | 数组 `{t, value}` | 花梗沿长的直径变化（基粗尖细） | 不落贴图 | 网格 | — |
| `geometry.receptacle_shape` | 花托形状 | 枚举 4 值：`flat` / `convex` / `concave` / `columnar` | 花托顶面轮廓生成器 | 不落贴图 | 网格 | **已入 schema v1.0**（`receptacle.schema.json` / `flower.schema.json`）。**词表待入 `01` §8`** |
| `geometry.receptacle_diameter` | 花托直径 | 数值 `0.0`–`1.0` | 顶面直径（相对 `ref_length`） | 不落贴图 | 网格 | **已入 schema v1.0** |
| `geometry.receptacle_height` | 花托高 | 数值 `0.0`–`1.0` | 花托的纵向跨度 | 不落贴图 | 网格 | **已入 schema v1.0** |
| `surface.receptacle_surface_texture` | 花托表面纹理 | 枚举 7 值：`smooth` / `rugose` / `scabrous` / `pubescent` / `glandular` / `papillose` / `farinose` | 花托顶面的纹理（花托常粗糙以承粉） | 不落贴图 | 网格 Normal | **已入 schema v1.0** |
| `geometry.pedicel_length` | 花梗长 | 数值 `0.0`–`5.0` | 花梗长度（相对父级 `ref_length`） | 不落贴图 | 网格 | **已入 schema v1.0** |
| `geometry.pedicel_curvature` | 花梗弯曲 | 数值 `-1.0`–`1.0` | 花梗的弧形弯垂 | 不落贴图 | z 位移 | **已入 schema v1.0** |
| `geometry.pedicel_orientation` | 花梗朝向 | 枚举 5 值：`erect` / `ascending` / `horizontal` / `deflexed` / `nodding` | 花梗的空间指向 | 不落贴图 | 装配旋转 | **已入 schema v1.0** |
| `surface.pedicel_surface_texture` | 花梗表面纹理 | 枚举 6 值：`smooth` / `striate` / `ribbed` / `pubescent` / `glandular` / `farinose` | 花梗表皮纹理 | 不落贴图 | 网格 Normal | **已入 schema v1.0** |
| `geometry.pedicel_diameter` | 花梗径 | 数值 `0.0`–`0.2` | 花梗直径 | 不落贴图 | 网格 | — |
| `surface.surface_quality` | 表面质感 | 枚举 7 值 | 花托 / 花梗的表皮质感 | 不出 2D 贴图 | 网格 Normal | 承通用 |
| `surface.micro_noise_frequency` / `micro_noise_amplitude` | 微观纹理 | 数值 | 同通用 | 不落贴图 | 网格 | 同 |
| `surface.trichome_density` / `trichome_length` / `trichome_type` | 毛被 | 数值 / 数值 / 枚举 9 值 | 花托 / 花梗的毛（如腺毛柱） | 不落贴图 | 网格 | 强度语义 |
| `deformation.longitudinal_curve` | 花梗弯曲 | 数值 `-1`–`1` | 花梗的弧形弯垂（钟形花的弧梗） | 不落贴图 | z 位移 | 符号承 `00` §3.4 |
| `deformation.transverse_curl` | 花梗横向弯 | 数值 `-1`–`1` | 横向弯 | 不落贴图 | z 位移 | 同 |
| `deformation.thickness` | 器官壁厚 | 数值 `0.0005`–`0.1` | 壳体厚度 | 不落贴图 | 网格 | 同 |
| `color.base_color` | 基色 | HSL / RGB | 花托 / 花梗的基色（常绿） | 不出 2D 贴图 | 网格基色 | — |
| `color.gradient_axis` / `gradient_strength` / `color_apex` / `color_base` | 渐变 | 枚举 / 数值 / 颜色 | 沿花梗长的色泽渐变 | 不落贴图 | 网格 | 承通用 |
| `attachment.attachment_type` | 着生方式 | 枚举 14 值 | 花托着生于花梗顶端；花梗着生于花序轴 | 不落贴图 | 装配 | 必填 |

#### 3.5.2 花冠筒（`corolla_tube`）

> **模块适用性**：必填 `geometry` `color` `deformation`；可选 `surface` `material`；**不适用** `margin` `venation` `pattern`。
> **黑名单**（`01` §3.2）：不做 2D 贴图；不做裂片与筒的连续形变插值。

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `geometry.tube_length` | 花冠筒长 | 数值 `0.0`–`1.0`（相对 `ref_length`） | 管状段长度 | 不出 2D 贴图 | 网格 | **已入 schema v1.0** |
| `geometry.tube_base_diameter` | 筒基直径 | 数值 `0.0`–`1.0` | 筒底直径 | 不出 2D | 网格 | **已入 schema v1.0** |
| `geometry.tube_apex_diameter` | 筒口直径 | 数值 `0.0`–`1.0` | 筒顶直径（喇叭形则 > 基部） | 不出 2D | 网格 | **已入 schema v1.0** |
| `geometry.tube_shape` | 筒的形状 | 枚举：`cylindrical` / `funnel` / `campanulate` / `urceolate` / `hypanthium` / `tubular` | 沿长的半径曲线插值 | 不出 2D | 网格 | **已入 schema v1.0**：枚举 `cylindrical` / `funnel` / `campanulate` / `urceolate` / `hypanthium` / `tubular`（**词表待入 `01` §8`**）。另 `deformation.cup_shape` 已扩到 9 值（含 `campanulate`） |
| `geometry.lobe_attachment_count` | 筒口着生的裂片数 | 整数 `0`–`50` | 筒顶的裂片分界数 | 不出 2D | 网格 | **已入 schema v1.0** |
| `geometry.tube_spiral_angle_deg` | 裂片螺旋角 | 数值 `-180`–`180`（度） | 裂片在筒口的错位角（旋合花冠） | 不出 2D | 网格 | **已入 schema v1.0** |
| `color.base_color` | 筒基色 | HSL / RGB | 管体基色 | 不出 2D | 网格基色 | — |
| `color.gradient_axis` / `gradient_strength` / `color_apex` / `color_base` | 渐变 | 枚举 / 数值 / 颜色 | 筒内常比筒外深（喉部色晕） | 不出 2D | 网格 | 承通用 |
| `color.base_blotch` | 喉部色晕 | 子对象（`color` / `size` / `shape` / `feather`） | 喉部斑块（深色引导） | 不出 2D | 网格 | 承通用 |
| `deformation.longitudinal_curve` | 筒的弯曲 | 数值 `-1`–`1` | 整条花冠轴的弯 | 不出 2D | z 位移 | 同 |
| `deformation.transverse_curl` | 筒的横向弯 | 数值 `-1`–`1` | 同 | 不出 2D | z 位移 | 同 |
| `deformation.thickness` | 筒壁厚 | 数值 `0.0005`–`0.1` | 壳体 | 不出 2D | 网格 | 同 |
| `surface.surface_quality` | 表面质感 | 枚举 7 值 | 筒外皮 / 筒内毛 | 不出 2D | 网格 | 承通用 |
| `material.roughness` / `sss_strength` / `sss_tint` / `translucency` | 材质 | 数值 / 数值 / 颜色 / 数值 | 薄筒透光 | 不出 2D | 网格 | 承通用 |

#### 3.5.3 花蕾（`bud`）

> **模块适用性**：必填 `geometry` `color` `deformation`；可选 `surface` `material` `attachment`；不适用 `margin` `venation` `pattern`。
> **黑名单**（`01` §3.2）：不做花蕾内部器官的独立建模（各器官在开放态建档）；不做未展开的复合花序体的 2D 贴图。

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `geometry.length_width_ratio` | 蕾长 / 最大宽 | 数值 `0.05`–`20.0` | 蕾体的纵横比 | 花蕾 2D 贴图 Mask | 网格 | — |
| `geometry.bud_shape` | 蕾的外形 | 枚举 5 值：`ovoid` / `ellipsoid` / `acute_ovoid` / `globose` / `fusiform` | 蕾轮廓生成器 | Mask | 网格 | **已入 schema v1.0**（**词表待入 `01` §8**） |
| `geometry.bud_length` | 蕾长 | 数值 `0.0`–`1.0` | 蕾的纵向跨度 | Mask | 网格 | **已入 schema v1.0** |
| `geometry.bud_width` | 蕾最大宽 | 数值 `0.0`–`1.0` | 蕾的横截面最大跨度 | Mask | 网格 | **已入 schema v1.0** |
| `geometry.apex` | 蕾尖形态 | 枚举 | 蕾顶收口方式 | Mask | 网格 | — |
| `geometry.imbricate_count` | 苞片层数 | 整数 `0`–`50` | 包裹层数（**用表面纹理与轮廓表达，不单独建模内部器官** —— 黑名单） | 花蕾 2D 贴图（螺旋叠瓦纹） | 网格 | **已入 schema v1.0** |
| `geometry.imbricate_angle_deg` | 叠瓦螺旋角 | 数值 `-180`–`180`（度） | 苞片交叠的旋向角 | 花蕾 2D 贴图 | 网格 | **已入 schema v1.0** |
| `geometry.opening_degree` | 开放程度 | 数值 `0.0`–`1.0` | `0` = 紧闭；`1` = 已绽（蕾到花的连续状态量） | Mask 顶部张开 | 网格 | **已入 schema v1.0**（另在 `attachment.opening_degree` 有一份） |
| `color.base_color` | 蕾基色 | HSL / RGB | 通常比开放花更暗 / 更绿 | Albedo | 网格 | — |
| `color.tint` | 状态色叠加 | 子对象（`state` / `color` / `weight`） | `state: bud` 状态（苞片仍为绿） | Albedo | 网格 | 承通用 |
| `surface.surface_quality` | 表面质感 | 枚举 7 值 | 蕾面常被绒毛 | Roughness | 网格 | 承通用 |
| `surface.trichome_density` / `trichome_length` / `trichome_type` | 毛被 | 数值 / 数值 / 枚举 9 值 | 蕾被毛（多数芽苞被毛） | Normal | 网格 | 强度语义 |
| `deformation.longitudinal_curve` | 蕾的弯垂 | 数值 `-1`–`1` | 低头蕾的弯 | 不落贴图 | z 位移 | 同 |
| `deformation.thickness` | 苞片厚 | 数值 `0.0005`–`0.1` | 叠瓦的壳体厚度 | 不落贴图 | 网格 | 同 |
| `attachment.attachment_type` | 着生方式 | 枚举 14 值 | 蕾着生于花梗顶端 | 不落贴图 | 装配 | 必填 |

---

### 3.6 整朵花（`flower`，装配体）

> **模块适用性**：必填 `geometry` `color` `assembly`；可选 `surface` `material` `attachment`；**不适用** `margin` `venation` `pattern` `deformation`。
> **产物形态**：**Class-B 组合体**（中性灰底 `#ececec`），不做 2D 单器官贴图。
> **黑名单**（`01` §3.2）：不做花内各器官的独立计数（属装配层 `count`）。

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `geometry.symmetry` | 整花对称性 | 枚举 5 值：`symmetric` / `asymmetric` / `oblique_base` / `actinomorphic` / `zygomorphic` | `actinomorphic` = 辐射对称（绕轴等角重复）；`zygomorphic` = 两侧对称（沿一中面镜像） | 不落贴图 | 装配的对称轴约束 | **已入 schema v1.0**：`flower` / `stamen` / `anther` / `ovary` / `style` / `stigma` / `carpel` 等 schema 的 `geometry.symmetry` 已取 5 值（含 `actinomorphic` / `zygomorphic`） |
| `geometry.flower_symmetry` | 整花对称性（专用字段） | 枚举 5 值：`symmetric` / `asymmetric` / `oblique_base` / `actinomorphic` / `zygomorphic` | 与 `geometry.symmetry` 同义但语义限定为"整花"；`actinomorphic` = 辐射对称，`zygomorphic` = 两侧对称 | 不落贴图 | 装配的对称轴约束 | **已入 schema v1.0** |
| `geometry.floral_formula` | 花程式类型 | 枚举 8 值：`actinomorphic` / `zygomorphic` / `unisexual` / `bisexual` / `polypetalous` / `sympetalous` / `polysepalous` / `gamosepalous` | 检索标签：辐射 / 两侧对称、单性 / 两性、离瓣 / 合瓣 / 离萼 / 合萼 | 不落贴图 | 装配约束 | **已入 schema v1.0**（**词表待入 `01` §8**） |
| `geometry.flower_diameter` | 花径 | 数值 `0.0`–`1.0` | 整朵花的横向最大跨度 | 不落贴图 | 网格 | **已入 schema v1.0** |
| `geometry.whorl_count` | 花被轮数 | 整数 `0`–`20` | 花被（萼 + 冠 + 副花冠）的轮数 | 不落贴图 | 装配 | **已入 schema v1.0** |
| `geometry.whorl_arrangement` | 各轮的着生排列 | 数组：每轮 `{whorl_index, attachment{...}}` | `01` §5.6 的 `whorls` 数组结构 | 不落贴图 | 装配 | **已入 schema v1.0**：`assembly.whorls` 数组已落（`flower` / `bud` / `corolla_tube` / `receptacle` / `pedicel` / 雄蕊雌蕊等 schema 均有） |
| `geometry.flower_diameter_ratio` | 花径 / 花全长 | 数值 `0.0`–`10.0` | 相对尺度 | 不落贴图 | 装配 | **已入 schema v1.0** |
| `geometry.flower_height` | 花的高（纵向跨度） | 数值 `0.0`–`1.0`（相对 `ref_length`） | 整朵花的纵向尺寸 | 不落贴图 | 网格 | **已入 schema v1.0** |
| `geometry.receptacle_shape` | 花托形状 | 自由字符串（见 §3.5.1 TODO） | 花托轮廓 | 不落贴图 | 网格 | 已存在于 `inflorescence.schema.json`；花级需补 |
| `assembly.count` | 子器官总数 | 整数 | 整朵花装配出的器官实例总数（统计用） | 不落贴图 | 装配 | — |
| `assembly.count_distribution` | 数量分布 | 对象 | 器官数在个体间的分布 | 不落贴图 | 装配 | — |
| `assembly.distribution` | 子器官散布 | 对象（`method` / `density` / `min_distance` / `domain` / `edge_fade`） | 子器官在花托上的排布 | 不落贴图 | 装配 | `method: whorl` / `radial_ring` 等 |
| `assembly.parent` | 父级 | 对象 `{organ_code, instance_id}` | 整朵花在花序上的标识 | 不落贴图 | 装配 | — |
| `color.base_color` | 花的基色 | HSL / RGB | 整朵的主色（由各子器官色按面积加权导出，只作检索标签） | 不落贴图 | 网格 | 承通用 |
| `color.tint` | 状态色 | 子对象 | 整朵的状态色（`aging` / `senescent`） | 不落贴图 | 网格 | 承通用 |
| `attachment.attachment_type` | 整花的着生方式 | 枚举 14 值 | `terminal` / `axillary` | 不落贴图 | 装配 | 必填 |
| `attachment.insertion_point` | 着生点 | 三元组 | 在花序轴上的位置 | 不落贴图 | 装配 | A-02 |
| `attachment.insertion_axis` | 着生轴 | 三元组 | 花序轴方向 | 不落贴图 | 装配 | A-03 |
| `surface.surface_quality` | 整体质感 | 枚举 7 值 | 装配结果的整体质感标签 | 不落贴图 | 网格 | 承通用 |
| `material.roughness` / `sss_strength` / `sss_tint` / `translucency` | 材质 | 数值 / 数值 / 颜色 / 数值 | 装配级材质标签 | 不落贴图 | 网格 | 承通用 |

---

### 3.7 花序（`inflorescence`，装配体）

> **模块适用性**：必填 `geometry` `color` `assembly`；可选 `surface` `material` `attachment`；**不适用** `margin` `venation` `pattern` `deformation`。
> **产物形态**：**Class-B 组合体**（中性灰底）。
> **详细参数表见 `docs/60-whole-plant.md` §3（花序专节）**，此处只列与花部直接相关的部分。

| 字段 | 植物学定义 | 取值类型 / 区间 | 程序化实现 | 2D 贴图层 | 3D 网格 | 缺省 / 备注 | 典型示例（植物学锚点） |
|---|---|---|---|---|---|---|
| `geometry.inflorescence_type` | 花序类型 | 枚举 8 值（I1–I8）：`inflorescence_raceme` / `inflorescence_spike` / `inflorescence_panicle` / `inflorescence_umbel` / `inflorescence_capitulum` / `inflorescence_cyme` / `inflorescence_verticillaster` / `inflorescence_thyrse` | 选择花序骨架生成器（决定分枝拓扑） | 不落贴图 | 装配 | 承 `01` §2.2.3 |
| `geometry.floret_type` | 小花类型 | 字符串（`floret_type` 词表，5 值：`ray` / `disc` / `ligulate` / `pistillate` / `staminate`） | 头状花序的单元类型 | 不落贴图 | 装配 | **词表 `floret_type` 状态为 `pending_01`**（`01` §8 未收录）→ **已入词表** |
| `geometry.axis_length` | 花序轴长 | 数值 `0.0`–`1000.0` | 轴向跨度 | 不落贴图 | 网格 | — |
| `geometry.axis_diameter` | 轴直径 | 数值 `0.0`–`1.0` | 轴粗细 | 不落贴图 | 网格 | — |
| `geometry.flower_count` | 小花总数 | 整数 `0`–`100000` | 单元总数 | 不落贴图 | 装配 | — |
| `geometry.floret_length` / `floret_width` | 小花尺寸 | 数值 `0.0`–`5.0` | 单元尺寸（用于装配缩放） | 不落贴图 | 装配 | — |
| `geometry.phyllotaxy_angle_deg` | 小花在轴上的螺旋角 | 数值 `0.0`–`360.0` | 排布的黄金角参数 | 不落贴图 | 装配 | — |
| `geometry.density` | 密度 | 数值 `0.0`–`1.0` | 单位轴长的单元密度 | 不落贴图 | 装配 | — |
| `geometry.branching_level_count` | 分枝级数 | 整数 `0`–`10` | 花序轴的分枝深度（圆锥花序） | 不落贴图 | 装配 | — |
| `geometry.has_involucre` | 有无总苞 | 布尔 | 是否生成总苞片层 | 不落贴图 | 装配 | — |
| `geometry.involucre_bract_count` | 总苞片数 | 整数 `0`–`200` | 总苞片的数量 | 不落贴图 | 装配 | — |
| `geometry.flowering_order` | 开放顺序 | 枚举 3 值：`acropetal` / `basipetal` / `centripetal` | 开放时序（**不做动画**，只作标签） | 不落贴图 | — | 承 `01` §7.2 |
| `geometry.flowering_period_days` | 花期天数 | 整数 `0`–`365` | 花期跨度 | 不落贴图 | — | — |
| `geometry.receptacle_shape` / `receptacle_diameter` | 花托形状 / 直径 | 自由字符串 / 数值 | 头状花序的花托（盘状） | 不落贴图 | 网格 | `receptacle_shape` 为自由字符串 → **已入词表** |
| `surface.stem_surface` | 花序轴表面 | 枚举 9 值：`smooth` / `ribbed` / `fissured` / `glandular_dotted` / `glabrous` / `pubescent` / `spiny` / `waxy` / `papery` | 轴的表皮类型 | 不落贴图 | 网格 | 词表 `stem_surface` 状态 `pending_01` → **已入词表** |
| `surface.pubescence_density` | 被毛密度 | 数值 `0.0`–`1.0` | 轴上毛密度 | 不落贴图 | 网格 | 强度语义 |
| `color.base_color` | 基色 | HSL / RGB | 轴 / 总苞的基色 | 不落贴图 | 网格 | — |
| `color.involucre_color` | 总苞片色 | HSL / RGB（可空） | 总苞片的独立色 | 不落贴图 | 网格 | — |
| `color.peduncle_color` | 总花梗色 | HSL / RGB（可空） | 总花梗的独立色 | 不落贴图 | 网格 | — |
| `assembly.distribution` | 散布 | 对象（`method` / `density` / `min_distance` / `domain` / `edge_fade`） | 单元排布算法（见 §4.4） | 不落贴图 | 装配 | `method` 取值见 `distribution_method` 词表 8 值 |
| `attachment.attachment_type` | 花序着生方式 | 枚举 14 值 | `terminal` / `axillary` | 不落贴图 | 装配 | 必填 |

---

## 4. 程序化生成流程（参数如何流到画面）

### 4.1 单瓣片 → 贴图与网格（生成器主干）

```
                      ┌─ meta.global_seed
                      │  (子种子 = hash32(seed ‖ "::" ‖ 路径))
                      ▼
  ┌───────────────────────────────────────────────────────────┐
  │ 阶段 1 · 轮廓骨架                                     │
  │   outline_shape → 基准样条控制点                          │
  │   widest_point  → width_envelope 峰值位置                │
  │   apex / base   → 端部控制点                              │
  │   symmetry*     → 左右控制点共享 or 独立                  │
  │   outline_noise → 沿弧长参数 t 的位移噪声                 │
  │   length_width_ratio → 参数域 x 跨度                     │
  └───────────────────────┬───────────────────────────────────┘
                          ▼
  ┌───────────────────────────────────────────────────────────┐
  │ 阶段 2 · 边缘（模块 B）                                  │
  │   margin_type      → 选择边界位移函数                     │
  │   margin_depth     → 振幅                                │
  │   margin_frequency → 周期数                              │
  │   margin_irregularity → 逐齿随机扰动                     │
  │   → 叠加到阶段 1 的轮廓上                                │
  └───────────────────────┬───────────────────────────────────┘
                          ▼
  ┌───────────────────────────────────────────────────────────┐
  │ 阶段 3 · 脉纹场（模块 C）                                │
  │   venation → 选择脉线生成器                               │
  │   → 生成 2D 坐标 (u,v) 上的脉线场 F_vein                  │
  │   vein_width / vein_opacity / vein_bump_strength          │
  └───────────────────────┬───────────────────────────────────┘
                          ▼
  ┌───────────────────────────────────────────────────────────┐
  │ 阶段 4 · 色彩层（模块 E + F）                            │
  │   base_color → Albedo 基底                               │
  │   gradient_* → 方向梯度场混合                             │
  │   base_blotch / edge_band → 柔边叠加                       │
  │   color_variation_noise → 低频斑驳                          │
  │   pattern_* → 图案层（裁剪在 Mask 内）                     │
  │   color_shift / color_mix / tint → 全局与状态修饰          │
  └───────────────────────┬───────────────────────────────────┘
                          ▼
  ┌───────────────────────────────────────────────────────────┐
  │ 阶段 5 · 微观（模块 D）                                  │
  │   epidermal_cell → 微观法线生成器                          │
  │   micro_noise_* → 微观凹凸                               │
  │   trichome_* → 毛层（density = 0 则跳过）                 │
  │   → Normal / Roughness 通道                              │
  └───────────────────────┬───────────────────────────────────┘
                          ▼
  ┌───────────────────────────────────────────────────────────┐
  │ 阶段 6 · 3D 形变（模块 G）  ← 顺序强制（00 §2.6.2）      │
  │   轮廓 → 边缘 → 纵向弯曲 → 横向卷曲 → 褶皱 → 厚度 → 微观  │
  │   z(s,t) = z_outline + z_margin + z_longitudinal          │
  │          + z_transverse + z_wrinkle + z_micro              │
  │   厚度沿法线挤壳（不在 z 累加中）                          │
  └───────────────────────┬───────────────────────────────────┘
                          ▼
  ┌───────────────────────────────────────────────────────────┐
  │ 阶段 7 · 材质（模块 H）                                  │
  │   roughness / gloss / clearcoat / sss / velvet_sheen      │
  │   → Shader 参数 + Roughness / SSS 通道                    │
  └───────────────────────┬───────────────────────────────────┘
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

### 4.2 输出通道与断言（`00` §9.4 / §9.6）

| 通道 | 文件名后缀 | 必填 | 内容 |
|---|---|---|---|
| Albedo | `_albedo` | ✔ | 基色 + 渐变 + 色晕 + 斑纹 |
| Mask | `_mask` | ✔ | **严格二值**（0 / 255），所有其他层的裁剪域 |
| Normal | `_normal` | ✖（3D 管线必填） | 切线空间法线，RGB 编码，绿色向上 +Y（OpenGL 约定） |
| Roughness | `_roughness` | ✖（3D 管线必填） | 灰度粗糙度 |
| SSS / Translucency | `_sss` | ✖ | 透光色 / 厚度 |

**CI 断言**（`00` §9.6）：T-1 轮廓一致性 ±3% / T-2 长宽比 ±5% / T-3 主色色相差 ≤8° / T-4 渐变端色 ≤10° / T-5 朝向 / T-6 占画幅 70%±5% / T-7 背景纯黑 / T-8 无水印。

### 4.3 装配流程

| 层级 | 输入 | 过程 | 输出 |
|---|---|---|---|
| 单瓣 → 整朵 | 瓣片档案 + `attachment`（`attachment_type` / `insertion_point` / `insertion_axis` / `count` / `radial_*` / `tilt_*` / `scale`） | ① 校验 `radial_step_deg = 360 / count`（A-01）② 按 `count` 复制实例 ③ 每实例算 `rotation`（由 `radial_start_deg + i × radial_step_deg` + 抖动）④ 加 `tilt_deg` ⑤ 应用 `scale` | `flower` 实例列表 |
| 整朵 → 花序 | 整朵档案 + `attachment`（`attachment_type` / `insertion_point` / `count` / `distribution`） | ① 按 `distribution.method` 生成轴上位置 ② 每位置放一朵 ③ 应用 `tilt_deg`（辐射对称花序 ≈ 90°） | `inflorescence` 实例列表 |
| 花序 → 植株 | 花序档案 + `attachment`（`terminal` / `axillary` / `insertion_point` / `count` / `distribution`） | ① 按 `distribution.method` 在树冠上散布 ② 每处放一花序 | `whole_plant` 实例列表（见 `docs/60-whole-plant.md`） |

**确定性**（`00` §10.4）：

```
assemble(assembly_profile, global_seed) → instance_list
```

不读系统时间 / 文件系统 / 全局 RNG；相同输入 ⇒ 逐位相同输出。子种子路径 = `"assembly.{parent_id}.{child_organ_code}.{index}"`。

### 4.4 散布分布算法（`distribution.method`，8 值）

| `method` | 算法 | 典型用途 | — |
|---|---|---|
| `none` | 规则排列（`radial_*` 推导） | 轮生花瓣 | — |
| `uniform_grid` | 规则网格 + 小抖动 | 网格状叶序 | — |
| `jittered_grid` | 网格 + 大幅抖动 | 头状花序的盘上单元 | — |
| `poisson_disk` | 最少间距采样（最自然） | 树冠上的叶片散布 | — |
| `fibonacci` | 黄金角立体均匀散布 | 球形冠层 | — |
| `phyllotaxis` | 137.5° 黄金角螺旋（植物性最强） | 叶序 / 花序轴上单元 | — |
| `clustered` | 数个中心 + 局部散布 | 花簇 | — |
| `hierarchy` | 两级（父点 → 子点） | 花序的伞形 / 圆锥结构 | — |

**`distribution` 子字段**：

| 字段 | 含义 | 取值 | 典型示例（植物学锚点） |
|---|---|---|
| `method` | 散布方法 | 枚举 8 值 | — |
| `density` | 单位面积数量（归一化） | 数值 `0`–`1` | — |
| `min_distance` | 最小间距（归一化） | 数值 | — |
| `domain` | 散布域 | 枚举 6 值：`receptacle_surface` / `sphere` / `cylinder` / `hemisphere` / `volume` / `plane` | — |
| `edge_fade` | 边界淡出，避免贴边 | 数值 | — |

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

**投影规则**：从 `+Z` 侧沿 `-Z` 方向**正交投影**得到 2D 贴图；`2D 贴图 = 3D 网格在 Z=0 处的正交俯视切片`。**不做透视投影**。

**换算式**：

```
u_uv = s = x_geom + 0.5        // 几何横坐标 [-0.5, 0.5] → 贴图 U [0,1]
v_uv = t = y_geom             // 长轴，两边一致，V=0 为基部
```

### 5.2 逐字段降级表

| 参数 | 3D 侧表达 | 2D 侧降级 | 降级强度 |
|---|---|---|---|
| `geometry.outline_shape` / `widest_point` / `apex` / `base` | 参数域边界 | **无损**（2D 就是其投影） | 无 |
| `geometry.outline_noise` | 参数域边界 | **无损** | 无 |
| `geometry.symmetry_axis_x` / `base_asymmetry_deg` / `asymmetry_amount` | 参数域左右边界 | **无损** | 无 |
| `margin.margin_type` / `margin_depth` / `margin_frequency` / `margin_irregularity` | 边缘卷曲段 | **部分**（2D 只剩轮廓起伏） | 中 |
| `margin.margin_curl_angle_deg` | 边缘卷曲角 | **有损** → 边缘 1–3 px 明暗渐变带 | 高 |
| `venation.vein_bump_strength` | 表面微起伏 | **有损** → Normal 图的高度场（信息保留，深度丢失） | 低 |
| `venation.vein_color_mode` / `vein_color` | 网格表面色 | **无损**（Albedo 层） | 无 |
| `surface.epidermal_cell` | 表面微几何 | **有损** → Normal 通道 | 中 |
| `surface.trichome_density` / `trichome_length` | 发丝几何 | **有损** → Normal + Albedo 边缘毛 | 高 |
| `deformation.cup_shape` / `cup_depth` | z 位移（`z_outline`） | **有损** → 轮廓投影的轻微椭圆化 | 高 |
| `deformation.longitudinal_curve` | z 位移 | **有损** → 先端投影位置偏移 | 高 |
| `deformation.transverse_curl` | z 位移 | **有损** → 边缘明暗带 | 高 |
| `deformation.twist` | 绕 Y 轴扭转 | **完全不可表达**（正交俯视无扭转信息） | 不可降级 |
| `deformation.wrinkle_amount` / `wrinkle_frequency` | z 位移 | **有损** → 明暗斑驳；或用 `edge_wave_2d` 近似 | 高 |
| `deformation.thickness` | 壳体挤壳 | **有损** → 影响 SSS 与边缘暗带；`thickness` 本身不可见 | 高 |
| `deformation.edge_wave_2d` | （3D 时被忽略） | **2D 专有**：保留边缘上下起伏感 | — |
| `color.*` | 网格基色 | **无损**（Albedo 层） | 无 |
| `pattern.*` | 表面图案 | **无损**（Albedo 层） | 无 |
| `material.*` | Shader 参数 | **部分** → Roughness / SSS 通道 | 低 |

### 5.3 形变管线顺序（强制）

```
轮廓 → 边缘 → 纵向弯曲 → 横向卷曲 → 褶皱 → 厚度 → 微观
```

- 顺序**不可调换**。褶皱必须在横向卷曲**之后**（否则褶皱方向随卷曲被拉伸错位）；微观必须**最后**（否则被后续形变平滑掉）。
- 厚度（`thickness`）**不在 `z` 累加中**，而是沿法线做壳体挤出，在褶皱之后、微观之前确定内表面基面。

### 5.4 UV 一致性

| 项 | 约定 |
|---|---|
| UV 域 | `[0,1]²`（贴图坐标），几何横坐标 `x ∈ [-0.5, +0.5]` |
| UV 原点 | `(0,0)` = 贴图左下角（OpenGL 约定），`v` 向上 |
| 器官占位 | 主体居中，最大跨度占画幅 **70%**（内容边界 `0.15`–`0.85`） |
| 网格顶点 | `nu` 默认 16（横向）、`nv` 默认 32（长轴），`v = 0` 为基部、`v = 1` 为先端 |
| 镜像 UV | `uv_mode: mirrored_half` → 只存右半 `u ∈ [0, 0.5]`，左半 `u → 1 - u`；离瓣器官一律 `full` |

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

| 字段 | 默认值 | 层级 | 备注 | 典型示例（植物学锚点） |
|---|---|---|---|
| `geometry.asymmetry_amount` | `0.0` | 1 | 默认对称 |
| `geometry.face` | `adaxial` | 1 | 薄片器官必须有 |
| `geometry.uv_mode` | `full` | 1 | 离瓣器官一律 `full` |
| `geometry.orientation` | `apex_up` | 1 | 批量表内必须唯一（V-26） |
| `geometry.outline_noise.amplitude` | `0.01` | 1 | 轻微自然不规则 |
| `geometry.outline_noise.frequency` | `4` | 1 | — |
| `margin.margin_irregularity` | `0.25` | 1 | 中等不规则 |
| `venation.vein_opacity` | `0.35` | 1 | 弱可见 |
| `surface.trichome_density` | `0.0` | 1 | 默认无毛（**强度语义**，`0` = 跳过毛层） |
| `color.gradient_strength` | `0.0` | 1 | 默认纯色 |
| `color.color_variation_noise.amplitude` | `0.05` | 1 | 弱斑驳 |
| `deformation.thickness` | `0.015` | 1 | 中等薄厚 |
| `material.roughness` | `0.5` | 1 | 中性 |

### 6.4 置信度分级与强制要求

| 级别 | code | 判定标准 | 强制要求 |
|---|---|---|---|
| **A** 实测标定 | `A` | 采集台 / 标本测量直接得出 | 必须带 `evidence`，`source_type ∈ {capture_rig, measurement, herbarium_specimen}` |
| **B** 志书转写 | `B` | 志书 / Flora 文字描述转写 | 必须带 `evidence`，`source_type ∈ {flora, monograph, database}` |
| **C** 工程估计 | `C` | 依据近缘种 / 类群典型值估计 | 必须带 `estimate_basis`（`family_typical` / `congeneric` / `aesthetic_default` / …） |
| **D** 占位 | `D` | 尚未填写 | **不得进入正式产物**；渲染管线必须过滤 |

> **发布检查**：`D` 级计数必须为 0 才可发布（`00` §9.5 / V-19）。
> `ai_generated` / `artist_reference` / `community` / `engineering_estimate` / `template` 五类来源**永远不能支撑 A 或 B 级**。

---

## 7. 数据采集清单

> **本项目只建模板，不填物种数据**（`01` §1.3）。本节定义**采什么、怎么测**，不含任何物种参数值。

### 7.1 采集方法与等级

| 方法 | `source_type` | 可支撑等级 | 采集内容 | 局限 |
|---|---|---|---|---|
| **标准采集台实拍** | `capture_rig` | **A** | 统一光源 + 色卡 + 比例尺 + 阶段标注的正俯视微距照片 | 需要搭建采集台；只覆盖"可平铺"的器官 |
| **仪器实测** | `measurement` | **A** | 卡尺量长宽径、游标卡尺量器官厚、目镜测微尺量毛长 | 破坏性；需多点重复 |
| **腊叶标本扫描** | `herbarium_specimen` | **A**（限轮廓与脉序） | 扫描件的轮廓提取、脉序判读 | 标本压制会改变厚度与立体形态 |
| **志书文字** | `flora` / `monograph` | **B** | 形态描述段落（轮廓、先端、基部、边缘、脉序、毛被） | 文字转写有歧义；须写明转写规则 |
| **结构化数据库** | `database` | **B** | POWO / eFloras 的条目 | 字段常与本体系不同名，需转写 |
| **野外照片** | `photo` | C（限轮廓与比例）/ A（若有同框比例尺） | 形态参照 | 光照与角度不可控 |
| **文献量化数据** | `literature` | 视原始性 | 论文中的量测表 | 需核对测量方法 |
| **类群典型值** | `template` / `engineering_estimate` | 最高 C | 同科近缘种的典型值 | 必须带 `estimate_basis` |
| **AI 生图 / 图库参考** | `ai_generated` / `artist_reference` | 最高 C | 视觉参照 | 不得支撑 A / B；**注意与既有 SOP 黑名单 B-1…B-4 的关系** |

### 7.2 瓣片类逐字段采集清单

| 字段 | 采什么 | 怎么测 | 归一化基准 | 典型等级 | 典型示例（植物学锚点） |
|---|---|---|---|---|
| `length_width_ratio` | 瓣长 / 瓣宽 | 卡尺量瓣基→先端的**轮廓路径长**（非直线）与垂直长轴的最大跨度 | `ref_length` | A / B | **虞美人～1.1；百合～2.8；向日葵舌状瓣～3.2** |
| `outline_shape` | 轮廓形状类别 | 采集台正俯视照片 → 与基准轮廓模板比对 → 归类 | — | A（照片判读）/ B（志书转写） | **玫瑰 `obovate`；百合 `lanceolate`；栀子花 `elliptic`；秋海棠 `oblique`** |
| `widest_point` | 最宽处位置 | 照片上量最宽处距基部的距离 ÷ 瓣长 | `ref_length` | A | **卵形～0.35；倒卵形～0.65；椭圆形～0.5** |
| `apex` / `base` | 先端 / 基部形态 | 照片 + 放大镜判读；志书描述转写 | — | A / B |
| `symmetry` / `asymmetry_amount` | 对称性 | 左右轮廓叠加比对；不对称量 = 左右边界横向差的均值 ÷ 半宽 | `ref_length` | A |
| `outline_noise.amplitude` | 轮廓自然不规则度 | 提取轮廓后，对理想基准轮廓做最小二乘拟合，残差 RMS ÷ 半宽 | `ref_length` | A |
| `margin_type` | 边缘类型 | 放大镜 / 显微判读边缘形态 | — | A / B | **栀子花 `entire`；月季 `serrulate`；蜀葵 `undulate`；虞美人 `ruffled`** |
| `margin_depth` | 齿深 | 齿尖到齿谷的垂直距离 ÷ 局部半宽 | `ref_length` | A | **全缘 = 0；浅锯齿 0.03–0.08；深裂 > 0.15** |
| `margin_frequency` | 齿数 / 周期数 | 沿轮廓一周数齿 | 沿轮廓一周 | A | **细锯齿高频；大波浪低频** |
| `margin_curl_angle_deg` | 边缘卷曲角 | 采集台**侧视**照片量边缘与主平面的夹角 | 度 | A | **木槿 `involute` 小角度；反卷品种大角度** |
| `venation` | 脉序类型 | 透光观察 / 显微判读 | — | A / B | — |
| `midrib_count` / `secondary_vein_count` | 主脉 / 侧脉数 | 透光计数 | — | A |
| `secondary_vein_angle_deg` | 侧脉夹角 | 照片上量侧脉与中脉的夹角 | 度 | A | — |
| `vein_width` | 脉宽 | 显微测微尺量主脉宽 ÷ 瓣宽 | `ref_length` | A | — |
| `vein_color_mode` | 脉色关系 | 采集台照片比色（脉 vs 瓣面） | — | A / B | — |
| `epidermal_cell` | 表皮细胞类型 | 显微（撕取表皮或反射光） | — | A / B | — |
| `surface_quality` | 质感大类 | 反射光 / 透射光判读 | — | A / B | — |
| `trichome_density` | 毛密度 | 显微视野内毛的根数 / 面积，归一化 | 单位面积 | A | — |
| `trichome_length` | 毛长 | 显微测微尺量毛长 ÷ 器官长 | `ref_length` | A | — |
| `base_color` | 基色 | 采集台照片 + 标准色卡校正（转 HSL 或线性 RGB） | — | A | — |
| `gradient_axis` / `gradient_strength` | 渐变方向 / 幅度 | 沿长轴取多点色样，量 HSL 变化率 | — | A |
| `pattern_type` / `pattern_position` | 图案类型 / 位置 | 判读 + 沿长轴定位 | — | A / B |
| `spot_count` / `spot_size` | 斑点数量 / 大小 | 提取图案连通域计数与量径 | `ref_length` | A |
| `cup_shape` / `cup_depth` | 弯曲形态 / 深度 | 侧视照片量先端相对基部的高度差 ÷ 瓣长 | `ref_length` | A |
| `longitudinal_curve` | 纵向弯曲 | 侧视照片量先端相对基部的 z 偏移 ÷ 瓣长 | `ref_length` | A | — |
| `thickness` | 厚度 | 卡尺量瓣中部厚度 ÷ 瓣长 | `ref_length` | A | — |
| `twist` | 扭转量 | 侧视 + 标记先端方位，量绕长轴的累计旋转 | 度 | A | — |
| `roughness` | 粗糙度 | 反射光高光形态判读 + 标准球比对 | — | A / C | — |
| `sss_strength` | 散射强度 | 透射光照片量背光区的亮度衰减 | — | A | — |

### 7.3 花部非瓣片器官采集清单

| 器官 | 采什么 | 怎么测 | 典型等级 |
|---|---|---|---|
| `stamen` | 花丝长 / 药长比 | 显微测微尺分别量花丝可见段与花药长 | A | — |
| `filament` | 丝径、弯曲度 | 卡尺量丝径；侧视照片量曲率 | A | — |
| `anther` | 药长 / 宽、形状、着生方式 | 解剖镜观察 + 显微量测 | A | — |
| `anther` | 开裂方式与花粉量 | 成熟期观察开裂缝走向；花粉团判读 | A / B | — |
| `ovary` | 子房形状 / 高 / 宽 / 室数 | 解剖镜观察外形；横切计数室数 | A | — |
| `style` | 柱长、柱径、分裂数 | 解剖镜量测 | A | — |
| `stigma` | 柱头形态与乳突 | 解剖镜 / 显微观察（宏观形态，不测显微细节） | A / B | — |
| `receptacle` | 花托形状 / 径 | 解剖镜量测 | A | — |
| `pedicel` | 花梗长 / 径 | 卡尺量测 | A | — |
| `corolla_tube` | 筒长 / 筒径 / 裂片数 | 解剖镜量测 | A | — |
| `bud` | 蕾形、苞片层数与旋角 | 采集台照片 + 解剖镜 | A | — |
| `flower` | 对称性、轮数、轮排列 | 判读 + 计数 | A / B | — |
| `inflorescence` | 类型、单元数、轴长、开放顺序 | 判读 + 计数 + 量测 | A / B | — |

### 7.4 自建标准采集台（最小配置）

| 项 | 要求 |
|---|---|
| 光源 | 均匀柔和漫射光（不用单侧硬光 / 舞台光 / 轮廓光） |
| 背景 | 纯黑 `#000000`（Class-A）或中性灰 `#ececec`（Class-B） |
| 参照物 | 标准色卡 + 毫米比例尺（与器官同框） |
| 视角 | 正俯视，无透视倾斜 / 俯仰 / 侧转；**背面资产单独一批**，文件名后缀 `_ab` |
| 朝向 | 全部统一（`00` §9.3 逐器官表） |
| 分辨率 | 2048×2048（N×N 网格等比放大，格子边数不变形） |
| 尺寸控制 | 等距网格，每格居中一片，大小相近、互不重叠，格间纯黑间隔 |
| 禁止 | 文字、编号、标签、水印、品牌标识；卡通化 / 奇幻配色 / 虚构植物 |

> **单瓣贴图的硬约束（既有 SOP 经验）**：瓣基必须**干净**，不得残留绿色管状组织。生成侧对应 `attachment.fusion_depth` 与 `attachment.throat_length` 的过渡段**不进入** Class-A 贴图。

---

## 8. 术语映射（taxonomy §8 摘录）

> **来源**：`01-organ-taxonomy.md` §8 术语映射表（148 条，全项目枚举的权威语义来源）。
> 本节只摘本器官相关条目。**任何枚举值必须能在 §8 找到条目**（T-01）。

### 8.1 轮廓形状（§8.1，瓣片类取子集）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 卵形 | ovate | `geometry.outline_shape: ovate` | 最宽处偏基部 |
| 倒卵形 | obovate | `geometry.outline_shape: obovate` | 最宽处偏先端 |
| 披针形 | lanceolate | `geometry.outline_shape: lanceolate` | 长宽比 3–8，渐尖 |
| 倒披针形 | oblanceolate | `geometry.outline_shape: oblanceolate` | 倒披针 |
| 椭圆形 | elliptic | `geometry.outline_shape: elliptic` | 最宽处居中 |
| 圆形 | orbicular | `geometry.outline_shape: orbicular` | 长宽比 ≈ 1 |
| 匙形 | spatulate | `geometry.outline_shape: spatulate` | 先端圆、基部渐狭 |
| 舌状 | ligulate | `geometry.outline_shape: ligulate` | 长条、先端 3 齿等 |
| 心形 | cordate | `geometry.outline_shape: cordate` | 基部凹入 |
| 斜卵形 | oblique | `geometry.outline_shape: oblique` | 不对称 |

### 8.2 先端（§8.2）

| 中文术语 | English | code | 备注 |
|---|---|---|---|
| 钝圆 | obtuse | `geometry.apex: obtuse` | — |
| 圆形 | rounded | `geometry.apex: rounded` | — |
| 急尖 | acute | `geometry.apex: acute` | — |
| 渐尖 | acuminate | `geometry.apex: acuminate` | — |
| 尾状 | caudate | `geometry.apex: caudate` | 延伸成尾 |
| 骤尖 | cuspidate | `geometry.apex: cuspidate` | — |
| 短凸尖 | mucronate | `geometry.apex: mucronate` | 先端具短尖 |
| 微凹 | emarginate | `geometry.apex: emarginate` | — |
| 微缺 | retuse | `geometry.apex: retuse` | 浅凹 |
| 截形 | truncate | `geometry.apex: truncate` | 平截 |
| 倒心形 | obcordate | `geometry.apex: obcordate` | — |
| 三浅齿 | tridentate | `geometry.apex: tridentate` | 菊科舌片典型 |
| 二裂 | bifid | `geometry.apex: bifid` | — |
| 流苏状 | fimbriate | `geometry.apex: fimbriate` | 细丝分裂 |
| 啮蚀状 | erose | `geometry.apex: erose` | 边缘细齿蚀状 |

### 8.3 基部（§8.3）

| 中文术语 | English | code | 备注 |
|---|---|---|---|
| 楔形 | cuneate | `geometry.base: cuneate` | — |
| 圆形 | rounded | `geometry.base: rounded` | — |
| 心形 | cordate | `geometry.base: cordate` | — |
| 截形 | truncate | `geometry.base: truncate` | — |
| 偏斜 | oblique | `geometry.base: oblique` | — |
| 渐狭 | attenuate | `geometry.base: attenuate` | — |
| 爪状 | clawed | `geometry.base: clawed` | 具狭长爪 |
| 耳状 | auriculate | `geometry.base: auriculate` | 基部两耳 |
| 戟形 | hastate | `geometry.base: hastate` | — |
| 箭形 | sagittate | `geometry.base: sagittate` | — |
| 渐尖 | acuminate | `geometry.base: acuminate` | — |
| 盾形 | peltate | `geometry.base: peltate` | 全叶着生 |
| 兜状 | cucullate | `geometry.base: cucullate` | 呈勺状兜起 |

### 8.4 边缘（§8.4）

| 中文术语 | English | code | 备注 |
|---|---|---|---|
| 全缘 | entire | `margin.margin_type: entire` | — |
| 锯齿 | serrate | `margin.margin_type: serrate` | 齿尖朝向先端 |
| 细锯齿 | serrulate | `margin.margin_type: serrulate` | — |
| 圆齿 | crenate | `margin.margin_type: crenate` | — |
| 钝齿 | crenulate | `margin.margin_type: crenulate` | — |
| 牙齿状 | dentate | `margin.margin_type: dentate` | — |
| 波形 | undulate | `margin.margin_type: undulate` | — |
| 皱波 | crisped | `margin.margin_type: crisped` | 深皱 |
| 微波 | sinuolate | `margin.margin_type: sinuolate` | — |
| 内卷 | involute | `margin.margin_type: involute` | 边缘向背面卷（角度为负） |
| 反卷 | revolute | `margin.margin_type: revolute` | 边缘向正面卷（角度为正） |
| 浅裂 | lobed | `margin.margin_type: lobed` | — |
| 深裂 | cleft | `margin.margin_type: cleft` | — |
| 全裂 | parted | `margin.margin_type: parted` | — |
| 撕裂状 | lacerate | `margin.margin_type: lacerate` | — |
| 流苏 | fimbriate | `margin.margin_type: fimbriate` | — |
| 微皱 | ruffled | `margin.margin_type: ruffled` | — |
| 具腺毛 | glandular | `margin.margin_type: glandular` | 边缘有腺毛 |

### 8.5 脉序（§8.5，瓣片类取 6 值子集）

| 中文术语 | English | code | 备注 |
|---|---|---|---|
| 平行脉 | parallel | `venation.venation: parallel` | 单子叶类 |
| 羽状脉 | pinnate | `venation.venation: pinnate` | 单侧脉 |
| 掌状脉 | palmate | `venation.venation: palmate` | — |
| 放射脉 | radiate | `venation.venation: radiate` | — |
| 纵向粗脉 | longitudinal | `venation.venation: longitudinal` | — |
| 隐脉 | invisible | `venation.venation: invisible` | — |
| 中脉 | midrib | `venation.midrib_count` | 数量 |
| 侧脉 | lateral vein | `venation.secondary_vein_count` | 数量 |

> `reticulate` / `triplinerved` / `pinnatifid` / `palmatifid` / `brochidodromous` / `eucamptodromous` 为**叶片新增**条目，见 `docs/20-leaf.md` §8。

### 8.6 毛被与表面（§8.6）

| 中文术语 | English | code | 备注 |
|---|---|---|---|
| 无毛 | glabrous | `surface.trichome_density: 0` | — |
| 被毛 | pubescent | `surface.trichome_density > 0` | — |
| 柔毛 | villous | `surface.trichome_type: villous` | 长软毛 |
| 绒毛 | tomentose | `surface.trichome_type: tomentose` | 密毡毛 |
| 腺毛 | glandular_hairy | `surface.trichome_type: glandular_hairy` | — |
| 糙毛 | hispid | `surface.trichome_type: hispid` | 硬毛 |
| 星状毛 | stellate | `surface.trichome_type: stellate` | — |
| 鳞片 | lepidote | `surface.trichome_type: lepidote` | — |
| 无毛被 | glabrous | `surface.surface_quality: smooth` | — |
| 蜡质 | waxy | `surface.surface_quality: waxy` | — |
| 光泽 | glossy | `surface.surface_quality: glossy` | — |
| 绒面 | velvety | `surface.surface_quality: velvety` | — |
| 肉质 | succulent | `surface.surface_quality: succulent` | — |
| 薄膜质 | thin_membranous | `surface.surface_quality: thin_membranous` | — |
| 半透明 | translucent | `surface.surface_quality: translucent` | — |
| 皱质 | wrinkled | `surface.surface_quality: wrinkled` | — |

### 8.7 花被与花器官排列（§8.10）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 花被片 | tepal | `species.organ_code: tepal` | — |
| 萼片 | sepal | `species.organ_code: sepal` | — |
| 花瓣 | petal | `species.organ_code: petal` | — |
| 舌片 | ligule | `species.organ_code: ligule` | — |
| 小花 | floret | `species.organ_code: floret` | — |
| 苞片 | bract | `species.organ_code: bract` | — |
| 总苞片 | involucre | `attachment.bract_position: involucre` | — |
| 小苞片 | subtend bract | `attachment.bract_position: subtend` | — |
| 雄蕊 | stamen | `species.organ_code: stamen` | — |
| 花丝 | filament | `species.organ_code: filament` | — |
| 花药 | anther | `species.organ_code: anther` | — |
| 心皮 | carpel | `species.organ_code: carpel` | — |
| 子房 | ovary | `species.organ_code: ovary` | — |
| 花柱 | style | `species.organ_code: style` | — |
| 柱头 | stigma | `species.organ_code: stigma` | — |
| 花托 | receptacle | `species.organ_code: receptacle` | — |
| 花梗 | pedicel | `species.organ_code: pedicel` | — |
| 辐射对称 | actinomorphic | `symmetry: actinomorphic` | — |
| 两侧对称 | zygomorphic | `symmetry: zygomorphic` | — |
| 离瓣 | polypetalous | `fusion_mode: polypetalous` | **新增** |
| 合瓣 | sympetalous | `fusion_mode: sympetalous` | **新增** |
| 离萼 | polysepalous | `fusion_mode: polysepalous` | **新增** |
| 合萼 | gamosepalous | `fusion_mode: gamosepalous` | **新增** |
| 旗瓣 | standard | `petal_role: standard` | **新增**（蝶形花） |
| 翼瓣 | wing | `petal_role: wing` | **新增**（蝶形花） |
| 龙骨瓣 | keel | `petal_role: keel` | **新增**（蝶形花） |
| 唇瓣 | lip | `petal_role: lip` | **新增**（唇形花） |

### 8.8 着生模式（`01` §5.5）

| code | 中文 | 适用 | 说明 |
|---|---|---|---|
| `radial_ring` | 辐射轮生 | 花被、雄蕊 | 绕轴等角分布 | — |
| `whorl` | 轮生 | 叶、花被 | 每一轮一层 | — |
| `alternate` | 互生 | 叶 | 茎上逐个交错 | — |
| `opposite` | 对生 | 叶 | 同一节上成对 | — |
| `decussate` | 交互对生 | 叶 | 对生且相邻轮旋转 90° | — |
| `basal` | 基生 | 叶 | 全部从基部丛生 | — |
| `terminal` | 顶生 | 花序 | 枝顶 | — |
| `axillary` | 腋生 | 花序 | 叶腋 | — |
| `pedicel_cluster` | 花梗簇 | 花序 | 小花簇集 | — |
| `capitulum` | 头状 | 头状花序 | 小花密集成盘 | — |
| `sheathing` | 鞘状 | 苞片 / 叶 | 基部抱茎 | — |
| `adnate` | 贴生 | 苞片 | 与茎表面贴合 | — |
| `connate` | 合生 | 花被轮 | 同轮器官彼此连合 | — |
| `superposed` | 重叠 | 苞片 | 一层压一层 | — |

### 8.9 本文档引入的术语（不在 `01` §8，需 architect 补入）

> **schema v1.0 状态**：下列词表**已全部建好并落 schema**，现在只剩「把术语补进 `01-organ-taxonomy.md` §8」这一步（按 `00` §12.1 的变更流程）。

| 本文档用到的术语 | code | 词表状态 | `01` §8 收录 |
|---|---|---|---|
| 花药形状 | `anther_shape` | ✅ 已建 | ⏳ 待补 |
| 花药着生方式 | `anther_position` | ✅ 已建 | ⏳ 待补 |
| 花药开裂方式 | `pollen_release_mode` | ✅ 已建 | ⏳ 待补 |
| 花粉层纹理 | `pollen_texture` | ✅ 已建 | ⏳ 待补 |
| 花粉有无 | `pollen_presence` | ✅ 已建 | ⏳ 待补 |
| 子房形状 | `ovary_shape` | ✅ 已建 | ⏳ 待补 |
| 胎座类型 | `placenta_type` | ✅ 已建 | ⏳ 待补 |
| 柱头形态 | `stigma_shape` | ✅ 已建 | ⏳ 待补 |
| 柱头位置 | `stigma_position` | ✅ 已建 | ⏳ 待补 |
| 子房位置 | `ovary_position` | ✅ 已建 | ⏳ 待补 |
| 心皮合生程度 | `carpel_fusion` | ✅ 已建 | ⏳ 待补 |
| 花冠筒形状 | `tube_shape` | ✅ 已建 | ⏳ 待补 |
| 钟形（倒锥） | `campanulate` | ✅ 已入 `cup_shape`（9 值） | ⏳ 待补 |
| 辐射 / 两侧对称 | `actinomorphic` / `zygomorphic` | ✅ 已入 `symmetry`（5 值） | ✅ 已在 §8.10 |
| 花蕾形状 | `bud_shape` | ⏳ **词表待建** | ⏳ 待补 |
| 花程式 | `floral_formula` | ⏳ **词表待建** | ⏳ 待补 |
| 花托形状 | `receptacle_shape` | ⏳ **词表待建** | ⏳ 待补 |
| 花托 / 花梗表面纹理 | `receptacle_surface_texture` / `pedicel_surface_texture` | ⏳ **词表待建** | ⏳ 待补 |
| 柱头表面 | `stigma_surface` | ⏳ **词表待建** | ⏳ 待补 |
| 花梗朝向 | `pedicel_orientation` | ⏳ **词表待建** | ⏳ 待补 |

## 9. 与既有内容的对接

### 9.1 与既有 petal v0.4 的对接

| 既有资产 | 本体系位置 | 迁移动作 |
|---|---|---|
| `petal-procedural-parameter-system.md` v0.4 §3–§10 | §3.1.1–§3.1.8 | **零改动**；新增字段均为可选 |
| `petal-parameter-schema.json` v0.1 | `schemas/petal.schema.json` | 已由 TF3 升级为 v1.0，保留全部原字段与原区间 |
| `species-parameter-cards.json`（9 张真实示范卡） | `templates/petal.template.json` 等 | 迁移只补 `meta` / `organ_code` / `face` / `uv_mode`（`00` §11.5）；**9/9 已通过回归**（`schemas/README.md` §2.3） |
| `petal-texture-production-standard.md` v1.2 §1 硬规格 | `00` §9.1 | 完全继承（画幅 / 布局 / 视角 / 朝向 / 背景 / 光线 / 主体 / 文字 / 风格 / 色彩） |
| 同上 §1.1 单片 vs 整株区分 | `00` §9.2 | Class-A（单器官，纯黑底）/ Class-B（组合体，中性灰底） |
| 同上 §2.3 黑名单 B-1…B-4 | `01` §10.3 | 转化为**结构性建模限制**：小瓣聚生 → `petal` + `stamen` 单片建模；多瓣聚拢 → `petal` + `flower` 装配；合瓣长筒 → 裂片作 `petal`（剥离花冠筒）+ `corolla_tube` 独立建模 |

### 9.2 与 TF3（JSON Schema）的对接

| 本文档内容 | schema 落点 | 状态 |
|---|---|---|
| §3.1.1–§3.1.8 的瓣片类 8 模块 | `schemas/petal.schema.json#/$defs/lamina_*` | **已落** |
| §3.2.1 通用 `attachment` 8 字段 | `$defs/lamina_attachment` | **已落** |
| §3.2.2 分类专有 7 字段 | `$defs/lamina_attachment` | **已入 schema v1.0**（13 字段，含 `whorl_index` / `whorl_count` / `whorl_arrangement` / `opening_degree` / `ovary_position` / `placenta_type` / `pollen_presence`） |
| §3.3 雄蕊群 | `stamen.schema.json` / `filament.schema.json` / `anther.schema.json` | **已入 schema v1.0** |
| §3.4 雌蕊群 | `carpel.schema.json` / `ovary.schema.json` / `style.schema.json` / `stigma.schema.json` | **已入 schema v1.0** |
| §3.5.1 花托 / 花梗 | `receptacle.schema.json` / `pedicel.schema.json` | **已入 schema v1.0** |
| §3.5.2 花冠筒 | `corolla_tube.schema.json` | **已入 schema v1.0** |
| §3.5.3 花蕾 | `bud.schema.json` | **已入 schema v1.0** |
| §3.6 整朵花 | `flower.schema.json` | **已入 schema v1.0** |
| §3.7 花序 | `schemas/inflorescence.schema.json` | **已落**（字段基本齐备） |
| §8.9 新术语 | `schemas/enums/*.json` | **已入词表**（需 architect 先入 `01` §8） |

### 9.3 与 TF4（数据库 / 模板）的对接

| 对象 | 落点 | 键 |
|---|---|---|
| 瓣片类参数档案 | `templates/{petal,sepal,bract,ligule,floret,tepal}.template.json` | `organ_code` |
| 分类专有字段 | `attachment` 表的 JSONB 列（或行表 `whorl_index`） | `field` 路径 |
| 装配档案 | 装配表：6 类接口参数 + `whorls` JSONB | `parent.instance_id` + `child.organ_code` |
| 枚举词表 | 查找表 + CHECK 约束 | 89 个词表文件 |
| 置信度 | 独立列 | `confidence` |
| 证据 | 独立表 | `field` 路径 + 外键 |

### 9.4 本文档的 TODO 清单（待入 schema / 待入词表）

> **这是给 TF3 / architect 的对齐清单。** 全部条目当前在 `schemas/` 中**不存在**，不得当作既有字段使用。

#### A. 待入 schema（字段）

> **状态更新（schema v1.0）**：下列 A-1 ~ A-20 **全部已落入 schema**，不再是 TODO。本表改为「**已落 schema 清单**」，供 TF3 / TF4 对照与回归。

| # | 字段路径 | 所属 | 优先级 | 依据 | schema 状态 |
|---|---|---|---|---|---|
| A-1 | `attachment.whorl_index` | 瓣片类 | **高** | `01` §4.7 + §5.6（`whorls` 数组必须连续，A-04） | ✅ `lamina_attachment` |
| A-2 | `attachment.petal_role` | `petal` | 中 | `01` §4.7 + §8.10 | ✅ `lamina_attachment` |
| A-3 | `attachment.fusion_mode` | `petal` / `sepal` | 中 | `01` §4.7 + §8.10 | ✅ `lamina_attachment` |
| A-4 | `attachment.fusion_depth` | `sepal` | **高** | `01` §4.3 / §4.7 | ✅ `lamina_attachment` |
| A-5 | `attachment.throat_length` | `ligule` | **高** | `01` §4.3 / §4.7 | ✅ `lamina_attachment` |
| A-6 | `attachment.rays_count` | `floret` | 中 | `01` §4.7 | ✅ `lamina_attachment` |
| A-7 | `attachment.bract_position` | `bract` | 中 | `01` §4.7 | ✅ `lamina_attachment` |
| A-8 | `assembly.whorls[]` | `flower` / 瓣片类 | **高** | `01` §5.6 | ✅ 各器官 schema 的 `assembly.whorls` |
| A-9 | `symmetry` 扩到 5 值 | `flower` | **高** | `01` §8.10 + `00` §2.4.3 | ✅ 各器官 schema 的 `geometry.symmetry` |
| A-10 | `filament_length` / `filament_diameter` / `filament_curvature` / `filament_curvature_direction_deg` | `stamen` / `filament` | **高** | `00` §8.2 | ✅ `stamen.schema.json` / `filament.schema.json` |
| A-11 | `anther_length` / `anther_width` / `anther_shape` / `anther_position` / `dehiscence_mode` / `pollen_presence` / `pollen_color` / `pollen_texture` / `dehiscent_stage` | `stamen` / `anther` | **高** | `00` §8.2 | ✅ `stamen.schema.json` / `anther.schema.json` |
| A-12 | `ovary_shape` / `ovary_length` / `ovary_width` / `ovary_position` / `locule_count` / `placenta_type` / `carpel_count` / `carpel_fusion` | `ovary` / `carpel` | **高** | `00` §8.2 | ✅ `ovary.schema.json` / `carpel.schema.json` |
| A-13 | `style_length` / `style_split_count` / `style_diameter` | `style` | **高** | `00` §8.2 | ✅ `style.schema.json` |
| A-14 | `stigma_shape` / `stigma_papillae` / `stigma_position` | `stigma` | **高** | `00` §8.2 | ✅ `stigma.schema.json` |
| A-15 | `tube_length` / `tube_base_diameter` / `tube_apex_diameter` / `tube_shape` / `lobe_attachment_count` / `tube_spiral_angle_deg` | `corolla_tube` | 中 | `01` §3.2 | ✅ `corolla_tube.schema.json` |
| A-16 | `imbricate_count` / `imbricate_angle_deg` / `opening_degree` | `bud` | 中 | `01` §3.2 | ✅ `bud.schema.json`（`opening_degree` 另见 `lamina_attachment`） |
| A-17 | `whorl_count` / `whorl_arrangement` / `flower_diameter_ratio` / `flower_height` | `flower` | 中 | `01` §3.2 | ✅ `flower.schema.json` |
| A-18 | `color.filament_color` / `color.anther_color` / `color.ovary_color` / `color.style_color` / `color.stigma_color` | 雄蕊 / 雌蕊 | 中 | 各段需要独立色 | ✅ 各器官 schema |
| A-19 | `receptacle_shape` / `receptacle_diameter` / `receptacle_height` | `receptacle` / `flower` | 低 | 花托是独立器官 | ✅ `receptacle.schema.json` / `flower.schema.json` |
| A-20 | `pedicel_length` / `pedicel_diameter` / `pedicel_curvature` / `pedicel_orientation` | `pedicel` | 低 | 花梗是独立器官 | ✅ `pedicel.schema.json` |

**当前仍为 TODO 的字段（本器官）**：**无**。所有原 A-* 条目均已落地。

**新增 TODO（本轮 TF3 落 schema 时产生，需 architect 补 `01` §8）**：

| # | 字段 | 所属 | 说明 |
|---|---|---|---|
| A-21 | `geometry.bud_shape` | `bud` | 枚举 5 值 `ovoid` / `ellipsoid` / `acute_ovoid` / `globose` / `fusiform`；**词表未建** |
| A-22 | `geometry.receptacle_shape` | `receptacle` / `flower` | 枚举 4 值 `flat` / `convex` / `concave` / `columnar`；**词表未建** |
| A-23 | `geometry.floral_formula` | `flower` | 枚举 8 值；**词表未建** |
| A-24 | `surface.receptacle_surface_texture` | `receptacle` | 枚举 7 值；**词表未建** |
| A-25 | `surface.pedicel_surface_texture` | `pedicel` | 枚举 6 值；**词表未建** |
| A-26 | `geometry.stigma_surface` / `surface.stigma_surface` | `stigma` | 枚举 6 值 `smooth` / `granular` / `viscid` / `papillose` / `wrinkled` / `lamellate`；**词表未建** |
| A-27 | `geometry.pedicel_orientation` | `pedicel` | 枚举 5 值 `erect` / `ascending` / `horizontal` / `deflexed` / `nodding`；**词表未建** |

#### B. 待入词表（枚举值）

> **状态更新（schema v1.0）**：B-1 ~ B-9 的词表**已建**并落 schema；剩余的是「**词表已建但 `01` §8 术语映射表尚未收录**」与「**词表状态仍为 `pending_01`**」两类。

| # | 词表 | 值 | 状态 |
|---|---|---|---|
| B-1 | `anther_shape` | `globose` / `ovoid` / `elongate` / `sagittate` / `reniform` / `bilobed` | ✅ 词表已建；**待入 `01` §8** |
| B-2 | `anther_position` | `basifixed` / `versatile` / `dorsifixed` | ✅ 词表已建；**待入 `01` §8** |
| B-3 | `pollen_release_mode`（花药开裂） | `poricidal` / `longitudinal` / `transverse` / `apical` / `circumscissile` | ✅ 词表已建（`stamen.dehiscence_mode` / `anther.anther_dehiscence`）；**待入 `01` §8**。与果实 `fruit_dehiscence` 独立 |
| B-4 | `pollen_texture` | `granular` / `smooth` | ✅ 词表已建；**待入 `01` §8** |
| B-5 | `ovary_shape` | `globose` / `ovoid` / `ellipsoid` / `cylindrical` / `linear` / `lobed` / `flattened` | ✅ 词表已建；**待入 `01` §8** |
| B-6 | `placenta_type` | `marginal` / `axile` / `parietal` / `free` / `basal` / `superficial` | ✅ 词表已建；**待入 `01` §8** |
| B-7 | `stigma_shape` | `capitate` / `globose` / `clavate` / `oblique` / `peltate` / `branched` / `lamellate` / `cleft` / `partite` / `stellate` | ✅ 词表已建；**待入 `01` §8** |
| B-8 | `stigma_position` | `terminal` / `lateral` / `subterminal` | ✅ 词表已建；**待入 `01` §8** |
| B-9 | `ovary_position` | `superior` / `inferior` / `half_inferior` | ✅ 词表已建（新建）；**待入 `01` §8** |
| B-10 | `carpel_fusion` | `free` / `connate` / `apocarpous` | ✅ 词表已建；**待入 `01` §8** |
| B-11 | `tube_shape` | `cylindrical` / `funnel` / `campanulate` / `urceolate` / `hypanthium` / `tubular` | ✅ 词表已建；**待入 `01` §8** |
| B-12 | `cup_shape` 追加 `campanulate` 等 | `campanulate` / `folded` / `reflexed` / `involute` / `conduplicate` | ✅ **已扩到 9 值**（`00` 附录 A 的 `campanulate` 已落实） |
| B-13 | `symmetry` 追加 `actinomorphic` / `zygomorphic` | — | ✅ **已扩到 5 值**（各器官 schema 的 `geometry.symmetry`）；词表 `symmetry` 本身仍是 3 值 → **仍需统一** |
| B-14 | `floret_type` | `ray` / `disc` / `ligulate` / `pistillate` / `staminate` | ⏳ 词表已建但状态仍为 `pending_01` → **待 architect 确认** |
| B-15 | `receptacle_shape` | `flat` / `convex` / `concave` / `columnar` | ✅ 已从自由字符串转枚举；**词表文件未建** → 待建 |
| B-16 | `pollen_presence` | `absent` / `present` / `sterile` | ✅ 词表已建（新建）；**待入 `01` §8** |
| B-17 | `bud_shape` / `floral_formula` / `receptacle_surface_texture` / `pedicel_surface_texture` / `stigma_surface` / `pedicel_orientation` | 见 A-21 ~ A-27 | ⏳ **词表文件未建** → 待 TF3 建 |

### 9.5 稳定引用编号（供 TF3 / TF4 交叉引用）

| 编号 | 含义 |
|---|---|
| **§3.1.1**–**§3.1.8** | 瓣片类 A–H 八模块参数表 |
| **§3.1.9** | 与既有 petal v0.4 §3–§10 的逐节对照（零改动声明） |
| **§3.2.2** | 瓣片类分类专有字段（`attachment`） |
| **§3.3** / **§3.4** | 雄蕊群 / 雌蕊群参数表 |
| **§3.5** | 花托 / 花梗 / 花冠筒 / 花蕾参数表 |
| **§3.6** / **§3.7** | 整朵花 / 花序参数表 |
| **表 10-1** | 器官 code 与建模级别 |
| **表 10-2** | 模块适用性 |
| **表 10-3** | 坐标系与原点 |
| **表 10-4** | 朝向与正背面 |
| **表 10-5** | 瓣片类八模块 |
| **表 10-6** | 非瓣片器官模块构成 |
| **表 10-7** | 装配接口参数 |
| **表 10-8** | 通用 `attachment` 字段 |
| **表 10-9** | 分类专有字段 |
| **表 10-10** | 雄蕊几何 |
| **表 10-11** | 雌蕊几何 |
| **表 10-12** | 花托 / 花梗 |
| **表 10-13** | 花冠筒 |
| **表 10-14** | 花蕾 |
| **表 10-15** | 整朵花 |
| **表 10-16** | 花序 |
| **表 10-17** | 生成流程阶段 |
| **表 10-18** | 输出通道 |
| **表 10-19** | 散布分布算法 |
| **表 10-20** | 逐字段降级表 |
| **表 10-21** | schema default 清单 |
| **表 10-22** | 采集方法与等级 |
| **表 10-23** | 瓣片类逐字段采集清单 |
| **表 10-24** | 花部非瓣片器官采集清单 |
| **表 10-25** | 采集台配置 |
| **表 10-26** | 术语映射（本器官相关） |
| **表 10-27** | 与既有 petal v0.4 的对接 |
| **表 10-28** | 与 TF3 的对接 |
| **表 10-29** | 与 TF4 的对接 |
| **表 10-30** | TODO 清单 · 待入 schema |
| **表 10-31** | TODO 清单 · 待入词表 |

---

## 附录 · 参数数量统计（本器官）

| 分组 | 字段数 |
|---|---|
| 瓣片类 A–H（8 模块） | **89** |
| 通用 `attachment` | 8 |
| 分类专有 `attachment` | 7 |
| 通用 `assembly` | 12 |
| 通用 `meta` | 12 |
| 通用 `species` | 12 |
| 通用 `absolute` | 5 |
| 雄蕊群（`stamen` / `filament` / `anther`） | 33 |
| 雌蕊群（`carpel` / `ovary` / `style` / `stigma`） | 22 |
| 花托 / 花梗 | 15 |
| 花冠筒 | 15 |
| 花蕾 | 13 |
| 整朵花 | 12 |
| 花序 | 26 |
| **本器官合计（去重后按档案路径计）** | **约 269** |

> 统计口径：按「档案字段路径」计（同一字段在多个 code 下出现只算一次）。瓣片类 89 字段由 `petal.schema.json#/$defs/lamina_*` 的 8 个模块求和得出。

---

**—— 文档结束 ——**

*本文档为 TF2 交付物。字段名与枚举值以 `schemas/` 实际内容为准；本文标「已入 schema v1.0 / 已入词表」的条目已在 `schemas/` 中落地实现，可直接引用；后续变更走 `docs/00-meta-conventions.md` §15 流程。*

### 3.1.9 轮间自适应（枚数 × 轮数 ⇒ 逐轮参数，2026-11-06 振东要求）

> 「增加花瓣数、轮数，不同轮之间能够按照植物学形态以自然的方法计算出应该有的情况；
>   根据植物学对花瓣轮数、花瓣多少，他们之间应该呈现什么样的规律，做一个自适应算法。」

**做什么**：花朵 tab 只保留「每轮枚数 n、轮数 w」两个自由量；**逐轮**的
错位角 / 缩放 / 张开角 / 着生高度 / 叠压全部由植物学规则派生（`engine/flower/whorl_rules.py`）。
开关：`flower.geometry.whorl_auto`（默认 **true**）；关掉后回到手动 `whorl_*` 滑杆。
适用性由引擎 `applicable_params()` 声明（自适应开 ⇒ 4 个手动轮间滑杆判「不适用」）。

#### 植物学规则（本模块唯一事实源）

| 规则 | 内容 | 数据层系数 |
|---|---|---|
| 基数 merosity | 每轮枚数 n 常见 3（单子叶）/4/5（双子叶） | — |
| 总枚数 | N = n × w（被子植物常见 3,4,5,6,8,10,12） | — |
| **轮间互生** | 内轮与外轮**交错半个扇区** ⇒ 错位角 = 180°/n（奇偶轮交替） | `whorl_auto_angle_half`(0.5) |
| 内轮渐小 | **预算式**：最内轮 s_min = max(0.55, 1−0.08×(w−1))，各轮几何衰减到 s_min（w=20 也不会缩成一点） | `whorl_auto_scale_drop`(0.08) / `_scale_floor`(0.55) |
| 外张内立 | **预算式**：总跨度 span = min(10°×(w−1), 30°)，围绕用户张开角上下分布 | `whorl_auto_tilt_step_deg`(10°) / `_tilt_span_deg`(30) |
| **着生高度** | 花被片着生在**花托面**上：总升高 rise = min(0.055×(w−1), **0.14×瓣长**) ⇒ 20 轮最内轮也只抬 0.14×瓣长（旧算法抬 1.05×瓣长 ⇒ 内部台阶「叠罗汉」） | `whorl_auto_z_step`(0.055) / `_total_rise`(**0.14**) |
| 叠压递增 | 内轮叠压更多（对 `overlap_amount` 的增益） | `whorl_auto_overlap_step`(0.22) |
| 轮数上限 | **20 轮**（`whorl_auto_max_whorls`；UI 滑杆同步 1–20） | `whorl_auto_max_whorls`(20) |

**`whorl_z_mode`（轮间着生高度分布，下拉选择）**：

| 值 | 植物学对应 | 形态 |
|---|---|---|
| `flat` | 平花托 | 各轮**同高**（无台阶，最干净） |
| `dome` | 隆起花托（默认） | 内轮渐高，smoothstep 分布 |
| `cup` | 杯状花托 | 外轮低、内轮升上杯壁（前段陡） |
| `staggered` | 交错着生 | 奇偶轮错落半步 |

**性能**：枚数 > `flower.coef.solver_max_petals`(24) 时跳过逐圈碰撞松弛（自适应布局本身不叠）
⇒ 20 轮/100 枚从 **27.8 s → 0.14 s**。
| **卷叠式** | n ≤ 4 ⇒ **valvate**（枚数少无叠压空间，contorted 会自交叠穿）；n ≥ 5 ⇒ 用户值合法就用，否则 **imbricate**；单轮不存在 contorted | `whorl_auto_n_valvate_max`(4) / `_n_contorted_min`(5) |

**卷叠式新增哨兵 `auto`**（`aestivation` 的默认值）：`auto` = 按 n/w 解析，
列表里仍可强制 valvate / imbricate / contorted / quincuncial / cochlear。

#### 实测回读（`stats.whorl_plan`，web 花朵 tab 顶部显示）

| n × w | 卷叠式 | 第1轮 | 第2轮 | 第3轮 | 第4轮 |
|---|---|---|---|---|---|
| 5 × 2 | imbricate | 错位0° 缩放1.00 张开55° | 错位36° 缩放0.92 张开45° | — | — |
| 3 × 2 | valvate | 错位0° 缩放1.00 张开5° | 错位60° 缩放0.92 张开0° | — | — |
| 5 × 4 | imbricate | 0° / 1.00 / 75° | 36° / 0.92 / 65° | 0° / 0.85 / 55° | 36° / 0.78 / 45° |

（回读字段：`angle_offset_deg` / `scale` / `tilt_deg` / `z_ratio` / `overlap_gain`；
`/api/flower-full` 把它放在 `stats.whorl_plan`，UI 直接显示数字。）

### 3.1.8 瓣尖卷曲（卷尺式）· 「纵向生长差」的新实现（2026-11-06 振东要求）

> 「纵向生长差，把它的实现改成从花瓣尖端像卷尺一样卷起来，当然不穿插；
>   1、可以设置卷曲半径，最大数值是 0.9 个花瓣长度；
>   2、可以设置卷曲程度（滑动条最大值至少可以卷 2 周）。」

**做什么**：把瓣尖那一段**卷成平面螺旋**（卷轴 = 花瓣宽度方向 X，卷面在 Y–Z 平面内），
就是卷尺收进外壳时形成的螺旋。实现：`engine/morph/curl.py::plan_curl` →
`engine/morph/build.py::build_petal_mesh` ③c 段（逐行**刚体旋转** + 脊线平移）。

#### 参数表（档案 `flower.geometry.*`；算法系数 `morph.coef.curl_*`）

| 字段 | 含义 | 取值域 | 怎么测（验收口径） |
|---|---|---|---|
| `curl_radius_ratio` | 卷曲半径 / 瓣长 | `0`–`0.9` | 生效半径 = `R_eff`（被瓣长容量自动收紧，UI/`m.curl` 回读）；上限=0.9×瓣长 |
| `curl_turns` | 卷曲程度（圈数，1 圈=360°） | `-2.5`–`2.5`（滑杆 ±2.5 圈 ≥ 2 周）；符号=卷向（正=向近轴面 +Z，负=向远轴面 −Z） | 实际圈数 `turns`（弧度积分 ÷2π），与请求值误差 ≤ 1e-3 |
| `curl_start_ratio` | 起卷位置 = 基部**平直段**占瓣长比例 | `0`–`0.9`；`0`=自动（直段 = 瓣长 − 卷所需弧长） | `straight_mm = 瓣长 − coil_mm` |
| `curl_gap_ratio` | 相邻圈**净间隙 / 瓣厚** | `0`–`1` | 螺距 `pitch = 瓣厚×(1+gap)`；相邻圈最小间距 ≥ 瓣厚 ⇒ 不穿插 |

算法系数（`schemas/_param_defaults.json`，不进 preset）：`curl_min_radius_ratio`（内芯下限/瓣厚=1.5）、
`curl_min_turns`（0.02）、`curl_entry_ratio`（曲率渐入段长度/半径=0.6）、`curl_capacity`（卷区最多占瓣长 0.98）、
`curl_flatten_ratio`（卷区截面压平比例=1.0）。

#### 三条硬性质（都是**构造性**的，不靠事后分离）

1. **弧长守恒**：脊线按弧长积分（`dy=cosθ·ds, dz=sinθ·ds`），脊线总长 == 被卷进去的材料长度
   ⇒ 只卷曲、**不拉伸**。实测：瓣长 30mm、2 圈 ⇒ 脊线弧长 29.977mm（误差 2.3e-2，0.08%）。
2. **基部固定**：未卷段曲率为 0 ⇒ `θ(0)=0, y(0)=0, z(0)=0` ⇒ 花瓣仍**平放**插进花托
   （不会出现「基部 90° 转角 / 扭着插进花心」那个老症状）。实测基部切线 **0.000°**。
3. **不穿插**（构造上保证，三条同时成立）：
   - 相邻两圈的径向间距 == 螺距 `p = 瓣厚×(1+gap) ≥ 瓣厚`；
   - 最内圈半径 `r_core = R_eff − p·N ≥ 内芯下限(1.5×瓣厚)`；
   - 螺旋自切点**单侧**向内卷 ⇒ 卷永不穿过那根切线（= 基部平直段）；
   - 卷区截面按 `curl_flatten_ratio` **压平**（真卷尺就是平带子）——压平过渡必须**完整落在起卷点之前**，
     否则外圈卷边会横向探出插进内一圈（实测 0.134mm < 瓣厚 0.35mm）。

#### 求解顺序（**圈数优先，半径是可自动收紧的上限**）

```
① 螺距 p = 瓣厚×(1+gap)；内芯下限 r_min = 1.5×瓣厚（再按截面残余起伏抬高）
② 卷区可用弧长 S = 瓣长×(1−start)×capacity
③ 给定 N 圈所需弧长 S_need = πN(2R−pN)；S_need > S ⇒ 收紧 R（**保证用户要的圈数一定拿到**）
④ r_core < r_min ⇒ 二分反解最大可行圈数（只有内芯夹死时才降圈）
⑤ 曲率渐入过渡会吃掉一点转角 ⇒ 迭代补偿，实际圈数达标（实测 2.000/2.499 圈）
```

> **口径**：`R_req` 只当**上限**用。要 2 圈就必须让小半径（30mm 瓣：2 圈 ⇒ R≤2.73mm≈0.09瓣长），
> 而 0.9×瓣长 的大半径只能出 0.18 圈（大半径=大扫弧）。`m.curl.radius_mm / turns` 回读生效值。

#### 与旧「纵向弓形」的关系

`longitudinal_growth_bias`（弓形，梁弯曲）**保留但不与卷曲叠加**：卷曲启用时 build 会**抑制**
`z_long`（`fields.py` 的 `f.z_long`）⇒ 纵向生长差只走卷曲这一条通道。
曲线模式下线 / 弓形保留的来龙去脉见 §3.1.7.1。

### 3.1.7.1 自定义曲线模式下线（2026-11-06 振东要求）

> 「去掉曲线逻辑，给我还原纵向生长差和左右生长差的功能。」

**下线原因（实测）**：
1. **基部折角**：曲线直接当轴线 z 剖面时，基部段会形成折角 ——
   郁金香曲线 `0:0, 0.0615:-0.708, …` ⇒ 轴线在 6% 长度内陡折 ~70°
   ⇒ 表现为「花瓣扭着插进花心」。基部倾角本该由**刚体旋转**表达，剖面里不该再带斜率。
2. **静默失效**：曲线模式**取代**滑杆（`curve_mode_applicability` 把
   `longitudinal_growth_bias` / `lateral_growth_bias` 判成「不适用」）
   ⇒ **纵向生长差 + 左右生长差两个功能整体消失**（滑杆拖了没反应）。

**现在的唯一通道（滑杆模式）**：
| 通道 | 引擎参数 | 作用 |
|---|---|---|
| 纵向弯折 | `longitudinal_growth_bias`（−1..1）+ `longitudinal_bend_pos`（0..1） | 变曲率梁弯曲（弧长守恒）⇒ **基部切线恒水平 θ(0)=0** ⇒ 花瓣平放插进花托 |
| 横向弯折 | `lateral_growth_bias`（−1..1） | 圆弧弯（弧长守恒、左右对称）⇒ 花瓣互相叠住的「兜形」 |

`cup_shape`（flat/cup/revolute/galeate）也改接到这套滑杆（`engine/morph/sources.py`）。

### 3.1.11 花瓣端部枚举的网格自检（2026-11-08 修）

对全部 `base`（13 值）与 `apex`（15 值）枚举做**顶点分布审计**（30 行网格，判据：内部 0.02<v<0.98 不允许零宽行、零面积面 ≤2、x=0 顶点 <2%）。

| 问题 | 现象 | 修法 |
|---|---|---|
| `clawed` 基部为**零宽直线** | v≤0.22 宽度 0.00mm、17.4% 顶点压在 x=0、4 个零面积面 | 爪段加下限 `morph.coef.claw_min_width_ratio`（0.06）⇒ 基宽 2.3% 最大宽，零宽行 0 |
| `cordate / auriculate / hastate / sagittate` **四值同形** | 两两 Δ=0.00mm（同一曲线 `(v/0.30)^0.8`） | 各写独立曲线（心形快展 / 耳状鼓出 / 戟形延迟 / 箭形缓展）⇒ 两两 Δw 4.2–12.3mm |
| `tridentate / bifid / fimbriate / erose` **四值同形** | 齿裂只在 z 层、petal 路径未生效，宽度剖面完全相同 | 在 `_apex_arrest` 给 4 值不同 v 剖面（深 V / 三齿 / 细齿波 / 啮蚀）⇒ Δw 2.3–9.0mm |
| `attenuate/acuminate/hastate` 薄基产生零面积面 | 基宽 <0.5mm、首行退化 | 加 `morph.coef.base_min_width_ratio`（0.012）抬底 ⇒ 零面积面 0 |
| `caudate` 尾尖整行塌线 | 末行 32 顶点压在同一位置 | 尾尖下限 `morph.coef.apex_tip_min_ratio`（0.004），末行保留细小尖端 |

> 判据来源：网格顶点分布（不是渲染图）。审计脚本口径：单瓣 30 行 × 32 列，`W(v)=max x−min x`。
