# 植物参数化模板体系 · Schema 模板库（TF3）

> 状态：v1.0 · 模板态（不含任何真实物种数据）
> 规范依据：`docs/00-meta-conventions.md` v1.0（元规范）+ `docs/01-organ-taxonomy.md` v1.0（器官分类体系）
> + `docs/10-flower-parts.md` v1.0（花部器官参数表，TF2 交付）
> + `docs/20-leaf.md` / `docs/30-stem-branch.md` / `docs/40-root.md`（TF2 organ-docs）
> 校验：`python3 schemas/validate.py`（依赖 `jsonschema`）

---

## 1. 目录结构

```
plant-param-system/
├── schemas/                       # JSON Schema 定义 + 枚举词表 + 校验脚本
│   ├── _common.schema.json        # 共享 $defs（37 个），被所有其它 schema 引用
│   ├── petal.schema.json          # 花瓣 v1.0（v0.1 升级，向后兼容）
│   ├── sepal.schema.json          # 萼片（瓣片类，$ref 复用 petal 的 lamina_*）
│   ├── bract.schema.json          # 苞片（瓣片类）
│   ├── ligule.schema.json         # 舌片（瓣片类）
│   ├── floret.schema.json         # 小花（瓣片类）
│   ├── tepal.schema.json          # 被片（瓣片类）
│   ├── leaf.schema.json           # 叶
│   ├── stem.schema.json           # 茎 / 枝
│   ├── root.schema.json           # 根
│   ├── fruit.schema.json          # 果
│   ├── seed.schema.json           # 种子
│   ├── inflorescence.schema.json  # 花序
│   ├── whole_plant.schema.json    # 整株
│   ├── stamen.schema.json         # 雄蕊（花丝 + 花药）      §10 §3.3
│   ├── anther.schema.json         # 花药                    §10 §3.3
│   ├── filament.schema.json       # 花丝                    §10 §3.3
│   ├── carpel.schema.json         # 心皮（雌蕊基本单位）      §10 §3.4
│   ├── ovary.schema.json          # 子房                    §10 §3.4
│   ├── style.schema.json          # 花柱                    §10 §3.4
│   ├── stigma.schema.json         # 柱头                    §10 §3.4
│   ├── receptacle.schema.json     # 花托                    §10 §3.5.1
│   ├── pedicel.schema.json        # 花梗                    §10 §3.5.1
│   ├── corolla_tube.schema.json   # 花冠筒                  §10 §3.5.2
│   ├── bud.schema.json            # 花蕾                    §10 §3.5.3
│   ├── flower.schema.json         # 整朵花（装配体）          §10 §3.6
│   ├── tendril.schema.json        # 卷须（3D only）           §30 §3.7
│   ├── thorn.schema.json          # 刺（3D only）             §30 §3.6
│   ├── bulb.schema.json           # 鳞茎（3D only）           §30 §3.8
│   ├── corm.schema.json           # 球茎（3D only）           §30 §3.8
│   ├── tuber.schema.json          # 块茎（3D only）           §30 §3.8
│   ├── rhizome.schema.json        # 根茎（3D only）           §40 §3.6
│   ├── organ_profile.schema.json  # 器官元档案
│   ├── species.schema.json        # 物种档案
│   ├── parameter_library.schema.json  # 参数词表元数据
│   ├── enums/                     # 114 个枚举词表文件
│   └── validate.py                # 一键校验脚本（8 组检查）
└── templates/                     # 与每个 schema 对应的空白骨架实例（34 个）
```

---

## 2. 关键设计决策

### 2.1 缺测表示：**三态语义**（§4.1）

严格采用 architect 的三态缺测模型：

| 状态 | JSON 表达 | 语义 | 生成器行为 |
|---|---|---|---|
| 已测得 | 数值 / 字符串 / 枚举值 | 有效值 | 正常使用 |
| **未测量** | `null` | 应有但未获得数据 | 走该字段的**缺省回退链**（§4.3） |
| **不适用** | **字段整体省略**（不写） | 该结构在此器官不存在 | 不生成对应结构 |

**关键区分**：`null` = "有这个东西，但我不知道它的值" → 生成器需要回退值；
字段缺省 = "这个东西不存在" → 生成器不生成。

严禁用 `0` 表示"未测量"（`trichome_density: 0` 的意思是"确认无毛"，与"没查"是不同的事实）。

因此所有叶子类型均允许 `null`（数值 `["number","null"]`、枚举追加 `null` 成员），
而不适用的模块在 schema 的 `properties` 里直接**不存在**（§3.4 适用模块表）。

