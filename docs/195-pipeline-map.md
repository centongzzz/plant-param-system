# 195・全流程路线图：Phase A → plant\_chain → 交付



* 日期：2026-11-12

* 读者：任何在本仓库作业的 agent（DSH / 豆包 / 其他）

* 定位：**这是唯一一张「从物种名走到交付物」的地图。**

  `docs/155` 是 DSH 的语气与省 token 细则，`docs/173` 是豆包档位与判据纪律，

  `docs/193` 是低模专项。**路线、命令、退出码以本文为准**，三份文档冲突时以本文为准。



***

## 0. 一句话

整条流程只有**一个入口**，前面只有**一件事必须人 / LLM 做**：



```
[人/LLM] 把物种做成一张合格的调研卡
        ↓
[代码]  plant_chain.py <preset> --deliver --decimate 0.25
        ↓
        交付物
```

`plant_chain` 内部已经把 ⓪ 预检 → ① 四闸 → ①.5 规模测量 → 生产 → 验收 全串起来，

**中间没有任何 LLM 判断**（docs/194 的结论：能判的全是代码）。



***

## 1. 七步总览（含耗时与是否需要 LLM）



| # | 步               | 唯一命令                                               | 耗时        | 需要 LLM？                          |
| - | --------------- | -------------------------------------------------- | --------- | -------------------------------- |
| 0 | **分类落位**        | `PY tools/taxonomy_resolve.py "<学名>"`              | 秒级        | **否**。链缺节点才要补（`taxonomy_add.py`） |
| 1 | **Phase A 调研卡** | `research_contract` → 取证 → `research_lint`         | 分钟级       | **是 —— 全流程唯一必需 LLM 的地方**         |
| 2 | **配方骨架**        | `PY tools/plant_recipe.py --family <科>`            | 秒级        | 否。无该科配方时才要建（结构决策）                |
| 3 | **⓪ 静态预检**      | `PY tools/plant_precheck.py <preset>`              | **0.4 s** | 否（已内置进 produce）                  |
| 4 | **① 四闸**        | `PY tools/plant_check_all.py <preset> --no-shape`  | 十几秒       | 否。连跑 3 轮仍红才要判                    |
| 5 | **①.5 规模测量**    | `PY tools/plant_measure.py <preset> --leaf-lod 12` | 秒级       | 否（已内置进 produce）                  |
| 6 | **生产**          | `PY tools/plant_chain.py <preset> --deliver`       | 几分钟       | 否                                |
| 7 | **验收**          | 读 `produce.json` / `.quad.json`                    | 秒级        | 人只看图，代码判数字                       |
| 8 | **预览交付**        | `./tools/glb_preview.sh url <glb>`                  | 秒级        | 否。**只要有 `.glb` 就必须做**（见 §3.7）      |

**step 3 / 5 / 6 是同一个&#x20;**`produce()`**，不是三次独立要做的事。**

单跑 `plant_chain --deliver` 时 3 与 5 自动执行；只有「不经过 plant\_chain 单独出资产」时才手跑。



***

## 2. 两条产线（分流判据：`leaf.leaf_mode`）

> **资产分级**（2026-11-25 起，细则 `docs/219`）：一个物种一次装配出多档产物，链默认 `--tiers t3`。

**新物种默认走低模**（2026-11-12 起，细则 `docs/198`）：调研卡仍取植物学全量真值，
> 低模是 L5 表现层；precheck 阶段由基线 preset 按形态档位（A 木本 / B 草本 / C 无枝草本 / D 秆）
> 确定性派生低模变体 `<slug>_low` / `<slug>_quad_low`，只覆写杠杆 + 节环 + 线路键。
> 档位表、派生规则、工具接口规格见 `docs/198 §3/§4`。



