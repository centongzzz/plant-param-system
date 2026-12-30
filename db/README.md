# 数据库设计说明 · 植物参数化模板体系（TF4）

> **本目录只建结构，不填物种数据。**
> 种子数据仅为三类**结构常量**：器官定义、枚举词表、参数词表、外加瓣片类模板骨架。
> 任何具体物种的形态参数值都不在本目录内。

---

## 0. 一句话概览

```
第 3 层 · 实例   species_organ_profile ── param_value ── evidence
                        │                    ▲
                        │ profile_id         │ profile_instance_id
第 2 层 · 预设   organ_profile ────────────┘   （模板态：值为空 / D 级占位）
                        │
                        │ organ_code
第 1 层 · 词表   parameter_def · parameter_def_organ · enum_value · enum_value_organ · organ
```

| 层 | 表 | 职责 |
|---|---|---|
| 词表 | `parameter_def` `parameter_def_organ` `enum_value` `enum_value_organ` `organ` `enum_registry` `organ_legacy_alias` | 「有哪些参数」「参数什么类型/域/单位」「枚举有哪些值」「哪些器官允许哪些值」 |
| 预设 | `organ_profile` `assembly_profile` `assembly_child` `render_profile` | 可复用的器官级模板、装配档案、渲染环境 |
| 实例 | `species_organ_profile` `param_value` `species_stage_variant` | 某物种 × 某器官 × 某阶段的取值集合 |
| 证据 | `evidence` `capture_session` `license` `taxon` `taxon_name` `taxon_source_ref` | 溯源链与分类学骨架 |
| 资产 | `image_asset` `generation_recipe` `change_log` | 贴图、复现配方、版本血缘 |

**表数量**：24 张表 + 2 个视图 + 55 个索引。

---

## 1. ER 图

### 1.1 Mermaid

```mermaid
erDiagram
    taxon              ||--o{ taxon_name           : "异名/俗名/中文名"
    taxon              ||--o{ taxon_source_ref      : "分类学引用"
    evidence           ||--o{ taxon_source_ref      : "支撑"
    taxon              ||--o{ species_organ_profile: "物种×器官"
    taxon              ||--o{ species_stage_variant : "阶段变体"

    organ              ||--o{ organ_profile         : "器官模板"
    organ              ||--o{ parameter_def_organ   : "适用参数"
    organ              ||--o{ enum_value_organ      : "允许枚举值"
    organ              ||--o{ organ_legacy_alias    : "兼容别名"
    organ              ||--o{ assembly_profile      : "作为父级"
    organ              ||--o{ assembly_child        : "作为子级"

    organ_profile      ||--o{ species_organ_profile : "模板来源"
    organ_profile      ||--o| organ_profile         : "parent_profile_id 继承"

    parameter_def      ||--o{ parameter_def_organ   : "概念-器官关联"
    parameter_def      ||--o{ param_value           : "参数值"
    parameter_def      }o--|| enum_value             : "enum_ref"

    enum_value         ||--o{ enum_value_organ      : "子集关系"
    enum_registry      ||--o{ enum_value            : "词表版本"

    species_organ_profile ||--o{ param_value       : "profile_instance_id"
    species_organ_profile ||--o{ assembly_child     : "被装配引用"
    species_organ_profile ||--o{ species_stage_variant : "基档案"

    param_value        }o--o| evidence             : "证据溯源"
    param_value        }o--|| species_organ_profile : "填充态"
    param_value        }o--|| organ_profile         : "模板态"

    evidence           }o--o| capture_session       : "采集台"
    evidence           }o--o| image_asset           : "图像资产"
    evidence           }o--|| license               : "许可"
    evidence           }o--o{ change_log            : "血缘"

    capture_session    ||--o{ image_asset           : "产出"
    render_profile     ||--o{ generation_recipe     : "渲染环境"
    generation_recipe  }o--|| species_organ_profile : "被生成"
    generation_recipe  ||--o{ image_asset           : "产出"
    generation_recipe  ||--o| assembly_profile      : "装配"
    generation_recipe  ||--o| generation_recipe     : "派生血缘"

    assembly_profile   ||--o{ assembly_child        : "children"
    assembly_profile   ||--o{ organ_profile         : "被引用"
    assembly_profile   ||--o{ species_organ_profile : "被引用"
```

### 1.2 ASCII 备用

```
                    ┌─────────────────┐
                    │      taxon      │  分类阶元（界门纲目科属种/亚种/变种）
                    └────┬─────┬─────┘
                         │     │
        ┌────────────────┘     └──────────────┐
        ▼                                      ▼
┌───────────────┐                     ┌────────────────────┐
│  taxon_name   │                     │ species_organ_     │◄──┐ 实例行
│ 异名/中文名   │                     │      profile       │───┤
└───────────────┘                     │ (taxon×organ×stage)│   │
                                      └────┬─────────┬────┘   │
                                           │         │        │
                          profile_id ┌────┘         │        │
                                       ▼              │        │
                              ┌────────────────┐       │        │
                              │ organ_profile  │       │        │
                              │  器官级模板     │───────┘        │
                              └────┬───────────┘                │
                                   │ profile_instance_id        │
                                   ▼                            │
      ┌──────────────────────────────────────────────┐          │
      │                  param_value                 │──────────┘
      │  参数值长表（模板态 + 填充态共存同一张表）      │
      │  value_num / value_text / value_json          │
      │  value_state: measured|unmeasured|not_applicable
      │  confidence: A|B|C|D   evidence_id → evidence │
      └───────────────┬──────────────────────────────┘
                      │
      ┌───────────────┴──────────────┐
      ▼                              ▼
┌───────────────┐          ┌────────────────────┐
│   evidence    │─────────▶│  capture_session   │  采集台
│  证据与来源   │          │  设备/色温/焦距/比例尺│
└───────┬───────┘          └────────────────────┘
        │ license_id
        ▼
┌───────────────┐
│   license     │  CC0 / CC BY / CC BY-NC / 专有 …
└───────────────┘

  词表层（横向支撑上面每一层）
  ┌──────────────────┐   ┌──────────────────┐   ┌──────────────────┐
  │  parameter_def   │◄──┤parameter_def_    │   │    enum_value    │◄──┤enum_value_     │
  │  概念级参数定义  │   │      organ       │   │   枚举取值       │   │     organ       │
  │  code (PK)       │   │ 适用器官+器官级  │   │  (enum_ref,value)│   │ 器官子集(窄化) │
  └──────────────────┘   └──────────────────┘   └──────────────────┘   └──────────────────┘
          ▲                                                                ▲
          └────────────┬──────────────────┬──────────────────────────────┘
                       │                  │
                  ┌────┴─────┐      ┌─────┴──────────┐
                  │  organ   │      │ enum_registry  │  词表版本治理（§12）
                  │ 55 个code│      └────────────────┘
                  └──────────┘
```

---

## 2. 表字典

> 列类型统一：`INTEGER` / `TEXT` / `REAL`。
> 布尔以 `INTEGER 0/1` + CHECK 表达；JSON 以 `TEXT` + `CHECK(json_valid(...))` 表达。
> 时间统一 ISO-8601 `TEXT`。

### 2.1 词表层

#### `organ` — 器官定义表（55 行）

权威来源：`docs/01-organ-taxonomy.md` §2.2（34 一级 + 13 果实细分 + 8 花序细分）。

