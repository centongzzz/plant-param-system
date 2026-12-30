# 植物参数化模板体系 · 器官分类体系（Organ Taxonomy）v1.0

> **文档编号**：`plant-param-system/docs/01-organ-taxonomy.md`
> **定位**：TF1 总纲的配套文档。`00-meta-conventions.md` 定义"怎么写参数"，本文定义"写哪些器官、用哪些词"。
> **核心职责**：
> 1. 器官分类树 + **code 全表**（全项目主键式标识）；
> 2. 每个器官的建模可行性评级 + 黑名单；
> 3. 器官间装配关系；
> 4. 花部细分的明确结论；
> 5. **术语映射表**（≥60 条）——全项目枚举词表的语义来源。
> **状态**：v1.0 · 冻结基线。

---

## 目录

- §1 器官建模的基本立场
- §2 器官分类树与 code 全表
- §3 各器官建模可行性评级表
- §4 花部细分：瓣片类（lamina）统一 vs 分类保留
- §5 器官间的装配关系
- §6 果实与种子的细分约定
- §7 整株与花序的约定
- §8 术语映射表（全项目枚举词表的语义来源）
- §9 枚举词表导出（供 TF3 / TF4）
- §10 与既有 petal v0.4 的术语对齐
- 附录 A 器官 code 速查卡
- 附录 B 下游使用指引

---

## 1. 器官建模的基本立场

### 1.1 三条判定标准（决定一个器官能不能进模板体系）

**结论：一个器官要成为模板体系的一等公民，必须同时满足三条。**

| 编号 | 标准 | 判定问题 | 不满足时的处置 |
|---|---|---|---|
| **C1 可剥离性** | 该器官能否在标本 / 活体上**单独分离并平铺**，形成一个自足的 2D 单元？ | "单片剥离后轮廓是否独立成立？" | 降级为**装配体的一部分**，不单独出贴图 |
| **C2 形态承载性** | 该器官是否承载**足够可量化的形态特征**（轮廓 / 脉序 / 表面 / 颜色分布）？ | "有没有至少 3 个可编程的形态参数？" | 降级为**程序化简形**（占位几何） |
| **C3 辨识贡献度** | 该器官对**物种 / 属 / 科的辨识**是否有实质贡献？ | "拿掉它还能认出这个物种吗？" | 降级为**可选细节层** |

**关键推论**：C1 不满足的器官（如整朵花、花序轴）**不是不能建模**，而是**建模形态不同**——它们不做"单片剥离贴图"，做"装配体 + 剪影贴图"。

### 1.2 与既有 petal 体系的关系

既有 petal v0.4 §0.2 已列明"不覆盖"清单。本文的处理方式是**逐条判定并给出替代路径**，而不是简单排除：

| 既有排除项 | 本文判定 | 替代路径 |
|---|---|---|
| 合瓣花冠筒 | **部分覆盖** | 花冠裂片按瓣片类建模（§4）；花冠筒作为独立器官 `corolla_tube` 建模 |
| 蝶形花冠 / 唇形花冠 | **部分覆盖** | 旗瓣 / 翼瓣 / 龙骨瓣按 `petal` + `organ_note` 标注位置角色 |
| 头状花序整朵 | **不覆盖** | 拆为 `inflorescence`（装配）+ `ligule` / `floret`（单元贴图） |
| 小瓣聚生花团 | **不覆盖** | 同上，单元按 `floret` |
| 外露长雄蕊柱 | **覆盖** | `stamen` / `filament` / `anther` 分层建模 |
| 花蕊 / 花萼 / 花管 / 花梗 / 花轴 / 叶片 / 整朵花 | **覆盖** | 本文的器官 code 全表全部纳入 |

### 1.3 全项目只建模板，不填物种数据

**本文所有示例均为「示例物种」占位或结构性示意，不含任何真实物种的参数值。** 见 `00-meta-conventions.md` §1。

---

## 2. 器官分类树与 code 全表

### 2.1 分类树（层级结构）

```
plant                          植物（整株层）
├── root                       根
│   ├── taproot                直根
│   ├── fibrous_root           须根系
│   ├── tuberous_root          块根
│   └── rhizome                 根茎
├── stem                       茎 / 枝
│   ├── culm                    秆（禾本科）
│   ├── branch                  枝
│   ├── thorn                   刺
│   ├── tendril                 卷须
│   ├── bulb                    鳞茎
│   ├── corm                    球茎
│   └── tuber                   块茎
├── leaf                       叶
│   ├── lamina                  叶片（叶身）
│   └── petiole                 叶柄
├── flower                     花
│   ├── perianth                花被
│   │   ├── sepal               萼片（花萼裂片）
│   │   ├── petal               花瓣（花冠裂片）
│   │   ├── ligule              舌片（舌状花冠裂片）
│   │   ├── floret              小花（头状花序单元）
│   │   ├── tepal               被片（花被片不分萼瓣时）
│   │   └── corolla_tube        花冠筒
│   ├── androecium              雄蕊群
│   │   ├── filament             花丝
│   │   └── anther               花药
│   ├── gynoecium               雌蕊群
│   │   ├── carpel               心皮
│   │   ├── ovary                子房
│   │   ├── style                花柱
│   │   └── stigma               柱头
│   ├── receptacle              花托
│   ├── pedicel                 花梗
│   ├── bract                   苞片
│   └── bud                     花蕾
├── fruit                      果实
│   ├── follicle                蓇葖果
│   ├── capsule                 蒴果
│   ├── achene                  瘦果
│   ├── nut                     坚果
│   ├── drupe                   核果
│   ├── berry                   浆果
│   ├── pepo                    瓠果
│   ├── samara                  翅果
│   ├── schizocarp              裂果
│   ├── pome                    梨果
│   └── fig                     隐花果
├── seed                       种子
├── inflorescence              花序
│   ├── raceme                  总状花序
│   ├── spike                   穗状花序
│   ├── panicle                 圆锥花序
│   ├── umbel                   伞形花序
│   ├── capitulum               头状花序
│   ├── cyme                    聚伞花序
│   ├── verticillaster          轮伞花序
│   └── thyrse                  圆锥聚伞花序
└── whole_plant                整株
    ├── branching_pattern        分枝模式
    ├── phyllotaxis              叶序
    └── habit                   株型
```

### 2.2 器官 code 全表（**全项目主键式标识**）

> **code 命名规则**：`lower_snake_case`，全小写，下划线分词，**只用英文**。
> **这是全项目唯一权威的器官标识表。** TF2 / TF3 / TF4 必须完全一致。

#### 2.2.1 一级表（建模主体，可出独立贴图或作为装配体）

| # | code | 中文 | 英文 | 层级 | 建模级别 |
|---|---|---|---|---|---|
| 1 | `root` | 根 | root | 根 | 3D |
| 2 | `rhizome` | 根茎 | rhizome | 根 | 3D |
| 3 | `stem` | 茎 | stem | 茎 | 3D |
| 4 | `branch` | 枝 | branch | 茎 | 3D |
| 5 | `thorn` | 刺 | thorn | 茎 | 3D |
| 6 | `tendril` | 卷须 | tendril | 茎 | 3D |
| 7 | `bulb` | 鳞茎 | bulb | 茎 | 3D |
| 8 | `corm` | 球茎 | corm | 茎 | 3D |
| 9 | `tuber` | 块茎 | tuber | 茎 | 3D |
| 10 | `leaf` | 叶（整叶，含叶柄） | leaf | 叶 | 2D + 3D |
| 11 | `lamina` | 叶片（叶身，不含叶柄） | leaf blade | 叶 | 2D + 3D |
| 12 | `petiole` | 叶柄 | petiole | 叶 | 3D |
| 13 | `flower` | 花（整朵） | flower | 花 | 装配体 |
| 14 | `petal` | 花瓣 | petal | 花被 | 2D + 3D |
| 15 | `sepal` | 萼片 | sepal | 花被 | 2D + 3D |
| 16 | `ligule` | 舌片 | ligule | 花被 | 2D + 3D |
| 17 | `floret` | 小花 | floret | 花被 | 2D + 3D |
| 18 | `tepal` | 被片 | tepal | 花被 | 2D + 3D |
| 19 | `corolla_tube` | 花冠筒 | corolla tube | 花被 | 3D |
| 20 | `bract` | 苞片 | bract | 花 | 2D + 3D |
| 21 | `stamen` | 雄蕊（花丝 + 花药） | stamen | 雄蕊 | 3D |
| 22 | `filament` | 花丝 | filament | 雄蕊 | 3D |
| 23 | `anther` | 花药 | anther | 雄蕊 | 3D + 2D |
| 24 | `carpel` | 心皮 | carpel | 雌蕊 | 3D |
| 25 | `ovary` | 子房 | ovary | 雌蕊 | 3D |
| 26 | `style` | 花柱 | style | 雌蕊 | 3D |
| 27 | `stigma` | 柱头 | stigma | 雌蕊 | 3D |
| 28 | `receptacle` | 花托 | receptacle | 花 | 3D |
| 29 | `pedicel` | 花梗 | pedicel | 花 | 3D |
| 30 | `fruit` | 果实（总称） | fruit | 果实 | 3D + 2D |
| 31 | `seed` | 种子 | seed | 种子 | 3D + 2D |
| 32 | `inflorescence` | 花序 | inflorescence | 花序 | 装配体 |
| 33 | `whole_plant` | 整株 | whole plant | 整株 | 装配体 |
| 34 | `bud` | 花蕾 | bud | 花 | 3D + 2D |

#### 2.2.2 果实类型细分 code（`fruit` 的下级，可单独建档）

| # | code | 中文 | 英文 | 果实类型 |
|---|---|---|---|---|
| F1 | `fruit_follicle` | 蓇葖果 | follicle | 单果·开裂 |
| F2 | `fruit_capsule` | 蒴果 | capsule | 单果·开裂 |
| F3 | `fruit_achene` | 瘦果 | achene | 单果·闭果 |
| F4 | `fruit_nut` | 坚果 | nut | 单果·闭果 |
| F5 | `fruit_drupe` | 核果 | drupe | 单果·闭果 |
| F6 | `fruit_berry` | 浆果 | berry | 单果·闭果 |
| F7 | `fruit_pepo` | 瓠果 | pepo | 单果·闭果 |
| F8 | `fruit_samara` | 翅果 | samara | 单果·闭果 |
| F9 | `fruit_schizocarp` | 裂果 | schizocarp | 裂果 |
| F10 | `fruit_pome` | 梨果 | pome | 假果 |
| F11 | `fruit_fig` | 隐花果 | fig | 聚花果 |
| F12 | `fruit_aggregate` | 聚合果 | aggregate fruit | 聚花果 |
| F13 | `fruit_multiple` | 复果 | multiple fruit | 聚花果 |