|         | **mesh 线**（默认）                                 | **quad 线**（低模）                                 |
| ------- | ---------------------------------------------- | ---------------------------------------------- |
| 判据      | `leaf.leaf_mode="mesh"` 或不写                    | `leaf.leaf_mode="quad"`                        |
| 贴图      | 无（PLY 顶点色）                                     | 先出物种叶/花黑底图（AI 生图或外部照片）→ α 卡：`PY tools/plant_card_prompt.py <preset> --bake` 链 `plant_leaf_quad.py` |
| 器官产物    | `exports/<preset>.ply`                         | `exports/<preset>_quad/<preset>_quad.obj` + `.mtl` + 贴图；渲染器默认再出 `<name>.glb`（COLOR_0 顶点色 + UV + 内嵌贴图） |
| 生产命令    | `plant_chain --deliver` 内部调 `plant_produce.py` | 内部调 `plant_export_quad.py --leaf-lod 12`（`--leaf-mode` / `--flower-workflow` 可覆盖组合） |
| 出图      | `plant_produce` 自带 hero + cinematic            | `plant_render_quad.py`（经 `blender.sh`；`--no-glb` 关 GLB）         |
| 能否出 PLY | ✅                                              | ❌ 无 UV                                         |
| 规模门禁    | `mesh_budget_check`（模板口径）                      | `plant_measure`**（装配口径）—— 两者不能混用**             |

**叶片与花朵工作流分别判定；整株花朵默认实体低模，禁止高模花进入装配：**

```
leaf.leaf_mode = "quad"      + leaf.quad_tex = <α卡路径>       # 仅叶片 QUAD 时
flower_workflow = "lowpoly"                                      # 默认：实体低模 3D 花
# 或显式选择花卡：
flower_workflow = "quad"     + flower_quad_tex = <α卡路径> + flower_quad_size_mm
```

`quad / lowpoly` 对花朵互斥；显式 `flower_lowpoly=1` 是低模快捷别名并优先于 quad。旧 `mesh` 与缺省在整株自动回落 `lowpoly`。

叶 × 花 2×2 组合矩阵、材质分组（leaf_quad / flower_quad / flower / leaf / stem）、GLB 顶点色口径与实测数字见 `docs/193 §1.0`。

**卡提示词随产物落盘（强制，2026-11-13）**：任何由 AI 生图得到的叶/花 α 卡，其**生图提示词必须与模型产物同目录交付**，不能只留在对话或临时脚本里。

```
<out>/<name>_card_prompts.json   # 机器可读：器官 / 黑底原图 / α 卡 / prompt / 模型 / 尺寸
<out>/<name>_card_prompts.md     # 人读：同样内容，逐器官分节
```

- 生成端：`PY tools/plant_card_prompt.py <preset>` 自动写 `assets/leaf_tex/<slug>_card_prompts.json`（`--bake` 同）。
- 交付端：`plant_export_quad.py` 导出时把该文件复制进 `<out>/`并登记到 manifest 的 `card_prompts` 键；找不到就现场按 preset 重算，缺文件即视为**产物不完整**。
- 提示词自身仍服从 `docs/196`：事实取自调研卡（形态、颜色、枚数），工程取值不写进提示词。

**茎干 bark albedo（可选通道，默认关）**：与叶/花 α 卡独立，挂在 stem sweep 上。`stem.bark_uv_map=true` + `stem.bark_albedo_tex=<四方连续贴图>` 才启用；默认 `false` 走数值 bark，不出 UV。贴图重复倍率不在引擎 UV 烘入，由 Blender 材质 Mapping 节点 Scale 在装配线控制。口径与字段表见 `docs/30 §3.4.2`。


***

## 3. 逐段怎么做

### 3.1 step 0・分类落位

```
PY tools/taxonomy_resolve.py "<学名>"        # 七级链 + 继承 traits + 参数(注册/未注册) + research_gaps
```

**四级入库清单**（目 / 科 / 属 / 种；`class` 被子植物链常缺，显式 null 合规，不卡）：

1. `resolve` 出链后逐一看 `chain[].has_manual_data`；**缺哪级补哪级**，用 `taxonomy_add.py`（先 `--taxon --rank --parent --cn` 建骨架，`--traits-json` 挂 traits/param_map/constraints/engine_gaps）。
2. 只调研它报出来的 `research_gaps`，**上级共性已经自动继承**，不要重复调研。
3. traits 取值对存量节点和引擎 META/词表，枚举不许自造同义词；数值出处落到 `value_source`。

**补完固定跑三条验证（全绿才算落位完成）**：

```
PY tools/trait_lint.py                                  # 0 error
PY tools/taxonomy_resolve.py "<学名>"                   # constraint_violations=[]；四级 has_manual_data=true
PY tools/taxonomy_compose.py --species "<学名>" --verify <preset>   # 骨架层 stem.* 差异 0
```