| 列 | 类型 | 约束 | 语义 | 示例 |
|---|---|---|---|---|
| `code` | TEXT | **PK** | 器官 code，全项目唯一标识 | `petal` |
| `name_cn` / `name_en` | TEXT | NOT NULL | 中 / 英文名 | `花瓣` / `petal` |
| `hierarchy_level` | TEXT | NOT NULL, CHECK | 分类层级（中文）：根/茎/叶/花被/雄蕊/雌蕊/花/果实/种子/花序/整株 | `花被` |
| `organ_group` | TEXT | NOT NULL | 层级英文别名，供程序分组 | `perianth` |
| `category` | TEXT | NOT NULL, CHECK | 器官大类 | `reproductive_flower` |
| `subcategory` | TEXT | — | 子类 | `perianth` |
| `parent_code` | TEXT | FK→organ.code | 上级 code（§2.2.4 R-2）。`fruit_capsule` → `fruit` | `fruit` |
| `modeling_level` | TEXT | NOT NULL, CHECK | 建模级别：`2d+3d`/`3d`/`2d`/`assembly` | `2d+3d` |
| `is_lamina_class` | INTEGER | CHECK 0/1 | §4.5 瓣片类标记（6 个 code 为 1） | `1` |
| `is_detachable` | INTEGER | CHECK 0/1 | 是否可单片剥离建模 | `1` |
| `default_modeling` | TEXT | NOT NULL, CHECK | `2d`/`3d`/`both` | `both` |
| `default_texture_spec` | TEXT | NOT NULL | 贴图规格名 | `organ_2d_3x3_black` |
| `texture_grid_layout` | TEXT | NOT NULL | 网格布局 | `3x3` |
| `texture_background` | TEXT | NOT NULL, CHECK | `black`/`neutral_gray`/`transparent` | `black` |
| `texture_resolution` | INTEGER | NOT NULL, CHECK >0 | 分辨率 | `2048` |
| `parameter_schema_path` | TEXT | — | 对应 JSON Schema 路径 | `schemas/petal.schema.json` |
| `default_orientation` | TEXT | NOT NULL, CHECK | §9.3 朝向（根为 `tip_down`） | `apex_up` |
| `default_face` | TEXT | NOT NULL, CHECK | §2.4.2 正背面 | `adaxial` |
| `is_active` / `sort_order` / `notes` | — | — | 启用 / 排序 / 备注 | — |

#### `parameter_def` — 参数概念级定义（247 行）

| 列 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `code` | TEXT | **PK** | 参数 code，全局唯一（§7.4「同一概念全项目唯一词」） |
| `organ_code` | TEXT | FK→organ.code | **首个登记器官**（单器官查询走索引）；完整适用范围见 `parameter_def_organ` |
| `module_letter` | TEXT | NOT NULL, CHECK | 八模块 `A`–`H` + 扩展 `X` |
| `module_name` | TEXT | NOT NULL | 模块中文名 |
| `label_cn` / `label_en` | TEXT | NOT NULL | 中 / 英文标签 |
| `description` | TEXT | — | 语义说明 |
| `data_type` | TEXT | NOT NULL, CHECK | `number`/`integer`/`boolean`/`string`/`enum`/`color_hsl`/`color_rgb`/`object`/`array` |
| `unit` | TEXT | CHECK | **§7.3 权威后缀**：`_mm`/`_deg`/`_ratio`/`_count`/`_px`/`_uv`/`_id`/`_at`；**禁用 `_pct`** |
| `normalization` | TEXT | CHECK | §2.3 归一化方式 |
| `track` | TEXT | NOT NULL, CHECK | `relative`（主轨）/ `absolute`（辅轨） |
| `is_absolute_anchor` | INTEGER | CHECK 0/1 | 是否为 `absolute.ref_length_mm` 唯一锚点 |
| `domain_min` / `domain_max` | REAL | CHECK min≤max | 数值域；`_deg` 自动夹到 `[-180,180]` |
| `domain_default` | REAL | — | 缺省回退值 |
| `enum_ref` | TEXT | — | 枚举词表名（`data_type='enum'` 时必填） |
| `is_required` / `is_multi` | INTEGER | CHECK 0/1 | 必填 / 数组型 |
| `progressive_level` | INTEGER | NOT NULL, CHECK 1-3 | §8 三级辨识（1=必须正确 / 2=强辨识 / 3=细节真实） |
| `program_hint` | TEXT | — | 程序化实现说明（怎么算） |
| `schema_path` | TEXT | — | 对应 JSON Schema 字段路径 |
| `default_value` / `unit_system` / `sort_order` | — | — | 默认值 / 单位体系 / 排序 |

#### `parameter_def_organ` — 参数 ↔ 器官（多对多，1379 行）

对应 `schemas/parameter_library.schema.json` 的 `organ_scope` 数组。

| 列 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `parameter_code` | TEXT | **PK**, FK→parameter_def | 参数 code |
| `organ_code` | TEXT | **PK**, FK→organ | 器官 code |
| `progressive_level` | INTEGER | NOT NULL, CHECK 1-3 | **器官特定**辨识级别（§8.2 各器官三级表） |
| `is_primary` | INTEGER | CHECK 0/1 | 是否为该概念的首要器官 |

> **§4.5 瓣片类统一**：`petal` `sepal` `bract` `ligule` `floret` `tepal` 六者的
> `parameter_code` 集合**完全一致**（各 116 个），只是 `progressive_level` 与默认值不同。
> 验证脚本对此做集合比对（`1 个不同集合` = 通过）。

#### `enum_value` — 枚举取值（643 行 / 81 个词表）

| 列 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `enum_value_id` | INTEGER | **PK** | 代理键 |
| `enum_ref` | TEXT | NOT NULL | 词表名（= `schemas/enums/<enum_ref>.json`） |
| `enum_version` | TEXT | NOT NULL | §12 词表版本；改动需升版本号，历史值保留 |
| `value` | TEXT | NOT NULL | 枚举值（`lower_snake_case`） |
| `label_cn` / `label_en` | TEXT | NOT NULL | 中 / 英文标签 |
| `sort_order` | INTEGER | NOT NULL | 词表内顺序 |
| `program_hint` | TEXT | — | 程序化处理提示 |
| `is_default` | INTEGER | CHECK 0/1 | 默认值标记 |
| `notes` | TEXT | — | 语义说明 |

`UNIQUE(enum_ref, value)`。

#### `enum_value_organ` — 词表 × 器官 子集（31881 行）

> **architect 规则**：`docs/01-organ-taxonomy.md` §8 是**全局规范词表**，
> 各器官取值是它的**子集**（包含关系，不是两套并列词表）。
> 本表登记「某器官允许某词表的哪些取值」：
> **不登记 = 该器官不允许该取值（窄化）；登记全部 = 允许全部。**
> CI 口径：值集 ⊆ 全局值集（子集检查）+ 既有 petal 原值全部保留（包含检查）。

| 列 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `enum_ref` | TEXT | **PK**, FK→enum_value | 词表名 |
| `organ_code` | TEXT | **PK**, FK→organ | 器官 code |
| `value` | TEXT | **PK**, FK→enum_value | 允许的取值 |
| `is_default` | INTEGER | CHECK 0/1 | 该器官下的默认取值 |

#### `enum_registry` — 词表版本登记（81 行）

| 列 | 类型 | 语义 |
|---|---|---|
| `enum_ref` | TEXT | **PK** 词表名 |
| `enum_version` | TEXT | 当前版本 |
| `enum_layer` | TEXT | `L-global` / `L-organ` / `L-impl`（§12.1 分层） |
| `source_path` | TEXT | 权威来源文件 |
| `description` | TEXT | 说明 |
| `is_frozen` | INTEGER | 已冻结 = 不得再改 |
| `owner` | TEXT | 变更权限方 |

#### `organ_legacy_alias` — 兼容别名（2 行）

§11.2 / §15.3：改名后旧名保留一个 minor 版本周期。

