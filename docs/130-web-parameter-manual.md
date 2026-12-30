# 130 · Web 端参数手册（滑动条 / 下拉 / 颜色 / 曲线 → 3D 塑形）

> 生成：`python3 tools/gen_param_manual.py`（控件清单来自 `tools/web_preview_server.py` 的元表，枚举中文名与植物学出处来自 `schemas/enums/*.json`，落点是在 `engine/` 里检索到的真实消费位置）

> **状态列**：✅ 已接线 = 引擎真的会读（`落点`列有 file:line）；⚠️ **未接线** = UI/schema 里有、引擎不读 ⇒ **写进 preset 不生效**（死键）。未接线项按「路线图」看待：**别写进 preset，也别当作已实现**。

> 读法：**每个可调项 = 一条 3D 塑形指令**。"适用条件"列写的是这个参数在什么组合下才起作用（引擎声明，见 `engine/*/applicable_*`）。

> **统计（自动）**：带状态列的可调项 **338** 个 —— ✅ 已接线 **316** / ⚠️ 未接线 **22**（含 docs/109 已知缺口）。另有 8 个「开关 / 颜色」项无状态列（见文末各自小节）。未接线 = UI 有、引擎不读 ⇒ **写进 preset 不生效**。

## 0. 参数分五层

| 层 | 改它会动什么 | 典型参数 |
|---|---|---|
| L1 形态场 | 瓣/叶**自身的表面**（长宽、弯、沟、褶）| `growth_anisotropy` `lateral_growth_bias` `margin_activity` |
| L2 构型 | 花被之间的**空间关系**（数、轮、张角、叠压）| `petal_count` `opening_angle_deg` `aestivation` |
| L3 器官 | 萼/雄/雌/蜜腺/胚珠等**器官实体** | `n_sepal` `stamen_count` `ovary_position` |
| L4 装配 | 器官在**植株上的位置**（着生、撒点、花梗）| `flower_mode` `flower_peduncle_mm` `internode_count` |
| L5 材质 | 颜色 / 粗糙度 / 透光 | `base_color_hsl` `cuticle_waxiness` `pigment_class` |

## 1. 颜色、曲线、字符串类输入（不是滑杆，但同样进 3D）

| 输入 | 格式 | 3D 作用 | 落点 |
|---|---|---|---|
| `base_color_hsl` 等颜色串 | `"H,S,L"` | 顶点基色；色相会被**色素族合法区间**夹住（花青素 250–380 等）| `engine/morph/pigment.py` |
| `longitudinal_curve` | `"v:val[:slope],…"` | 沿瓣长的**轴线 z 剖面**（曲线直接就是形状）| `engine/morph/fields.py` |
| `transverse_curve` | 同上 | 截面的**兜形剖面**（左右对称，中脉锚定）| `engine/morph/build.py` |
| `style_curve` / `filament_curve` | 数值 | 花柱 / 花丝的弯曲量 | `engine/flower/organs.py` |
| `organ.show_*` | `True/False` | 器官**建不建**（萼/蜜腺/胚珠/花梗/雄蕊/雌蕊/苞片/花托）| `engine/flower/full.py` |
| `flower_mode` | `terminal/axillary/both…` | 单花顶生还是腋生簇生 ⇒ 走**不同装配通道** | `tools/web_preview_server.py` |
| `flower_maturity` | `0–1` | 成熟度轴：开合角 / 瓣长 / 绿色素一起插值 | `engine/flower/full.py` |

## 花被 · 形态（morph）

| 参数 | 控件 | 取值域 / 枚举 | 默认 | 3D 塑形作用 | 引擎落点 | 适用条件 | 状态 |
|---|---|---|---|---|---|---|---|
| `apex_arrest_shape`<br>先端形态 | 下拉 | `obtuse`（钝圆）、`rounded`（圆形）、`acute`（急尖）、`acuminate`（渐尖）、`truncate`（截形）、`emarginate`（微凹）、`retuse`（微缺）、`obcordate`（倒心形）、`tridentate`（三浅齿）、`bifid`（二裂） | `obtuse` | 先端形态 → 瓣尖形状（钝/尖/凹头/二裂…） | `engine/morph/fields.py:204` / `engine/morph/sources.py:287` | 总是 | ✅ 已接线 |
| `base_arrest_shape`<br>基部形态 | 下拉 | `rounded`（圆形）、`cuneate`（楔形）、`attenuate`（渐狭）、`clawed`（爪状）、`cordate`（心形）、`truncate`（截形）、`oblique`（偏斜） | `attenuate` | 基部形态 → 瓣基形状（楔/渐狭/爪/心形…） | `engine/morph/fields.py:205` / `engine/morph/sources.py:288` | 总是 | ✅ 已接线 |
| `pigment_pattern`<br>色素分布 | 下拉 | `uniform`（均匀）、`tip_heavy`、`base_heavy`（基部浓）、`margin_heavy`、`throat_distinct` | `base_heavy` | 色素分布 → 色素在瓣面上的分布（均匀/尖浓/基浓/缘浓/喉异） | `engine/morph/pigment.py:212` / `engine/morph/sources.py:399` | 总是 | ✅ 已接线 |
| `sheen_distribution`<br>绒光分布 | 下拉 | `none`、`uniform`（均匀）、`base`（集中基部）、`margin`（集中边缘）、`center` | `base` | 绒光分布 → 绒毛高光出现在瓣的哪一部分 | `engine/morph/pigment.py:333` / `engine/flower/full.py:530` | 总是 | ✅ 已接线 |
| `pigment_class`<br>色素类别 | 下拉 | `anthocyanin`（花青素）、`carotenoid`（类胡萝卜素）、`flavonoid`（黄酮/黄酮醇/查耳酮）、`betalain`（甜菜色素）、`chlorophyll`（叶绿素） | `anthocyanin` | 色素类别 → 决定色相**合法区间**（花青素/类胡萝卜素/叶绿素…） | `engine/morph/pigment.py:243` / `engine/morph/sources.py:403` | 总是 | ✅ 已接线 |
| `midrib_pigment`<br>中脉色素 | 下拉 | `none`（无算法差异）、`anthocyanin_vein`、`carotenoid_guide`、`chlorophyll_retained`、`depigmented` | `anthocyanin_vein` | 中脉色素 → 中脉保留哪种色素（引导线/失色） | `engine/morph/pigment.py:99` / `engine/flower/full.py:528` | 总是 | ✅ 已接线 |
| `throat_sharpness`<br>喉部过渡带 | 下拉 | `sharp`、`soft`、`graded`、`diffused` | `soft` | 喉部过渡带 → 白斑边界是突变还是渐变 | `engine/morph/pigment.py:165` | 总是 | ✅ 已接线 |
| `throat_irregularity`<br>喉部不规则 | 下拉 | `none`（无算法差异）、`subtle`、`lobed`、`erose`、`vein_banded` | `subtle` | 喉部不规则 → 白斑边缘的不规则程度 | `engine/morph/pigment.py:189` | 总是 | ✅ 已接线 |
| `auxin_peak_pos`<br>生长素峰值位置 | 滑杆 | `0.05 … 0.95`（步长 0.002） | `0.6` | 生长素沿瓣长的峰值位置 → 决定**最宽处**在哪（瓣的基本形） | `engine/morph/fields.py:196` / `engine/morph/sources.py:164` | 总是 | ✅ 已接线 |
| `auxin_spread`<br>生长素扩散宽度 | 滑杆 | `0.05 … 0.8`（步长 0.002） | `0.35` | 生长素峰值的弥散宽度 → 决定从最宽处向两端收得多快 | `engine/morph/fields.py:196` / `engine/morph/sources.py:165` | 总是 | ✅ 已接线 |
| `length_mm`<br>瓣长 (mm) | 滑杆 | `5 … 200`（步长 1） | `30` | 花被形态（morph 场） | `engine/morph_render.py:58` / `engine/morph/bake.py:37` | 总是 | ✅ 已接线 |
| `growth_anisotropy`<br>长宽比（各向异性） | 滑杆 | `1 … 6`（步长 0.05） | `1.6` | 纵向 vs 横向生长比 → 瓣长/瓣宽（花瓣的长宽比） | `engine/morph/fields.py:227` / `engine/morph/pigment.py:143` | 总是 | ✅ 已接线 |
| `margin_activity`<br>边缘分生组织活性 | 滑杆 | `0 … 0.8`（步长 0.002） | `0.32` | 边缘分生组织活性 → 边缘生长量 → 瓣缘起伏/褶皱 | `engine/morph/fields.py:201` / `engine/morph/sources.py:167` | 总是 | ✅ 已接线 |
| `polarity_ad_ab`<br>上下表皮分化强度 | 滑杆 | `0 … 1`（步长 0.002） | `0.45` | 上下表皮分化差 → 表面弯曲方向与曲率（哪一面鼓、哪一面凹） | `engine/morph/fields.py:260` / `engine/morph/pigment.py:336` | 总是 | ✅ 已接线 |
| `lateral_growth_bias`<br>左右生长差 | 滑杆 | `-1 … 1`（步长 0.002） | `0` | 左右生长差 → **横截面**卷曲（兜形/筒形），滑杆模式 | `engine/morph/fields.py:236` / `engine/morph/sources.py:323` | 总是 | ✅ 已接线 |
| `longitudinal_growth_bias`<br>纵向生长差·弓形（旧通道） | 滑杆 | `-1 … 1`（步长 0.002） | `0.15` | 纵向生长差 → 沿瓣长的**弓形/反折**，滑杆模式 | `engine/morph/fields.py:261` / `engine/morph/sources.py:168` | 总是 | ✅ 已接线 |
| `curl_radius_ratio`<br>瓣尖卷曲·半径 (×瓣长，上限0.9) | 滑杆 | `0 … 0.9`（步长 0.005） | `0.1` | 瓣尖卷曲的**卷曲半径/瓣长**（≤0.9）。实际半径会被瓣长容量自动收紧以容纳圈数 | `engine/morph/curl.py:48` / `engine/morph/sources.py:175` | 总是 | ✅ 已接线 |
| `curl_turns`<br>瓣尖卷曲·程度 (圈数；正=向内卷 负=外翻) | 滑杆 | `-2.5 … 2.5`（步长 0.05） | `0` | 瓣尖卷曲的**圈数**（1圈=360°，滑杆 ±2.5 圈）；正=向近轴面内卷、负=向远轴面外翻 | `engine/morph/curl.py:47` / `engine/morph/sources.py:176` | 总是 | ✅ 已接线 |
| `curl_start_ratio`<br>瓣尖卷曲·起卷位置 (基部平直段占比，0=自动) | 滑杆 | `0 … 0.9`（步长 0.01） | `0` | 起卷位置 = 基部保持平直的瓣长占比（0=自动：由卷曲量反推直段长度） | `engine/morph/curl.py:101` / `engine/morph/sources.py:177` | 总是 | ✅ 已接线 |
| `curl_gap_ratio`<br>瓣尖卷曲·圈间隙 (×瓣厚，≥0 不穿插) | 滑杆 | `0 … 1`（步长 0.02） | `0.3` | 相邻圈的净间隙/瓣厚（螺距=瓣厚×(1+gap)）⇒ ≥0 即构造上**不穿插** | `engine/morph/curl.py:94` / `engine/morph/sources.py:178` | 总是 | ✅ 已接线 |
| `apex_arrest_length`<br>先端抑制前沿长度 | 滑杆 | `0.02 … 0.9`（步长 0.002） | `0.28` | 先端抑制前沿长度 → 瓣尖**被抑制**的范围（尖钝） | `engine/morph/fields.py:204` / `engine/morph/pigment.py:198` | 总是 | ✅ 已接线 |
| `arrest_indent`<br>先端中央凹陷 | 滑杆 | `0 … 0.8`（步长 0.002） | `0` | 先端中央凹陷深度 → 瓣尖缺口/凹头 | `engine/morph/fields.py:204` / `engine/flower/bud.py:125` | 总是 | ✅ 已接线 |
| `thickness_center_mm`<br>中心厚度 (mm) | 滑杆 | `0.05 … 2`（步长 0.01） | `0.35` | 瓣身中线厚度 → 厚度场与透光 | `engine/morph/curl.py:93` / `engine/morph/fields.py:245` | 总是 | ✅ 已接线 |
| `thickness_tip_ratio`<br>先端/基部厚度比 | 滑杆 | `0.1 … 1`（步长 0.01） | `0.55` | 先端/基部厚度比 → 瓣尖是变薄还是保持厚 | `engine/morph/fields.py:243` / `engine/morph/sources.py:201` | 总是 | ✅ 已接线 |
| `midrib_groove_ratio`<br>中线纵沟深度比 | 滑杆 | `0 … 1.5`（步长 0.02） | `0.55` | 中脉纵沟深度 → 正面中线凹槽（花脉沟） | `engine/morph/fields.py:370` / `engine/morph/sources.py:212` | 总是 | ✅ 已接线 |
| `midrib_groove_width`<br>中线纵沟半宽 | 滑杆 | `0.01 … 0.5`（步长 0.005） | `0.055` | 中脉纵沟半宽 → 凹槽的宽窄 | `engine/morph/fields.py:372` / `engine/morph/pigment.py:152` | 总是 | ✅ 已接线 |
| `twist_gradient`<br>螺旋扭转 | 滑杆 | `-1 … 1`（步长 0.02） | `0` | 沿瓣长的螺旋扭转 → 瓣片绕自身轴的旋转量 | `engine/morph/fields.py:400` / `engine/morph/sources.py:342` | 总是 | ✅ 已接线 |
| `pigment_concentration`<br>色素浓度 | 滑杆 | `0 … 1`（步长 0.01） | `0.55` | 色素浓度 → 顶点色饱和度 | `engine/morph/pigment.py:254` / `engine/morph/sources.py:218` | 总是 | ✅ 已接线 |
| `ad_ab_color_ratio`<br>正反面色差 | 滑杆 | `0 … 1`（步长 0.01） | `0.42` | 正/背面色差 → 背面少色素、更亮（**单面网格上看不到**） | `engine/morph/pigment.py:306` / `engine/morph/sources.py:226` | ⚠ 花瓣为单面网格 ⇒ 背面色差只在双面网格（叶）上可见 | ✅ 已接线 |
| `cuticle_waxiness`<br>蜡质层（粗糙度） | 滑杆 | `0 … 1`（步长 0.01） | `0.35` | 蜡质层 → 粗糙度降低 + 高光增强（材质层） | `engine/morph/pigment.py:315` / `engine/morph/sources.py:234` | 总是 | ✅ 已接线 |
| `midrib_pigment_strength`<br>中脉色素强度 | 滑杆 | `0 … 1`（步长 0.01） | `0.55` | 中脉色素强度 → 中脉着色深浅 | `engine/morph/pigment.py:297` / `engine/morph/sources.py:230` | 总是 | ✅ 已接线 |
| `throat_radius`<br>喉部白区范围 | 滑杆 | `0.05 … 0.7`（步长 0.005） | `0.26` | 喉部白区范围 → 花心白斑大小 | `engine/morph/pigment.py:147` / `engine/morph/sources.py:221` | 总是 | ✅ 已接线 |
| `throat_wobble`<br>前沿不规则幅度 | 滑杆 | `0 … 2.5`（步长 0.05） | `1` | 喉部前沿不规则幅度 → 白斑边缘的波浪 | `engine/morph/pigment.py:206` | 总是 | ✅ 已接线 |

