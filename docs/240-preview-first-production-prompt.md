# 240 · 预览先行生产流程 Prompt（2D 形态 → 轻量 3D → 正式资产）

> 日期：2026-12-22
> 定位：**所有新建 / 修改植物资产的默认前置流程提示词**。先秒级确认形态，再十秒级确认真 3D 体量/观感，用户确认后才进入正式生产、验收与交付。
> 与 `docs/212-production-prompt.md` 的关系：Phase A/B 的调研与参数取证、Phase C/D 的正式生产/验收/交付判据仍以 `docs/212` 为准；本文只规定“预览先行”的默认顺序与阶段闸。两者冲突时，**预览先行的顺序以本文为准，正式交付的质量门禁以 212 为准**；本文不替代 212。

---

## 0. 一句话原则

**先快后重：先看形态，再看 3D，最后才做正式资产。**

```
P0 参数就绪
   ↓
P1 2D 快速形态预览（秒级，只看构形）
   ↓ 用户确认形态
P2 轻量 3D 预览（十秒级，真实低模网格 + Alpha 针叶插片，只看 3D 体量/观感）
   ↓ 用户确认 3D 效果
P3 正式 3D 生产 → 正式验收 → 正式交付
```

---

## 1. 铁律

1. **禁止一上来就跑重流程。** P1 / P2 未确认前，不得执行 `plant_produce.py`、`plant_chain.py --deliver`、`plant_export.py`、`/api/plant` 全量网格、浏览器取帧等正式生产链路。
2. **预览阶段不跑正式闸。** P1 / P2 不跑 precheck、四闸、合规、`mesh_budget_check`、`verify_metrics`、交付守卫；这些只在 P3 执行。
3. **预览不是交付。** 2D PNG 和轻量 `*_preview.glb` 是预览产物，必须在回复里标 `preview_only`；不得写入正式 `produce.json` / delivery manifest，不得冒充正式资产。
4. **每阶段都要用户确认。** 输出图/链接后停下来等确认；用户没确认不得自动进入下一阶段。用户否决就留在当前阶段迭代。
5. **交付从简。** 用户只要图片或可直接打开的成品，不打包 zip；预览图、GLB、正式成图生成立即交付。
6. **改引擎仍守 212 铁律 7。** 要改 `engine/`、`tools/`、`db/`，先报「文件:函数 + 验收句」，得到用户一句“可以”再动。

---

## 2. 阶段与时间预算

| 阶段 | 目标 | 入口 / 实现 | 单轮成本基线 | 通过闸 |
|---|---|---|---|---|
| P0 | 参数可读、preset 合法来源 | 已有 preset 直接读；新物种仍按 212 Phase A/B 产出 preset | 秒级 | preset 可加载 |
| P1 | 判断整树构形 | `tools/plant_shape_preview.py` | 约 1–3 秒/张 | 用户确认 2D 形态 |
| P2 | 判断真实 3D 体量/观感 | 同一骨架 → 低模管网格 + 针叶 Alpha 插片 → Blender EEVEE | 约 6–10 秒/轮 | 用户确认 3D 效果 |
| P3 | 正式可交付资产 | `tools/plant_chain.py <preset> --deliver --decimate 0.25`（按 212 分流） | 分钟级，仅一次 | 212 正式验收全过 |

- 同一命令连续 2 次无新结论 ⇒ 停止在当前阶段，输出「现象 + 已排除的假设 + 最小所需信息」。
- 只有用户明确说“跳过预览、直接正式生产”才可跳过 P1/P2；在交付记录里写明本次豁免。

---

## 3. P1 · 2D 快速形态预览（秒级）

### 3.1 命令

```bash
PY=/opt/homebrew/bin/python3
$PY tools/plant_shape_preview.py <preset> --out exports/shots/shape_<preset>.png
```

常用选项（按需，不要每轮乱改）：

```bash
--leaf-style auto|needle|blade     # auto：linear/针形 + 锥形冠自动走 needle
--leaf-cards 3600                  # needle 默认 3600；blade 默认 8000
--calib-rounds 2                   # 预览用 1–2 轮包络反解
--no-leaves                        # 只看枝干骨架
--az 28 --el 8 --width 900 --height 1100
```

输出：PNG + stdout 单行 JSON，关注 `branches`、`branch_orders`、`leaf_stations`、`leaf_est`、`height_mm`、`crown_mm`、`crown_ratio`、`timings_ms`。

