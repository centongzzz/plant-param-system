#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**参数间植物学冲突检测**（完备性之后、生成之前）。

用户 2026-11-05：
    「如果 preset 完备了，那么需要检测 agent 整理的参数从植物学上是否有相互矛盾、
      冲突的地方。这些需要固化成 agent 的工作流」

规则表在数据层 `schemas/_preset_conflicts.json`：
    scope      —— 适用taxon（family / species_hint）
    when       —— 触发条件（参数 → 条件）
    conflict_if—— 冲突条件（参数 → 条件）；非空且命中 ⇒ 冲突
    why / fix  —— 植物学依据与改法

条件写法：
    {"min": x} {"max": x} {"min": a, "max": b} {"neq": x}（≠ 某值）
    ["v1","v2"]        —— 枚举取值之一
    "v"                —— 相等
    {"hsl_hue_min":..,"hsl_hue_max":..} —— 色相区间
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
RULES_FILE = os.path.join(ROOT, "schemas", "_preset_conflicts.json")
PRESET_DIR = os.path.join(ROOT, "presets")


def _val(qs, key):
    v = qs.get(key)
    if v is None:
        return None
    if isinstance(v, list):
        return v[0] if len(v) == 1 else v
    return v


def _num(qs, key, default=None):
    v = _val(qs, key)
    if v is None:
        return default
    try:
        return float(v)
    except Exception:
        return default


def _derived_nested(c):
    """冲突条件被包在普通参数键下时，内层 dict 是否声明了派生判据。"""
    return isinstance(c, dict) and any(
        k in ("ratio_max_to_stem_tip", "infl_axis_frac_plus_flowerstem_ratio")
        for k in c)


def _hit(qs, cond):
    """条件是否命中（任一指定参数满足即命中；缺该参数 ⇒ 不命中）。

    cond 两种形态：
      · {派生键: 阈值}            —— 派生条件直传（如 ratio_max_to_stem_tip）
      · {参数键: {min/max/...}}   —— 普通参数条件
    """
    if isinstance(cond, list):
        v = _val(qs, "")  # 列表型条件在下面单独处理
        return False
    if not isinstance(cond, dict):
        return None
    if "hsl_hue_min" in cond or "hsl_hue_max" in cond:
        return None
    # **派生条件**（docs/232 §4）：键不是 preset 平铺键，由检查器按上下文算。
    DERIVED = {"ratio_max_to_stem_tip", "infl_axis_frac_plus_flowerstem_ratio"}
    for k, c in cond.items():
        if k in DERIVED:
            # 派生条件：键本身就是派生名（绕过外层参数键）。
            pass
        if k == "ratio_max_to_stem_tip" or (k not in DERIVED and _derived_nested(c)):
            # C31：绝对轴半径 vs 茎端半径。茎端 mm 半径由 diameter_tip（相对
            # ref_length 的比例）× ref_length ×0.5 还原；缺 tip 口径时退回基部。
            # continuum/slender 下 axis_radius_mm 只是 legacy 回落值，真正半径由
            # axis_radius_ratio 派生 ⇒ 仅当 axis_radius_mm 明显大于派生半径（>1.5×）
            # 才视为"显式写了绝对粗轴"，避免对回落值误报。
            axis_r = _num(qs, "axis_radius_mm")
            ref_len = _num(qs, "ref_length_mm")
            stem_d_tip = _num(qs, "diameter_tip")
            stem_d_base = _num(qs, "diameter_base")
            stem_d = stem_d_tip if stem_d_tip is not None else stem_d_base
            ratio = _num(qs, "axis_radius_ratio", 0.6)
            if axis_r is None or stem_d is None or ref_len is None:
                return False
            stem_tip_r = stem_d * ref_len * 0.5
            if stem_tip_r <= 1e-6:
                return False
            derived_r = stem_tip_r * max(ratio, 1e-3)
            if axis_r <= derived_r * 1.5:
                return False
            if axis_r / stem_tip_r <= (float(c) if not isinstance(c, dict)
                                       else float(c["ratio_max_to_stem_tip"])):
                return False
            continue
        if k == "infl_axis_frac_plus_flowerstem_ratio" or (k not in DERIVED and _derived_nested(c) and "infl_axis_frac_plus_flowerstem_ratio" in c):
            # C33：花序轴占株高比 + 花茎比 > 1 ⇒ y 区间重叠。
            axis_l = _num(qs, "axis_length_mm")
            ref_len = _num(qs, "ref_length_mm")
            fs_ratio = _num(qs, "flower_stem.length_ratio")
            if axis_l is None or ref_len is None or fs_ratio is None:
                return False
            frac = axis_l / max(ref_len, 1e-6) + fs_ratio
            _thr = float(c) if not isinstance(c, dict) else float(c["max"])
            if frac <= _thr:
                return False
            continue
        v = _val(qs, k)
        if v is None:
            return False
        if isinstance(c, list):
            if v not in c:
                return False
        elif isinstance(c, dict):
            try:
                x = float(v)
            except Exception:
                return False
            # **跨键比较**（2026-11-27）：{"gt_key": "另一键"} ⇒ 该值 > 另一键值才算命中。
            # 用于 C06 这类「梢径 vs 基径」的大小关系：旧写法只能表达区间，无法比较两键，
            # 于是"两边都有值"被误判为倒锥（实测 64/64 preset 全报）。
            if "gt_key" in c:
                _ok = c["gt_key"]
                _ok = _ok.split(".", 1)[1] if "." in _ok else _ok
                _ov = _val(qs, _ok)
                if _ov is None:
                    return False
                try:
                    _onum = float(_ov)
                except Exception:
                    return False
                if not (x > _onum):
                    return False
            if "min" in c and x < float(c["min"]):
                return False
            if "max" in c and x > float(c["max"]):
                return False
            if "neq" in c and abs(x - float(c["neq"])) < 1e-9:
                return False
            # lt/gt 同时给 ⇒ 区间外才算命中（OR）：低于 lt 或高于 gt；
            # 单给 lt = 必须 < lt，单给 gt = 必须 > gt。
            if "lt" in c and "gt" in c:
                if not (x < float(c["lt"]) or x > float(c["gt"])):
                    return False
            else:
                if "lt" in c and x >= float(c["lt"]):
                    return False
                if "gt" in c and x <= float(c["gt"]):
                    return False
        else:
            if str(v) != str(c):
                return False
    return True