### 2.2 置信度：**参数级**（§4.2）

置信度是**参数级**而非档案级。每级定义：

| 级别 | 判定标准 | 强制要求 |
|---|---|---|
| `A` 实测标定 | 采集台/标本测量直接得出 | 必须带 `evidence`，`source_type ∈ {capture_rig, measurement, herbarium_specimen}` |
| `B` 志书转写 | 志书/Flora 文字描述转写 | 必须带 `evidence`，`source_type ∈ {flora, monograph, database}` |
| `C` 工程估计 | 依据近缘种/类群典型值估计 | 必须带 `estimate_basis`（`family_typical` / `congeneric` / …） |
| `D` 占位 | 尚未填写 | **不得进入正式产物**；渲染管线必须过滤 |

`_common.schema.json#/$defs/parameterValue` 定义了带置信度的参数包装形式
`{value, confidence, estimate_basis, tolerance, evidence_ref, note}`。
存在 `tolerance` 时该字段从标量升级为 `{value, tolerance}` 对象
（§4.5：同一模块内不得混用标量与带误差对象）。

### 2.3 向后兼容策略（petal v0.1 → v1.0）

硬性规则：**只允许新增或放宽，不允许悄悄改名 / 收紧区间**。

| 变更类型 | 内容 |
|---|---|
| **新增** | 顶层 `meta` 块（必填）、顶层 `evidence` 数组 |
| **新增** | `attachment` / `assembly` / `absolute` 三个模块 |
| **新增** | `geometry.face` / `geometry.symmetry_axis_x` / `geometry.base_asymmetry_deg` / `geometry.uv_mode` |
| **改名** | `species.organ_type` → `species.organ_code`（**保留 `organ_type` 作 deprecated 别名一个版本周期**） |
| **改名** | `geometry.orientation` → `meta.orientation`（**同样保留兼容别名**） |
| **放宽** | `species.organ_code` **不是** required；改为 `anyOf: [{required:["organ_code"]}, {required:["organ_type"]}]` —— 旧档案只有 `organ_type` 也必须能通过校验 |
| **放宽** | 所有数值 / 枚举允许 `null` |
| **放宽** | `species.bloom_stage` 值域新增 `senescent` |
| **保留** | 九大模块名与全部原字段名 |
| **保留** | 全部原枚举取值集合（原值一个不少，新值只增不减） |
| **保留** | 全部原数值区间（minimum / maximum 未收紧、未移除） |
| **保留** | 本地 `$defs/hslColor`（旧引用 `#/$defs/hslColor` 仍可解析） |

**实测回归结果**（`validate.py` 内置）：

* v0.1 内联实例 → 仅缺 `meta`（预期内）
* `species-parameter-cards.json` 的 **9 张真实示范卡** → 按 §11.5 迁移（只补
  `meta` / `organ_code` / `face` / `uv_mode`，不动任何既有数值）后 **9/9 全部通过**

### 2.4 瓣片类统一（§4）

**双层方案**：参数层统一 + 分类层保留。

* 参数层：`petal` / `sepal` / `bract` / `ligule` / `floret` / `tepal`
  **共用同一套 8 模块结构与同一套生成器**。实现方式：`petal.schema.json` 的
  `$defs/lamina_*` 保存可复用的模块定义，其余 5 个 code 的 schema 通过 `$ref` 引用，
  零字段差异。
* 分类层：保留 6 个独立 `organ_code`，因为装配关系 / 术语提示 / 检索维度 /
  辨识优先级需要区分。
* 唯一结构性差异在 `attachment` 模块的**分类专有字段**（§4.7）：

  | code | 专有字段 |
  |---|---|
  | `petal` | `attachment.whorl`（`whorl_index`：第几轮） |
  | `sepal` | `attachment.whorl` + `attachment.fusion_depth`（与花萼筒融合深度） |
  | `ligule` | `attachment.throat_length`（与管状花冠的连接喉部长度） |
  | `floret` | `attachment.rays_count`（舌状花数） |
  | `bract` | `attachment.bract_position`（`subtend` / `involucre`） |
  | `tepal` | —（与 `petal` / `sepal` 同结构） |

  专有字段只在对应 code 下有效，出现在其它 code 下 → Error（V-28 扩展）。

### 2.5 枚举词表：**全局词表 vs 器官子集**（§8 / §12.3）

`docs/01-organ-taxonomy.md` §8 的 148 条术语映射表是**全局规范词表**；
各器官 schema 里的 enum 是它的**子集**。二者是**包含关系，不是两套并列词表**。

