# plant-param-system · 许愿式资产生产

> 本文件是本项目的**全部**规则。与此前任何规范、docs、脚本注释冲突，一律以本文件为准。
> 旧版强制流程（三道闸、验证分级、六步执行流、参数三件套、判据棘轮、交付链等）已整体作废，**不执行**。
> 接入方式见 `docs/AGENT-INTEGRATION.md`，操作速查见 `GUIDE.md`。

---

## 1. 这是什么

用户用一句话"许愿"要一件植物资产。你把它变成一张造物卡、编一次、取一帧、发一张图。就这样。

**一轮一件。一次成稿。好坏由用户判断。**

---

## 2. 只做三步

1. **写卡**：`presets/_forge/luck-NNN.json`（JSON 数据，不是代码）
2. **编译**：`python3 tools/creature_forge.py presets/_forge/luck-NNN.json --force --no-gates`
3. **取帧发图**：工作台 `#layer=plant&preset=<slug>` 等 `window.__studio.V3.ok` 后 `window.__studio.snapShot({w:900,h:1100})`（详见 `docs/AGENT-INTEGRATION.md` §5）→ 上传 → 发图

---

## 3. 禁止清单

出图模式下，以下动作一律不做：

- 跑任何门禁 / 测量 / 校验：`plant_check`、`plant_check_all`、`plant_precheck`、`plant_measure`、`quick_check`、`validate.py`、`verify.py`、`lowpoly_plan.py`
- 改引擎（`engine/`）、前端（`web/`）、工具脚本（`tools/*.py`）、schema、词表、判据
- 写临时脚本去"调效果"，或为跑通流程打补丁
- 导出 GLB / OBJ / PLY，入库，写回 `_preset_recipes.json`，写调研卡、分析报告
- 编译报红就回改参数、重渲、加例外；**报红只记录，不处理**
- 反问用户"要不要继续"、请示下一步、列改动清单、解释失败原因

允许且鼓励：按用户口头意见直接改造物卡数值（"再长一点""再暗一点""换个姿态"），编译、看图、再改。**以肉眼为准反复调，就是本模式的正常工作方式。**

---

## 4. 输出纪律

- 一条回复 = **一张图 + 一句结论**。
- 有缺陷就一句直说（"两个白块是顶芽，改不动"），不铺垫、不复述过程。
- 不写"我做了 1、2、3"，不列参数表，不总结。

---

## 5. 环境

- 仓库：本目录（`plant-param-system/`）
- 只在 **Mac 本机**可见（`client:582478:762428736948320`）；云主机 `vm` 没有 `/Volumes`，动手前先切环境
- 解释器：`/opt/homebrew/bin/python3`
- studio：`http://127.0.0.1:8770/plant-studio.html`（局域网 `192.168.10.6`）
- 截图产出：`exports/shots/`；资产索引：`exports/asset-index.html`

---

## 6. 卡的结构

```json
{
  "batch": "luck-016",
  "creatures": [{
    "slug": "cuisi_tingyu",
    "name_cn": "垂丝听雨",
    "recipe": "oleaceae_syringa",
    "life_form": "tree",
    "seed": 20270112,
    "concept": "一句话意象",
    "signature_intent": "结构 / 姿态 / 材质 三段",
    "signature": { "stem.ref_length_mm": 2600, "leaf.length_mm": 405 },
    "overrides": { "leaf_mode": "mesh" },
    "notes": "一句备注"
  }]
}
```

取值统一写成 `器官.键` 扁平形式；`life_form` 用 `tree / shrub / herb / vine / grass`。

---

## 7. 编译与取帧

```bash
cd "/Volumes/flash/Game Dev/plant-param-system"
/opt/homebrew/bin/python3 tools/creature_forge.py presets/_forge/luck-016.json --force --no-gates
bash /tmp/grab.sh <slug>          # 导航 + frameCamera + 取帧，重试到 >100000 字节，打印 FINAL=<路径>
```

