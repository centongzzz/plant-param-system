"""diagnose · 偏差归因与闭式反解（M3 · T-11 / T-12）

定位：接在 T-08 区间回检之后。回检标出 FAIL / warn 的项，本模块回答两件事：
  1. 改哪个参数（责任集合 + 方向）——映射表在数据层 `schemas/_diagnose_map.json`，
     增删映射不改本代码；
  2. 建议值是多少（闭式反解）——`ref_new = ref × 目标中值 / 实测`（反比项反向），
     夹回真值区间。

默认**只读**：只给建议值，不改 preset。`--write` 才回写，且仅反解得出连续值的
proportional / inverse_ratio 项；count / composite 只给方向。回滚走 git。

口径：建议值代入后目标是把偏差收敛到真值区间内（≤15% 贴边带）；反解是一阶线性
估计，非迭代求解，收敛结果以二次回检为准。
"""
from __future__ import annotations

import json
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from engine.qa import range_consistency_check as rc
from engine.qa import species_ranges as sr

MAP_PATH = os.path.join(_ROOT, "schemas", "_diagnose_map.json")
PRESET_DIR = os.path.join(_ROOT, "presets")

_cache = {}


def _load_map():
    if "map" not in _cache:
        try:
            _cache["map"] = json.load(open(MAP_PATH, encoding="utf-8"))
        except Exception:
            _cache["map"] = {"items": {}}
    return _cache["map"]


def _get(d, dotted):
    cur = d
    for part in str(dotted).split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _set(d, dotted, val):
    parts = str(dotted).split(".")
    cur = d
    for part in parts[:-1]:
        cur = cur.setdefault(part, {})
    cur[parts[-1]] = val


def solve(scale, actual, expected, current, clamp_range=None):
    """闭式反解建议值；不可反解（count/composite/缺值）返回 None。

    clamp_range: 建议值夹取区间（默认用本项 expected）；反比项（lwr）须传
    自身长宽比区间，避免拿 mm 区间夹无量纲比值。
    """
    if current is None or actual is None or expected is None:
        return None
    lo, hi = expected
    if lo is None or hi is None:
        return None
    mid = (float(lo) + float(hi)) / 2.0
    if scale == "proportional":
        v = float(current) * mid / float(actual)
    elif scale == "inverse_ratio":
        v = float(current) * float(actual) / mid
    else:
        return None
    clo, chi = clamp_range if clamp_range and clamp_range[0] is not None else (lo, hi)
    v = max(float(clo), min(float(chi), v))
    return round(v, 3)


def diagnose(range_result, preset_data=None):
    """对回检结果里 FAIL/warn 的项归因。返回诊断清单。"""
    items = (_load_map().get("items") or {})
    preset_data = preset_data or {}
    ref = sr.load_reference(range_result.get("preset"), preset_data)
    lwr_range = sr.range_get(ref, "leaf_lw_ratio")
    diagnoses = []

    for c in range_result.get("checks", []):
        if c["verdict"] not in ("FAIL", "warn"):
            continue
        key = c["key"]
        item = items.get(key)
        lo, hi = c.get("expected") or (None, None)
        mid = (lo + hi) / 2.0 if lo is not None and hi is not None else None
        if not item:
            diagnoses.append({"key": key, "label": c["label"], "verdict": c["verdict"],
                              "actual": c["actual"], "expected": c["expected"],
                              "target_mid": mid, "params": [],
                              "note": "映射表未登记责任键"})
            continue
        suggestions = []
        for p in item.get("params", []):
            cur = _get(preset_data, p["key"])
            if p.get("solvable") is False:
                sug = None
            elif item.get("scale") == "inverse_ratio":
                sug = solve(item.get("scale"), c["actual"], c["expected"], cur,
                            clamp_range=lwr_range)
            else:
                sug = solve(item.get("scale"), c["actual"], c["expected"], cur)
            suggestions.append({"key": p["key"], "role": p.get("role"),
                                 "dir": p.get("dir"), "current": cur,
                                 "suggested": sug})
        diagnoses.append({"key": key, "label": item["label"], "verdict": c["verdict"],
                          "actual": c["actual"], "expected": c["expected"],
                          "target_mid": mid, "scale": item.get("scale"),
                          "params": suggestions})

    return {"preset": range_result.get("preset"),
            "source": range_result.get("source"),
            "blocking": range_result.get("blocking_failures", []),
            "diagnoses": diagnoses}


def apply_suggestions(diagnosis, preset_data):
    """把可反解的建议值写进 preset dict（内存态）；返回改动清单。"""
    changes = []
    for d in diagnosis["diagnoses"]:
        if d.get("scale") not in ("proportional", "inverse_ratio"):
            continue
        for p in d["params"]:
            if p["suggested"] is None or p["current"] is None:
                continue
            if abs(float(p["suggested"]) - float(p["current"])) < 1e-9:
                continue
            _set(preset_data, p["key"], p["suggested"])
            changes.append({"key": p["key"], "from": p["current"], "to": p["suggested"]})
    return changes


def render(diag):
    o = ["diagnose · %s（真值来源 %s）" % (diag["preset"], diag["source"])]
    if not diag["diagnoses"]:
        o.append("  无 FAIL/warn 项，无需归因。")
        return "\n".join(o)
    for d in diag["diagnoses"]:
        o.append("  %s %s 实测 %s 区间 %s 目标中值 %s" % (
            d["verdict"], d["label"], d["actual"], d["expected"],
            round(d["target_mid"], 1) if d["target_mid"] is not None else "—"))
        for p in d["params"]:
            sug = p["suggested"] if p["suggested"] is not None else "（只给方向）"
            o.append("      · %s [%s] 当前 %s ⇒ 建议 %s｜%s" % (
                p["key"], p["role"], p["current"], sug, p["dir"]))
    if diag["blocking"]:
        o.append("阻断项：" + "、".join(diag["blocking"]))
    return "\n".join(o)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="偏差归因 + 闭式反解建议（默认只读）")
    ap.add_argument("preset")
    ap.add_argument("--measured", default=None, help="实测值 JSON（键同区间键）")
    ap.add_argument("--write", action="store_true", help="回写建议值到 preset（默认只读）")
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)

    measured = {}
    if a.measured:
        measured = json.load(open(a.measured, encoding="utf-8"))

    ppath = os.path.join(PRESET_DIR, a.preset + ".json")
    preset_data = json.load(open(ppath, encoding="utf-8")) if os.path.exists(ppath) else {}
    rng = rc.check(a.preset, preset_data=preset_data, measured=measured)
    diag = diagnose(rng, preset_data)

    changes = []
    if a.write and preset_data:
        changes = apply_suggestions(diag, preset_data)
        if changes:
            with open(ppath, "w", encoding="utf-8") as fh:
                json.dump(preset_data, fh, ensure_ascii=False, indent=2)

    blob = json.dumps({"diagnosis": diag, "changes": changes}, ensure_ascii=False, indent=2)
    print(render(diag))
    if changes:
        print("\n已回写 %d 处：%s" % (len(changes),
              ", ".join("%s %s→%s" % (c["key"], c["from"], c["to"]) for c in changes)))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            fh.write(blob + "\n")
    return 0 if not rng["blocking_failures"] else 2


if __name__ == "__main__":
    sys.exit(main())