| 列 | 类型 | 语义 |
|---|---|---|
| `alias_id` | INTEGER | **PK** |
| `organ_code` | TEXT | FK→organ |
| `legacy_field` | TEXT | 旧字段路径（如 `species.organ_type`） |
| `legacy_value` / `new_value` | TEXT | 旧值 → 新值 |
| `deprecated_since` / `remove_after` | TEXT | 引入版本 / 计划移除版本 |

---

### 2.2 预设层

#### `organ_profile` — 器官级参数预设模板

| 列 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `profile_id` | INTEGER | **PK** | **模板态**下 `param_value.profile_instance_id` 的取值域 |
| `organ_code` | TEXT | FK→organ | 归属器官 |
| `name` / `description` | TEXT | — | 模板名 / 说明 |
| `schema_version` | TEXT | NOT NULL | Schema 版本（§7.6） |
| `is_template` | INTEGER | CHECK 0/1 | 1=模板 / 0=实体档案 |
| `parent_profile_id` | INTEGER | FK→organ_profile | 继承 / 派生来源 |
| `status` | TEXT | NOT NULL, CHECK | `draft`/`active`/`deprecated`/`archived` |
| `default_stage` | TEXT | NOT NULL, CHECK | 默认物候阶段 |
| `is_lamina_class` | INTEGER | CHECK 0/1 | §4.5 瓣片类模板标记 |
| `global_seed` | INTEGER | — | §6.1 全局种子 |
| `color_space` | TEXT | NOT NULL, CHECK | §3.7.1 `srgb`/`linear_srgb`/`hsl_srgb` |
| `orientation` / `face` | TEXT | CHECK | §2.4.1 朝向 / §2.4.2 正背面 |
| `uv_mode` | TEXT | NOT NULL, CHECK | §2.5.2 `full`/`mirrored_half` |
| `assembly_id` | INTEGER | FK→assembly_profile | §10 装配档案 |

`UNIQUE(organ_code, name, schema_version)`。

#### `assembly_profile` / `assembly_child` — 装配档案（§10）

`assembly_profile` 字段与 §10.2 通用接口字段表**一一对应**（验证脚本核对 18 项）：
`attachment_type` / `insertion_point_{x,y,z}` / `insertion_axis_{x,y,z}` /
`child_count` / `count_distribution_json` / `radial_start_deg` / `radial_step_deg` /
`radial_jitter_deg` / `tilt_deg` / `tilt_jitter_deg` / `scale_value` / `scale_jitter` /
`phase` / `distribution_json`，外加 `global_seed`（§6.1）与 `parent_organ_code`。

角度 CHECK 夹在 `[-180,180]`（§3.4）；`scale_jitter ∈ [0,1]`；`phase ∈ [0,1)`。

#### `assembly_child` — 装配档案 → 子器官绑定

| 列 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `assembly_child_id` | INTEGER | **PK** | 代理键 |
| `assembly_id` | INTEGER | FK→assembly_profile | 所属装配档案 |
| `child_organ_code` | TEXT | FK→organ | 子器官 code |
| `child_instance_id` | TEXT | NOT NULL | 子器官实例 id（如 `petal__rosa_chinensis__01`） |
| `child_profile_instance_id` | INTEGER | FK→species_organ_profile | 绑定的实例行 |
| `sort_order` | INTEGER | NOT NULL | 排序 |

`UNIQUE(assembly_id, child_instance_id)`。

#### `render_profile` — 程序化渲染配置

| 列 | 类型 | 语义 |
|---|---|---|
| `render_profile_id` | INTEGER | **PK** |
| `name` / `pipeline_version` / `renderer` | TEXT | 渲染环境标识 |
| `resolution_x` / `resolution_y` | INTEGER | 分辨率 |
| `grid_layout` / `background_color` | TEXT | 网格 / 背景 |
| `lighting_preset` | TEXT | 光照预设 |
| `output_layers` | TEXT | JSON 数组：`["albedo","mask","normal","roughness","sss"]` |
| `seed_policy` / `params_json` / `code_version` | TEXT | 种子策略 / 额外配置 / 代码版本 |

---

### 2.3 实例层

#### `species_organ_profile` — 物种 × 器官 × 阶段 实例行

| 列 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `profile_instance_id` | INTEGER | **PK** | **填充态**下 `param_value.profile_instance_id` 的取值域 |
| `taxon_id` | INTEGER | FK→taxon | 物种 |
| `organ_code` | TEXT | FK→organ | 器官 |
| `profile_id` | INTEGER | FK→organ_profile | 所用模板 |
| `stage` | TEXT | NOT NULL, CHECK | 物候阶段 |
| `version` | INTEGER | NOT NULL, CHECK ≥1 | 版本号 |
| `is_current` | INTEGER | CHECK 0/1 | 当前版本（`UNIQUE(taxon,organ,stage) WHERE is_current=1`） |
| `status` | TEXT | NOT NULL, CHECK | `draft`/`filled`/`reviewed`/`published`/`deprecated` |
| `label` | TEXT | — | 展示名 |
| `global_seed` / `color_space` / `orientation` / `face` / `uv_mode` | — | CHECK | §13 顶层 meta 锚点 |
| `cultivar` | TEXT | — | §6.3 品种 = 独立档案 |
| `organ_note` | TEXT | — | §5.5 器官来源说明（如"实为花冠裂片，合瓣起源"） |
| `assembly_id` | INTEGER | FK→assembly_profile | §10 装配档案 |

#### `param_value` — 参数值长表（模板态 + 填充态共存）

**这是整个库的核心表。** 三态缺测语义由 `value_state` 显式表达，
**不靠「值是否为 NULL」推断**——因为「实测为 0」与「未测量」是两件不同的事。

| 列 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `param_value_id` | INTEGER | **PK** | 代理键 |
| `profile_instance_id` | INTEGER | NOT NULL | **多态引用**：`species_organ_profile.profile_instance_id`（填充态）**或** `organ_profile.profile_id`（模板态）。SQLite 不支持跨表多态 FK，由 `verify.py` 孤儿检查保证完整性 |
| `parameter_code` | TEXT | FK→parameter_def | 参数 code |
| `value_num` / `value_text` / `value_json` | REAL/TEXT/TEXT | **三值列互斥 CHECK** | 按 `data_type` 择一：`number/integer/boolean`→num；`string/enum`→text；`color_hsl/color_rgb/object/array`→json |
| `value_state` | TEXT | NOT NULL, CHECK | **§4.1 三态**：`measured`（已测得）/ `unmeasured`（未测量，走缺省回退链）/ `not_applicable`（不适用，不生成该结构） |
| `confidence` | TEXT | CHECK A/B/C/D | §4.2 参数级置信度 |
| `evidence_id` | INTEGER | FK→evidence | 证据溯源锚点 |
| `measured_value` | REAL | — | 原始实测读数（可能与工程归一化值不同） |
| `uncertainty` / `uncertainty_type` | REAL/TEXT | CHECK | 不确定度（绝对/相对/标准误/区间） |
| `tolerance` | REAL | CHECK ≥0 | §4.5 误差带半宽 |
| `estimate_basis` | TEXT | — | **§4.2 规则 2：C 级必填**（`family_typical`/`congeneric`/`aesthetic_default`） |
| `is_estimated` | INTEGER | CHECK 0/1 | 是否估计值 |
| `is_current` | INTEGER | CHECK 0/1 | 当前值（`UNIQUE(instance,param) WHERE is_current=1`） |
| `valid_from` / `valid_to` | TEXT | — | 生效 / 失效时间 |
| `override_flag` | INTEGER | CHECK 0/1 | 是否为相对父模板的显式覆盖 |
| `value_origin` | TEXT | NOT NULL, CHECK | `measurement`/`capture_rig`/`photo`/`herbarium_specimen`/`flora`/`monograph`/`database`/`literature`/`engineering_estimate`/`ai_generated`/`artist_reference`/`community`/`template`/`derived`/`inherited` |
| `notes` | TEXT | — | 备注 |