#### 2.2.3 花序类型细分 code（`inflorescence` 的下级）

| # | code | 中文 | 英文 |
|---|---|---|---|
| I1 | `inflorescence_raceme` | 总状花序 | raceme |
| I2 | `inflorescence_spike` | 穗状花序 | spike |
| I3 | `inflorescence_panicle` | 圆锥花序 | panicle |
| I4 | `inflorescence_umbel` | 伞形花序 | umbel |
| I5 | `inflorescence_capitulum` | 头状花序 | capitulum |
| I6 | `inflorescence_cyme` | 聚伞花序 | cyme |
| I7 | `inflorescence_verticillaster` | 轮伞花序 | verticillaster |
| I8 | `inflorescence_thyrse` | 圆锥聚伞花序 | thyrse |

#### 2.2.4 code 使用规则

| 规则 | 说明 |
|---|---|
| **R-1** | `organ_code` 必须是本表中的 code（`00-meta-conventions.md` V-02 强制） |
| **R-2** | 下级 code（如 `fruit_capsule`）与上级 code（`fruit`）**可以共存**：上级记录大类特征，下级记录专属特征 |
| **R-3** | 果实类型是**枚举字段** `fruit.fruit_type`，取值域用 F1–F13 的 code；**同时**允许把 `organ_code` 细化为 `fruit_capsule` 以便分类检索。二者不冲突 |
| **R-4** | 花序类型同理：`inflorescence.inflorescence_type` 取 I1–I8；`organ_code` 可用 `inflorescence` 或细分 code |
| **R-5** | 词表中**不得**出现本表之外的器官 code 变体（如 `petals`、`leafblade`、`anthera`） |
| **R-6** | 新增器官 code 走 `00-meta-conventions.md` §15 变更流程 |

### 2.3 器官 code 与既有 petal `organ_type` 的映射

既有 petal v0.4 的 `species.organ_type` 只有 `petal` / `bract` 两个值。升级后映射：

| 旧 `organ_type` | 新 `organ_code` | 说明 |
|---|---|---|
| `petal` | `petal` | 直接对应 |
| `bract` | `bract` | 直接对应 |
| （新增） | `sepal` | 萼片 |
| （新增） | `ligule` | 舌片（向日葵等头状花序单元） |
| （新增） | `floret` | 小花（头状花序单元花） |
| （新增） | `tepal` | 被片（无萼瓣之分的水生植物） |
| （新增） | 全部其余 code | 见 §2.2.1 |

**兼容**：旧字段 `organ_type` 保留为 deprecated 别名一个版本周期（`00-meta-conventions.md` §11.2 / §15.3）。

---

## 3. 各器官建模可行性评级表

### 3.1 评级维度定义

| 维度 | 取值 | 含义 |
|---|---|---|
| **可剥离** | ✔ / △ / ✖ | 能否单片剥离平铺成自足的 2D 单元 |
| **2D 贴图** | ✔ / △ / ✖ | 是否适合做程序化 2D 贴图 |
| **3D 网格** | ✔ / △ / ✖ | 是否必须 3D 网格（2D 表达不了） |
| **程序化难度** | 易 / 中 / 难 | 生成管线的算法复杂度 |
| **典型关联结构** | — | 该器官最常关联的上 / 下级结构 |

### 3.2 评级总表

> **说明**：本表是**结构性的可行性判断**，不含任何物种数据。「不做什么」列即该器官的**黑名单**。

| code | 可剥离 | 2D 贴图 | 3D 网格 | 难度 | 典型关联结构 | **不做什么（黑名单）** |
|---|---|---|---|---|---|---|
| `flower` | ✖ | △ | ✔ | 难 | 花被各轮 ↔ 雄蕊群 ↔ 雌蕊群 ↔ 花托 | 不做 2D 贴图（整朵形态由装配决定）；不做花内各器官的独立计数（属装配层 `count`） |
| `petal` | ✔ | ✔ | ✔ | 易 | 花托 ↔ 花梗 ↔ 雄蕊群 | 不做整朵花；不做花冠筒（另立 `corolla_tube`）；不做重瓣计数（属花级） |
| `sepal` | ✔ | ✔ | ✔ | 易 | 花托 ↔ 花梗 | 不做花萼筒 / 萼筒整体；不做宿存萼的长期形态 |
| `bract` | ✔ | ✔ | ✔ | 中 | 茎 ↔ 花序轴 | 不做苞片序的排列（属装配层）；不做苞片与叶的连续渐变过渡（属变体） |
| `ligule` | ✔ | ✔ | ✔ | 易 | 头状花序 ↔ 总苞片 | 不做管状花（另立 `floret`）；不做花序整体 |
| `floret` | ✔ | ✔ | △ | 中 | 头状花序 | 不做花序整体；不做管状花冠管的细节（简化为几何） |
| `tepal` | ✔ | ✔ | ✔ | 易 | 水生花 → 花托 | 不做水生植物的整株形态；不做水下形态变异 |
| `corolla_tube` | ✖ | ✖ | ✔ | 难 | 花冠裂片 ↔ 雄蕊群 | 不做 2D 贴图（管状体无法平铺成自足单元）；不做裂片与筒的连续形变插值 |
| `stamen` | △ | △ | ✔ | 中 | 花丝 ↔ 花药 ↔ 花托 | 不做花丝的微观细胞纹理；不做花粉粒形态 |
| `filament` | ✔ | ✖ | ✔ | 中 | 花药 ↔ 雄蕊群 | 不做 2D 贴图（丝状体平铺无意义）；不做丝的螺旋 / 盘曲的连续变化（用 `curvature` 参数近似） |
| `anther` | ✔ | ✔ | ✔ | 中 | 花丝 ↔ 花柱 | 不做花粉粒级形态；不做花药在花粉释放后的塌陷 |
| `carpel` | ✖ | ✖ | ✔ | 难 | 心皮 ↔ 子房 ↔ 花柱 | 不做 2D 贴图；不做心皮卷曲过程（仅最终形态） |
| `ovary` | ✖ | △ | ✔ | 难 | 心皮 ↔ 花托 ↔ 花柱 | 不做 2D 贴图（内部结构不可见）；不做子房横切面的组织学细节（只做外形轮廓） |
| `style` | ✖ | ✖ | ✔ | 中 | 子房 ↔ 柱头 | 不做 2D 贴图；不做柱头表面的乳突显微形态 |
| `stigma` | ✔ | ✔ | ✔ | 中 | 花柱 ↔ 花药 | 不做花粉附着后的状态（仅开放态） |
| `receptacle` | ✖ | △ | ✔ | 中 | 花被各轮 ↔ 花梗 | 不做 2D 贴图（凹 / 凸花托无法平铺）；不做花托的横切组织学 |
| `pedicel` | ✖ | ✖ | ✔ | 易 | 花托 ↔ 花序轴 | 不做 2D 贴图；不做花梗的次生增粗年轮 |
| `leaf` | ✔ | ✔ | ✔ | 中 | 叶柄 ↔ 茎 | 不做整株（属 `whole_plant`）；不做叶的病斑 / 虫食缺损（属变体，不属模板） |
| `lamina` | ✔ | ✔ | ✔ | 易 | 叶柄 ↔ 侧脉 | 不做带叶柄的整叶（另出 `leaf`）；不做叶脉的显微级分支末端 |
| `petiole` | ✔ | ✖ | ✔ | 中 | 叶片 ↔ 茎 | 不做 2D 贴图；不做叶柄与叶片的连续渐变区（各建各的） |
| `stem` | ✔ | ✖ | ✔ | 中 | 节点 ↔ 枝 ↔ 叶 | 不做 2D 贴图；不做茎的次生木质部纹理（只做外形 + 表皮） |
| `branch` | ✔ | ✖ | ✔ | 中 | 茎 ↔ 叶序 | 不做 2D 贴图；不做树皮的深层裂解（只做表皮纹理） |
| `thorn` | ✔ | ✔ | ✔ | 易 | 茎 ↔ 叶 | 不做刺的分叉变体（属实例扰动） |
| `tendril` | ✔ | ✖ | ✔ | 难 | 茎 ↔ 叶 | 不做 2D 贴图（强三维螺旋）；不做触须搜索行为（静态形态） |
| `root` | ✖ | ✖ | ✔ | 难 | 根颈 ↔ 土壤 | 不做 2D 贴图；不做土壤 / 根际环境 |
| `rhizome` | ✖ | ✖ | ✔ | 难 | 茎 ↔ 根 | 不做 2D 贴图；不做地下茎的年轮 / 芽痕细节 |
| `bulb` | ✖ | △ | ✔ | 中 | 茎基 ↔ 鳞叶 | 不做 2D 贴图（纵剖结构）；不做单片鳞叶的独立贴图（并入 `lamina` 变体） |
| `bud` | ✔ | ✔ | ✔ | 中 | 苞片 ↔ 花被各轮 | 不做 2D 贴图（未展开的复合花序体）；不做花蕾内部器官的独立建模（各器官在开放态建档） |
| `corm` | ✖ | ✖ | ✔ | 中 | 茎基 | 不做 2D 贴图；不做内部组织学 |
| `tuber` | ✖ | ✔ | ✔ | 中 | 茎基 ↔ 芽 | 不做 2D 贴图（块茎表面多芽多眼，轮廓不自足）；只做外轮廓 |
| `fruit` | ✔ | ✔ | ✔ | 中 | 子房 ↔ 果柄 | 不做果实内部结构（种子分布另见 `seed`）；不做果实开裂过程（用 `dehiscent` 表达最终态） |
| `seed` | ✔ | ✔ | ✔ | 中 | 果实 ↔ 种脐 | 不做种子的胚与胚乳解剖；不做萌发过程 |
| `inflorescence` | ✖ | △ | ✔ | 难 | 花序轴 ↔ 小花 ↔ 苞片 | 不做整花序的 2D 贴图（形态由装配决定）；不做花序的开放时序动画 |
| `whole_plant` | ✖ | △ | ✔ | 难 | 根 ↔ 茎 ↔ 叶序 | 不做 2D 贴图；不做生长模拟 / 形态建成（L-system） |

