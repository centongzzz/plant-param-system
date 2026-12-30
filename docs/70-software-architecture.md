# 程序化生成引擎 · 软件架构设计 v1.0

> **定位**：把 `docs/00`–`docs/60` 定义的数据契约，落成**代码架构**。
> **原则**：数据驱动、纯代码、无 AI agent 参与、确定性可复现。
> **状态**：设计文档（实现前）。本文件是实现的唯一权威，代码与之冲突时以本文件为准。

---

## 0. 本文件解决什么问题

已有资产：

| 层 | 内容 | 状态 |
|---|---|---|
| 数据语义 | 426 个 parameter_def · 134 词表 | ✅ 完成 |
| 数据契约 | 35 个 JSON Schema · 34 个模板 | ✅ 完成 |
| 存储 | 24 表 · 422 参数 | ✅ 完成 |
| 映射契约 | L0–L7 图层栈 · 7 步形变管线 · 四级装配链 | ✅ 完成 |
| **代码架构** | **本文件** | 📝 设计中 |

**本文件不重复定义数据语义**——那些在 `docs/00`–`docs/60`。本文件只回答：
代码怎么分层、模块边界在哪、数据怎么流、加第 35 个器官时改哪里。

---

## 1. 事实基线（实测，非假设）

设计依据来自对现有资产的机器统计，不是拍脑袋。

### 1.1 器官的模块签名分布

32 个器官只有 **10 种模块组合**，且最大一组 6 个器官**完全相同**：

| 签名 | 器官数 | 器官 | 模块组合 |
|---|---|---|---|
| LAMINA | **6** | petal sepal bract ligule floret tepal | geometry margin venation surface color pattern deformation material attachment assembly |
| UNDERGROUND | **6** | bulb corm rhizome tendril thorn tuber | geometry surface color deformation material attachment assembly |
| REPRO_SIMPLE | 5 | anther carpel corolla_tube ovary stigma | geometry color surface deformation material |
| REPRO_STALK | 5 | bud filament pedicel receptacle stamen | geometry color surface deformation material attachment |
| AXIS | 3 | inflorescence root stem | geometry surface color material attachment assembly |
| FRUITSEED | 2 | fruit seed | geometry surface color pattern material attachment assembly |
| SINGLE | 1 | flower | geometry color surface material attachment assembly |
| LEAF | 1 | leaf | geometry margin venation surface color pattern material attachment assembly |
| STYLE | 1 | style | geometry color surface deformation |
| PLANT | 1 | whole_plant | geometry color material attachment assembly phenology |

**设计结论 D-1**：生成器**按签名分组**，不按器官分组。
→ 6 个瓣片类共用 1 套生成器；6 个地下器官共用 1 套。**32 个器官 → 10 个生成器类**。

### 1.2 模块使用频次

```
meta/species/geometry/color/absolute/evidence  31 个器官（公共外壳）
surface    30    material   30    attachment 25
deformation 23   assembly   20
pattern      9   margin      7    venation    7
phenology    1
```

**设计结论 D-2**：`geometry` 是唯一所有器官都有的**形态**模块，其它模块可视为「对 geometry 的修饰层」。→ 架构以 geometry 为主干。

### 1.3 参数规模

| 项 | 数量 |
|---|---|
| parameter_def 总数 | 426 |
| 器官×参数关联 | 2968 |
| 单个器官档案字段（实测模板） | 140–209 |
| 空值字段占比 | **约 75%** |

**设计结论 D-3**：75% 字段为空意味着**生成器必须能处理缺值**，不能假设参数齐全。缺值语义遵循 `docs/00` §4.1 三态（null=未测量 / 0=实测零 / 省略=不适用）。

### 1.4 program_hint 覆盖

```
426 个参数中 299 个有 program_hint（70%）
```

**设计结论 D-4**：70% 的参数已有程序化实现说明，但有 127 个缺失。→ 实现阶段需要**补全这些 hint**，且缺 hint 的参数必须显式标记 `UNIMPLEMENTED` 而非静默跳过。

---

## 2. 分层架构

### 2.1 五层结构