#### `species_stage_variant` — 阶段变体

同一物种不同花期 / 生长阶段的参数变体（相对主档案的差异）。

| 列 | 类型 | 语义 |
|---|---|---|
| `variant_id` | INTEGER | **PK** |
| `taxon_id` / `organ_code` | FK | 物种 / 器官 |
| `stage` | TEXT | 阶段 |
| `base_profile_instance_id` | FK→species_organ_profile | 派生自的实例行 |
| `variant_label` / `description` | TEXT | 变体标签 / 说明 |
| `is_current` | INTEGER | 当前变体 |

---

### 2.4 证据层

#### `evidence` — 证据与来源

| 列 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `evidence_id` | INTEGER | **PK** | 锚点 |
| `source_type` | TEXT | NOT NULL, CHECK | **14 值**（`schemas/enums/source_type.json`）：`measurement`/`capture_rig`/`photo`/`herbarium_specimen`/`flora`/`monograph`/`database`/`literature`/`engineering_estimate`/`ai_generated`/`artist_reference`/`community`/`template`/`derived` |
| `title` / `citation` / `locator` / `field_path` | TEXT | citation 必填语义 | 来源标题 / 引文 / 定位符 / **支撑的字段路径**（§5.1，`*`=档案级） |
| `url` / `access_date` / `captured_at` / `collector` | TEXT | — | 链接 / 访问日期 / 拍摄时间 / 采集人 |
| `license` | TEXT | — | §5.3 license 枚举 code |
| `license_id` | INTEGER | FK→license | 元数据富化 |
| `is_reusable` | INTEGER | CHECK 0/1 | 是否可随产品再分发 |
| `supports_confidence` | TEXT | CHECK A/B/C/D | 该条证据支撑出的置信度 |
| `capture_session_id` / `asset_id` | FK | — | 采集台 / 图像资产 |
| `checksum` / `notes` | TEXT | — | 原文哈希 / 备注 |

**关键 CHECK** `ck_evidence_weak_source_not_absolute`：
`ai_generated` / `artist_reference` / `community` / `template` / `engineering_estimate`
**永远不能支撑 A 或 B 级**——防止「AI 生成的图反过来说这是某物种」的循环论证。

#### `capture_session` — 采集台记录

| 列 | 类型 | 语义 |
|---|---|---|
| `session_id` | INTEGER | **PK** |
| `captured_at` / `session_date` | TEXT | 采集时间 / 日期 |
| `operator` / `device` / `lens` | TEXT | 采集人 / 相机 / 镜头 |
| `light_source` / `light_temperature_k` | TEXT / INTEGER | 光源 / 色温（CHECK 1500–15000 K） |
| `lens_focal_mm` / `aperture` / `iso` | REAL/TEXT/INTEGER | 焦距 / 光圈 / 感光度 |
| `scale_bar` | TEXT | 比例尺类型 |
| `stage` / `background` / `color_card` | TEXT | 阶段 / 背景 / 色卡 |
| `specimen_note` | TEXT | 标本说明（剥离方式等） |
| `taxon_id` / `organ_code` / `evidence_id` | FK | 关联 |

#### `taxon` / `taxon_name` / `taxon_source_ref` / `license`

#### `taxon` — 分类阶元（20 列）

| 列 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `taxon_id` | INTEGER | **PK** | 代理键 |
| `parent_taxon_id` | INTEGER | FK→taxon | 直接父阶元（CHECK 不得自指） |
| `rank` | TEXT | NOT NULL, CHECK 14 值 | `kingdom`/`phylum`/`class`/`order`/`family`/`genus`/`species`/`subspecies`/`variety`/`form`/`cultivar`/`hybrid` |
| `latin_name` | TEXT | NOT NULL | 规范学名（不含阶元词） |
| `authorship` | TEXT | — | 命名人（`Jacq.`） |
| `canonical_name` | TEXT | NOT NULL | 阶元词拼接的规范名 |
| `rank_suffix` | TEXT | — | 阶元后缀（`subsp.`/`var.`/`f.`） |
| `accepted_taxon_id` | INTEGER | FK→taxon | 接受名指向（异名用） |
| `status` | TEXT | NOT NULL, CHECK | `accepted`/`synonym`/`unresolved`/`hybrid`/`excluded` |
| `is_extinct` | INTEGER | CHECK 0/1 | 是否灭绝 |
| `powo_id` / `wfo_id` / `gbif_id` / `ipni_id` | TEXT | 各自部分 UNIQUE | 外部标识（POWO / WFO / GBIF / IPNI） |
| `chinese_name` / `family_name` | TEXT | — | 中文名 / 科名（冗余，便于免查表阅读） |
| `origin` | TEXT | — | 原产地 / 分布（自由文本） |
| `notes` / `created_at` / `updated_at` | TEXT | — | 备注 / 时间戳 |

`UNIQUE(rank, canonical_name)`。

#### `taxon_name` — 异名 / 俗名 / 中文名（8 列）

| 列 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `taxon_name_id` | INTEGER | **PK** | 代理键 |
| `taxon_id` | INTEGER | FK→taxon, NOT NULL | 所属分类阶元 |
| `name` | TEXT | NOT NULL | 名称文本 |
| `name_type` | TEXT | NOT NULL, CHECK 6 值 | `scientific`/`synonym`/`vernacular`/`chinese`/`common`/`cultivar_trade` |
| `lang` | TEXT | NOT NULL | BCP-47 语种码（`zh-Latn`/`en`/`ja`/`la`） |
| `is_preferred` | INTEGER | CHECK 0/1 | 该语种首选名 |
| `source_id` | INTEGER | FK→evidence | 名称出处 |
| `created_at` | TEXT | NOT NULL | 时间戳 |

`UNIQUE(taxon_id, name, name_type, lang)`。

#### `taxon_source_ref` — 分类阶元 ↔ 证据（4 列）

| 列 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `taxon_id` | INTEGER | **PK**, FK→taxon | 分类阶元 |
| `evidence_id` | INTEGER | **PK**, FK→evidence | 证据 |
| `ref_role` | TEXT | **PK**, NOT NULL | `name_record`/`distribution`/`trait`/`description` |
| `is_primary` | INTEGER | CHECK 0/1 | 是否主来源 |

#### `license` — 许可类型（10 列）

| 列 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `license_id` | INTEGER | **PK** | 代理键 |
| `code` | TEXT | NOT NULL, UNIQUE | SPDX 或自定义 code（`CC0-1.0`/`CC-BY-4.0`/`CC-BY-NC-4.0`/`CC-BY-SA-4.0`/`proprietary`/`unknown`/`commercial` …） |
| `name_en` / `name_cn` | TEXT | NOT NULL | 许可全名 |
| `attribution` | TEXT | — | 署名要求 |
| `commercial_use` | INTEGER | CHECK 0/1 | 是否允许商用 |
| `derivative_use` | INTEGER | CHECK 0/1 | 是否允许二次创作 |
| `share_alike` | INTEGER | CHECK 0/1 | 是否要求相同方式共享 |
| `url` / `notes` | TEXT | — | 链接 / 备注 |

---

### 2.5 资产与血缘

#### `generation_recipe` — 生成配方（复现的锚点）

**复现所需全部输入** = `profile_instance_id` + `seed` + `overrides_json`
+ `render_profile_id` + `code_version`（+ `assembly_id`）。