CI diff 口径：**器官值集 ⊆ 全局值集**（子集检查），不是相等检查。
`validate.py` 的「枚举子集检查」就是按这个口径做的。

拆分粒度原则：

1. **按语义维度拆，不按模块拆** —— `apex` / `base` 被花瓣、叶、果实共用，
   独立成词表跨器官复用。
2. **同名不同义则分开** —— `outline_shape`（花瓣）与 `leaf_outline`（叶片）分开。
3. **数值型参数不拆** —— 区间参数留在 schema 里，词表只管离散枚举。
4. **元维度也建词表** —— `confidence_level` / `source_type` / `license` /
   `bloom_stage` / `orientation` / `face` / `uv_mode` 等，保证全项目取值统一。

词表文件结构：

```json
{
  "enum_id": "outline_shape",
  "version": "1.0",
  "module": "geometry",
  "description": "整体轮廓形状（§8.1）",
  "value_case": "lower_snake_case",
  "authority": "docs/01-organ-taxonomy.md §8 术语映射表",
  "status": "confirmed",
  "values": [
    { "value": "ovate", "label_cn": "卵形", "label_en": "ovate",
      "description": "最宽处偏基部", "program_hint": "",
      "default": false, "status": "confirmed" }
  ]
}
```

`authority` 字段标明该词表的权威来源，`program_hint` 是**可程序化说明**：
告诉实现方该枚举对应什么几何 / 纹理操作。

#### 命名约定例外

`lower_snake_case` 是默认约定，4 类经论证的例外（`validate.py` 内置白名单）：

| 词表 | 例外取值 | 理由 |
|---|---|---|
| `confidence_level` | `A` `B` `C` `D` | 全项目契约硬性规定 |
| `license` | `cc_by_nc` 等 | 本身已是 lower_snake_case（例外表为兼容旧 SPDX 写法保留） |
| `data_type_code` | `T_RLEN` 等 | §3.1 规范规定的 type code，本身就是大写形态 |
| `model_type` | `2d` `3d` | 数字开头是行业惯例 |

### 2.6 器官 code（§2.2）

`_common.schema.json#/$defs/organCode` 收 **55 个 code**：

* **34 个一级 code**（§2.2.1）：`root` `rhizome` `stem` `branch` `thorn` `tendril`
  `bulb` `corm` `tuber` `leaf` `lamina` `petiole` `flower` `petal` `sepal`
  `ligule` `floret` `tepal` `corolla_tube` `bract` `stamen` `filament` `anther`
  `carpel` `ovary` `style` `stigma` `receptacle` `pedicel` `fruit` `seed`
  `inflorescence` `whole_plant` `bud`
* **13 个果实细分**（§2.2.2 F1–F13）：`fruit_follicle` … `fruit_multiple`
* **8 个花序细分**（§2.2.3 I1–I8）：`inflorescence_raceme` … `inflorescence_thyrse`

规则：**R-1** 必须在表内；**R-2** 下级 code 可与上级共存；
**R-3/R-4** 果实类型既是枚举字段 `fruit.fruit_type`（F1–F13 code），
也允许把 `organ_code` 细化为 `fruit_capsule`；**R-5** 不得出现表外的 code 变体。

### 2.7 坐标与 UV 契约（§2.1 / §2.6.1）

* 局部坐标系：`+Y` 恒为「基部 → 先端」；`+X` 横向；`+Z` 正面法线；右手系 `X × Y = Z`。
* 原点 = 器官的**着生基点**，精度要求 ≤ 该器官长度 2%。
* 归一化主轨：基准统一为 `ref_length`（该器官自身最长轴长度），取值域 `[0, 1]`。
* 绝对辅轨：**只允许出现在顶层 `absolute` 对象内**，`absolute.ref_length_mm`
  是唯一顶层锚点（V-07 / V-30）；其它模块内不得出现 `_mm` 字段。
* **3D 网格参数域**：几何横坐标 `x ∈ [-0.5, +0.5]`，长轴 `t ∈ [0, 1]`（t=0 为基部）。
* **贴图 UV**：`u = x + 0.5 ∈ [0, 1]`，`v = t` ⇒ UV 域是 `[0, 1]²`，不是 `[-0.5, 0.5]`。
* **形变管线顺序（强制）**：轮廓 → 边缘 → 纵向弯曲 → 横向卷曲 → 褶皱 → 厚度 → 微观。
  褶皱必须在横向卷曲之后（否则褶皱方向随卷曲错位）；微观必须最后
  （否则被后续形变平滑掉）；厚度是沿法线挤壳，不是 z 累加。