### 3.2 它实际做了什么（写清楚，避免误解为真 3D 资产）

- **参数**：复用 `tools/web_preview_server.py` 的 `_load_preset` / `_apply_stem` / `_apply_leaf`，与正式链路同一份 preset。
- **骨架**：调用 `engine/stem/stem.py` 的 `_build_branch_system_once` + 冠形包络反解；轻量模式只在运行时把 `_sweep`、`_adaptive_arc`、`_surface_displace`、`_vertex_channels`、`_add_branch_collars`、`_strip_faces_inside_trunk`、`_post_clean_stem`、`merge`、`weld_meshes_batch`、`flex_*` 换成轻量/空操作，保留枝干中心线的 3D 位置、切线、半径。
- **叶**：不生成真实叶网格，只按叶站规则采样位置；针叶是 2D 短枝轴 + 两列斜展针 + 顶端针扇代理，阔叶是菱形代理。
- **画法**：numpy + PIL 的 3/4 正交投影（默认 az=28°、el=8°、SSAA=2、中性灰 `#ececec`）。**不是 Three.js / WebGL，也不是正式 3D 视窗。**
- **耗时基线**：骨架约 1–2 秒，绘制约 0.4 秒；单轮 1–3 秒。

### 3.3 本阶段看什么 / 不看什么

- **看**：整树轮廓与冠形、冠/高比、主干轴线、各级枝层级与数量、外围过长枝、主干基部与梢端粗细、一级/二级枝径层级、针叶/阔叶代理风格、叶团覆盖与密度。
- **不看**：真实实体网格质量、UV/材质/灯光、真实 3D 体积、穿插碰撞、正式验收数字。
- 2D 图里的圆帽、椭圆基部、纯线条针叶都是 2D 绘制代理；看到异常先查预览器画法，不要误判成引擎网格问题。

### 3.4 调参顺序（一轮只动一类）

1. **叶风格**：针叶用 `needle` 代理还是 `blade`；针叶不要用单片菱形宽叶冒充。
2. **冠形 / 分枝包络**：树高、冠幅、锥形、外围过长二级枝。
   - `crown_mode=envelope` 下，`sub_branch_length_ratio` 会被包络 floor 拉回，改小无效；
   - `branch_spacing_mm` / `branch_order` 是粗杠杆，容易把树削空；
   - 二级枝只应被包络截短，不应被反向拉长（`engine/stem/stem.py::_build_branch_system_once` 对 `order>=2` 现在只做 `min(length, room)`）。
3. **主干梢径 / 二级枝粗细**：`stem.diameter_tip`、`branch_diameter_order_taper`、`min_branch_diameter_mm`；二级枝收不细时先查 `min_branch_diameter_ratio` 比例下限是否把直径夹住。
4. **叶密度 / 叶站**：`leaf_density_per_length`、`leaf_max_stations`、`leaf_min_order`。
5. **颜色**：2D 预览颜色只是示意，不在这一步调正式材质。

### 3.5 输出与通过闸

交付给用户：**2D 预览图 + 关键数字（高度 mm / 冠幅 mm / 枝数 / 叶站与估算叶数 / 耗时）+ 本轮改了什么 + 一句明确询问“形态是否确认，可以进 3D 预览吗”**。

通过标准（全部满足并得到用户明确确认）：

- [ ] 整树轮廓和锥形/目标冠形成立，没有明显偏冠或空档；
- [ ] 外围无异常超长枝，一/二级枝层次清楚；
- [ ] 主干基部到梢端收细合理，二级枝粗细可接受；
- [ ] 叶代理风格（尤其针叶簇）看起来对，叶团密度不离谱；
- [ ] 用户说“可以 / 形态对 / 进 3D”。

**未通过 ⇒ 继续只跑 P1 迭代，绝不进 P2/P3。**

---

## 4. P2 · 轻量 3D 预览（真实低模网格，preview_only）

### 4.1 定位

P1 形态确认后，用**同一份 preset、同一套已确认的骨架与叶站**生成真实低模 3D 网格，在 Blender EEVEE 出图并导出预览 GLB。目标是 10 秒内看到真实的 3D 体量、层次、Alpha 针叶和基础材质感觉。

**它是真 3D 网格资产，但不是正式交付资产**：必须标 `preview_only`，不跑正式闸，不进交付清单。

### 4.2 已验证的轻量 3D 规格（基准：`dengguo_tashan_b`）