## 花朵 · 构型

| 参数 | 控件 | 取值域 / 枚举 | 默认 | 3D 塑形作用 | 引擎落点 | 适用条件 | 状态 |
|---|---|---|---|---|---|---|---|
| `whorl_z_mode`<br>轮间着生高度 | 下拉 | `flat`（平花托）、`dome`（隆起花托）、`cup`（杯状花托）、`staggered`（交错着生） | `flat` | 花朵构型 | `engine/flower/assemble.py:272` | 总是 | ✅ 已接线 |
| `self_rotation_mode`<br>自转角模式 | 下拉 | `manual`、`auto` | `manual` | 自转角模式 → manual=手调角度；auto=解算器自己搜 | `engine/flower/bud.py:119` / `engine/flower/solver.py:87` | 总是 | ✅ 已接线 |
| `arrangement`<br>花部排列 | 下拉 | `whorl`（轮生）、`spiral`、`alternate`（互生） | `whorl` | 花部排列 → 方位角序列：轮状(360/n)/螺旋(黄金角)/互生(隔轮错半扇区) | `engine/flower/assemble.py:93` | 总是 | ✅ 已接线 |
| `aestivation`<br>花被卷叠式 | 下拉 | `auto`、`valvate`、`imbricate`（覆瓦）、`contorted`、`quincuncial`、`cochlear` | `valvate` | 花被卷叠式 → 谁压谁：镊合/覆瓦/旋转/五数覆瓦/螺卷 ⇒ 决定叠压通道 | `engine/flower/assemble.py:279` | 总是 | ✅ 已接线 |
| `symmetry`<br>对称性 | 下拉 | `actinomorphic`（辐射对称）、`zygomorphic`（两侧对称）、`symmetric`（两侧对称）、`asymmetric`（不对称）、`oblique_base`（仅基部偏斜） | `symmetric` | 对称性 → 辐射对称(严格 n 重旋转) / 两侧对称(需 zygomorphy≠0) | `engine/flower/assemble.py:96` / `engine/leaf/blade.py:374` | ⚠ 需 zygomorphy ≠ 0（否则改成两侧对称也没有不对称量） | ✅ 已接线 |
| `petal_count`<br>花瓣数 | 滑杆 | `3 … 100`（步长 1） | `5` | 每轮花被数 → 花被总数 = petal_count × whorls | `engine/flower/assemble.py:270` / `engine/flower/build_flower.py:24` | 总是 | ✅ 已接线 |
| `whorls`<br>轮数 | 滑杆 | `1 … 20`（步长 1） | `1` | 轮数 → 花被圈数（内圈更小/更直立） | `engine/flower/assemble.py:89` / `engine/flower/build_flower.py:162` | 总是 | ✅ 已接线 |
| `opening_angle_deg`<br>张开角 (°) | 滑杆 | `0 … 100`（步长 1） | `58` | 张开角 → 花被从直立(0°)到平展(90°)绕花轴的倾角 | `engine/flower/assemble.py:186` / `engine/flower/bud.py:105` | 总是 | ✅ 已接线 |
| `insertion_radius`<br>着生半径 / 瓣长 | 滑杆 | `-0.05 … 0.35`（步长 0.005） | `0.01` | 着生半径 → 花被基部离花轴的距离（与瓣长的比） | `engine/flower/assemble.py:187` / `engine/flower/full.py:432` | 总是 | ✅ 已接线 |
| `overlap_amount`<br>卷叠错位量 / 瓣长 | 滑杆 | `0 … 0.45`（步长 0.005） | `0.16` | 卷叠错位量 → 分层式走**径向错位**、旋转状走**边缘叠压**、镊合状不适用 | `engine/flower/assemble.py:189` / `engine/flower/build_flower.py:233` | ⚠ 镊合状(valvate)边缘相接不重叠 ⇒ 该值应为 0 | ✅ 已接线 |
| `whorl_z_step`<br>圈间着生高度 (/瓣长) | 滑杆 | `0 … 0.2`（步长 0.005） | `0.16` | 圈间着生高度 → 内圈比外圈高多少（消除跨圈穿插） | `engine/flower/assemble.py:192` / `engine/flower/solver.py:168` | ⚠ 需 whorls>1 且关闭「轮间自适应」 | ✅ 已接线 |
| `whorl_scale_step`<br>轮间缩放步长 | 滑杆 | `0.4 … 1.1`（步长 0.01） | `0.82` | 花朵构型 | `engine/flower/assemble.py:190` / `engine/flower/build_flower.py:324` | ⚠ 需 whorls>1 且关闭「轮间自适应」 | ✅ 已接线 |
| `whorl_tilt_step_deg`<br>圈间仰角差 (°) | 滑杆 | `0 … 40`（步长 1） | `0` | 圈间仰角差 → 内圈相对外圈更直立多少 | `engine/flower/assemble.py:316` / `engine/flower/build_flower.py:323` | ⚠ 需 whorls>1 且关闭「轮间自适应」 | ✅ 已接线 |
| `whorl_angle_step_deg`<br>轮间角偏移 (°，-1=自动半扇区) | 滑杆 | `-1 … 180`（步长 1） | `-1` | 轮间角偏移 → 内圈相对外圈的方位角错位（-1=自动半扇区） | `engine/flower/assemble.py:311` | ⚠ 需 whorls>1 且关闭「轮间自适应」 | ✅ 已接线 |
| `spiral_angle_deg`<br>螺旋角 (°) | 滑杆 | `90 … 180`（步长 0.5） | `137.508` | 螺旋角 → **螺旋排布/螺卷状**时相邻花被的方位角步进 | `engine/flower/assemble.py:337` | ⚠ 需 arrangement=spiral（叶序螺旋角）；卷叠式不改变方位角分配 | ✅ 已接线 |
| `tilt_jitter_deg`<br>单瓣抖动 (°，0=严格轴对称) | 滑杆 | `0 … 12`（步长 0.2） | `0` | 单瓣抖动 → 每瓣张角的随机扰动（需 symmetry_lock=0） | `engine/flower/assemble.py:294` / `engine/flower/placement.py:156` | ⚠ 需 symmetry_lock=0 | ✅ 已接线 |
| `zygomorphy`<br>两侧对称强度 | 滑杆 | `0 … 1`（步长 0.02） | `0.55` | 两侧对称强度 → 上下瓣张开角与缩放按 cos(方位角) 调制（需 symmetry=zygomorphic） | `engine/flower/assemble.py:99` | ⚠ 需 symmetry=zygomorphic；辐射对称花没有两侧对称量 | ✅ 已接线 |
| `roll_gain`<br>边缘卷曲量（× 厚度） | 滑杆 | `0 … 8`（步长 0.2） | `1.8` | 边缘卷曲量 → 花被左右缘的卷压深度（×厚度） | `engine/flower/assemble.py:197` / `engine/flower/build_flower.py:219` | 总是 | ✅ 已接线 |
| `relax_iters`<br>穿插修正迭代次数 | 滑杆 | `0 … 16`（步长 1） | `3` | 穿插修正预算 → 逐圈解算时的候选尝试次数（解算一次成功时无差别） | `engine/flower/assemble.py:69` / `engine/flower/bud.py:118` | ⚠ 需解算候选数(7) > 预算(135)；自转角模式 manual 时候选只有 7 个 | ✅ 已接线 |
| `self_rotation_deg`<br>自转角 (°，0=平放) | 滑杆 | `0 … 90`（步长 1） | `0` | 自转角 → 花被绕自身长轴旋转（折扇式叠瓦） | `engine/flower/assemble.py:320` / `engine/flower/bud.py:120` | 总是 | ✅ 已接线 |
| `tip_incurvature_deg`<br>花被片先端内卷 (°，正=向花轴内卷) | 滑杆 | `-90 … 90`（步长 1） | `0` | 花被片先端内卷 → 瓣尖向花轴卷（erecto-connivent） | `engine/flower/assemble.py:207` / `engine/flower/build_flower.py:241` | 总是 | ✅ 已接线 |
| `petal_cup_deg`<br>花被片横向内凹 (°，越大越像杯壁) | 滑杆 | `0 … 180`（步长 1） | `0` | 花被片横向内凹 → 横截面兜形（像杯壁） | `engine/flower/assemble.py:211` / `engine/flower/build_flower.py:242` | 总是 | ✅ 已接线 |
| `petal_tip_inward_ratio`<br>花瓣上部向花轴收拢 (占瓣长比例；正=聚拢成杯/花苞，负=外张) | 滑杆 | `-0.6 … 0.6`（步长 0.01） | `0` | 花瓣上部向花轴收拢 → 聚拢成杯/花苞（负=外张） | `engine/flower/assemble.py:127` / `engine/flower/build_flower.py:266` | 总是 | ✅ 已接线 |
| `petal_tip_inward_exp`<br>收拢沿瓣长的分布指数 (越大越集中在先端) | 滑杆 | `0.5 … 4`（步长 0.1） | `2` | 收拢沿瓣长的分布指数 → 收拢集中在瓣尖还是全长 | `engine/flower/assemble.py:219` / `engine/flower/build_flower.py:267` | ⚠ 需 petal_tip_inward_ratio ≠ 0（不收拢时分布指数无意义） | ✅ 已接线 |

## 花器官

