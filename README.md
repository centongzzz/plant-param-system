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

## 作品文档 · Showcase

**一句话概念，编译成一株可交付的 3D 植物**

plant-param-system 把植物形态写成一份可复现的参数描述（preset），由同一套几何引擎输出 2D 形态图、轻量 3D 预览和正式 GLB / PLY 资产，并在浏览器工作台里逐部位核验。以下汇集两部分截图：**生成植物的成品图（24 张）**，以及**从分类落位到 GLB 预览的全流程界面（16 张）**。

| 327 份 preset | 26 个科级配方 | 346 个契约参数 | 135 个引擎模块 | 62 个命令行工具 | 22 份文档 |
|:---:|:---:|:---:|:---:|:---:|:---:|
| 含 60 个低模变体 | `schemas/_preset_recipes.json` | 其中 323 已接线 | 39,473 行 Python | 30,635 行 Python | `docs/*.md` |

### 01 生成植物截图

> 以下图片全部出自「调研卡 → 参数卡 → 生成」的物种线成品渲染（2048×2048 深色棚拍底），逐张按「像不像目标物种、剪影立不立得住」筛过，没有后期修图，只做过等比缩小与 JPEG 压缩。最后附两张造物线的轻量 3D 预览，为中性灰底。

#### 木本与树形

| | |
|:---:|:---:|
| ![枇杷](docs/images/g_eriobotrya_japonica.jpg) | ![色木槭](docs/images/g_acer_pictum.jpg) |
| **枇杷**<br>eriobotrya_japonica · 革质大叶聚成团状树冠，顶生圆锥花序开白花，常绿小乔木。 | **色木槭**<br>acer_pictum · 掌状裂叶对生，层状展开的落叶乔木。 |
| ![银杏](docs/images/g_ginkgo_biloba.jpg) | ![柿](docs/images/g_diospyros_kaki.jpg) |
| **银杏**<br>ginkgo_biloba · 短枝簇生扇形叶，幼树圆锥形树冠。 | **柿**<br>diospyros_kaki · 落叶乔木，叶椭圆，橙红果实挂满枝间。 |
| ![梅](docs/images/g_prunus_mume.jpg) | ![杜鹃](docs/images/g_rhododendron_simsii.jpg) |
| **梅**<br>prunus_mume · 先花后叶，花单生于叶腋，扇状枝干挂满白花。 | **杜鹃**<br>rhododendron_simsii · 2–6 朵簇生枝顶成假伞形，玫瑰红漏斗花冠。 |
| ![朱槿](docs/images/g_hibiscus_rosa_sinensis.jpg) | ![玉兰](docs/images/g_magnolia_denudata.jpg) |
| **朱槿**<br>hibiscus_rosa_sinensis · 常绿灌木，花单生叶腋，大红花密布。 | **玉兰**<br>magnolia_denudata · 先花后叶，白色花被片 9 枚直立枝顶。 |
| ![紫玉兰](docs/images/g_magnolia_liliiflora.jpg) | ![垂柳](docs/images/g_salix_babylonica.jpg) |
| **紫玉兰**<br>magnolia_liliiflora · 花叶同放，紫花单生枝顶。 | **垂柳**<br>salix_babylonica · 小枝细长下垂，披针叶互生。 |
| ![无花果](docs/images/g_ficus_carica.jpg) | ![大花四照花](docs/images/g_cornus_florida.jpg) |
| **无花果**<br>ficus_carica · 落叶灌木，多分枝，掌状裂叶。 | **大花四照花**<br>cornus_florida · 四枚白色苞片平展，中心头状花序。 |

#### 草本、藤本与花

| | |
|:---:|:---:|
| ![马蹄莲](docs/images/g_zantedeschia.jpg) | ![卷丹](docs/images/g_lilium_lancifolium.jpg) |
| **马蹄莲**<br>zantedeschia_aethiopica · 无地上茎，白色佛焰苞包黄色肉穗花序，箭形叶基生。 | **卷丹**<br>lilium_lancifolium · 单茎直立，橙红色反卷花被片带斑点。 |
| ![丹参](docs/images/g_salvia_miltiorrhiza.jpg) | ![一串红](docs/images/g_salvia_splendens.jpg) |
| **丹参**<br>salvia_miltiorrhiza · 轮伞花序组成顶生总状，蓝紫色花冠，单茎细长。 | **一串红**<br>salvia_splendens · 顶生红色穗状花序，唇形红冠。 |
| ![桃金娘](docs/images/g_rhodomyrtus_tomentosa.jpg) | ![高丛蓝莓](docs/images/g_vaccinium_corymbosum.jpg) |
| **桃金娘**<br>rhodomyrtus_tomentosa · 常绿灌木，叶对生，桃红单花腋生，整株柱形。 | **高丛蓝莓**<br>vaccinium_corymbosum · 多茎灌木，枝自基部分生，叶小椭圆形。 |
| ![李](docs/images/g_prunus_salicina.jpg) |  |
| **李**<br>prunus_salicina · 花先叶开放，簇生叶腋，白花散在枝上。 |  |