```
┌──────────────────────────────────────────────────────────┐
│  L5  调度层  CLI / 批处理 / 配方执行                        │
│      render.py  batch.py  recipe.py                       │
└───────────────────────┬──────────────────────────────────┘
                        │ 调用
┌───────────────────────▼──────────────────────────────────┐
│  L4  产物层  Texture / Mesh / Material / Assembly          │
│      输入：ResolvedProfile   输出：PNG / Mesh / GLB        │
└───────────────────────┬──────────────────────────────────┘
                        │ 读取
┌───────────────────────▼──────────────────────────────────┐
│  L3  语义层  ResolvedProfile（唯一内存数据结构）            │
│      模板合并 + 缺值回退 + 派生量计算                       │
└───────────────────────┬──────────────────────────────────┘
                        │ 来自
┌───────────────────────▼──────────────────────────────────┐
│  L2  契约层  Schema 校验 / 词表解析 / 枚举约束              │
│      schemas/  enums/                                     │
└───────────────────────┬──────────────────────────────────┘
                        │ 读取
┌───────────────────────▼──────────────────────────────────┐
│  L1  数据层  档案加载（JSON / SQLite）                     │
│      loader.py                                            │
└──────────────────────────────────────────────────────────┘
```

**依赖方向严格单向：L5 → L4 → L3 → L2 → L1，禁止反向依赖。**

理由：反向依赖会让"改一个器官"传导到"改调度层"，破坏扩展性。

### 2.2 为什么 L3 是核心

`ResolvedProfile` 是**整个引擎唯一的数据结构**。所有生成器只接收它，不直接碰 JSON、不碰数据库。

```python
ResolvedProfile = {
  "meta":     {...},          # 器官码、版本、全局种子
  "species":  {...},          # 物种标识
  "geometry": {...},          # 已合并模板默认值 + 实例覆盖 + 派生量
  "margin":   {...},
  ...
  "_resolved": {              # 元信息：哪些字段来自哪一层
     "geometry.outline_shape": {"source": "instance", "confidence": "A"},
     "geometry.apex":          {"source": "template", "confidence": "C"},
     "surface.trichome_density":{"source": "default",  "confidence": "D"},
  }
}
```

`_resolved` 是关键设计：**每次生成都能回答"这个值从哪来"**，这是可追溯性的落地。

---

## 3. 模块设计

### 3.1 目录结构

```
engine/
├── loader.py            L1 档案加载 + 模板合并
├── validate.py          L2 Schema 校验（复用 schemas/validate.py 逻辑）
├── resolve.py           L3 缺值回退 + 派生量 + _resolved 元信息
├── rng.py               确定性随机源（种子派生）
│
├── geom/                A 几何（按签名分组的生成器）
│   ├── base.py          生成器基类 + 公共工具（样条、包络、噪声）
│   ├── lamina.py        瓣片类 6 器官
│   ├── underground.py   地下器官 6 器官
│   ├── repro_simple.py  雄蕊雌蕊 5 器官
│   ├── repro_stalk.py   花丝花梗花托 5 器官
│   ├── axis.py          茎根花序 3 器官
│   ├── fruit.py         果实
│   ├── seed.py          种子
│   ├── leaf.py          叶片
│   ├── style.py         花柱
│   ├── flower.py        整朵
│   └── plant.py         整株
│
├── tex/                 2D 贴图（纯 numpy，不依赖 Blender）
│   ├── layers.py        L0–L7 图层栈骨架
│   ├── mask.py          L0 轮廓 Mask
│   ├── color.py         L1–L2 色彩
│   ├── vein.py          L3 脉纹
│   ├── pattern.py       L4 斑纹
│   ├── micro.py         L5–L6 微观与粗糙度
│   └── compose.py       图层合成 + 输出
│
├── mesh/                3D 网格（纯 numpy 生成顶点，Blender 只负责落地）
│   ├── surface.py       参数域 → 顶点坐标（7 步形变管线）
│   ├── uv.py            UV 展开
│   └── topology.py      面片拓扑
│
├── blender_backend/     仅此目录依赖 Blender
│   ├── bridge.py        Mesh → bpy 对象
│   ├── material.py      PBR 材质绑定
│   ├── render.py        Cycles 渲染
│   └── export.py        GLB 导出
│
├── assemble/            装配（四级链）
│   ├── chain.py         四级装配调度
│   ├── transform.py     矩阵计算
│   └── rules.py         A-01~A-07 一致性规则
│
└── qa/                  数字验收
    ├── geom_qa.py       tris/bbox/非流形/法线
    ├── tex_qa.py        像素探针/覆盖率
    └── report.py        汇总输出
```

