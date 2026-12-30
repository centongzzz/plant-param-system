# 示例：参数 → 3D 参数化网格

> 与 2D 贴图**共用同一份参数档案**。差异只在：3D 侧多出几何形变，
> 2D 侧多出"投影降级"。二者不是两套数据，是同一套数据的两种读法。

---

## 1. 坐标与归一化

| 项 | 约定 |
|---|---|
| 局部原点 | 器官基部中心（花瓣=瓣基中心；叶片=叶柄端；果实=果柄端）|
| 主轴 | 沿器官长轴，+Y 指向先端 |
| 面朝向 | +Z 指向正面（花瓣腹面 / 叶片上表面 / 果实外侧）|
| 归一化 | 长轴归一到 1.0；横向与厚度相对长轴 |

**两套坐标必须分清**（与 `docs/00-meta-conventions.md` §2.6.1 一致）：

| 坐标 | 定义域 | 说明 |
|---|---|---|
| 几何横坐标 `x_geom` | `[-0.5, +0.5]` | 中心 0，半宽 ±0.5。参数域 `s ∈ [0,1]` |
| 几何纵坐标 `y_geom` | `[0, 1]` | `t = 0` 为基部，`t = 1` 为先端 |
| **贴图 UV** `u_uv` | `[0, 1]` | `u_uv = s = x_geom + 0.5` |
| **贴图 UV** `v_uv` | `[0, 1]` | `v_uv = t = y_geom` |

```
u_uv = s = x_geom + 0.5     // 几何 [-0.5,+0.5] → 贴图 U [0,1]
v_uv = t = y_geom           // 长轴，两边一致，V=0 为基部
```

网格划分：`nu × nv` 顶点网格（默认 `nu=16`、`nv=32`），`nv` 沿长轴，`nu` 沿横向：

```
s = i / (nu - 1)          i ∈ [0, nu)
t = j / (nv - 1)          j ∈ [0, nv)
x = (s - 0.5) * width_at(t)
y = t
z = 形变位移场(s, t)
UV(i,j) = (s, t)
```

## 2. 形变管线（顶点位移顺序）

```
基础轮廓平面 (u,v)
  → A 轮廓样条 → 横向半宽 w(v)
  → B 边缘扰动 → 边界处 w(v) 局部偏移
  → G 纵向弯曲 → z += longitudinal_curve * f(v)
  → G 横向卷曲 → z += transverse_curl * g(u,v)
  → G 褶皱     → z += wrinkle_amount * noise(u,v, wrinkle_frequency)
  → G 厚度     → 沿法线挤出 thickness（双面）
  → D 微观     → 顶点级微扰（trichome 才有实际几何位移，其余走法线贴图）
```

**顺序不可交换**：轮廓必须先定，否则弯曲与褶皱的作用域会错。

## 3. 参数 → 网格属性映射

| 参数 | 网格侧作用 | 2D 侧对应 |
|---|---|---|
| `geometry.outline_shape` | 决定 w(v) 基准包络 | 同（生成 Mask）|
| `geometry.length_width_ratio` | 横向缩放 | 同 |
| `geometry.apex` / `base` | 端点处 w(v) 收口 | 同 |
| `geometry.symmetry` / `asymmetry_amount` | 左右顶点不对称偏移 | 同 |
| `geometry.outline_noise` | 边界顶点扰动 | 同 |
| `margin.margin_type` / `depth` / `frequency` | 边界顶点行扰动 | 同 |
| `margin.margin_curl_angle_deg` | **边缘顶点沿法线卷转** | 降级为边缘阴影带 |
| `deformation.longitudinal_curve` | **z 位移场** | 降级为轮廓弧偏移 |
| `deformation.transverse_curl` | **z 位移场（横向）** | 降级为边缘明暗带 |
| `deformation.wrinkle_amount` / `wrinkle_frequency` | **z 位移场（噪声）** | 降级为轮廓起伏 + 折痕明暗 |
| `deformation.thickness` | **法线挤出，双面网格** | 不可见 |
| `deformation.cup_shape` | **整体姿态预设**（flat/cup/revolute/galeate），可覆盖纵向弯曲 | 几乎不可见 |
| `deformation.edge_wave_2d` | 仅 2D 侧用（3D 由真实几何表达）| 边缘起伏 |

## 4. 材质侧

3D 网格与 2D 贴图共用 `surface` (D) 与 `material` (H) 两块参数：

- `surface.epidermal_cell` → 3D 侧可生成真实微几何（锥形细胞点阵），但 2048 贴图尺度下建议仍走法线贴图
- `material.*` → 直接驱动 PBR 材质（Roughness / Clearcoat / SSS / Sheen）

## 5. 厚度与双面

`deformation.thickness` 相对瓣长 `0.005`–`0.05`：
- 肉质厚瓣取上限；膜质薄瓣取下限
- 双面网格：正面（+Z）与背面（-Z）顶点沿法线镜像
- 背面材质：背面通常更浅、更哑；可用 `material.color_attenuation` + `sss_tint` 近似

## 6. 装配（单瓣 → 整朵 → 花序 → 植株）

见 `docs/60-whole-plant.md` 的装配接口参数。实际字段在 schema 的 `assembly` 模块
（`$defs/lamina_assembly`），属于整花/花序层级，**不属于单器官档案**：

| 参数 | 含义 |
|---|---|
| `count` / `count_distribution` | 单元数量及其分布（固定/均匀/正态/二项/泊松/加权）|
| `radial_start_deg` | 起始方位角 |
| `radial_step_deg` | 相邻单元方位角步进（轮生用）|
| `radial_jitter_deg` | 方位角随机抖动幅度 |
| `tilt_deg` | 外张角（离瓣 vs 合瓣裂片）|
| `tilt_jitter_deg` | 外张角抖动 |
| `scale` / `scale_jitter` | 相对缩放及其抖动 |
| `phase` | 整体相位偏移 |
| `distribution` | 散布分布：`{method, density, min_distance, domain, edge_fade}` |
| `parent` | 父器官引用：`{organ_code, instance_id}` |

`distribution.method` 取值（`schemas/enums/distribution_method.json`）：
`none` / `uniform_grid` / `jittered_grid` / `poisson_disk` / `fibonacci` /
`phyllotaxis` / `clustered` / `hierarchy`。

`distribution.domain` 取值：`receptacle_surface` / `sphere` / `cylinder` /
`hemisphere` / `volume` / `plane`。