| 列 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `recipe_id` | INTEGER | **PK** | 配方 id |
| `profile_instance_id` | INTEGER | NOT NULL | 目标实例行 |
| `seed` | INTEGER | NOT NULL | §6.1 全局随机种子 |
| `overrides_json` | TEXT | CHECK json_valid | 本次生成的参数覆盖 |
| `render_profile_id` | INTEGER | FK→render_profile | 渲染环境 |
| `assembly_id` | INTEGER | FK→assembly_profile | §10 装配档案 |
| `code_version` | TEXT | NOT NULL | 生成代码版本（不可变） |
| `status` | TEXT | NOT NULL, CHECK | `draft`/`queued`/`running`/`succeeded`/`failed`/`archived` |
| `recipe_hash` | TEXT | — | 复现指纹 |
| `parent_recipe_id` | INTEGER | FK→generation_recipe | 派生血缘 |

#### `image_asset` — 贴图 / 照片资产

`asset_id` PK / `asset_key` UNIQUE / `asset_path` / `asset_kind` CHECK 8 值 /
`produced_by` CHECK 5 值 / `recipe_id` / `sha256` / `width` / `height` /
`grid_layout` / `background_color` / `format` / `byte_size` /
`capture_session_id` / `evidence_id` / `taxon_id` / `organ_code`。

#### `change_log` — 版本血缘

`change_log_id` PK / `entity_type` / `entity_id` / `action` CHECK 9 值
（`insert`/`update`/`delete`/`derive`/`publish`/`approve`/`revert`/`deprecate`/`archive`）/
`parent_version_id` / `previous_change_log_id`（自引用链）/ `actor` / `note` / `diff_json`。

#### `schema_migration` — 迁移版本登记

`version` PK / `description` / `applied_at`。

---

### 2.6 视图

#### `v_param_value_effective` — 有效参数集

递归解析 `organ_profile.parent_profile_id` 继承链（深度上限 16），
把模板态取值与实例态取值合并，**实例值优先于模板值**。
输出列带 `value_scope`：`instance` / `template` / `inherited`。

#### `v_species_organ_current` — 当前实例行

`SELECT * FROM species_organ_profile WHERE is_current = 1`。

---

## 3. 关键查询范式

> 以下 SQL 全部在 `db/verify.py` 中**实跑过**（Q1–Q8 全部有真实输出）。

### Q1 · 取某物种某器官当前版本的完整参数集

```sql
SELECT pd.code              AS parameter_code,
       pd.label_cn          AS parameter_label,
       pd.module_letter     AS module,
       pd.unit              AS unit,
       pv.value_num         AS v_num,
       pv.value_text        AS v_text,
       pv.value_json        AS v_json,
       pv.value_state       AS state,
       pv.confidence        AS confidence,   -- A=实测 B=志书 C=工程 D=占位
       pv.uncertainty       AS uncertainty,
       e.source_type        AS evidence_type,
       e.citation           AS evidence_citation,
       e.url                AS evidence_url
FROM species_organ_profile sop
JOIN param_value pv
  ON pv.profile_instance_id = sop.profile_instance_id AND pv.is_current = 1
JOIN parameter_def pd ON pd.code = pv.parameter_code
LEFT JOIN evidence e ON e.evidence_id = pv.evidence_id
WHERE sop.taxon_id   = :taxon_id
  AND sop.organ_code = :organ_code
  AND sop.stage      = :stage
  AND sop.is_current = 1
ORDER BY pd.module_letter, pd.sort_order, pd.code;
```

### Q2 · 按置信度等级筛选未标定参数（补数工作队列）

```sql
SELECT sop.organ_code,
       pd.module_letter AS module,
       pd.code           AS parameter_code,
       pd.label_cn,
       COUNT(*)          AS unfilled_instances,
       COUNT(DISTINCT sop.taxon_id) AS affected_taxa
FROM species_organ_profile sop
JOIN param_value pv
  ON pv.profile_instance_id = sop.profile_instance_id AND pv.is_current = 1
JOIN parameter_def pd ON pd.code = pv.parameter_code
WHERE sop.is_current = 1
  AND pv.value_state IN ('unmeasured', 'not_applicable')
GROUP BY sop.organ_code, pd.module_letter, pd.code, pd.label_cn
ORDER BY pd.module_letter, affected_taxa DESC, unfilled_instances DESC;
```

> `value_state` 比 `confidence='D'` 更准：**「实测为 0」和「没查」是不同的事实**（§4.1）。
> 需要按置信度排队时把条件换成 `pv.confidence IN ('C','D')`。

### Q3 · 从 organ_profile 模板 + override 合并出有效参数集

```sql
SELECT pd.code                AS parameter_code,
       pd.label_cn,
       pd.unit,
       COALESCE(pv.value_num, pv.value_text, pv.value_json, tv.value_num,
                tv.value_text, tv.value_json) AS effective_value,
       CASE WHEN pv.parameter_code IS NOT NULL THEN 'instance'
            WHEN tv.parameter_code IS NOT NULL THEN 'template'
            ELSE 'default' END AS source_layer
FROM species_organ_profile sop
JOIN parameter_def pd ON pd.organ_code = sop.organ_code
LEFT JOIN param_value pv ON pv.profile_instance_id = sop.profile_instance_id
                         AND pv.parameter_code = pd.code AND pv.is_current = 1
LEFT JOIN param_value tv ON tv.profile_instance_id = sop.profile_id
                         AND tv.parameter_code = pd.code AND tv.is_current = 1
WHERE sop.taxon_id = :taxon_id AND sop.organ_code = :organ_code
  AND sop.is_current = 1
ORDER BY pd.module_letter, pd.sort_order, pd.code;
```

> 继承链（`parent_profile_id`）更长时用视图 `v_param_value_effective`，它已递归展开。

### Q4 · 按器官 code 取全部一级辨识参数（物种区分度检索）

```sql
SELECT t.latin_name,
       sop.organ_code,
       MAX(CASE WHEN pd.code = 'outline_shape'       THEN pv.value_text END) AS outline_shape,
       MAX(CASE WHEN pd.code = 'length_width_ratio'  THEN pv.value_num   END) AS length_width_ratio,
       MAX(CASE WHEN pd.code = 'base_color'          THEN pv.value_json  END) AS base_color
FROM species_organ_profile sop
JOIN taxon t ON t.taxon_id = sop.taxon_id
JOIN param_value pv ON pv.profile_instance_id = sop.profile_instance_id AND pv.is_current = 1
JOIN parameter_def pd ON pd.code = pv.parameter_code
JOIN parameter_def_organ pdo ON pdo.parameter_code = pd.code
                         AND pdo.organ_code = sop.organ_code
                         AND pdo.progressive_level = 1     -- §8.2 器官特定一级
WHERE sop.organ_code = :organ_code AND sop.is_current = 1
GROUP BY t.taxon_id, t.latin_name, sop.organ_code
ORDER BY outline_shape, length_width_ratio;
```

### Q5 · 取某 generation_recipe 复现所需全部输入

```sql
SELECT gr.recipe_id, gr.seed, gr.code_version, gr.overrides_json,
       rp.pipeline_version, rp.resolution_x, rp.resolution_y,
       rp.background_color, rp.lighting_preset, rp.output_layers,
       ap.name AS assembly_name, ap.global_seed AS assembly_seed,
       sop.profile_instance_id, sop.organ_code, sop.stage,
       sop.global_seed, sop.color_space, sop.orientation, sop.face, sop.uv_mode,
       t.latin_name
FROM generation_recipe gr
JOIN species_organ_profile sop ON sop.profile_instance_id = gr.profile_instance_id
JOIN taxon t ON t.taxon_id = sop.taxon_id
LEFT JOIN render_profile  rp ON rp.render_profile_id = gr.render_profile_id
LEFT JOIN assembly_profile ap ON ap.assembly_id = gr.assembly_id
WHERE gr.recipe_id = :recipe_id;
```