**设计结论 D-5**：**只有 `blender_backend/` 依赖 Blender**。
→ 贴图生成、网格顶点计算、QA 全部可在纯 Python 下运行和测试。
→ Blender 可替换（换成其他渲染器只改这一个目录）。

### 3.2 生成器接口契约

所有生成器实现同一接口：

```python
class OrganGenerator(ABC):
    @property
    def module_signature(self) -> tuple[str, ...]:
        """该生成器支持的模块组合，用于选择器路由"""

    @property
    def organ_codes(self) -> tuple[str, ...]:
        """该生成器负责的器官 code"""

    def build_mesh(self, profile: ResolvedProfile) -> MeshData:
        """返回纯 numpy 的顶点/面/UV，不依赖 Blender"""

    def build_texture(self, profile: ResolvedProfile) -> TextureSet:
        """返回纯 numpy 的图层字典"""

    def build_material(self, profile: ResolvedProfile) -> MaterialSpec:
        """返回 PBR 参数（不依赖 Blender）"""
```

三个 `build_*` 方法**互相独立**：可以只出贴图不出网格，反之亦然。这对应 `docs/00` §1.3 的「三种产物形态」。

**设计结论 D-6**：生成器返回**纯 numpy 数据**，Blender 转换在 `blender_backend/` 做。
→ 这一条直接解决了"Blender 让流程不纯代码驱动"的顾虑：核心逻辑与 Blender 解耦。

---

## 4. 数据流

### 4.1 完整链路

```
① 档案（JSON 或 SQLite）
      ↓ loader.py
② raw dict
      ↓ validate.py（Schema 校验，失败即报错）
③ 校验通过的 dict
      ↓ resolve.py（模板合并 + 缺值回退 + 派生量）
④ ResolvedProfile（唯一内存结构）
      ↓
   ┌──┴──────────────┬──────────────┐
   ▼                 ▼              ▼
⑤ tex/compose   ⑥ mesh/surface   ⑦ material
   ↓                 ↓              ↓
  PNG 图层          MeshData       MaterialSpec
   │                 │              │
   │                 └──────┬───────┘
   │                        ▼
   │              ⑧ blender_backend
   │                 ↓ blend → render → GLB
   ▼                        ▼
⑨ qa/report ←──────────── 产物
```

### 4.2 确定性保证

| 层 | 随机性来源 | 控制方式 |
|---|---|---|
| 模板合并 | 无 | 纯确定性 |
| 派生量 | 无 | 纯计算 |
| 噪声/图案 | `seed` | `rng.py` 按字段路径派生 |
| 装配散布 | `seed` | 同上 |
| Blender 渲染 | Cycles 采样 | 固定 `samples` + `seed` |

**种子派生规则**（对应 `docs/00` §6.1）：

```python
def derive(global_seed: int, path: str) -> int:
    """同一 global_seed + 同一字段路径 → 稳定子种子"""
    return int(hashlib.blake2b(
        f"{global_seed}:{path}".encode(), digest_size=8).hexdigest(), 16)
```

**设计结论 D-7**：**禁止使用 `random` 模块的全局状态**，一切随机从 `derive()` 取。
→ 改一个参数的 seed 不会影响其他参数（对应 `docs/00` §6.5 随机性作用域）。

---

## 5. 扩展点

### 5.1 加一个新器官

假定加第 33 个器官（比如 `nectary` 蜜腺）：

1. 在 `docs/01` §2.2 注册 code
2. 在 `schemas/` 加 schema + 枚举
3. 在 `db/seed_enums.sql` 补种子
4. **检查模块签名**：
   - 若与现有 10 种签名之一相同 → **零代码改动**，生成器自动路由
   - 若是新签名 → 在 `engine/geom/` 加一个生成器类，实现 3 个 `build_*`

**设计结论 D-8**：新增器官的默认成本是**0 行引擎代码**，只有当模块签名是新的才需要写生成器。

### 5.2 加一个新参数

1. 在对应器官文档 §3 写清「四问」（怎么测/取值域/怎么算/怎么用）
2. 加进 schema
3. 跑 `db/gen_seed_parameter_defs.py`
4. **在生成器里实现它**，或显式标 `UNIMPLEMENTED`

**失败保护**：未实现的参数在 QA 报告里列出来，不允许静默忽略。

