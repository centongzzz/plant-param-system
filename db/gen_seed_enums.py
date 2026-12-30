#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
db/gen_seed_enums.py — 从 schemas/enums/*.json 生成 db/seed_enums.sql

为什么需要生成器
    枚举词表的权威定义在 schemas/enums/（organ-schemas 的领域）。
    手写一份 SQL 副本必然与它漂移。生成器保证：
      · seed_enums.sql 的 enum_ref 集合 == schemas/enums/ 的文件名集合
      · 每个 (enum_ref, value) 与 JSON 完全一致（含 label_cn/label_en/program_hint/default）
      · 重复生成结果稳定（幂等）

用法
    python3 db/gen_seed_enums.py            # 写 db/seed_enums.sql
    python3 db/gen_seed_enums.py --check    # 只校验，不写；不一致时退出码 1

生成器只搬运「结构常量」，不引入任何物种数据。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DB_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = DB_DIR.parent
ENUM_DIR = PROJECT_ROOT / "schemas" / "enums"
OUT_SQL = DB_DIR / "seed_enums.sql"

# ── 器官定义表 ─────────────────────────────────────────────────────────────
#    权威来源: docs/01-organ-taxonomy.md §2.2（34 一级 + 13 果实细分 + 8 花序细分 = 55）
#    层级（根/茎/叶/花被/雄蕊/雌蕊/花/果实/种子/花序/整株）、建模级别、可剥离
#    取自 §2.2.1；瓣片类标记取自 §4.5。
#    列: code, 中文名, 英文名, 层级, 建模级别, 可剥离, category, parent_code,
#        贴图背景, 网格, 分辨率, schema_path, 排序, 备注
ORGAN_ROWS = [
    # ---- 根 / 茎 / 叶 ----
    ("root",            "根",         "root",            "根",   "3d",      0, "vegetative_root",    None,                "black",        "1x1", 1024, "schemas/root.schema.json",            10, ""),
    ("rhizome",         "根茎",       "rhizome",         "根",   "3d",      0, "vegetative_root",    None,                "black",        "1x1", 1024, "schemas/rhizome.schema.json",            11, ""),
    ("stem",            "茎",         "stem",            "茎",   "3d",      0, "vegetative_stem",    None,                "black",        "1x1", 1024, "schemas/stem.schema.json",            12, ""),
    ("branch",          "枝",         "branch",          "茎",   "3d",      0, "vegetative_stem",    None,                "black",        "1x1", 1024, "schemas/stem.schema.json",            13, ""),
    ("thorn",           "刺",         "thorn",           "茎",   "3d",      0, "vegetative_stem",    None,                "black",        "1x1", 1024, "schemas/thorn.schema.json",            14, ""),
    ("tendril",         "卷须",       "tendril",         "茎",   "3d",      0, "vegetative_stem",    None,                "black",        "1x1", 1024, "schemas/tendril.schema.json",            15, ""),
    ("bulb",            "鳞茎",       "bulb",            "茎",   "3d",      0, "vegetative_stem",    None,                "black",        "1x1", 1024, "schemas/bulb.schema.json",            16, ""),
    ("corm",            "球茎",       "corm",            "茎",   "3d",      0, "vegetative_stem",    None,                "black",        "1x1", 1024, "schemas/corm.schema.json",            17, ""),
    ("tuber",           "块茎",       "tuber",           "茎",   "3d",      0, "vegetative_stem",    None,                "black",        "1x1", 1024, "schemas/tuber.schema.json",            18, ""),
    ("leaf",            "叶（整叶，含叶柄）", "leaf",     "叶",   "2d+3d",  1, "vegetative_leaf",    None,                "black",        "3x3", 2048, "schemas/leaf.schema.json",            20, "整叶含叶柄；单叶特写另用 lamina"),
    ("lamina",          "叶片（叶身，不含叶柄）", "leaf blade", "叶", "2d+3d", 1, "vegetative_leaf",  None,                "black",        "3x3", 2048, "schemas/leaf.schema.json",            21, "叶身；与「瓣片类」分类概念不同，注意区分"),
    ("petiole",         "叶柄",       "petiole",         "叶",   "3d",      0, "vegetative_leaf",    None,                "black",        "1x1", 1024, "schemas/leaf.schema.json",            22, ""),
    # ---- 花（整朵 / 装配体）----
    ("flower",          "花（整朵）", "flower",          "花",   "assembly", 0, "reproductive_flower", None,               "neutral_gray", "1x1", 2048, "schemas/flower.schema.json",         30, "装配体；由各花被/雄蕊/雌蕊器官组合"),
    # ---- 瓣片类（6 个共用同一套 8 模块参数结构，§4）----
    ("petal",           "花瓣",       "petal",           "花被", "2d+3d",  1, "reproductive_flower", None,                "black",        "3x3", 2048, "schemas/petal.schema.json",          40, "瓣片类；专有字段 attachment.whorl"),
    ("sepal",           "萼片",       "sepal",           "花被", "2d+3d",  1, "reproductive_flower", None,                "black",        "3x3", 2048, "schemas/petal.schema.json",          41, "瓣片类；专有字段 attachment.whorl / fusion_depth"),
    ("ligule",          "舌片",       "ligule",          "花被", "2d+3d",  1, "reproductive_flower", None,                "black",        "3x3", 2048, "schemas/petal.schema.json",          42, "瓣片类；专有字段 attachment.throat_length"),
    ("floret",          "小花",       "floret",          "花被", "2d+3d",  1, "reproductive_flower", None,                "black",        "3x3", 2048, "schemas/petal.schema.json",          43, "瓣片类；专有字段 attachment.rays_count"),
    ("tepal",           "被片",       "tepal",           "花被", "2d+3d",  1, "reproductive_flower", None,                "black",        "3x3", 2048, "schemas/petal.schema.json",          44, "瓣片类；无专有字段"),
    ("bract",           "苞片",       "bract",           "花",   "2d+3d",  1, "reproductive_flower", None,                "black",        "3x3", 2048, "schemas/petal.schema.json",          45, "瓣片类；专有字段 attachment.bract_position"),
    ("corolla_tube",    "花冠筒",     "corolla tube",    "花被", "3d",      0, "reproductive_flower", None,                "black",        "1x1", 1024, "schemas/corolla_tube.schema.json",          46, "管状体不可 2D 平铺（黑名单）"),
    # ---- 雄蕊 ----
    ("stamen",          "雄蕊（花丝 + 花药）", "stamen", "雄蕊", "3d",  0, "reproductive_flower", None,                "black",        "1x1", 1024, "schemas/stamen.schema.json",          50, ""),
    ("filament",        "花丝",       "filament",        "雄蕊", "3d",      0, "reproductive_flower", None,                "black",        "1x1", 1024, "schemas/filament.schema.json",          51, ""),
    ("anther",          "花药",       "anther",          "雄蕊", "3d+2d",  1, "reproductive_flower", None,                "black",        "3x3", 2048, "schemas/anther.schema.json",          52, ""),
    # ---- 雌蕊 ----
    ("carpel",          "心皮",       "carpel",          "雌蕊", "3d",      0, "reproductive_flower", None,                "black",        "1x1", 1024, "schemas/carpel.schema.json",          60, ""),
    ("ovary",           "子房",       "ovary",           "雌蕊", "3d",      0, "reproductive_flower", None,                "black",        "1x1", 1024, "schemas/ovary.schema.json",          61, ""),
    ("style",           "花柱",       "style",           "雌蕊", "3d",      0, "reproductive_flower", None,                "black",        "1x1", 1024, "schemas/style.schema.json",          62, ""),
    ("stigma",          "柱头",       "stigma",          "雌蕊", "3d",      0, "reproductive_flower", None,                "black",        "1x1", 1024, "schemas/stigma.schema.json",          63, ""),
    # ---- 花其它 ----
    ("receptacle",      "花托",       "receptacle",      "花",   "3d",      0, "reproductive_flower", None,                "black",        "1x1", 1024, "schemas/receptacle.schema.json",          70, ""),
    ("pedicel",         "花梗",       "pedicel",         "花",   "3d",      0, "structural",         None,                "black",        "1x1", 1024, "schemas/pedicel.schema.json",            71, ""),
    ("bud",             "花蕾",       "bud",             "花",   "3d+2d",  1, "reproductive_flower", None,                "black",        "3x3", 2048, "schemas/bud.schema.json",          72, ""),
    # ---- 果实（总称 + 13 细分）----
    ("fruit",           "果实（总称）", "fruit",         "果实", "3d+2d",  1, "reproductive_fruit",  None,                "black",        "3x3", 2048, "schemas/fruit.schema.json",          80, "果实类型既是枚举字段 fruit.fruit_type，也可细化为 organ_code（§2.2.4 R-3）"),
    ("fruit_follicle",  "蓇葖果",     "follicle",        "果实", "3d+2d",  1, "reproductive_fruit",  "fruit",            "black",        "3x3", 2048, "schemas/fruit.schema.json",          81, "F1 单果·开裂"),
    ("fruit_capsule",   "蒴果",       "capsule",         "果实", "3d+2d",  1, "reproductive_fruit",  "fruit",            "black",        "3x3", 2048, "schemas/fruit.schema.json",          82, "F2 单果·开裂"),
    ("fruit_achene",    "瘦果",       "achene",          "果实", "3d+2d",  1, "reproductive_fruit",  "fruit",            "black",        "3x3", 2048, "schemas/fruit.schema.json",          83, "F3 单果·闭果"),
    ("fruit_nut",       "坚果",       "nut",             "果实", "3d+2d",  1, "reproductive_fruit",  "fruit",            "black",        "3x3", 2048, "schemas/fruit.schema.json",          84, "F4 单果·闭果"),
    ("fruit_drupe",     "核果",       "drupe",           "果实", "3d+2d",  1, "reproductive_fruit",  "fruit",            "black",        "3x3", 2048, "schemas/fruit.schema.json",          85, "F5 单果·闭果"),
    ("fruit_berry",     "浆果",       "berry",           "果实", "3d+2d",  1, "reproductive_fruit",  "fruit",            "black",        "3x3", 2048, "schemas/fruit.schema.json",          86, "F6 单果·闭果"),
    ("fruit_pepo",      "瓠果",       "pepo",            "果实", "3d+2d",  1, "reproductive_fruit",  "fruit",            "black",        "3x3", 2048, "schemas/fruit.schema.json",          87, "F7 单果·闭果"),
    ("fruit_samara",    "翅果",       "samara",          "果实", "3d+2d",  1, "reproductive_fruit",  "fruit",            "black",        "3x3", 2048, "schemas/fruit.schema.json",          88, "F8 单果·闭果"),
    ("fruit_schizocarp","裂果",       "schizocarp",      "果实", "3d+2d",  1, "reproductive_fruit",  "fruit",            "black",        "3x3", 2048, "schemas/fruit.schema.json",          89, "F9 裂果"),
    ("fruit_pome",      "梨果",       "pome",            "果实", "3d+2d",  1, "reproductive_fruit",  "fruit",            "black",        "3x3", 2048, "schemas/fruit.schema.json",          90, "F10 假果"),
    ("fruit_fig",       "隐花果",     "fig",             "果实", "3d+2d",  1, "reproductive_fruit",  "fruit",            "black",        "3x3", 2048, "schemas/fruit.schema.json",          91, "F11 聚花果"),
    ("fruit_aggregate", "聚合果",     "aggregate fruit", "果实", "3d+2d",  1, "reproductive_fruit",  "fruit",            "black",        "3x3", 2048, "schemas/fruit.schema.json",          92, "F12 聚花果"),
    ("fruit_multiple",  "复果",       "multiple fruit",  "果实", "3d+2d",  1, "reproductive_fruit",  "fruit",            "black",        "3x3", 2048, "schemas/fruit.schema.json",          93, "F13 聚花果"),
    # ---- 种子 ----
    ("seed",            "种子",       "seed",            "种子", "3d+2d",  1, "reproductive_seed",   None,                "black",        "3x3", 2048, "schemas/seed.schema.json",           100, ""),
    # ---- 花序（总称 + 8 细分）----
    ("inflorescence",   "花序",       "inflorescence",   "花序", "assembly", 0, "reproductive_flower", None,               "neutral_gray", "1x1", 2048, "schemas/inflorescence.schema.json",  110, "花序类型既是枚举字段，也可用细分 code（§2.2.4 R-4）"),
    ("inflorescence_raceme",        "总状花序",     "raceme",        "花序", "assembly", 0, "reproductive_flower", "inflorescence", "neutral_gray", "1x1", 2048, "schemas/inflorescence.schema.json",  111, "I1"),
    ("inflorescence_spike",         "穗状花序",     "spike",         "花序", "assembly", 0, "reproductive_flower", "inflorescence", "neutral_gray", "1x1", 2048, "schemas/inflorescence.schema.json",  112, "I2"),
    ("inflorescence_panicle",       "圆锥花序",     "panicle",       "花序", "assembly", 0, "reproductive_flower", "inflorescence", "neutral_gray", "1x1", 2048, "schemas/inflorescence.schema.json",  113, "I3"),
    ("inflorescence_umbel",         "伞形花序",     "umbel",         "花序", "assembly", 0, "reproductive_flower", "inflorescence", "neutral_gray", "1x1", 2048, "schemas/inflorescence.schema.json",  114, "I4"),
    ("inflorescence_capitulum",     "头状花序",     "capitulum",     "花序", "assembly", 0, "reproductive_flower", "inflorescence", "neutral_gray", "1x1", 2048, "schemas/inflorescence.schema.json",  115, "I5"),
    ("inflorescence_cyme",          "聚伞花序",     "cyme",          "花序", "assembly", 0, "reproductive_flower", "inflorescence", "neutral_gray", "1x1", 2048, "schemas/inflorescence.schema.json",  116, "I6"),
    ("inflorescence_verticillaster","轮伞花序",     "verticillaster","花序", "assembly", 0, "reproductive_flower", "inflorescence", "neutral_gray", "1x1", 2048, "schemas/inflorescence.schema.json",  117, "I7"),
    ("inflorescence_thyrse",        "圆锥聚伞花序", "thyrse",        "花序", "assembly", 0, "reproductive_flower", "inflorescence", "neutral_gray", "1x1", 2048, "schemas/inflorescence.schema.json",  118, "I8"),
    # ---- 整株 ----
    ("whole_plant",     "整株",       "whole plant",     "整株", "assembly", 0, "whole_organism",     None,                "neutral_gray", "1x1", 2048, "schemas/whole_plant.schema.json",   120, ""),
]

# 瓣片类（§4.5）：6 个 code 共用同一套 8 模块参数结构
LAMINA_CLASS = {"petal", "sepal", "ligule", "floret", "tepal", "bract"}

# §9.3 各器官朝向变体：根是唯一默认尖端朝下（tip_down）的器官；
#   叶片叶尖朝上（apex_up）；茎 / 根 / 花轴等无正背概念（face = n_a）。
TIP_DOWN_ORGANS = {"root", "rhizome", "bulb", "corm", "tuber"}
NO_FACE_ORGANS = {"root", "rhizome", "bulb", "corm", "tuber", "stem", "branch",
                  "pedicel", "receptacle", "inflorescence", "whole_plant", "flower",
                  "filament", "style", "carpel", "ovary"}


def default_orientation(code: str) -> str:
    return "tip_down" if code in TIP_DOWN_ORGANS else "apex_up"


def default_face(code: str) -> str:
    return "n_a" if code in NO_FACE_ORGANS else "adaxial"


# 层级中文 → 英文别名
LEVEL_EN = {
    "根": "root", "茎": "stem", "叶": "leaf", "花被": "perianth",
    "雄蕊": "androecium", "雌蕊": "gynoecium", "花": "flower",
    "果实": "fruit", "种子": "seed", "花序": "inflorescence", "整株": "organism",
}

# 许可类型（与 schemas/enums/license_id.json 的取值集合对齐 + 常见扩展）
LICENSE_ROWS = [
    # id, code, name_en, name_cn, attribution, commercial, derivative, share_alike, url, notes
    (1, "CC0-1.0",       "Creative Commons CC0 1.0 Universal", "CC0 1.0 通用公有领域", None, 1, 1, 0, "https://creativecommons.org/publicdomain/zero/1.0/", "最宽松；WCVP / 部分 GBIF 数据集"),
    (2, "CC-BY-4.0",     "Creative Commons Attribution 4.0",   "署名 4.0",             "须署名作者与来源", 1, 1, 0, "https://creativecommons.org/licenses/by/4.0/", "WFO Plant List / Kew 数据集"),
    (3, "CC-BY-NC-4.0",  "Creative Commons Attribution-NonCommercial 4.0", "署名-非商业性使用 4.0", "须署名", 0, 1, 0, "https://creativecommons.org/licenses/by-nc/4.0/", "NC 档不可商用"),
    (4, "CC-BY-SA-4.0",  "Creative Commons Attribution-ShareAlike 4.0", "署名-相同方式共享 4.0", "须署名", 1, 1, 1, "https://creativecommons.org/licenses/by-sa/4.0/", "Wikimedia Commons 常见档"),
    (5, "CC-BY-NC-ND-4.0","Creative Commons Attribution-NonCommercial-NoDerivatives 4.0","署名-非商业性使用-禁止演绎 4.0","须署名",0,0,0,"https://creativecommons.org/licenses/by-nc-nd/4.0/","中国植物物种名录数据集"),
    (6, "proprietary",   "Proprietary / All Rights Reserved",  "自有版权 / 保留所有权利", "不得再分发", 0, 0, 0, None, "自建采集台产出、内部生产资产"),
    (7, "unknown",       "Unknown License",                    "许可待确认",             None, 0, 0, 0, None, "来源许可未核实时占位；入库前必须补齐"),
    (8, "commercial",    "Commercial License (proprietary)",    "商业授权（素材站/图库）", "按授权书条款", 1, 1, 0, None, "Adobe Stock / 123RF / Dreamstime / Alamy 等"),
]


def sql_str(v) -> str:
    """SQLite 字符串字面量；None -> NULL。"""
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, (int, float)):
        return repr(v)
    return "'" + str(v).replace("'", "''") + "'"


def load_enums() -> list[dict]:
    if not ENUM_DIR.is_dir():
        raise SystemExit(f"[错误] 找不到枚举目录: {ENUM_DIR}")
    out = []
    for f in sorted(ENUM_DIR.glob("*.json")):
        if f.name.startswith("._"):
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        enum_id = d.get("enum_id") or f.stem
        for i, v in enumerate(d.get("values", [])):
            out.append({
                "enum_ref": enum_id,
                "value": v["value"],
                "label_cn": v.get("label_cn") or v["value"],
                "label_en": v.get("label_en") or v["value"],
                "sort_order": i + 1,
                "program_hint": v.get("program_hint") or None,
                "is_default": 1 if v.get("default") else 0,
                "notes": v.get("description") or None,
            })
    return out


# ── 词表 × 器官 子集规则 ───────────────────────────────────────────────────
#   architect 规定：§8 是全局规范词表，器官取值是子集（可窄化）。
#   默认策略：词表若被某器官的参数引用，则该器官允许该词表的全部取值；
#   窄化只对明确列出的 (词表, 器官) 生效。
#
#   窄化清单：(enum_ref, organ_code) → 允许的取值集合；未列出的词表对所有器官全开。
ENUM_NARROWING: dict[tuple[str, str], set[str]] = {
    # 果实 / 种子的轮廓形只取果实相关的圆钝形（结构约定，非物种数据）
    ("outline_shape", "fruit"): {"ovate", "obovate", "elliptic", "orbicular", "globose"},
    ("outline_shape", "seed"): {"ovate", "obovate", "elliptic", "orbicular", "globose"},
}

# 词表 → 适用器官（由 parameter_def_organ 推导 + 手工补充的元数据层词表）
META_ENUM_ORGANS: dict[str, set[str]] = {
    "confidence_level": {"petal", "sepal", "bract", "ligule", "floret", "tepal",
                         "leaf", "lamina", "stem", "root", "fruit", "seed",
                         "inflorescence", "whole_plant", "flower", "anther", "stamen",
                         "carpel", "ovary", "style", "stigma", "receptacle", "petiole",
                         "bud", "filament", "corolla_tube", "pedicel"},
    "source_type": {"petal", "sepal", "bract", "ligule", "floret", "tepal",
                    "leaf", "lamina", "stem", "root", "fruit", "seed",
                    "inflorescence", "whole_plant", "flower", "anther", "stamen",
                    "carpel", "ovary", "style", "stigma", "receptacle", "petiole",
                    "bud", "filament", "corolla_tube", "pedicel"},
    "license_id": {"petal", "sepal", "bract", "ligule", "floret", "tepal",
                   "leaf", "lamina", "stem", "root", "fruit", "seed",
                   "inflorescence", "whole_plant", "flower", "anther", "stamen",
                   "carpel", "ovary", "style", "stigma", "receptacle", "petiole",
                   "bud", "filament", "corolla_tube", "pedicel"},
    "organ_type": {"petal", "bract"},
    "model_type": {"petal", "sepal", "bract", "ligule", "floret", "tepal",
                   "leaf", "lamina", "stem", "root", "fruit", "seed",
                   "inflorescence", "whole_plant", "flower", "anther", "stamen",
                   "carpel", "ovary", "style", "stigma", "receptacle", "petiole",
                   "bud", "filament", "corolla_tube", "pedicel"},
    "texture_background": {"petal", "sepal", "bract", "ligule", "floret", "tepal",
                           "leaf", "lamina", "stem", "root", "fruit", "seed",
                           "inflorescence", "whole_plant", "flower", "anther", "stamen",
                           "carpel", "ovary", "style", "stigma", "receptacle", "petiole",
                           "bud", "filament", "corolla_tube", "pedicel"},
    "texture_orientation": {"petal", "sepal", "bract", "ligule", "floret", "tepal",
                            "leaf", "lamina", "stem", "root", "fruit", "seed",
                            "inflorescence", "whole_plant", "flower", "anther", "stamen",
                            "carpel", "ovary", "style", "stigma", "receptacle", "petiole",
                            "bud", "filament", "corolla_tube", "pedicel"},
    "organ_code": {"petal", "sepal", "bract", "ligule", "floret", "tepal",
                   "leaf", "lamina", "stem", "root", "fruit", "seed",
                   "inflorescence", "whole_plant", "flower", "anther", "stamen",
                   "carpel", "ovary", "style", "stigma", "receptacle", "petiole",
                   "bud", "filament", "corolla_tube", "pedicel"},
    "bloom_stage": {"petal", "sepal", "bract", "ligule", "floret", "tepal",
                    "flower", "bud"},
}


def enum_scope(enum_ref: str, value: str) -> set[str]:
    """返回允许该枚举值的器官集合。

    规则：
      1. 若 (enum_ref, organ) 在 ENUM_NARROWING 中，则该器官只允许列出的值；
      2. 若词表在 META_ENUM_ORGANS 中，则适用于列出的器官；
      3. 否则（纯形态词表）适用于所有器官。
    """
    all_organs = {r[0] for r in ORGAN_ROWS}
    # 1. 窄化：只有出现在窄化清单中的器官受限制
    narrowed = False
    allowed = set()
    for (ref, org), vals in ENUM_NARROWING.items():
        if ref == enum_ref:
            narrowed = True
            if value in vals:
                allowed.add(org)
    if narrowed:
        return allowed
    # 2. 元数据层词表
    if enum_ref in META_ENUM_ORGANS:
        return set(META_ENUM_ORGANS[enum_ref])
    # 3. 全开
    return all_organs


def render(enums: list[dict]) -> str:
    L: list[str] = []
    A = L.append
    A("-- =============================================================================")
    A("-- db/seed_enums.sql")
    A("-- 枚举词表 + 器官定义 + 许可类型 的种子数据")
    A("--")
    A("-- ★ 本文件由 db/gen_seed_enums.py 从 schemas/enums/*.json 自动生成，请勿手改。")
    A("--   改枚举请改 schemas/enums/<enum_ref>.json，然后重新运行：")
    A("--       python3 db/gen_seed_enums.py")
    A("--")
    A("-- ★ 这些是「模板结构常量」，不是物种数据：")
    A("--   · 枚举词表      ← schemas/enums/*.json（organ-schemas 域）")
    A("--   · 器官定义      ← 与 schemas/_common.schema.json $defs/organCode.enum 一一对应")
    A("--   · 许可类型      ← 与 schemas/enums/license_id.json 对齐")
    A("--")
    A("-- 可重复执行（全部 INSERT OR REPLACE）。")
    A("-- =============================================================================")
    A("")
    A("BEGIN;")
    A("")

    # ---- 1. 器官 ----
    A("-- ----------------------------------------------------------------------------")
    A("-- 1. 器官定义表 organ")
    A("--    code 集合 = schemas/_common.schema.json $defs/organCode.enum（26 个）")
    A("--    category 集合 = schemas/organ_profile.schema.json 的 category 枚举")
    A("--    model_type 集合 = schemas/enums/model_type.json（2d/3d/both）")
    A("--    texture_background 集合 = schemas/enums/texture_background.json（black/neutral_gray/transparent）")
    A("-- ----------------------------------------------------------------------------")
    A("INSERT INTO organ")
    A("  (code, name_cn, name_en, hierarchy_level, organ_group, category, subcategory,")
    A("   parent_code, modeling_level, is_lamina_class,")
    A("   is_detachable, default_modeling, default_texture_spec, texture_grid_layout,")
    A("   texture_background, texture_resolution, parameter_schema_path,")
    A("   default_orientation, default_face, sort_order, notes)")
    A("VALUES")
    vals = []
    for (code, cn, en, lvl, mlv, det, cat, parent, bg, grid, res, sp, order, note) in ORGAN_ROWS:
        sub = LEVEL_EN.get(lvl)
        vals.append("  ({})".format(", ".join([
            sql_str(code), sql_str(cn), sql_str(en),
            sql_str(lvl), sql_str(sub), sql_str(cat), sql_str(sub),
            sql_str(parent), sql_str(mlv), sql_str(1 if code in LAMINA_CLASS else 0),
            sql_str(det), sql_str("both"), sql_str(f"organ_2d_{grid}_{bg}"),
            sql_str(grid), sql_str(bg), sql_str(res), sql_str(sp),
            sql_str(default_orientation(code)), sql_str(default_face(code)),
            sql_str(order), sql_str(note) if note else "NULL",
        ])))
    A(",\n".join(vals))
    A("ON CONFLICT(code) DO UPDATE SET")
    A("  name_cn = excluded.name_cn, name_en = excluded.name_en,")
    A("  hierarchy_level = excluded.hierarchy_level, organ_group = excluded.organ_group,")
    A("  category = excluded.category, subcategory = excluded.subcategory,")
    A("  parent_code = excluded.parent_code, modeling_level = excluded.modeling_level,")
    A("  is_lamina_class = excluded.is_lamina_class, is_detachable = excluded.is_detachable,")
    A("  default_modeling = excluded.default_modeling,")
    A("  default_texture_spec = excluded.default_texture_spec,")
    A("  texture_grid_layout = excluded.texture_grid_layout,")
    A("  texture_background = excluded.texture_background,")
    A("  texture_resolution = excluded.texture_resolution,")
    A("  parameter_schema_path = excluded.parameter_schema_path,")
    A("  default_orientation = excluded.default_orientation,")
    A("  default_face = excluded.default_face,")
    A("  sort_order = excluded.sort_order, notes = excluded.notes;")
    A("")
    A("-- §2.2.4 R-5 / 00-meta-conventions.md §11.2：organ_type → organ_code 兼容别名")
    A("--   旧字段 species.organ_type（仅 petal / bract）保留 deprecated 别名一个版本周期。")
    A("INSERT OR REPLACE INTO organ_legacy_alias")
    A("  (organ_code, legacy_field, legacy_value, new_value, deprecated_since, remove_after, notes)")
    A("VALUES")
    A("  ('petal', 'species.organ_type', 'petal', 'petal', 'v1.0', 'v1.1', '直接对应；见 taxonomy §2.3 映射表'),")
    A("  ('bract', 'species.organ_type', 'bract', 'bract', 'v1.0', 'v1.1', '直接对应；见 taxonomy §2.3 映射表');")
    A("")

    # ---- 2. license ----
    A("-- ----------------------------------------------------------------------------")
    A("-- 2. 许可类型 license")
    A("--    取值集合与 schemas/enums/license_id.json 对齐（另含 NC-ND 与 commercial 扩展）")
    A("-- ----------------------------------------------------------------------------")
    A("INSERT OR REPLACE INTO license")
    A("  (license_id, code, name_en, name_cn, attribution, commercial_use, derivative_use,")
    A("   share_alike, url, notes)")
    A("VALUES")
    vals = []
    for r in LICENSE_ROWS:
        vals.append("  ({})".format(", ".join([sql_str(x) for x in r])))
    A(",\n".join(vals) + ";")
    A("")

    # ---- 3. enum_value ----
    by_ref: dict[str, list[dict]] = {}
    for e in enums:
        by_ref.setdefault(e["enum_ref"], []).append(e)
    A("-- ----------------------------------------------------------------------------")
    A("-- ----------------------------------------------------------------------------")
    A("-- 2b. 枚举词表登记表 enum_registry（§12 词表治理：只增不改，改动需升版本号）")
    A("-- ----------------------------------------------------------------------------")
    A("INSERT OR REPLACE INTO enum_registry")
    A("  (enum_ref, enum_version, enum_layer, source_path, description, is_frozen, owner)")
    A("VALUES")
    vals = []
    for ref in sorted({e["enum_ref"] for e in enums}):
        vals.append("  ({})".format(", ".join([
            sql_str(ref), sql_str("1.0"), sql_str("L-global"),
            sql_str(f"schemas/enums/{ref}.json"),
            sql_str(f"枚举词表 {ref}；权威语义来源见 docs/01-organ-taxonomy.md §8 术语映射表"),
            sql_str(0), sql_str("architect"),
        ])))
    A(",\n".join(vals) + ";")
    A("")

    A("-- 3. 枚举词表 enum_value")
    A("--    enum_ref 与 schemas/enums/<enum_ref>.json 文件名一一对应。")
    A("--    共 {} 个词表 / {} 条取值。".format(len(by_ref), len(enums)))
    A("-- ----------------------------------------------------------------------------")
    for ref in sorted(by_ref):
        items = sorted(by_ref[ref], key=lambda x: x["sort_order"])
        A(f"-- {ref} ({len(items)} 值)")
        A("INSERT INTO enum_value")
        A("  (enum_ref, enum_version, value, label_cn, label_en, sort_order, program_hint, is_default, notes)")
        A("VALUES")
        vals = []
        for it in items:
            vals.append("  ({})".format(", ".join([
                sql_str(it["enum_ref"]), sql_str("1.0"), sql_str(it["value"]), sql_str(it["label_cn"]),
                sql_str(it["label_en"]), sql_str(it["sort_order"]),
                sql_str(it["program_hint"]) if it["program_hint"] else "NULL",
                sql_str(it["is_default"]),
                sql_str(it["notes"]) if it["notes"] else "NULL",
            ])))
        A(",\n".join(vals))
        A("ON CONFLICT(enum_ref, value) DO UPDATE SET")
        A("  enum_version = excluded.enum_version, label_cn = excluded.label_cn,")
        A("  label_en = excluded.label_en, sort_order = excluded.sort_order,")
        A("  program_hint = excluded.program_hint, is_default = excluded.is_default,")
        A("  notes = excluded.notes;")
        A("")

    A("-- ----------------------------------------------------------------------------")
    A("-- 3b. 词表 × 器官 子集（§01-organ-taxonomy §8 全局规范词表 → 器官子集）")
    A("--     不登记 = 该器官不允许该取值（窄化）；登记全部 = 允许全部。")
    A("-- ----------------------------------------------------------------------------")
    A("INSERT INTO enum_value_organ")
    A("  (enum_ref, organ_code, value, is_default)")
    A("VALUES")
    vals = []
    for ref, item in sorted(by_ref.items()):
        for it in sorted(item, key=lambda x: x["sort_order"]):
            for org in sorted(enum_scope(ref, it["value"])):
                vals.append("  ({})".format(", ".join([
                    sql_str(ref), sql_str(org), sql_str(it["value"]), sql_str(it["is_default"]),
                ])))
    if vals:
        A(",\n".join(vals))
        A("ON CONFLICT(enum_ref, organ_code, value) DO UPDATE SET")
        A("  is_default = excluded.is_default;")
    else:
        A("  -- (空)")
    A("")
    A("COMMIT;")
    A("")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description="从 schemas/enums/*.json 生成 db/seed_enums.sql")
    ap.add_argument("--check", action="store_true", help="只校验一致性，不写文件")
    args = ap.parse_args()

    enums = load_enums()
    content = render(enums)

    if args.check:
        if not OUT_SQL.exists():
            print(f"[✗] {OUT_SQL} 不存在，请运行 python3 db/gen_seed_enums.py")
            return 1
        cur = OUT_SQL.read_text(encoding="utf-8")
        if cur != content:
            print("[✗] seed_enums.sql 与 schemas/enums/ 不一致，请重新运行生成器")
            return 1
        print(f"[✓] seed_enums.sql 与 schemas/enums/ 一致（{len(enums)} 条取值 / {len({e['enum_ref'] for e in enums})} 个词表）")
        return 0

    OUT_SQL.write_text(content, encoding="utf-8")
    print(f"[✓] 已生成 {OUT_SQL.relative_to(PROJECT_ROOT)}")
    print(f"    器官 {len(ORGAN_ROWS)} 个 / 许可 {len(LICENSE_ROWS)} 种 / 枚举 {len(enums)} 条"
          f"（{len({e['enum_ref'] for e in enums})} 个词表）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
