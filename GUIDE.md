# 使用指南（GUIDE）

面向使用本仓库的人和 Agent。规则优先级：`AGENTS.md`（出图模式）> `docs/240`（预览先行流程）> 本文。

---

## 1. 环境

| 项 | 要求 |
|---|---|
| Python | 3.11+（本机实测 3.13 / 3.15），依赖 `numpy`、`pillow`；跑 schema 校验另需 `jsonschema` |
| 系统 | macOS / Linux（仓库在 exFAT 上也能用，但原子写文件请用 python / heredoc） |
| 解释器约定 | 文档里 `PY` 指带 numpy 的 python（本机 `/opt/homebrew/bin/python3`） |

Jupyter 不需要；没有 Node 依赖，前端 three.js r169 已 vendored 在 `web/vendor/`。

---

## 2. 启动工作台（plant-studio）

```bash
bash tools/preview.sh 8770          # 等价于 python3 tools/web_preview_server.py --port 8770
```

- 入口：`http://127.0.0.1:8770/`（→ `web/plant-studio.html`）
- 深链：`#layer=<flower|infl|stem|leaf|plant>&preset=<preset名>`，例：`#layer=plant&preset=acer_pictum`
- 图层：花 / 花序 / 茎枝 / 叶片 / 整株；右侧是参数面板，改参数即重算（整株默认走轻量预览 `plantLeaf=lite`）
- 取帧：页面内截图，`await window.__studio.snapShot({w: 900, h: 1100})` → 落盘 `exports/shots/<preset>_<layer>_<时间戳>.png`，返回 `{path, bytes}`；不要用系统截屏
- 保存：面板「保存」走 `/api/preset-save`，写回 `presets/<slug>.json`（同 slug 改动若没生效，换个 slug 或清缓存）

仅查看某个 preset 的整株轻量预览（不启浏览器）：

```bash
curl -s "http://127.0.0.1:8770/api/plant-preview?preset=acer_pictum&plantLeaf=lite" -o /tmp/p.json
```

---

## 3. 造物线（默认路线，许愿式）

**三步**：写卡 → 编译 → 看形/取帧。

### 3.1 写造物卡 `presets/_forge/luck-NNN.json`

```json
{
  "batch": "luck-016",
  "creatures": [{
    "slug": "cuisi_tingyu",
    "name_cn": "垂丝听雨",
    "recipe": "oleaceae_syringa",
    "life_form": "woody",
    "seed": 20270112,
    "concept": "一句话意象",
    "signature_intent": "结构 / 姿态 / 材质 三段",
    "signature": { "stem.ref_length_mm": 2600, "flower.length_mm": 48.8, "leaf.length_mm": 405 },
    "overrides": { "leaf_mode": "mesh" },
    "notes": "一句备注"
  }]
}
```

- `signature`：至少覆盖 3 个签名轴、每轴 ≥2 键（轴定义见 `schemas/_creature_rules.json` → `signature.axes`，人读版见 `docs/236` §3.2）
- 只写契约里 `wired: true` 的键；morph 类数值写成字符串（如 `"0.5"`）
- 键名带器官前缀：`flower.xxx`、`leaf.xxx`、`stem.xxx`、`inflorescence.xxx`、`organ.xxx`
- `life_form`：`herb` 触发草本规则，其余按木本处理（常用 `woody`）
- recipe 取自 `schemas/_preset_recipes.json` 的 26 个科级配方（`PY tools/plant_recipe.py --list`）

### 3.2 编译

```bash
PY tools/creature_forge.py presets/_forge/luck-016.json --force --no-gates
```

- 落盘：`presets/<slug>.json`，同目录出 `<slug>.report.json`（含 findings / 三闸 / studio_url）
- `--dry-run` 只校验不落盘；`--json` 出机读报告；去掉 `--no-gates` 会顺带跑 `plant_check` / `plant_precheck` / `plant_measure`
- 退出码：0 全部通过 / 1 有造物 fail / 2 输入或契约加载失败
- 规则 R1–R15 见 `docs/236` §5；报红只记录不回改参数

### 3.3 看形 & 交付

1. 打开 `http://127.0.0.1:8770/plant-studio.html#preset=<slug>`（`#layer=plant` 看整株）
2. 取帧 → 上传 → 交付「一张图 + 一句结论」
3. 同 slug 重编不生效时把 slug 改成 `xxx_b` 再编（缓存）

---

## 4. 预览先行（所有新建 / 改形任务的默认顺序，`docs/240`）

