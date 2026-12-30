# 198 · 新物种默认低模：踩雷总结 + 流程/提示词优化（2026-11-12）

> 来源：本轮新物种走低模链路复盘。目标：**下次新物种默认走低模，调研仍取全量真值；
> precheck 阶段按物种形态确定性派生低模变体并配齐配置。**
> 上游权威：`docs/195`（流程总览）· `docs/193`（五杠杆）· `docs/187`（参数层级 L0–L5）。
> 冲突时以 195 / 187 为准。本文只定「低模默认 + 变体派生」这一条线。

---

## 0. 一句话

调研卡取**植物学全量真值**（不因低模缩水）；低模是 **L5 表现层**，
在 precheck 阶段由基线 preset **确定性派生**一个低模变体，杠杆按形态档位配齐，
不再让 agent 事后手工补四键。

```
调研卡（全量真值，T1/T2/T3 出处）
  → 基线 preset（植物学数值，全量）
  → precheck 派生低模变体（仅覆写 L5 杠杆 + 节环 + 线路键）
  → 变体过静态闸 + 规模测量 → 生产 / 验收
```

---

## 1. 本轮踩雷清单（每条带证据 + 正解落点）

| # | 雷点 | 证据 | 正解 | 落点 |
|---|---|---|---|---|
| 1 | **科配方基线就是高模**：13 个配方里只有 `malvaceae_hibiscus` 配齐四杠杆；其余 `twig_sides` 8/6、`node_ring_count=1`、`axial/ribbon` 全空 ⇒ 新物种一出生就是高模形态，低模要事后人工补 | `schemas/_preset_recipes.json` 实测扫描（§3 档位表） | 配方按生活型档位内置 L5 默认；新物种派生即低模 | 配方数据层 + §3 |
| 2 | **precheck 只诊断、不产出**：`plant_precheck.py` 报 warns/rec 建议值，`lowpoly_plan.py` 只打印命令；低模值靠人工另存改，基线与变体两套数值易漂移 | `plant_precheck.py:104-106`（warns）· `lowpoly_plan.py:95-106`（仅 rec） | precheck 阶段派生工具按档位落盘变体并复校 | §4 变体派生规格 |
| 3 | **quad 漏 `flower_workflow="quad"`** ⇒ 花静默回落实体网格（实测单朵 75,938 三角 / 280 朵 21,329,272 三角 / 820 MB），而 `mesh_budget` 同时报通过 | `lowpoly_plan.py:126-130` · experience `plant-quad-flower-workflow-silent-mesh-fallback` | 三键成套在变体层强制配齐；precheck 硬拦「有花贴图/尺寸无 workflow」 | §3 线路成套 · docs/193 §1 |
| 4 | **杠杆值无形态分级**：rec 写死 `twig 5 / spacing 200 / ribbon 8 / ribbon-spacing 150`，不分木本主干、草本、无枝草本；无侧枝物种杠杆空转 | `lowpoly_plan.py:34-47` LEVERS 写死 rec | 按 woodiness / branch_order / culm 分 A/B/C/D 四档（§3），无枝档豁免杠杆 | §3 档位表 |
| 5 | **节环误改全局系数**：去节环时有人改 `stem.coef.node_ring_depth`，连累竹/甘蔗等真实有环物种 | docs/193 §5 · AGENTS §14.2 | 用物种级 `stem.node_ring_count=0`；全局 `coef.*` 不动 | §3 节环纪律 |
| 6 | **mesh/quad 凭 preset 名猜分流** | `plant_chain.py:505-507` 分流只认 `leaf.leaf_mode` | 分流判据写进提示词与 precheck 输出；不看名字猜 | docs/195 §2 |
| 7 | **两套规模口径混用**：mesh 看 `mesh_budget`（模板口径），quad 看 `plant_measure`（装配口径），两者可同时成立 | docs/193 §3.1 | 按线路选对应口径，不交叉判 | docs/193 §3.1 |
| 8 | **调研取数被低模近似带偏**（本轮诉求明确） | 11 张现存调研卡均无表现层键（边界现状正确） | 调研卡只放植物学真值；L5 杠杆/线路键不进卡（固化为闸） | §2 分工边界 |

---

## 2. 分工边界：调研全量，表现层归 preset

