# 235 · 快速创建物种资产 SOP（最短链路）

> 日期：2026-11-27
> 读者：在本仓库作业的执行者（agent / 建模师）。
> 定位：**从「物种名」走到「可交付资产」的最短执行清单**，只写命令顺序、参数分层口径与本轮实测固化的踩坑项。
> 判据细节、退出码语义、两条产线分流以 `docs/195-pipeline-map.md` 为准；流程 prompt 语气与禁令以 `docs/212-production-prompt.md` 为准；低模档位见 `docs/198`，低模五杠杆见 `docs/193`。本文与上游冲突时以上游为准。

---

## 0. 一句话链路

```
物种名 → ① 分类落位 → ② 调研卡（全流程唯一需要 LLM 的一步）
       → ③ 配方骨架 → ④ 生成 preset → ⑤ 低模变体派生
       → ⑥ plant_chain --deliver（预检 / 四闸 / 规模 / 生产 / 验收 一条命令）
       → ⑦ 验收读数 → ⑧ GLB 局域网预览（强制）
```

- 入口命令只有一条：`PY tools/plant_chain.py <preset> --deliver --decimate 0.25`。
- 中间没有 LLM 判断；只有 §7 列的四个路口退回人工。
- `tools/plant_build.py` 只用于快速看形态，**不是交付**（不出 quad、不支持减面）。

---

## 1. 参数分层：什么必须查，什么可以造

对 183 份带 family 的 preset 逐键判层（工具 `tools/preset_layer_audit.py --all`，明细 `reports/family-param-modes/取值分层-全库.json`）：

| 层 | 含义 | 每 preset 中位 | 占比 | 取值来源 |
|---|---|---|---|---|
| **external** | 只能从物种资料读出的根事实 | **17** | 11.5% | 调研卡（志书 / FOC / POWO / GBIF，带出处） |
| **inherited** | 抄同科 / 同属众数 | 37 | 25% | `schemas/_family_param_modes.json`（agree≥0.8 科级常量；0.5–0.8 属级差量） |
| **derived** | 由根事实按固定公式闭式换算 | 5 | 3.4% | 公式（见 §1.2），不许猜默认值 |
| **style** | 观感 / 材质常量（色相明度饱和、粗糙度、金属度、透明度、线宽） | 11 | 7.4% | 数据层统一档位 `schemas/_param_defaults.json` |
| **engine** | 结构化细节量，按 schema 合法区间 + seed 生成 | 78 | 53% | 引擎预填；进不了调研表，撑质感不撑物种 |

**结论：必须外部输入的只有 17 项（11.5%），其余 88.5% 可由继承 / 派生 / 风格常量 / 引擎生成。** engine 层 78 项是「能生成、但不是物种真值」的细节量。

### 1.1 必须外部输入的 17 项根事实

株高 · 基径 · 生活型 · 叶长 · 叶长宽比 · 叶序 · 每节叶数 · 叶形 · 叶缘 · 花长 · 花色类（pigment_class / 色相）· 花序类型 · 每序朵数 · 雄蕊数 · 心皮数 · 萼片数 · 花瓣数。

外加定性事实：着生模式（顶生 / 腋生 / 两者）、全株花数、花色变异（白花免判色相带）。

### 1.2 闭式派生公式（derived 层，不许渲染搜参）

| 派生量 | 公式 | 守恒 / 校验 |
|---|---|---|
| 叶宽 W | `W = leaf.ref_length_mm ÷ leaf.length_width_ratio` | W > L 必错（lwr 反读是高频坑） |
| 节间覆盖 | `internode_count × internode_length ≈ axis_length` | 比值 R ∈ [0.85, 1.30]；不守恒 ⇒ 叶站错位、上半段光杆 |
| 梢基径比 | `diameter_tip ≤ diameter_base` | C06 冲突；倒锥直接红 |
| 叶柄比 | `petiole_length` 是叶柄 / 叶长比（上限 5），不是 mm | 口径见 `docs/00` §3.4 |
| 冠高比 | 由 `crown_form` 目标比例 + `crown_height_ratio` 反解枝长 | envelope 模式；见 §5.5 |