| 参数 | 控件 | 取值域 / 枚举 | 默认 | 3D 塑形作用 | 引擎落点 | 适用条件 | 状态 |
|---|---|---|---|---|---|---|---|
| `receptacle_shape`<br>花托形状 | 下拉 | `domed`（穹顶状）、`flat`（平盘状）、`cup`（杯状）、`conical`（圆锥状）、`convex`（凸）、`concave`（凹）、`columnar`（柱状） | `domed` | 花托形状 → 穹/平/杯/锥 | `engine/flower/full.py:297` | ⚠ 需 show_receptacle=True | ✅ 已接线 |
| `anther_attach`<br>花药着生 | 下拉 | `basifixed`（基部固定）、`dorsifixed`（背部固定）、`versatile`（ versatile） | `dorsifixed` | 花药着生 → 底着/背着/丁字着 | `engine/flower/full.py:339` | 总是 | ✅ 已接线 |
| `stigma_type`<br>柱头类型 | 下拉 | `capitate`、`lobed`（浅裂）、`plumose`、`discoid` | `capitate` | 柱头类型 → 头状/分裂/羽状/盘状 | `engine/flower/full.py:125` | 总是 | ✅ 已接线 |
| `ovary_position`<br>子房位置 | 下拉 | `superior`（上位子房）、`half`、`inferior`（下位子房） | `superior` | 子房位置 → 上位(在花瓣之上)/半下位/下位(沉进花托) | `engine/flower/full.py:256` | 总是 | ✅ 已接线 |
| `stamen_arrangement`<br>雄蕊排列 | 下拉 | `whorl`（轮生）、`spiral` | `whorl` | 雄蕊排列 → 轮状/螺旋 | `engine/flower/full.py:333` | 总是 | ✅ 已接线 |
| `placentation`<br>胎座式 | 下拉 | `axile`（中轴胎座）、`parietal`（侧膜胎座）、`free_central`、`marginal`（边缘胎座）、`basal`（基底胎座）、`apical` | `axile` | 胎座式 → 胚珠在子房里的着生方式（需 show_ovules） | `engine/flower/full.py:355` | ⚠ 需 show_ovules=True | ✅ 已接线 |
| `calyx_base_shape`<br>萼片基部形状 | 下拉 | `cuneate`（楔形）、`rounded`（圆形）、`cordate`（心形）、`truncate`（截形）、`oblique`（偏斜）、`attenuate`（渐狭）、`clawed`（爪状）、`auriculate`（耳状）、`hastate`（戟形）、`sagittate`（箭形）、`acuminate`（渐尖）、`peltate`（盾形）、`cucullate`（兜状） | `truncate` | 萼片基部形状 → 复用 base_shape 原语 | `engine/flower/full.py:404` | ⚠ 需 show_calyx=True | ✅ 已接线 |
| `calyx_apex_shape`<br>萼片顶端形状 | 下拉 | `obtuse`（钝圆）、`rounded`（圆形）、`acute`（急尖）、`acuminate`（渐尖）、`caudate`（尾状）、`cuspidate`（骤尖）、`mucronate`（短凸尖）、`emarginate`（微凹）、`retuse`（微缺）、`truncate`（截形）、`obcordate`（倒心形）、`tridentate`（三浅齿）、`bifid`（二裂）、`fimbriate`（流苏状）、`erose`（啮蚀状） | `acute` | 萼片顶端形状 → 复用 apex_shape 原语 | `engine/flower/full.py:405` | ⚠ 需 show_calyx=True | ✅ 已接线 |
| `receptacle_radius_mm`<br>花托半径 (mm) | 滑杆 | `0.3 … 8`（步长 0.1） | `2.2` | 花托半径 → 花被着生的圆盘大小 | `engine/flower/bud.py:142` / `engine/flower/full.py:30` | ⚠ 需 show_receptacle=True | ✅ 已接线 |
| `receptacle_height_mm`<br>花托高度 (mm) | 滑杆 | `0.2 … 12`（步长 0.1） | `3.5` | 花托高度 → 花被/雄蕊/雌蕊的着生高度基准 | `engine/flower/bud.py:141` / `engine/flower/full.py:31` | ⚠ 需 show_receptacle=True | ✅ 已接线 |
| `pedicel_length_mm`<br>花梗长度 (mm) | 滑杆 | `0 … 40`（步长 0.5） | `12` | 花梗长度 → 花与着生点之间的柄长 | `engine/flower/full.py:34` / `engine/flower/organs.py:672` | ⚠ 需 show_pedicel=True 且 pedicel_length_mm > 0.05 | ✅ 已接线 |
| `pedicel_bend_deg`<br>花梗弯曲 (° 0=昂头 90=侧向 170=垂吊) | 滑杆 | `0 … 179`（步长 1） | `0` | 花梗弯曲 → 0=昂头 90=侧向 170=垂吊 | `engine/flower/bud.py:144` / `engine/flower/full.py:269` | ⚠ 需 show_pedicel=True 且 pedicel_length_mm > 0.05 | ✅ 已接线 |
| `pedicel_radius_mm`<br>花梗半径 (mm) | 滑杆 | `0.1 … 3`（步长 0.05） | `0.65` | 花梗半径 → 柄的粗细 | `engine/flower/full.py:35` | ⚠ 需 show_pedicel=True 且 pedicel_length_mm > 0.05 | ✅ 已接线 |
| `stamen_count`<br>雄蕊数 | 滑杆 | `0 … 120`（步长 1） | `5` | 雄蕊数 → 环列的雄蕊个数 | `engine/flower/full.py:315` | 总是 | ✅ 已接线 |
| `stamen_whorls`<br>雄蕊轮数 | 滑杆 | `1 … 4`（步长 1） | `1` | 雄蕊轮数 → 雄蕊分几圈 | `engine/flower/full.py:332` | 总是 | ✅ 已接线 |
| `filament_length_mm`<br>花丝长 (mm) | 滑杆 | `0 … 60`（步长 0.2） | `7` | 花丝长 → 雄蕊支撑的高度 | `engine/flower/bud.py:149` / `engine/flower/full.py:42` | 总是 | ✅ 已接线 |
| `filament_curve`<br>花丝弧度 | 滑杆 | `-1 … 1`（步长 0.02） | `0.25` | 花丝弧度 → 花丝弯曲 | `engine/flower/full.py:43` / `engine/flower/lowpoly.py:244` | 总是 | ✅ 已接线 |
| `anther_length_mm`<br>花药长 (mm) | 滑杆 | `0.2 … 6`（步长 0.1） | `2.2` | 花药长 → 花药椭球的长轴 | `engine/flower/bud.py:150` / `engine/flower/full.py:45` | 总是 | ✅ 已接线 |
| `anther_width_mm`<br>花药宽 (mm) | 滑杆 | `0.1 … 3`（步长 0.05） | `0.9` | 花药宽 → 花药椭球的短轴 | `engine/flower/full.py:46` / `engine/flower/lowpoly.py:250` | 总是 | ✅ 已接线 |
| `stamen_insertion_ratio`<br>雄蕊着生半径比 | 滑杆 | `0.05 … 1`（步长 0.02） | `0.35` | 雄蕊着生半径比 → 雄蕊环的半径（相对花托） | `engine/flower/full.py:50` / `engine/flower/lowpoly.py:252` | 总是 | ✅ 已接线 |
| `carpel_count`<br>心皮数 | 滑杆 | `1 … 10`（步长 1） | `1` | 心皮数 → 柱头分瓣数(lobed) / 胚珠分组 | `engine/flower/full.py:355` | ⚠ 需 show_ovules=True 或 stigma_type=lobed（柱头分瓣数） | ✅ 已接线 |
| `ovary_length_mm`<br>子房长 (mm) | 滑杆 | `0.3 … 10`（步长 0.1） | `2.5` | 子房长 → 子房体高度 | `engine/flower/full.py:53` / `engine/flower/lowpoly.py:317` | 总是 | ✅ 已接线 |
| `ovary_width_mm`<br>子房宽 (mm) | 滑杆 | `0.2 … 8`（步长 0.1） | `1.8` | 子房宽 → 子房体粗细 | `engine/flower/full.py:54` / `engine/flower/lowpoly.py:319` | 总是 | ✅ 已接线 |
| `style_length_mm`<br>花柱长 (mm) | 滑杆 | `0 … 60`（步长 0.2） | `5` | 花柱长 → 柱头高出子房的高度 | `engine/flower/bud.py:151` / `engine/flower/full.py:55` | 总是 | ✅ 已接线 |
| `style_curve`<br>花柱弧度 | 滑杆 | `-1 … 1`（步长 0.02） | `0` | 花柱弧度 → 花柱弯曲 | `engine/flower/full.py:367` | 总是 | ✅ 已接线 |
| `stigma_size_mm`<br>柱头大小 (mm) | 滑杆 | `0.1 … 5`（步长 0.05） | `0.8` | 柱头大小 → 柱头体尺寸 | `engine/flower/full.py:58` / `engine/flower/lowpoly.py:323` | 总是 | ✅ 已接线 |
| `n_sepal`<br>萼片数 | 滑杆 | `0 … 16`（步长 1） | `5` | 萼片数 → 环列萼片个数（需 show_calyx） | `engine/flower/bud.py:138` / `engine/flower/full.py:377` | ⚠ 需 show_calyx=True | ✅ 已接线 |
| `calyx_scale`<br>萼片相对瓣长 | 滑杆 | `0.2 … 1.2`（步长 0.02） | `0.7` | 萼片相对瓣长 → 萼片比花瓣小多少 | `engine/flower/bud.py:135` / `engine/flower/full.py:66` | ⚠ 需 show_calyx=True | ✅ 已接线 |
| `calyx_opening_deg`<br>萼片张开角 (°) | 滑杆 | `0 … 80`（步长 1） | `74` | 萼片张开角 → 萼片外张程度 | `engine/flower/bud.py:133` / `engine/flower/full.py:67` | ⚠ 需 show_calyx=True | ✅ 已接线 |
| `calyx_width_ratio`<br>萼片宽/长比 | 滑杆 | `0.15 … 1`（步长 0.02） | `0.62` | 萼片宽/长比 → 萼片形状 | `engine/flower/full.py:72` | ⚠ 需 show_calyx=True | ✅ 已接线 |
| `calyx_base_width`<br>萼片基部宽度 (支撑) | 滑杆 | `0 … 0.95`（步长 0.02） | `0.55` | 萼片基部宽度 → 萼片基部宽窄 | `engine/flower/full.py:73` | ⚠ 需 show_calyx=True | ✅ 已接线 |
| `calyx_vein_count`<br>萼片主脉数 | 滑杆 | `1 … 15`（步长 1） | `5` | 萼片主脉数 → 萼片脉纹 | `engine/flower/full.py:408` | ⚠ 需 show_calyx=True | ✅ 已接线 |
| `nectary_radius_mm`<br>蜜腺半径 (mm) | 滑杆 | `0.2 … 4`（步长 0.05） | `1.2` | 蜜腺半径 → 花盘蜜腺大小 | `engine/flower/full.py:77` / `engine/flower/organs.py:902` | ⚠ 需 show_nectary=True | ✅ 已接线 |
| `nectary_height_mm`<br>蜜腺高度 (mm) | 滑杆 | `0.05 … 2`（步长 0.02） | `0.45` | 蜜腺高度 → 蜜腺凸起 | `engine/flower/full.py:78` / `engine/flower/organs.py:903` | ⚠ 需 show_nectary=True | ✅ 已接线 |
| `ovule_count`<br>胚珠数 | 滑杆 | `1 … 40`（步长 1） | `12` | 胚珠数 → 子房内胚珠个数（需 show_ovules） | `engine/flower/full.py:357` | ⚠ 需 show_ovules=True | ✅ 已接线 |
| `ovule_size_mm`<br>胚珠大小 (mm) | 滑杆 | `0.05 … 1`（步长 0.02） | `0.22` | 胚珠大小 → 胚珠球体大小 | `engine/flower/full.py:84` / `engine/flower/organs.py:929` | ⚠ 需 show_ovules=True | ✅ 已接线 |

## 茎