### 5.3 加一个新渲染后端

只改 `blender_backend/`，或新增 `xxx_backend/`。核心层不动。

---

## 6. 测试与验收

### 6.1 三层测试

| 层 | 内容 | 判据 |
|---|---|---|
| **单元** | 每个生成器的 `build_*` 在模板态（全 null）不崩溃 | 返回合法结构，不抛异常 |
| **契约** | 生成结果符合 schema 约束 | 数值在域内、枚举合法 |
| **回归** | 同一配方跑两次 → 产物哈希相同 | 逐字节一致 |

### 6.2 数字验收（禁止"看着没问题"）

每个产物必须报告：

| 类别 | 指标 |
|---|---|
| 贴图 | 分辨率、图层数、Mask 面积占比、非黑像素占比、RGB 均值 |
| 网格 | 顶点数、面数、bbox 尺寸、非流形边数、法线朝外比例 |
| 材质 | 材质数、贴图槽映射、PBR 参数范围 |
| 渲染 | 采样数、耗时、亮度直方图 |
| 导出 | GLB 字节数、节点数、KHR 扩展、无外部 URI |

### 6.3 验证基线

复用既有 `species-parameter-cards.json` 的 9 张旧卡作为**回归基线**（已证明 9/9 能通过 v1.0 schema）。

---

## 7. 实现顺序

框架设计确认后：

| 阶段 | 内容 | 验收 |
|---|---|---|
| **P0** | `loader` + `resolve` + `rng` + `qa` 骨架 | 能加载 34 个模板并输出 ResolvedProfile |
| **P1** | `geom/lamina.py` + `tex/*` | 一片花瓣的完整贴图（5 图层） |
| **P2** | `mesh/surface.py` + `blender_backend/` | 同一档案出 3D 网格 + 渲染图 + GLB |
| **P3** | 其余 9 个生成器 | 32 个器官全通 |
| **P4** | `assemble/` | 四级装配链跑通 |
| **P5** | 批处理 + 配方复现 | 同一配方两次产物哈希相同 |

P1+P2 是**垂直切片**，用于验证框架第 4 条假设（参数→算法映射）。

---

## 8. 待确认的设计决策

以下需要在实现前拍板：

| # | 决策点 | 选项 | 建议 |
|---|---|---|---|
| Q1 | 贴图输出用 PNG 还是 EXR | PNG / EXR / 两者 | PNG（游戏用）+ EXR（法线精度） |
| Q2 | 色空间处理 | sRGB / linear | 内部 linear，输出转 sRGB |
| Q3 | 网格坐标单位 | 归一化 / mm | 内部归一化，导出时按 `absolute.ref_length_mm` 缩放 |
| Q4 | 是否需要 GPU 加速贴图 | numpy / numpy+CUDA | 先 numpy（实测 0.23s/片，够用） |
| Q5 | Blender 版本锁定 | 5.2.4 | 锁定，写入 README |

---

## 9. 与既有文档的对应

| 本文件章节 | 依赖的既有文档 |
|---|---|
| §2 分层 | `docs/00` §1.3 三种产物形态 |
| §3.2 生成器接口 | `docs/01` §2.2 器官 code、§4 瓣片类统一 |
| §4.1 数据流 | `examples/usage-2d-render.md`、`examples/usage-3d-mesh.md` |
| §4.2 确定性 | `docs/00` §6 种子体系 |
| §5 扩展点 | `docs/00` §15 变更流程 |
| §7 P4 | `docs/01` §5 四级装配链 |

---

## 10. 纸面推演结果（2026-11-01，设计阶段验证）

在不写实现代码的前提下，用现有 schema 与 parameter_def 验证 §1 的 4 条假设。

### 10.1 假设 4（参数→算法映射）—— **部分不成立**

| 模块 | 参数数 | 有 program_hint | 缺 | 结论 |
|---|---|---|---|---|
| A 几何 | 267 | 210 | 57 | 可接受（78%） |
| B 边缘 | 6 | 5 | 1 | 可接受 |
| C 脉纹 | 14 | 9 | 5 | 需补 |
| D 微观 | 36 | 32 | 4 | 可接受 |
| **E 色彩** | **26** | **3** | **23** | **严重缺口（88% 无 hint）** |
| F 斑纹 | 12 | 5 | 7 | 需补 |
| G 形变 | 9 | 4 | 5 | 需补 |
| **H 材质** | **12** | **3** | **9** | **严重缺口（75% 无 hint）** |

