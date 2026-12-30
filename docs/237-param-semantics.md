# 237 · 参数语义索引：调什么 → 动哪些键 → 取到哪

> 生成：`python3 tools/gen_param_semantics.py`（分类是确定性正则，改契约后重跑，别手改）
> 上游：`docs/130`（人读手册）、`schemas/_creature_param_contract.json`（机读契约）

## 0. 一句话

参数不是一根根滑杆，是**九类语义**。先想「要它更垂/更密/更绒」，再按本文找对应的键组；
单独拉一根键经常没用（钟形 = 开角小 + 兜 + 内卷，只拉开角只是一个歪杯）。

## 1. 九类语义（按契约自动分类）

| 类 | 数量 | 管什么 | 代表键 |
|---|---|---|---|
| 数量 | 22 | 几个：花瓣/雄蕊/萼片/心皮/胚珠/节数/叶数 | `flower.petal_count`, `flower.whorls`, `inflorescence.bract_per_node`, `inflorescence.flower_count` |
| 姿态 | 43 | 怎么弯、朝哪、垂不垂 | `bud.bud_twist`, `flower.curl_gap_ratio`, `flower.curl_radius_ratio`, `flower.curl_start_ratio` |
| 形态 | 69 | 是什么形：叶形/尖基/缘型/卷叠/对称/花序型/横截面 | `bud.bud_crinkle`, `bud.bud_green_mix`, `bud.bud_shape`, `bud.bud_slenderness` |
| 密度 | 42 | 多密：节间、叶站、花密度、分枝保留率 | `flower_density`, `flower_leaf_clearance_mm`, `flower_roll_jitter_deg`, `flower_scale_jitter` |
| 表面/材质 | 48 | 表面与材质：脉、毛、棱、沟、噪声、粗糙度、蜡质、透明 | `flower.midrib_groove_ratio`, `flower.midrib_groove_width`, `flower.midrib_pigment`, `flower.midrib_pigment_strength` |
| 颜色 | 27 | 色相/明度/饱和/分布/喉部/光泽/蜡质 | `flower.ad_ab_color_ratio`, `flower.cuticle_waxiness`, `flower.pigment_class`, `flower.pigment_concentration` |
| 尺寸 | 77 | 多大：长度、直径、半径、角度、比值 | `flower.apex_arrest_length`, `flower.insertion_radius`, `flower.length_mm`, `flower.spiral_angle_deg` |
| 性能 | 5 | 代价：LOD、减面、拓扑档、采样间距 | `leaf.lowpoly_fold_deg`, `leaf.lowpoly_nu`, `leaf.lowpoly_nv`, `leaf.lowpoly_topology` |
| 结构 | 7 | 开关与拓扑：show_*、分枝级数、短枝、花梗、卡片 | `flower_mode`, `leaves_mode`, `stem.branch_order`, `stem.crown_mode` |

> 完整清单见同目录 JSON（`schemas/_param_semantics.json` 的 `classes`）。

## 2. 语义组合包（一个效果 = 一组键同向变）

阶梯是三段：**轻 / 中 / 重**，数值是绝对量。不确定就取「轻」，一次只动一个包。

### 直立

- 意图：整株不弯、枝条向上
- 键：`stem.curvature`、`stem.tilt_taper`、`stem.up_bias`、`stem.curvature_direction_deg`
- 阶梯：轻 `[0.01, 0.0, 0.0, 0]` ／ 中 `[0.04, 0.1, 0.2, 0]` ／ 重 `[0.08, 0.25, 0.4, 0]`
- 注意：现存 291 份 preset 的 curvature 中位 0.040 ⇒ 0.04 以内是「直」

### 垂枝

- 意图：枝梢下坠、整株拱形
- 键：`stem.curvature`、`stem.curvature_direction_deg`、`stem.tilt_taper`、`stem.tip_incurvature_deg`、`crown_form`
- 阶梯：轻 `[0.12, 90, 0.3, 10, "weeping"]` ／ 中 `[0.22, 90, 0.5, 25, "weeping"]` ／ 重 `[0.4, 70, 0.7, 45, "weeping"]`
- 注意：crown_form 只对木本生效；草本靠 curvature + tilt_taper

### 钟形花

