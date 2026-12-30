# 219 · 资产分级（Asset Tiers）

- 日期：2026-11-25
- 读者：在本仓库作业的 agent / 维护者
- 上游：`docs/193`（低模五杠杆）· `docs/198`（物种档位）· `docs/148`（网格标准）
- 一句话：**一个物种 = 一次装配，按档位出多份产物；默认出 T3。**

---

## 1. 档位表

| 档 | 名称 | 叶片 | 花朵 | 花心档 | 减面 | 叶 LOD | 枝干覆盖 | 用途 |
|---|---|---|---|---|---|---|---|---|
| T0 | 参考卡 | `--single leaf\|flower` | 同 | — | — | — | — | 贴图源、生图提示词核对（纯黑底白字） |
| T1 | 特写档 | `mesh` 实体叶（顶点色） | `lowpoly` 3D 花 | `mesh` | 1.0 | — | 全精度 | 详情页、单体展示、近景 |
| T2 | 主用档 | `quad` α 卡 | `lowpoly` 3D 花 | `pom_card` | 0.6 | 12 | 引擎默认 | 游戏内主视角（**默认交付**） |
| T3 | 远景档 | `quad` α 卡 | `lowpoly` 3D 花 | `pom_card` | 0.4 | 12 | 引擎默认 | 林带、中远距离（**链默认生成**） |
| T4 | 花海档 | 一朵花 + 一张叶卡 | 同 | — | — | — | — | 全株 GPU 实例化 / billboard（未实现，见 §4） |

档位只改**表现层**：叶/花分辨率、花器官档、QEM 减面。
**枝干一律不覆盖** —— 走引擎默认的自适应密度与「按直径决定是否转条带」：
粗的仍是圆管，细到阈值以下才转条带（`stem.ribbon_diameter_mm`）。档位不许一刀切把枝条全变条带，
也不许按枝序硬分（2026-11-25 用户明确）。
物种事实（瓣数、花径、株高、冠形）逐档完全一致 —— 由 preset 与调研锚点决定，档位不碰。

## 2. 装配流程中的落点

```
调研卡 → 配方 → preset（研究值 + 锚点）
   ↓
plant_chain.py produce()
   ├─ ⓪ 闸（precheck / measure / research_audit）
   ├─ ① 生产：plant_export_quad.py  ← OBJ + MTL + 贴图 + 实例化 GLB
   ├─ ② 资产分级：plant_tiers.py     ← 默认 --tier t3（本次新增）
   │       exports/<preset>/tiers/{t1|t2|t3}/<preset>_<tier>.{obj,mtl,glb,png}
   └─ ③ 验收：mesh_budget / 渲染图
```

- 链默认 `--tiers t3`；`--tiers all` 出 T1+T2+T3；`--tiers none` 跳过。
- 单独出档：`python3 tools/plant_tiers.py <preset> [--tier t1|t2|t3|all]`，缺省 T3。
- 每档独立目录，互不覆盖；档内文件名带档位后缀，manifest 可回溯。

## 3. 实测数字（2026-11-25）

**玉兰 `magnolia_denudata_blade`（无叶物种，133 花）**

| 档 | 顶点 | 三角 | GLB | 花实例 | 备注 |
|---|---|---|---|---|---|
| T2（blade 叶默认导出） | 60 225 | 77 101 | 3.38 MB | 133 | 当前主交付形态 |
| T3（quad 叶 + 低模花 + 引擎默认枝干 + decimate 0.4） | 98 408 | 130 931 | 4.22 MB | 133 | 见下注 |

**注（必须记住）**：玉兰叶数为 0，T3 的枝干被压到 5 边/200mm 后，细枝在 1200px 渲染里呈线状；
顶点反而比 T2 高，因为 quad 叶卡展开比 blade 网格多。**T3 的下限取决于物种有没有叶** ——
有叶物种（李、梅、竹类）T3 才是真正的远景档。

**梅花 `prunus_mume_seedling1y`（有叶，docs/193 §1.0 旧测）**

| 组合 | 顶点 / 三角 | 说明 |
|---|---|---|
| A（quad 叶 + 低模花） | 34 458 / 50 778 | 近 T2 |
| B（quad 叶 + quad 花卡） | 1 752 / 2 248 | 降 95%，近看穿帮 |
| C（mesh 叶 + quad 花卡） | 11 283 / 18 961 | 折中 |

## 4. 已知坑（2026-11-25 实测，勿重试）

| 试法 | 结果 | 结论 |
|---|---|---|
| T3 用 `--flower-workflow quad` | 花实例 0，花几乎不可见 | 多头花序下 quad 花卡不走实例化；T3 花保持 `lowpoly` |
| 档位里手写枝干覆盖（`twig_sides 5` / 条带） | 全局一刀切，枝条被削成线 | **禁止**：枝干只走引擎默认，条带由直径阈值自动决定 |
| T4 billboard | 未实现 | 需要在 `plant_glb_export.py` 生成整株 impostor（正面/侧面两向） |

## 5. 验收

```bash
python3 tools/plant_tiers.py <preset> --tier t3     # 出档
python3 engine/qa/mesh_budget_check.py <preset>     # R1–R7（对每档）
```
每档必过：R3 非流形边 = 0；档位间物种参数一致（瓣数/花径/株高不得因档位变化）。