**修正结论 D-4'**：E 与 H 两个模块的程序化实现说明严重不足。
这两块恰好决定「第一眼辨识度」与「近看真实度」（`docs/00` §1 分层原则），不能靠实现时现编。

**行动项**：实现 P1 之前，必须先补 E（26）与 H（12）模块的 program_hint，共 35 个。
否则生成器会在这两处退化为"猜参数"，违背数据驱动原则。

### 10.2 假设 1（10 个生成器覆盖 32 器官）—— **成立，但有细化**

各签名的 `geometry` 字段数差异很大：

| 签名 | geometry 字段数 | 说明 |
|---|---|---|
| 6 模块（地下器官） | 90 | 字段最多，含轴/球体双形态 |
| 7 模块（果实种子） | 77 | 含附属物一族 |
| 6 模块（轴类） | 47 | |
| 5 模块（雄蕊雌蕊） | 45 | |
| 6 模块（花丝类） | 44 | |

**修正结论 D-1'**：同签名≠同几何。
6 个地下器官共用签名，但 `tendril`（螺旋）与 `bulb`（球体）形态差异极大，
**不能简单合并为一个生成器**。

**修正方案**：生成器按「几何原语」而不是「模块签名」分组：

| 几何原语 | 覆盖器官 | 数量 |
|---|---|---|
| 薄片类（sheet） | petal sepal bract ligule floret tepal leaf lamina bud | 9 |
| 轴扫掠类（sweep） | stem branch root petiole pedicel filament tendril rhizome | 8 |
| 回转体类（revolute） | bulb corm tuber ovary anther seed style stigma corolla_tube receptacle | 10 |
| 复合类（composite） | fruit flower inflorescence whole_plant | 4 |
| 特殊类（special） | thorn（锥） floret（小薄片） | 2 |

→ **5 个几何原语生成器 + 参数驱动变形**，比 10 个签名生成器更符合实际。

### 10.3 假设 2（L0–L7 图层栈）—— **成立，需补 20 个字段归属**

对 `leaf.schema.json`（160 字段）做完整分配：

- 已明确归入 L0–L7：54 个
- 属元数据/装配/绝对尺度（不落贴图）：86 个（合理）
- **疑似贴图参数但未分配：20 个**

未分配的 20 个：

```
abaxial_color   autumn_color   base_asymmetry_deg   is_pinnate_venation
lobe_depth      lobe_pattern   margin_curl_angle_deg margin_irregularity
outline_spline  pattern_color  pattern_seed          secondary_vein_count
sheen_distribution  stipule_shape  translucency      translucent_tint
trichome_type   variegation    vein_branch_count     vein_color
```

**修正结论 D-2'**：图层栈结构正确（8 层够用），但**字段→图层的映射表不完整**。

**行动项**：在 `examples/usage-2d-render.md` 补一张完整的「字段→图层」对照表，
覆盖全部器官的全部贴图参数。这张表是 `tex/` 模块的直接实现依据。

### 10.4 推演总结

| 假设 | 结果 | 行动 |
|---|---|---|
| 1. 生成器分组 | 部分不成立 | 改为 **5 个几何原语** |
| 2. 图层栈够用 | 成立 | 补 20+ 字段的图层映射表 |
| 3. 形变管线顺序 | 未验证（需代码） | 留给 P1 |
| 4. 参数→算法映射 | 部分不成立 | **先补 35 个 E/H 模块 hint** |

**结论**：框架的主要结构（五层架构、ResolvedProfile、生成器接口、纯 numpy 核心 + Blender 后端隔离）**站得住**。
但发现两个必须前置修复的数据缺口，这是一个器官的代码验证**无法替代**的——
它们属于数据层完备性问题，纸面推演就能发现，也必须在写生成器前修掉。

### 10.5 修订后的实现顺序

```
P0' · 补齐数据缺口（前置）
   ├─ 补 E 模块 23 个 + H 模块 9 个 program_hint
   └─ 补「字段→图层」完整映射表

P0  · 框架骨架（loader/resolve/rng/qa）
P1  · 几何原语 sheet + tex 图层
P2  · mesh + blender_backend
P3  · 其余 4 个原语
P4  · assemble
P5  · 批处理与复现
```