### 3.3 读表说明（给下游的关键判断）

1. **✔ / △ / ✖ 的含义不是"难做"，而是"该产物形态是否成立"。**
   - `filament` 的 3D 网格是 ✔，2D 贴图是 ✖ —— 因为丝状体平铺后没有可辨识的 2D 形状。
   - `ovary` 的 2D 贴图是 △ —— 可以做外形剪影，但不能做内部结构。

2. **"不做什么"列是硬约束。** 下游 TF2 写器官参数表时，**不得为黑名单项设计参数**。例如 `petal` 的档案里不应出现"花冠筒长度"字段。

3. **装配体（`flower` / `inflorescence` / `whole_plant`）不产出单器官贴图**，只产出**装配结果**（Class-B，中性灰底）。

4. **难度"难"的三个器官**（`corolla_tube` / `ovary` / `tendril` / `root` / `inflorescence` / `whole_plant`）建议在 TF2 阶段**降低首版参数精度**，先保证几何骨架成立。

### 3.4 器官 → 适用模块对照表

> **下游 TF2 写器官参数表时，按本表决定模块的 required / optional / 不出现。**
> 依据 `00-meta-conventions.md` §13 骨架与 V-28 校验规则。

| code | 适用模块（必填 → 可选） | 不适用 |
|---|---|---|
| `petal` / `sepal` / `bract` / `ligule` / `floret` / `tepal` | **必填**：geometry, margin, color · **可选**：venation, surface, pattern, deformation, material, attachment, assembly | — |
| `corolla_tube` | **必填**：geometry, color, deformation · **可选**：surface, material | margin, venation, pattern |
| `lamina` | **必填**：geometry, margin, color, venation · **可选**：surface, pattern, material, attachment | deformation（叶片无"杯状"概念） |
| `leaf` | **必填**：geometry, color, venation · **可选**：margin, surface, pattern, material, attachment, assembly | deformation |
| `petiole` | **必填**：geometry, color, surface · **可选**：deformation, material | margin, venation, pattern |
| `stem` / `branch` | **必填**：geometry, color, surface · **可选**：deformation, material, attachment | margin, venation, pattern |
| `stamen` / `filament` | **必填**：geometry, color, deformation · **可选**：surface, material, attachment | margin, venation, pattern |
| `anther` | **必填**：geometry, color, surface · **可选**：deformation, material | margin, venation, pattern |
| `carpel` / `ovary` | **必填**：geometry, color, deformation · **可选**：surface, material | margin, venation, pattern |
| `style` | **必填**：geometry, color, deformation · **可选**：surface | margin, venation, pattern, material |
| `stigma` | **必填**：geometry, color, surface · **可选**：deformation, material | margin, venation, pattern |
| `receptacle` / `pedicel` | **必填**：geometry, color, surface, deformation · **可选**：material, attachment | margin, venation, pattern |
| `fruit` | **必填**：geometry, color, surface, deformation · **可选**：pattern, material | venation |
| `seed` | **必填**：geometry, color, surface · **可选**：pattern, material, deformation | margin, venation |
| `root` / `rhizome` / `bulb` / `corm` / `tuber` | **必填**：geometry, color, surface, deformation · **可选**：material | margin, venation, pattern |
| `thorn` / `tendril` | **必填**：geometry, color, surface, deformation · **可选**：material | margin, venation, pattern |
| `bud` | **必填**：geometry, color, deformation · **可选**：surface, material, attachment | margin, venation, pattern |
| `flower` / `inflorescence` / `whole_plant` | **必填**：geometry, color, assembly · **可选**：surface, material, attachment | margin, venation, pattern, deformation |

**规则**：
- "必填"模块若缺失 → **Error**（V-28）。
- "不适用"模块若出现 → **Error**（V-28）。
- "可选"模块可缺省（缺省 = 走 `00-meta-conventions.md` §4.3 回退链）。

---

## 4. 花部细分：瓣片类（lamina）统一 vs 分类保留

### 4.1 问题陈述

既有 petal v0.4 §12.5.4 / §12.5.5 已实证两类**术语错位**：

| 实证案例 | 志书描述 | 实际建模对象 | 是否真花瓣 |
|---|---|---|---|
| 栀子 *Gardenia jasminoides* | "花冠……顶部 5 至 8 裂，裂片倒卵形" | **花冠裂片** | ✖ 合瓣花的裂片 |
| 向日葵 *Helianthus annuus* | "舌状花……舌片长圆状卵形" | **舌状花的舌片** | ✖ 菊科特殊花冠 |

**核心问题**：「花瓣 / 花冠裂片 / 舌片 / 苞片 / 萼片」这五个东西，是**同一套几何-纹理-材质管线的五种叫法**，还是**五种不同的建模对象**？

### 4.2 明确结论

> ## 结论：采用 **「统一瓣片类（lamina）+ 分类保留」双层方案**。
>
> **参数层：统一**。花瓣、花冠裂片、舌片、苞片、萼片**共用同一套参数结构与同一套生成器代码**（模块 `geometry` / `margin` / `venation` / `surface` / `color` / `pattern` / `deformation` / `material`），因为它们的**几何-纹理-材质差异是连续量与少量离散枚举，不是结构性差异**。
>
> **分类层：保留**。`organ_code` 仍然是 `petal` / `sepal` / `bract` / `ligule` / `floret` / `tepal` 六个独立 code，因为它们在**装配关系**（`attachment_type`）、**术语错位提示**（`organ_note`）、**检索维度**（"找所有苞片"）、**辨识优先级**（§8 的一级参数选择）上必须可区分。

### 4.3 理由（4 条）

**理由 1 · 参数结构上它们是同构的。**
把这五个对象的形态描述逐项拆开：

| 形态维度 | 花瓣 | 花冠裂片 | 舌片 | 苞片 | 萼片 |
|---|---|---|---|---|---|
| 轮廓（`outline_shape`） | 卵形 / 倒卵形 / … | 同 | 舌状 / 长圆状 | 同 | 同 |
| 长宽比 | ✔ | ✔ | ✔（通常更大） | ✔ | ✔ |
| 先端（`apex`） | ✔ | ✔ | ✔ | ✔ | ✔ |
| 基部（`base`） | ✔ | ✔ | ✔ | ✔ | ✔ |
| 边缘（`margin_type`） | ✔ | ✔ | ✔ | ✔ | ✔ |
| 脉序（`venation`） | ✔ | ✔ | ✔ | ✔ | ✔ |
| 表面（`surface_quality`） | ✔ | ✔ | ✔ | ✔ | ✔ |
| 色彩与斑纹 | ✔ | ✔ | ✔ | ✔ | ✔ |
| 三维形变 | ✔ | ✔ | ✔ | ✔ | ✔ |

**九个形态维度全部一一对应，无一例外。** 唯一有结构性差异的是两点：
- **合瓣裂片**多了「与花冠筒的融合深度」（`attachment.fusion_depth`）；
- **舌片**多了「与管状花冠的连接喉部长度」（`attachment.throat_length`）。

这两点都是**`attachment` 模块的附加字段**，不是新模块。**因此不构成"分家"的理由。**

**理由 2 · 生成器复用收益巨大。**
统一后，一套轮廓生成器 + 一套边缘扰动器 + 一套脉纹场 + 一套色彩分层 + 一套材质映射，产出 **6 类器官**。若分家，需要 6 套几乎相同的代码，且每次修 bug 要改 6 处。这与既有 petal 体系 §2 "分层顺序原则"（几何 / 色彩 / 微观三层不可互相替代）的设计哲学一致。

**理由 3 · 形态差异本来就是连续量 + 少量枚举。**
- 舌片"长条状" vs 花瓣"阔卵形" → **长宽比 + 轮廓枚举**，无需分家。
- 萼片"革质、绿" vs 花瓣"薄软、彩" → **`surface_quality` + `color`**，无需分家。
- 苞片"颜色鲜艳、常具斑纹" vs 花瓣 → **`pattern` + `pigment_class`**，无需分家。
- 唯一真正的离散差异是**着生方式**（萼片在花托外轮、花瓣内轮、苞片在茎上）→ 归 `attachment` 模块。

**理由 4 · 分类保留的收益集中在"检索与装配"，与参数无关。**
「找所有苞片贴图」「让苞片排成苞片序而不是轮生」「提示使用者"这是舌片不是花瓣"」——这三件事都需要 `organ_code` 可区分，但都不需要不同的参数结构。

### 4.4 反方案及其否决理由

| 反方案 | 否决理由 |
|---|---|
| **反方案 A：全统一为 `lamina` 一个 code** | 丢失检索维度与术语提示；`organ_note` 变成唯一区分手段，查询 `organ_code = bract` 查不到苞片。**否决** |
| **反方案 B：分成两套（瓣片 vs 非瓣片）** | 分界线在哪里？萼片是"花被"不是"花瓣"，按此分家 → 花萼一套、花瓣一套、舌片又一套，反倒退化成三套。分界线不可维护。**否决** |
| **反方案 C：六个 code 各写一套独立参数表** | 重复 6 份同构的 8 模块 = 维护灾难；且既有 petal v0.4 的 8 模块正是为通用瓣状物设计的，白扔。**否决** |
| **反方案 D：全统一为 `lamina` + 用 `organ_note` 区分** | 同 A。**否决** |

### 4.5 「瓣片类」的技术定义

**定义**：**瓣片类（lamina class）** = 所有满足以下三条的器官：

1. 形态上为**薄片状**（`thickness / ref_length` 通常 < 0.1）；
2. 具有可分离的**轮廓边界**（可在 2D 平铺中形成自足闭合曲线）；
3. 主要纹理信息位于**单面**（`face` 有意义），或两面近似（`face: both`）。

**符合瓣片类的 code**：

`petal`、`sepal`、`bract`、`ligule`、`floret`、`tepal`

**不属于瓣片类但结构近似的**：`lamina`（叶片，**专用于叶身**，避免与"瓣片类"这一分类概念混淆）。