### 1.3 分层配套工具

| 工具 | 作用 | 产物 |
|---|---|---|
| `tools/gen_family_param_modes.py` | 全库 preset 按拉丁双名去重，产出科 / 属众数表（mode / agree / spread） | `schemas/_family_param_modes.json` |
| `tools/fill_preset_recipes.py` | 按「科众数 > 科内单例 > 全库众数」补配方必备项；含头状花序键适用性跳过、类型纠偏 | `schemas/_preset_recipes.json` |
| `tools/preset_layer_audit.py` | 五层判定（±10% 容差聚簇），出逐键分层明细 | `reports/family-param-modes/` |

实测：不给任何调研资料，配方即可产出结构完整、schema 合法的 preset（22 配方完备性 / 合法性 22/22 过）；冲突闸剩余三条属判据域与参数域不一致，见 §7.3。

---

## 2. 选物种（立项前先查重）

1. 候选从 `docs/231-preset-coverage-plan.md` §2 P0 / P1 表取；**优先补引擎没跑通的「生活型 × 花序 × 叶序 × 器官形态」组合**，同科同型只挑 1–2 个代表，不堆同型物种。
2. 查重：`presets/` 下无该 slug（去 `_low / _quad / _v2 / _v3 / _blade / _mesh` 变体与 `_tmp / _archive / _research / _wip` 试验件）。
3. 未实现器官（果实 / 种子 / 根 / 卷须 / 托叶 / 刺 / 毛被 / 花粉雌蕊）本轮只建调研卡占位（登记区间 + 出处 + `engine_gap` 编号），不进几何、不强行出资产。

---

## 3. 分步命令（最短链路）

解释器：引擎运行 `PY=/opt/homebrew/bin/python3`；schema / DB 校验用 `/Volumes/flash/Game Dev/tools/plant-venv/bin/python`。

### 3.1 step 0 · 分类落位（秒级，不需 LLM）

```bash
$PY tools/taxonomy_resolve.py "<学名>"
```

- 链缺目 / 科 / 属 / 种手工节点，或约束违规 ⇒ 用 `tools/taxonomy_add.py` 补（先 `--taxon --rank --parent --cn` 建骨架，再 `--traits-json` 挂 traits / param_map / constraints / engine_gaps）。
- 只调研它报出的 `research_gaps`；上级共性已自动继承，不重复调研。
- 补完跑三条验证：`trait_lint.py`（0 error）→ `taxonomy_resolve.py`（constraint_violations=[]）→ `taxonomy_compose.py --species "<学名>" --verify <preset>`（骨架层 `stem.*` 差异 0）。

### 3.2 step 1 · 调研卡（唯一需要 LLM 的一步）

```bash
# ① 抽契约（0.4s：类型 / 枚举合法值 / 数值范围 / 引擎落点 / 适用条件）
$PY tools/research_contract.py --preset <preset> --with-landing --with-dimensions --wiring-template
# ② 取证（≤3 次抓取：GBIF 核名 → FOC 物种页 → 属页 / 检索表 → 中文志书）
# ③ 写卡 presets/_research/<slug>.json
# ④ 过闸（error 必须清零）
$PY tools/research_lint.py --research presets/_research/<slug>.json --preset <preset>
# ⑤ 调研完成度闸：基线占位必须为 0
$PY tools/research_sheet.py presets/<preset>.json --audit
```

纪律：
- **无出处不许填数**；志书查不到的建模参量标 `engineering_derived` 并写公式。
- 只借配方键集合，**数值必须来自本物种志书**；不同物种之间不许抄数值。
- 线索与志书差 >1.5× ⇒ 先判物种是否搞错；只允许「按志书交付 + 标注线索错」或「退回换物种」，不许折中取值。
- 必写 `wiring_audit`：每个维度裁决成 `engine_gap`（带 E 编号）/ `not_applicable`（带出处）/ `data_wrong`。

### 3.3 step 2 · 配方骨架（秒级，禁手写 preset 结构）

```bash
$PY tools/plant_recipe.py --list --full          # 有该科配方吗
$PY tools/plant_recipe.py --family <科配方> --out <preset> \
    --set display_name_cn=<中文名> --set species_hint="<学名>"
```