`_common.schema.json#/$defs/uvDomain` 与 `#/$defs/deformationPipeline`
把这两条契约固化下来，并由 `validate.py` 的「§2.6 契约」检查项验证。

### 2.8 单位与命名约定

* 字段名 `snake_case`；缩写仅限通用词（`id` `uv` `hsl` `rgb` `mm` `deg`）
* 单位后缀（§7.3 唯一权威）：`_mm` `_deg` `_ratio` `_count` `_px` `_uv` `_id` `_at`
* **禁用**：`_pct`（§3.5 全部概率与强度统一用 `[0,1]` 纯小数）、
  `_percent` `_factor` `_num` `_val`
* 归一化长度字段名**不带**单位后缀（它已经是相对量）
* 枚举值统一 `lower_snake_case`（例外见 §2.5）

### 2.9 模块适用性（§3.4）

各器官 schema 的 `properties` 只保留该器官**适用**的模块，
不适用的模块直接**不存在**（不是写 `{}`），缺失的可选模块走 §4.3 回退链。

例：`leaf` 不含 `deformation`（叶片无"杯状"概念）；`inflorescence` 不含 `pattern`；
`fruit` 不含 `venation`。

---

## 3. 校验脚本

```bash
cd plant-param-system
python3 schemas/validate.py            # 全量校验
python3 schemas/validate.py --verbose  # 逐项明细
```

脚本自动探测带 `jsonschema` 的解释器（`PLANT_SCHEMA_PYTHON` 环境变量 > 项目 `.venv` >
`tools/qa_paths.py` 的候选（工作区外 `../tools/plant-venv` > `.venv` > `sys.executable` > `python3`），找不到时给出可执行的安装指引并退出码 `2`。

**8 组检查**：

| # | 检查 | 说明 |
|---|---|---|
| 1 | schema 合法性 | 每个 `*.schema.json` 通过 `Draft202012Validator.check_schema` |
| 2 | 本地 `$ref` 解析 | 提前发现 `PointerToNowhere`，**不会让整个脚本 crash** |
| 3 | 枚举词表 | 结构完整、值唯一、`lower_snake_case`（含例外白名单）、`enum_id` 与文件名一致、`default` 至多一个 |
| 4 | **枚举子集检查** | 器官 schema 的枚举 ⊆ 全局词表（architect CI diff 口径） |
| 5 | **§2.6 契约** | UV 域 + 形变管线顺序 |
| 6 | 模板校验 | 每个 `templates/*.template.json` 通过对应 schema（跨文件 `$ref` 用 `referencing.Registry` 解析） |
| 7 | 模板态纯净 + 占位符 | 无真实物种数据；叶子必须 null / `__FILL__` / 词表枚举首值 / schema default |
| 8 | **向后兼容回归** | v0.1 内联实例 + `species-parameter-cards.json` 的 9 张真实旧卡 |

---

## 4. 待确认点

* `docs/01-organ-taxonomy.md` §8 的术语映射表后续若新增条目，
  需同步 `schemas/enums/*.json` 与各器官 schema 的枚举子集。
* 标记为「自由字符串」的字段（如 `receptacle_shape` / `growth_stage` /
  `variegation.type` / `stem_surface`）当前 §8 未收录；
  TF2 若需要具体取值，须先提给 architect 入 §8，再由本库落 schema。
* `leaf_outline` 曾用 `spathulate` 拼写，已按 §8 统一为 `spatulate`。


---

## 5. 花部器官（§10 `docs/10-flower-parts.md`）

花部 12 个非瓣片器官 schema 严格按 TF2 的 `docs/10-flower-parts.md` §3.3–§3.7
参数表落地：

| schema | 源章节 | 模块适用性（01 §3.4） |
|---|---|---|
| `stamen` | §3.3.1 雄蕊几何 | 必填 geometry/color/deformation；可选 surface/material/attachment |
| `anther` | §3.3.1 花药 | 必填 geometry/color/surface；可选 deformation/material |
| `filament` | §3.3.1 花丝 | 必填 geometry/color/deformation；可选 surface/material/attachment |
| `carpel` | §3.4.1 雌蕊几何 | 必填 geometry/color/deformation；可选 surface/material |
| `ovary` | §3.4.1 子房 | 必填 geometry/color/deformation；可选 surface/material |
| `style` | §3.4.1 花柱 | 必填 geometry/color/deformation；可选 surface（**不适用 material**） |
| `stigma` | §3.4.1 柱头 | 必填 geometry/color/surface；可选 deformation/material |
| `receptacle` | §3.5.1 花托 | 必填 geometry/color/surface/deformation；可选 material/attachment |
| `pedicel` | §3.5.1 花梗 | 必填 geometry/color/surface/deformation；可选 material/attachment |
| `corolla_tube` | §3.5.2 花冠筒 | 必填 geometry/color/deformation；可选 surface/material |
| `bud` | §3.5.3 花蕾 | 必填 geometry/color/deformation；可选 surface/material/attachment |
| `flower` | §3.6 整朵花 | 必填 geometry/color/assembly；可选 surface/material/attachment（**不适用 deformation**） |