- **枝干**：按骨架 frame 生成低模实体管，用真实半径；主干 44 环 × 16 边，一级枝 13 环 × 8 边，二级枝 7 环 × 5 边；主干基部平切封口，梢端收细。
- **针叶**：一张 512×512 RGBA 针叶小枝贴图（中轴短枝 + 两列斜展针 + 顶端针扇），每簇 2 个正交交叉四边形；默认 7,000 簇 = 14,000 面片 = 28,000 三角面。
  - 簇长：`leaf_len × 1.55 × proxy_mul`，`proxy_mul = min(2.25, max(1, sqrt(leaf_est / K)))`；
  - 叶站均匀抽样，朝向外展 + 母枝方向 + 轻微向上，黄金角 + 随机扰动；每簇随机 roll 与 0.82–1.24 长度变化。
- **材质与灯光**：树皮用程序化棕色 Noise/ColorRamp + Bump（不依赖外部贴图）；针叶用贴图 Color → Base Color、Alpha → Alpha，EEVEE 透明表面方法设为 Dithered/Hashed；世界背景 `#ececec` 相机射线 + 柔和环境光，三盏 Sun（暖 key / 冷 fill / 暖 rim）。
- **相机与输出**：3/4 视角 `az=28°`、`el≈6°`、78 mm 透视镜头、距离约 5.15 m；分辨率 1100×1400；Blender 5.2 EEVEE 64 spp，Standard 色彩。
- **规模基线**：枝干 85,813 三角 + 针叶 28,000 三角 ≈ 113,813 三角；GLB 内嵌 PNG 贴图约 3.5–3.7 MB。
- **耗时基线**：骨架 + 网格约 2.6 秒，Blender 装配 + 渲染 + 导出 GLB 约 3.3 秒，合计约 6 秒。
- **输出路径**：
  - 渲染图：`exports/shots/<preset>_3d.png`
  - 预览资产：`exports/<preset>_3d_preview.glb`

### 4.3 工具入口说明

- 已验证的 2D 入口：`tools/plant_shape_preview.py`（已落盘）。
- **平台整株预览入口（2026-12-22 已优化）**：`/plant-studio.html#layer=plant&preset=<名>` 的整株页默认 `plantLeaf=lite`，走 `tools/web_preview_server.py` 的 `/api/plant-preview` + `tools/plant_preview_mesh.py`：复用 `plant_shape_preview.py` 的轻量骨架 / 叶站，直接输出低模枝干管 + 叶 α 插片（针叶小枝卡 / 阔叶卡），**不走逐叶真实网格、焊接、89k 分组或正式导出**；输出带 `preview_only=true / preview_mode=light` 标记。
  - 基准（`dengguo_tashan_b`）：冷启约 2.5 秒、响应约 5.3 MB、103,038 顶点 / 113,813 三角 / 2 个分组；只改叶参数的下一轮命中骨架缓存约 0.08 秒，完全同参缓存约 0.03 秒；浏览器整页 ready 约 2.8 秒。
  - 轻量预览只做形态/体量/叶簇密度预览，不装配花；要看逐叶原样或花，平台里手动切「完整装配」（`/api/plant`，重，仅核对用）。
  - 正式交付仍走 P3 的 212/235 链路与全部门禁；平台轻量预览不产出 GLB，不写入交付清单。
- 轻量 3D 预览的独立 CLI **尚未固化到 `tools/`**；2026-12-22 的验证实现是临时脚本，在 `/tmp` 复用 `plant_shape_preview.py` 的 `_load_params / _install_light_stem_mode / _build_light_skeleton / _collect_branch_frames / _collect_leaf_stations` 生成 `geo.npz`，再由 Blender 脚本构网格、渲染并导出 GLB。
- 在固化前，执行者按本节规格在 `/tmp` 生成临时预览，不得把临时脚本当成正式产线；若要新增/修改 `tools/plant_preview_3d.py` 等入口，按 212 铁律 7 先向用户报「文件:函数 + 验收句」并取得“可以”。

### 4.4 本阶段检查什么

- [ ] 3D 树冠体量、层次和深度成立，没有明显穿插/破面/浮空感；
- [ ] 主干基部平切、梢端收细，一级/二级枝径层次对；
- [ ] 针叶簇密度、长度、朝向自然，Alpha 边缘可接受；
- [ ] 树皮/针叶材质只做基础判断，不在这里追求最终质感；
- [ ] 用户明确确认“3D 效果可以 / 按这个正式生产”。

