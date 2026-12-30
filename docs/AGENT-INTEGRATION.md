# Agent 接入指南（AGENT-INTEGRATION）

面向任何要接入本仓库的 Agent（豆包 / DSH / 其他 CLI or headless agent）。
读完这一份，你就知道：读什么、跑什么、通过什么接口拿结果、交什么、不能做什么。

---

## 1. 接入前必读（按顺序）

| 顺序 | 文件 | 为什么 |
|---|---|---|
| 1 | `AGENTS.md` | 许愿式出图模式的作业规则：只做三步、禁止清单、输出纪律 |
| 2 | `docs/240-preview-first-production-prompt.md` | 所有新建 / 改形的默认流程：P1 2D → P2 轻量 3D → 用户确认 → P3 正式 |
| 3 | `docs/236-creature-forge.md` | 造物线：造物卡字段、六个签名轴、规则 R1–R15、编译产物 |
| 4 | `GUIDE.md` | 工作台、命令行速查、常见坑 |
| 需要时 | `docs/212` / `docs/195` / `docs/235` / `docs/130` | 物种线正式生产、流程路线图、快速 SOP、参数手册 |

---

## 2. 运行环境与前置

- 仓库根目录即工作目录；Python 需带 `numpy`、`pillow`（`PY` 代表该解释器）。
- 工作台由 `tools/web_preview_server.py` 提供，只用标准库，启动：`PY tools/preview.sh 8770`（或 `PY tools/web_preview_server.py --port 8770`）。
- 所有 Agent 可用的能力都收敛在四个接入面上，**不要绕过它们自写生成逻辑**：

| 面 | 入口 | 用途 |
|---|---|---|
| A. 文件契约 | `presets/*.json`、`schemas/*.json` | 唯一事实源与校验规则 |
| B. 命令行 | `tools/*.py` | 编译、闸门、预览、导出 |
| C. HTTP 服务 | `http://127.0.0.1:8770/api/*` | 实时取网格 / 读参数 / 落盘截图 |
| D. 浏览器钩子 | `window.__studio`（`web/plant-studio.html`） | 等工作台就绪、取帧、读/改视图状态 |
| E. Python 导入 | `import engine.*`、`import tools.plant_recipe` | 需要直接调引擎函数时 |

---

## 3. 接入面 B：命令行（主路径）

### 3.1 造物线三步

```bash
# ① 写卡：presets/_forge/<batch>.json（JSON 数据，不是代码）
# ② 编译 + 落盘 + 规则 R1–R15
PY tools/creature_forge.py presets/_forge/<batch>.json --force --no-gates
# ③ 到工作台取帧（见 §5），上传交付
```

- 造物卡最小字段：`batch` + `creatures[]`，每条含 `slug`（`^[a-z][a-z0-9_]{2,47}$`）、`name_cn`、`recipe`、`life_form`、`seed`、`concept`、`signature_intent`、`signature`（≥3 轴 × 每轴 ≥2 键）、`overrides`（可选）、`notes`（可选）。
- 产物：`presets/<slug>.json` + `presets/_forge/<slug>.report.json`（`creatures[].{ok, findings, counts, metrics, gates, files, studio_url}`）。
- 退出码：`0` 全部通过 ｜ `1` 有造物 fail ｜ `2` 输入或契约加载失败（硬错误，不降级）。
- 其它开关：`--dry-run`（只校验不落盘）、`--json`（stdout 机读报告）、去掉 `--no-gates` 会跑三闸子进程（`plant_check` / `plant_precheck` / `plant_measure`）。
- 机读报告字段以 `--json` 输出为准；`stats.ok_total` 判总体通过。

### 3.2 常用命令

| 目的 | 命令 |
|---|---|
| 列配方 | `PY tools/plant_recipe.py --list` |
| 看配方全文 | `PY tools/plant_recipe.py --family <recipe>` |
| 2D 形态预览（P1） | `PY tools/plant_shape_preview.py <preset> --out exports/shots/shape_<preset>.png` |
| 静态预检 | `PY tools/plant_precheck.py <preset>` |
| 四闸 + 预算 | `PY tools/plant_check_all.py <preset>` |
| 规模测量 | `PY tools/plant_measure.py <preset> --leaf-lod 12` |
| 正式生产 + 验收 | `PY tools/plant_chain.py <preset> --deliver --decimate 0.25` |
| quad / 低模导出 | `PY tools/plant_export_quad.py <preset>` |
| 重建参数契约 | `PY tools/creature_contract.py`（`--check` 校验是否过期） |
| preset 版本快照 | `PY tools/preset_snapshot.py <slug> --tag <tag> --note "..."` |

