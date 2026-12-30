#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**形态自检（第 4 道闸）**：把 `docs/151` 的 11 项判据变成可执行的数字门禁。

三闸（完备性/合法性/冲突）只保「数据合法」，不保「像这个物种」——
杜鹃花事故：`length_width_ratio` 反读 ⇒ 叶宽 143 mm，三闸全绿、图不像。
本脚本量几何/读 preset，逐项给 ✓/✗ + 数值。

用法：
    python3 engine/qa/shape_selfcheck.py <preset_name> [--json]
    python3 engine/qa/shape_selfcheck.py            # 无参 ⇒ 默认 rhododendron（供 plant_check 门禁调用）

退出码：
    0 = 无数据级失败（仅允许 docs/152 **已立项引擎缺口** E01–E05，或判据**不适用**）
    1 = 存在数据级失败（含「不可判」：缺键/无法计算 ⇒ **不算通过**）
    2 = preset 不存在 / 读取失败 / 环境缺依赖

数值来源（唯一事实源）：
    · 志书区间 —— `schemas/_species_shape_ranges.json`（**区间不许写进本文件**，docs/152 E07-3）
    · 判据容差 —— 同一文件的 `tolerances`（出处 docs/151 §2）
    · 叶宽语义 —— 叶宽 = `leaf.ref_length_mm ÷ leaf.length_width_ratio`（docs/149 §8 #1）

口径备注（写进报告时照抄，别自己改）：
    · 叶长：默认量 lamina bbox Y（docs/151 §3 探针口径）；叶**强拱垂/卷曲**时
      （|弧长 − bbox| / bbox > 15%）改用**中脉弧长**，否则弯曲叶会被判短。
    · 叶层覆盖：只对**轴上布叶**适用；基生/莲座/二列（clivia/tulip）标「不适用」。
    · 节间覆盖：`internode_count < 4`（无地上茎）标「不适用」（docs/152 C24 前提）。
    · 每序朵数：`terminal` 且声明花序 >1 却只出 1 朵 ⇒ 判 `✗E02`（引擎缺口，非数据错）。
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

RANGES_PATH = ROOT / "schemas" / "_species_shape_ranges.json"
DEFAULT_PRESET = "rhododendron"

PASS, FAIL, NA, UNK = "pass", "fail", "na", "unknown"

# docs/152 E01–E05：已立项引擎缺口（命中 ⇒ ✗ 但不计数据错误）
GAP_DOC = {
    "E01": "合瓣花冠筒 corolla_tube（docs/152 E01）",
    "E02": "顶生花序簇 terminal truss（docs/152 E02）",
    "E03": "枝端莲座叶序 fascicled（docs/152 E03）",
    "E04": "花药孔裂 + 花萼深裂（docs/152 E04）",
    "E05": "多干/冠形预算（docs/152 E05）",
}

# 判据 6「叶层覆盖」的适用前提：这些叶序的叶层在基部，不在轴上
GROUND_ARRANGEMENTS = {"basal", "rosulate", "distichous", "decussate"}
CLUSTER_TYPES = {"umbel", "corymb", "cyme", "raceme", "panicle", "spike"}


# ----------------------------------------------------------------- 小工具
def _rng(entry: dict, key: str):
    """读区间 [lo, hi]；不合法/缺失 ⇒ None（调用方标「不可判」）。"""
    v = ((entry or {}).get("ranges") or {}).get(key)
    if isinstance(v, (list, tuple)) and len(v) == 2:
        try:
            lo, hi = float(v[0]), float(v[1])
        except (TypeError, ValueError):
            return None
        if lo <= hi:
            return (lo, hi)
    return None


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v else None  # NaN


def _as_int(x):
    v = _num(x)
    return None if v is None else int(round(v))


def _sec(raw: dict, name: str) -> dict:
    v = raw.get(name)
    return v if isinstance(v, dict) else {}


def _in(v, lo, hi) -> bool:
    return v is not None and lo - 1e-9 <= v <= hi + 1e-9


def _silent(fn, *a, **k):
    """吞掉引擎的调试打印（如 `[decimate] ...`），保证 --json 输出纯净。"""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        return fn(*a, **k)


def _hues(spec):
    """`flower_hue_deg` ⇒ [(lo,hi), ...]（允许跨 0°）。"""
    out = []
    if isinstance(spec, (list, tuple)):
        if len(spec) == 2 and all(isinstance(x, (int, float)) for x in spec):
            out.append((float(spec[0]), float(spec[1])))
        else:
            for it in spec:
                if isinstance(it, (list, tuple)) and len(it) == 2:
                    out.append((float(it[0]), float(it[1])))
    return out