| 层 | 进调研卡 `presets/_research/<slug>.json` | 进基线 preset / 配方 / 变体 |
|---|---|---|
| **植物学真值**（O1–O3 / L0–L4） | ✅ 株高、叶长×宽、节间、花长/径、每序朵数、器官数、生活型、叶序、花序、花色、着生模式、密度 | 由 solver / 配方写入 preset |
| **L5 网格杠杆** | ❌ 不进卡（`twig_sides / axial_spacing_mm / ribbon_diameter_mm / ribbon_axial_spacing_mm`） | ✅ 配方档位默认 + 变体覆写 |
| **表面开关** | ❌ `node_ring_count` 属表现层（节环有无是形态事实，取值由志书；但网格呈现归 L5） | ✅ 物种级 preset |
| **线路键** | ❌ `leaf_mode / quad_tex / flower_workflow / flower_quad_tex / flower_quad_size_mm` | ✅ 变体按 mesh/quad 决策成套 |
| **减面比** | ❌ `--decimate` 是 CLI 杠杆 5 | ✅ 生产命令参数，不进 preset |

**纪律**：调研阶段不因为"要低模"而缩小叶长/株高/花径等任何植物学区间；
低模只改分段、截面、条带、贴图，不改形态尺度。

---

## 3. 低模默认档位表（派生判据 + 取值）

判定只读基线 preset 的 `stem.woodiness / branch_order / culm` 与 `flower_mode`，
不猜物种名。杠杆归属见 `docs/187`：四项均 **L5 / source=preset / can_override=true**。

| 档 | 判据 | 杠杆1 `twig_sides` | 杠杆2 `axial_spacing_mm` | 杠杆4 `ribbon_diameter_mm` | 杠杆4 `ribbon_axial_spacing_mm` | `node_ring_count` |
|---|---|---|---|---|---|---|
| **A 木本有枝** | `woodiness ∈ {woody, semi_woody}` 且 `branch_order ≥ 2` | 5（近景主干 ≥8） | 200 | 8.0 | 150 | 0（**仅当志书无节环**） |
| **B 草本有茎枝** | `woodiness=herbaceous` 且 `branch_order ≥ 1` | 5 | 200 | 8.0 | 150 | 0（真实无环） |
| **C 无枝草本 / 鳞茎 / 莲座** | `woodiness=herbaceous` 且 `branch_order = 0` | 0（关闭） | 0（关闭） | 0（关闭） | 0（关闭） | 0（短缩茎真实无环） |
| **D 禾本科秆** | `culm = 1` | 6–8（秆截面，按竹/草） | 秆环距另算 | 0（秆不用条带） | 0 | **保留真实节环**（竹 2 / 草 1），**不许切 0** |

### 3.1 节环纪律（别踩雷 #5）

- `node_ring_count=0` 只对**志书明确无节环**的物种；D 档秆类真实有环，必须保留。
- 去节环只写物种级 `stem.node_ring_count=0`；**不改** `stem.coef.node_ring_depth / node_ring_width_frac`（全局算法系数，会连累所有物种）。

### 3.2 线路成套键（叶片与花朵分别判断）

```
leaf.leaf_mode = "quad"   + leaf.quad_tex = <α卡路径>       # 叶片选择 QUAD 时
flower_workflow = "lowpoly"                                  # 花朵默认：实体低模 3D
# 或显式改用花卡：
flower_workflow = "quad"  + flower_quad_tex = <α卡路径> + flower_quad_size_mm
```
- 花朵 `quad / lowpoly` 互斥；整株缺省或旧 `mesh` 都按 `lowpoly`，禁止高模花进入装配。
- 无花种（`flower_mode="none"`）：花方片三键省略，不写空串（哨兵 `"none"`，见 docs/155 §8.2.0b）。
- α 卡来源与口径见 docs/195 §3.4 / docs/159；几何参数不从生成图反推。

---

## 4. 变体派生闸口规格（precheck 阶段）

### 4.1 位置

`plant_chain.produce()` 现状顺序：⓪ precheck（静态）→ ①.5 measure（装配规模）→ 按 `leaf_mode` 分流生产。
变体派生插在 **⓪ precheck 之前**：先由基线派生低模变体，再对变体跑 precheck / measure。

```
基线 <slug>.json
  → 派生 <slug>_low.json（mesh）/ <slug>_quad_low.json（quad）   ← 新闸口
  → precheck（成套 / 合法 / 关键键生效 / 杠杆在位）
  → measure（装配规模）
  → 生产
```

### 4.2 派生规则（确定性，无 LLM）

1. **深拷贝**基线 preset 全部段；植物学数值（尺寸/色/器官数/叶序/密度）逐键继承，不改。
2. **仅覆写** §3 档位表里的 L5 杠杆 + 节环；线路键按 mesh/quad 决策成套（§3.2）。
3. 档位判定读基线 `stem` 字段；C 档无侧枝则杠杆 1/2/4 写 0（关闭，退回旧行为而非报错）。
4. 变体名：mesh 低模 `<slug>_low`；quad 低模 `<slug>_quad_low`。基线 `<slug>` 保留为全量参考，不被覆盖。
5. 派生后复跑 precheck：`ok=true`、四杠杆按档 ON/OFF、quad 三键成套、合法性 0 违规；任一不过 ⇒ 阻塞，不进生产。

