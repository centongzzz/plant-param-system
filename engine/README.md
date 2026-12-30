# engine/ · 程序化生成引擎

> 实现自 `docs/70-software-architecture.md`。
> **数据驱动 · 纯代码 · 无 AI 参与 · 确定性可复现。**

## 唯一入口

```bash
# 命令行
python3 -m engine.generate petal                    # 模板 → out/petal/
python3 -m engine.generate petal --size 2048
python3 -m engine.generate petal --archive data/xxx.json
python3 -m engine.generate --list                   # 列出支持的器官
```

```python
# 代码
from engine.generate import generate
result = generate("petal", size=1024, outdir="/tmp/out")
print(result.summary())
```

## 调用链（谁负责什么）

```
python3 -m engine.generate petal
  └─ engine/generate.py::generate()          ← 统一入口：加载→解析→选生成器→生成
       ├─ loader.py::load_template()          读 JSON 模板/档案
       ├─ resolve.py::resolve()               三层合并（实例>模板>schema default）
       ├─ geom/registry.py::get_generator()   按 organ_code 路由到生成器
       └─ geom/lamina.py::LaminaGenerator      ← **花瓣生成器本体**
            ├─ build_texture()
            │    ├─ tex/mask.py       L0 轮廓（形状）
            │    ├─ tex/color.py      L1-L2 色彩
            │    ├─ tex/vein.py       L3 脉纹
            │    ├─ tex/pattern.py    L4 斑纹
            │    └─ tex/micro.py      L5-L6 法线/粗糙度
            ├─ build_material()                  L7 材质参数
            ├─ build_mesh()                      3D 网格（未实现）
            └─ generate()                        七阶段编排 + sidecar
  └─ io/writer.py::write_texture_set()       输出 RGBA PNG + sidecar JSON
```

**花瓣生成的实现集中在 `geom/lamina.py`（214 行）**，它调用的 `tex/*` 是图层算法。

## 当前状态

| 阶段 | 内容 | 状态 |
|---|---|---|
| P0' | 补 program_hint（426/426）+ 字段→图层映射表 | ✅ 完成 |
| P0 | loader / resolve / rng 骨架 | ✅ 完成 |
| P1 | 几何原语 sheet + 完整贴图图层 L0–L7 | ✅ 完成 |
| P2 | mesh + blender_backend | ⏳ 待做 |
| P3 | 其余 4 个几何原语 | ⏳ 待做 |
| P4 | assemble 四级装配 | ⏳ 待做 |
| P5 | 批处理与配方复现 | ⏳ 待做 |

## 快速开始

```python
from engine.loader import load_template
from engine.resolve import resolve
from engine.tex.compose import render_texture, save_png, texture_stats

# 模板态出图（全 null 值，用 schema 默认）
t = load_template("petal")
rp = resolve(t, "petal", source_kind="template")

imgs = render_texture(rp, size=2048)
save_png(imgs, "out/", "my_petal")
print(texture_stats(imgs))
```

## 模块

| 模块 | 职责 |
|---|---|
| `loader.py` | L1 数据层：加载模板/档案 JSON |
| `resolve.py` | L3 语义层：三层回退合并 → `ResolvedProfile` |
| `rng.py` | 确定性随机：`derive_seed(global_seed, field_path)` |
| `geom/base.py` | 几何基类、宽度包络、样条工具 |
| `tex/mask.py` | L0 轮廓 Mask（SDF 构造） |
| `tex/color.py` | L1–L2 色彩（HSL + 色素族约束 + 渐变 + 色晕/色带） |
| `tex/vein.py` | L3 脉纹（6 种脉序算法） |
| `tex/pattern.py` | L4 斑纹（8 种图案算法） |
| `tex/micro.py` | L5 法线 + L6 粗糙度 |
| `tex/compose.py` | 图层合成 + PNG 输出 + 数字指标 |

## 已验证的性质

| 性质 | 验证方式 | 结果 |
|---|---|---|
| 确定性 | 同一档案跑两次，albedo 哈希比对 | ✅ 一致 |
| 随机性作用域 | 改 `global_seed`，结果应变化 | ✅ 变化 |
| 全器官健壮性 | 34 个模板逐一 `render_texture` | ✅ 34/34 |
| 图层链路 | mask→color→vein→pattern→normal→roughness | ✅ 全通 |
| 与 schema 一致 | 模板直接解析，不改字段名 | ✅ |

## 实现备注

- **纯 numpy，不依赖 Blender**：贴图层可在任何有 numpy 的环境跑
- **SDF 轮廓**：`sd = |dx| − w_eff`，像素级抗锯齿，无折角
- **三态缺测**：`null` 走回退链，`0` 为实测零，省略为不适用
- **`_resolved` 元信息**：每个值可追溯来源（instance/template/default/absent）

## 真实感升级（2026-11-01 第二轮）

首版出图是"纯色平板"，与真实花瓣差距大。已修复的五个问题：

### 1. 轮廓形状（最关键）
- **问题**：宽度包络用幂函数，端点收成尖刺/菱形，不像花瓣
- **修复**：改用**超椭圆** `w = [1−|2g−1|^n]^(1/n)`，n∈[2, 5.5]
  - n=2 → 椭圆（圆润，花瓣常用）
  - n=5 → 近矩形（饱满，莲瓣类）
  - 端点导数有限，**不产生阶跃/尖刺**
- 二阶差分从 0.3 降到 **1.08 一阶突变**（端点平滑）

### 2. apex/base 与几何解耦
- **问题**：`apex_k` 在端点乘 0，把已归零的包络又压成十字尖刺
- **修复**：轮廓闭合完全交给超椭圆包络，apex/base **只影响 2D 降级表现**（阴影带），不改几何

### 3. 多尺度斑驳
- 新增 `tex/realism.py::multi_scale_mottle`
- 三尺度叠加：大（3 周期，区域色差）+ 中（11 周期，斑块）+ 微（47 周期，颗粒）
- 同时调制 HSL 的 l（±0.10）、s（±0.05）、h（±12°）

### 4. 色素梯度
- 新增 `pigment_gradient`：花青素基部浓（l −0.14, s +0.18），沿长轴衰减
- 这解释了真实花瓣"基部深、先端浅"的观感

### 5. 脉纹重写
- **问题**：只有一条孤立的粗中线
- **修复**：放射扇算法
  - 脉数量 `n_ray = max(8, midrib_count × (6 + 22×density))`
  - 每脉独立抖动角度（±0.35/n）、弯曲（±0.06）、强度（0.55–1.0）
  - 基部强、先端消散（`(1−V)^0.85`）
  - 边缘淡出（−55%）
- 脉覆盖率从 **3.5% → 55%**

### 6. 边缘加深
- 新增 `edge_darkening`：厚处吸收 + 菲涅耳近似
- 用多尺度模糊估计到边缘距离，边缘处 `×0.70`

### 验收数据（桃花参数，1024×1024）

| 指标 | 值 |
|---|---|
| mask 覆盖率 | 77.4% |
| 平均色 (RGB) | 0.844 / 0.365 / 0.462 |
| 脉纹覆盖率 | 55.2% |
| 确定性 | ✅ 哈希一致 |
| 全器官回归 | 34/34 |

### 仍待改进（诚实记录）

1. **法线层还是占位**：`build_normal` 生成了微观起伏，但未接入 albedo 的明暗调制
2. **没有 SSS 合成**：`sss_response` 已写但未接入 final albedo
3. **形状多样性受限**：13 种 outline_shape 共用同一超椭圆族，尚未为 ligulate/oblanceolate 等极端形单独建模
4. **数据仍是占位**：演示用的是结构性参数，不是标定数据