| 阶段 | 做什么 | 命令 / 入口 | 通过闸 |
|---|---|---|---|
| P1 | 2D 快速形态预览（1–3 秒） | `PY tools/plant_shape_preview.py <preset> --out exports/shots/shape_<preset>.png` | 用户确认形态 |
| P2 | 轻量 3D 预览（低模管 + 叶 α 卡） | 工作台 `/plant-studio.html#layer=plant&preset=<名>` → `/api/plant-preview`（`plantLeaf=lite`） | 用户确认 3D |
| P3 | 正式生产 / 验收 / 交付 | `PY tools/plant_chain.py <preset> --deliver --decimate 0.25` | `docs/212` 全部门禁 |

P1/P2 不跑正式闸、不写 produce.json、回复里标 `preview_only`；用户没确认不得跳下一阶段。

---

## 5. 物种线（真实物种，`docs/195` / `docs/212` / `docs/235`）

```bash
PY tools/taxonomy_resolve.py "<学名>"                 # 分类落位（全量 WFO 需 data/taxonomy/wfo.sqlite）
PY tools/research_contract.py --preset <preset> ...    # 抽调研契约
PY tools/research_sheet.py <preset> --out <dir>        # 生成调研总表（可选）
PY tools/plant_recipe.py --family <recipe>            # 查看配方骨架
PY tools/plant_precheck.py <preset>                    # 静态预检（0.4 s）
PY tools/plant_check_all.py <preset>                   # 四闸 + 预算，一份 JSON
PY tools/plant_measure.py <preset> --leaf-lod 12       # 规模测量
PY tools/plant_chain.py <preset> --deliver --decimate 0.25   # 生产 + 验收（分钟级）
bash tools/glb_preview.sh start && bash tools/glb_preview.sh url exports/<x>.glb   # GLB 预览链接
```

配方维护（改 schema / 配方表后）：

```bash
PY tools/creature_contract.py            # 重建参数契约（--check 校验是否过期）
PY tools/fill_preset_recipes.py          # 补全配方骨架
PY tools/gen_family_param_modes.py       # 重建科属众数表
PY tools/gen_param_semantics.py          # 重建参数语义表
PY tools/preset_snapshot.py <slug> --tag v2 --note "..."   # preset 版本快照
```

---

## 6. 关键文件速查

| 文件 | 作用 |
|---|---|
| `schemas/_creature_param_contract.json` | 参数菜单（type / min / max / enum / default / wired） |
| `schemas/_creature_rules.json` | 造物规则 R1–R15、签名轴、生活型、预算 |
| `schemas/_preset_recipes.json` | 26 个科级配方骨架（只定拓扑） |
| `schemas/_param_semantics.json` | 340 参数的语义分组（调什么语义 → 动哪些键） |
| `schemas/*.schema.json`、`schemas/enums/` | 器官级 JSON Schema 与枚举词表 |
| `docs/130-web-parameter-manual.md` | 人读参数手册（可能滞后，以契约为准） |
| `presets/<slug>.json` | 唯一事实源（代码 / 面板 / 图片都不是） |
| `exports/` | 取帧、导出、报告（不入库） |

---

## 7. 常见坑

- **换 slug 破缓存**：同 slug 重编后工作台可能仍旧模型 → 改 `xxx_b` / `xxx_c`
- **空帧**：页面刚导航完 WebGL 未出首帧，取到纯白图 → 等 `window.__studio.V3.ok` 为真再截
- **叶 α 卡发白**：整株视图里 `quad` / `blade` 叶容易过曝；要真颜色用 `leaf_mode: "mesh"`
- **整株视图降面**：mesh 叶默认 `leaf_lod 10` + `decimate 0.3`，改叶参数看不出差别属正常
- **`crown_form` 枚举**只有 `none / conical / columnar / ovoid / rounded / vase / weeping / null`
- **`flower_mode: "none"`** 只适合无花骨架（`poaceae_bamboo`、`ginkgoaceae`），自带花段的配方会编译失败
- **花的大小**主要由 `petal.ref_length_mm / length_mm / width_mm` 和 `flower_scale` 决定，`flower.length_mm` 常改不动视觉大小
- **`droop_override_deg` / `limb_droop_deg`** 只拉一级枝，做不出成片垂帘
- **`petal.geometry.length_width_ratio`** 这类带分区的写法是未知键，会报错
- **HTML 不要用 `?preset=`**：`plant-studio.html` 只认 hash `#layer=…&preset=…`
- **没有 `data/taxonomy/wfo.sqlite`** 时 `taxonomy_resolve` 回退到手工 17 节点
- **`assets/` 不在仓库里**：贴图相关材质回落到程序化默认