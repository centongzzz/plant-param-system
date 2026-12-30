# plant-param-system · 程序化植物形态参数系统

**Parametric plant generation pipeline & browser studio**

## 简介

plant-param-system 是一套参数化植物生成管线与浏览器工作台。一株植物的形态——骨架、分枝、叶、花、花序、器官、整株装配——写成一份可复现的参数卡（preset），由同一套几何引擎生成 2D 形态预览、轻量 3D 预览和可直接进引擎的 GLB / PLY / OBJ 资产；浏览器工作台里可以按五个部位图层（花 → 花序 → 茎枝 → 叶片 → 整株）逐层核验，顶部九步管线实时显示磁盘上的真实状态。

- **为游戏与场景批量出植物资产**：一份 preset + seed 重放同一株植物，改一个参数就得到一件新变体。
- **参数有出处**：物种调研卡记录志书真值与来源，契约参数、科级配方与 schema / 词表 / 规则表负责约束和校验。
- **九步流程全程可审计**：分类落位 → 调研卡 → 配方骨架 → 静态预检 → 四闸 → 规模测量 → 生产 → 验收 → 预览，每一步状态都直接从磁盘读取。

三种输出，同一份 preset：

- **2D 形态预览**（秒级，numpy + PIL 正交投影）
- **轻量 3D 预览 / 正式资产**（GLB / PLY，低模拓扑）
- **浏览器实时工作台**（`web/plant-studio.html`，Three.js r169）

## English

plant-param-system is a parametric plant generation pipeline with a browser studio. A plant's form — skeleton, branching, leaves, flowers, inflorescences, organs and whole-plant assembly — is described by one reproducible parameter card (preset). A single geometry engine turns that card into 2D silhouettes, lightweight 3D previews, and engine-ready GLB / PLY / OBJ assets; the browser studio lets you inspect the result across five organ layers (flower → inflorescence → stem → leaf → whole plant) in real time, while the nine-stage pipeline rail reports live status from disk.

- **Procedural plant assets for games and scenes**: one preset plus a seed reproduces the same plant; change a parameter and get a new variant.
- **Grounded parameters**: species research cards cite flora sources; contract parameters, family recipes and schema / vocabulary / rule tables keep everything constrained and validated.
- **A pipeline you can audit end to end**: taxonomy → research → recipe → precheck → four gates → measurement → build → acceptance → preview — every stage reports live status read directly from disk.

Same preset, three outputs:

- **2D silhouette preview** (numpy + PIL orthogonal projection)
- **Lightweight 3D preview / final assets** (GLB / PLY, low-poly topology)
- **Real-time browser studio** (`web/plant-studio.html`, Three.js r169)

---

## 1. 系统组成

| 层 | 目录 | 说明 |
|---|---|---|
| 几何引擎 | `engine/` | 135 个 Python 模块（numpy）：花瓣 / 花器官 / 花序 / 茎枝 / 叶 / 整株装配 / 网格清理与减面 / GLB 写出 / 质量闸 |
| 命令行工具 | `tools/` | 62 个脚本：造物编译器 `creature_forge.py`、预览、闸门、导出、调研与配方维护 |
| 浏览器工作台 | `web/` + `tools/web_preview_server.py` | `plant-studio.html`（花 / 花序 / 茎 / 叶 / 整株五个图层）+ 本地 HTTP 服务（stdlib，无第三方依赖） |
| 参数契约与校验 | `schemas/` | 63 个 schema / 词表 / 规则表；核心是 `_creature_param_contract.json`（346 个参数）、`_preset_recipes.json`（26 个科级配方）、`_creature_rules.json`（R1–R15 造物规则） |
| 数据层 | `templates/`、`db/`、`examples/` | 器官模板骨架（空值模板）、SQLite DDL 与种子、使用示例 |
| 资产卡 | `presets/` | 327 份物种 / 造物 preset（批量生成的 gacha_ / wp_ / swarm_ / show_* / forge_ 系列与 wip/test 草稿未收录）；`presets/_forge/` 是造物卡（brief）与编译报告，`presets/_research/` 是调研卡 |