- 该科没配方 ⇒ 在 `schemas/_preset_recipes.json` 复制同构科骨架改数值；`params.<器官段>` 只放该科共有形态键，物种差量走 `--set`。
- 只改数值（尺度 / 色 / 尺寸），**不改结构键**。
- 无花种显式 `flower_mode="none"`，禁止保留 lowpoly 花与短枝。

### 3.4 step 2.6 · 低模变体派生（默认低模，precheck 之前）

```bash
$PY tools/lowpoly_variant.py <preset> --apply
```

- 按 `docs/198 §3` 档位（A 木本 / B 草本 / C 无枝草本 / D 秆）确定性派生 `<slug>_low` / `<slug>_quad_low`，只覆写 L5 杠杆 + 节环 + 线路键；植物学数值逐键继承基线，不从低模反推。
- 对变体（而非基线）跑预检 / 测量。

### 3.5 step 3–6 · 一条命令生产

```bash
$PY tools/plant_chain.py <preset> --deliver --decimate 0.25
```

内部顺序（不要自己拆开重排）：

```
⓪ plant_precheck 0.4s → ① 四闸 十几秒 → ①.5 plant_measure 秒级
      → 生产（按 leaf.leaf_mode 分流 mesh / quad）→ 验收 → 一份 JSON
```

常用变体：`--no-produce`（只看闸）· `--derive-only`（只打印卡→差量）· `--write`（允许推导值覆盖 preset）· `--skip-measure`（排查单点）· 多物种 `plant_chain.py a b c --json /tmp/chain.json`。

### 3.6 step 7 · 验收（只读 JSON，不重跑生成器）

| 硬项 | 判据 |
|---|---|
| 四闸 | 全过（`--no-shape` 不判形态；形态自检不是交付必需） |
| 规模 | 三角数 / OBJ 体积在预算内（quad 线以 `plant_measure` 装配口径为准） |
| 产物存在 | manifest 里 `files[].exists` 必须为 true |
| 交付资格 | `produce.json` 的 `delivery.deliverable: true` |
| 区间一致 | 叶长 / 宽、高、花长、每序朵数落在调研区间 |

「闸绿」≠ 形态合格；报告必须带 `shape_counts` 与 `shape_coverage`。

### 3.7 step 8 · GLB 预览交付（强制，所有产线共用）

只要产出 `.glb`，必须立刻给局域网预览链接：

```bash
./tools/glb_preview.sh status
./tools/glb_preview.sh start                      # 缺省 8911；端口占则 PORT=8912
./tools/glb_preview.sh url exports/<目录>/<文件>.glb
```

- 脚本固定 `--bind 0.0.0.0`，手机 / 平板可开；不要改成 127.0.0.1。
- `model` 路径相对 `web/glb_preview/`（`../../exports/...`）；GLB 在仓库外就软链进来，不许换服务根。
- 原版 + 减面版发多条链接，各注明三角 / 顶点 / MB。
- **交付 = 链接 + 至少一张该 GLB 截图**；只发截图不给链接 = 未交付。不要另起 `http.server`，不要为单个产物改前端。

---

## 4. 规模与成本常量（闭式前置，禁止渲染搜参）

| 常量 | 实测值 | 出处 / 口径 |
|---|---|---|
| 低模花单朵 | **2480 三角 / 1630 顶点** | `flower_lowpoly`；整株花数 × 此值即花部成本 |
| 骨架 skeleton | 20000 三角 / 10000 顶点 | measure 闭式估算口径 |
| 三角预算上限 | 25 万三角（J3） | `plant_measure` 装配口径；超预算先减花数 / 花部杠杆，不靠减枝 |
| 两级探针 | `plant_precheck.py`（0.4s 纯静态：三键成套 / 合法性 / 五杠杆 / 节环）→ `plant_measure.py`（秒级闭式估算，不生成模型、不落盘） | 任一不过就导出 = 违规 |

**花部是低模线真实杠杆**：单朵 2480 三角，比减叶有效得多。花序朵数先在闭式表里算（朵数 × 2480 + skeleton ≤ 预算），再单发验证；不扫参、不反复渲染。