---

## 4. 接入面 C：HTTP 服务（默认 `127.0.0.1:8770`）

所有接口都在 `tools/web_preview_server.py` 的 `do_GET` / `do_POST` 里；参数用 query string 或 JSON body。

### 4.1 读

| 接口 | 说明 |
|---|---|
| `GET /api/presets` | 列出可用 preset（过滤 `_` 开头）：`{count, presets:[{name, leaf_mode, flower_workflow, variant, mtime, has_produce}]}` |
| `GET /api/schema` | 参数元表（名称 / 范围 / 默认值 / 类型） |
| `GET /api/schema-flower` | 花部参数元表 |
| `GET /api/preset-values?preset=<slug>` | 该 preset 的当前取值 |
| `GET /api/parts?preset=<slug>` | 拆分好的器官部件 |
| `GET /api/artifacts?preset=<slug>` | 该 preset 已有产物 |
| `GET /api/whorl-plan?...` | 轮数 / 花瓣规划 |
| `GET /api/plant-preview?preset=<slug>&plantLeaf=lite` | **整株轻量预览网格**（低模管 + 叶 α 卡，`preview_only`，冷启约 2–3 秒） |
| `GET /api/plant?preset=<slug>` | 整株完整装配网格（重，几分钟级，只用于核对） |
| `GET /api/flower?preset=` `…/flower-full` `…/inflorescence` `…/leaf` `…/stem` `…/petal` | 单图层网格 JSON |
| `GET /api/view?preset=<slug>` | 工作台视图状态 |

返回体是二进制打包网格 JSON（`positions` / `normals` / `groups` 等分块，`/api/*` 网格走 `_send_mesh`）。

### 4.2 写

| 接口 | 说明 |
|---|---|
| `POST /api/shot` | 页面内截图落盘：body `{preset, layer, dataUrl, w?, h?, wire?}` → `{path, bytes}`（路径在 `exports/shots/` 下） |
| `POST /api/preset-save` | 保存参数到 `presets/<slug>.json`（冲突返回 409） |
| `POST /api/save-preset` | 另存 preset |
| `POST /api/export-glb` / `…/export-ply` / `…/export-instances` | 导出网格 |
| `POST /api/produce-start` + `GET /api/produce-status` | 触发并轮询正式生产（重，仅 P3） |

---

## 5. 接入面 D：浏览器钩子与取帧

工作台是单页应用，状态全在 hash 里：`web/plant-studio.html#layer=<flower|infl|stem|leaf|plant>&preset=<slug>`（**只认 hash，不认 `?preset=`**）。

自动化（Playwright / Puppeteer / CDP 均可）最小流程：

```js
// 1. 打开深链（例：整株图层）
await page.goto("http://127.0.0.1:8770/plant-studio.html#layer=plant&preset=my_slug");
// 2. 等首帧就绪（WebGL 出帧前截图会拿到空白）
await page.waitForFunction(() => window.__studio && window.__studio.V3 && window.__studio.V3.ok);
await page.waitForTimeout(800);
// 3. 页面内取帧：canvas.toDataURL → POST /api/shot → 服务端落盘 exports/shots/
const r = await page.evaluate(() => window.__studio.snapShot({ w: 900, h: 1100 }));
// r = { path: "exports/shots/<slug>_<layer>_<time>.png", bytes: 123456 }
```

- `window.__studio` 暴露 `{ V3, S, render(), requestDraw(), snapShot(extra) }`；`V3.ok` 表示 three 渲染器已就绪。
- `snapShot` 可选参数：`w` / `h`（与窗口解耦的出图尺寸）、`wire: true`（线框）、`layer`（默认取当前图层）。
- **不要用系统截屏**：会截到别的窗口，比例随窗口变。
- 单件特写底黑 `#000000`、整株底中性灰 `#ececec`（可在 `theme=` / `clip=` hash 参数与面板里切换）。
- 没有浏览器环境时，也可以只取网格：`/api/plant-preview`（2D 图用 `plant_shape_preview.py`）。

---

## 6. 接入面 E：Python 导入