| 参数 | 控件 | 取值域 / 枚举 | 默认 | 3D 塑形作用 | 引擎落点 | 适用条件 | 状态 |
|---|---|---|---|---|---|---|---|
| `cross_section`<br>横截面 | 下拉 | `terete`（圆柱形）、`trigonous`（三棱形）、`quadrangular`（四棱形）、`angular`（多棱形）、`grooved`（有槽） | `terete` | 横截面 ⇒ 茎的断面形状（圆/三棱/四棱/多棱/有槽） | `engine/stem/stem.py:268` | 总是 | ✅ 已接线 |
| `habit`<br>生长姿态 | 下拉 | `erect`（直立）、`ascending`（斜升）、`prostrate`（匍匐）、`creeping`（匍匐生长）、`climbing`（攀援）、`twining`（缠绕） | `erect` | 生长姿态 ⇒ 茎的整体走势（直立/斜升/匍匐/攀援/缠绕） | `engine/stem/stem.py:273` | 总是 | ✅ 已接线 |
| `branching_pattern`<br>分枝方式 | 下拉 | `none`（无分枝（单轴不分枝））、`monopodial`（单轴分枝）、`sympodial`（合轴分枝）、`dichotomous`（二叉分枝）、`whorled`（轮生分枝）、`fastigiate`（塔形） | `monopodial` | 分枝方式 ⇒ 单轴/合轴/二叉/轮生/塔形（需 branch_order>0） | `engine/stem/stem.py:239` | ⚠ 需 branching_pattern ≠ none 且 branch_order > 0 | ✅ 已接线 |
| `crown_form`<br>树冠形态 | 下拉 | `none`（不约束）、`conical`（圆锥形）、`columnar`（柱形）、`ovoid`（卵形）、`rounded`（圆头形）、`vase`（开心形）、`weeping`（垂枝形） | `none` | 茎 | `engine/stem/stem.py:289` | 总是 | ✅ 已接线 |
| `crown_mode`<br>树冠算法 | 下拉 | `legacy`（旧逻辑（反解））、`envelope`（包络驱动） | `legacy` | 茎 | `engine/stem/stem.py:292` | 总是 | ✅ 已接线 |
| `crown_profile`<br>冠形档案 | 下拉 | `false`、`true` | `False` | 茎 | `engine/stem/stem.py:296` | 总是 | ✅ 已接线 |
| `node_trace`<br>节痕类型 | 下拉 | `collar`（领状节痕）、`ridge`（脊状节痕）、`scar`（叶痕）、`annular`（环状节痕） | `collar` | 节痕类型 ⇒ 节点处的痕迹形态（领状/环痕…） | `engine/stem/stem.py:284` | 总是 | ✅ 已接线 |
| `bud_shape`<br>芽形 | 下拉 | `ovoid`（卵形）、`ellipsoid`（椭圆形）、`acute_ovoid`（尖卵形）、`globose`（球形）、`fusiform`（纺锤形） | `ovoid` | 芽形（**未接线**） |  | 总是 | ⚠️ **未接线**（已知缺口 docs/109） |
| `bud_arrangement`<br>芽序 | 下拉 | `alternate`（互生）、`opposite`（对生）、`decussate`（交互对生）、`whorled`（轮生）、`basal`（基生）、`distichous`（二列）、`rosulate`（莲座状） | `alternate` | 芽序（**未接线**） |  | 总是 | ⚠️ **未接线**（已知缺口 docs/109） |
| `spine_position`<br>刺着生位置 | 下拉 | `node`（节部）、`internode`（节间）、`scattered`（散布） | `node` | 刺着生位置（**未接线**） |  | 总是 | ⚠️ **未接线**（已知缺口 docs/109） |
| `woodiness`<br>木质化 | 下拉 | `herbaceous`（草质）、`semi_woody`（半木质）、`woody`（木质） | `herbaceous` | 木质化 ⇒ 只进 2D 材质层（树皮），**不进 3D 网格** |  | ⚠ 🔧 只进 2D 材质层（树皮），不进 3D 网格 | ⚠️ **未接线**（已知缺口 docs/109） |
| `stem_surface`<br>茎表面 | 下拉 | `smooth`（平滑）、`ribbed`（具棱）、`fissured`（纵裂）、`glandular_dotted`（具腺点）、`glabrous`（无毛）、`pubescent`（被毛）、`spiny`（具刺）、`waxy`（蜡被）、`papery`（膜质剥落） | `—` | 茎表面 ⇒ 只进 2D 材质层，**不进 3D 网格** | `engine/stem/stem.py:181` | ⚠ 🔧 只进 2D 材质层，不进 3D 网格 | ✅ 已接线 |
| `bark_texture`<br>树皮纹理 | 下拉 | `smooth`（平滑）、`reticulate`（网纹）、`tuberculate`（具瘤）、`verrucose`（具疣）、`spiny`（具刺）、`ribbed`（具棱）、`maculate`（斑点状）、`striate`（条纹状）、`foveolate`（蜂窝状）、`rugose`（皱缩） | `—` | 树皮纹理（2D 材质层） | `engine/stem/stem.py:182` | 总是 | ✅ 已接线 |
| `trichome_type`<br>毛类型 | 下拉 | `none`（无毛）、`glabrous`（无毛）、`pubescent`（被毛）、`villous`（柔毛）、`tomentose`（绒毛）、`glandular_hairy`（腺毛）、`hispid`（糙毛）、`stellate`（星状毛）、`lepidote`（鳞片） | `—` | 毛类型 ⇒ 表面毛的形态（刚毛/腺毛/绒毛…） |  | 总是 | ⚠️ **未接线**（已知缺口 docs/109） |
| `surface_quality`<br>表面质感 | 下拉 | `waxy`（蜡质）、`glossy`（光泽）、`velvety`（绒面）、`succulent`（肉质）、`thin_membranous`（薄膜质）、`translucent`（半透明）、`wrinkled`（皱质）、`matte`（哑光）、`hairy`、`glaucous`（苍白色）、`glabrous`（无毛）、`pubescent`（短柔毛）、`tomentose`（绒毛）、`scabrous`（粗糙）、`hispid`（糙硬毛）、`sericeous`（绢毛）、`araneous`（蛛丝状毛） | `—` | 表面质感（2D 材质层） |  | 总是 | ⚠️ **未接线**（已知缺口 docs/109） |
| `ref_length_mm`<br>标尺 ref_length (mm) | 滑杆 | `10 … 20000`（步长 10） | `200` | 全器官换算基准：茎的每个归一化长度都 × 它得毫米 | `engine/flower/placement.py:152` / `engine/stem/flowerstem.py:247` | 总是 | ✅ 已接线 |
| `axis_length`<br>轴长 (×ref_length) | 滑杆 | `0 … 5`（步长 0.01） | `1` | 茎轴长度（×ref_length）⇒ 整株高 | `engine/stem/stem.py:274` | 总是 | ✅ 已接线 |
| `diameter_base`<br>基部直径 (×ref_length) | 滑杆 | `0.002 … 0.3`（步长 0.002） | `0.03` | 茎基部直径 ⇒ 干粗 | `engine/stem/stem.py:277` / `engine/phase_a/hierarchy.py:60` | 总是 | ✅ 已接线 |
| `diameter_tip`<br>先端直径 (×ref_length) | 滑杆 | `0 … 0.25`（步长 0.002） | `0.005` | 茎先端直径 ⇒ 梢细 | `engine/stem/stem.py:278` / `engine/phase_a/hierarchy.py:61` | 总是 | ✅ 已接线 |
| `curvature`<br>弯曲程度 (挠度/轴长) | 滑杆 | `0 … 1`（步长 0.01） | `0.03` | 茎的挠度（弯曲量/轴长）⇒ 弯多少 | `engine/geom/primitives.py:62` / `engine/stem/stem.py:275` | 总是 | ✅ 已接线 |
| `curvature_direction_deg`<br>弯曲方向 (°) | 滑杆 | `-180 … 180`（步长 1） | `0` | 茎弯曲的方向角 | `engine/stem/stem.py:276` | 总是 | ✅ 已接线 |
| `rib_count`<br>棱数/槽数 | 滑杆 | `0 … 30`（步长 1） | `0` | 棱数/槽数 ⇒ 横截面的棱脊条数 | `engine/stem/stem.py:269` | 总是 | ✅ 已接线 |
| `rib_depth_ratio`<br>棱深 (相对局部半径) | 滑杆 | `0 … 0.5`（步长 0.01） | `0` | 棱深（相对局部半径）⇒ 棱多深 | `engine/stem/stem.py:270` | 总是 | ✅ 已接线 |
| `wing_width`<br>翅宽 | 滑杆 | `0 … 1`（步长 0.02） | `0` | 翅宽 ⇒ 两侧翅状附属物的宽度 | `engine/stem/stem.py:271` | 总是 | ✅ 已接线 |
| `internode_count`<br>节间数 | 滑杆 | `0 … 40`（步长 1） | `8` | 节间数 ⇒ 茎被分成几节（与 internode_length 互斥，长度优先） | `engine/stem/stem.py:279` | ⚠ 需 internode_length 未给（两者都给时长度优先，docs/30 §3.1.3） | ✅ 已接线 |
| `internode_length`<br>节间长 (×ref_length) | 滑杆 | `0 … 1`（步长 0.01） | `0.12` | 节间长（×ref_length）⇒ 相邻节点间距 | `engine/stem/hosts.py:169` / `engine/stem/stem.py:237` | 总是 | ✅ 已接线 |
| `stem_diameter_profile`<br>直径剖面 (−1基部粗/+1顶端粗) | 滑杆 | `-1 … 1`（步长 0.05） | `0` | 直径剖面：−1=基粗梢细，+1=反之 | `engine/stem/stem.py:281` | 总是 | ✅ 已接线 |
| `node_ring_count`<br>节环数 | 滑杆 | `0 … 10`（步长 1） | `1` | 节环数 ⇒ 节点处的环带条数 | `engine/stem/stem.py:283` | 总是 | ✅ 已接线 |
| `branch_angle_deg`<br>分枝角 (°) | 滑杆 | `0 … 180`（步长 1） | `42` | 分枝角 ⇒ 分枝与母枝的夹角 | `engine/flower/inflorescence.py:94` / `engine/stem/stem.py:297` | ⚠ 该类型花梗不按张角放射 | ✅ 已接线 |
| `branch_order`<br>分枝级数 | 滑杆 | `0 … 4`（步长 1） | `2` | 分枝级数 ⇒ 最多分几级（0=不分枝） | `engine/stem/stem.py:246` / `engine/stem/crown/growth.py:263` | ⚠ 需 branching_pattern ≠ none 且 branch_order > 0 | ✅ 已接线 |
| `bud_count`<br>芽数/节 | 滑杆 | `0 … 50`（步长 1） | `0` | 芽数/节 ⇒ 节点上的芽（**未接线**，docs/109） |  | ⚠ 🔧 未接线：芽实体未实现（docs/109 已知死开关） | ⚠️ **未接线**（已知缺口 docs/109） |
| `bud_scale_count`<br>芽鳞数 | 滑杆 | `0 … 50`（步长 1） | `0` | 芽鳞数 ⇒ 芽被几片鳞片包住 |  | 总是 | ⚠️ **未接线**（已知缺口 docs/109） |
| `bud_length`<br>芽长 (×ref_length) | 滑杆 | `0 … 0.2`（步长 0.002） | `0.02` | 芽长（×ref_length） |  | 总是 | ⚠️ **未接线**（已知缺口 docs/109） |
| `bud_width`<br>芽宽 (×ref_length) | 滑杆 | `0 … 0.2`（步长 0.002） | `0.015` | 芽宽（×ref_length） |  | 总是 | ⚠️ **未接线**（已知缺口 docs/109） |
| `ring_count`<br>年轮数 (端面) | 滑杆 | `0 … 200`（步长 1） | `0` | 年轮数（端面）⇒ 茎端面同心环 |  | 总是 | ⚠️ **未接线**（已知缺口 docs/109） |
| `ring_width_ratio`<br>年轮宽比 | 滑杆 | `0 … 1`（步长 0.02） | `0.1` | 年轮宽比 |  | 总是 | ⚠️ **未接线**（已知缺口 docs/109） |
| `count`<br>每节分枝数 | 滑杆 | `1 … 8`（步长 1） | `—` | 每节分枝数 ⇒ 每节长出几根分枝 | `engine/stem/stem.py:78` / `engine/stem/crown/growth.py:247` | 总是 | ✅ 已接线 |
| `radial_start_deg`<br>起始方位角 (°) | 滑杆 | `0 … 360`（步长 1） | `—` | 分枝起始方位角 ⇒ 第一根分枝指向哪 | `engine/stem/hosts.py:19` / `engine/stem/stem.py:79` | 总是 | ✅ 已接线 |
| `radial_jitter_deg`<br>方位抖动 (°) | 滑杆 | `0 … 30`（步长 0.5） | `—` | 方位抖动 ⇒ 每节分枝的随机转向 | `engine/stem/stem.py:81` / `engine/stem/crown/growth.py:47` | 总是 | ✅ 已接线 |
| `tilt_deg`<br>分枝仰角 (°) | 滑杆 | `0 … 90`（步长 1） | `—` | 分枝仰角 ⇒ 分枝相对母枝抬起多少 | `engine/flower/placement.py:154` / `engine/stem/hosts.py:20` | 总是 | ✅ 已接线 |
| `tilt_jitter_deg`<br>仰角抖动 (°) | 滑杆 | `0 … 20`（步长 0.5） | `0` | 仰角抖动 | `engine/flower/assemble.py:294` / `engine/flower/placement.py:156` | ⚠ 需 symmetry_lock=0 | ✅ 已接线 |
| `scale`<br>分枝缩放 | 滑杆 | `0.2 … 1.2`（步长 0.02） | `—` | 分枝缩放 ⇒ 子枝相对母枝的粗细/长度比 | `engine/flower/placement.py:158` / `engine/stem/stem.py:84` | 总是 | ✅ 已接线 |
| `scale_jitter`<br>缩放抖动 | 滑杆 | `0 … 0.3`（步长 0.01） | `—` | 缩放抖动 | `engine/flower/placement.py:172` / `engine/stem/stem.py:85` | 总是 | ✅ 已接线 |
| `phase`<br>相位 (°) | 滑杆 | `0 … 360`（步长 1） | `—` | 相位 ⇒ 上下节分枝的错位角 | `engine/stem/stem.py:86` / `engine/leaf/lamina.py:95` | 总是 | ✅ 已接线 |
| `start_ratio`<br>分枝起始高度（0=基部即出枝；0.35=下部 35% 裸干） | 滑杆 | `0 … 0.95`（步长 0.01） | `—` | 茎 | `engine/stem/hosts.py:102` / `engine/stem/stem.py:90` | 总是 | ✅ 已接线 |
| `length_taper`<br>侧枝长递减（0=等长；0.45=顶端枝长≈55% ⇒ 圆锥冠） | 滑杆 | `0 … 1`（步长 0.05） | `—` | 茎 | `engine/stem/stem.py:91` | 总是 | ✅ 已接线 |
| `tilt_taper`<br>仰角渐变（>0：下部平展、上部上翘 ⇒ 伞形冠） | 滑杆 | `0 … 1`（步长 0.05） | `—` | 茎 | `engine/stem/stem.py:94` / `engine/stem/crown/growth.py:249` | 总是 | ✅ 已接线 |
| `length_peak_u`<br>最长枝所在高度（钟形梯度；0=底部最长 0.44=中部偏下最长） | 滑杆 | `0 … 1`（步长 0.05） | `—` | 茎 | `engine/stem/stem.py:145` | 总是 | ✅ 已接线 |
| `crown_height_ratio`<br>目标冠/高（0=不约束；引擎反解侧枝长度比） | 滑杆 | `0 … 2.5`（步长 0.01） | `0` | 茎 | `engine/stem/stem.py:290` | 总是 | ✅ 已接线 |
| `branch_length_ratio`<br>侧枝基础长度比（0=用数据层 coef 0.38） | 滑杆 | `0 … 1.5`（步长 0.01） | `—` | 茎 | `engine/stem/stem.py:124` | 总是 | ✅ 已接线 |
| `max_branches`<br>分枝总数上限（纯性能天花板；古树叶富态 8000–12000） | 滑杆 | `1 … 60000`（步长 10） | `—` | 茎 | `engine/stem/stem.py:95` / `engine/stem/crown/growth.py:230` | 总是 | ✅ 已接线 |
| `leaf_max_stations`<br>单枝叶站上限（0=默认 24；大树 40–80） | 滑杆 | `0 … 200`（步长 2） | `—` | 茎 | `engine/stem/stem.py:101` | 总是 | ✅ 已接线 |
| `branch_keep_ratio`<br>分枝保留率（1=全留；<1 按 hash 均匀稀疏一级枝，留枝加长补冠幅） | 滑杆 | `0.05 … 1`（步长 0.05） | `—` | 茎 | `engine/stem/stem.py:99` | 总是 | ✅ 已接线 |
| `branch_diameter_order_taper`<br>分枝直径逐级衰减（1=不变；古树 0.45） | 滑杆 | `0.05 … 1`（步长 0.05） | `—` | 茎 | `engine/stem/stem.py:104` | 总是 | ✅ 已接线 |
| `spur_level`<br>短枝级（0=关闭；短枝=节间压缩的有节枝） | 滑杆 | `0 … 5`（步长 1） | `—` | 茎 | `engine/stem/stem.py:109` | 总是 | ✅ 已接线 |
| `spur_nodes`<br>每根短枝节数 | 滑杆 | `2 … 12`（步长 1） | `—` | 茎 | `engine/stem/stem.py:110` | 总是 | ✅ 已接线 |
| `spur_internode_mm`<br>短枝节间距 mm | 滑杆 | `0.2 … 30`（步长 0.2） | `—` | 茎 | `engine/stem/stem.py:111` | 总是 | ✅ 已接线 |
| `spur_diameter_ratio`<br>短枝基径/母枝半径 | 滑杆 | `0.02 … 1`（步长 0.01） | `—` | 茎 | `engine/stem/stem.py:112` | 总是 | ✅ 已接线 |
| `spur_angle_deg`<br>短枝与母枝夹角 | 滑杆 | `0 … 120`（步长 1） | `—` | 茎 | `engine/stem/stem.py:113` | 总是 | ✅ 已接线 |
| `spur_spacing_mm`<br>长枝上短枝间隔 mm | 滑杆 | `2 … 500`（步长 2） | `—` | 茎 | `engine/stem/stem.py:114` | 总是 | ✅ 已接线 |
| `spur_noise_mm`<br>短枝骨架横向噪声上限 mm（≤0.4） | 滑杆 | `0 … 2`（步长 0.05） | `—` | 茎 | `engine/stem/stem.py:115` | 总是 | ✅ 已接线 |
| `branch_spacing_mm`<br>深级分枝间距 mm（0=旧行为仅中点一根） | 滑杆 | `0 … 5000`（步长 10） | `—` | 茎 | `engine/stem/stem.py:120` / `engine/stem/crown/growth.py:45` | 总是 | ✅ 已接线 |
| `collar_child_scale`<br>枝领按子枝粗细缩放（0=旧行为） | 滑杆 | `0 … 10`（步长 0.1） | `—` | 茎 | `engine/stem/stem.py:116` | 总是 | ✅ 已接线 |
| `collar_proud`<br>枝领相对隆起 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 茎 | `engine/stem/stem.py:117` | 总是 | ✅ 已接线 |
| `spur_stem_mesh`<br>短枝是否建网格（0=只出骨架线） | 滑杆 | `0 … 1`（步长 1） | `—` | 茎 | `engine/stem/stem.py:122` | 总是 | ✅ 已接线 |
| `up_bias`<br>树枝上偏置（-1=coef；0=贴母轴；1=强向上） | 滑杆 | `-1 … 1`（步长 0.05） | `—` | 茎 | `engine/stem/stem.py:163` | 总是 | ✅ 已接线 |
| `up_bias_jitter`<br>每枝上偏置抖动 ±σ | 滑杆 | `0 … 1`（步长 0.05） | `—` | 茎 | `engine/stem/stem.py:164` / `engine/stem/crown/growth.py:49` | 总是 | ✅ 已接线 |
| `twig_sides`<br>截面边数（-1=自动：按枝的投影宽度反算；0=旧行为；>0 全株统一该边数） | 滑杆 | `-1 … 36`（步长 1） | `—` | 茎 | `engine/stem/stem.py:127` | 总是 | ✅ 已接线 |
| `min_branch_diameter_mm`<br>子枝最小直径mm（0=不夹；避免细枝不可见） | 滑杆 | `0 … 200`（步长 1） | `—` | 茎 | `engine/stem/stem.py:128` | 总是 | ✅ 已接线 |
| `min_branch_diameter_ratio`<br>子枝最小直径/株高（比例口径，docs/30 §2.2b；0=关） | 滑杆 | `0 … 0.02`（步长 0.001） | `—` | 茎 | `engine/stem/stem.py:131` | 总是 | ✅ 已接线 |
| `tapered_tip`<br>末端收尖（默认 1=渐缩封尖；0=平截面旧行为，docs/30 §2.2b） | 滑杆 | `0 … 1`（步长 1） | `—` | 茎 | `engine/stem/stem.py:161` | 总是 | ✅ 已接线 |
| `scaffold_band`<br>主枝带宽（一级枝只在该 u 窗口出生；0=旧行为） | 滑杆 | `0 … 1.5`（步长 0.01） | `—` | 茎 | `engine/stem/stem.py:171` | 总是 | ✅ 已接线 |
| `apex_damp_scale`<br>顶端优势衰减倍率（-1=coef；0=关闭宽顶） | 滑杆 | `-1 … 3`（步长 0.05） | `—` | 茎 | `engine/stem/stem.py:172` | 总是 | ✅ 已接线 |
| `leaf_min_order`<br>叶站最低枝序（0=旧行为；3=内膛裸枝、叶只挂末梢） | 滑杆 | `0 … 6`（步长 1） | `—` | 茎 | `engine/stem/stem.py:173` | 总是 | ✅ 已接线 |
| `apex_clearance_scale`<br>顶部净空倍率（-1=coef；0=去顶整形，主枝可越顶） | 滑杆 | `-1 … 3`（步长 0.05） | `—` | 茎 | `engine/stem/stem.py:174` | 总是 | ✅ 已接线 |
| `limb_len_ratio`<br>主枝绝对长/株高（0=旧行为；短干长枝用） | 滑杆 | `0 … 1.2`（步长 0.02） | `—` | 茎 | `engine/stem/stem.py:175` | 总是 | ✅ 已接线 |
| `ribbon_diameter_mm`<br>条带化阈值直径mm（-1=自动：投影宽≤2.0px 的枝走条带；0=关闭；>0 细于该值的枝用长条面代替圆管） | 滑杆 | `-1 … 200`（步长 1） | `—` | 茎 | `engine/stem/stem.py:132` | 总是 | ✅ 已接线 |
| `ribbon_axial_spacing_mm`<br>条带专用轴向间距mm（0=沿用 axial_spacing；>0 仅条带加密，不影响树干） | 滑杆 | `0 … 200`（步长 1） | `—` | 茎 | `engine/stem/stem.py:134` | 总是 | ✅ 已接线 |
| `axial_spacing_mm`<br>轴向采样间距mm（-1=自动：按曲率反算环位，弯处密直处疏；0=旧行为；>0 按枝长算环数，短枝少环） | 滑杆 | `-1 … 1000`（步长 10） | `—` | 茎 | `engine/stem/stem.py:133` | 总是 | ✅ 已接线 |
| `trunk_axial_spacing_mm`<br>主干专用轴向间距mm（-1=自动：按主干曲率反算；0=沿用 axial；>0 只疏主干，不影响枝） | 滑杆 | `-1 … 1000`（步长 5） | `—` | 茎 | `engine/stem/stem.py:135` | 总是 | ✅ 已接线 |
| `sub_branch_length_ratio`<br>细枝/父枝长度比（0=用coef旧行为） | 滑杆 | `0 … 1`（步长 0.01） | `—` | 茎 | `engine/stem/stem.py:123` / `engine/stem/crown/growth.py:46` | 总是 | ✅ 已接线 |
| `leader_ratio`<br>顶端延长枝/父枝长度比（0=关闭旧行为） | 滑杆 | `0 … 2`（步长 0.05） | `—` | 茎 | `engine/stem/stem.py:137` | 总是 | ✅ 已接线 |
| `leader_droop_deg`<br>延长枝重力下垂总弯角（度，拱形） | 滑杆 | `0 … 120`（步长 5） | `—` | 茎 | `engine/stem/stem.py:138` | 总是 | ✅ 已接线 |
| `whip_ratio`<br>每个短枝点细长下垂枝/父枝长度比（0=关闭） | 滑杆 | `0 … 2`（步长 0.05） | `—` | 茎 | `engine/stem/stem.py:147` | 总是 | ✅ 已接线 |
| `whip_leaf_spacing_mm`<br>细长枝上叶/花密排间距mm（0=普通侧枝间距；仅作用于whip） | 滑杆 | `0 … 300`（步长 2） | `—` | 茎 | `engine/stem/stem.py:149` | 总是 | ✅ 已接线 |
| `leaf_density_per_length`<br>叶站密度（站/米，0=按叶间距/节间派生） | 滑杆 | `0 … 1000`（步长 1） | `—` | 茎 | `engine/stem/stem.py:153` | 总是 | ✅ 已接线 |
| `leaf_trunk_keep`<br>主干保留叶（0=主干裸、叶只挂侧枝） | 滑杆 | `0 … 1`（步长 1） | `—` | 茎 | `engine/stem/hosts.py:90` / `engine/stem/stem.py:155` | 总是 | ✅ 已接线 |
| `leaf_spacing_mm`<br>长枝上相邻叶轴向间距mm（0=旧行为，银杏长枝15–40） | 滑杆 | `0 … 500`（步长 5） | `—` | 茎 | `engine/stem/hosts.py:91` / `engine/stem/stem.py:156` | 总是 | ✅ 已接线 |
| `leaf_end_frac`<br>叶站铺到该u（0=coef旧行为；接近1=铺到顶芽） | 滑杆 | `0 … 1`（步长 0.02） | `—` | 茎 | `engine/stem/hosts.py:92` / `engine/stem/stem.py:157` | 总是 | ✅ 已接线 |
| `bud_length_mm`<br>顶芽长度mm（0=按末端半径自动） | 滑杆 | `0 … 500`（步长 5） | `—` | 茎 | `engine/stem/stem.py:159` | 总是 | ✅ 已接线 |
| `pubescence_density`<br>被毛密度 | 滑杆 | `0 … 1`（步长 0.02） | `—` | 被毛密度 ⇒ 表面毛层覆盖度 | `engine/stem/stem.py:183` / `engine/leaf/lamina.py:1636` | 总是 | ✅ 已接线 |
| `pubescence_length`<br>毛长 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 毛长 | `engine/stem/stem.py:184` / `engine/leaf/lamina.py:1637` | 总是 | ✅ 已接线 |
| `gland_dot_count`<br>腺点数 | 滑杆 | `0 … 200`（步长 1） | `—` | 腺点数 ⇒ 表面小腺点 | `engine/stem/stem.py:187` | 总是 | ✅ 已接线 |
| `spine_count`<br>刺数 | 滑杆 | `0 … 500`（步长 1） | `—` | 刺数（**未接线**，docs/109） |  | 总是 | ⚠️ **未接线**（已知缺口 docs/109） |
| `spine_length`<br>刺长 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 刺长 |  | 总是 | ⚠️ **未接线**（已知缺口 docs/109） |
| `micro_noise_frequency`<br>微噪声频率 | 滑杆 | `1 … 500`（步长 1） | `—` | 微噪声频率 ⇒ 表面细微起伏的密度 | `engine/stem/stem.py:190` / `engine/leaf/lamina.py:1514` | 总是 | ✅ 已接线 |
| `micro_noise_amplitude`<br>微噪声幅度 | 滑杆 | `0 … 1`（步长 0.02） | `—` | 微噪声幅度 ⇒ 起伏大小 | `engine/stem/stem.py:191` / `engine/leaf/lamina.py:1513` | 总是 | ✅ 已接线 |
| `base_hue`<br>基部色相 (°) | 滑杆 | `0 … 360`（步长 1） | `—` | 基部色相 ⇒ 顶点色（基部） | `engine/stem/stem.py:199` / `engine/leaf/lamina.py:1029` | 总是 | ✅ 已接线 |
| `base_saturation`<br>基部饱和度 | 滑杆 | `0 … 1`（步长 0.02） | `—` | 基部饱和度 | `engine/stem/stem.py:200` / `engine/leaf/lamina.py:1029` | 总是 | ✅ 已接线 |
| `base_lightness`<br>基部明度 | 滑杆 | `0 … 1`（步长 0.02） | `—` | 基部明度 | `engine/stem/stem.py:201` / `engine/leaf/lamina.py:1030` | 总是 | ✅ 已接线 |
| `apex_hue`<br>先端色相 (°) | 滑杆 | `0 … 360`（步长 1） | `—` | 先端色相 ⇒ 顶点色（先端） | `engine/stem/stem.py:202` / `engine/leaf/lamina.py:1031` | 总是 | ✅ 已接线 |
| `apex_saturation`<br>先端饱和度 | 滑杆 | `0 … 1`（步长 0.02） | `—` | 先端饱和度 | `engine/stem/stem.py:203` / `engine/leaf/lamina.py:1031` | 总是 | ✅ 已接线 |
| `apex_lightness`<br>先端明度 | 滑杆 | `0 … 1`（步长 0.02） | `—` | 先端明度 | `engine/stem/stem.py:204` / `engine/leaf/lamina.py:1032` | 总是 | ✅ 已接线 |
| `gradient_strength`<br>基→先端渐变强度 | 滑杆 | `0 … 1`（步长 0.02） | `—` | 基→先端渐变强度 ⇒ 两端色差插值幅度 | `engine/stem/stem.py:205` / `engine/leaf/lamina.py:1575` | 总是 | ✅ 已接线 |
| `base_blotch_strength`<br>基部斑块强度 | 滑杆 | `0 … 1`（步长 0.02） | `—` | 基部斑块强度 ⇒ 基部不规则色斑 | `engine/stem/stem.py:206` / `engine/leaf/lamina.py:1596` | 总是 | ✅ 已接线 |
| `variation_noise_strength`<br>色彩噪声强度 | 滑杆 | `0 … 1`（步长 0.02） | `—` | 色彩噪声强度 ⇒ 低频色斑 | `engine/stem/stem.py:207` / `engine/leaf/lamina.py:1603` | 总是 | ✅ 已接线 |
| `roughness`<br>粗糙度 | 滑杆 | `0.02 … 1`（步长 0.02） | `—` | 粗糙度通道（材质层） | `engine/geom/lamina.py:60` / `engine/tex/micro.py:180` | 总是 | ✅ 已接线 |
| `gloss_strength`<br>光泽强度 | 滑杆 | `0 … 1`（步长 0.02） | `—` | 光泽强度（材质层） | `engine/stem/stem.py:214` / `engine/leaf/lamina.py:1731` | 总是 | ✅ 已接线 |
| `clearcoat`<br>清漆层 | 滑杆 | `0 … 1`（步长 0.02） | `—` | 清漆层（材质层） |  | 总是 | ⚠️ **未接线**（已知缺口 docs/109） |
| `sss_strength`<br>次表面强度 | 滑杆 | `0 … 1`（步长 0.02） | `—` | 次表面强度（材质层） | `engine/stem/stem.py:216` / `engine/leaf/lamina.py:1733` | 总是 | ✅ 已接线 |
| `translucency`<br>透光 | 滑杆 | `0 … 1`（步长 0.02） | `—` | 透光（材质层） | `engine/stem/stem.py:217` / `engine/leaf/lamina.py:1732` | 总是 | ✅ 已接线 |
| `velvet_sheen`<br>绒光 | 滑杆 | `0 … 1`（步长 0.02） | `—` | 绒光（材质层） | `engine/stem/stem.py:219` / `engine/leaf/lamina.py:1734` | 总是 | ✅ 已接线 |

