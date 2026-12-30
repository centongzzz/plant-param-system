# 示例：参数 → 2D 贴图生成

> 渲染器本体不在本仓库范围内。本文件定义的是**参数到图层**的映射契约：
> 哪个参数驱动哪张贴图的哪一层。生成器函数名为示意。

---

## 1. 产出物规格（硬约束）

沿用既有贴图 SOP（`petal-texture-production-standard.md` v1.2）：

| 项 | 值 |
|---|---|
| 画幅 | 1:1，2048×2048（单片）；N×N 网格按等比放大，格子不变形 |
| 背景 | 纯黑 `#000000` |
| 视角 | 正俯视，正面朝上平铺 |
| 朝向 | 瓣尖朝上 / 瓣基朝下，垂直对齐（按器官类型变体见 `docs/00-meta-conventions.md`）|
| 主体 | 单片剥离器官本体，无附属结构 |
| 光线 | 均匀柔和漫射光，无单侧硬光、无投影、无景深 |

## 2. 图层栈（从下到上）

```
[L0] 轮廓 Mask      ← geometry(A) + margin(B)
[L1] 基底色        ← color(E).base_color + gradient
[L2] 色彩变化      ← color(E).color_variation_noise + base_blotch + edge_band
[L3] 脉纹          ← venation(C)
[L4] 斑纹图案      ← pattern(F)
[L5] 微观凹凸      ← surface(D) → Normal
[L6] 粗糙度        ← surface(D) + material(H) → Roughness
[L7] 材质响应      ← material(H) → Clearcoat / SSS / Sheen
```

**遮罩规则**：`[L0]` 是裁剪域，`[L1]–[L7]` 全部裁剪在 `[L0]` 内。

## 3. 参数 → 图层映射表

### 3.1 [L0] 轮廓 Mask

| 参数 | 作用 | 算法 |
|---|---|---|
| `geometry.outline_shape` | 基准宽度包络曲线 | 查枚举 → 基准贝塞尔控制点组 |
| `geometry.widest_point` | 包络峰值位置 | 峰值位置重参数化 |
| `geometry.length_width_ratio` | 长宽比 | 长轴固定为竖直，按比例缩放 |
| `geometry.apex` | 先端收口 | 先端控制点组替换 |
| `geometry.base` | 基部收口 | 基部控制点组替换 |
| `geometry.symmetry` / `asymmetry_amount` | 左右边界 | 镜像 vs 独立左右样条 + 不对称偏移 |
| `geometry.outline_noise` | 自然不规则 | 沿边界叠加噪声位移（amplitude/frequency/seed）|
| `margin.margin_type` | 齿/波/缺刻 | 边界位移函数（三角波/正弦/流苏簇）|
| `margin.margin_depth` | 齿深 | 相对瓣宽的振幅比例 |
| `margin.margin_frequency` | 齿数 | 位移函数频率 |
| `margin.margin_irregularity` | 齿不规则 | 每个齿振幅乘随机扰动 |
| `deformation.edge_wave_2d` | 三维起伏的 2D 降级 | 轮廓上下波动 + 边缘明暗带 |

输出：`mask`（二值/带羽化 alpha）。

### 3.2 [L1]–[L2] 色彩

| 参数 | 作用 |
|---|---|
| `color.pigment_class` | **约束**色相合法范围（类胡萝卜素不产生蓝等）|
| `color.base_color` | 基底 HSL |
| `color.gradient_axis` / `gradient_strength` | 渐变方向场与幅度 |
| `color.color_apex` / `color_base` | 渐变两端色 |
| `color.base_blotch` | 基部色晕（color/size/shape/feather）|
| `color.edge_band` | 边缘色带（color/width/feather）|
| `color.color_variation_noise` | 自然斑驳（amplitude/frequency/seed）|
| `color.translucent_tint` | 供 [L7] SSS 用，同时影响 [L1] 亮部色偏 |

