"""range_consistency_check · 产物实测值对物种真值区间回检（M2 · T-08）

定位：这是**纯判定层**——不构建网格、不落盘、不改 preset。实测值由测量层
（verify_metrics / chain 验收步 / quick_check stats）算好传入 `measured`，
本模块只负责对调研卡 / 基线表区间逐项出 verdict。

verdict 四级（与 M1 precheck 全链统一）：
  pass          实测 ∈ [lo, hi]
  warn          贴边或偏差 ≤ 15%（进 issues，不阻断交付）
  FAIL          越界 > 15%（阻断 deliverable）
  no_reference  无调研卡且无基线表区间（不判 pass，单独标注）
  no_measure    有区间但本次测量层没取到该实测值（待补探针，不误判）

八项核心区间（§0）：
  plant_height_mm / leaf_length_mm / leaf_width_mm / leaf_lw_ratio /
  internode_mm / leaf_internode_mm / flower_length_mm /
  flowers_per_inflorescence

入口口径固定 leaf_lod=12（回检口径）；结果标注 seed，不与其他入口混比。
"""
from __future__ import annotations

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from engine.qa import species_ranges as sr

# (区间键, 中文标签)
CORE = [
    ("plant_height_mm", "株高"),
    ("leaf_length_mm", "叶长"),
    ("leaf_width_mm", "叶宽"),
    ("leaf_lw_ratio", "叶长宽比"),
    ("internode_mm", "节间长"),
    ("leaf_internode_mm", "叶间距"),
    ("flower_length_mm", "花长"),
    ("flowers_per_inflorescence", "每花序花数"),
]

_SUMMARY_KEYS = ("pass", "warn", "fail", "no_reference", "no_measure")

# T-10 叶密度容差（同域口径，沿用 verify_metrics ±30% 双档：区间内 pass，越界 FAIL）
DENSITY_DEV = 0.30

# 基生簇生叶序：叶在短缩茎基部合成 1 个着生站，叶数 = assembly.count、与花葶/茎长
# 无关（docs/197 §A-08 装配事实）。「叶数 ÷ 主轴弧长」的直立茎密度口径对此类不适用，
# 不判 pass/FAIL，记 not_applicable（并入 no_measure 计数，不阻断交付）。
_BASAL_ARRANGEMENTS = {"basal", "rosulate"}


def _leaf_arrangement(preset_data):
    if not isinstance(preset_data, dict):
        return None
    leaf = preset_data.get("leaf") or {}
    v = leaf.get("leaf_arrangement")
    if isinstance(v, list):
        v = v[0] if v else None
    return str(v).lower() if v else None