> **复现公式**（§6.1 / §10.4）：
> `assemble(assembly_profile, global_seed)` 是纯函数；
> 子种子按路径哈希派生 `sub_seed(global_seed, path) = hash32(global_seed ‖ "::" ‖ path) & 0x7FFFFFFF`。
> 相同 `profile_instance_id + seed + overrides_json + render_profile_id + code_version`
> ⇒ 相同输出。

### Q6 · 查某参数值的证据溯源链

```sql
SELECT t.latin_name, pd.code AS parameter_code, pd.label_cn,
       COALESCE(pv.value_num, pv.value_text, pv.value_json) AS value,
       pv.value_state, pv.confidence, pv.measured_value, pv.uncertainty,
       pv.estimate_basis, pv.is_estimated,
       e.source_type, e.citation, e.locator, e.field_path,
       e.url, e.license, e.access_date, e.supports_confidence,
       cs.session_id, cs.captured_at, cs.light_temperature_k, cs.lens_focal_mm,
       ia.asset_path
FROM species_organ_profile sop
JOIN taxon t          ON t.taxon_id = sop.taxon_id
JOIN param_value pv   ON pv.profile_instance_id = sop.profile_instance_id AND pv.is_current = 1
JOIN parameter_def pd ON pd.code = pv.parameter_code
LEFT JOIN evidence e        ON e.evidence_id = pv.evidence_id
LEFT JOIN capture_session cs ON cs.session_id = e.capture_session_id
LEFT JOIN image_asset ia     ON ia.asset_id = e.asset_id
WHERE t.taxon_id = :taxon_id AND pd.code = :parameter_code
  AND sop.is_current = 1;
```

### Q7 · 统计各模块的覆盖率（已填 / 总参数）

```sql
SELECT sop.organ_code,
       pd.module_letter AS module,
       COUNT(*) AS total_params,
       SUM(CASE WHEN pv.value_state = 'measured' THEN 1 ELSE 0 END) AS filled,
       ROUND(100.0 * SUM(CASE WHEN pv.value_state = 'measured' THEN 1 ELSE 0 END)
             / COUNT(*), 1) AS coverage_pct,
       SUM(CASE WHEN pv.confidence = 'A' THEN 1 ELSE 0 END) AS conf_A_measured,
       SUM(CASE WHEN pv.confidence = 'B' THEN 1 ELSE 0 END) AS conf_B_flora,
       SUM(CASE WHEN pv.confidence = 'C' THEN 1 ELSE 0 END) AS conf_C_engineering,
       SUM(CASE WHEN pv.confidence = 'D' THEN 1 ELSE 0 END) AS conf_D_placeholder
FROM species_organ_profile sop
JOIN param_value pv   ON pv.profile_instance_id = sop.profile_instance_id AND pv.is_current = 1
JOIN parameter_def pd ON pd.code = pv.parameter_code
WHERE sop.is_current = 1
GROUP BY sop.organ_code, pd.module_letter
ORDER BY sop.organ_code, pd.module_letter;
```

### Q8 · 找同轮廓形的候选物种（形近检索）

```sql
WITH petal AS (
    SELECT sop.taxon_id, t.latin_name,
           MAX(CASE WHEN pd.code = 'outline_shape'      THEN pv.value_text END) AS outline_shape,
           MAX(CASE WHEN pd.code = 'length_width_ratio' THEN pv.value_num   END) AS lwr
    FROM species_organ_profile sop
    JOIN taxon t          ON t.taxon_id = sop.taxon_id
    JOIN param_value pv   ON pv.profile_instance_id = sop.profile_instance_id AND pv.is_current = 1
    JOIN parameter_def pd ON pd.code = pv.parameter_code
    WHERE sop.organ_code = 'petal' AND sop.is_current = 1
    GROUP BY sop.taxon_id, t.latin_name
)
SELECT a.latin_name AS species_a, b.latin_name AS species_b,
       a.outline_shape, a.lwr AS lwr_a, b.lwr AS lwr_b,
       ROUND(ABS(a.lwr - b.lwr), 3) AS lwr_delta
FROM petal a JOIN petal b
  ON a.taxon_id < b.taxon_id AND a.outline_shape = b.outline_shape
WHERE ABS(a.lwr - b.lwr) < 0.25
ORDER BY a.outline_shape, lwr_delta;
```

### 附加 · 发布门禁（§4.2 规则 1 / §9.5）

```sql
-- ① D 级计数必须为 0 才可发布
SELECT COUNT(*) AS d_level_count
FROM param_value pv
JOIN species_organ_profile sop ON sop.profile_instance_id = pv.profile_instance_id
WHERE sop.is_current = 1 AND pv.confidence = 'D';

-- ② A/B 级必须挂指向自身的证据（§5.4 / V-21）
SELECT pv.parameter_code, pv.confidence
FROM param_value pv
WHERE pv.is_current = 1 AND pv.confidence IN ('A','B')
  AND (pv.evidence_id IS NULL
       OR NOT EXISTS (SELECT 1 FROM evidence e
                      WHERE e.evidence_id = pv.evidence_id
                        AND (e.field_path = '*' OR e.field_path LIKE '%' || pv.parameter_code || '%')));

-- ③ C 级必须携带推断依据（§4.2 规则 2 / V-20）
SELECT COUNT(*) FROM param_value
WHERE confidence = 'C' AND estimate_basis IS NULL;
```

---

## 4. 索引说明

| 索引 | 表 | 服务的查询 |
|---|---|---|
| `ux_taxon_rank_canonical` | taxon | 同秩次名去重 |
| `ux_taxon_powo_id` / `ux_taxon_wfo_id` / `ux_taxon_gbif_id` | taxon | 外部 id 反查（部分唯一索引） |
| `ix_taxon_parent` / `ix_taxon_accepted` | taxon | 阶元树遍历 / 接受名反查 |
| `ix_taxon_name_search` | taxon_name | 名称模糊检索 |
| `ix_param_def_organ` / `ix_param_def_level` / `ix_param_def_enum` | parameter_def | 单器官取参 / 一级辨识 / 枚举反查 |
| `ix_pdo_organ` | parameter_def_organ | 按器官取适用参数 |
| `ux_enum_value` | enum_value | 词表内取值唯一 |
| `ix_enum_ref` | enum_value | 按词表取全部取值 |
| `ix_evo_organ` | enum_value_organ | 按器官取允许枚举 |
| `ix_profile_organ` / `ix_profile_parent` | organ_profile | 器官模板列表 / 继承链 |
| `ux_sop_current` | species_organ_profile | **(taxon,organ,stage) 唯一 current**（部分唯一索引） |
| `ix_sop_taxon` / `ix_sop_profile` | species_organ_profile | 按物种 / 按模板反查 |
| `ix_variant_base` | species_stage_variant | 变体基档案反查 |
| `ix_pv_instance` | param_value | **Q1/Q3 按实例取参**（主查询路径） |
| `ix_pv_param` / `ix_pv_conf` / `ix_pv_evidence` | param_value | 按参数 / 按置信度 / 按证据反查 |
| `ix_pv_workqueue` | param_value | **Q2 补数队列**（confidence, parameter_code） |
| `ux_pv_current` | param_value | **(instance,param) 唯一 current**（部分唯一索引） |
| `ix_capture_date` / `ix_capture_taxon` | capture_session | 按日期 / 按物种 |
| `ix_asset_recipe` / `ix_asset_taxon` / `ix_asset_hash` | image_asset | 配方反查 / 物种反查 / 去重 |
| `ix_recipe_instance` / `ix_recipe_status` / `ix_recipe_hash` / `ix_recipe_parent` | generation_recipe | Q5 复现 / 队列 / 指纹去重 / 血缘 |
| `ix_changelog_entity` / `ix_changelog_date` | change_log | 血缘追溯 / 时间线 |
| `ix_assembly_parent` / `ix_assembly_seed` | assembly_profile | 父级反查 / 种子反查 |