> **命名冲突提示**：本体系中 `lamina` 作为 **code** 指"叶片（叶身）"，而 "瓣片类" 作为 **分类概念** 指 `petal` / `sepal` / `bract` / `ligule` / `floret` / `tepal` 六者。二者**不是同一个东西**。若下游觉得容易混淆，可把 code `lamina` 改名为 `leaf_blade`（走 §15 变更流程）。**架构师倾向保留 `lamina`，因为植物学中 lamina 确实是叶身的标准术语。**

### 4.6 现有 petal schema 的映射

**映射结论：既有 petal v0.4 的 8 模块 A–H，**一比一**映射到瓣片类的 8 个模块，无需拆分、无需改字段名。**

| 既有模块 | 既有文档章节 | 新模块（瓣片类） | 变化 |
|---|---|---|---|
| A 整体几何与轮廓 | §3 | `geometry` | 无（+ `face` / `symmetry_axis_x` / `base_asymmetry_deg` / `uv_mode`） |
| B 边缘形态 | §4 | `margin` | 无 |
| C 脉纹结构 | §5 | `venation` | 无 |
| D 表面微观质感 | §6 | `surface` | 无 |
| E 色彩与色素 | §7 | `color` | 无（+ `meta.color_space`） |
| F 斑纹与蜜导 | §8 | `pattern` | 无 |
| G 三维形变 | §9 | `deformation` | 无（+ 3D 网格参数域定义） |
| H 材质与光照 | §10 | `material` | 无 |

**逐字段映射表**：

| 既有字段 | 瓣片类归属 | 备注 |
|---|---|---|
| `species.organ_type` (`petal` / `bract`) | `species.organ_code` | 扩展为 6 值 + 其余器官 code；旧字段保留别名 |
| `geometry.orientation` | `meta.orientation` | 值域扩展 |
| `geometry.symmetry` | `geometry.symmetry` | 值域扩展（+ `actinomorphic` / `zygomorphic` 用于花级） |
| `geometry.outline_shape`（10 值） | `geometry.outline_shape` | **值不变**；瓣片类共用 |
| `geometry.apex`（8 值） | `geometry.apex` | **值不变**；瓣片类共用 |
| `geometry.base`（7 值） | `geometry.base` | **值不变**；瓣片类共用 |
| `margin.margin_type`（11 值） | `margin.margin_type` | **值不变**；瓣片类与叶片共用 |
| `venation.venation`（6 值） | `venation.venation` | **值不变**；瓣片类与叶片共用 |
| `surface.epidermal_cell`（4 值） | `surface.epidermal_cell` | **值不变**；共用 |
| `surface.surface_quality`（7 值） | `surface.surface_quality` | **值不变**；共用 |
| `color.pigment_class`（6 值） | `color.pigment_class` | **值不变**；共用 |
| `color.gradient_axis`（4 值） | `color.gradient_axis` | **值不变**；共用 |
| `pattern.pattern_type`（9 值） | `pattern.pattern_type` | **值不变**；共用 |
| `deformation.cup_shape`（4 值） | `deformation.cup_shape` | **值不变**；共用；`cup_shape` 在叶片上不适用（列入"不适用"） |
| `material.*`（9 字段） | `material.*` | **值不变**；共用 |

**结论：既有 petal v0.4 的 8 模块与全部字段，对瓣片类 6 个器官 100% 适用，零改动。** 这既证明了"统一"的合理性，也保证了无缝对接。

### 4.7 瓣片类的分类专有字段（`attachment` 模块）

在统一的 8 模块之上，6 个 code 各自的**分类专有**参数只放在 `attachment`：

| code | 专有字段 | 含义 |
|---|---|---|
| `petal` | `attachment.whorl`（`whorl_index`：第几轮） | 花被轮次 |
| `sepal` | `attachment.whorl` + `attachment.fusion_depth` | 轮次 + 与花萼筒融合深度 |
| `ligule` | `attachment.throat_length` | 与管状花冠的连接喉部长度 |
| `floret` | `attachment.rays_count` | 舌状花数（头状花序单元） |
| `bract` | `attachment.bract_position`（`subtend` / `involucre`） | 苞片位置：小苞片 vs 总苞片 |
| `tepal` | — | 与 `petal` / `sepal` 相同结构，无专有字段 |

**规则**：专有字段**只在对应的 code 下有效**；出现在其它 code 下 → **Error**（V-28 扩展）。

---

## 5. 器官间的装配关系

### 5.1 四级装配链

```
单瓣片 (lamina instance)
      ↓  attachment: radial_ring / whorl / …
整朵花 (flower)
      ↓  attachment: pedicel + distribution
花序 (inflorescence)
      ↓  attachment: hierarchy / phyllotaxis
植株 (whole_plant)
```

**每级装配只暴露 6 类接口参数**（完整字段表见 `00-meta-conventions.md` §10.2）：

| 接口参数 | 语义 | 典型来源 |
|---|---|---|
| `insertion_point` | 着生点（父级局部坐标，归一化） | 解剖位置 |
| `insertion_axis` | 着生轴方向 | 解剖方向 |
| `attachment_type` | 着生模式（枚举） | 形态学 |
| `count` + `count_distribution` | 数量及分布 | 形态计数 |
| `radial_start_deg` / `radial_step_deg` / `radial_jitter_deg` | 环状排列 | 轮生 / 互生 / 对生 |
| `tilt_deg` / `tilt_jitter_deg` | 张开角 | 花被片开张程度 |
| `scale` / `scale_jitter` | 缩放 | 器官间相对大小 |
| `distribution` | 散布分布（§10.3） | 布局方式 |

### 5.2 单瓣 → 整朵

**典型关联链**：`petal` ↔ `receptacle` ↔ `pedicel`（"花瓣↔花托↔花梗"）

**暴露的接口参数**：

| 参数 | 含义 | 例（占位） |
|---|---|---|
| `attachment_type` | 着生模式 | `radial_ring` |
| `insertion_point` | 花瓣着生于花托顶面的位置 | `[0, 0.06, 0]` |
| `insertion_axis` | 花托顶面法线 | `[0, 1, 0]` |
| `count` / `count_distribution` | 花瓣数 | 5（`fixed`） |
| `radial_start_deg` / `radial_step_deg` | 轮生排列（360/n） | 0 / 72 |
| `tilt_deg` | 花瓣相对花托轴张开角 | 28 |
| `scale` | 相对花托尺度 | 1.0 |

**规则**：
- 轮生排列的 `radial_step_deg` 由 `count` 推导（`360 / count`），**不独立手填**（避免不一致）。
- `count = 1` 时 `radial_step_deg` 无意义，置 `null`。
- 重瓣（count 40+）**不是** `count` 增大，而是**多轮**：`assembly` 支持 `whorls` 数组，每轮一组（见 §5.6）。

### 5.3 整朵 → 花序

**暴露的接口参数**：

| 参数 | 含义 |
|---|---|
| `attachment_type` | `pedicel_cluster` / `spike` / `panicle` / `umbel` / `capitulum` / `cyme` |
| `insertion_point` | 小花在花序轴上的着生高度 |
| `insertion_axis` | 花序轴方向 |
| `count` | 小花总数 |
| `distribution.method` | 散布方式（§5.5） |
| `tilt_deg` | 小花相对轴的角度（辐射对称花序 ≈ 90） |
| `scale` | 相对花序轴尺度 |

### 5.4 花序 → 植株

**暴露的接口参数**：

| 参数 | 含义 |
|---|---|
| `attachment_type` | `terminal`（顶生）/ `axillary`（腋生） |
| `insertion_point` | 在枝条上的着生位置 |
| `count` | 花序数 |
| `distribution.method` | 花序在树冠上的散布 |
| `scale` | 相对植株尺度 |

### 5.5 着生模式（`attachment_type`）全枚举

| code | 中文 | 适用 | 说明 |
|---|---|---|---|
| `radial_ring` | 辐射轮生 | 花被、雄蕊 | 绕轴等角分布 |
| `whorl` | 轮生 | 叶、花被 | 每一轮一层 |
| `alternate` | 互生 | 叶 | 茎上逐个交错 |
| `opposite` | 对生 | 叶 | 同一节上成对 |
| `decussate` | 交互对生 | 叶 | 对生且相邻轮旋转 90° |
| `basal` | 基生 | 叶 | 全部从基部丛生 |
| `terminal` | 顶生 | 花序 | 枝顶 |
| `axillary` | 腋生 | 花序 | 叶腋 |
| `pedicel_cluster` | 花梗簇 | 花序 | 小花簇集 |
| `capitulum` | 头状 | 头状花序 | 小花密集成盘 |
| `sheathing` | 鞘状 | 苞片 / 叶 | 基部抱茎 |
| `adnate` | 贴生 | 苞片 | 与茎表面贴合 |
| `connate` | 合生 | 花被轮 | 同轮器官彼此连合 |
| `superposed` | 重叠 | 苞片 | 一层压一层 |

**规则**：
- `attachment_type` 是**枚举**，`attachment` 模块必填。
- `connate` 用于合瓣 / 合萼，需配合 `attachment.fusion_depth`。

### 5.6 轮生（whorl）支持

**结论：`assembly` 必须支持多轮结构**，否则重瓣、复瓣、萼片双轮都无法建模。

```json
{
  "whorls": [
    { "whorl_index": 1, "attachment": { "attachment_type": "whorl", "count": 5, "radial_step_deg": 72, "tilt_deg": 70, "scale": 1.0 } },
    { "whorl_index": 2, "attachment": { "attachment_type": "whorl", "count": 5, "radial_step_deg": 72, "tilt_deg": 60, "scale": 0.95 } }
  ]
}
```

**规则**：
- `whorl_index` 从 1 开始，**由外向内**递增（1 = 最外轮 = 萼片；2 = 花瓣）。
- 重瓣 = 多轮 + 每轮 count 增大，或单轮 count 极大（`count_distribution.shape = "uniform"`, `min`/`max` 很大）。
- **重瓣的 `count` 不受 §3.6.2 的 `max - min ≤ 50` 限制**——该限制针对"区间计数"，不针对单值 `count`。重瓣用 `count: 60` 或 `count_distribution` 表达。

### 5.7 装配一致性规则