* 纪律：缺失级显式 null，缺口显式登记（`engine_gaps`），**不静默**。
* 主链 `plant_chain` 三闸前有 taxonomy 前置闸：四级缺任一手工节点、或约束违规 ⇒ 直接 `needs_llm(4)`，`next_cmd` 指向 `taxonomy_add.py` / `taxonomy_compose.py`；只写 preset 不入库 traits 过不去。

### 3.2 step 1・Phase A 调研卡（唯一需要 LLM 的一步）



```
# ① 抽契约（0.4s，一次拿齐「引擎读不读、什么时候读、该科该有哪些维度」）
PY tools/research_contract.py --preset <preset> --with-landing --with-dimensions --wiring-template
# ② 取证（≤3 次抓取：GBIF 核名 → FOC 物种页 → 属页/检索表 → 中文志书）
# ③ 写卡 presets/_research/<学名slug>.json
# ④ 过闸（error 必须清零）
PY tools/research_lint.py --research <卡> --preset <preset>
# ⑤ 调研完成度闸（新物种必跑，见 docs/218 §5.1）：基线占位必须为 0
PY tools/research_sheet.py presets/<preset>.json --audit
```

卡的六类数值：株高、叶长 × 叶宽、节间、花长 / 花径、每序朵数、器官数；

外加生活型、叶序、花序类型、花色、着生模式、全株花数。

**纪律**：



* **无出处不许填数**；志书查不到的建模参量标 `engineering_derived` 并写公式。

* **只借配方键集合，数值必须来自本物种志书**—— 不同物种之间不许抄数值。

* 线索与志书差 >1.5× ⇒ 先判物种是否搞错，只允许「按志书交付 + 标注线索错」或「退回换物种」，**不许折中取值**。

* 必写 `wiring_audit`：每个维度裁决成 `engine_gap`（带 E 编号）/ `not_applicable`（带出处）/ `data_wrong`。

### 3.3 step 2・配方骨架



```
PY tools/plant_recipe.py --list --full                     # 有该科配方吗
PY tools/plant_recipe.py --family <科配方> --out <preset> \
   --set display_name_cn=... --set species_hint=...
```



* **禁手写 preset 结构**。该科没配方 ⇒ 在 `schemas/_preset_recipes.json` 复制同构科骨架改数值。

* 只改数值（尺度 / 色 / 尺寸），**不改结构键**。

### 3.4 step 2.5・quad α 卡生成（仅 quad 线）

mesh 线跳过本步。quad 线的叶/花是 α-cutout 方片，细节交给贴图，出资产前必须先有叶、花两张 RGBA 卡：

```
① PY tools/plant_card_prompt.py <preset>            # 读调研卡+preset，拼叶/花黑底生图提示词 + 打印待存路径
② 按提示词调生图模型，结果存成 assets/leaf_tex/<slug>_leaf_black.png / _flower_black.png
③ PY tools/plant_card_prompt.py <preset> --bake    # 链 plant_leaf_quad 出 <slug>_leaf_rgba.png / _flower_rgba.png + .meta.json
```

口径：

- 黑底 **#000000**、前景满幅、2048² RGB；单片叶/单花序局部特写，去花梗/茎/枝/第二片叶，无水印文字；
- 提示词事实只取自调研卡与 preset（形态·色·朝向）；**几何参数（叶长宽/瓣数/尺寸）归 preset，不从生成图反推**；
- 有大型苞片的物种（如四照花）花卡主体是「苞片 + 中央小花簇」，脚本按 `organ.show_bract` 自动换这套结构表达；
- preset 接卡：`leaf.leaf_mode="quad"` + `leaf.quad_tex`；`flower_workflow="quad"` + `flower_quad_tex` + `flower_quad_size_mm`（§2 成套键）。

### 3.4b step 2.6・低模变体派生（precheck 之前，默认低模）

基线 preset 过静态闸后、生产前，按 `docs/198 §3` 档位派生低模变体：

```
PY tools/lowpoly_variant.py <preset> --apply          # 派生 <preset>_low / _quad_low 并复跑 precheck
```

- 派生只覆写 L5 杠杆 + 节环 + 线路键；植物学数值逐键继承基线，不从低模反推。
- 工具未落地前（规格 `docs/198 §4.3`）：由 agent 按档位表手工写变体，四杠杆 + 成套键配齐后再过 precheck。
- 派生闸口在 `plant_chain.produce()` 的 ⓪ precheck **之前**；对变体而非基线跑预检 / 测量。