def check(name, preset_data=None, measured=None, reference=None, warn_frac=0.15,
          entry=None, leaf_lod=None, seed=None):
    """对八项核心区间逐项回检。

    参数:
      name         preset 名（slug）
      preset_data  preset dict（供 species_ranges 取 hint/family/habit）
      measured     {区间键: 实测值}；缺键标 no_measure
      reference    可选，传入已 load_reference 的结果（复用 M1 缓存）
      warn_frac    warn/FAIL 贴边阈值（默认 0.15）
      entry/leaf_lod/seed  口径标签（T-21）：实测入口 / 叶 LOD / 种子，随结果落 manifest

    返回:
      {preset, source, card_slug, checks, summary, blocking_failures, deliverable}
    """
    ref = reference or sr.load_reference(name, preset_data)
    measured = measured or {}
    checks = []
    summary = {k: 0 for k in _SUMMARY_KEYS}
    blocking = []

    def _append(key, label, verdict, actual, expected, dev_pct):
        checks.append({"key": key, "label": label, "verdict": verdict,
                       "actual": actual, "expected": expected, "dev_pct": dev_pct})
        bucket = "fail" if verdict == "FAIL" else verdict
        if verdict == "not_applicable":
            bucket = "no_measure"
        summary[bucket] = summary.get(bucket, 0) + 1
        if verdict == "FAIL":
            blocking.append(key)

    def _density():
        # 基生簇生叶序：叶密度口径不适用（见 _BASAL_ARRANGEMENTS 注释），不阻断交付。
        if _leaf_arrangement(preset_data) in _BASAL_ARRANGEMENTS:
            _append("leaf_density_per_m", "叶密度", "not_applicable", None, None, None)
            return
        # T-10 叶密度：expected 密度由测量层带入（1000÷叶间距中值 × 每节叶数），±30% 双档
        dens = measured.get("leaf_density_per_m")
        dens_exp = measured.get("leaf_density_expected_per_m")
        if dens is not None and dens_exp:
            lo, hi = dens_exp * (1 - DENSITY_DEV), dens_exp * (1 + DENSITY_DEV)
            verdict = "pass" if lo <= dens <= hi else "FAIL"
            dev = (dens - dens_exp) / dens_exp * 100 if dens_exp else None
            _append("leaf_density_per_m", "叶密度", verdict, round(dens, 2),
                    [round(lo, 1), round(hi, 1)], round(dev, 1) if dev is not None else None)

    if not ref.get("has_reference"):
        for key, label in CORE:
            lo, hi = sr.range_get(ref, key)
            _append(key, label, "no_reference", None, [lo, hi], None)
        _density()
        return _pack(name, ref, checks, summary, blocking,
                     {"entry": entry, "leaf_lod": leaf_lod, "seed": seed})

    for key, label in CORE:
        lo, hi = sr.range_get(ref, key)
        actual = measured.get(key)
        if lo is None and hi is None:
            _append(key, label, "no_reference", None, [None, None], None)
        elif actual is None:
            _append(key, label, "no_measure", None, [lo, hi], None)
        else:
            j = sr.judge(actual, lo, hi, warn_frac)
            _append(key, label, j["verdict"], j["actual"], j["expected"], j["dev_pct"])

    _density()
    return _pack(name, ref, checks, summary, blocking,
                 {"entry": entry, "leaf_lod": leaf_lod, "seed": seed})


def _pack(name, ref, checks, summary, blocking, provenance=None):
    return {
        "preset": name,
        "source": ref.get("source"),
        "card_slug": ref.get("card_slug"),
        "provenance": provenance or {"entry": None, "leaf_lod": None, "seed": None},
        "checks": checks,
        "summary": summary,
        "blocking_failures": blocking,
        "deliverable": not blocking,
    }


def render(result):
    """紧凑文本（供 CLI / 日志）。"""
    o = ["range_consistency · %s（真值来源 %s）" % (result["preset"], result["source"])]
    sym = {"pass": "✓", "warn": "!", "FAIL": "✗",
           "no_reference": "·", "no_measure": "?"}
    for c in result["checks"]:
        exp = c["expected"]
        exp_s = "[%s, %s]" % (exp[0], exp[1]) if exp[0] is not None or exp[1] is not None else "—"
        dev = ("（%+.1f%%）" % c["dev_pct"]) if c["dev_pct"] is not None else ""
        o.append("  %s %-12s 实测 %s  区间 %s%s ⇒ %s" % (
            sym.get(c["verdict"], "·"), c["label"],
            c["actual"] if c["actual"] is not None else "—", exp_s, dev, c["verdict"]))
    s = result["summary"]
    o.append("汇总：pass %d · warn %d · FAIL %d · no_reference %d · no_measure %d"
             % (s["pass"], s["warn"], s["fail"], s["no_reference"], s["no_measure"]))
    o.append("结论：%s" % ("可交付 ✅" if result["deliverable"] else
                          "存在 FAIL 项 ✗：" + "、".join(result["blocking_failures"])))
    return "\n".join(o)


if __name__ == "__main__":
    import argparse
    import json
    import sys

    ap = argparse.ArgumentParser(description="产物实测值区间回检（纯判定层）")
    ap.add_argument("preset")
    ap.add_argument("--measured", default=None, help="实测值 JSON（键同区间键）")
    ap.add_argument("--json", default=None)
    a = ap.parse_args()

    measured = {}
    if a.measured:
        measured = json.load(open(a.measured, encoding="utf-8"))
    res = check(a.preset, measured=measured)
    blob = json.dumps(res, ensure_ascii=False, indent=2)
    print(render(res))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            fh.write(blob + "\n")
    sys.exit(0 if res["deliverable"] else 2)