**同源原则**：每个字段的 `description` 照抄 / 浓缩 TF2 文档的
「植物学定义 + 取值域 + 程序化实现」三列，schema 与文档同源，不另写一套。

**新增词表**（21 个，取值严格照抄文档 §3 的枚举列，不自造）：
`anther_shape` `anther_position` `anther_attachment` `anther_dehiscence`
`dehiscent_stage` `pollen_texture` `pollen_release_mode` `ovary_shape`
`placenta_type` `stigma_shape` `stigma_position` `stigma_surface`
`ovary_position` `carpel_fusion` `receptacle_shape` `receptacle_surface_texture`
`pedicel_orientation` `pedicel_surface_texture` `tube_shape` `bud_shape`
`flower_symmetry` `floral_formula` `inflorescence_axis_pattern` `cup_shape`（扩展）

**`assembly.whorls` 数组**：§3.6 与 01 §5.6 要求装配层支持花被各轮的
`whorls` 数组（此前 `lamina_assembly` 缺失，TF2 标为高优先级 TODO）——
已补进全部含 `assembly` 的 schema。

**`inflorescence`** 扩了 §3.7 的 7 个字段：
`inflorescence_length` `inflorescence_diameter` `inflorescence_unit_count`
`inflorescence_unit_size_ratio` `inflorescence_axis_pattern`
`inflorescence_branch_levels` `inflorescence_open_order`。


---

## 6. 3D-only 器官（§30 / §40）

6 个 3D-only 器官此前只作为 `organCode` 枚举值存在，没有自己的 schema，
只能靠 `stem`/`root` 的通用参数，描述不了形态差异。现已各自建 schema。

| schema | 源章节 | 专有字段 |
|---|---|---|
| `tendril` 卷须 | §30 §3.7 | `tendril_length` `tendril_coil_direction` `tendril_coil_count` `tendril_coil_radius` `tendril_coil_tightness` `tendril_branch_count` `tendril_branch_angle_deg` `tendril_diameter` |
| `thorn` 刺 | §30 §3.6 | `spine_lignified` `spine_position` `spine_shape` |
| `bulb` 鳞茎 | §30 §3.8 | `bulb_shape` `scale_count` `scale_arrangement` `eye_count` |
| `corm` 球茎 | §30 §3.8 | `corm_shape` `eye_count` |
| `tuber` 块茎 | §30 §3.8 | `tuber_shape` `eye_count` |
| `rhizome` 根茎 | §40 §3.6 | `rhizome_shape` `rhizome_node_spacing` `rhizome_scale_count` `node_ring_count` `has_nodes` |

**模块适用性**严格按 `01` §3.4：必填 `geometry` / `color` / `surface` / `deformation`，
可选 `material`，不适用 `margin` / `venation` / `pattern`（卷须没叶缘叶脉，刺没有斑纹）。

**新增词表**（9 个）：`spine_shape` `spine_position` `tendril_coil_direction`
`bulb_shape` `scale_arrangement` `corm_shape` `tuber_shape` `rhizome_shape`
+ `stem_surface` 与 `bark_texture` 收窄为枚举（§30 §3.2 A-9 / A-10）。

**分类提醒**：`bulb` / `corm` / `tuber` / `rhizome` 在分类树上属于**茎**（地下茎），
不是根；但 `01` §3.4 把它们的模块适用性与根归为同一组。schema 的 `description`
里显式记了这条（§40 §1 的分类提醒）。

**DB 侧**：`db/gen_seed_parameter_defs.py` 的 `ORGAN_SCHEMA` 映射表原先只登记了
13 个器官，导致这批新参数根本没进 `parameter_def`。已补齐 18 个（花部 12 +
3D-only 6），参数数 255 → **341**，器官关联 1399 → **2833**。
`db/gen_seed_enums.py` 的 `organ` 表 `schema_path` 早已指向这 6 个 schema 文件
（db-designer 预置），现在文件真实存在，路径自动生效，无需改动。