### 4.3 工具接口（待实现，规格先定死）

```
PY tools/lowpoly_variant.py <preset> [--line mesh|quad] [--json /tmp/v.json]   # 只打印派生表，不落盘
PY tools/lowpoly_variant.py <preset> --apply [--line mesh|quad]                # 落盘变体 + 复跑 precheck
```

- 无 `--apply`：输出档位判定、继承键清单、覆写键值、缺件 blockers（只读，等价 `lowpoly_plan` 的确定化版本）。
- `--apply`：写变体文件；继承基线全段，覆写档位键；自动调 `plant_precheck` 复校。
- 退出码：0 可派生 / 2 阻塞（线路缺贴图、键越界、档位判不清）。

**验收句（实现后必须满足）**：
- 变体 precheck `ok=true`；A/B 档四杠杆全 ON，C 档杠杆 1/2/4 为 0，D 档节环保留；
- 变体与基线逐键比对：除 L5 杠杆 / 节环 / 线路键外，植物学数值**完全相等**；
- quad 变体三键成套；无花种无花方片键；
- 派生不触发几何生成（纯静态 JSON 拷贝 + 覆写）。

> 工具件属 `tools/` 写权，按 AGENTS §9.1 提权协议：实现前先报「改哪个文件 / 函数 + 上面验收句」，拿到一句"可以"再写。

---

## 5. 流程改动点（对照 docs/195 七步）

| 步 | 现状 | 改后 |
|---|---|---|
| step 1 调研卡 | 全量取数（已正确） | 补纪律：L5 杠杆 / 线路键 / 减面比不进卡（§2） |
| step 2 配方骨架 | 多数配方高模默认 | 配方按 §3 档位内置 L5 默认（木本/草本/无枝/秆分类） |
| step 2.5 quad α 卡 | 仅 quad 线 | 不变；线路决策定后再生 α 卡 |
| step 3 ⓪ precheck | 只诊断 | 前置变体派生闸口（§4）；对变体而非基线跑预检 |
| step 4–6 生产 | mesh/quad 分流 | 默认走低模变体；`--decimate 0.25` 仍是最后一步 |
| step 7 验收 | 两套口径 | 按线路取口径（mesh→budget，quad→measure） |

---

## 6. 提示词改动点

- **调研提示词（A）**：加一句「调研全量：植物学区间取志书真值，不按低模近似；L5 杠杆/线路键/减面比不属于调研卡」。
- **生产提示词（B）**：默认产出低模变体；步骤插入「派生变体 → precheck 成套校验」；分流只认 `leaf.leaf_mode`；quad 三键清单 + 无花种省略。
- **防错清单**：补 §1 的 #1（配方高模基线）、#2（precheck 不产出）、#4（杠杆无分级）、#5（节环别动全局 coef）。

---

## 7. 与既有文档的关系

- `docs/193`：五杠杆顺序、法线补偿、R1–R7 网格标准不变；本文只补「默认低模 + 档位 + 变体派生」。
- `docs/187`：L5 定义与 `can_override` 不变；变体覆写的都是 `can_override=true` 的 L5 键。
- `docs/159`：quad α 卡工作流不变；本文只定线路成套判据。

---

## 8. 关键配置检验清单（K1–K7 · 全在 precheck 静态度）

> 判据一律代码化：`tools/plant_precheck.py` 负责判，agent 不用记。
> 看到 `ON·空转` / `✗ [花卡]` 这类字样就是没过，**别往下走**。