def _scope_ok(qs, scope):
    for k, want in (scope or {}).items():
        v = _val(qs, k)
        if v is None:
            return False
        if k == "family":
            fam = str(v).lower()
            if str(want).lower() not in fam:
                return False
        elif str(v) != str(want):
            return False
    return True


def _flat(qs):
    """把分区前缀键（inflorescence.axis_body / stem.flower_stem.length_ratio）
    提升成平铺视图，供冲突规则按短名取值；分区内缺失时回落 __sections__。"""
    out = dict(qs)
    secs = qs.get("__sections__") or {}
    for sec in ("stem", "leaf", "flower", "inflorescence", "organ", "capitulum"):
        for k, v in (secs.get(sec) or {}).items():
            out.setdefault(k, [v] if not isinstance(v, list) else v)
    for k, v in qs.items():
        if "." in k:
            short = k.split(".", 1)[1]
            out.setdefault(short, v)
    return out


def check_preset(name, rules=None):
    """返回 [(rule_id, severity, why, fix), ...]"""
    import tools.web_preview_server as W
    qs = W._load_preset({"preset": [name]})
    qs = _flat(qs)
    # **scope 用的元数据（family / species_hint）不在压平 qs 里**
    # （_load_preset 会丢掉 species_hint 等标注键）⇒ 从原始 JSON 取。
    try:
        raw = json.load(open(os.path.join(PRESET_DIR, name + ".json"), encoding="utf-8"))
        for _k in ("family", "species_hint", "display_name_cn"):
            if _k in raw and _k not in qs:
                qs[_k] = [raw[_k]]
    except Exception:
        pass
    if rules is None:
        rules = json.load(open(RULES_FILE, encoding="utf-8")).get("rules", [])
    out = []
    for r in rules:
        if not _scope_ok(qs, r.get("scope") or {}):
            continue
        w = r.get("when") or {}
        c = r.get("conflict_if") or {}
        # when：所有键都命中才算触发
        w_hit = True
        for k, cond in w.items():
            # 分区前缀键（inflorescence.axis_body / stem.flower_stem.*）取短名
            _kshort = k.split(".", 1)[1] if "." in k else k
            if k == "calyx_color_hsl" and isinstance(cond, dict) and ("hsl_hue_min" in cond or "hsl_hue_max" in cond):
                v = _val(qs, k)
                if v is None:
                    w_hit = False; break
                try:
                    h = float(str(v).split(",")[0])
                except Exception:
                    w_hit = False; break
                if "hsl_hue_min" in cond and h < float(cond["hsl_hue_min"]): w_hit = False; break
                if "hsl_hue_max" in cond and h > float(cond["hsl_hue_max"]): w_hit = False; break
                continue
            if not _hit(qs, {_kshort: cond}):
                w_hit = False; break
        if not w_hit:
            continue
        if c:
            c_hit = True
            for k, cond in c.items():
                _kshort = k.split(".", 1)[1] if "." in k else k
                if not _hit(qs, {_kshort: cond}):
                    c_hit = False; break
            if not c_hit:
                continue
        out.append((r["id"], r.get("severity", "medium"), r.get("why", ""), r.get("fix", "")))
    return out


def main(argv):
    from engine.qa.preset_schema_check import SKIP_FILES
    names = sorted(f[:-5] for f in os.listdir(PRESET_DIR)
                   if f.endswith(".json") and not f.startswith("._") and f not in SKIP_FILES)
    rules = json.load(open(RULES_FILE, encoding="utf-8")).get("rules", [])
    nbad = 0
    rows = []
    for n in names:
        try:
            bad = check_preset(n, rules)
        except Exception as e:
            bad = [("<exception>", "high", str(e), "")]
        if bad:
            nbad += 1
            rows.append((n, bad))
    print("=" * 72)
    print("参数冲突检测（规则 %d 条，preset %d 个）" % (len(rules), len(names)))
    print("=" * 72)
    for n, bad in rows:
        print("✗ %s" % n)
        for rid, sev, why, fix in bad:
            print("    [%s/%s] %s" % (rid, sev, why))
            if fix:
                print("        ⇒ %s" % fix)
    print("-" * 72)
    print("有冲突的 preset: %d / %d" % (nbad, len(names)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