| 编号 | 规则 | 严重级 |
|---|---|---|
| A-01 | `radial_step_deg` 必须等于 `360 / count`（count ≥ 2）；不匹配 → 由 `count` 覆盖并记 `Warn` | Warn |
| A-02 | `insertion_point` 必须在父级 `ref_length` 的 `[-1, 1]³` 内 | Error |
| A-03 | `insertion_axis` 必须为单位向量（长度误差 ≤ 1e-6） | Error |
| A-04 | `whorl_index` 必须连续（1, 2, 3…），不得跳号 | Error |
| A-05 | 同一父级下，同 `organ_code` 的 `attachment_type` 必须一致（不能一半 `whorl` 一半 `radial_ring`） | Error |
| A-06 | `distribution.method` 与 `attachment_type` 兼容性检查（如 `capitulum` 只能配 `capitulum` 散布） | Warn |
| A-07 | `scale` 必须 `> 0`；`scale_jitter ∈ [0, 1]` | Error |

---

## 6. 果实与种子的细分约定

### 6.1 果实的建模分层

**结论：果实采用「三层」建模，最细一层才进贴图。**

| 层 | 层级 | 内容 | 贴图 |
|---|---|---|---|
| **L-果体** | `fruit` | 整体外形、颜色、表面、开裂方式 | ✔ Class-A |
| **L-果皮** | `fruit` 的 `surface` 模块 | 果皮质地（革质 / 蜡质 / 绒毛 / 木质 / 膜质） | ✔（并入 Albedo + Normal） |
| **L-内含** | `seed`（独立建档） | 种子（从果实中剥离） | ✔ Class-A（独立档案） |

**果实的关键专有字段**（放在 `fruit` 档案的 `geometry` / `deformation` 内）：

| 字段 | 类型 | 含义 |
|---|---|---|
| `fruit.fruit_type` | 枚举（F1–F13） | 果实类型 |
| `fruit.dehiscent` | 枚举 | 开裂方式：`none` / `split` / `poricidal` / `transverse` / `longitudinal` / `circumscissile` |
| `fruit.locule_count` | 计数 | 室数 |
| `fruit.seed_count` | 计数 / 分布 | 种子数 |
| `fruit.has_fleshy_layer` | 布尔 | 是否有肉质层（区分核果 / 浆果 / 梨果） |
| `fruit.fleshy_layer_thickness` | 归一化 | 肉质层厚度占比 |
| `fruit.stone_thickness` | 归一化 | 硬核层厚度占比 |
| `fruit.apex_feature` | 枚举 | 顶端特征：`none` / `beak` / `point` / `nipple` / `crown` / `depressed` |
| `fruit.base_feature` | 枚举 | 基部特征：`none` / `depressed` / `umbilicate` / `persistent_calyx` |

### 6.2 种子的专有字段

| 字段 | 类型 | 含义 |
|---|---|---|
| `seed.seed_shape` | 枚举 | 种子形状（§8.8 词表） |
| `seed.hilum_type` | 枚举 | 种脐类型：`punctate` / `linear` / `oval` / `raised` / `sunken` |
| `seed.micropyle_type` | 枚举 | 种孔类型：`distinct` / `covered` |
| `seed.has_wing` | 布尔 | 有无翅 |
| `seed.wing_type` | 枚举 | 翅类型：`circular` / `elongate` / `crown` |
| `seed.has_tuft` | 布尔 | 有无冠毛（柳絮 / 蒲公英） |
| `seed.tuft_length` | 归一化 | 冠毛长度 |
| `seed.has_caruncle` | 布尔 | 有无种脐附属物（油桐） |
| `seed.rib_count` | 计数 | 脊 / 肋数 |
| `seed.surface_texture` | 枚举 | 种皮纹理（§8.9） |
| `seed.ploidy_note` | 字符串 | 倍性备注（可选） |

**规则**：种子的 `geometry.outline_shape` 复用通用轮廓枚举；`seed.seed_shape` 是**更精细的种子专属枚举**，两者可同时存在（前者用于生成轮廓，后者用于检索与分类）。

---

## 7. 整株与花序的约定

### 7.1 整株（`whole_plant`）

| 字段 | 类型 | 含义 |
|---|---|---|
| `whole_plant.habit` | 枚举 | 株型：`tree` / `shrub` / `subshrub` / `herb` / `vine` / `rosette` / `succulent` / `grass` |
| `whole_plant.branching_pattern` | 枚举 | 分枝模式：`monopodial` / `sympodial` / `dichotomous` / `whorled` / `fastigiate` / `decumbent` |
| `whole_plant.phyllotaxis` | 枚举 | 叶序：`alternate` / `opposite` / `whorled` / `distichous` / `spiral` |
| `whole_plant.phyllotaxis_angle_deg` | 角度 | 螺旋叶序的黄金角（137.5°） |
| `whole_plant.height_ratio` | 归一化 / 比例 | 株高 / 冠幅 |
| `whole_plant.crown_shape` | 枚举 | 冠形：`columnar` / `conical` / `spreading` / `rounded` / `weeping` / `umbrella` |
| `whole_plant.lignification` | 枚举 | 木质化程度：`herbaceous` / `semi_woody` / `woody` |
| `whole_plant.surface_texture` | 枚举 | 树皮类型：`smooth` / `fissured` / `striated` / `scaly` / `tangled` / `papery` |

### 7.2 花序（`inflorescence`）

| 字段 | 类型 | 含义 |
|---|---|---|
| `inflorescence.inflorescence_type` | 枚举（I1–I8） | 花序类型 |
| `inflorescence.phyllotaxis` | 枚举 | 小花在花序轴上的排列 |
| `inflorescence.density` | 归一化 | 密度 |
| `inflorescence.open_order` | 枚举 | 开放顺序：`acropetal`（向顶）/ `basipetal`（向基）/ `centripetal`（向心） |
| `inflorescence.rays_count` | 计数 | 头状花序的舌状花数 |
| `inflorescence.rays_length_ratio` | 归一化 | 舌状花长 / 总直径 |
| `inflorescence.involucre_count` | 计数 | 总苞片数 |
| `inflorescence.axis_length` | 归一化 | 花序轴长 |
| `inflorescence.peduncle_length` | 归一化 | 总花梗长 |
| `inflorescence.branching_depth` | 计数 | 分枝级数（圆锥花序） |

---

## 8. 术语映射表（全项目枚举词表的语义来源）

> **本节是全项目枚举的权威语义来源。** TF3 生成的 schema 枚举、TF4 的数据库 CHECK 约束，必须与本表**逐条一致**。
> **命名规则**：所有枚举值 `lower_snake_case`，全小写，全英文（§7.4）。
> **说明**：植物学术语的中文与英文原词保留；每个词条给出**本项目的字段名或枚举 code**。

### 8.1 轮廓形状（outline shape）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 卵形 | ovate | `outline_shape: ovate` | 最宽处偏基部 |
| 倒卵形 | obovate | `outline_shape: obovate` | 最宽处偏先端 |
| 披针形 | lanceolate | `outline_shape: lanceolate` | 长宽比 3–8，渐尖 |
| 倒披针形 | oblanceolate | `outline_shape: oblanceolate` | 倒披针 |
| 椭圆状长圆形 | oblong | `outline_shape: elliptic` | 与 elliptic 同用 |
| 椭圆形 | elliptic | `outline_shape: elliptic` | 最宽处居中 |
| 圆形 | orbicular | `outline_shape: orbicular` | 长宽比 ≈ 1 |
| 匙形 | spatulate | `outline_shape: spatulate` | 先端圆、基部渐狭 |
| 舌状 | ligulate | `outline_shape: ligulate` | 长条、先端 3 齿等 |
| 心形 | cordate | `outline_shape: cordate` | 基部凹入 |
| 斜卵形 | oblique | `outline_shape: oblique` | 不对称 |
| 三角形 | triangular | `outline_shape: triangular` | — |
| 菱形 | rhombic | `outline_shape: rhombic` | — |
| 倒三角 | obtriangular | `outline_shape: obtriangular` | — |
| 扇形 | flabellate | `outline_shape: flabellate` | — |
| 矩圆形 | rectangular | `outline_shape: oblong` | 与 oblong 合并 |
| 半月形 | semicircular | `outline_shape: semicircular` | — |
| 盾形 | peltate | `outline_shape: peltate` | 叶柄着生于叶面内 |
| 箭形 | sagittate | `outline_shape: sagittate` | 基部两裂片下垂 |
| 戟形 | hastate | `outline_shape: hastate` | 基部两裂片平伸 |

### 8.2 先端（apex）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 钝圆 | obtuse | `apex: obtuse` | — |
| 圆形 | rounded | `apex: rounded` | — |
| 急尖 | acute | `apex: acute` | — |
| 渐尖 | acuminate | `apex: acuminate` | — |
| 尾状 | caudate | `apex: caudate` | 延伸成尾 |
| 骤尖 | cuspidate | `apex: cuspidate` | — |
| 短凸尖 | mucronate | `apex: mucronate` | 先端具短尖 |
| 微凹 | emarginate | `apex: emarginate` | — |
| 微缺 | retuse | `apex: retuse` | 浅凹 |
| 截形 | truncate | `apex: truncate` | 平截 |
| 倒心形 | obcordate | `apex: obcordate` | — |
| 三浅齿 | tridentate | `apex: tridentate` | 菊科舌片典型 |
| 二裂 | bifid | `apex: bifid` | — |
| 流苏状 | fimbriate | `apex: fimbriate` | 细丝分裂 |
| 啮蚀状 | erose | `apex: erose` | 边缘细齿蚀状 |

### 8.3 基部（base）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 楔形 | cuneate | `base: cuneate` | — |
| 圆形 | rounded | `base: rounded` | — |
| 心形 | cordate | `base: cordate` | — |
| 截形 | truncate | `base: truncate` | — |
| 偏斜 | oblique | `base: oblique` | — |
| 渐狭 | attenuate | `base: attenuate` | — |
| 爪状 | clawed | `base: clawed` | 具狭长爪 |
| 耳状 | auriculate | `base: auriculate` | 基部两耳 |
| 戟形 | hastate | `base: hastate` | — |
| 箭形 | sagittate | `base: sagittate` | — |
| 渐尖 | acuminate | `base: acuminate` | — |
| 盾形 | peltate | `base: peltate` | 全叶着生 |
| 兜状 | cucullate | `base: cucullate` | 呈勺状兜起 |