**部分唯一索引**（`WHERE is_current = 1`）是 SQLite 的强项：既保证「同一物种/器官/阶段只有一个当前版本」，
又不阻止保留历史版本。

---

## 5. 模板态 vs 填充态 · 数据生命周期

这是本库最核心的设计。**同一张 `param_value` 长表同时承载两种状态**，
用 `profile_instance_id` 指向不同的父表来区分：

```
                  ┌──────────────────────────────────────────────┐
   模板态          │  param_value.profile_instance_id             │
  (Templated)     │    → organ_profile.profile_id                 │
                  │      value_state = 'unmeasured' 或 D 级占位    │
                  │      confidence = 'D'                          │
                  │      value_origin = 'template'                 │
                  └──────────────────────────────────────────────┘
                                     │  species_organ_profile.profile_id
                                     ▼
                  ┌──────────────────────────────────────────────┐
   填充态          │  param_value.profile_instance_id             │
  (Instantiated)  │    → species_organ_profile.profile_instance_id│
                  │      value_state = 'measured'                 │
                  │      confidence = 'A'|'B'|'C'                │
                  │      evidence_id → evidence                   │
                  └──────────────────────────────────────────────┘
```

### 5.1 生命周期

| 阶段 | 动作 | 落在哪 |
|---|---|---|
| ① 建模板 | 从 `organ_profile` 复制一份 → 写 `param_value`（`value_state='unmeasured'`，`confidence='D'`，`value_origin='template'`） | 模板态 |
| ② 建实例 | 建 `species_organ_profile` 行（`status='draft'`），`profile_id` 指向模板 | 实例行 |
| ③ 填值 | 从模板拷贝到实例，逐条改 `value_state='measured'` + 写 `confidence` + `evidence_id` + `estimate_basis` | 填充态 |
| ④ 复核 | `status` 依次 `draft → filled → reviewed → published` | 实例行 |
| ⑤ 派生 | 新版本行 `version+1`，旧行 `is_current=0`（不删，留血缘） | 实例行 |
| ⑥ 变体 | 同物种不同阶段 → 新建实例行（`stage` 不同）或 `species_stage_variant` | 实例行 |
| ⑦ 生成 | 建 `generation_recipe` → 跑管线 → 产出 `image_asset` | 资产层 |
| ⑧ 发布 | 跑 §3「发布门禁」三条查询（D 级 = 0 等） | — |

### 5.2 三条硬规则

1. **未填 ≠ 值为 0。**
   `value_state='unmeasured'` 表示「有这个东西但不知道值」→ 生成器走 §4.3 缺省回退链；
   `value_state='not_applicable'` 表示「这个东西不存在」→ 生成器不生成该结构；
   `value_state='measured'` + `value_num=0` 表示「**实测为 0**」→ 按实测值用。
   **三列全空 + `value_state` 显式声明**，这是 CHECK 约束强制的。

2. **C 级必带 `estimate_basis`；A/B 级必带指向自身的 evidence。**
   前者由 `ck_pv_estimate_basis` 强制；后者跨表，由发布门禁查询 + `verify.py` 检查。

3. **D 级不得进入正式产物。**
   `ck_pv_confidence_D_is_placeholder` 保证 D 级只能是模板占位（`value_origin='template'`），
   发布前用门禁查询确认 D 级计数为 0。

### 5.3 模板的继承与覆盖

`organ_profile.parent_profile_id` 构成继承链。合并优先级：

```
实例值（override_flag=1） > 实例值 > 最近父模板 > 更远父模板 > parameter_def.domain_default > 全局工程默认（§4.4）
```

`v_param_value_effective` 视图已递归展开继承链（深度上限 16），
输出 `value_scope` 标明每个值来自 `instance` / `template` / `inherited`。

---

## 6. 扩展点

### 6.1 加一个新器官

1. `docs/01-organ-taxonomy.md` §2.2 定 code（走 §15 变更流程）
2. `schemas/` 加对应 schema + 枚举词表
3. `templates/` 加空白实例
4. `db/seed_enums.sql`：`python3 db/gen_seed_enums.py` 自动补 `organ` 行
5. `db/seed_parameter_defs.sql`：`python3 db/gen_seed_parameter_defs.py` 自动补 `parameter_def` + `parameter_def_organ`
6. `db/seed_profiles.sql`：如需预置模板，加一行 `organ_profile`

**无需手改 DDL**——除非要新增表或列。

### 6.2 加一个新参数

1. 先在对应器官文档里写清 §5「四问」（怎么测 / 取值域 / 怎么算 / 怎么用）
2. 同步进 `schemas/<organ>.schema.json`
3. `python3 db/gen_seed_parameter_defs.py` → 自动落 `parameter_def` + `parameter_def_organ`
4. 若引入新枚举值 → 先在 `schemas/enums/<enum_ref>.json` 加，再 `python3 db/gen_seed_enums.py`

### 6.3 加一个新枚举词表

1. 在 `schemas/enums/<enum_ref>.json` 建文件（`enum_id` / `values[]`）
2. `python3 db/gen_seed_enums.py` → 自动落 `enum_value` + `enum_registry` + `enum_value_organ`
3. 窄化规则：在 `db/gen_seed_enums.py` 的 `ENUM_NARROWING` 中登记 `(enum_ref, organ_code) → 允许值集合`

### 6.4 加一个新模块

`parameter_def.module_letter` 的 CHECK 目前是 `A`–`H` + `X`。
新增模块（如 `I` 生态、`J` 物候）需：
1. 改 `ck_param_def_module`（`schema.sql` + `migrations/`）
2. 在 `gen_seed_parameter_defs.py` 的 `MODULE_LETTER` 中登记

---

## 7. 迁移路径 · SQLite → PostgreSQL

DDL 刻意取 SQLite / PG 语法交集，迁移时按下表改：

| SQLite 写法 | PostgreSQL 写法 | 说明 |
|---|---|---|
| `INTEGER PRIMARY KEY` | `GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY` | 保留显式 id 插入能力 |
| `TEXT` 存 JSON + `CHECK(json_valid(x))` | `JSONB` + 删 CHECK | PG 有原生 JSON 类型与 GIN 索引 |
| `INTEGER 0/1` + `CHECK IN (0,1)` | `BOOLEAN` | 改列类型后 CHECK 自动失效 |
| `TEXT` 存 ISO 时间 | `TIMESTAMPTZ` | 存 `TEXT` 也能跑，但 PG 下应转 |
| `TEXT` 存 `REAL` 数值 | `NUMERIC` | 浮点语义不同 |
| `PRAGMA foreign_keys = ON` | 无（PG 默认开启） | |
| `strftime('%Y-%m-%dT%H:%M:%SZ','now')` | `now()` | DEFAULT 表达式需改写 |
| `INSERT OR REPLACE` | `INSERT ... ON CONFLICT DO UPDATE` | **必须改**：REPLACE 会删行触发子表 FK 失败 |
| 部分唯一索引 `WHERE is_current = 1` | 同 | PG 原生支持 |
| `WITHOUT ROWID` / `AUTOINCREMENT` | — | **本库未使用** |

### 7.1 迁移步骤

```bash
# 1. 导出
sqlite3 plant_params.db .dump > plant_params.sql

# 2. 改写（手工或脚本）：
#    - INTEGER PRIMARY KEY → GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY
#    - 所有 JSON 列 → JSONB，删 json_valid CHECK
#    - 所有 0/1 列 → BOOLEAN，删对应 CHECK
#    - strftime(...) DEFAULT → now()::timestamptz
#    - INSERT OR REPLACE → INSERT ... ON CONFLICT ... DO UPDATE

# 3. 导入
psql plant_params < plant_params_migrated.sql
```