#### 3D 轻量预览

| | |
|:---:|:---:|
| ![灯果塔杉](docs/images/g_dengguo_3d.jpg) | ![金穗玉米](docs/images/g_jinsui_3d.jpg) |
| **灯果塔杉**<br>dengguo_tashan_b · 针叶树，塔形冠，轻量 3D 预览（中性灰底）。 | **金穗玉米**<br>jinsui_yumi · 单秆，叶分层舒展，叶腋挂穗，轻量 3D 预览（中性灰底）。 |

#### 单花特写

| | |
|:---:|:---:|
| ![桃花 · 单花特写](docs/images/g_flower_tao.jpg) | ![朱槿 · 单花特写](docs/images/g_flower_zhujin.jpg) |
| **桃花 · 单花特写**<br>prunus_persica · 五瓣粉花，花心密生红色花蕊，先花后叶。 | **朱槿 · 单花特写**<br>hibiscus_rosa_sinensis · 五瓣大红，雄蕊柱伸出。 |
| ![紫藤 · 单花特写](docs/images/g_flower_ziteng.jpg) |  |
| **紫藤 · 单花特写**<br>wisteria_sinensis · 旗瓣、翼瓣与龙骨瓣三层。 |  |

### 02 工作台 · 五个部位图层

`web/plant-studio.html` 是整条产线的只读视口：左边是参数（中文名 / key 搜索，徽标区分有门禁、声明死参数与未覆盖），中间 WebGL 视口，右边「检验 · 交付」面板与「3D 场景」灯光滑杆，顶部是 PIPELINE 九节点与「部位」切换条。切换部位只换当前层的渲染，参数始终同源；视口不回写生产卡。五张图依次为：整株 → 花 → 花序 → 茎枝 → 叶片。

![整株 · L4 装配](docs/images/ui_layer_plant.jpg)

**整株 · L4 装配** — cornus_florida（四照花）。左栏 30 项参数，按「全部 / 有门禁 / 死参数 / 未覆盖」筛选；中央视口走 `/api/plant` 正式装配（284,626 三角 / 219,983 点），底部有尺寸标尺与耗时；右栏是「检验 · 交付」面板，含 3D 场景灯光与体积感滑杆。

![花 · L1–L2 单瓣 / 花被 / 全花](docs/images/ui_layer_flower.jpg)

**花 · L1–L2 单瓣 / 花被 / 全花** — bingdi_tongxin（并蒂同心）。同一朵花的三个尺度同屏：① 单瓣 33 项、② 花被 25 项、③ 全花·器官 39 项，共 90 项参数；视口是圆盘低模实体花，花心、花瓣与蕊柱一次看完。

![花序 · L2 排列](docs/images/ui_layer_infl.jpg)

**花序 · L2 排列** — cornus_florida。总状 / 伞形 / 头状 + 花盘与轴、分枝角共 20 项参数；头状花序 22 个花盘，调节花托半径、穹面高度比与花盘倾角，视口实时重算（115,262 三角）。

![茎枝 · L3 骨架](docs/images/ui_layer_stem.jpg)

**茎枝 · L3 骨架** — cornus_florida。117 项参数里最上层是「形态主控」：分枝密度 100%、叶间距、最细枝直径、短枝长度、冠高比；改一个输入，其余读数由引擎反解实算（显示 184 根枝 / 282 短枝 / 9,696 三角）。

![叶片 · L3 器官](docs/images/ui_layer_leaf.jpg)

**叶片 · L3 器官** — cornus_florida。quad 方片叶产线：左侧直接给出 α 卡贴图与说明（贴图 `assets/leaf_tex/cornus_florida_leaf_rgba.png`，2.71 MB），视口是贴了叶图的卡片，共 88 项参数；mesh 产线走 PLY + 顶点色。


### 03 九步管线界面

顶部 PIPELINE 是从左到右的九个真实节点，不是装饰：每个节点的状态都从磁盘读取（`data/species_facts/`、`exports/<preset>/produce.json`、`exports/<preset>*/` 里的几何文件）。点击任一节点，右栏「检验 · 交付」顶部就是「流程节点」卡片——文档出处、当前状态与对应命令。以下九张图对同一份 acer_pictum（色木槭）依次点击 0–8 拍摄，视口与参数不变，只切节点。

![0 分类落位 · L0](docs/images/ui_step_0.jpg)

**0 分类落位 · L0** — 分类库在 L0 完成，不在 preset 产物里。命令：`taxonomy_resolve.py "<学名>"`（缺节点才补 `taxonomy_add.py`）。

![1 调研卡 · L0](docs/images/ui_step_1.jpg)

**1 调研卡 · L0** — 状态：1 张卡 · `acer_pictum.json`。命令：`research_contract.py --species <slug>`，取证后过 `research_lint`；全流程唯一必须 LLM 的一步。

![2 配方骨架 · L0](docs/images/ui_step_2.jpg)

**2 配方骨架 · L0** — 状态：`presets/acer_pictum.json`。命令：`plant_recipe.py --family <科>`，产出 preset 骨架，默认值只写数据层。