---

## 2. 快速开始

环境：macOS / Linux，Python 3.11+（实测 3.13 / 3.15），依赖 `numpy`、`pillow`；`jsonschema` 仅在跑 schema 校验时需要。

```bash
python3 -m pip install numpy pillow

# 启动工作台（默认 8770 端口）
bash tools/preview.sh 8770
# 打开 http://127.0.0.1:8770/plant-studio.html#preset=acer_pictum
```

造物三步（详见 `GUIDE.md` 与 `AGENTS.md`）：

```bash
# 1. 写卡  presets/_forge/luck-NNN.json
# 2. 编译
python3 tools/creature_forge.py presets/_forge/luck-NNN.json --force --no-gates
# 3. 工作台看形 → 页面内取帧（/api/shot）→ 交付图
```

---

## 3. 目录结构

```
plant-param-system/
├── AGENTS.md                  # Agent 作业规则（许愿式出图模式，必读）
├── GUIDE.md                   # 使用指南：工作台 / 造物 / 预览先行 / 物种线 / 闸门 / 常见坑
├── README.md
├── docs/
│   ├── AGENT-INTEGRATION.md   # Agent 如何接入：CLI / HTTP / 浏览器钩子 / Python 导入
│   ├── 00…60-*.md             # 参数体系规范（元规范、器官分类、花/叶/茎/根/果实/整株）
│   ├── 70-software-architecture.md
│   ├── 130-web-parameter-manual.md   # 参数手册（人读）
│   ├── 148-mesh-standard.md、193/198/216/219-*.md   # 网格标准与低模档位
│   ├── 195-pipeline-map.md    # 物种线路线图
│   ├── 212-production-prompt.md、235-quick-asset-workflow.md
│   ├── 236-creature-forge.md  # 造物线：签名驱动的参数合成 + 规则 R1–R15
│   ├── 237-param-semantics.md
│   └── 240-preview-first-production-prompt.md   # 预览先行默认流程
├── engine/                    # 几何 / 形态 / 材质程序化引擎
├── tools/                     # 全部命令行入口
├── web/                       # plant-studio.html + vendor（three.js r169）+ glb_preview
├── schemas/                   # 参数契约、规则表、JSON Schema、枚举词表
├── templates/  db/  examples/
├── presets/                   # 物种 preset + _forge 造物卡 + _research 调研卡
├── data/                      # species_facts、measured（入库）；taxonomy/wfo.sqlite 与 webstudio/（忽略）
├── assets/                    # 贴图与烘焙素材（忽略，本地素材）
└── exports/                   # 渲染 / 导出产物（忽略）
```

---

## 4. 两条生产路线

| 路线 | 入口 | 适用 |
|---|---|---|
| **造物线**（默认） | `tools/creature_forge.py` + 造物卡 | 虚构 / 意象植物：写签名 → 编译 → 看图 → 迭代 |
| **物种线** | `tools/plant_chain.py <preset> --deliver --decimate 0.25` | 真实物种：分类落位 → 调研卡 → 配方骨架 → preset → 四闸 → 验收 |

两条路线共用同一套引擎、schema 与工作台；所有新建 / 改形任务默认先走 `docs/240` 的**预览先行**（P1 2D → P2 轻量 3D → 用户确认 → P3 正式生产）。

---

## 5. 文档入口

- 给人：`GUIDE.md`
- 给 Agent：`AGENTS.md` → `docs/AGENT-INTEGRATION.md`
- 造物线规则：`docs/236-creature-forge.md`；预览先行：`docs/240-preview-first-production-prompt.md`
- 参数手册：`docs/130-web-parameter-manual.md`；模板体系：`docs/00`–`docs/60`

---

## 6. 不入库的内容

`exports/`（渲染与导出产物）、`assets/`（贴图与烘焙素材）、`data/webstudio/`、`data/taxonomy/wfo.sqlite`（500 MB 分类库，可由 `tools/taxonomy_import.py` 重新生成）均已在 `.gitignore` 中排除。克隆后工作台与造物线可完整运行；依赖本地贴图的材质项会回落到程序化默认。