## 叶

| 参数 | 控件 | 取值域 / 枚举 | 默认 | 3D 塑形作用 | 引擎落点 | 适用条件 | 状态 |
|---|---|---|---|---|---|---|---|
| `outline_shape`<br>叶形 | 下拉 | `ovate`（卵形）、`obovate`（倒卵形）、`elliptic`（椭圆形）、`lanceolate`（披针形）、`oblanceolate`（倒披针形）、`oblong`（长圆形）、`orbicular`（圆形）、`spathulate`（匙形）、`linear`（线形）、`reniform`（肾形）、`cordate`（心形）、`sagittate`（箭形）、`hastate`（戟形）、`peltate`（盾形）、`pinnatifid`（羽状深裂）、`palmatifid`（掌状深裂）、`palmatipartite`（掌状全裂）、`pinnatipartite`（羽状全裂）、`dissected`（全裂）、`linear_lanceolate`（线披针形）、`trilobed`（三裂）、`acuminate_lanceolate`（渐尖披针形）、`flabellate`（扇形）、`spatulate`、`triangular`、`rhombic`、`obtriangular`、`semicircular` | `ovate` | 叶形 ⇒ 叶片轮廓（卵形/披针/心形…） | `engine/resolve.py:44` / `engine/geom/lamina.py:53` | 总是 | ✅ 已接线 |
| `apex`<br>叶尖 | 下拉 | `obtuse`（钝圆）、`rounded`（圆形）、`acute`（急尖）、`acuminate`（渐尖）、`caudate`（尾状）、`cuspidate`（骤尖）、`mucronate`（短凸尖）、`emarginate`（微凹）、`retuse`（微缺）、`truncate`（截形）、`obcordate`（倒心形）、`tridentate`（三浅齿）、`bifid`（二裂）、`fimbriate`（流苏状）、`erose`（啮蚀状） | `acuminate` | 叶尖 ⇒ 尖端形态（急尖/渐尖/凹缺/二裂…） | `engine/geom/lamina.py:54` / `engine/leaf/blade.py:374` | 总是 | ✅ 已接线 |
| `base`<br>叶基 | 下拉 | `cuneate`（楔形）、`rounded`（圆形）、`cordate`（心形）、`truncate`（截形）、`oblique`（偏斜）、`attenuate`（渐狭）、`clawed`（爪状）、`auriculate`（耳状）、`hastate`（戟形）、`sagittate`（箭形）、`acuminate`（渐尖）、`peltate`（盾形）、`cucullate`（兜状） | `cuneate` | 叶基 ⇒ 基部形态（楔形/心形/箭形/盾形…） | `engine/geom/lamina.py:29` / `engine/geom/registry.py:8` | 总是 | ✅ 已接线 |
| `symmetry`<br>对称性 | 下拉 | `symmetric`（两侧对称）、`asymmetric`（不对称）、`oblique_base`（仅基部偏斜） | `symmetric` | 叶的对称性（左右对称/不对称） | `engine/flower/assemble.py:96` / `engine/leaf/blade.py:374` | ⚠ 需 zygomorphy ≠ 0（否则改成两侧对称也没有不对称量） | ✅ 已接线 |
| `lamina_type`<br>叶型 | 下拉 | `simple`（单叶）、`compound`（复叶）、`pinnately_compound`（羽状复叶）、`palmately_compound`（掌状复叶）、`trifoliate`（三出复叶） | `simple` | 叶型 ⇒ 单叶/复叶（复叶才有叶轴实体） | `engine/leaf/lamina.py:2081` / `engine/leaf/params.py:84` | 总是 | ✅ 已接线 |
| `leaf_arrangement`<br>叶序 | 下拉 | `alternate`（互生）、`opposite`（对生）、`decussate`（交互对生）、`whorled`（轮生）、`basal`（基生）、`distichous`（二列）、`rosulate`（莲座状） | `alternate` | 叶序 ⇒ 互生/对生/交互对生/轮生/基生/二列/莲座 | `engine/leaf/lamina.py:2207` / `engine/leaf/params.py:74` | 总是 | ✅ 已接线 |
| `lobe_pattern`<br>裂片排列 | 下拉 | `opposite`（对生）、`alternate`（互生）、`pinnatifid`（羽状全裂）、`decurrent`（羽状延伸）、`palmatifid`（掌状全裂） | `opposite` | 裂片排列 ⇒ 裂口怎么排 | `engine/leaf/lamina.py:869` / `engine/leaf/params.py:262` | 总是 | ✅ 已接线 |
| `lobe_type`<br>裂型 | 下拉 | `palmate`（掌状分裂）、`pinnate`（羽状分裂）、`palmatifid`（掌状深裂）、`pinnatifid`（羽状深裂）、`pinnatisect`（全缘羽裂） | `palmate` | 裂型 ⇒ 羽状裂/掌状裂/全裂… | `engine/leaf/lamina.py:840` / `engine/leaf/params.py:264` | 总是 | ✅ 已接线 |
| `margin_type`<br>叶缘 | 下拉 | `entire`（全缘）、`serrate`（锯齿）、`serrulate`（细锯齿）、`crenate`（钝齿）、`crenulate`（细钝齿）、`dentate`（齿状）、`doubly_serrate`（重锯齿）、`undulate`（波状）、`sinuate`（深波状）、`lobed`（浅裂）、`incised`（深裂）、`revolute`（反卷）、`involute`（内卷）、`ciliate`（缘毛）、`spinose`（具刺）、`crisped`（皱波） | `—` | 叶缘 ⇒ 全缘/锯齿/波状/深裂… | `engine/tex/wrinkle.py:12` / `engine/leaf/lamina.py:1088` | 总是 | ✅ 已接线 |
| `venation`<br>脉序 | 下拉 | `pinnate`（羽状脉）、`palmate`（掌状脉）、`parallel`（平行脉）、`arcuate`、`brochidodromous`（脉端聚集）、`craspedodromous`（达缘脉）、`campylodromous`、`dichotomous`（二歧脉）、`invisible`（隐脉）、`actinodromous`（放射状脉）、`palinactinodromous`（复放射状脉）、`acrodromous`（顶出脉）、`camptodromous`（曲行脉）、`cladodromous`（枝状脉）、`reticulodromous`（网状脉）、`hyphodromous`（隐脉）、`semicraspedodromous`（半达缘脉）、`parallelodromous`（平行脉） | `LeafVenationParams` | 脉序 ⇒ 羽状/掌状/平行/网状…（脉纹几何） | `engine/leaf/lamina.py:1277` / `engine/leaf/params.py:128` | 总是 | ✅ 已接线 |
| `leaf_surface`<br>叶面 | 下拉 | `glabrous`（无毛）、`pubescent`（被毛）、`villous`（被长柔毛）、`hispid`（被刚毛）、`glaucous`（被白粉）、`punctate`（有腺点）、`rugose`（皱缩）、`plicate`（折叠状） | `—` | 叶面（2D 材质层） | `engine/leaf/lamina.py:1515` / `engine/leaf/params.py:143` | 总是 | ✅ 已接线 |
| `surface_quality`<br>表面质感 | 下拉 | `smooth`（无毛被）、`waxy`（蜡质）、`glossy`（光泽）、`velvety`（绒面）、`succulent`（肉质）、`thin_membranous`（薄膜质）、`translucent`（半透明）、`wrinkled`（皱质）、`rough`（粗糙）、`ribbed`（具棱）、`warty`（具瘤）、`farinose`（粉被）、`viscid`（黏质）、`coriaceous`（革质）、`membranous`（膜质）、`matte`（哑光）、`sericeous`（绢毛）、`araneous`（蛛丝状毛）、`glabrous`（无毛）、`pubescent`（短柔毛）、`tomentose`（绒毛）、`scabrous`（粗糙）、`glaucous`（苍白色）、`hispid`（糙硬毛）、`hairy` | `—` | 表面质感（2D 材质层） | `engine/stem/stem.py:192` / `engine/leaf/lamina.py:1516` | 总是 | ✅ 已接线 |
| `trichome_type`<br>毛被类型 | 下拉 | `none`（无毛）、`glabrous`（无毛）、`pubescent`（被毛）、`villous`（柔毛）、`tomentose`（绒毛）、`glandular_hairy`（腺毛）、`hispid`（糙毛）、`stellate`（星状毛）、`lepidote`（鳞片） | `—` | 毛被类型（2D 材质层） | `engine/stem/stem.py:185` / `engine/leaf/lamina.py:1638` | 总是 | ✅ 已接线 |
| `lowpoly_topology`<br>低模拓扑档 | 下拉 | `grid12`（3×4 网格（12 三角））、`grid20`（4×5 网格（24 三角））、`disk`（旧圆盘（49 顶点 / 80 三角）） | `grid12` | 叶 | `tools/web_preview_server.py:2382` | 总是 | ✅ 已接线 |
| `lowpoly_blade_surface`<br>blade 材质口径 | 下拉 | `color`（薄网格 + 顶点色）、`card`（薄网格 + 真 α 卡） | `color` | 叶 | `tools/web_preview_server.py:2386` | 总是 | ✅ 已接线 |
| `ref_length_mm`<br>标尺 ref_length (mm) | 滑杆 | `5 … 2000`（步长 5） | `200` | 叶的换算基准：所有归一化叶尺寸 × 它得毫米 | `engine/flower/placement.py:152` / `engine/stem/flowerstem.py:247` | 总是 | ✅ 已接线 |
| `length_width_ratio`<br>长宽比 | 滑杆 | `0.1 … 20`（步长 0.05） | `2.1` | 叶长宽比 ⇒ 叶片的基本比例 | `engine/leaf/blade.py:198` / `engine/leaf/lamina.py:740` | 总是 | ✅ 已接线 |
| `widest_point`<br>最宽处位置 (0基→1尖) | 滑杆 | `0.05 … 0.95`（步长 0.01） | `0.42` | 最宽处位置 ⇒ 叶片轮廓在哪一段最宽 | `engine/leaf/blade.py:193` / `engine/leaf/lamina.py:735` | 总是 | ✅ 已接线 |
| `petiole_length`<br>叶柄长 (×ref_length) | 滑杆 | `0 … 5`（步长 0.01） | `0.18` | 叶柄长（×ref_length）⇒ 叶柄伸出多少 | `engine/leaf/lamina.py:2200` / `engine/leaf/params.py:76` | 总是 | ✅ 已接线 |
| `petiole_ratio`<br>叶柄插入叶片比 | 滑杆 | `0 … 1`（步长 0.01） | `0.45` | 叶柄插入叶片比 ⇒ 叶柄插入叶身的深度 | `engine/leaf/lamina.py:2201` / `engine/leaf/params.py:253` | 总是 | ✅ 已接线 |
| `petiole_diameter`<br>叶柄直径 (×ref_length) | 滑杆 | `0.001 … 0.05`（步长 0.001） | `0.012` | 叶柄直径（×ref_length）⇒ 只对**复叶叶轴**有效 | `engine/leaf/lamina.py:2043` / `engine/leaf/params.py:254` | ⚠ 需 lamina_type=compound（只有复叶的叶轴实体用叶柄直径） | ✅ 已接线 |
| `phyllotaxy_angle_deg`<br>叶序角 (°) | 滑杆 | `0 … 360`（步长 0.5） | `137.5` | 叶序角 ⇒ 相邻叶的方位角步进（基生/莲座不适用） | `engine/leaf/lamina.py:2208` / `engine/leaf/params.py:257` | ⚠ 需 leaf_arrangement 不是 basal/rosulate（基生/莲座不按螺旋排布） | ✅ 已接线 |
| `internode_length`<br>节间长 (×ref_length) | 滑杆 | `0.01 … 1`（步长 0.01） | `0.12` | 节间长（×ref_length）⇒ 相邻着生点间距 | `engine/stem/hosts.py:169` / `engine/stem/stem.py:237` | 总是 | ✅ 已接线 |
| `leaf_angle_deg`<br>叶与茎夹角 (°) | 滑杆 | `0 … 180`（步长 1） | `35` | 叶与茎夹角 ⇒ 叶片张开程度 | `engine/leaf/blade.py:376` / `engine/leaf/lamina.py:91` | 总是 | ✅ 已接线 |
| `leaf_thickness`<br>叶厚 (×ref_length) | 滑杆 | `0.0005 … 0.02`（步长 0.0005） | `0.004` | 叶厚（×ref_length）⇒ 叶片厚度场 | `engine/leaf/lamina.py:1011` / `engine/leaf/params.py:271` | 总是 | ✅ 已接线 |
| `lobe_depth`<br>裂深 (深入局部半宽比) | 滑杆 | `0 … 0.9`（步长 0.01） | `0` | 裂深 ⇒ 叶片裂开多深（相对局部半宽） | `engine/leaf/lamina.py:845` / `engine/leaf/params.py:261` | 总是 | ✅ 已接线 |
| `lobe_count`<br>裂片数 | 滑杆 | `0 … 24`（步长 1） | `5` | 裂片数 ⇒ 叶裂成几片 | `engine/leaf/lamina.py:864` / `engine/leaf/params.py:263` | 总是 | ✅ 已接线 |
| `leaflet_count`<br>小叶数 (复叶) | 滑杆 | `1 … 40`（步长 1） | `3` | 小叶数（复叶）⇒ 复叶的小叶数量 | `engine/leaf/lamina.py:2080` / `engine/leaf/params.py:220` | 总是 | ✅ 已接线 |
| `leaflet_size`<br>小叶长 ÷ 叶轴长 (蕨类短/棕榈长) | 滑杆 | `0.05 … 1`（步长 0.01） | `0.35` | 小叶长 ÷ 叶轴长 ⇒ 蕨类/棕榈的小叶比例 | `engine/leaf/lamina.py:2091` / `engine/leaf/params.py:267` | 总是 | ✅ 已接线 |
| `curvature_deg`<br>整体拱垂角 (正=下垂, 蕨/棕榈/禾草) | 滑杆 | `-120 … 120`（步长 1） | `—` | 整体拱垂角 ⇒ 叶片下垂/上翘 | `engine/leaf/lamina.py:2175` / `engine/leaf/params.py:189` | 总是 | ✅ 已接线 |
| `curl_radius_ratio`<br>叶尖卷曲半径 (×叶长, 0=关) | 滑杆 | `0 … 0.9`（步长 0.01） | `0.1` | 瓣尖卷曲的**卷曲半径/瓣长**（≤0.9）。实际半径会被瓣长容量自动收紧以容纳圈数 | `engine/morph/curl.py:48` / `engine/morph/sources.py:175` | 总是 | ✅ 已接线 |
| `curl_turns`<br>叶尖卷曲圈数 (+正面卷 / −背面翻) | 滑杆 | `-2.5 … 2.5`（步长 0.05） | `0` | 瓣尖卷曲的**圈数**（1圈=360°，滑杆 ±2.5 圈）；正=向近轴面内卷、负=向远轴面外翻 | `engine/morph/curl.py:47` / `engine/morph/sources.py:176` | 总是 | ✅ 已接线 |
| `curl_start_ratio`<br>起卷位置 (叶长占比) | 滑杆 | `0 … 0.9`（步长 0.01） | `0` | 起卷位置 = 基部保持平直的瓣长占比（0=自动：由卷曲量反推直段长度） | `engine/morph/curl.py:101` / `engine/morph/sources.py:177` | 总是 | ✅ 已接线 |
| `curl_gap_ratio`<br>卷曲圈间隙 (×叶厚) | 滑杆 | `0 … 1`（步长 0.05） | `0.3` | 相邻圈的净间隙/瓣厚（螺距=瓣厚×(1+gap)）⇒ ≥0 即构造上**不穿插** | `engine/morph/curl.py:94` / `engine/morph/sources.py:178` | 总是 | ✅ 已接线 |
| `asymmetry_amount`<br>不对称量 | 滑杆 | `0 … 1`（步长 0.01） | `0` | 不对称量 ⇒ 叶片左右不对称程度 | `engine/leaf/lamina.py:884` / `engine/leaf/params.py:218` | 总是 | ✅ 已接线 |
| `rachis_length`<br>叶轴长 (复叶) | 滑杆 | `0 … 1`（步长 0.01） | `0` | 叶轴长（复叶）⇒ 复叶的中轴长度 | `engine/leaf/lamina.py:2092` / `engine/leaf/params.py:266` | 总是 | ✅ 已接线 |
| `stipule_length`<br>托叶长 (×ref_length) | 滑杆 | `0 … 0.5`（步长 0.005） | `0.06` | 托叶长（×ref_length）⇒ 叶基两侧的附属物 | `engine/leaf/lamina.py:2204` / `engine/leaf/params.py:268` | 总是 | ✅ 已接线 |
| `stipule_width`<br>托叶宽 (×ref_length) | 滑杆 | `0 … 0.5`（步长 0.005） | `0.04` | 托叶宽（×ref_length） | `engine/leaf/lamina.py:2205` / `engine/leaf/params.py:269` | 总是 | ✅ 已接线 |
| `stipule_direction`<br>托叶张角 (°) | 滑杆 | `0 … 90`（步长 1） | `25` | 托叶张角（°）⇒ 托叶朝哪张 | `engine/leaf/lamina.py:2206` / `engine/leaf/params.py:270` | 总是 | ✅ 已接线 |
| `margin_depth`<br>叶缘起伏幅度 | 滑杆 | `0 … 0.3`（步长 0.005） | `—` | 叶缘起伏幅度 ⇒ 锯齿/波状边缘的深浅 | `engine/tex/wrinkle.py:13` / `engine/leaf/lamina.py:1103` | ⚠ 需 margin_type 不是 entire（全缘叶没有边缘起伏） | ✅ 已接线 |
| `margin_frequency`<br>叶缘起伏周期数 | 滑杆 | `1 … 60`（步长 1） | `—` | 叶缘起伏周期数 ⇒ 边缘有多少个齿 | `engine/tex/wrinkle.py:14` / `engine/leaf/lamina.py:1106` | 总是 | ✅ 已接线 |
| `margin_irregularity`<br>叶缘不规则度 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 叶缘不规则度 ⇒ 齿的不齐整程度 | `engine/leaf/lamina.py:1107` / `engine/leaf/params.py:121` | 总是 | ✅ 已接线 |
| `margin_curl_angle_deg`<br>叶缘卷曲角 (°) | 滑杆 | `-90 … 90`（步长 1） | `—` | 叶缘卷曲角（°）⇒ 边缘向背面翻卷 | `engine/tex/wrinkle.py:15` / `engine/leaf/blade.py:375` | 总是 | ✅ 已接线 |
| `secondary_vein_count`<br>单侧侧脉数 | 滑杆 | `0 … 30`（步长 1） | `—` | 单侧侧脉数 ⇒ 羽状脉的侧脉条数 | `engine/leaf/lamina.py:1283` / `engine/leaf/params.py:130` | 总是 | ✅ 已接线 |
| `secondary_vein_angle_deg`<br>侧脉分叉角 (°) | 滑杆 | `5 … 80`（步长 1） | `—` | 侧脉分叉角（°）⇒ 侧脉与中脉的夹角 | `engine/leaf/lamina.py:1284` / `engine/leaf/params.py:131` | 总是 | ✅ 已接线 |
| `reticulation_density`<br>细网脉密度 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 细网脉密度 ⇒ 网状脉的细密程度 | `engine/leaf/lamina.py:1430` / `engine/leaf/params.py:132` | 总是 | ✅ 已接线 |
| `vein_width`<br>脉宽 (×ref_length) | 滑杆 | `0 … 0.1`（步长 0.001） | `—` | 脉宽（×ref_length）⇒ 脉纹粗细 | `engine/leaf/lamina.py:1420` / `engine/leaf/params.py:134` | 总是 | ✅ 已接线 |
| `vein_opacity`<br>脉不透明度 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 脉不透明度 ⇒ 脉纹的深浅 | `engine/leaf/lamina.py:1592` / `engine/leaf/params.py:135` | 总是 | ✅ 已接线 |
| `vein_bump_strength`<br>脉凸起强度 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 脉凸起强度 ⇒ 脉在几何上的隆起 | `engine/leaf/lamina.py:1455` / `engine/leaf/params.py:136` | 总是 | ✅ 已接线 |
| `vein_color_delta`<br>脉色明度偏移 | 滑杆 | `-1 … 1`（步长 0.01） | `0.22` | 脉色明度偏移 ⇒ 脉与叶面的色差 | `engine/morph/fields.py:432` / `engine/morph/pigment.py:273` | 总是 | ✅ 已接线 |
| `pubescence_density`<br>毛层密度 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 毛层密度 | `engine/stem/stem.py:183` / `engine/leaf/lamina.py:1636` | 总是 | ✅ 已接线 |
| `pubescence_length`<br>毛长 (×ref_length) | 滑杆 | `0 … 0.1`（步长 0.001） | `—` | 毛长（×ref_length） | `engine/stem/stem.py:184` / `engine/leaf/lamina.py:1637` | 总是 | ✅ 已接线 |
| `micro_noise_frequency`<br>微噪声频率 | 滑杆 | `1 … 200`（步长 1） | `—` | 微噪声频率 ⇒ 叶面细微起伏 | `engine/stem/stem.py:190` / `engine/leaf/lamina.py:1514` | 总是 | ✅ 已接线 |
| `micro_noise_amplitude`<br>微噪声幅度 | 滑杆 | `0 … 0.05`（步长 0.001） | `—` | 微噪声幅度 | `engine/stem/stem.py:191` / `engine/leaf/lamina.py:1513` | 总是 | ✅ 已接线 |
| `base_hue`<br>基部色相 (°) | 滑杆 | `0 … 360`（步长 1） | `—` | 基部色相 ⇒ 顶点色（叶基） | `engine/stem/stem.py:199` / `engine/leaf/lamina.py:1029` | 总是 | ✅ 已接线 |
| `base_saturation`<br>基部饱和度 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 基部饱和度 | `engine/stem/stem.py:200` / `engine/leaf/lamina.py:1029` | 总是 | ✅ 已接线 |
| `base_lightness`<br>基部明度 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 基部明度 | `engine/stem/stem.py:201` / `engine/leaf/lamina.py:1030` | 总是 | ✅ 已接线 |
| `apex_hue`<br>先端色相 (°) | 滑杆 | `0 … 360`（步长 1） | `—` | 先端色相 ⇒ 顶点色（叶尖） | `engine/stem/stem.py:202` / `engine/leaf/lamina.py:1031` | 总是 | ✅ 已接线 |
| `apex_saturation`<br>先端饱和度 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 先端饱和度 | `engine/stem/stem.py:203` / `engine/leaf/lamina.py:1031` | 总是 | ✅ 已接线 |
| `apex_lightness`<br>先端明度 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 先端明度 | `engine/stem/stem.py:204` / `engine/leaf/lamina.py:1032` | 总是 | ✅ 已接线 |
| `gradient_strength`<br>方向梯度强度 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 方向梯度强度 ⇒ 基→尖的色差幅度 | `engine/stem/stem.py:205` / `engine/leaf/lamina.py:1575` | 总是 | ✅ 已接线 |
| `base_blotch_strength`<br>基部斑驳强度 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 基部斑驳强度 | `engine/stem/stem.py:206` / `engine/leaf/lamina.py:1596` | 总是 | ✅ 已接线 |
| `variation_noise_strength`<br>低频斑驳强度 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 低频斑驳强度 | `engine/stem/stem.py:207` / `engine/leaf/lamina.py:1603` | 总是 | ✅ 已接线 |
| `roughness`<br>粗糙度 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 粗糙度通道（材质层） | `engine/geom/lamina.py:60` / `engine/tex/micro.py:180` | 总是 | ✅ 已接线 |
| `gloss_strength`<br>光泽强度 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 光泽强度（材质层） | `engine/stem/stem.py:214` / `engine/leaf/lamina.py:1731` | 总是 | ✅ 已接线 |
| `clearcoat`<br>清漆层 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 清漆层（材质层） | `engine/stem/stem.py:215` / `engine/leaf/lamina.py:1731` | 总是 | ✅ 已接线 |
| `sss_strength`<br>次表面散射 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 次表面散射（材质层） | `engine/stem/stem.py:216` / `engine/leaf/lamina.py:1733` | 总是 | ✅ 已接线 |
| `translucency`<br>透光性 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 透光性（材质层） | `engine/stem/stem.py:217` / `engine/leaf/lamina.py:1732` | 总是 | ✅ 已接线 |
| `normal_strength`<br>法线强度 | 滑杆 | `0 … 2`（步长 0.01） | `—` | 法线强度（材质层） | `engine/stem/stem.py:218` / `engine/leaf/lamina.py:1797` | 总是 | ✅ 已接线 |
| `velvet_sheen`<br>绒光 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 绒光（材质层） | `engine/stem/stem.py:219` / `engine/leaf/lamina.py:1734` | 总是 | ✅ 已接线 |
| `anisotropy`<br>各向异性 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 各向异性（材质层） | `engine/leaf/lamina.py:1828` / `engine/leaf/params.py:177` | 总是 | ✅ 已接线 |
| `count`<br>单节叶数 | 滑杆 | `1 … 12`（步长 1） | `—` | 单节叶数 ⇒ 每节着生几片叶（**倍数**，不是片数） | `engine/stem/stem.py:78` / `engine/stem/crown/growth.py:247` | 总是 | ✅ 已接线 |
| `radial_start_deg`<br>起始方位角 (°) | 滑杆 | `0 … 360`（步长 1） | `—` | 起始方位角（°）⇒ 第一片叶朝哪 | `engine/stem/hosts.py:19` / `engine/stem/stem.py:79` | 总是 | ✅ 已接线 |
| `radial_step_deg`<br>径向步进 (°) | 滑杆 | `0 … 360`（步长 1） | `—` | 径向步进（°）⇒ 相邻叶的方位角间隔（由 count 推导，360/count） | `engine/stem/stem.py:80` / `engine/leaf/lamina.py:89` | 总是 | ✅ 已接线 |
| `radial_jitter_deg`<br>方位抖动 (°) | 滑杆 | `0 … 45`（步长 0.5） | `—` | 方位抖动（°） | `engine/stem/stem.py:81` / `engine/stem/crown/growth.py:47` | 总是 | ✅ 已接线 |
| `tilt_deg`<br>张开角 (°) | 滑杆 | `0 … 180`（步长 1） | `—` | 张开角（°）⇒ 叶片相对茎的仰角 | `engine/flower/placement.py:154` / `engine/stem/hosts.py:20` | 总是 | ✅ 已接线 |
| `tilt_jitter_deg`<br>张开角抖动 (°) | 滑杆 | `0 … 30`（步长 0.5） | `0` | 张开角抖动（°） | `engine/flower/assemble.py:294` / `engine/flower/placement.py:156` | ⚠ 需 symmetry_lock=0 | ✅ 已接线 |
| `scale`<br>缩放 | 滑杆 | `0.05 … 2`（步长 0.01） | `—` | 缩放 ⇒ 单片叶的大小 | `engine/flower/placement.py:158` / `engine/stem/stem.py:84` | 总是 | ✅ 已接线 |
| `scale_jitter`<br>缩放抖动 | 滑杆 | `0 … 1`（步长 0.01） | `—` | 缩放抖动 | `engine/flower/placement.py:172` / `engine/stem/stem.py:85` | 总是 | ✅ 已接线 |
| `roll_jitter_deg`<br>绕叶轴自转抖动 (°) | 滑杆 | `0 … 90`（步长 0.5） | `—` | 叶 | `engine/flower/placement.py:173` / `engine/leaf/params.py:193` | 总是 | ✅ 已接线 |
| `phase`<br>相位 (°) | 滑杆 | `0 … 360`（步长 1） | `—` | 相位 ⇒ 上下节叶片的错位角 | `engine/stem/stem.py:86` / `engine/leaf/lamina.py:95` | 总是 | ✅ 已接线 |
| `lowpoly_fold_deg`<br>低模·横向V折角 (°) | 滑杆 | `-45 … 45`（步长 0.5） | `7.5` | 叶 |  | 总是 | ⚠️ **未接线**（UI 有、引擎不读） |
| `lowpoly_curl_ratio`<br>低模·端部下卷 (×叶长) | 滑杆 | `-0.5 … 0.5`（步长 0.01） | `0.1` | 叶 |  | 总是 | ⚠️ **未接线**（UI 有、引擎不读） |
| `lowpoly_cup_ratio`<br>低模·横向杯形 (×半宽) | 滑杆 | `-1.5 … 1.5`（步长 0.01） | `0.06` | 叶 |  | 总是 | ⚠️ **未接线**（UI 有、引擎不读） |
| `lowpoly_twist_deg`<br>低模·绕轴扭转 (°) | 滑杆 | `-30 … 30`（步长 0.5） | `3.4` | 叶 |  | 总是 | ⚠️ **未接线**（UI 有、引擎不读） |
| `lowpoly_nu`<br>低模·横向顶点数 (0=按档) | 滑杆 | `0 … 12`（步长 1） | `0` | 叶 |  | 总是 | ⚠️ **未接线**（UI 有、引擎不读） |
| `lowpoly_nv`<br>低模·长轴顶点数 (0=按档) | 滑杆 | `0 … 12`（步长 1） | `0` | 叶 |  | 总是 | ⚠️ **未接线**（UI 有、引擎不读） |