- 意图：花被包成钟/筒，口小
- 键：`flower.opening_angle_deg`、`flower.petal_cup_deg`、`flower.tip_incurvature_deg`、`flower.petal_tip_inward_ratio`
- 阶梯：轻 `[25, 20, 20, 0.1]` ／ 中 `[15, 35, 40, 0.22]` ／ 重 `[8, 55, 60, 0.35]`
- 注意：开角 <30 才成钟；再配 cup>30 才有壁厚感

### 平展星花

- 意图：花瓣摊平、像星/盘
- 键：`flower.opening_angle_deg`、`flower.petal_cup_deg`、`flower.tip_incurvature_deg`、`flower.overlap_amount`
- 阶梯：轻 `[70, 5, -5, 0.05]` ／ 中 `[82, 0, -15, 0.15]` ／ 重 `[92, 0, -25, 0.28]`
- 注意：开角 >80 且 cup≈0；overlap 只在非镊合状（C22）

### 褶皱瓣

- 意图：瓣缘起伏、像绸子
- 键：`flower.margin_activity`、`flower.throat_wobble`、`flower.margin_curl_angle_deg`、`leaf.margin_irregularity`
- 阶梯：轻 `[0.15, 0.5, 5, 0.1]` ／ 中 `[0.35, 1.2, 12, 0.3]` ／ 重 `[0.6, 2.0, 25, 0.5]`
- 注意：margin_activity 是瓣缘生长量；叶缘是另一套（margin_irregularity）

### 齿缘叶

- 意图：叶缘锯齿明显
- 键：`leaf.margin_type`、`leaf.margin_depth`、`leaf.margin_frequency`、`leaf.margin_irregularity`
- 阶梯：轻 `["serrulate", 0.02, 18, 0.05]` ／ 中 `["serrate", 0.045, 26, 0.15]` ／ 重 `["dentate", 0.08, 34, 0.3]`
- 注意：margin_depth 是「占半宽比例」；>0.12 会破叶形

### 绒面

- 意图：表面有毛/哑光
- 键：`stem.pubescence_density`、`stem.pubescence_length`、`stem.surface_quality`、`flower.cuticle_waxiness`
- 阶梯：轻 `[0.15, 0.1, "matte", 0.2]` ／ 中 `[0.45, 0.25, "velvety", 0.35]` ／ 重 `[0.8, 0.45, "hairy", 0.55]`
- 注意：蜡质（cuticle_waxiness）与绒面互斥：高蜡质会压掉绒毛感

### 密花

- 意图：花序花多、排列紧
- 键：`inflorescence.flower_count`、`inflorescence.axis_length_mm`、`inflorescence.spread_deg`、`flower_density`
- 阶梯：轻 `[6, 90, 90, 0.5]` ／ 中 `[12, 140, 120, 1.0]` ／ 重 `[22, 200, 150, 2.0]`
- 注意：轴长必须随花数涨（≈ 花数×花长×0.9），否则花堆成团

### 粗壮

- 意图：茎粗、体量压得住
- 键：`stem.diameter_base`、`stem.stem_diameter_profile`、`leaf.leaf_thickness`、`stem.rib_depth_ratio`
- 阶梯：轻 `[0.02, -0.3, 0.003, 0.05]` ／ 中 `[0.04, -0.6, 0.006, 0.12]` ／ 重 `[0.07, -0.8, 0.012, 0.22]`
- 注意：diameter_base 是 ×ref_length；梢径必须 ≤ 基径（C06）

## 3. 反模式

| 想做的 | 别动 | 该动 |
|---|---|---|
| 花更「钟」 | 只拉开角 | 开角 + 兜 + 内卷 + 上部收拢（4 个键同向） |
| 整株更「直」 | 调 crown_form（只对木本） | `stem.curvature` 取 0.01–0.04 |
| 花更多 | 只调 `flower_count` | 同时给 `axis_length_mm`（≈花数×花长×0.9） |
| 叶更「厚」 | 只调 `leaf_thickness` | 厚度 + 蜡质 + 脉凸起（否则只是变平） |
| 色更「艳」 | 只调饱和度 | `pigment_class` 合法色相带 + 浓度 + 喉部对比 |
| 更「野」 | 整组参数乱调 | 只动「姿态」包，其余保持中性（偏离预算 ≤2 轴） |

## 4. 用法

```bash
python3 tools/gen_param_semantics.py            # 重建 JSON + 本文
python3 tools/gen_param_semantics.py --check     # 契约变了但没重跑 ⇒ exit 1
```