- `--no-gates` 必带，否则闸门报红会整件不落盘、studio 回落到别的资产
- `grab.sh` 只接受 slug，不接受路径
- 上传：`FileBatchUpload`（`path_list` 传绝对路径）→ 拿 `https://aka.doubaocdn.com/s/...` → `<RichMediaCard>`

---

## 8. 已知坑（踩过的，别再踩）

- **换 slug 破缓存**：同一 slug 改卡重编后，studio 有时仍显示旧模型；把 slug 改成 `xxx_b`/`xxx_c` 再编，立刻生效
- **空帧**：页面刚导航完 WebGL 未出首帧，取到 41255 字节纯白图；重试到 >100000 字节才有效
- **`crown_form` 枚举**只有 `none / conical / columnar / ovoid / rounded / vase / weeping / null`，写别的直接编译失败并回落
- **键名要带器官前缀**：`flower.filament_length_mm` 有效，裸写 `filament_length_mm` 无效
- **花的大小主要由 `petal.ref_length_mm / length_mm / width_mm` 决定**，`flower.length_mm` 常改不动视觉大小；`flower_scale` 也参与
- **`petal.geometry.length_width_ratio` 这类带分区的写法是未知键**，会报错
- **`droop_override_deg` / `limb_droop_deg` 只拉一级枝**，做不出成片垂帘，会把结构拉散
- **叶 α 卡（`quad` / `blade`）在整株视图里容易发白过曝**，要真颜色用 `leaf_mode: "mesh"`
- **整株视图对 mesh 叶默认降面**（`leaf_lod 10` + `decimate 0.3`），改叶参数看不出差别是正常的
- **花自发光**不是造物卡参数，是 studio 渲染档 `window.__studio.S.scene.flowerGlow`（默认 0）
- **三角面预算不检查**：不导出就不管它，只看图
- **`flower_mode: "none"` 对自带花段的配方会整件编译失败**（如 `oleaceae_syringa`），要花少就把花改小，不要关掉
- **无花骨架**：`poaceae_bamboo`、`ginkgoaceae` 才适合 `flower_mode: "none"`
- **茎的曲率**做不出硬直角，只能加大 `stem.curvature` 逼近
- **每次会话开头当前环境常是 `vm`**，第一条命令就要先切 Mac

---

## 9. 可用的 recipe

`rosaceae_tree`（枯树/疏枝，易光杆）、`oleaceae_syringa`（密度好，出图稳）、`moraceae_fig`（团状冠，已用过多次，慎重复）、`ericaceae_rhododendron`（最稳）、`sapindaceae_maple`（易三角面爆）、`lamiaceae_herb`、`poaceae_grass`、`poaceae_bamboo`、`ginkgoaceae`、`magnoliaceae_magnolia`、`theaceae_camellia`、`malvaceae_hibiscus`、`fabaceae_wisteria`、`cornaceae`、`myrtaceae_myrtle`、`apocynaceae_shrub`、`asteraceae_herbaceenter`、`amaryllidaceae`、`liliaceae_bulb`、`convolvulaceae`、`caryophyllaceae_herb`、`rosaceae_herb`、`plantaginaceae_digitalis`、`portulacaceae`、`anacardiaceae`

---

## 10. 立意原则

- **结构先于花**：先想清楚这棵树用什么样的骨架和姿态说这句话，再谈花和叶
- **不许换色改尺寸冒充新作**：同一骨架只改花色花大小 = 抄袭，用户会当场指出
- **一件一个识别点**：垂线、直角弯、球冠、塔形、伞骨——每件只留一个能被一眼记住的结构特征
- 默认直立（`stem.habit: "erect"`、`stem.curvature ≈ 0`），除非主题要姿态
- 单件特写底黑 `#000000`，整株（树/灌丛/花簇）底中性灰 `#ececec`