迭代预算（`docs/197` §11.5）：单器官最多 3 次重渲；渲前写一行假设（假设 / 预期公式值 / 阈值 / 单次成本 / 不达标改什么）；迭代期固定 64spp / ≤1400px，128spp 以上只留定稿那一次。

---

## 5. 实测踩坑口径（本轮固化）

### 5.1 命令行路径坑

| 坑 | 正解 |
|---|---|
| `plant_recipe.py --out` 自带 `presets/` 前缀 | 传 `--out <种名>`，不要重复写 `presets/`（否则拼成 `presets/presets/`） |
| `plant_check.py` 传带 `.json` 的路径 | 传**不带扩展名**的名字（如 `salvia_miltiorrhiza`）；带扩展名会拼成 `.json.json` |
| 绝对路径遇空格（`Game Dev`）被截断 | 用 preset 名走仓库内相对路径；临时文件放 `presets/` 内建临时件，用完删除 |
| `plant_measure.py` 对 `/tmp` 路径无输出 | 临时 preset 必须在 `presets/` 目录内，传名字 |
| exFAT 工作区 `write` / `edit` 工具 `ENOTSUP` | 一律用 bash heredoc 或 python 写文件 |

### 5.2 归一化口径（别当 mm 填）

- `stem.diameter_base / tip` 上限 1.0：是**相对轴长的归一值**，不是 mm。
- `leaf.petiole_length` 上限 5：是叶柄 / 叶长比，不是 mm。
- 符号约定（角度正负、内卷 / 反卷）唯一契约源 `docs/00` §3.4，填前先查。

### 5.3 密度：技术 + 数据成对

- 侧枝叶站由 `hosts.py` 按枝长自适应（`stem.coef.branch_leaf_*`）；`leaf.count` = 每节叶数（互生 1 / 对生 2）。
- **禁止用 `leaf.count` 补偿站点不足**（叶堆在枝梢）。验收：叶密度 = 1000 ÷ 叶间距 mm × `leaf.count`，与调研区间比 ±30%。
- 花：腋生 / 两者花数随站点自然铺开；不要用 terminal 单花或只调 density 不修站点。

### 5.4 位置错配

- `flower` 段的 geometry 键（`auxin_peak_pos` / `auxin_spread` / `growth_anisotropy`）必须写在 flower 段；写在顶层会被合法性闸判未知键。
- `organ.n_petal` 不是合法键（organ 段无瓣数键）；瓣数走 flower / organ 对应枚举。

### 5.5 树冠算法（crown_mode）

- 默认 **`envelope`**（包络驱动）。无冠形目标（`crown_form=none` 且 `crown_height_ratio≤0`）时退回 legacy 路径，几何不变；配了冠形目标才改骨架。
- envelope 生效后枝量随目标冠幅增大；要配合 `stem.assembly.max_branches` / `branch_keep_ratio` 控规模，别让宽冠目标把面数顶爆。
- `plant_habit`（tree / shrub / herb …）枚举尚未迁到 preset 层；生活型目前由 `stem.branching_pattern` + woodiness / culm 表达。

### 5.6 否定性规则（违反即返工，2026-11-28 菠萝蜜复盘固化）

禁令清单，每条对应一次实际绕路：

1. **禁止绕链手拆**。生产只走 `plant_chain --deliver`；不许把预检 / 四闸 / 规模 / 导出 / 渲染拆成手跑命令自己串。链退出 4（needs_llm）按 `next_cmd` 做完那一件事，重跑同一条链，不许另起手工流程。
2. **禁止先渲后算**。花数 / 枝量 / 面数 / 叶量先套 §4 闭式常量算完（朵数 × 2480 + skeleton ≤ 预算），再单发一次验证；禁止把 build / export / render 当参数搜索器。
3. **禁止凭直观补参**。改主干粗细 / 枝级数 / 枝量前，先对同生活型参照 preset（乔木对乔木，不套同科草本 / 小乔木骨架）+ 引擎落点；数值来自闭式或参照，不看图压感觉。
4. **禁止跳过调研卡上生产**。缺 `presets/_research/<slug>.json` 时 chain 退出 4；不许先出资产后补出处。根事实（株高 / 叶长宽 / 花序 / 雄蕊数）必须带出处。
5. **禁止跨层猜排查**。产物缺件先跑静态探针（precheck / manifest 节点·材质·贴图计数）定位通道；禁止在装配层、引擎、导出器之间逐层试错，改动前先备份、试错后还原。
6. **禁止用 `leaf.count` 补站点不足**；叶密度由叶站自适应，count 只表每节叶数。
7. **禁止改判据迁就数据**；数值不达标改数据 / 出处，不收窄判据带。