## 花序

| 参数 | 控件 | 取值域 / 枚举 | 默认 | 3D 塑形作用 | 引擎落点 | 适用条件 | 状态 |
|---|---|---|---|---|---|---|---|
| `inflorescence_type`<br>花序类型 | 下拉 | `raceme`（总状花序）、`spike`（穗状花序）、`umbel`（伞形花序）、`capitulum`（头状花序）、`cyme`（聚伞花序）、`corymb`（伞房花序）、`inflorescence_raceme`（总状花序）、`inflorescence_spike`（穗状花序）、`inflorescence_panicle`（圆锥花序）、`inflorescence_umbel`（伞形花序）、`inflorescence_capitulum`（头状花序）、`inflorescence_cyme`（聚伞花序）、`inflorescence_verticillaster`（轮伞花序）、`inflorescence_thyrse`（圆锥聚伞花序）、`panicle`（圆锥花序）、`spadix`（肉穗花序） | `—` | 花序类型 → 总状/穗状/伞形/头状/聚伞/伞房 | `engine/flower/inflorescence.py:277` | ⚠ 顶生单花不建花序 | ✅ 已接线 |
| `axis_shape`<br>中心体形态 | 下拉 | `tube`（圆柱）、`capsule`（胶囊）、`cone`（锥体）、`spindle`（纺锤）、`sphere`（球体）、`none`（无中心体） | `—` | 花序 | `engine/flower/inflorescence.py:284` | ⚠ 顶生单花不建花序 | ✅ 已接线 |
| `axis_body`<br>轴体归属 | 下拉 | `legacy`（旧路径）、`continuum`（茎的延续）、`slender`（细轴）、`fleshy`（肉质轴）、`receptacle`（花托）、`none`（不建） | `—` | 花序 | `engine/flower/inflorescence.py:285` | 总是 | ✅ 已接线 |
| `capitulum_shape`<br>花盘形状 | 下拉 | `flat`（平面）、`convex`（丘状）、`conical`（锥状）、`umbellate`（浅碟）、`columnar`（柱状）、`none`（不适用（非头状花序）） | `—` | 花盘形状 → 头状花序的花盘轮廓 | `engine/flower/inflorescence.py:377` | ⚠ 仅头状花序适用 | ✅ 已接线 |
| `disc_floret_style`<br>盘花花冠形态 | 下拉 | `papillate`（乳突状）、`truncate`（平截状）、`tubular`（管状）、`none`（不适用（非头状花序）） | `—` | 盘花花冠形态 → 乳突/截平/筒状 | `engine/flower/inflorescence.py:378` | ⚠ 仅头状花序盘花适用 | ✅ 已接线 |
| `flower_count`<br>花朵数 | 滑杆 | `1 … 200`（步长 1） | `—` | 花朵数 → 花序里的小花数量 | `engine/flower/inflorescence.py:276` / `tools/web_preview_server.py:3610` | ⚠ 顶生单花不建花序 | ✅ 已接线 |
| `axis_length_mm`<br>花序轴长 (mm) | 滑杆 | `5 … 300`（步长 1） | `—` | 花序轴长 → 花序中轴长度 | `engine/flower/inflorescence.py:81` | ⚠ 顶生单花不建花序 | ✅ 已接线 |
| `axis_radius_mm`<br>花序轴半径 (mm) | 滑杆 | `0.1 … 60`（步长 0.5） | `—` | 花序轴半径 → 中轴粗细 | `engine/flower/inflorescence.py:82` | ⚠ 顶生单花不建花序 | ✅ 已接线 |
| `axis_radius_ratio`<br>轴半径/茎梢半径比（continuum 派生） | 滑杆 | `0 … 1.5`（步长 0.02） | `—` | 花序 | `engine/flower/inflorescence.py:286` | 总是 | ✅ 已接线 |
| `branch_angle_deg`<br>花梗张角 (°) | 滑杆 | `0 … 85`（步长 1） | `42` | 花梗张角 → 小花相对中轴张开角度 | `engine/flower/inflorescence.py:94` / `engine/stem/stem.py:297` | ⚠ 该类型花梗不按张角放射 | ✅ 已接线 |
| `spread_deg`<br>螺旋发散角 (°) | 滑杆 | `30 … 180`（步长 0.5） | `—` | 螺旋发散角 → 小花在轴上的螺旋排布步进 | `engine/flower/inflorescence.py:95` | ⚠ 该类型不按螺旋方位角排布 | ✅ 已接线 |
| `axis_droop_deg`<br>序轴下垂俯仰角 (°) | 滑杆 | `0 … 180`（步长 1） | `—` | 花序 | `engine/flower/inflorescence.py:98` | 总是 | ✅ 已接线 |
| `capitulum_radius_mm`<br>头状花托半径 (mm) | 滑杆 | `2 … 200`（步长 0.5） | `—` | 头状花托半径 → 头状花序的花盘大小 | `engine/flower/inflorescence.py:99` / `tools/web_preview_server.py:3716` | ⚠ 仅头状花序适用 | ✅ 已接线 |
| `capitulum_dome_height_frac`<br>花托穹面高度比 | 滑杆 | `0.02 … 1`（步长 0.01） | `—` | 花托穹面高度比 → 头状花序的拱起程度 | `engine/flower/inflorescence.py:102` | ⚠ 仅头状花序适用 | ✅ 已接线 |
| `capitulum_disc_radius_frac`<br>盘花铺盘半径比 | 滑杆 | `0.2 … 1`（步长 0.01） | `—` | 盘花铺盘半径比 → 盘花覆盖范围 | `engine/flower/capitulum.py:241` / `engine/flower/inflorescence.py:120` | ⚠ 仅头状花序新形态轴路径适用 | ✅ 已接线 |
| `capitulum_floret_tilt_base`<br>盘花中心倾角 (°) | 滑杆 | `0 … 90`（步长 1） | `—` | 盘花中心倾角 → 盘心小花的倾角 | `engine/flower/capitulum.py:248` / `engine/flower/inflorescence.py:118` | ⚠ 仅头状花序盘花倾角适用 | ✅ 已接线 |
| `capitulum_floret_tilt_gain`<br>盘花外缘倾角增量 (°) | 滑杆 | `0 … 90`（步长 1） | `—` | 盘花外缘倾角增量 → 向外缘递增的张开 | `engine/flower/capitulum.py:250` / `engine/flower/inflorescence.py:119` | ⚠ 仅头状花序盘花倾角适用 | ✅ 已接线 |
| `disc_floret_size_mm`<br>单枚盘花花冠直径 (mm) | 滑杆 | `0 … 20`（步长 0.1） | `—` | 单枚盘花花冠直径 → 盘花大小 | `engine/flower/inflorescence.py:398` | ⚠ 仅头状花序盘花适用 | ✅ 已接线 |
| `disc_floret_lobes`<br>盘花花冠裂片数 | 滑杆 | `0 … 8`（步长 1） | `—` | 盘花花冠裂片数 → 盘花花冠的裂片 | `engine/flower/inflorescence.py:398` | ⚠ 仅头状花序盘花适用 | ✅ 已接线 |
| `ray_floret_count`<br>舌状花每轮片数 | 滑杆 | `0 … 200`（步长 1） | `—` | 舌状花每轮片数 → 舌状花的片数 | `engine/flower/inflorescence.py:377` | ⚠ 仅头状花序舌状花适用 | ✅ 已接线 |
| `ray_whorl_count`<br>舌状花轮数 | 滑杆 | `0 … 4`（步长 1） | `—` | 舌状花轮数 → 舌状花分几轮 | `engine/flower/inflorescence.py:404` | ⚠ 仅头状花序舌状花适用 | ✅ 已接线 |
| `ray_floret_length_mm`<br>单枚舌状花长 (mm) | 滑杆 | `0 … 80`（步长 0.1） | `—` | 单枚舌状花长 → 舌片长度 | `engine/flower/inflorescence.py:407` | ⚠ 仅头状花序舌状花适用 | ✅ 已接线 |
| `ray_floret_width_mm`<br>单枚舌状花最宽处 (mm) | 滑杆 | `0 … 40`（步长 0.1） | `—` | 单枚舌状花最宽处 → 舌片宽度 | `engine/flower/inflorescence.py:408` | ⚠ 仅头状花序舌状花适用 | ✅ 已接线 |