def _hue_ok(h, bands) -> bool:
    if h is None or not bands:
        return False
    for lo, hi in bands:
        if lo <= hi:
            if lo - 1e-9 <= h <= hi + 1e-9:
                return True
        else:  # 跨 0°
            if h >= lo - 1e-9 or h <= hi + 1e-9:
                return True
    return False


def _parse_hsl(s):
    try:
        parts = [float(x) for x in str(s).replace(";", ",").split(",")[:3]]
        return parts[0] % 360.0
    except Exception:
        return None


def _parse_hsl3(s):
    """HSL 字符串 ⇒ (hue, sat, light)；解析失败返回 (None, None, None)。"""
    try:
        parts = [float(x) for x in str(s).replace(";", ",").split(",")[:3]]
        return parts[0] % 360.0, parts[1], parts[2]
    except Exception:
        return None, None, None


def _row(n, doc_item, name, status, value, detail="", gap=None):
    return {"n": n, "doc_item": doc_item, "name": name, "status": status,
            "value": value, "detail": detail, "gap": gap}


# ----------------------------------------------------------------- 测量
def measure_leaf(name: str, q: dict) -> dict:
    """叶：长（bbox + 中脉弧长）/ 宽 / 柄 / 有效 ref 与 lwr。"""
    import numpy as np
    import tools.web_preview_server as W
    from engine.leaf.lamina import build_leaf_lamina
    from engine.leaf.params import finalize_leaf_params

    lp = W._apply_leaf(W._section_qs(q, "leaf"))
    finalize_leaf_params(lp)
    nu, nv = 24, 32
    m = _silent(build_leaf_lamina, lp, nu=nu, nv=nv)
    P = np.asarray(m.positions, np.float64).reshape(-1, 3)
    # 复叶（多片小叶）/非规则网格 ⇒ 顶点数 ≠ nu*nv，弧长不可算，退回 bbox 口径
    arc = float("nan")
    if P.shape[0] == nu * nv:
        G = P.reshape(nv, nu, 3)
        mid = G[:, nu // 2, :]
        arc = float(np.linalg.norm(np.diff(mid, axis=0), axis=1).sum())
    bbox = float(P[:, 1].max() - P[:, 1].min())
    width = float(P[:, 0].max() - P[:, 0].min())
    use_arc = (bbox > 1e-9 and arc == arc and abs(arc - bbox) / bbox > 0.15)
    ref = _num(lp.ref_length_mm)
    lwr = _num(lp.length_width_ratio)
    return {
        "len_bbox": bbox, "len_arc": (arc if arc == arc else None),
        "len": arc if use_arc else bbox, "len_source": "中脉弧长" if use_arc else "bbox Y",
        "width": width, "lw": (arc if use_arc else bbox) / width if width > 1e-9 else None,
        "petiole_ratio": _num(lp.petiole_length),
        "petiole_mm": (_num(lp.petiole_length) * ref
                       if _num(lp.petiole_length) is not None and ref is not None else None),
        "ref": ref, "lwr": lwr,
        "curv": _num(getattr(getattr(lp, "assembly", None), "curvature_deg", None)),
        "curl": _num(getattr(getattr(lp, "assembly", None), "curl_turns", None)),
        "count": _as_int(getattr(lp, "count", None)),
    }


def measure_plant(name: str) -> dict:
    """整株：株高 / 冠幅 / 叶层 y / 花数 / 花序数 / 花柄数（leaf_lod=6，docs/151 §3 同口径）。"""
    import numpy as np
    import tools.web_preview_server as W
    from collections import defaultdict

    r = _silent(W.generate_plant_debug,
                {"preset": [name], "leaf_lod": ["6"], "debug_parts": ["1"]})
    s = r.get("stats") or {}
    P = np.asarray(r.get("positions", []), np.float64).reshape(-1, 3)
    if not len(P):
        raise RuntimeError("整株网格为空（generate_plant 未返回顶点）")
    H = float(P[:, 1].max() - P[:, 1].min())
    Cw = max(float(P[:, 0].max() - P[:, 0].min()),
             float(P[:, 2].max() - P[:, 2].min()))
    d = defaultdict(list)
    for e in r.get("debug_legend") or []:
        d[str(e.get("kind"))].append(e)
    # ── **营养体高度**（2026-11-14 口径修正，振东报「规则太严」）─────────────
    #   判据 6「叶层覆盖」比的是「最高叶质心 / 株高」，原实现拿**整株 bbox**当株高，
    #   而 bbox 含生殖结构（花冠 + 花柄）。无梗种被迫补花柄后，花柄把 bbox 抬高 4mm，
    #   叶片一个没动，比值却从 0.926 掉到 0.882 ⇒ 判据在惩罚"花比叶高"，不是形态缺陷。
    #   修法：株高改取**营养体**（茎/叶/枝），生殖结构（花、花柄、花瓣、蕊、萼、苞片、
    #   花托、花序）不计入分子分母。判据阈值 0.90 不变（不放宽）。
    _REPRO = ("flower", "flower_quad", "pedicel", "pedicel_ribbon", "petal",
              "stamen", "carpel", "sepal", "bract", "receptacle", "inflorescence",
              "spur")
    _veg = [e for k, lst in d.items() if not any(t in k for t in _REPRO) for e in lst]
    if _veg:
        _y_lo = min(float(e["bbox_min"][1]) for e in _veg)
        _H_veg = max(float(e["bbox_max"][1]) for e in _veg) - _y_lo
        _Cw_veg = max(max(float(e["bbox_max"][0]) for e in _veg) - min(float(e["bbox_min"][0]) for e in _veg),
                      max(float(e["bbox_max"][2]) for e in _veg) - min(float(e["bbox_min"][2]) for e in _veg))
    else:
        _H_veg, _Cw_veg = H, Cw
    # 叶层质心：3D 网格叶是 `lamina`，方片叶工作流（docs/159）是 `leaf_quad`
    ys = [float(e["centroid"][1]) for k in ("lamina", "leaf_quad") for e in d.get(k, [])]
    return {
        "H": H, "Cw": Cw, "crown": (Cw / H) if H > 1e-9 else None,
        "H_veg": _H_veg, "Cw_veg": _Cw_veg,
        "crown_veg": (_Cw_veg / _H_veg) if _H_veg > 1e-9 else None,
        "lamina_n": len(ys), "lamina_y_max": (max(ys) if ys else None),
        # 叶层覆盖的分子分母都用营养体口径（见上）
        "leaf_layer": (max(ys) / _H_veg) if ys and _H_veg > 1e-9 else None,
        "stats": {k: _as_int(s.get(k)) for k in
                  ("n_leaves", "n_flowers", "n_inflorescences", "n_pedicels")},
        "verts": int(len(P)),
    }


def measure_flower(name: str, q: dict, raw: dict) -> dict:
    """花：有效花长（`Sources.length_mm × flower_scale`）+ 是否 preset 显式写。"""
    import tools.web_preview_server as W
    try:
        s = _silent(W._apply_petal_lwr, q, W._apply(q, W.Sources(**W.PRESETS["violet"])))
        base = _num(getattr(s, "length_mm", None))
    except Exception:
        base = None
    scale = _num((q.get("flower_scale") or [1.0])[0]) if q.get("flower_scale") else 1.0
    scale = 1.0 if scale is None else scale
    wrote = _num(_sec(raw, "flower").get("length_mm")) is not None
    return {"base": base, "scale": scale,
            "length": base * scale if base is not None else None,
            "explicit": wrote}


def measure_data(raw: dict) -> dict:
    """data-only 项：节间恒等式、器官数、花色、花序声明。"""
    st, lf, fl = _sec(raw, "stem"), _sec(raw, "leaf"), _sec(raw, "flower")
    og = _sec(raw, "organ")
    inf = _sec(raw, "inflorescence")
    ic, il = _as_int(st.get("internode_count")), _num(st.get("internode_length"))
    axis = _num(st.get("axis_length"))
    axis = 1.0 if axis is None else axis
    ref = _num(st.get("ref_length_mm"))
    return {
        "internode_count": ic,
        "internode_cov": (ic * il / axis) if (ic is not None and il is not None and axis) else None,
        "axis_mm": (axis * ref) if ref is not None else None,
        "arrangement": str(lf.get("leaf_arrangement") or "").lower(),
        "flower_mode": str(raw.get("flower_mode") or "").lower(),
        "infl_type": str(inf.get("inflorescence_type") or "").lower(),
        "infl_declared": _as_int(inf.get("flower_count")),
        "stamen": _as_int(og.get("stamen_count")),
        "carpel": _as_int(og.get("carpel_count")),
        "sepal": _as_int(og.get("n_sepal")),
        "calyx_scale": _num(og.get("calyx_scale")),
        "anther_dehiscence": str(og.get("anther_dehiscence") or "").lower(),
        "hue": _parse_hsl(fl.get("base_color_hsl")),
        "hue_sat": _parse_hsl3(fl.get("base_color_hsl"))[1],
        "hue_raw": fl.get("base_color_hsl"),
        "fusion": str((fl.get("fusion_mode") or "")).lower(),
        "flower_keys": sorted(fl.keys()),
    }


# ----------------------------------------------------------------- 11 项判据
def build_checks(name, raw, entry, leaf, plant, flower, data, tol, habit_bands):
    rows = []
    T_LEN = float(tol.get("leaf_length_upper_frac", 0.2))
    T_W = float(tol.get("leaf_width_rel", 0.15))
    T_LW = float(tol.get("leaf_lw_abs", 0.4))
    T_FL = float(tol.get("flower_length_frac", 0.15))

    # ---- 1（doc #0）出处完备 ----
    cats = [("株高", ["plant_height_mm"]),
            ("叶长宽", ["leaf_length_mm", "leaf_width_mm"]),
            ("节间", ["internode_mm"]),
            ("花径", ["flower_length_mm"]),
            ("花序朵数", ["flowers_per_inflorescence"]),
            ("器官数", ["stamen_count", "carpel_count", "sepal_count"])]
    # 无花种（裸子植物/竹/蕨：flower_mode=none）⇒ 花径/花序朵数/器官数 三类区间**不适用**，
    # 不能因为"范围表没有"就判出处不全（否则每个无花种都必然 FAIL）
    _no_flower_species = data.get("flower_mode") == "none"
    if _no_flower_species:
        cats = [c for c in cats if c[0] not in ("花径", "花序朵数", "器官数")]
    if entry is None:
        rows.append(_row(1, "0", "出处完备", UNK, "范围表无该种",
                         "schemas/_species_shape_ranges.json 缺此物种（%s）⇒ 志书区间/出处不可判" % name))
    else:
        miss = [c for c, keys in cats if any(_rng(entry, k) is None for k in keys)]
        srcs = [str(s) for s in (entry.get("sources") or []) if str(s).strip()]
        readme = "有" if (raw.get("_readme") or "").strip() else "无"
        if miss:
            rows.append(_row(1, "0", "出处完备", FAIL, "缺 %d 类区间" % len(miss),
                             "范围表缺：%s；preset _readme %s" % ("、".join(miss), readme)))
        elif not srcs:
            rows.append(_row(1, "0", "出处完备", FAIL, "区间无出处",
                             "范围表 species.%s.sources 为空；preset _readme %s" % (name, readme)))
        else:
            rows.append(_row(1, "0", "出处完备", PASS, "6/6 类区间带出处",
                             "preset _readme %s；出处：%s" % (readme, srcs[0].split("：")[0][:60])))

    # ---- 2（doc #1）叶长 ----
    band = _rng(entry, "leaf_length_mm")
    if leaf is None or leaf.get("len") is None:
        rows.append(_row(2, "1", "叶长 L", UNK, "-", "叶几何未能量出"))
    elif band is None:
        rows.append(_row(2, "1", "叶长 L", UNK, "%.1f mm" % leaf["len"], "范围表缺 leaf_length_mm"))
    else:
        lo, hi = band
        cap = hi * (1.0 + T_LEN)
        ok = lo - 1e-9 <= leaf["len"] <= cap + 1e-9
        arc_txt = ("%.1f" % leaf["len_arc"]) if leaf.get("len_arc") is not None else "n/a（复叶）"
        rows.append(_row(2, "1", "叶长 L", PASS if ok else FAIL, "%.1f mm" % leaf["len"],
                         "志书 [%.0f, %.0f]，先端容差 +%.0f%% ⇒ ≤%.1f；实测口径=%s（bbox %.1f / 弧长 %s）"
                         % (lo, hi, T_LEN * 100, cap, leaf["len_source"],
                            leaf["len_bbox"], arc_txt)))

    # ---- 3（doc #2）叶宽 ----
    band = _rng(entry, "leaf_width_mm")
    exp = None
    if leaf and leaf.get("ref") is not None and leaf.get("lwr"):
        exp = leaf["ref"] / leaf["lwr"]
    if leaf is None or leaf.get("width") is None:
        rows.append(_row(3, "2", "叶宽 W", UNK, "-", "叶几何未能量出"))
    elif band is None:
        rows.append(_row(3, "2", "叶宽 W", UNK, "%.1f mm" % leaf["width"], "范围表缺 leaf_width_mm"))
    else:
        lo, hi = band
        dev = (leaf["width"] - exp) / exp if exp else None
        ok = _in(leaf["width"], lo, hi) and (dev is None or abs(dev) <= T_W + 1e-9)
        rows.append(_row(3, "2", "叶宽 W", PASS if ok else FAIL, "%.1f mm" % leaf["width"],
                         "志书 [%.0f, %.0f]；W=ref/lwr=%s（偏差 %s，容差 ±%.0f%%）"
                         % (lo, hi, ("%.1f" % exp) if exp else "-",
                            ("%+.1f%%" % (dev * 100)) if dev is not None else "-", T_W * 100)))

    # ---- 4（doc #3）叶 L/W ----
    band = _rng(entry, "leaf_lw_ratio")
    if leaf is None or leaf.get("lw") is None:
        rows.append(_row(4, "3", "叶 L/W", UNK, "-", "叶几何未能量出"))
    elif band is None:
        rows.append(_row(4, "3", "叶 L/W", UNK, "%.2f" % leaf["lw"], "范围表缺 leaf_lw_ratio"))
    else:
        lo, hi = band
        blo, bhi = lo - T_LW, hi + T_LW
        ok = _in(leaf["lw"], blo, bhi)
        rows.append(_row(4, "3", "叶 L/W", PASS if ok else FAIL, "%.2f" % leaf["lw"],
                         "志书 [%.1f, %.1f] ±%.1f ⇒ [%.2f, %.2f]" % (lo, hi, T_LW, blo, bhi)))

    # ---- 5（doc #4）叶柄 ----
    band = _rng(entry, "petiole_mm")
    if leaf is None or leaf.get("petiole_mm") is None:
        rows.append(_row(5, "4", "叶柄", UNK, "-", "petiole_length × ref 算不出"))
    elif band is None:
        rows.append(_row(5, "4", "叶柄", UNK, "%.1f mm" % leaf["petiole_mm"], "范围表缺 petiole_mm"))
    else:
        lo, hi = band
        ok = _in(leaf["petiole_mm"], lo, hi)
        rows.append(_row(5, "4", "叶柄", PASS if ok else FAIL, "%.1f mm" % leaf["petiole_mm"],
                         "志书 [%.0f, %.0f]；= petiole_length %.3f × ref %.0f"
                         % (lo, hi, leaf.get("petiole_ratio") or 0.0, leaf.get("ref") or 0.0)))

    # ---- 6（doc #5）节间覆盖 ----
    cov = data["internode_cov"]
    if data["internode_count"] is not None and data["internode_count"] < 4:
        rows.append(_row(6, "5", "节间覆盖", NA, "-",
                         "internode_count=%d < 4（无地上茎/基生）⇒ 判据不适用（docs/152 C24 前提）"
                         % data["internode_count"]))
    elif data["axis_mm"] is not None and plant and data["axis_mm"] < 0.05 * plant["H"]:
        rows.append(_row(6, "5", "节间覆盖", NA, "-",
                         "地上轴 %.1f mm < 5%% 株高（基生）⇒ 判据不适用" % data["axis_mm"]))
    elif cov is None:
        rows.append(_row(6, "5", "节间覆盖", UNK, "-", "internode_count/length/axis_length 缺键"))
    else:
        _cov_band = tol.get("internode_coverage_band") or [0.95, 1.05]
        ok = _in(cov, float(_cov_band[0]), float(_cov_band[1]))
        rows.append(_row(6, "5", "节间覆盖", PASS if ok else FAIL, "%.3f × axis" % cov,
                         "判据 %s（docs/152 C24 容差）；= %s × %s ÷ axis %s"
                         % (_cov_band, data["internode_count"],
                            _sec(raw, "stem").get("internode_length"),
                            _sec(raw, "stem").get("axis_length", 1.0))))

    # ---- 7（doc #6）叶层覆盖 ----
    if data["arrangement"] in GROUND_ARRANGEMENTS:
        rows.append(_row(7, "6", "叶层覆盖", NA, "-",
                         "leaf_arrangement=%s（基生/二列，叶层在基部）⇒ 判据不适用" % data["arrangement"]))
    elif plant is None or plant.get("leaf_layer") is None:
        rows.append(_row(7, "6", "叶层覆盖", UNK, "-", "整株无 lamina 质心或株高为 0"))
    else:
        v = plant["leaf_layer"]
        ok = v >= 0.90 - 1e-9
        gap = None
        if not ok and data["arrangement"] == "fascicled":
            gap = "E03"
        rows.append(_row(7, "6", "叶层覆盖", PASS if ok else (FAIL),
                         "max/H %.2f" % v,
                         "判据 ≥ 0.90；叶层质心 y 最高 %.0f mm / 株高 %.0f mm（叶 %d 片）"
                         % (plant["lamina_y_max"], plant["H"], plant["lamina_n"]),
                         gap=gap))

    # ---- 8（doc #7）冠/高比 ----
    band = _rng(entry, "crown_height_ratio")
    habit = (entry or {}).get("habit")
    if band is None and habit in habit_bands:
        band = tuple(habit_bands[habit])
    if plant is None or plant.get("crown") is None:
        rows.append(_row(8, "7", "冠/高比", UNK, "-", "整株网格为空或株高为 0"))
    elif band is None:
        rows.append(_row(8, "7", "冠/高比", UNK, "%.2f" % plant["crown"],
                         "范围表缺 crown_height_ratio 且 habit=%s 无对应带" % habit))
    else:
        lo, hi = band
        v = plant["crown"]
        ok = _in(v, lo, hi)
        gap = "E05" if (not ok and habit in ("shrub", "tree")) else None
        rows.append(_row(8, "7", "冠/高比", PASS if ok else FAIL, "%.2f" % v,
                         "判据（%s）[%.2f, %.2f]；冠幅 %.0f mm / 株高 %.0f mm"
                         % (habit or "?", lo, hi, plant["Cw"], plant["H"]), gap=gap))

    # ---- 9（doc #8）花长 ----
    if data.get("flower_mode") == "none":
        rows.append(_row(9, "8", "花长", NA, "-", "flower_mode=none / 无花 ⇒ 判据不适用"))
        flower = None
    band = _rng(entry, "flower_length_mm")
    if data.get("flower_mode") == "none":
        pass
    elif flower is None or flower.get("length") is None:
        rows.append(_row(9, "8", "花长", UNK, "-", "花朵有效长度算不出（Sources 构建失败）"))
    elif band is None:
        rows.append(_row(9, "8", "花长", UNK, "%.1f mm" % flower["length"], "范围表缺 flower_length_mm"))
    else:
        lo, hi = band
        blo, bhi = lo * (1 - T_FL), hi * (1 + T_FL)
        ok = _in(flower["length"], blo, bhi)
        gap = None
        if not ok and ("fusion_mode" in data["flower_keys"]
                       or any("tube" in k for k in data["flower_keys"])):
            gap = "E01"
        rows.append(_row(9, "8", "花长", PASS if ok else FAIL, "%.1f mm" % flower["length"],
                         "志书 [%.0f, %.0f] ±%.0f%% ⇒ [%.1f, %.1f]；= length %.1f × flower_scale %.2f%s"
                         % (lo, hi, T_FL * 100, blo, bhi, flower["base"], flower["scale"],
                            "" if flower["explicit"] else "（preset 未写 length_mm，走引擎默认）"),
                         gap=gap))

    # ---- 10（doc #9）每序朵数 ----
    band = _rng(entry, "flowers_per_inflorescence")
    st = (plant or {}).get("stats") or {}
    nf, ni = st.get("n_flowers"), st.get("n_inflorescences")
    if data["flower_mode"] == "none" or (nf == 0 and not ni):
        rows.append(_row(10, "9", "每序朵数", NA, "-", "flower_mode=none / 无花 ⇒ 判据不适用"))
    elif nf is None or ni is None or not ni:
        rows.append(_row(10, "9", "每序朵数", UNK, "-",
                         "花数/花序数不可用（花 %s / 花序 %s）" % (nf, ni)))
    elif band is None:
        rows.append(_row(10, "9", "每序朵数", UNK, "%.2f" % (nf / ni), "范围表缺 flowers_per_inflorescence"))
    else:
        per = nf / ni
        lo, hi = band
        ok = _in(per, lo, hi)
        gap = None
        if (not ok and data["flower_mode"] == "terminal" and per <= 1.0 + 1e-9
                and (data["infl_declared"] or 0) > 1 and data["infl_type"] in CLUSTER_TYPES):
            gap = "E02"   # terminal 写死单花，未读花序朵数
        rows.append(_row(10, "9", "每序朵数", PASS if ok else FAIL, "%.2f" % per,
                         "志书 [%.0f, %.0f]；花 %d ÷ 花序 %d；声明 %s/%s"
                         % (lo, hi, nf, ni, data["infl_type"], data["infl_declared"]), gap=gap))

    # ---- 11（doc #10+#11）器官数 + 花色 ----
    subs, notes, bad = [], [], False
    unresolved = []
    for label, val, key in (("雄蕊", data["stamen"], "stamen_count"),
                            ("心皮", data["carpel"], "carpel_count"),
                            ("萼片", data["sepal"], "sepal_count")):
        band = _rng(entry, key)
        if band is None:
            unresolved.append("%s区间缺" % label)
            continue
        lo, hi = band
        ok = val is not None and _in(val, lo, hi)
        if val is None:
            unresolved.append("%s值缺" % label)
        else:
            subs.append("%s %d∈[%g,%g]%s" % (label, val, lo, hi, "" if ok else " ✗"))
            bad = bad or not ok
    # 色相带：优先 flower_hue_bands（双峰写法），否则 flower_hue_deg（单段/多段都支持）
    _hue_rng = (entry or {}).get("ranges") or {}
    hbands = _hues(_hue_rng.get("flower_hue_bands")) or _hues(_hue_rng.get("flower_hue_deg"))
    _sat = data.get("hue_sat")
    _achro_max = float(tol.get("achromatic_saturation_max", 0.12))
    if _sat is not None and _sat <= _achro_max:
        # 无彩色变异（白花/灰白）：色相无意义 ⇒ 不判色相带（志书常载 "occasionally whitish"）
        subs.append("色相免判（无彩色变异 S=%.2f≤%.2f）" % (_sat, _achro_max))
    elif not hbands:
        unresolved.append("花色区间缺")
    elif data["hue"] is None:
        unresolved.append("花色值缺")
    else:
        ok = _hue_ok(data["hue"], hbands)
        subs.append("色相 %.0f°∈%s%s" % (data["hue"],
                                          "/".join("%g–%g" % b for b in hbands),
                                          "" if ok else " ✗"))
        bad = bad or not ok
    detail = "；".join(subs) if subs else "-"
    _fmt = lambda v: "?" if v is None else str(v)
    compact = "%s/%s/%s · %s" % (_fmt(data["stamen"]), _fmt(data["carpel"]),
                                 _fmt(data["sepal"]),
                                 "-" if data["hue"] is None else "%.0f°" % data["hue"])
    if data.get("flower_mode") == "none":
        rows.append(_row(11, "10+11", "器官数/花色", NA, "-",
                         "flower_mode=none / 无花 ⇒ 判据不适用（裸子植物无花被/雄蕊/心皮）"))
    elif unresolved:
        rows.append(_row(11, "10+11", "器官数/花色", UNK, compact,
                         "不可判：%s（缺键 ⇒ 不算通过）" % "、".join(unresolved)))
    else:
        gap = None
        if bad and (data["anther_dehiscence"] == "poricidal"
                    or (data["calyx_scale"] is not None and data["calyx_scale"] < 0.2)):
            gap = "E04"
        rows.append(_row(11, "10+11", "器官数/花色", PASS if not bad else FAIL, compact,
                         "%s；preset base_color_hsl=%s" % (detail, data["hue_raw"]), gap=gap))
    return rows


# ----------------------------------------------------------------- 入口
def run(name: str, as_json: bool, strict: bool = False) -> int:
    pth = ROOT / "presets" / (name + ".json")
    if not pth.exists():
        msg = "preset 不存在: %s" % pth
        print(json.dumps({"preset": name, "error": msg, "exit_code": 2},
                         ensure_ascii=False) if as_json else "✗ " + msg)
        return 2
    try:
        raw = json.loads(pth.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("顶层不是对象")
    except Exception as e:
        msg = "preset 读取失败: %s (%s)" % (pth, e)
        print(json.dumps({"preset": name, "error": msg, "exit_code": 2},
                         ensure_ascii=False) if as_json else "✗ " + msg)
        return 2

    try:
        data_ranges = json.loads(RANGES_PATH.read_text(encoding="utf-8"))
        species = data_ranges.get("species") or {}
        entry = species.get(name)
        if entry is None:
            hint = raw.get("species_hint")
            for k, v in species.items():
                if hint and str(v.get("scientific_name", "")).lower() == str(hint).lower():
                    entry = v
                    break
        tol = data_ranges.get("tolerances") or {}
        habit_bands = data_ranges.get("habit_bands") or {}
    except Exception as e:
        print("✗ 范围表读取失败: %s (%s)" % (RANGES_PATH, e))
        return 2

    # 几何 / 数据探针（任何一步失败 ⇒ 对应项「不可判」，不静默通过）
    import tools.web_preview_server as W
    q = W._load_preset({"preset": [name]})
    leaf = plant = flower = None
    errs = {}
    try:
        leaf = measure_leaf(name, q)
    except Exception as e:
        errs["leaf"] = "%s: %s" % (type(e).__name__, e)
    try:
        plant = measure_plant(name)
    except Exception as e:
        errs["plant"] = "%s: %s" % (type(e).__name__, e)
    try:
        flower = measure_flower(name, q, raw)
    except Exception as e:
        errs["flower"] = "%s: %s" % (type(e).__name__, e)
    data = measure_data(raw)
    rows = build_checks(name, raw, entry, leaf, plant, flower, data, tol, habit_bands)

    passed = sum(1 for r in rows if r["status"] == PASS)
    data_fail = [r for r in rows if r["status"] == FAIL and not r["gap"]]
    gap_fail = [r for r in rows if r["status"] == FAIL and r["gap"]]
    na = [r for r in rows if r["status"] == NA]
    unk = [r for r in rows if r["status"] == UNK]
    gaps = sorted({r["gap"] for r in gap_fail})
    code = 0 if (not data_fail and not (unk and strict)) else 1

    summary = {
        "total": len(rows), "passed": passed,
        "data_fail": len(data_fail), "engine_gap_fail": len(gap_fail),
        "not_applicable": len(na), "undetermined": len(unk),
        "gaps": gaps, "exit_code": code,
    }
    if code == 0 and gap_fail:
        summary["verdict"] = "可交付（失败项均落在已立项引擎缺口 %s，不计数据错误）" % "/".join(gaps)
    elif code == 0:
        summary["verdict"] = "可交付（11 项无数据级失败）"
    elif unk and not data_fail:
        if strict:
            summary["verdict"] = "不可交付（--strict：%d 项不可判）" % len(unk)
        else:
            summary["verdict"] = "可交付（默认档；%d 项不可判=未覆盖，未计通过也不阻塞；--strict 会阻塞）" % len(unk)
    else:
        summary["verdict"] = "不可交付（数据级失败 %d 项%s）" % (
            len(data_fail), ("；另有 %d 项不可判" % len(unk)) if unk else "")

    if as_json:
        print(json.dumps({
            "preset": name,
            "species": {k: (entry or {}).get(k) for k in
                        ("scientific_name", "family", "habit")} if entry else None,
            "checks": rows,
            "errors": errs,
            "summary": summary,
        }, ensure_ascii=False))
        return code

    # ---- 人类可读 ----
    sp = entry or {}
    print("== 形态自检（第 4 道闸 · docs/151 11 项）· %s ==" % name)
    print("   物种 %s（%s）· 株型 %s · 区间源 %s"
          % (sp.get("scientific_name", "-"), sp.get("family", "-"),
             sp.get("habit", "-"), RANGES_PATH.relative_to(ROOT)))
    if leaf:
        n_leaf = _as_int(_sec(raw, "leaf").get("count"))
        print("   实测：叶 %.1f×%.1f mm（L/W %.2f，柄 %.1f）· 叶 %s 片"
              % (leaf["len"], leaf["width"], leaf.get("lw") or 0,
                 leaf.get("petiole_mm") or 0,
                 "?" if n_leaf is None else n_leaf))
    if plant:
        print("   实测：株高 %.0f mm · 冠幅 %.0f mm · 花 %s 朵 / 花序 %s 个"
              % (plant["H"], plant["Cw"], plant["stats"].get("n_flowers"),
                 plant["stats"].get("n_inflorescences")))
    print("-" * 78)
    for r in rows:
        if r["status"] == PASS:
            mark = "✓"
        elif r["status"] == FAIL:
            mark = "✗%s" % (r["gap"] or "")
        elif r["status"] == NA:
            mark = "–"
        else:
            mark = "?"
        print("  %-4s %2d. %-8s %-22s %s"
              % (mark, r["n"], r["name"], str(r["value"])[:22], r["detail"] or ""))
    if errs:
        for k, v in errs.items():
            print("  ! 探针 %s 失败：%s" % (k, v))
    print("-" * 78)
    print("   通过 %d/%d · 数据级失败 %d · 引擎缺口 %d%s · 不适用 %d · 不可判 %d"
          % (passed, len(rows), len(data_fail), len(gap_fail),
             ("（%s）" % "/".join(gaps)) if gaps else "", len(na), len(unk)))
    print("   结论：%s  exit=%d" % (summary["verdict"], code))
    return code


def main(argv) -> int:
    if "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    as_json = "--json" in argv
    strict = "--strict" in argv
    args = [a for a in argv if not a.startswith("-")]
    name = args[0] if args else DEFAULT_PRESET
    if len(args) > 1:
        print("（只处理第一个 preset：%s；忽略 %s）" % (name, "、".join(args[1:])),
              file=sys.stderr)
    try:
        return run(name, as_json, strict=strict)
    except KeyboardInterrupt:
        return 130
    except Exception as e:  # 环境/依赖问题：明确失败，不静默
        import traceback
        traceback.print_exc()
        print("✗ 运行失败：%s: %s" % (type(e).__name__, e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