### 5.7 红线分级：硬阻断 vs 软报警

判据分两级。**软报警只进 warnings / issues，不阻断导出、不标 forced**；只有硬阻断项卡住交付。

| 级 | 判据 | 行为 |
|---|---|---|
| 硬阻断 | 三闸非法（枚举 / 范围 / 类型 / 未知键）、冲突 high；range_check `FAIL`（越界 >15%）；mesh_budget 单件 R3 非流形边 ≠ 0；manifest `files[].exists=false`；缺卡资产 | 不出交付物，按 next_cmd 修 |
| 软报警 | range_check `warn`（贴边 ≤15%）；R4 最小角 5% 分位、R5 边长 / 对角比、R6 V/F 超三角网格上限（α-card 上限 2.00）；R1/R2/R3 在合并件（composite）接缝处；杠杆 2 空转提示；密度 / 尺度 no_reference 提示 | 记进报告 warnings，继续生产；定稿前复核，不阻断链 |

- 存量红灯基线（`param_driven` 魔法数字、`flower_check` G7 等，见 AGENTS §3）属引擎层历史债，不记到本轮物种头上，不因此卡住交付。
- 软报警项不许用 `--force` 绕成交付；`forced:true` 产物 `plant_package` 拒绝打包。

### 5.8 渲染分级：快速预览 vs 定稿出图

中间迭代用快速流程，定稿才升高级渲染。**禁止迭代期跑电影级流程**。

| 档 | 用途 | 引擎 / 参数 | 禁止 |
|---|---|---|---|
| 快速预览（迭代期） | 看冠形 / 枝量 / 叶密度 / 花位，形态对不对 | EEVEE（不加 `--cinematic`）；≤64 spp；≤1400px；单视角；材质灯默认 | Cycles、分区材质、景深、AgX 高样本、2048 以上、三点灯逐调 |
| 定稿交付 | 最终整株 / 花簇图 | Cycles + Metal；128–192 spp；2048；三点灯 / 按需景深；`--cinematic` | 同一物种迭代期反复跑定稿档 |

- 迭代预算（docs/197 §11.5）：单器官 ≤3 次重渲；第 4 次先报「本次预算 + 目的 + 阈值」等批准。
- 渲前写一行假设：假设 / 预期闭式值 / 阈值 / 单次成本 / 不达标改什么；写不出不许渲。
- 快速渲染口径：`plant_view.sh` / `plant_render_quad.py` 不加 `--cinematic`；要静态图才加 `--render`。

---

## 6. 交付清单

| 项 | 口径 |
|---|---|
| preset | `presets/<slug>.json`，三闸全过，`_readme` 带出处 |
| 模型 | mesh 线 PLY（顶点色米制）；quad 线 OBJ + MTL + 贴图 + GLB（COLOR_0 顶点色 + UV + 内嵌贴图） |
| 渲染图 | 整株 / 花簇用中性灰底 `#ececec`；单朵花 / 花瓣 / 单片叶特写用纯黑底 `#000000`，去花梗 / 茎，标签白字 |
| GLB 预览 | 局域网链接 + ≥1 张截图（§3.7）；原版与减面版各一条，注明三角 / 顶点 / MB |
| 卡提示词 | AI 生图得到的叶 / 花 α 卡，提示词必须与产物同目录落盘（`_card_prompts.json` / `.md`），缺文件 = 产物不完整 |
| 数字摘要 | 叶 / 花 / 花序 / 高 / 顶点 / 面数，标注入口 + `leaf_lod` + seed；跨入口数字不可比（口径矩阵见 `docs/153 §6`） |
| 打包上架 | `tools/plant_package.py --stage all`（TurboSquid 风格包，`docs/141`）；填草稿 `docs/142`。`forced: true` 产物拒绝打包 |