### 7.2 注意事项

1. **`INSERT OR REPLACE` 必须改写。** 本库的 `enum_value` / `enum_value_organ` /
   `organ` 有子表 FK，`OR REPLACE` 会先删父行 → 子表 FK 失败。已在 SQLite 侧改用
   `ON CONFLICT DO UPDATE`，迁移时保持不变。
2. **多态 FK 需要显式化。** `param_value.profile_instance_id` 指向两张表，
   SQLite 与 PG 都无法直接声明。迁移到 PG 后建议加一个
   `CHECK` 触发器或用两个独立列（`instance_kind` + 各自的 FK），
   或引入一个统一父表 `profile_instance`（推荐）。
3. **部分唯一索引**（`ux_sop_current` / `ux_pv_current`）PG 原生支持，无需改。
4. **递归 CTE**（`v_param_value_effective`）PG 12+ 支持 `WITH RECURSIVE`，语法一致。
5. **JSON 索引**：迁移后给 `overrides_json` / `distribution_json` / `params_json`
   加 GIN 索引以支撑按覆盖项检索。
6. **`json_valid()`** 在 PG 不存在，直接删 CHECK（JSONB 类型自带合法性保证）。
7. **字符集**：全部 UTF-8，无需额外处理；中文 label 正常存储。
8. **布尔转换**：`is_*` / `has_*` 语义列改 BOOLEAN 后，`value_num` 里的 0/1 仍保留
   （那是参数值，不是列）。

---

## 8. 验证

```bash
./db/build_check.sh              # 建库 → 灌种子 → 结构检查 → 跑 Q1–Q8
./db/build_check.sh --no-fixture # 只跑结构检查
python3 db/verify.py --fixture   # 只跑 python 验证（等价）
python3 db/verify.py --db /tmp/x.db --keep   # 保留库文件
```

`db/verify.py` 当前 **60/60 项检查全部通过**，覆盖：

- 建库（DDL 可执行）、种子灌入、**幂等性**（重复灌种子不产生重复行）
- 元规范一致性（§3.4 角度域 / §3.5 禁 `_pct` / §2.3 双轨 / §4.1 三态 /
  §4.2 置信度 / §5.2 弱来源 / §2.2.4 R-1+R-5 / §4.5 瓣片类统一 / §8.2 三级 / §12 版本 / §10 装配字段）
- CHECK 约束**真的会拒绝**非法插入（3 项实测）
- 与 `schemas/` 的**交叉一致性**（81 个词表逐一比对 + 55 个器官 code 集合比对）
- 模板态 / 填充态共存、无孤儿引用、视图三种来源可区分
- Q1–Q8 查询范式实跑并打印真实结果
- 索引命中验证（`EXPLAIN QUERY PLAN`）

### 8.1 与 `schemas/` 的一致性（防脱钩检查）

**这是本项目最强的一道防脱钩检查**，由 `db/verify.py` 自动执行：

| 检查 | 口径 | 当前结果 |
|---|---|---|
| `schemas/enums` 全部词表已入库 | 词表名集合相等（不是子集） | **81 / 81** |
| 枚举取值与 `schemas/enums` 完全一致 | 逐词表比对 `(enum_ref, value)` 集合 | **81 个词表逐一比对通过** |
| `organ.code` 集合 == `_common.organCode.enum` | 集合相等 | **55 / 55** |
| `param_value.confidence` ⊆ `confidence_level` 词表 | 子集检查 | **通过** |
| `parameter_def.enum_ref` 全部有对应词表 | 无悬空引用 | **悬空 0** |

配合 `db/gen_seed_enums.py --check` 与 `db/gen_seed_parameter_defs.py --check`，
可做到「schema 改了 → 种子立刻失配 → CI 报错」，杜绝 DB 与 JSON Schema 两套事实。

**注意**：`docs/01-organ-taxonomy.md` §2.2 的 55 个器官 code 与
`schemas/enums/organ_code.json` 已由 architect 与 organ-schemas **交叉验证、逐项一致、零差异**；
DB 的 `organ` 表与两者都对齐。

### 8.2 `examples/usage-db-queries.sql` 的字段名核对

`examples/usage-db-queries.sql`（lead 的写域）里的 8 条查询已逐字段核对。
**6 条直接可跑，2 条需改字段名**：

| 查询 | 问题 | 修正 |
|---|---|---|
| Q1 / Q2 / Q4 / Q5 / Q6 / Q7 | — | ✅ 直接可跑（已实测） |
| **Q3** | `op.profile_instance_id` 不存在 | → `op.profile_id`（`organ_profile` 的 PK 就是 `profile_id`） |
| **Q8** | CTE `petal` 未 `SELECT t.latin_name`，外层却引用 `a.latin_name` | CTE 内补 `JOIN taxon t ON t.taxon_id = sop.taxon_id` 并 `SELECT t.latin_name`；`GROUP BY` 加 `t.latin_name` |

两处修正版均已在本库实测执行通过。

### 8.3 种子文件是生成的，不要手改

| 文件 | 生成器 | 权威来源 |
|---|---|---|
| `db/seed_enums.sql` | `python3 db/gen_seed_enums.py` | `schemas/enums/*.json` + `docs/01-organ-taxonomy.md` §2.2 |
| `db/seed_parameter_defs.sql` | `python3 db/gen_seed_parameter_defs.py` | `schemas/*.schema.json` + `docs/00-meta-conventions.md` §8.2 |
| `db/seed_profiles.sql` | 手写 | §4.5 瓣片类模板骨架 |

生成器支持 `--check` 只校验不写：

```bash
python3 db/gen_seed_enums.py --check
python3 db/gen_seed_parameter_defs.py --check
```

---

## 9. 已知取舍与待确认点

| # | 取舍 / 疑问 | 当前处理 |
|---|---|---|
| 1 | `param_value.profile_instance_id` 多态引用 | 跨表多态 FK 在 SQLite/PG 都无法声明 → 不设 FK，靠 `verify.py` 孤儿检查。迁移 PG 时建议引入统一父表 `profile_instance` |
| 2 | `parameter_def.code` 全局唯一 vs 器官特定域 | 概念级唯一 + `parameter_def_organ` 多对多表承载器官特定 `progressive_level` 与适用范围 |
| 3 | `image_asset.recipe_id` 无 FK | SQLite 不支持 `ALTER TABLE ADD CONSTRAINT` → 迁移 PG 时补 FK |
| 4 | §4.7 器官专有字段（`whorl_index` / `fusion_depth` / `throat_length` / `rays_count` / `bract_position`） | `docs/01-organ-taxonomy.md` §4.7 有定义，但 `schemas/petal.schema.json` 尚未收录 → 当前由 `gen_seed_parameter_defs.py` 在 DB 侧补齐，并已新建 `schemas/enums/bract_position.json`。**待 organ-schemas 补进 schema 后可删生成器里的 `ORGAN_SPECIFIC_DEFS` 块** |
| 5 | `enum_value_organ` 的窄化清单 | 当前只有 `outline_shape` 对 `fruit`/`seed` 做了窄化示例，其余全开。完整窄化规则待 architect 在 §8 术语映射表给出 |
| 6 | `organ.default_orientation` / `default_face` | **已按 §9.3 修正**：根 / 根茎 / 鳞茎 / 球茎 / 块茎 = `tip_down`；茎 / 枝 / 花梗 / 花托 / 花轴 / 整株等 = `face='n_a'`；其余 = `apex_up` + `adaxial` |
| 7 | `render_profile.output_layers` | JSON 文本存储，未拆成关联表（当前输出层集合小且固定） |
| 8 | `generation_recipe.recipe_hash` | 字段已留但未由 DB 计算 → 由生成器在写入时计算并填入 |