### 8.4 边缘（margin）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 全缘 | entire | `margin_type: entire` | — |
| 锯齿 | serrate | `margin_type: serrate` | 齿尖朝向先端 |
| 细锯齿 | serrulate | `margin_type: serrulate` | — |
| 圆齿 | crenate | `margin_type: crenate` | — |
| 钝齿 | crenulate | `margin_type: crenulate` | — |
| 牙齿状 | dentate | `margin_type: dentate` | — |
| 波形 | undulate | `margin_type: undulate` | — |
| 皱波 | crisped | `margin_type: crisped` | 深皱 |
| 微波 | sinuolate | `margin_type: sinuolate` | — |
| 内卷 | involute | `margin_type: involute` | 边缘向背面卷（角度为负） |
| 反卷 | revolute | `margin_type: revolute` | 边缘向正面卷（角度为正） |
| 浅裂 | lobed | `margin_type: lobed` | — |
| 深裂 | cleft | `margin_type: cleft` | — |
| 全裂 | parted | `margin_type: parted` | — |
| 撕裂状 | lacerate | `margin_type: lacerate` | — |
| 流苏 | fimbriate | `margin_type: fimbriate` | — |
| 微皱 | ruffled | `margin_type: ruffled` | — |
| 具腺毛 | glandular | `margin_type: glandular` | 边缘有腺毛 |

### 8.5 脉序（venation）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 平行脉 | parallel | `venation: parallel` | 单子叶类 |
| 羽状脉 | pinnate | `venation: pinnate` | 单侧脉 |
| 掌状脉 | palmate | `venation: palmate` | — |
| 放射脉 | radiate | `venation: radiate` | — |
| 纵向粗脉 | longitudinal | `venation: longitudinal` | — |
| 隐脉 | invisible | `venation: invisible` | — |
| 网状脉 | reticulate | `venation: reticulate` | **叶片新增** |
| 三出脉 | triplinerved | `venation: triplinerved` | **叶片新增** |
| 羽状半裂脉 | pinnatifid | `venation: pinnatifid` | **叶片新增** |
| 掌状半裂脉 | palmatifid | `venation: palmatifid` | **叶片新增** |
| 中脉 | midrib | `venation.midrib_count` | 数量 |
| 侧脉 | lateral vein | `venation.secondary_vein_count` | 数量 |
| 脉端聚集 | brochidodromous | `venation.brochidodromous` | **叶片新增** |
| 直出脉 | eucamptodromous | `venation.eucamptodromous` | **叶片新增** |

### 8.6 毛被与表面（indumentum & surface）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 无毛 | glabrous | `trichome_density: 0` | — |
| 被毛 | pubescent | `trichome_density > 0` | — |
| 柔毛 | villous | `trichome_type: villous` | 长软毛 |
| 绒毛 | tomentose | `trichome_type: tomentose` | 密毡毛 |
| 腺毛 | glandular_hairy | `trichome_type: glandular_hairy` | — |
| 糙毛 | hispid | `trichome_type: hispid` | 硬毛 |
| 星状毛 | stellate | `trichome_type: stellate` | — |
| 鳞片 | lepidote | `trichome_type: lepidote` | — |
| 无毛被 | glabrous | `surface_quality: smooth` | — |
| 蜡质 | waxy | `surface_quality: waxy` | — |
| 光泽 | glossy | `surface_quality: glossy` | — |
| 绒面 | velvety | `surface_quality: velvety` | — |
| 肉质 | succulent | `surface_quality: succulent` | — |
| 薄膜质 | thin_membranous | `surface_quality: thin_membranous` | — |
| 半透明 | translucent | `surface_quality: translucent` | — |
| 皱质 | wrinkled | `surface_quality: wrinkled` | — |
| 粗糙 | rough | `surface_quality: rough` | **新增** |
| 具棱 | ribbed | `surface_quality: ribbed` | **新增**（果实 / 茎） |
| 具瘤 | warty | `surface_quality: warty` | **新增**（果实） |
| 粉被 | farinose | `surface_quality: farinose` | **新增** |
| 黏质 | viscid | `surface_quality: viscid` | **新增** |
| 革质 | coriaceous | `surface_quality: coriaceous` | **新增**（叶） |
| 膜质 | membranous | `surface_quality: membranous` | **新增**（叶） |

### 8.7 果实类型（fruit type）

| 中文术语 | English | 枚举 code | 备注 |
|---|---|---|---|
| 蓇葖果 | follicle | `fruit_type: fruit_follicle` | 单心皮，一缝开裂 |
| 蒴果 | capsule | `fruit_type: fruit_capsule` | 多心皮，多缝开裂 |
| 瘦果 | achene | `fruit_type: fruit_achene` | 小型闭果 |
| 坚果 | nut | `fruit_type: fruit_nut` | 硬壳 |
| 核果 | drupe | `fruit_type: fruit_drupe` | 有硬核 |
| 浆果 | berry | `fruit_type: fruit_berry` | 多汁无硬核 |
| 瓠果 | pepo | `fruit_type: fruit_pepo` | 葫芦科 |
| 翅果 | samara | `fruit_type: fruit_samara` | 带翅 |
| 裂果 | schizocarp | `fruit_type: fruit_schizocarp` | 分离成小果 |
| 梨果 | pome | `fruit_type: fruit_pome` | 苹果属 |
| 隐花果 | fig | `fruit_type: fruit_fig` | — |
| 聚合果 | aggregate fruit | `fruit_type: fruit_aggregate` | 单花多心皮 |
| 复果 | multiple fruit | `fruit_type: fruit_multiple` | 多花合生 |
| 蒴果·孔裂 | poricidal | `dehiscent: poricidal` | — |
| 蒴果·横裂 | transverse | `dehiscent: transverse` | — |
| 蒴果·纵裂 | longitudinal | `dehiscent: longitudinal` | — |
| 环裂 | circumscissile | `dehiscent: circumscissile` | — |
| 不开裂 | indehiscent | `dehiscent: none` | — |

### 8.8 种子形状与结构（seed）

| 中文术语 | English | 枚举 code | 备注 |
|---|---|---|---|
| 肾形 | reniform | `seed_shape: reniform` | — |
| 圆形 | spherical | `seed_shape: spherical` | — |
| 椭圆形 | elliptic | `seed_shape: elliptic` | — |
| 长圆形 | oblong | `seed_shape: oblong` | — |
| 扁球形 | oblate | `seed_shape: oblate` | — |
| 透镜形 | lenticular | `seed_shape: lenticular` | — |
| 心形 | cordate | `seed_shape: cordate` | — |
| 倒卵形 | obovate | `seed_shape: obovate` | — |
| 三角锥形 | pyramidal | `seed_shape: pyramidal` | — |
| 香蕉形 | banana | `seed_shape: banana` | — |
| 圆盘状 | discoid | `seed_shape: discoid` | — |
| 针状 | acicular | `seed_shape: acicular` | — |
| 种子脐 | hilum | `hilum_type` | 疤痕 |
| 种孔 | micropyle | `micropyle_type` | — |
| 种阜 | caruncle | `has_caruncle` | — |
| 种翅 | wing | `wing_type` | — |
| 冠毛 | pappus | `has_tuft` | — |

### 8.9 种皮与果实表面纹理（seed coat / fruit surface）

| 中文术语 | English | 枚举 code | 备注 |
|---|---|---|---|
| 光滑 | smooth | `surface_texture: smooth` | — |
| 网纹 | reticulate | `surface_texture: reticulate` | — |
| 具瘤 | tuberculate | `surface_texture: tuberculate` | — |
| 具疣 | verrucose | `surface_texture: verrucose` | — |
| 具刺 | spiny | `surface_texture: spiny` | — |
| 具棱 | ribbed | `surface_texture: ribbed` | — |
| 斑点状 | maculate | `surface_texture: maculate` | — |
| 条纹状 | striate | `surface_texture: striate` | — |
| 蜂窝状 | foveolate | `surface_texture: foveolate` | — |
| 皱缩 | rugose | `surface_texture: rugose` | — |

### 8.10 花被与花器官排列（floral）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 花被片 | tepal | `organ_code: tepal` | — |
| 萼片 | sepal | `organ_code: sepal` | — |
| 花瓣 | petal | `organ_code: petal` | — |
| 舌片 | ligule | `organ_code: ligule` | — |
| 小花 | floret | `organ_code: floret` | — |
| 苞片 | bract | `organ_code: bract` | — |
| 总苞片 | involucre | `attachment.bract_position: involucre` | — |
| 小苞片 | subtend bract | `attachment.bract_position: subtend` | — |
| 雄蕊 | stamen | `organ_code: stamen` | — |
| 花丝 | filament | `organ_code: filament` | — |
| 花药 | anther | `organ_code: anther` | — |
| 心皮 | carpel | `organ_code: carpel` | — |
| 子房 | ovary | `organ_code: ovary` | — |
| 花柱 | style | `organ_code: style` | — |
| 柱头 | stigma | `organ_code: stigma` | — |
| 花托 | receptacle | `organ_code: receptacle` | — |
| 花梗 | pedicel | `organ_code: pedicel` | — |
| 辐射对称 | actinomorphic | `symmetry: actinomorphic` | — |
| 两侧对称 | zygomorphic | `symmetry: zygomorphic` | — |
| 离瓣 | polypetalous | `fusion_mode: polypetalous` | **新增** |
| 合瓣 | sympetalous | `fusion_mode: sympetalous` | **新增** |
| 离萼 | polysepalous | `fusion_mode: polysepalous` | **新增** |
| 合萼 | gamosepalous | `fusion_mode: gamosepalous` | **新增** |
| 旗瓣 | standard | `petal_role: standard` | **新增**（蝶形花） |
| 翼瓣 | wing | `petal_role: wing` | **新增**（蝶形花） |
| 龙骨瓣 | keel | `petal_role: keel` | **新增**（蝶形花） |
| 唇瓣 | lip | `petal_role: lip` | **新增**（唇形花） |
| 假隔膜 | false_septum | `fruit.has_false_septum` | **新增** |

