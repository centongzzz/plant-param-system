# 236 · 造物线（Creature Forge）：先写签名，再落参数

> 日期：2026-11-28（v2，签名驱动）
> 读者：在本仓库做「快速造物」的 agent / 建模师。
> 定位：**从概念直接造参数**，不走调研卡、不建 taxonomy。物种不必存在。
> 与第一版的区别：v1 只换掉了 17 项根事实的来源，其余仍走配方中位数/引擎默认 ⇒ **换汤不换药**（用户 2026-11-28 指出）。v2 改为：**辨识度来自显式签名，不允许沉默落默认值**。
> 上游口径仍以 `docs/195`（链路）、`docs/212`（生产 prompt）、`docs/130`（参数手册）为准。

---

## 0.0 默认产出档（2026-11-29 起，一律按这个起飞）

| 项 | 取值 | 为什么 |
|---|---|---|
| 花瓣产线 | `flower_workflow = "blade"` | 片状低模，12 顶点/枚，α 卡或顶点色承载轮廓 |
| 叶片产线 | `leaf_mode = "blade"` | 与花瓣同一档，`.lowpoly_topology=grid12`（12 三角） |
| 茎枝优化 | `stem.twig_sides = -1`、`axial_spacing_mm = -1`、`ribbon_diameter_mm = -1` | docs/193 杠杆 1–3 全自动：按投影宽反算边数、按曲率反算环位、细枝转条带 |
| 花朵缩放 | `flower_scale = 1.0` | 配方自带的 1.8 只在整株生效，会和花朵 tab 差 1.8× |
| 顶生头状 | `stem.flower_stem.enabled = false` | 否则装配层留 8% 花茎段，花盘落在段首（茎顶高出一截） |
| 叶片卷曲 | `leaf.curl_turns ≤ 0` | 正卷朝近轴面（朝茎）⇒ 穿插；外卷取负 |

`tools/creature_swarm.py` 里已写成默认值；手写 brief 时也照这张表给 overrides。

## 0. 一句话链路

```
概念 → ① 定签名（6 轴，显式创作）
     → ② 选配方（只提供拓扑，不提供审美数值）
     → ③ AI 落参数（签名轴 100% 手写，守恒轴公式反算，其余按 seed）
     → ④ forge 编译 + 规则 R1–R15（含非默认率/骨架距离/批内多样性）
     → ⑤ 三闸（plant_check / precheck / measure）
     → ⑥ studio 预览（#preset=<slug>）→ 迭代 → 定稿
```

命令：

```bash
PY tools/creature_contract.py                            # 重建参数契约（元表变了才跑）
PY tools/creature_forge.py presets/_forge/<batch>.json   # 编译 + 规则 + 三闸 + studio 链接
```

---

## 1. 为什么 v1 是换汤不换药（实测证据）

对 196 份现存 preset 逐键统计（非 `_` 开头）：

| 键（形态签名轴） | 写了 | 不同值 | 最高频值 |
|---|---|---|---|
| `flower.auxin_peak_pos`（最宽处在哪） | 132 | **10** | `0.6` ×57（= 引擎默认） |
| `flower.margin_activity`（瓣缘褶皱） | 87 | **8** | `0.12` ×44 |
| `flower.pigment_pattern`（色素分布） | 156 | **5** | `uniform` ×122 |
| `stem.curvature`（整株弯曲） | 189 | **17** | `0.03` ×53 |

结论：**观感由默认值和科属中位数统治**。v1 只把 17 项根事实换成概念卡，这 17 项又基本是尺寸/计数（低显著量），所以辨识度不会改善。

根因是两种「派生」被混成一件事：

| | 内容 | 量级 | 处置 |
|---|---|---|---|
| **守恒派生** | 节数=轴长/节间长、叶宽=叶长/长宽比、梢径≤基径 | ~10 键 | **保留**（取消就几何错位），但它不决定观感 |
| **继承/风格派生** | 科属中位数、`_param_defaults.json` 的调色常量、区间内 seed | ~120 键 | **必须死**——它才是「换色号」的来源 |

v2 把参数分四类，按类给不同规矩：

| 类 | 量级 | 来源 | 规矩 |
|---|---|---|---|
| **签名轴** | ~57 键（6 轴） | **每只显式创作** | 禁继承、禁默认；未覆盖 ⇒ R12 报错 |
| **守恒轴** | ~10 键 | 公式反算 | 允许派生（不影响辨识度） |
| **服从轴** | ~80 键 | 由签名推导 / 配方拓扑 | 只能落在签名决定的范围内 |
| **氛围轴** | 其余 | seed | 允许兜底，但只在不被看见的量上（采样间距、噪声频率…） |