---

## 7. 退回 LLM 路口与已知待拍板项

### 7.1 四个 needs_llm 路口（退出码 4）

`plant_chain` 全链只在这四处吐人工路口，其余全是代码：

| 路口 | 为什么代码判不了 | 该做什么 |
|---|---|---|
| 调研卡不存在 / `research_lint` 不过 | 数值与出处靠调研判断 | 补调研卡 |
| 分类链缺手工节点 / 约束违规 | 哪些性状入库、取何枚举靠植物学调研 | `taxonomy_add.py` 补节点 → `taxonomy_compose --verify` 对回 preset |
| 没有对应科的配方 | 从同构科复制骨架 = 结构决策 | 建配方 |
| 闸连跑 3 轮仍红 | 冲突规则 / 形态偏差属物种级判断 | 人工裁决或退回换物种 |
| 色相带含糊（多段 `flower_hue_deg` 且无 S/L） | 配色是审美判断 | 人给色相带 |

处理方式固定：按 `needs_llm[].next_cmd` 做完那一件事 → **重跑同一条命令**；不要因为退出码 4 另起一套流程。

### 7.2 存量债（不属本轮范围，勿擅自放宽判据）

- 11 份存量 preset 卡合法性：主因 flower 段 geometry 键写到顶层（§5.4）；修它要决定移入 flower 段还是删除，会动多个物种渲染路径。
- `plant_habit` 迁移（preset 新增 habit 键 + 引擎接线 + `docs/00 §15` 变更流程）待立项。

### 7.3 三条待拍板冲突判据（未擅动，铁律 7）

| 规则 | 判据 | 存疑点 |
|---|---|---|
| C08-leaf-curvature | `leaf.curvature_deg ≥ 8` 即判勺状叶 | `docs/20` 记蕨 / 棕榈合法域 40–90°；全库 43 份命中 |
| C05-filament-hidden | 花丝 ≤16mm 且花长 ≥15mm 判「雄蕊看不见」 | 花丝短于花冠是多数物种常态（包在冠内），非缺陷 |
| C10-umbel-count | 伞形 / 伞房花序朵数 ≥8 即冲突 | 伞形科单序几十朵是常态 |

判据带只允许收窄、不允许迁就数据放宽；改动须单独 `RATCHET: <理由>` 提交，记录进 `schemas/_gate_ratchet.json`。

---

## 8. 命令速查（整段可复制）

```bash
PY=/opt/homebrew/bin/python3
NAME=<preset>
SCI="<学名>"

# 0 分类落位
$PY tools/taxonomy_resolve.py "$SCI"
$PY tools/trait_lint.py
$PY tools/taxonomy_compose.py --species "$SCI" --verify "$NAME"

# 1 调研卡（唯一需要 LLM）
$PY tools/research_contract.py --preset "$NAME" --with-landing --with-dimensions --wiring-template
$PY tools/research_lint.py --research presets/_research/<slug>.json --preset "$NAME"
$PY tools/research_sheet.py presets/"$NAME".json --audit

# 2 配方骨架
$PY tools/plant_recipe.py --list --full
$PY tools/plant_recipe.py --family <科> --out "$NAME" --set display_name_cn=...

# 2.6 低模变体
$PY tools/lowpoly_variant.py "$NAME" --apply

# 3–6 生产（含 ⓪ 预检 / ① 四闸 / ①.5 规模）
$PY tools/plant_chain.py "$NAME" --deliver --decimate 0.25

# 7 验收 / 8 GLB 预览
./tools/glb_preview.sh url exports/<目录>/<文件>.glb
$PY tools/plant_measure.py "$NAME" --leaf-lod 12

# 单独手跑（不经过 plant_chain 时）
$PY tools/plant_precheck.py "$NAME"
$PY tools/plant_check_all.py "$NAME" --no-shape
```