![3 静态预检 · L1](docs/images/ui_step_3.jpg)

**3 静态预检 · L1** — 0.4s 运行时不落盘，没有可读产物；命令：`plant_precheck.py <preset>`，已内置 `produce()`。

![4 四闸 · L1](docs/images/ui_step_4.jpg)

**4 四闸 · L1** — 状态：pass · 5.1s。命令：`plant_check_all.py <preset> --no-shape`，结果写进 `produce.json` 的 `checks.gates`。

![5 规模测量 · L1](docs/images/ui_step_5.jpg)

**5 规模测量 · L1** — 状态：6s · 有 numbers。命令：`plant_measure.py <preset> --leaf-lod 12`，已内置 `produce()`。

![6 生产 · L1](docs/images/ui_step_6.jpg)

**6 生产 · L1** — 状态：OBJ 已出 · produce 记了 PLY 但盘上没有（磁盘真实状态，面板照实显示）。命令：`plant_chain.py <preset> --deliver`。

![7 验收 · L1](docs/images/ui_step_7.jpg)

**7 验收 · L1** — 状态：pass · 15.7s。读 `exports/<preset>/produce.json`：pass / numbers / files。右栏「交付产物」卡片：株高 5,166 mm、花 / 叶 161 / 758、PLY 356,280 v · 634,777 f · 12.97 MB。

![8 预览 · L1](docs/images/ui_step_8.jpg)

**8 预览 · L1** — 状态：无 GLB。命令：`tools/glb_preview.sh url <glb>`，有 GLB 后跳预览页查看（见下一节）。


### 04 说明弹窗与 GLB 预览

工作台右上角的「说明」把整条产线讲清楚；生产完成后由 `tools/glb_preview.sh` 起一个静态预览服务，在浏览器里检查最终 GLB 的材质、面数、包围盒与风动效果。

![工作流说明弹窗](docs/images/ui_help.jpg)

**工作流说明弹窗** — 点「说明」弹出的内置文档：一条产线九个节点、七个部位与参数同源、参数三件套徽标（有门禁 / 声明死参数 / 未覆盖）、渲染分档、两条产线互斥、视口操作。

![GLB 预览页](docs/images/ui_glb_preview.jpg)

**GLB 预览页** — glb_preview（:8911）。左栏是资产面板（三角面 198,717、顶点 153,587、包围盒 2.79 × 4.11 × 3.09 m、法线、顶点色）、材质 / 白模 / 线框、背景与风动滑杆；当前模型是柿树果实 quad（`diospyros_kaki_fruit_quad.glb`）。


### 05 数字口径

下表数字按本仓库实测重算：

| 统计项 | 数值 | 统计口径 |
|---|---:|---|
| 根 preset | 327 | `presets/*.json`，含 60 个低模变体（`_low` / `_quad` / `_blade`）；批量生成的 `gacha_` / `wp_` / `swarm_` / `show_*` / `forge_` 与 wip/test 草稿未收录 |
| 造物卡 brief | 102 文件 / 127 条目 | `presets/_forge/*.json`（不含 `.report.json`）；生活型 herb 76、woody 27、tree 21、shrub 2、grass 1 |
| 编译报告 | 77 | `presets/_forge/*.report.json`；全文通过 62 份、含失败 15 份；条目 62 通过 / 19 失败 |
| 调研卡 | 36 | `presets/_research/*.json`，志书真值 + 出处 + wiring_audit |
| 科级配方 | 26 | `schemas/_preset_recipes.json` 的 recipes 键数 |
| 造物编译器参数菜单 | 346 | `schemas/_creature_param_contract.json`：已接线 323 / 死键 23 |
| JSON Schema / 枚举词表 | 36 / 152 | `schemas/*.schema.json`；`schemas/enums/*.json` |
| 引擎 Python | 135 文件 / 39,473 行 | `engine/` 下 `*.py` |
| 工具 Python | 62 文件 / 30,635 行 | `tools/` 顶层 `*.py` |
| Python 合计 | 73,350 行 | 本仓库内全部 `*.py`（不含 `.git`） |
| 项目文档 | 22 份 Markdown | `docs/*.md` |

**截图口径**：全部界面截图在本机 studio（`127.0.0.1:8770`）与 GLB 预览服务（`:8911`）实拍，使用浅色主题（`#theme=light`）。五个部位图层的「整株 / 花序 / 茎枝 / 叶片」用 `cornus_florida`，「花」用 `bingdi_tongxin`；九步管线用 `acer_pictum`。界面里显示的状态取自磁盘真实产物，包括「produce 记了 PLY 但盘上没有」「无 GLB」这类未完成状态。

**图片口径**：植物成品图为物种线各物种卡的成品渲染（`exports/<slug>_*/full.png`、`cinematic.png` 等 2048×2048 原图），单花特写为单花裁切图；轻量 3D 预览来自造物线的编译结果（`exports/shots`）。均未做裁切与调色，只按网页尺寸等比缩小并转 JPEG。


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