> 一句话：**观感必须是写出来的，不是推出来的**；推导只准发生在不改变形态识别的地方。

### 1.1 自由度在哪（重要）

造物线**不规定长什么样**，只规定「哪些量你必须自己定、哪些量必须守守恒」。

- 自由度：6 个轴里怎么组合、每个数值取多少、枚举选哪个、配色逻辑怎么走——全部由生成者（AI/人）决定，没有审美模板。
- 不自由的部分：契约的合法域（越界/死键）、物理守恒（节间/叶宽/锥度）、批内不能互为换色号。
- 换句话说：**参数空间是开放的，门禁只关门，不指路**。同一个 `liliaceae_bulb` 可以出垂铃、星花、长筒、漏斗、蝶形——只要参数写得出来。

---

## 2. 参数契约（唯一参数菜单）

**产物**：`schemas/_creature_param_contract.json`（340 项）
**生成器**：`tools/creature_contract.py`（元表 + schema + 引擎落点扫描，只读导入）

```bash
PY tools/creature_contract.py            # 重建
PY tools/creature_contract.py --check    # 元表/schema 变了但契约没更新 ⇒ exit 1
PY tools/creature_contract.py --json     # 路径 + 统计
```

统计（2026-11-28 实测）：`params_total 340 / wired 317 / dead 23`，其中
`dead_known_gap 15`（docs/109 真死键：芽/刺/年轮/毛被…）、`dead_without_gap 8`（`flower_maturity`、`inflorescence.axis_pattern`、`leaf.lowpoly_*`——引擎按变量名动态读，手册扫描漏判）。
与 `docs/130` 的 338/316/22 差 2：手册生成于元表增补前（缺 `per_node`、`bract_per_node`、`axis_pattern` 三行）。

**类型约定（preset 层，不是 UI 层）**：约 30 个 morph 数值键（`auxin_peak_pos`、`growth_anisotropy`、`cuticle_waxiness`、`throat_radius`…）在 preset 里必须写成**字符串**（`"0.5"`），schema 就是这么声明的，151 份现存 preset 也这么写。契约给 `type:"string" + numeric_string:true` + 数值 `min/max`，forge 的 R3 按浮点判范围、R4 只收字符串。

硬规矩：

1. 只写 `wired: true`；`dead_known_gap` 写了 ⇒ R2 error；`dead_without_gap` ⇒ R2 warn。
2. 范围/枚举/类型以契约（= schema）为准，不以配方里碰巧写的值为准。
3. `schemas/_creature_rules.json` 里 `conditions` 有前提的键，前提不成立别写（R5）。
4. 契约不许手改：改元表/schema ⇒ 重跑生成器。
5. `docs/130` 是人读版、可能滞后；判断「能不能写」以契约为准。

---

## 3. 造物卡（brief）与签名

```json
{
  "batch": "forge-001",
  "creatures": [{
    "slug": "umbra_lantern",
    "name_cn": "暗伞灯花",
    "recipe": "liliaceae_bulb",
    "concept": "沼泽边发淡青光的垂铃，40cm 高，剑形叶上翘",
    "life_form": "herb",
    "seed": 20261128,
    "signature_intent": "垂铃 / 冷青 / 上翘剑叶",
    "signature": {
      "stem.ref_length_mm": 400, "stem.axis_length": 1.0,
      "stem.curvature": 0.18, "stem.curvature_direction_deg": 270,
      "flower.opening_angle_deg": 12, "flower.tip_incurvature_deg": 45,
      "flower.petal_cup_deg": 32, "flower.petal_count": 6,
      "flower.base_color_hsl": "190,42,55", "flower.pigment_pattern": "throat_distinct",
      "leaf.length_width_ratio": 6.2, "leaf.outline_shape": "lanceolate",
      "stem.internode_length": 0.065, "inflorescence.flower_count": 14
    },
    "overrides": { "stem.diameter_base": 0.022, "leaf.count": 2 },
    "notes": "whorls=1，所以不写 whorl_*"
  }]
}
```