| # | 关键配置 | 判据 | 判在哪 | 不过的后果 |
|---|---|---|---|---|
| K1 | 线路成套 | 叶 QUAD ⇒ `leaf.leaf_mode` + `leaf.quad_tex`；花默认 `flower_workflow=lowpoly`，仅显式花卡时要求 `quad + flower_quad_tex + flower_quad_size_mm` | precheck A 段 | 花 `quad/lowpoly` 互斥；旧 mesh 自动回落 lowpoly |
| K2 | 杠杆 2 真生效 | `axial_spacing_mm > 0` 且 `≤ 节长/6`；节长 = `ref_length_mm × axis_length ÷ internode_count` | precheck F 段（`lowpoly_variant.lever2_diag`） | 间距被 `clip(...,6,200)` 吃回 ⇒ 每节仍 6 圈，杠杆 2 空转 |
| K3 | 节环显式声明 | 低模档必须显式写 `stem.node_ring_count`；D 档秆类保留真实环 | precheck D 段 | 未写回落 schema 默认 1 ⇒ 每节一圈凸起 |
| K4 | 花卡粒度 + 尺寸 | 多头花序（`flower_count > 1`）+ quad ⇒ 一卡 = 一头花序；`flower_quad_size_mm ≥ 2 × capitulum_radius_mm` | precheck G 段（`card_granularity`） | 逐朵小花各贴一张 ⇒ 卡叠在 15mm 花托上（环状堆叠）；卡小于花托 ⇒ 必错 |
| K5 | 无花种无花键 | `flower_mode=none` 不许残留 `flower_quad_tex / flower_quad_size_mm / flower_workflow=quad` | precheck G 段 | 花凭空出现 |
| K6 | 杠杆键引擎真读 | 低模关键键在 `preset_deadkey_audit` 的 consumed 集合里 | precheck C 段 | 键写了引擎不读 ⇒ 整段白写 |
| K7 | 档位与杠杆匹配 | A/B 档四杠杆全 ON；C 档杠杆 1/2/4 为 0；D 档不用条带、节环保留 | `lowpoly_variant` 档位判定 | 无侧枝物种杠杆空转；秆类被切掉真实节环 |

### 8.1 装配单位（本轮新增雷，最容易漏）

**花卡的最小单元是「花序」，不是「单花」。**

- `flower_count=22` 是**一个花序里有 22 朵小花**，不是 22 个花序。
- quad 贴图画的是**整头花序**（苞片 + 小花簇）⇒ 一个花序只该有 **1 张卡 + 1 根柄**。
- 头状花序小花**无梗**（sessile），不给每朵小花配柄。
- 验收数字：`flower_quad` 实例数应 ≈ 花序数。cornus 修正前 2,332 张卡，修正后 **106 张**（106 个花序），整株三角 61,440 → 16,920。
- 对 `capitulum / umbel / corymb / spike / raceme` 一律适用：**一个花序一张卡**。
- 落点：`tools/web_preview_server.py::_assemble_flower_cluster`（quad 分支按 `inflorescence_type` 判，不按 `flower_count` 逐朵撒点）。

### 8.2 法线通道的三处覆盖点（杠杆 3 的隐藏契约）

杠杆 3 文档写"导出器透传理想法线即可"，但实际有**三处会二次重算覆盖**，只看文档会漏：

| 位置 | 何时触发 | 正确做法 |
|---|---|---|
| `stem.py::_surface_displace` | 表面位移（`stem_surface` 非 smooth） | 只沿原法向推顶点，不复算 |
| `mesh/clean.py::weld_and_clean` | 焊接重合顶点 | 法线随焊点组内**均值合并**，不面叉积重算 |
| `mesh/decimate.py::decimate_arrays` | `--decimate` QEM 折叠 | 反向法线取保留顶点，同向才平均 |

**诊断**：树干仍有环状凸起、而 `node_ring_count=0` 与 `twig_sides=5` 都已生效时，
先查这三处有没有被改回重算：

```
grep -n "cross(" engine/stem/stem.py engine/mesh/clean.py
```

---

## 9. 变体派生工具（已实现）

`tools/lowpoly_variant.py`：

```bash
python3 tools/lowpoly_variant.py <preset>              # 只读：档位 + 覆写表 + 空转诊断
python3 tools/lowpoly_variant.py <preset> --apply      # 落盘 <slug>_low / <slug>_quad_low
```

- 确定性：深拷贝基线 + 只覆写 §3 档位键，**植物学数值逐键继承**，无 LLM 参与。
- 阻塞（退出码 2）：线路缺贴图、quad 缺 `leaf_mode`、花卡小于花托、`flower_mode=none` 残留花键。
- `--apply` 后自动给出下一步 `plant_precheck.py <variant>`。

**新物种标准顺序（替换旧的手工补四键）**：

```
plant_recipe.py --family <科> --out <slug> --set k=v     # 基线（植物学全量）
tools/plant_check.py <slug>                              # 三道闸
tools/lowpoly_variant.py <slug> --apply                  # 派生低模变体（无 LLM）
tools/plant_precheck.py <slug>_quad_low                  # K1–K7 全过
tools/plant_measure.py <slug>_quad_low --leaf-lod 12     # 装配规模
tools/plant_export_quad.py <slug>_quad_low --leaf-lod 12 # 交付
```

**唯一允许的手工键**：`stem.node_ring_count` 需要物种志书确认有无真实节环（K3）；其余低模键一律由派生给值。