### 3.3 [L3] 脉纹

| 参数 | 作用 |
|---|---|
| `venation.venation` | 选择脉线生成器（平行/羽状/掌状/放射/纵向/隐脉）|
| `venation.midrib_count` | 主脉数量与起始角 |
| `venation.secondary_vein_angle_deg` | 侧脉与中脉夹角 |
| `venation.secondary_vein_density` | 侧脉密度 |
| `venation.vein_color_mode` | 脉色 = 主色按明度偏移（darker/lighter/same）|
| `venation.vein_width` | 线宽（主脉/侧脉两级）|
| `venation.vein_opacity` | 透明度（隐脉 = 0）|
| `venation.vein_bump_strength` | 凹凸层凸起强度 |
| `venation.vein_branching` | 是否分叉 |

同时输出到 `[L3]` 颜色层（按 `vein_color_mode`）与 `[L5]` 凹凸层（按 `vein_bump_strength`）。

### 3.4 [L4] 斑纹

| 参数 | 作用 |
|---|---|
| `pattern.pattern_type` | 选择图案生成器（spots/stripes/radial_lines/blotch/bullseye/band/speckle/cluster）|
| `pattern.pattern_position` | 沿长轴的分布权重区间 |
| `pattern.spot_count` / `spot_size` / `spot_shape` / `spot_color` | 斑点族参数 |
| `pattern.stripe_direction` / `stripe_width` / `stripe_spacing` | 条纹族参数 |
| `pattern.pattern_feather` | 图案边缘羽化 |
| `pattern.pattern_seed` | 随机种子（保证复现）|

### 3.5 [L5]–[L7] 微观与材质

| 参数 | 作用 |
|---|---|
| `surface.epidermal_cell` | 微观法线生成器（conical=圆锥点阵 / flat_striated=平行条纹 / smooth=低幅噪声 / trichome=发丝法线）|
| `surface.surface_quality` | 映射到 Roughness/Clearcoat/SSS/Sheen 的组合，并选微观纹理 |
| `surface.micro_noise_frequency` / `micro_noise_amplitude` | 细胞尺度噪声 |
| `surface.striation_direction` | 条纹方向 |
| `surface.trichome_density` / `trichome_length` | 绒毛 |
| `surface.sheen_distribution` | 光泽在瓣面上的位置权重 |
| `material.roughness` | Roughness 基值 |
| `material.gloss_strength` / `gloss_size` | 高光强度与范围 |
| `material.clearcoat` | 蜡质层清漆 |
| `material.sss_strength` / `sss_tint` | 次表面散射 |
| `material.velvet_sheen` | 绒面定向柔光 |
| `material.color_attenuation` | 边缘/厚度处颜色加深 |
| `material.surface_noise_on_roughness` | Roughness 微观变化 |

## 4. 降级规则（无 3D 网格时）

3D 专属参数在纯 2D 管线里的降级路径：

| 3D 参数 | 2D 降级 |
|---|---|
| `deformation.cup_shape` | 几乎不可见，仅轻微投影缩窄 |
| `deformation.longitudinal_curve` | 边缘弧线偏移 + 阴影梯度 |
| `deformation.transverse_curl` | 边缘明暗带（暗侧）|
| `deformation.wrinkle_amount` | 轮廓起伏 + 局部明暗折痕 |
| `margin.margin_curl_angle_deg` | 边缘阴影带（内卷=内暗 / 反卷=外亮）|

## 5. 复现契约

同一份参数档案 + 同一 `seed` → 必须产出**逐像素相同**的贴图。

因此：
- 所有随机性必须来自显式 `seed` 字段（模块级 seed 由全局 seed 派生，派生规则见 `docs/00-meta-conventions.md`）
- 不得引入依赖系统时间、文件遍历顺序、浮点非确定求和顺序的随机源
- 生成器版本号记入 `generation_recipe.code_version`