### 3.1 字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `slug` | ✓ | `^[a-z][a-z0-9_]{2,47}$`，落 `presets/<slug>.json` |
| `name_cn` | ✓ | 中文名（虚构也要起名） |
| `recipe` | ✓ | 26 配方之一，**只决定拓扑**（器官清单、连接方式），不决定观感 |
| `concept` | ✓ | 一句话概念，写进 `_forge.concept` |
| `seed` | ✓ | 整数；同 brief+seed ⇒ 同产物 |
| `life_form` | ✓ | `herb` / `woody` / `vine` / `rosette`（R8） |
| **`signature_intent`** | ✓ | 6–12 字，写进 `_forge`，人读的「这是什么」 |
| **`signature`** | ✓ | dotted 键→值；**至少覆盖 3 个轴、每轴 ≥2 键**（R12） |
| `overrides` | — | 非签名轴的补充值，同样过 R1–R5 |
| `notes` | — | 自用备注，不入 preset |

`signature` 与 `overrides` 合并后一起编译；区别只在**门禁**：签名键要过 R13（非默认率）、R14（骨架距离）、R15（批内多样性）。

### 3.2 六个签名轴（`schemas/_creature_rules.json` → `signature.axes`）

| 轴 | 管什么 | 代表键 |
|---|---|---|
| silhouette 轮廓 | 高矮粗细、冠形、分枝级数 | `stem.ref_length_mm/axis_length/diameter_base/diameter_tip/crown_form/branch_order/start_ratio/length_taper` |
| gesture 姿态 | 直/垂/扭/匍匐，主弯方向与量 | `stem.curvature/curvature_direction_deg/tilt_taper/up_bias`、`flower.tip_incurvature_deg/petal_cup_deg/petal_tip_inward_ratio` |
| flora 花构 | 枚数、轮、开角、兜、卷、叠压 | `flower.petal_count/whorls/opening_angle_deg/insertion_radius/overlap_amount/aestivation/growth_anisotropy/auxin_peak_pos/auxin_spread/margin_activity/apex_arrest_shape/lateral_growth_bias` |
| palette 色逻辑 | 色素族、色相、分布、喉部、光泽 | `base_color_hsl`、`flower.pigment_class/pigment_pattern/throat_radius/throat_sharpness/midrib_pigment/sheen_distribution/cuticle_waxiness` |
| surface 表面 | 叶形、叶缘、脉、蜡质 | `leaf.outline_shape/length_width_ratio/widest_point/margin_type/margin_depth/margin_frequency/curvature_deg/secondary_vein_count/apex/base` |
| rhythm 节奏 | 节间距、叶密度、花密度、簇形 | `stem.internode_length`、`leaf.count`、`leaf.leaf_arrangement`、`inflorescence.inflorescence_type/flower_count/spread_deg`、`flower_density` |

**取极端，不取中位**：数值与默认相对差 ≥10%，或落在元表区间外侧 30%；枚举 ≠ 默认。中位数是默认值的另一种写法。

### 3.3 配方选型（拓扑域）

| 结构 | recipe |
|---|---|
| 球根 / 基生叶 / 花葶 | `liliaceae_bulb` `amaryllidaceae` |
| 直立草本 + 穗/总状 | `plantaginaceae_digitalis` `lamiaceae_herb` `caryophyllaceae_herb` |
| 头状花序 | `asteraceae_herbacenter` |
| 禾草 / 竹（无花） | `poaceae_grass` `poaceae_bamboo` |
| 落叶乔木 | `rosaceae_tree` `theaceae_camellia` `magnoliaceae_magnolia` `sapindaceae_maple` |
| 常绿乔木 | `anacardiaceae` `moraceae_jackfruit` |
| 灌木 | `ericaceae_rhododendron` `oleaceae_syringa` `apocynaceae_shrub` `malvaceae_hibiscus` `myrtaceae_myrtle` |
| 藤本 | `convolvulaceae` `fabaceae_wisteria` |
| 肉质匍匐 / 草本变体 | `portulacaceae` `rosaceae_herb` |
| 裸子（无花） | `ginkgoaceae` |

结构键来自配方，不许自造；要新拓扑 ⇒ 在 `schemas/_preset_recipes.json` 加配方，不在 brief 里硬拼。

### 3.4 守恒公式（R7 会算）

| 量 | 公式 | 检查 |
|---|---|---|
| 叶宽 W | `leaf.ref_length_mm / leaf.length_width_ratio` | `W ≤ ref_length_mm`（lwr 是长/宽） |
| 节数 | `internode_count = round(axis_length / internode_length)` | `count×length/axis ∈ [0.85, 1.30]` |
| 锥度 | `diameter_tip ≤ diameter_base` | C06 |
| 花/株比 | `flower.length_mm × flower_scale ≤ 0.33 × 株高` | 超了 warn |