迭代期只调轻量预览层（叶簇数、簇长、叶站抽样、管段环数/边数、树皮颜色、灯光/相机）；**不要为此去跑正式重网格或改引擎代码**。

### 4.5 输出与通过闸

交付给用户：**3D 渲染图 + GLB 预览链接（`./tools/glb_preview.sh url ...`）+ 三角面/顶点/文件大小 + 明确标注 `preview_only` + 与正式产线的差异说明 + 一句“这版 3D 效果是否确认，可以进入正式生产吗”**。

GLB 预览链接必须按 `docs/212` §6 强制口径执行（`glb_preview.sh status/start/url`，同一条回复给链接 + 截图 + 规模）。

**未确认 ⇒ 继续只跑 P2 轻量预览迭代，绝不进 P3。**

---

## 5. P3 · 正式 3D 生产、验收与交付

**触发条件**：P1 形态确认 + P2 3D 效果确认（缺一不可）；或用户明确豁免预览。

1. 回到 `docs/212` / `docs/235` 的正式链路，按 `leaf.leaf_mode` 分流（默认低模变体；`PY tools/plant_chain.py <preset> --deliver --decimate 0.25`）。
2. 恢复全部正式门禁：precheck → 四闸 → 合规 → `plant_measure` / `mesh_budget_check` → 正式生产 → 验收 → 交付守卫。P1/P2 跳过的步骤在这里全部补齐。
3. 正式资产必须由正式产线生成，**不能拿 `*_preview.glb` 直接冒充交付**；若正式版与轻量预览版存在观感差异（例如正式针叶换网格或正式材质不同），交付时明确说明。
4. 交付格式与正式 JSON 按 `docs/212` §8；GLB 链接 + 截图 + 规模数字必须齐全；`preview_only` 文件不混入正式交付清单。

---

## 6. 回复模板（简洁，不写长篇）

### P1 预览回复

> 2D 形态预览（耗时 X 秒）：`[图]`
> 关键数：高 X mm · 冠幅 X mm · 枝数 X（一级 X / 二级 X）· 叶站 X / 估算叶数 X。
> 本轮改动：`参数名` 旧值 → 新值（只写一条主因）。
> 形态是否确认？确认后我再生成轻量 3D 预览。

### P2 3D 预览回复

> 轻量 3D 预览（`preview_only`，生成+渲染约 X 秒）：`[图]`
> GLB 预览：`[链接]`；规模：X 三角 / X 顶点 / X MB。
> 说明：这是同一骨架的低模 3D 预览（低模管 + 针叶 Alpha 插片），不是正式交付资产。
> 3D 效果是否确认？确认后进入正式生产。

### P3 正式交付

按 `docs/212` §8 的 25 行 JSON 输出，并给正式 GLB 链接 + 截图 + 与预览版的差异说明。

---

## 7. 禁止事项与已知坑

- ❌ 一上来跑 `plant_export.py` / `plant_produce.py` / `plant_chain.py` / `/api/plant` 重流程。
  - 旧 `/api/plant` 对该类树返回约 35.8 MB、554,625 顶点、920,521 三角面、3,068 分组，浏览器取帧 75–90 秒；
  - `plant_export.py` 全量生成本轮实测 118.5 秒且触发旧导出器 RLE 字典解码错误，**禁止用作预览轮次**。
- ❌ 把 2D 形态预览 PNG 说成 3D 资产；它只是 3D 骨架的 2D 正交投影图。
- ❌ 把轻量 3D 预览 GLB 写进正式 manifest / 当成最终交付。
- ❌ 在 P1/P2 跑 precheck、四闸、合规、mesh_budget、verify_metrics、交付守卫。
- ❌ 用户没确认就自动从 P1 跳到 P2、或从 P2 跳到 P3。
- ❌ 用大量重复生成来“试”；每轮先写一行假设（改什么参数 / 预期图变化 / 成本秒级），再看图。
- 已知小偏差：轻量骨架包络反解 raw 冠/高比与真实管网格可能差约 0.003–0.004（例：0.5896 vs 0.5858），预览通过不代表正式验收放行；正式版必须重跑正式验收。
- 现有工具里 `plant_shape_preview.py` 是未提交新文件；轻量 3D 临时脚本未固化。后续把它们纳入正式工具链前，按仓库规则先征得用户同意。