### 3.5 step 3–6・一条命令



```
PY tools/plant_chain.py <preset> --deliver --decimate 0.25
```

它内部顺序（**不要自己拆开重排**）：



```
⓪ plant_precheck  0.4s   →  ① 四闸 十几秒  →  ①.5 plant_measure 秒级
      →  生产（按 leaf_mode 分流）  →  验收  →  一份 JSON
```

常用变体：



| 目的                 | 命令                                            |
| ------------------ | --------------------------------------------- |
| 只想看闸过不过（不渲染，约 5 s） | `--no-produce`                                |
| 只打印「卡→差量」推导与一致率    | `--derive-only`                               |
| 允许用推导值覆盖现有 preset  | `--write`                                     |
| 跳过规模测量（排查单点问题时）    | `--skip-measure`                              |
| 多个物种               | `plant_chain.py a b c --json /tmp/chain.json` |

**退出码**：`0` 全链通过 / `2` 闸或生产失败 / `4` **需要 LLM** / `1` 用法错。

### 3.6 step 7・验收



| 硬项   | 判据                                            |
| ---- | --------------------------------------------- |
| 四闸   | 全过（`--no-shape` 时不判形态，形态自检不是交付必需）             |
| 规模   | 三角数 / OBJ 体积在预算内（quad 线以 `plant_measure` 为准）  |
| 产物存在 | manifest 里 `files[].exists` 必须为 true          |
| 交付资格 | `produce.json` 的 `delivery.deliverable: true` |
| 区间一致 | 叶长 / 宽、高、花长、每序朵数落在调研区间                        |

**「闸绿」≠ 形态合格**：多数物种形态自检只有 2/11 真判，报告必须带 `shape_counts` 与 `shape_coverage`。

**中间器官观察机制主次**：主路径用 `docs/201-web-in-loop-flow.md` 的 web 阶段观察点（生成过程中分阶段回来看叶/花/花序，早发现早回退）；`docs/161-agent-operating-procedure.md` 的手工导出阶梯只作「无 web 环境时备用」，不再作为常规步骤。

### 3.7 step 8・GLB 预览交付（强制，所有产线共用）

任何产线只要产出 `.glb`（渲染器装配后自动写同目录），就必须立刻给出局域网预览链接。这是交付的一部分。

```bash
./tools/glb_preview.sh status                    # 服务活着吗
./tools/glb_preview.sh start                     # 没起就起（缺省 8911；端口占则 PORT=8912）
./tools/glb_preview.sh url exports/<目录>/<文件>.glb
# → http://<LAN-IP>:8911/web/glb_preview/index.html?model=../../exports/<目录>/<文件>.glb
```

| 规矩 | 说明 |
|---|---|
| 绑定 | 脚本固定 `--bind 0.0.0.0`，手机/平板可开；别改成 127.0.0.1 |
| 路径 | `model` 相对 `web/glb_preview/`（`../../exports/...`）；GLB 在仓库外就软链进来，**不许换服务根** |
| 多版本 | 原版 + 减面版发多条链接，各注明三角 / 顶点 / 体积 |
| 交付 | 链接 + 至少一张该 GLB 的截图；只发截图不给链接 = 未交付 |
| 禁止 | 不要另起 `http.server`、不要为单个产物改前端 |

页面已内建：材质名 `floor` 网格自动隐藏且不计入包围盒；缺 NORMAL 自动 `computeVertexNormals`；quad 卡 `alphaMode=BLEND` 降级为 `alphaTest=0.45`；包围盒按米显示；支持拖放本地 `.glb` 不经服务器查看。

参数：`?model=` `?mode=tex|plain|wire` `?bg=#ececec|#2b2b2b|#ffffff|#000000` `?spin=1`。

无头验证（本机 Chrome 软渲染，fps 显示 0 属正常）：

```bash
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --no-sandbox \
  --enable-webgl --enable-unsafe-swiftshader --window-size=1500,950 --virtual-time-budget=40000 \
  --screenshot=/tmp/<名字>.png "http://127.0.0.1:8911/web/glb_preview/index.html?model=../../exports/..."
```

截图 >5 MiB 先 `sips -Z 1100` 落到 `/tmp` 再 Read。