---

## 4. 编译（forge）

```bash
PY tools/creature_forge.py presets/_forge/forge-001.json            # 编译 + 规则 + 三闸
PY tools/creature_forge.py presets/_forge/forge-001.json --dry-run  # 只校验不落盘
PY tools/creature_forge.py <brief>.json --force                     # 覆盖同名
```

```
recipe 骨架（plant_recipe.materialize）
  + signature + overrides
  + 守恒派生（internode_count 强制反解 / 类型归一）
  + `_forge` 元数据
  → presets/<slug>.json（.tmp → schema 闸 → replace）
```

`_forge` 落盘时是**单元素列表**：

```json
"_forge": [{
  "schema_note": "落盘时包成 list：preset_schema_check 把所有 dict 型顶层键当器官分区，dict 会被逐键报未知键",
  "batch": "forge-001", "slug": "umbra_lantern", "concept": "…",
  "signature_intent": "垂铃 / 冷青 / 上翘剑叶",
  "seed": 20261128, "generated_at": "2024-…（由 seed 派生）",
  "rules_version": "1.0",
  "source": {"recipe": "liliaceae_bulb", "contract": "sha256:…", "forged_by": "tools/creature_forge.py"}
}]
```

**幂等**：同 brief + 同 seed 两次编译，落盘字节一致（时间只进报告）。

---

## 5. 规则 R1–R15

数据：`schemas/_creature_rules.json`（conditions / signature / life_form / budget / baseline_red / naming / provenance）。

| 编号 | 判据 | 严重度 | 依据 |
|---|---|---|---|
| R1 | 未知键（不在契约、配方骨架、schema） | error | 拼错键 = 静默不生效 |
| R2 | 死键：`dead_known_gap` ⇒ error；`dead_without_gap` ⇒ warn | error/warn | docs/130 + 契约 stats |
| R3 | 越界 / 枚举非法 | error | schema 区间（数字字符串按浮点判） |
| R4 | 类型不符（morph 键必须写 `"0.5"` 这种字符串） | error | preset 层约定 |
| R5 | 适用条件不成立还写非默认值 | warn（造物允许，只是不生效） | docs/130「适用条件」 |
| R6 | 植物学矛盾（C01–C33）：**只有结构性 4 条阻断**（C06 倒锥 / C31 轴比茎粗 / C32 接缝 / C33 区间重叠），其余=建议 | error/warn | 造物不要求植物学成立（§5.1） |
| R7 | 派生不守恒（叶宽/节间/锥度/花株比） | error/warn | §3.4 |
| R8 | 生活型混搭（草本写 `spur_*`/`crown_*`；木本 1 级枝；草本 >1.5m） | warn | 造物允许混搭；只提示可能不生效 |
| R9 | 预算（`max_branches`>60000、叶站>80、花瓣总数>100、花数>400） | error/warn | docs/165 + 手册区间 |
| R10 | 无花一致性（`flower_mode=none` 却有 flower/organ/inflorescence 段） | error | 无花种不许保留低模花 |
| R11 | 溯源/命名（seed 缺失、slug 非法/重名、`_forge` 不完整） | error | §4 |
| **R7-whorl** | `petal_count` 是**每轮**枚数，骨架 `whorls>1` 会把总数翻倍 | warn | 写 `whorls=1` 或按轮折算 |
| **R12** | **签名覆盖**：缺 `signature`、轴数 <3、某轴键数 <2 | error | §3.2 |
| **R13** | **非默认率**：签名键偏离默认（数值 ≥10% 或区间外侧 30%，枚举 ≠ 默认）的比例 < 0.80 | error | 实测默认值统治（§1） |
| **R14** | **骨架距离**：与同配方基线在共有签名键上的平均 |Δ| < 0.15 | error | 防「配方复制品」 |
| **R15** | **批内多样性**：两两最小距离 <0.15 ⇒ error；任一对 <0.08 ⇒ 额外 error「换色号」 | error | 防 20 只同款换色 |

**距离怎么算**（`vec_distance`）：数值键取「按元表区间归一化的差」与「相对差（按对比值 5% 饱和）」**两者较大者**——否则 `petal_count` 6→5 在 3–100 区间里只值 0.01，观感差一整轮却判不出；枚举不同 = 1。

### 5.1 基线红灯（配方债不记到造物头上）