### 8.11 果实与种子之外：茎 / 根 / 株型（stem, root, habit）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 直立 | erect | `stem.orientation: erect` | — |
| 斜升 | ascending | `stem.orientation: ascending` | — |
| 平卧 | prostrate | `stem.orientation: prostrate` | — |
| 匍匐 | creeping | `stem.orientation: creeping` | — |
| 攀援 | climbing | `stem.orientation: climbing` | — |
| 缠绕 | twining | `stem.orientation: twining` | — |
| 圆柱形 | terete | `stem.cross_section: terete` | — |
| 三棱形 | trigonous | `stem.cross_section: trigonous` | — |
| 四棱形 | quadrangular | `stem.cross_section: quadrangular` | — |
| 多棱形 | angular | `stem.cross_section: angular` | — |
| 有槽 | grooved | `stem.cross_section: grooved` | — |
| 直根 | taproot | `root.root_system_type: taproot` | — |
| 须根系 | fibrous | `root.root_system_type: fibrous` | — |
| 块根 | tuberous | `root.root_system_type: tuberous` | — |
| 根茎 | rhizome | `organ_code: rhizome` | — |
| 鳞茎 | bulb | `organ_code: bulb` | — |
| 球茎 | corm | `organ_code: corm` | — |
| 块茎 | tuber | `organ_code: tuber` | — |
| 树 | tree | `habit: tree` | — |
| 灌木 | shrub | `habit: shrub` | — |
| 亚灌木 | subshrub | `habit: subshrub` | — |
| 草本 | herb | `habit: herb` | — |
| 藤本 | vine | `habit: vine` | — |
| 莲座状 | rosette | `habit: rosette` | — |
| 多肉 | succulent | `habit: succulent` | — |
| 禾草 | grass | `habit: grass` | — |
| 单轴分枝 | monopodial | `branching_pattern: monopodial` | — |
| 合轴分枝 | sympodial | `branching_pattern: sympodial` | — |
| 二叉分枝 | dichotomous | `branching_pattern: dichotomous` | — |
| 轮生分枝 | whorled | `branching_pattern: whorled` | — |
| 塔形 | fastigiate | `branching_pattern: fastigiate` | — |
| 长枝（营养枝） | long shoot | `shoot_type: long_shoot`（`assembly.spur_level` 未指向时的默认） | 节间正常、负责扩展 |
| 短枝（簇生枝） | spur / dwarf shoot | `shoot_type: spur`（`assembly.spur_level=k` 时第 k 级） | 节间极短、多节挤一起，每节 1 叶，成叶簇/花簇；词表 `shoot_type`，详见 docs/162 |
| 互生 | alternate | `phyllotaxis: alternate` | — |
| 对生 | opposite | `phyllotaxis: opposite` | — |
| 轮生 | whorled | `phyllotaxis: whorled` | — |
| 二列互生 | distichous | `phyllotaxis: distichous` | — |
| 螺旋 | spiral | `phyllotaxis: spiral` | 137.5° |

### 8.12 花序（inflorescence）

| 中文术语 | English | 枚举 code | 备注 |
|---|---|---|---|
| 总状花序 | raceme | `inflorescence_type: inflorescence_raceme` | — |
| 穗状花序 | spike | `inflorescence_type: inflorescence_spike` | — |
| 圆锥花序 | panicle | `inflorescence_type: inflorescence_panicle` | — |
| 伞形花序 | umbel | `inflorescence_type: inflorescence_umbel` | — |
| 头状花序 | capitulum | `inflorescence_type: inflorescence_capitulum` | — |
| 聚伞花序 | cyme | `inflorescence_type: inflorescence_cyme` | — |
| 轮伞花序 | verticillaster | `inflorescence_type: inflorescence_verticillaster` | — |
| 圆锥聚伞花序 | thyrse | `inflorescence_type: inflorescence_thyrse` | — |
| 向顶开花 | acropetal | `open_order: acropetal` | — |
| 向基开花 | basipetal | `open_order: basipetal` | — |
| 向心开花 | centripetal | `open_order: centripetal` | — |
| 顶生 | terminal | `attachment_type: terminal` | — |
| 腋生 | axillary | `attachment_type: axillary` | — |

### 8.13 通用形态（叶形、叶基、叶尖补充）

| 中文术语 | English | 字段 / 枚举 code | 备注 |
|---|---|---|---|
| 掌状分裂 | palmately lobed | `lamina.lobe_type: palmate` | — |
| 羽状分裂 | pinnately lobed | `lamina.lobe_type: pinnate` | — |
| 掌状深裂 | palmatifid | `lamina.lobe_type: palmatifid` | — |
| 羽状深裂 | pinnatifid | `lamina.lobe_type: pinnatifid` | — |
| 全缘羽裂 | pinnatisect | `lamina.lobe_type: pinnatisect` | — |
| 复叶 | compound | `lamina.is_compound: true` | 需 `lamina.compound_type` |
| 羽状复叶 | pinnate_compound | `compound_type: pinnate_compound` | — |
| 掌状复叶 | palmate_compound | `compound_type: palmate_compound` | — |
| 三出复叶 | trifoliate | `compound_type: trifoliate` | — |
| 单叶 | simple | `lamina.is_compound: false` | — |
| 无托叶 | exstipulate | `lamina.has_stipule: false` | — |
| 托叶 | stipule | `lamina.has_stipule: true` | — |
| 叶柄 | petiole | `organ_code: petiole` | — |
| 叶轴 | rachis | `lamina.has_rachis` | 复叶 |
| 叶柄长度比 | petiole ratio | `lamina.petiole_length_ratio` | 相对叶长 |

### 8.14 术语映射表使用规则

| 编号 | 规则 |
|---|---|
| **T-01** | 本表是**唯一权威语义来源**。任何枚举值必须能在此表中找到条目。 |
| **T-02** | 标注「**新增**」的词条是本次为非花瓣器官扩展的；标注「—」的是既有 petal v0.4 已有的（原样继承）。 |
| **T-03** | 本表中的枚举 code 若与既有 petal v0.4 同名，**值必须完全一致**（不得改写、不得增删）。冲突时以既有 v0.4 为准，本表修正。 |
| **T-04** | 新增词条进入 schema 时，`enum` 顺序按本表出现顺序（便于 diff 校验）。 |
| **T-05** | 词条「备注」列若含程序化提示（如"菊科舌片典型"），说明该枚举值的**典型应用场景**，不构成对该物种的断言。 |

---

## 9. 枚举词表导出（供 TF3 / TF4）

> **说明**：以下是**导出格式示例 + 既有 petal 继承部分**（必须一致的部分）。新增部分的完整清单见 §8，由 TF3 从 §8 生成。
> **本节不重复 §8 全文**，避免两处维护产生漂移。TF3 的流程应是：**从 §8 表格解析生成 JSON 词表**，而不是手抄本节。

```json
{
  "_meta": {
    "source": "docs/01-organ-taxonomy.md §8",
    "schema_version": "v1.0",
    "note": "既有 petal v0.4 继承部分的值不可改动；新增部分见 §8 表格"
  },
  "outline_shape": ["ovate", "obovate", "lanceolate", "oblanceolate", "elliptic",
                    "orbicular", "spatulate", "ligulate", "cordate", "oblique",
                    "triangular", "rhombic", "obtriangular", "flabellate",
                    "semicircular", "peltate", "sagittate", "hastate"],
  "apex": ["obtuse", "rounded", "acute", "acuminate", "caudate", "cuspidate",
           "mucronate", "emarginate", "retuse", "truncate", "obcordate",
           "tridentate", "bifid", "fimbriate", "erose"],
  "base": ["cuneate", "rounded", "cordate", "truncate", "oblique", "attenuate",
           "clawed", "auriculate", "hastate", "sagittate", "acuminate",
           "peltate", "cucullate"],
  "margin_type": ["entire", "serrate", "serrulate", "crenate", "crenulate",
                  "dentate", "undulate", "crisped", "sinuolate", "involute",
                  "revolute", "lobed", "cleft", "parted", "lacerate",
                  "fimbriate", "ruffled", "glandular"],
  "venation": ["parallel", "pinnate", "palmate", "radiate", "longitudinal",
               "invisible", "reticulate", "triplinerved", "pinnatifid", "palmatifid"],
  "symmetry": ["symmetric", "asymmetric", "oblique_base", "actinomorphic", "zygomorphic"],
  "orientation": ["apex_up", "base_up", "tip_down", "horizontal", "radial", "free"],
  "face": ["adaxial", "abaxial", "both", "n_a"],
  "uv_mode": ["full", "mirrored_half"],
  "epidermal_cell": ["conical", "flat_striated", "smooth", "trichome"],
  "surface_quality": ["waxy", "glossy", "velvety", "succulent", "thin_membranous",
                      "translucent", "wrinkled", "rough", "ribbed", "warty",
                      "farinose", "viscid", "coriaceous", "membranous"],
  "pigment_class": ["anthocyanin", "carotenoid", "flavonoid", "betalain",
                    "chlorophyll", "achromatic"],
  "gradient_axis": ["none", "base_to_apex", "margin_to_center", "apex_to_base"],
  "pattern_type": ["none", "spots", "stripes", "radial_lines", "blotch",
                   "bullseye", "band", "speckle", "cluster"],
  "pattern_position": ["base", "middle", "apex", "margin", "whole"],
  "spot_shape": ["round", "oval", "irregular", "elongated"],
  "stripe_direction": ["parallel", "radial", "diagonal"],
  "cup_shape": ["flat", "cup", "revolute", "galeate"],
  "striation_direction": ["none", "parallel", "radiate", "random"],
  "sheen_distribution": ["uniform", "base", "margin"],
  "vein_color_mode": ["darker", "lighter", "same"],
  "orientation": ["apex_up", "base_up", "tip_down", "horizontal", "radial", "free"],
  "face": ["adaxial", "abaxial", "both", "n_a"],
  "uv_mode": ["full", "mirrored_half"],
  "color_space": ["hsl_srgb", "srgb", "linear_srgb"],
  "confidence_level": ["A", "B", "C", "D"],
  "source_type": ["measurement", "capture_rig", "photo", "herbarium_specimen",
                 "flora", "monograph", "database", "literature",
                 "engineering_estimate", "ai_generated", "artist_reference",
                 "community", "template", "derived"],
  "license": ["public_domain", "cc0", "cc_by", "cc_by_sa", "cc_by_nc",
              "cc_by_nd", "all_rights_reserved", "citation_only", "internal"],
  "count_distribution_shape": ["fixed", "uniform", "triangular", "binomial",
                               "normal", "poisson", "weighted"],
  "distribution_method": ["none", "uniform_grid", "jittered_grid", "poisson_disk",
                          "fibonacci", "phyllotaxis", "clustered", "hierarchy"],
  "distribution_domain": ["receptacle_surface", "sphere", "cylinder",
                          "hemisphere", "volume", "plane"],
  "field_kind": ["none", "constant", "sine_1d", "triangle_wave", "sawtooth",
                 "fractal_noise", "perlin", "simplex", "value_noise", "worley",
                 "gradient", "radial_field", "spline", "domain_warp", "voronoi_cells"],
  "spline_interpolation": ["linear", "catmull_rom", "bezier", "cubic",
                           "bspline", "chordal", "step"],
  "estimate_basis": ["family_typical", "congeneric", "congeneric_morph",
                     "aesthetic_default", "derived", "measured", "template_default"]
}
```