## 花苞

| 参数 | 控件 | 取值域 / 枚举 | 默认 | 3D 塑形作用 | 引擎落点 | 适用条件 | 状态 |
|---|---|---|---|---|---|---|---|
| `bud_shape`<br>花苞形状 | 下拉 | `ovoid`（卵形）、`ellipsoid`（椭圆形）、`acute_ovoid`（尖卵形）、`globose`（球形）、`fusiform`（纺锤形） | `ovoid` | 芽形（**未接线**，docs/109 死开关）→ 芽的外形 | `engine/flower/bud.py:130` / `engine/stem/stem.py:308` | 总是 | ✅ 已接线 |
| `bud_stage`<br>发育阶段 (0=花蕾 1=盛开) | 滑杆 | `0 … 1`（步长 0.01） | `—` | 发育阶段 → 0=花蕾 1=盛开（连续过渡） | `engine/flower/bud.py:55` | 总是 | ✅ 已接线 |
| `bud_slenderness`<br>花苞细长倍率 | 滑杆 | `0.6 … 1.6`（步长 0.02） | `—` | 花苞细长倍率 → 花蕾期瓣的纵向拉伸 | `engine/flower/bud.py:136` | 总是 | ✅ 已接线 |
| `bud_twist`<br>芽内螺旋卷折 | 滑杆 | `0 … 1`（步长 0.02） | `—` | 芽内螺旋卷折 → 花蕾内部卷折 | `engine/flower/bud.py:60` | 总是 | ✅ 已接线 |
| `bud_crinkle`<br>压缩皱褶强度 | 滑杆 | `0 … 1`（步长 0.02） | `—` | 压缩皱褶强度 → 花蕾期挤压皱纹 | `engine/flower/bud.py:61` | 总是 | ✅ 已接线 |
| `sepal_wrap`<br>萼片包裹度 | 滑杆 | `0.5 … 1`（步长 0.02） | `—` | 萼片包裹度 → 萼片把花蕾包住的程度 | `engine/flower/bud.py:63` | 总是 | ✅ 已接线 |
| `bud_green_mix`<br>花苞掺绿强度 | 滑杆 | `0 … 1`（步长 0.02） | `—` | 花苞掺绿强度 → 花蕾未开时的绿色素 | `engine/flower/bud.py:65` | 总是 | ✅ 已接线 |