26 个配方里 17 个单跑冲突闸就红（C05 花丝长 vs 花冠、C08 叶曲率 >8°、C10 伞形朵数），那是配方层的债。forge 对每个 recipe 先编译「不带 overrides 的基线」并跑一次闸，缓存结果；造物的红若与基线同 `(rule_id, 键, 值)` ⇒ 降为 warn 并标 `baseline:true`；基线没有的新红 ⇒ error。`baseline_red.targets.baseline_red_max = 0.0`。

另有一条**建议策略**（`schemas/_creature_rules.json` → `advisory`）：造物不是还原植物。C 类冲突、生活型混搭、写了不生效的键一律 `warn`；**阻断只有四类**：几何会破的结构性冲突、死键（真不生效）、越界/类型/枚举、守恒破。`plant_check` 若只红在植物学冲突上，forge 把该闸降为 warn 并注明「造物可保留」。

---

## 6. 闸与预览

### 6.1 三道闸

```bash
PY tools/plant_check.py <slug>                    # 完备性 / 合法性 / 冲突
PY tools/plant_precheck.py <slug>                 # 0.4s 静态：线路配对 / 生效性 / 五杠杆（exit 2 阻塞）
PY tools/plant_measure.py <slug> --leaf-lod 12    # 规模闭式：叶数 / 枝数 / 三角
```

全绿才可预览。不要用 `plant_build.py` 当验收（只出 mesh，不是交付）。

### 6.2 studio（主控制面）

落盘即出现在下拉（`/api/presets`，`_` 开头被过滤）。深链是 **hash**：

```
http://127.0.0.1:8770/plant-studio.html#preset=<slug>
```

- 左栏七部位 = 契约七 section；灰点 = 该 preset 没这个部位。
- 页面只做观感迭代；落地用「存为变体」（`POST /api/preset-save`，保留 `_forge`），存完必须回头跑 §6.1。

### 6.3 报告

`presets/_forge/<batch>.report.json`：

```json
{"batch":"forge-001","rules_version":"1.0",
 "stats":{"total":3,"ok":3,"fail":0,"errors":0,"warns":2,
          "batch_min_distance":0.31,"duplicate_pairs":[]},
 "creatures":[{"slug":"umbra_lantern","ok":true,
   "metrics":{"non_default_rate":0.87,"skeleton_distance":0.42,"axes_covered":6},
   "findings":[{"id":"R6","severity":"warn","baseline":true,"msg":"C05 花丝 10 < 花冠 45（配方骨架自带）"}],
   "gates":{"plant_check":{"exit":0},"precheck":{"exit":0},"measure":{"exit":0}},
   "studio_url":"http://127.0.0.1:8770/plant-studio.html#preset=umbra_lantern"}]}
```

---

## 7. 批量协议（AI 填参数的正确姿势）

### 7.1 每只造物 7 步

1. **写签名意图**（6–12 字）：这只跟别人哪里不一样。
2. **选拓扑**（recipe）：树/草/藤/莲座/禾草。
3. **写签名**（≥3 轴、每轴 ≥2 键）：数值取区间外侧 30%，或与默认差 ≥10%。
4. **补守恒**：叶宽、节数按 §3.4 反算，别手填互斥量。
5. **补非签名**：`overrides` 只补签名没覆盖的量（器官数、花梗、密度）。
6. **自检**：`--dry-run`，把 R1–R15 的 error 清零、warn 逐条给理由。
7. **落盘 + 三闸 + studio 链接**；一批跑完看 `batch_min_distance`。

### 7.2 防错

| 反模式 | 后果 | 正确做法 |
|---|---|---|
| 签名取默认值/中位 | R13 红；出来就是默认株 | 取极端或明确写「为什么取中间」 |
| 20 只同配方只改色 | R15「换色号」 | 一批至少 3 种拓扑 × 3 种姿态 |
| 写死键（芽/刺/年轮） | R2 | 只写 `wired:true` |
| `whorls=1` 写 `whorl_*` | R5 | 先加轮数或别写 |
| 叶长宽比按宽/长填 | R7 叶细如针 | `lwr = 长/宽` |
| 只改 `internode_length` | 叶站错位 | 用 §3.4 反算 count |
| 草本套 `spur_*`/`crown_*` | R8 | 换 `*_herb` 配方 |

### 7.3 给 AI 的批量生成提示词（复制即用）