植物 quad 资产另有 `web/quad_viewer/index.html`（8910，读 manifest 显示 quad 线路读数与 α 卡缩略），与本页并存。



***

## 4. 交接点：什么时候必须回到 LLM（退出码 4）

`plant_chain` 全链只在这四个路口吐 `needs_llm`，其余全是代码：



| 路口                        | 为什么代码判不了                             | 该做什么       |
| ------------------------- | ------------------------------------ | ---------- |
| 卡不存在 / `research_lint` 不过 | 数值与出处要靠调研判断                          | 补调研卡       |
| 分类链缺目/科/属/种手工节点，或约束违规 | 哪些性状入库、取何枚举值要靠植物学调研（代码只判缺不缺） | `taxonomy_add.py` 补节点 / `taxonomy_compose --verify` 对回 preset |
| 没有对应科的配方                  | 从同构科复制骨架 = 结构决策                      | 建配方        |
| 闸连跑 3 轮仍红                 | 冲突规则 C01–C19 / 形态偏差属物种级判断            | 人工裁决或退回换物种 |
| 色相带含糊                     | 多段 `flower_hue_deg` 且无 S/L ⇒ 配色是审美判断 | 人给色相带      |

**处理方式固定**：`needs_llm[].next_cmd` 指出的那一件事 → 做完 → **重跑同一条命令**。

不要因为退出码 4 就自己另起一套流程。



***

## 5. 最容易漏的（都实测踩过）

> 低模专项踩雷与档位表见 `docs/198 §1`（配方高模基线 / precheck 只诊断不产出 / 杠杆无分级 / 节环别动全局 coef）。





1. **跳过 ⓪ 预检**：`flower_workflow` 漏写时花静默走实体网格，

   单朵 75,938 三角、280 朵共 **21,329,272 三角 / 820 MB**，

   而 `mesh_budget_check` 同时报「30,747 通过 ✅」—— 门禁绿和资产荒谬可以并存。

2. **quad preset 用 mesh 命令跑**：`plant_produce.py` 对 quad preset 出不了正确产物（无 UV）。

   分流只认 `leaf.leaf_mode`，别凭 preset 名字猜。

3. **把&#x20;**`plant_build.py`**&#x20;当交付**：它只用于快速看形态，只出 mesh、不支持 quad / 减面，**不是交付**。



***

## 6. 命令速查（整段可复制）



```
PY=/opt/homebrew/bin/python3
NAME=<preset>

# 0 分类（目/科/属/种四级入库；缺级用 taxonomy_add.py 补）
$PY tools/taxonomy_resolve.py "<学名>"
$PY tools/trait_lint.py
$PY tools/taxonomy_compose.py --species "<学名>" --verify $NAME   # 骨架层 stem.* 差异 0

# 1 调研卡（唯一需要 LLM 的一步）
$PY tools/research_contract.py --preset $NAME --with-landing --with-dimensions --wiring-template
$PY tools/research_lint.py --research presets/_research/<slug>.json --preset $NAME

# 2 配方
$PY tools/plant_recipe.py --list --full
$PY tools/plant_recipe.py --family <科> --out $NAME --set display_name_cn=...

# 3-6 生产（含 ⓪ 预检 / ① 四闸 / ①.5 规模）
# 2.6 低模变体派生（默认低模；工具落地前按 docs/198 §3 档位手工写变体）
$PY tools/lowpoly_variant.py $NAME --apply

$PY tools/plant_chain.py $NAME --deliver --decimate 0.25

# 7 验收
# 8 预览（强制；出现任何 .glb 后立刻执行，链接贴给用户）
./tools/glb_preview.sh url exports/<目录>/<文件>.glb
$PY engine/qa/mesh_budget_check.py $NAME          # 模板口径
$PY tools/plant_measure.py $NAME --leaf-lod 12    # 装配口径（quad 线以此为准）
```

单独手跑（不经过 plant\_chain 时）：



```
$PY tools/plant_precheck.py $NAME                  # 0.4s 纯静态
$PY tools/plant_measure.py  $NAME --leaf-lod 12    # 秒级闭式估算，不生成模型
$PY tools/plant_check_all.py $NAME --no-shape      # 四闸（禁单独跑 shape_selfcheck，会卡死）
$PY tools/agent_compliance_check.py $NAME          # A–F 六项规范性
$PY tools/trait_lint.py                            # 性状 schema（无参数扫全目录）
```