```python
import sys, json, pathlib
ROOT = pathlib.Path("/path/to/plant-param-system")
sys.path.insert(0, str(ROOT))

import tools.plant_recipe as R
recipes = R.load_recipes()                         # 26 个科配方
# 编译、校验 → 统一走 CLI（creature_forge），不要在 agent 里复刻 R1–R15

from engine.qa.preset_schema_check import check_preset_file
from engine.qa import preset_conflict_check as C
```

约定：造物 / 校验 **一律走 `creature_forge.py` 子进程或 `--json` 报告**，因为规则层（R1–R15）只在 forge 里维护；Python 导入只用于读数据或引擎单测。

---

## 7. 约束（违反会被闸拦或产出作废）

1. **只写契约里 `wired: true` 的键**；死键（`dead_known_gap`）写了就报 error，契约以 `schemas/_creature_param_contract.json` 为准，不以 `docs/130` 手抄值为准。
2. **签名硬门槛**（R12–R15）：缺 `signature` / 轴数 <3 / 某轴键数 <2 → error；签名键非默认率 <0.80 → error；同配方骨架距离 <0.15 → error；批内最小距离 <0.15（任一对 <0.08 视为换色号）→ error。
3. **morph 类参数写字符串**（`"0.5"`），写裸数字报 R4。
4. **结构键来自配方**，不在卡里自造；要新拓扑就在 `schemas/_preset_recipes.json` 加配方（需用户同意）。
5. **不改** `engine/`、`tools/*.py`、`schemas/`、`web/`；需要改先报「文件:函数 + 验收句」，得到用户一句“可以”再动。
6. **不得沉默落默认值**：观感相关的高显著键必须显式写进 `signature`；守恒派生交给 R7。
7. **禁止一上来跑重链路**：P1 / P2 未确认前不跑 `plant_produce.py`、`plant_chain.py --deliver`、`/api/plant`、浏览器整株全量取帧。
8. **预览不是交付**：2D PNG 与轻量预览必须标 `preview_only`，不得写进 produce.json / 交付清单。
9. **一轮一件、一次成稿**：同一条命令连续 2 次无新结论就停下，输出「现象 + 已排除的假设 + 最小所需信息」。
10. **输出纪律**：一条回复 = 一张图 + 一句结论；有缺陷直说；不复述参数表。

---

## 8. 标准作业流程（Agent 侧算法）

```
输入：用户一句话需求（或物种名 / preset 名）
1. 读 AGENTS.md + docs/240（若未读）
2. 判断路线：
   · 虚构 / 许愿 → 造物线：选 recipe → 写 presets/_forge/luck-NNN.json
       → PY tools/creature_forge.py <brief> --force --no-gates --json
       → 读 report：ok? 不 ok 按 findings 改卡重编（只改卡，不改规则）
   · 真实物种 → 物种线：docs/235 的 8 步（默认先 P1/P2 预览）
3. 起服务（若未起）：PY tools/preview.sh 8770
4. 取帧：打开 #layer=plant&preset=<slug> → 等 V3.ok → __studio.snapShot({w:900,h:1100})
5. 上传 exports/shots/<file>.png → 交付「图 + 关键数字 + 一句询问」
6. 用户提修改意见 → 直接改卡数值 → 重编 → 重新取帧（循环），不改引擎
```

失败排查顺序：先看 `report.json` 的 `findings[].id/severity/msg` → 对应 `docs/236` §5 表格；契约问题跑 `creature_contract.py --check`；服务问题看启动日志与 `curl /api/presets`。

---

## 9. 最小自检清单（接入方首次跑通）

- [ ] `PY tools/creature_forge.py presets/_forge/luck-b04.json --dry-run --no-gates --json` 返回 `stats.ok == 1`
- [ ] `PY tools/preview.sh 8770` 启动后 `curl -s http://127.0.0.1:8770/api/presets` 返回 JSON 且 `count > 0`
- [ ] `curl -s "http://127.0.0.1:8770/api/plant-preview?preset=acer_pictum&plantLeaf=lite"` 返回网格（HTTP 200，约 2 MB）
- [ ] 浏览器打开 `http://127.0.0.1:8770/plant-studio.html#layer=plant&preset=acer_pictum`，`window.__studio.V3.ok === true`
- [ ] `__studio.snapShot({w:900,h:1100})` 返回 `{path, bytes}` 且 `exports/shots/` 下文件非空