```text
你是「造物签名生成器」。任务：把 N 条概念写成造物卡 JSON（格式见 docs/236 §3），不改代码、不查文献。

每只必须写：slug / name_cn / recipe / concept / life_form / seed / signature_intent / signature。
signature 必须覆盖 ≥3 个轴、每轴 ≥2 个键，键只能来自 schemas/_creature_rules.json 的 signature.axes；
值必须取极端（与默认相对差 ≥10%，或落在元表区间外侧 30%），枚举必须 ≠ 默认值。

硬规则：R1 不自造键；R2 不写 wired=false（stem.bud_* / spine_* / ring_* 一律不写）；
R3 在 min/max 或 enum 内；R4 morph 类写字符串 "0.5"；R5 有适用条件的键前提不成立就不写；
R7 叶宽=叶长/长宽比且≤叶长、节数=round(轴长/节间长)、梢径≤基径；
R8 草本不写 stem.spur_* / stem.crown_*；R9 max_branches≤60000、叶站≤80、花瓣总数≤100；
R10 flower_mode=none 不写 flower/organ/inflorescence；
R12 签名轴数≥3 且每轴≥2 键；R13 非默认率≥80%；R14 与配方骨架距离≥0.15；
R15 批内任意两两距离≥0.15，<0.08 视为「换色号」必须重做。

自检：PY tools/creature_forge.py <batch>.json --dry-run，把 error 清零、warn 逐条解释；
再落盘 + 三闸；把每只的 studio_url 和 metrics 贴回来。

禁止：手写 preset 结构、抄别的造物数值、用中位值凑、跳闸出资产、一只失败就整批放弃。
```

---

## 8. 迭代与定稿

```
forge 落盘 → studio 看形态（先整株再看花头）→ 页面调参 →「存为变体」
→ 改动回写 brief 的 signature/overrides（brief 才是可重生成的源）
→ 三闸 + measure → 定稿
```

导出（造物线不走 `plant_chain --deliver`，它硬要求 taxonomy + 调研卡）：

```bash
PY tools/plant_produce.py <slug> --no-render                # 只出 PLY
PY tools/plant_produce.py <slug> --cinematic --samples 128  # 资产 + 电影级渲染
PY tools/glb_preview.sh url exports/<slug>/<file>.glb       # GLB 局域网链接（交付必给）
```

要把造物升格成「登记物种」再走 chain，需补 taxonomy + 调研卡——那是另一条决策。

---

## 9. 反模式

1. 不写签名直接靠 recipe+seed ⇒ R12 红（也不该允许）。
2. 把签名写成默认值 ⇒ R13 红。
3. 一批只换配色 ⇒ R15 红。
4. 手写 preset 结构、跨配方抄数值、用中值凑。
5. 用 `plant_build.py` 截图当验收。
6. 跳过 `_forge` 溯源块。

---

## 10. 文件与验收

| 文件 | 作用 |
|---|---|
| `tools/creature_contract.py` | 参数契约生成器 |
| `schemas/_creature_param_contract.json` | 机读参数菜单（340 项，317 wired / 23 dead） |
| `schemas/_creature_rules.json` | 规则数据：conditions / signature / life_form / budget / baseline_red / naming |
| `tools/creature_forge.py` | 造物编译器 + R1–R15 + 三闸 + studio 深链 |
| `presets/_forge/<batch>.json` | 造物卡（batch 输入） |
| `presets/_forge/<batch>.report.json` | 编译报告（findings / metrics / gates / studio_url） |
| `presets/<slug>.json` | 产物 preset（带 `_forge`） |

验收：

```bash
PY tools/creature_contract.py --check
PY tools/creature_forge.py presets/_forge/forge-001.json    # 全绿，且 metrics.non_default_rate ≥ 0.80
PY tools/plant_check.py <slug>
curl -s "http://127.0.0.1:8770/api/presets" | grep <slug>
```

## 版本备份（每改一轮都存）

调形时最常发生的事：**上一版更好看，但被后面的改动覆盖了**。所以每一轮参数改动之后、
看效果之前/之后都先存一版：

```bash
python3 tools/preset_snapshot.py <slug> --tag <一句话> --note "<说明>" --shot <截图名>
python3 tools/preset_snapshot.py <slug> --list          # 看所有版本
python3 tools/preset_snapshot.py <slug> --restore v02   # 回到某一版
```

- 落盘：`presets/_versions/<slug>/vNN__<tag>.json` + `manifest.json`
  （含时间、三角/枝/叶/花/株高/冠幅六项统计、截图名）
- 只存 JSON + 元数据，**不拷图片**（图片留在 `exports/shots/`，靠 manifest 里的名字对应）
- 统计是抓当时 `/api/plant` 的活值，服务没开则跳过（记 error）