**TF3 生成规则**：
1. 上表 JSON 是**既有 petal 继承部分**（前 3 组 + 后面若干组）——**逐字不得改动**。
2. §8 中标注「**新增**」的词条按同样格式追加到对应组。
3. TF3 产出 `enums.json` 后，**必须**与从 §8 解析出的期望词表做 diff，结果为空才算通过。

### 9.1 全局词表 vs 器官子集（重要规则）

**结论：§8 是「全局规范词表（canonical vocabulary）」；各器官 schema 的 enum 是它的「子集（subset）」。二者是包含关系，不是两套并列词表。**

| 层 | 内容 | 约束 |
|---|---|---|
| **全局层（§8 + §9 导出）** | 全项目可用的形态术语全集 | **唯一权威**。任何新枚举值必须先进入这一层 |
| **器官层（各 `*.schema.json` 的 enum）** | 该器官实际会用到的子集 | **必须是全局层的子集**：每个值都必须在 §8 中有条目 |

**硬规则**：

1. **子集规则**：器官 schema 里出现的每个枚举值，都必须能在 §8 找到对应条目。**不允许出现 §8 之外的"器官专属新词"**（TF2 如需新词，先提给架构师入 §8，再由 TF3 落 schema）。
2. **允许窄化**：器官可以只取全局词表的一部分。例如：
   - `petal.schema.json` 的 `outline_shape` = 全局的 18 值中与花瓣相关的 10 值（原 petal v0.4 值域，**值不得变**）；
   - `leaf.schema.json` 的 `outline_shape` = 全局词表中与叶片相关的子集。
   - 窄化**不是**另立词表，只是取子集。
3. **禁止同义**：不得出现 `ovate`（全局）与 `ovoid_leaf`（器官层）这类同一概念两个 code 的情况。
4. **既有 petal 值域优先**：凡既有 petal v0.4 已有值域的字段，器官 schema 取值必须**包含**全部原值（只可增不可减，且原值拼写与相对顺序不变）。
5. **CI diff 口径**：校验器做的是**「器官值集 ⊆ 全局值集」**（子集检查），不是**「器官值集 == 全局值集」**（相等检查）。两者都通过才算合规。

**落地方式**：建议各器官 schema 通过 `$ref` 引用全局枚举定义（如 `_common/v1.0#/$defs/outlineShape`），而非各自内联一份列表；若因器官子集需要内联，必须在 schema 中标注 `"x-vocabulary-source": "docs/01-organ-taxonomy.md §8"` 以便追溯。

---

## 10. 与既有 petal v0.4 的术语对齐

### 10.1 继承清单（**值不得改动**）

既有 petal v0.4 的以下枚举，在本体系中原样继承（详见 §9 的 JSON 与 `00-meta-conventions.md` §11.1）：

`outline_shape`（原 10 值）、`apex`（原 8 值）、`base`（原 7 值）、`margin_type`（原 11 值）、`venation`（原 6 值）、`symmetry`（原 3 值）、`epidermal_cell`（原 4 值）、`surface_quality`（原 7 值）、`pigment_class`（原 6 值）、`gradient_axis`（原 4 值）、`pattern_type`（原 9 值）、`pattern_position`（原 5 值）、`spot_shape`（原 4 值）、`stripe_direction`（原 3 值）、`cup_shape`（原 4 值）、`striation_direction`（原 4 值）、`sheen_distribution`（原 3 值）、`vein_color_mode`（原 3 值）。

**重要**：本表中的「新增」词条**只追加、不替换**。例如 `apex` 从 8 值扩到 15 值，既有 8 个值的位置与拼写不变。

### 10.2 既有 petal v0.4 §12.5 的术语错位案例 → 本体系的处理

| 案例 | 既有处理 | 本体系 | `organ_code` | `organ_note`（必须写） |
|---|---|---|---|---|
| 栀子（合瓣花冠裂片） | `organ_type: petal` + 备注合瓣起源 | 保留兼容字段，新字段 | `petal`（或 `corolla_tube` + 裂片） | "合瓣花冠裂片，非离瓣花瓣" |
| 向日葵（舌状花舌片） | `organ_type: petal` + 备注器官来源 | 独立 code | `ligule` | "头状花序舌状花的舌片，非真花瓣" |
| 紫锥菊（舌状单片） | 同上 | 同上 | `ligule` | 同上 |
| 三角梅（苞片） | `organ_type: bract` | 不变 | `bract` | "苞片，非花瓣" |
| 唇形科（唇瓣） | 既有体系不覆盖 | 独立 code + 角色字段 | `petal` | "唇形花冠唇瓣；`petal_role: lip`" |
| 蝶形科（旗 / 翼 / 龙骨） | 既有体系不覆盖 | 独立 code + 角色字段 | `petal` | "蝶形花冠；`petal_role` 区分" |

**规则**：`organ_note` **必填**，且必须写明器官的真实解剖来源。禁止用 `petal` 这个 code 掩盖"其实是舌片 / 裂片"的事实。

### 10.3 与既有 SOP §2.3 黑名单的对齐

既有 `petal-texture-production-standard.md` §2.3 的黑名单（AI 生图场景）在本体系中转化为**结构性建模限制**：

| 既有黑名单 | 原因 | 本体系对应处理 |
|---|---|---|
| B-1 小瓣聚生（樱花、梅花、海棠…） | 模型强先验补花蕊 | 花拆为 `petal` 单瓣 + `stamen` 单元，各自单片建模 |
| B-2 多瓣聚拢（莲花、山茶、牡丹…） | 模型画整朵 | 同上；`petal` 单瓣 + `flower` 装配 |
| B-3 合瓣长筒（牵牛、鸢尾、唇形科…） | 绿管剥不掉 | 裂片按 `petal` 建模（**剥离掉花冠筒**）+ `corolla_tube` 独立建模 |
| B-4 固定结构附属物（花烛等） | 肉穗柱剥不掉 | 佛焰苞按 `bract` + `spadix` 概念处理（`corolla_tube` 近似） |

**结论**：既有 SOP 的黑名单**不是"这些物种不能做"，而是"这些物种不能按整朵贴图做"**。本体系用「单器官建档 + 装配」彻底解决。

---

## 附录 A 器官 code 速查卡

```
根    root       rhizome
茎    stem       branch      thorn       tendril      bulb      corm      tuber
叶    leaf       lamina      petiole
花    flower     petal       sepal       ligule       floret    tepal
               corolla_tube bract
      stamen     filament    anther
      carpel     ovary       style       stigma
      receptacle pedicel
果实  fruit      fruit_follicle  fruit_capsule  fruit_achene  fruit_nut
      fruit_drupe  fruit_berry   fruit_pepo     fruit_samara
      fruit_schizocarp  fruit_pome  fruit_fig   fruit_aggregate
      fruit_multiple
花蕾  bud
种子  seed
花序  inflorescence  inflorescence_raceme  inflorescence_spike
      inflorescence_panicle  inflorescence_umbel  inflorescence_capitulum
      inflorescence_cyme  inflorescence_verticillaster  inflorescence_thyrse
整株  whole_plant
```

**共 34 个一级 code + 13 个果实细分 + 8 个花序细分。**

---

## 附录 B 下游使用指引

### B.1 给 TF2（器官参数表）

1. 按 §2.2 取 `organ_code`，按 §3.4 取模块适用性，按 §3.2 取黑名单约束。
2. 字段名必须用 `00-meta-conventions.md` §7.1 的命名；类型按 §3.1 判定。
3. 枚举值只能来自 §8 的词表（既有 petal 继承部分见 §10.1）。
4. **不要**为黑名单项设计参数。
5. **不要**填物种数据（本项目只建模板）。

### B.2 给 TF3（JSON Schema）

1. 顶层结构照 `00-meta-conventions.md` §13。
2. `organ_code` 的 `enum` = §2.2.1 + §2.2.2 + §2.2.3 的 code 全表。
3. 各枚举的 `enum` 列表从 §8 解析生成；继承部分与 §9 JSON **逐字一致**。
4. 必填 / 可选 / 不适用按 §3.4；用 `not` / `additionalProperties` 表达"不适用模块不得出现"。
5. `null` 允许范围按 `00-meta-conventions.md` §4.1；必填字段若允许 `null`，用 `oneOf` 表达"值 或 null"。
6. 带 `confidence` 的字段值类型为 `{ value, confidence, evidence?, estimate_basis?, tolerance? }`。

### B.3 给 TF4（数据库 / 模板）

1. 器官 code 表 → 器官维度表（organ_code 是外键）。
2. 枚举词表 → 查找表 + CHECK 约束。
3. `confidence` → 独立列；`evidence` → 独立表（`field` 路径 + 外键）。
4. 装配档案按 §5 的 6 类接口参数建表；`whorls` 用 JSONB 或行表（`whorl_index`）。
5. 模板实例化：档案 + `global_seed` + 覆盖值 → 实例（`00-meta-conventions.md` §6.1 路径派生种子）。

### B.4 给美术 / 贴图生产

1. 贴图规格照 `00-meta-conventions.md` §9。
2. **朝向按器官类型变体**（§3.3 表 / 00 §9.3），特别是**根是唯一尖端朝下的器官**。
3. 单叶贴图**去叶柄**，瓣基 / 叶基边缘必须干净（沿用既有 SOP 经验）。
4. Class-A（单器官）纯黑底；Class-B（组合体）中性灰底。

---

**—— 文档结束 ——**

*本文档与 `00-meta-conventions.md` 共同构成 TF1 总纲。器官 code 全表与术语映射表是全项目契约，任何变更走 `00-meta-conventions.md` §15 流程。*
