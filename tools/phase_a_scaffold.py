#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**Phase A 模板脚手架**：调研卡 → 物种事实模板（`data/species_facts/_templates/<slug>.json`）。

作用：**把「人工填模板」缩到只剩真缺口**。
调研卡能给的（区间中值、器官数、叶序、花序类型…）自动填；卡给不了的
（**基径/梢径的三档锚点**、成熟度策略、性状枚举）标 `_TODO`，等人/LLM 补。

用法：
    python3 tools/phase_a_scaffold.py prunus_persica
    python3 tools/phase_a_scaffold.py prunus_persica --card presets/_research/prunus_persica.json
    python3 tools/phase_a_scaffold.py prunus_persica --force     # 覆盖已有模板
"""
from __future__ import annotations

import argparse
import io
import json
import math
import re
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TPL_DIR = os.path.join(ROOT, "data", "species_facts", "_templates")
CARD_DIR = os.path.join(ROOT, "presets", "_research")

# 三档代表年龄（工程约定，docs/179 §2）
STAGE_AGE = {"sapling": 10.0, "mature": 50.0, "ancient": 150.0}
# 株高区间 → 三档株高（用区间的 0.25 / 0.65 / 1.0 比例；树高随龄次次递减合理）
H_FRAC = {"sapling": 0.25, "mature": 0.65, "ancient": 1.0}


def mid(rng, default=None):
    if not rng:
        return default
    try:
        return (float(rng[0]) + float(rng[1])) / 2.0
    except Exception:
        return default


def pick_card(card_path):
    """按 slug 找调研卡（同名 → 前缀匹配）。"""
    slug = os.path.basename(card_path)[:-5]
    p = os.path.join(CARD_DIR, slug + ".json")
    if os.path.exists(p):
        return p
    import glob
    hits = [f for f in sorted(glob.glob(os.path.join(CARD_DIR, slug + "*.json")))
            if not os.path.basename(f).startswith("._")]
    return hits[0] if hits else None


def resolve_recipe(family, preset_hint=""):
    """科名 → 配方名（与 tools/plant_chain.py::resolve_recipe 同口径）。"""
    recipes = (json.load(io.open(os.path.join(ROOT, "schemas", "_preset_recipes.json"),
                                  encoding="utf-8")).get("recipes") or {})
    fam = (family or "").strip()
    if fam:
        low = fam.lower()
        if low in recipes:
            return low
        # 科名 → 配方名：'rosaceae' → 'rosaceae_tree'（科名是配方名的前缀）
        pref = [k for k in recipes if k.startswith(low) or low in k]
        if len(pref) == 1:
            return pref[0]
        if len(pref) > 1:
            print("⚠ 科 %s 命中多个配方 %s ⇒ 取第一个（%s）" % (fam, pref, pref[0]))
            return pref[0]
    for k in recipes:
        if preset_hint and preset_hint.startswith(k):
            return k
    return None


def recipe_base(family, preset_hint=""):
    """科配方骨架（**项目认可的科共有形态键**）⇒ 脚手架不自造键名。

    配方来自 schemas/_preset_recipes.json（rosaceae_tree 等），
    是「不许手写 preset 结构」的合法出处（AGENTS §8.2）。
    """
    name = resolve_recipe(family, preset_hint)
    if not name:
        print("⚠ 没有科 %s 的配方 ⇒ 只出常量骨架（结构键需手补）" % (family or "?"))
        return {}, None
    try:
        from tools.plant_recipe import materialize
        return materialize(name), name
    except Exception as e:
        print("⚠ 取不到科配方 %s（%s）⇒ 只出常量骨架" % (name, e))
        return {}, name


# 派生键（由关系层/反解解出，**不进模板**）：
#   crown_height_ratio / base_ratio —— 关系层 A5 derive_crown_ratio（由冠形解出）
#   branch_length_ratio —— 冠高比反解收敛的自报量（stem_check.py:1189）
#   petiole_ratio —— 层级图 edge：leaf.petiole_length → leaf.petiole_ratio
DERIVED_KEYS = {"crown_height_ratio", "base_ratio", "branch_length_ratio", "petiole_ratio"}


def build(card: dict) -> dict:
    rng = card.get("ranges") or {}
    org = card.get("organs") or {}
    h_lo, h_hi = (rng.get("plant_height_mm") or [None, None])[:2] or (None, None)
    # 建模对象（agent 的唯一判断）：株高取建模区间，不是野生株高
    _mo = card.get("modeling_object") or {}
    if _mo.get("plant_height_mm"):
        h_lo, h_hi = _mo["plant_height_mm"][0], _mo["plant_height_mm"][1]
    h_mid = mid(rng.get("plant_height_mm"))

    # ── anchors：三档，**全部由代码派生**（不留 TODO）──
    # 株高：卡的区间取三档（min / mid / max）
    # 干径：H/D = 30（常绿大乔木实测区间 25–35 的中值）⇒ base = H/30
    # 梢径：干径 × 0.4（实测区间 0.35–0.5 的中值）
    # 志书不给胸径 ⇒ 这三项是 engineering_derived（在 _note 里登记公式）
    _H = (h_lo, h_hi) if (h_lo and h_hi) else (None, None)
    anchors = []
    for st, age in STAGE_AGE.items():
        h = None
        if _H[0] and _H[1]:
            h = round(float(_H[0]) + (float(_H[1]) - float(_H[0])) *
                      (H_FRAC[st] / H_FRAC["ancient"]), 1)
        base = round(h / 30.0, 1) if h else None
        tip = round(base * 0.4, 1) if base else None
        anchors.append({
            "age_years": age,
            "height_mm": h,
            "base_diameter_mm": base,
            "tip_diameter_mm": tip,
        })

    # ── 调研卡区间 → 中值（物种尺度量）──
    leaf_ref = mid(rng.get("leaf_length_mm"), 100.0)
    leaf_lw = mid(rng.get("leaf_lw_ratio"), 2.5)
    petiole = mid(rng.get("petiole_mm"), 15.0)
    internode = mid(rng.get("internode_mm"), 60.0)
    fl_len = mid(rng.get("flower_length_mm"), 20.0)
    n_fl = mid(rng.get("flowers_per_inflorescence"), 1)

    # ── constants：**科配方骨架** + 调研卡覆盖 ──
    # 骨架来自科配方（合法出处）；卡能给的值覆盖；卡给不了的保留配方值并列入 _todo
    # （标注「科默认值，待物种核对」——不冒充物种事实）。
    # 科名必须抽拉丁名（卡里的 family 常带中文与分类注记，如
    # "Anacardiaceae 漆树科（APG IV：…）" ⇒ 整串查配方必然落空 ⇒ 退回最小骨架）
    try:
        from engine.phase_a.research_card import family_of
        _fam = family_of(card)
    except Exception:
        _fam = ""
    base, recipe_name = recipe_base(_fam, card.get("sci") or "")
    # L0 三键（ref_length_mm/diameter_base/diameter_tip）由 growth 方程生成，
    # **永不进模板 constants**（层级图 L0；hierarchy 判 growth_override=ERROR）
    _L0 = ("ref_length_mm", "diameter_base", "diameter_tip")
    base = {sec: {k: v for k, v in vals.items() if not (sec == "stem" and k in _L0)}
            if isinstance(vals, dict) else vals for sec, vals in base.items()}
    stem = dict(base.get("stem") or {})
    leaf = dict(base.get("leaf") or {})
    flower = dict(base.get("flower") or {})
    organ = dict(base.get("organ") or {})
    infl = dict(base.get("inflorescence") or {})
    # materialize 把顶层键**平铺在根**（flower_mode / flower_density / …），不在 "top" 子段
    _SECS = ("stem", "leaf", "flower", "organ", "inflorescence")
    top_level = {k: v for k, v in base.items() if k not in _SECS and not k.startswith("_")}
    top_level.setdefault("leaves_mode", "on")
    top_level.setdefault("flower_workflow", "lowpoly")

    # 调研卡覆盖（区间中值）
    leaf["ref_length_mm"] = round(leaf_ref, 1)
    leaf["length_width_ratio"] = round(leaf_lw, 3)
    leaf["petiole_length"] = round(petiole / max(leaf_ref, 1e-6), 4)
    stem["internode_length"] = round(internode / max(h_mid or 1000.0, 1e-6), 6)
    # 节间数：**由覆盖不变量派生**（docs/152 C24：count × internode_length ÷ axis_length ∈ [0.95,1.05]）
    # ⇒ count = axis_length ÷ internode_length（两者都是比值 ⇒ 与档位无关）
    try:
        _al = float(stem.get("axis_length") or 1.0)
        _il2 = float(stem["internode_length"])
        if _il2 > 1e-9:
            stem["internode_count"] = int(round(_al / _il2))
    except Exception:
        pass
    stem["leaf_spacing_mm"] = round(internode, 1)
    flower["length_mm"] = round(fl_len, 1)
    infl["flower_count"] = max(1, int(round(n_fl)))
    organ["stamen_count"] = int(org.get("stamens") or organ.get("stamen_count") or 10)
    organ["carpel_count"] = int(org.get("carpels") or organ.get("carpel_count") or 1)
    organ["n_sepal"] = int(org.get("sepals") or organ.get("n_sepal") or 5)
    organ["pedicel_length_mm"] = round(petiole, 1)
    # 单枝叶站上限：**按预算派生**（不照抄别物种）——
    # 站数 = ceil(轴长 / 叶间距)，按引擎口径夹到 [24, 80]（stem.py:96 注释：
    # 默认 24；古树/大树需要 40–80 才能长出「繁茂」）；成本口径见 docs/165。
    try:
        _ax = max(float(h_lo or 0), float(h_hi or 0))
        # 叶间距在 **stem** 段（stem.leaf_spacing_mm）；若只有 internode_length（比例）则换算
        _sp_mm = float(stem.get("leaf_spacing_mm") or 0)
        if not _sp_mm:
            _il = float(stem.get("internode_length") or 0)
            _sp_mm = _il * float(h_hi or 0) if _il else 0.0
        _sp = _sp_mm
        if _ax and _sp:
            _st = int(math.ceil(_ax / _sp))
            # 上限 40：① 成本（docs/165 LAI 口径）② 网格标准 R6（V/F≤0.6）：
            # 叶实例的 V/F≈0.62 高于茎的 0.54 ⇒ 叶占比越大整株越超标（R6 口径）
            stem["leaf_max_stations"] = max(24, min(40, _st))
    except Exception:
        pass

    # 侧脉对数：权威页给了就压过配方值（禁止抄别的物种）
    _sv = ((card.get("_extraction") or {}).get("values") or {}).get("secondary_vein_count")
    if isinstance(_sv, (list, tuple)) and _sv:
        leaf["secondary_vein_count"] = int(round(sum(_sv) / len(_sv)))

    # 器官尺度（毫米级）：**以权威页为准**（卡里有就压过配方值）——
    # 铁律：禁止抄袭别的物种的 preset ⇒ 这里的值只能来自本物种的权威页或代码派生
    for _k in ("filament_length_mm", "anther_length_mm", "style_length_mm",
               "ovary_length_mm", "ovary_width_mm", "pedicel_length_mm"):
        if org.get(_k) is not None:
            organ[_k] = float(org[_k])
    if card.get("flower_density_per_m") is not None:
        top_level["flower_density"] = card["flower_density_per_m"]

    arr = (card.get("leaf_arrangement") or "")
    leaves_per_node = card.get("leaves_per_node") or 1
    arr_map = {"互生": "alternate", "对生": "opposite", "轮生": "whorled",
               "二列": "distichous", "交互对生": "decussate"}
    arrangement = None
    for k, v in arr_map.items():
        if k in arr:
            arrangement = v
            break

    # ── traits 声明：输入来自调研卡的 `_extraction`（权威页抽出的性状词）──
    # ⇒ 每个物种**自动产出一份 trait 声明**（不再「一个 traits 都没生产」）
    traits = {}
    ex = card.get("_extraction") or {}
    xv = ex.get("values") or {}
    if xv.get("leaf_shape"):
        _ls = {"lamina_type": "simple"}
        if xv.get("leaf_shape"):
            _ls["outline_shape"] = xv["leaf_shape"]
        if xv.get("leaf_base"):
            _ls["base"] = xv["leaf_base"]
        if xv.get("leaf_margin"):
            _ls["margin_type"] = xv["leaf_margin"]
        if xv.get("leaf_apex"):
            _ls["apex"] = xv["leaf_apex"]
        traits["leaf_shape"] = _ls
    if xv.get("venation"):
        traits["venation"] = {"venation": xv["venation"]}
    if xv.get("leaf_arrangement"):
        traits["phyllotaxy"] = {"arrangement": xv["leaf_arrangement"],
                                 "leaves_per_node": xv.get("leaves_per_node", 1)}
    _fam_traits = {}
    try:
        _allf = json.load(io.open(os.path.join(ROOT, "schemas", "taxonomy", "family.json"),
                                   encoding="utf-8"))
        _fam_traits = (_allf.get(card.get("family") or "") or {}).get("traits") or {}
    except Exception:
        _fam_traits = {}
    if _fam_traits.get("crown_form"):
        traits["crown"] = {"crown_form": _fam_traits["crown_form"]}

    # ── 完备性兜底：缺失的**必备键**从数据层取（绝不从别的物种的 preset 抄）──
    # 数据层 = schemas/_param_defaults.json（引擎自己的通用默认）；
    # 冠形相关键（length_taper / tilt_taper）用冠形表 stem.coef.crown_form_<form>_<key>。
    _filled = {}
    try:
        _def = json.load(io.open(os.path.join(ROOT, "schemas", "_param_defaults.json"),
                                 encoding="utf-8")) or {}
        _req = (json.load(io.open(os.path.join(ROOT, "schemas", "_preset_required.json"),
                                    encoding="utf-8")) or {}).get("sections") or {}
        _crown = str(stem.get("crown_form") or "").strip()
        # 合规 A 闸的必备键也走同一兜底（它们不在 _preset_required.json 里）
        try:
            _src = io.open(os.path.join(ROOT, "tools", "agent_compliance_check.py"),
                           encoding="utf-8").read()
            _i = _src.find("REQUIRED_KEYS = [")
            _j = _src.find("]", _i)
            _extra = re.findall(r'"([a-z_]+\.[a-z_]+)"', _src[_i:_j])
            for _full in _extra:
                _sec2, _k2 = _full.split(".", 1)
                _tgt2 = {"stem": stem, "leaf": leaf, "flower": flower,
                         "organ": organ, "inflorescence": infl}.get(_sec2)
                if _tgt2 is None or _k2 in _tgt2:
                    continue
                if _sec2 == "stem" and _k2 in ("ref_length_mm", "diameter_base", "diameter_tip"):
                    continue
                if _k2 in DERIVED_KEYS:
                    continue      # 关系层/反解派生
                _v2 = None
                if _sec2 == "stem" and _crown:
                    _t2 = _def.get("stem.coef.crown_form_%s_%s" % (_crown, _k2))
                    if _t2 is not None:
                        _v2 = _t2
                if _v2 is None:
                    for _dk2, _dv2 in _def.items():
                        if _dk2.endswith("." + _k2) and _dk2.split(".")[0] == _sec2:
                            _v2 = _dv2
                            break
                if _v2 is not None:
                    _tgt2[_k2] = _v2
                    _filled["%s.%s" % (_sec2, _k2)] = _v2
        except Exception as e:
            _filled["_err_extra"] = str(e)
        for _sec, _rows in _req.items():
            _tgt = {"stem": stem, "leaf": leaf, "flower": flower,
                    "organ": organ, "inflorescence": infl}.get(_sec)
            if _tgt is None:
                continue
            for _r in _rows:
                _k = _r.get("param")
                if not _k or _k in _tgt or not _r.get("required"):
                    continue
                if _sec == "stem" and _k in ("ref_length_mm", "diameter_base", "diameter_tip"):
                    continue      # L0 三键：只由生长方程生成，绝不进模板
                if _k in DERIVED_KEYS:
                    continue      # 关系层/反解派生：由上游解出，不进模板
                _v = None
                if _sec == "stem" and _crown:
                    _tab = _def.get("stem.coef.crown_form_%s_%s" % (_crown, _k))
                    if _tab is not None:
                        _v = _tab
                if _v is None:
                    for _dk, _dv in _def.items():
                        if _dk.endswith("." + _k) and _dk.split(".")[0] == _sec:
                            _v = _dv
                            break
                if _v is not None:
                    _tgt[_k] = _v
                    _filled["%s.%s" % (_sec, _k)] = _v
    except Exception as e:
        _filled = {"_error": str(e)}

    tpl = {
        "_comment": ("物种事实模板（Phase A 的唯一人工/LLM 输入）。"
                     "由 tools/phase_a_scaffold.py 从调研卡 + 科配方生成；"
                     "_todo 列出的键 = 调研卡给不出、当前值来自科配方（**待物种核对**）。"),
        "_recipe": recipe_name or "（无科配方）",
        "_note_data_layer_defaults": ("以下必备键由**数据层**补齐（通用默认，非抄别物种）：%s"
                                      % (json.dumps(_filled, ensure_ascii=False) if _filled else "无")),
        "_note_anchors": ("三档锚点由代码派生（engineering_derived）：株高取卡区间按 "
                          "0.25/0.65/1.0 分档；干径 = H/30（常绿大乔木 H/D 实测区间 "
                          "25–35 的中值，志书不给胸径）；梢径 = 干径×0.4（实测区间 "
                          "0.35–0.5 的中值）。"),
        "_todo": [k for k, v in [
            ("anchors.*.base_diameter_mm", 1), ("anchors.*.tip_diameter_mm", 1),
            ("stem.crown_form", 1), ("stem.scale", 1), ("stem.tilt_deg", 1),
            ("stem.length_taper", 1),
            ("leaf.outline_shape", 1), ("leaf.apex", 1), ("leaf.base", 1),
            ("leaf.margin_type", 1), ("leaf.venation", 1), ("leaf.margin_depth", 1),
            ("leaf.widest_point", 1),
            ("flower.base_color_hsl", 1), ("flower.aestivation", 1),
            ("inflorescence.inflorescence_type", 1), ("inflorescence.color_hsl", 1),
        ]],
        "schema_version": "1.0",
        "meta": {
            "species": (card.get("sci") or "").split()[0].lower() + "_" +
                       ((card.get("sci") or "x x").split()[1].lower()
                        if len((card.get("sci") or "x x").split()) > 1 else "sp"),
            "family": card.get("family"),
            "species_hint": card.get("sci"),
            "display_name_cn": card.get("cn"),
            "default_age_years": 50.0,
            "default_age_class": "mature",
            "default_seed": 20261110,
            "age_class_years": dict(STAGE_AGE),
            "life_form": card.get("life_form"),
        },
        "anchors": anchors,
        "relations": {
            "phyllotaxy": {"arrangement": arrangement or "alternate",
                           "leaves_per_node": int(leaves_per_node)},
        },
        "traits": traits,
        "constants": {"stem": stem, "leaf": leaf, "flower": flower,
                      "organ": organ, "inflorescence": infl},
        "policies": {},
        "top_level": top_level,
        "sources": card.get("sources") or [],
    }
    return tpl


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--card", default=None)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--keep", action="store_true",
                    help="只补**缺失**的键，不覆盖已填的值（可重复运行，幂等刷新骨架）")
    a = ap.parse_args(argv)

    card_path = a.card or pick_card(a.slug)
    if not card_path or not os.path.exists(card_path):
        print("✗ 找不到调研卡（%s）" % a.slug)
        return 2
    card = json.load(io.open(card_path, encoding="utf-8"))
    tpl = build(card)
    out = os.path.join(TPL_DIR, a.slug + ".json")
    if os.path.exists(out) and not a.force and not a.keep:
        print("✗ 模板已存在：%s（要覆盖加 --force；只补缺键加 --keep）" % os.path.relpath(out, ROOT))
        return 1
    if a.keep and os.path.exists(out):
        # --keep：**只补缺失的键**，已填的值（含锚点、traits、_note、_todo）一律保留
        old_tpl = json.load(io.open(out, encoding="utf-8"))
        added = 0
        for sec, vals in (tpl.get("constants") or {}).items():
            tgt = old_tpl.setdefault("constants", {}).setdefault(sec, {})
            for k, v in vals.items():
                if sec == "stem" and k in ("ref_length_mm", "diameter_base", "diameter_tip"):
                    continue          # L0 三键永不进模板
                if k not in tgt:
                    tgt[k] = v
                    added += 1
        for k, v in (tpl.get("top_level") or {}).items():
            if k not in (old_tpl.get("top_level") or {}):
                old_tpl.setdefault("top_level", {})[k] = v
                added += 1
        for k in ("traits", "relations"):
            if k in tpl and not old_tpl.get(k):
                old_tpl[k] = tpl[k]
                added += 1
        if not old_tpl.get("anchors"):
            old_tpl["anchors"] = tpl["anchors"]
            added += 1
        old_tpl.setdefault("_todo", [])
        for x in tpl.get("_todo") or []:
            if x not in old_tpl["_todo"]:
                old_tpl["_todo"].append(x)
        old_tpl["_scaffold_refreshed"] = True
        tpl = old_tpl
        print("  --keep：补了 %d 个缺失键，已填的值全部保留" % added)
    io.open(out, "w", encoding="utf-8").write(json.dumps(tpl, ensure_ascii=False, indent=1) + "\n")
    n_none = sum(1 for sec in tpl["constants"].values() for v in sec.values() if v is None)
    n_none += sum(1 for v in tpl["top_level"].values() if v is None)
    n_none += sum(1 for a_ in tpl["anchors"] for k, v in a_.items() if v is None)
    # 「待补」= 被丢掉的 TODO 键 + 锚点缺值（不在模板里 ⇒ 完备性闸会报缺键）
    n_todo = len(tpl.get("_todo") or [])
    n_anchor_none = sum(1 for a_ in tpl["anchors"] for v in a_.values() if v is None)
    print("✓ 模板已生成：%s" % os.path.relpath(out, ROOT))
    print("  锚点 %d 档（%s）· 常量段 %d · 待补 %d 处（%d 个 TODO 键未写进模板 ⇒ "
          "完备性闸会报缺键；锚点缺值 %d 个）"
          % (len(tpl["anchors"]),
             "/".join("%s:%g" % (s, STAGE_AGE[s]) for s in STAGE_AGE),
             len(tpl["constants"]), n_todo, n_todo, n_anchor_none))
    print("  待补项：%s" % "、".join(tpl["_todo"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