## 整株 · 花序着生（DP-13）

| 参数 | 控件 | 取值域 / 枚举 | 默认 | 3D 塑形作用 | 引擎落点 | 适用条件 | 状态 |
|---|---|---|---|---|---|---|---|
| `flower_mode`<br>着生模式 | 下拉 | `none`、`terminal`（顶生）、`axillary`（腋生）、`both` | `terminal` | 花序着生通道：顶生（主轴末端 1 朵）/ 腋生（叶腋簇生）/ 两者；`none` ⇒ 整株不装花 | `tools/web_preview_server.py:1069` | 总是 | ✅ 已接线 |
| `leaves_mode`<br>叶片生成 | 下拉 | `on`、`off` | `on` | 整株 · 花序着生（DP-13） | `tools/plant_export_quad.py:242` / `tools/web_preview_server.py:3624` | 总是 | ✅ 已接线 |
| `flower_density`<br>花序密度 (个/米) | 滑杆 | `0 … 300`（步长 0.5） | `2` | 着生密度（个/米）：沿花序轴撒多少簇 ⇒ 花数随密度线性增加 | `tools/web_preview_server.py:3930` | 总是 | ✅ 已接线 |
| `flower_scale`<br>花序缩放 | 滑杆 | `0.1 … 20`（步长 0.1） | `1` | 花朵整体缩放（相对基准瓣长）⇒ 花冠大小 | `tools/web_preview_server.py:3938` | 总是 | ✅ 已接线 |
| `flower_to_plant_ratio`<br>花/株比（瓣长÷株高，0=独立标定） | 滑杆 | `0 … 0.5`（步长 0.01） | `0` | 整株 · 花序着生（DP-13） | `tools/web_preview_server.py:3641` | 总是 | ✅ 已接线 |
| `head_droop_deg`<br>花头下垂角 (°) | 滑杆 | `0 … 180`（步长 1） | `0` | 整株 · 花序着生（DP-13） | `tools/web_preview_server.py:3261` | 总是 | ✅ 已接线 |
| `head_droop_auto`<br>花头自动下垂 (0/1) | 滑杆 | `0 … 1`（步长 1） | `0` | 整株 · 花序着生（DP-13） | `tools/web_preview_server.py:3264` | 总是 | ✅ 已接线 |
| `flower_quad_size_mm`<br>花卡边长 (mm，quad 花方片) | 滑杆 | `10 … 300`（步长 1） | `30` | 整株 · 花序着生（DP-13） | `tools/web_preview_server.py:972` | 总是 | ✅ 已接线 |
| `flower_tilt_deg`<br>花序倾角 (°) | 滑杆 | `0 … 80`（步长 1） | `20` | 花面倾角 ⇒ 花朝上/侧向（双向量对齐的第二轴） | `tools/web_preview_server.py:3935` | 总是 | ✅ 已接线 |
| `flower_tilt_jitter_deg`<br>倾角抖动 (°) | 滑杆 | `0 … 30`（步长 1） | `8` | 倾角随机抖动 ⇒ 花朝向的自然差异 | `tools/web_preview_server.py:3211` | 总是 | ✅ 已接线 |
| `flower_scale_jitter`<br>花朵大小抖动 (±σ) | 滑杆 | `0 … 0.5`（步长 0.01） | `0.12` | 整株 · 花序着生（DP-13） | `tools/web_preview_server.py:3214` | 总是 | ✅ 已接线 |
| `flower_roll_jitter_deg`<br>花朵自转抖动 (°) | 滑杆 | `0 … 180`（步长 1） | `35` | 整株 · 花序着生（DP-13） | `tools/web_preview_server.py:3215` | 总是 | ✅ 已接线 |
| `flower_peduncle_mm`<br>花柄长 (mm) | 滑杆 | `0 … 200`（步长 1） | `0` | 花柄长：0 ⇒ 花直接坐在着生点（无柄）；>0 ⇒ 建花柄网格 | `tools/web_preview_server.py:2947` | 总是 | ✅ 已接线 |
| `flower_maturity`<br>花朵成熟度（0=花蕾 1=盛开） | 滑杆 | `0.05 … 1`（步长 0.05） | `1` | 整株 · 花序着生（DP-13） |  | 总是 | ⚠️ **未接线**（UI 有、引擎不读） |
| `flower_leaf_clearance_mm`<br>花周叶净距 (mm，0=自动) | 滑杆 | `0 … 200`（步长 1） | `0` | 整株 · 花序着生（DP-13） | `tools/web_preview_server.py:4016` | 总是 | ✅ 已接线 |

## 花朵 · 自适应开关

| 参数 | 控件 | 取值 | 默认 | 3D 塑形作用 | 适用条件 |
|---|---|---|---|---|---|
| `whorl_auto`<br>轮间自适应（按「枚数 × 轮数」自动派生逐轮参数） | 勾选框 | 开 / 关 | `True` | 开关：开 ⇒ 逐轮参数由「枚数 × 轮数」按植物学规则派生（docs/10 §3.1.9）；关 ⇒ 4 个手动轮间滑杆生效 | 总是 |

## 花器官 · 建不建（开关）

| 参数 | 控件 | 取值 | 3D 作用 | 引擎落点 |
|---|---|---|---|---|
| `show_calyx`<br>萼片 | 勾选框 | True / False | 关闭 ⇒ 该器官**不建网格**（顶点数下降）；相关器官参数随之不适用 | `engine/flower/full.py:115` |
| `show_receptacle`<br>花托 | 勾选框 | True / False | 关闭 ⇒ 该器官**不建网格**（顶点数下降）；相关器官参数随之不适用 | `engine/flower/full.py:120` |
| `show_pedicel`<br>花梗 | 勾选框 | True / False | 关闭 ⇒ 该器官**不建网格**（顶点数下降）；相关器官参数随之不适用 | `engine/flower/full.py:122` / `tools/web_preview_server.py:806` |
| `show_stamens`<br>雄蕊 | 勾选框 | True / False | 关闭 ⇒ 该器官**不建网格**（顶点数下降）；相关器官参数随之不适用 | `engine/flower/full.py:118` |
| `show_pistil`<br>雌蕊 | 勾选框 | True / False | 关闭 ⇒ 该器官**不建网格**（顶点数下降）；相关器官参数随之不适用 | `engine/flower/full.py:119` |
| `show_nectary`<br>蜜腺 | 勾选框 | True / False | 关闭 ⇒ 该器官**不建网格**（顶点数下降）；相关器官参数随之不适用 | `engine/flower/full.py:116` |
| `show_ovules`<br>胚珠 | 勾选框 | True / False | 关闭 ⇒ 该器官**不建网格**（顶点数下降）；相关器官参数随之不适用 | `engine/flower/full.py:117` |

## 颜色（HSL）

| 输入 | 默认 (H,S,L) | 3D 作用 |
|---|---|---|
| `base_color_hsl`<br>主色 HSL | `[342.0, 0.58, 0.8]` | 顶点基色；色相被色素族合法区间夹住（`engine/morph/pigment.py`） |

## 其它装配/调试开关（不在 tab 面板上，靠 URL / preset 传）

| 输入 | 取值 | 3D 作用 | 落点 | 适用条件 |
|---|---|---|---|---|
| `flower_maturity` | 0–1 | 成熟度轴（开合/瓣长/绿色素）⇒ preset 可钉死 | `engine/flower/full.py::build_full_flower` | 总是 |
| `seed` | 整数 | 缺省连续量的**种子派生**（株高/成熟度等）| `engine/plant/seeded_defaults.py` | 总是 |
| `autotune` | `0/1/random` | 自动调参开关（关=默认不跑）| `engine/plant/autotune.py` | 总是 |
| `hide_internal_when_closed` | `0/1` | 闭花时隐藏雄蕊/雌蕊（郁金香这类）| `engine/flower/full.py` |
| `debug_parts` | `0/1` | 部位配色 debug（不改变几何）| `tools/web_preview_server.py::generate_plant_debug` |

---

## 附：怎么确认一个参数**真的**进了 3D

```bash
python3 tools/param_exec_check.py tulip --all --required
```

判定口径：把参数在**合法区间内**改一个值，重建，比 顶点坐标 / 顶点色 / 厚度 / 粗糙度 / 高光 五个通道，任一 `max|Δ| > 1e-12` 即为**活参数**；无变化且引擎没声明适用条件 ⇒ **死参数（必须修）**；无变化但引擎声明了条件 ⇒ **条件参数（当前组合下不适用）**。

