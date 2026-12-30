"""shape_fingerprint · 结构指纹回检（M5 · T-20）

替代会卡死的 `shape_selfcheck.py`：轻量闭式统计，不跑重几何自检、不做布尔凸包。
从一次装配产物（positions + placements + stats）提取标量结构指纹，与同科/同物种
基线带比对；超带告警进 issues。

指纹量（全部可由产物闭式算得，单位 mm / 无量纲比）：
  height_mm              株高 = positions Y 跨距
  crown_diameter_mm      水平冠幅 = max(X 跨距, Z 跨距)
  crown_height_ratio      冠高比 = 冠幅 / 株高
  branch_tilt_mean       侧枝/叶站倾角均值（°）
  branch_tilt_var        倾角方差（°²）
  leaf_height_mean        叶站高度均值（mm）
  leaf_height_spread     叶站高度标准差（mm）
  flower_height_mean     花站高度均值（mm）
  fill_ratio             冠层充实度：顶点落在中段 1/2 高度带内的占比（0–1）

基线带：`schemas/_shape_fingerprint_bands.json#bands[<slug>]`；空带 ⇒ no_band，不判。
同物种不同 seed 指纹差应 <5%；不同物种指纹须可区分（由基线带覆盖度保证）。
"""
from __future__ import annotations

import json
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from engine.qa import species_ranges as sr

BAND_PATH = os.path.join(_ROOT, "schemas", "_shape_fingerprint_bands.json")

# 指纹量是否为比例/角度（角度量不做跨量纲 dev 归一，只判带内）
_ANGLE_KEYS = {"branch_tilt_mean", "branch_tilt_var"}


def _as_arr(x):
    import numpy as np
    return np.asarray(x, float)


def extract(positions, placements=None, stats=None):
    """从产物提取指纹标量。positions: (N,3) mm；placements: 站 dict 列表。"""
    import numpy as np
    placements = placements or []
    stats = stats or {}
    P = _as_arr(positions)
    fp = {}

    if P.size:
        y = P[:, 1]
        height = float(y.max() - y.min())
        xspan = float(P[:, 0].max() - P[:, 0].min())
        zspan = float(P[:, 2].max() - P[:, 2].min())
        crown = max(xspan, zspan)
        fp["height_mm"] = round(height, 2)
        fp["crown_diameter_mm"] = round(crown, 2)
        fp["crown_height_ratio"] = round(crown / height, 3) if height > 1e-9 else None
        # 冠层充实度：顶点落在中段 1/2 高度带内的占比
        lo, hi = y.min() + height * 0.25, y.min() + height * 0.75
        fp["fill_ratio"] = round(float(np.mean((y >= lo) & (y <= hi))), 3)
    else:
        fp.update(height_mm=None, crown_diameter_mm=None,
                  crown_height_ratio=None, fill_ratio=None)

    tilts, leaf_y, flower_y = [], [], []
    for st in placements:
        pos = st.get("position")
        tilt = st.get("tilt_deg")
        kind = str(st.get("kind") or st.get("organ_code") or "")
        if tilt is not None:
            try:
                tilts.append(float(tilt))
            except Exception:
                pass
        if pos is not None:
            yy = float(pos.get("y") if isinstance(pos, dict) else pos[1])
            if "flower" in kind:
                flower_y.append(yy)
            else:
                leaf_y.append(yy)

    if tilts:
        arr = np.asarray(tilts, float)
        fp["branch_tilt_mean"] = round(float(arr.mean()), 2)
        fp["branch_tilt_var"] = round(float(arr.var()), 2)
    else:
        fp["branch_tilt_mean"] = fp["branch_tilt_var"] = None

    fp["leaf_height_mean"] = round(float(np.mean(leaf_y)), 2) if leaf_y else None
    fp["leaf_height_spread"] = round(float(np.std(leaf_y)), 2) if len(leaf_y) > 1 else 0.0
    fp["flower_height_mean"] = round(float(np.mean(flower_y)), 2) if flower_y else None

    # 计数从 stats 透传（不在这里重建）
    fp["n_leaves"] = stats.get("n_leaves") or stats.get("leaves")
    fp["n_flowers"] = stats.get("n_flowers") or stats.get("flowers")
    return fp


def _load_bands():
    try:
        return json.load(open(BAND_PATH, encoding="utf-8"))
    except Exception:
        return {"bands": {}, "tolerance": 0.15}


def compare(fp, slug=None, bands=None, warn_frac=0.15):
    """指纹对基线带逐项判定。返回 {slug, checks, summary, out_of_band}。"""
    bands = bands if bands is not None else _load_bands().get("bands", {})
    tol = _load_bands().get("tolerance", warn_frac)
    band = bands.get(slug) if slug else None
    checks, summary, out = [], {"pass": 0, "warn": 0, "fail": 0, "no_band": 0}, []

    for key, actual in fp.items():
        if actual is None:
            checks.append({"key": key, "verdict": "no_measure", "actual": None,
                           "expected": None, "dev_pct": None})
            continue
        if not band or key not in band:
            checks.append({"key": key, "verdict": "no_band", "actual": actual,
                           "expected": None, "dev_pct": None})
            summary["no_band"] += 1
            continue
        lo, hi = band[key]
        j = sr.judge(actual, lo, hi, warn_frac=tol)
        checks.append({"key": key, "verdict": j["verdict"], "actual": j["actual"],
                       "expected": j["expected"], "dev_pct": j["dev_pct"]})
        summary[j["verdict"] if j["verdict"] != "FAIL" else "fail"] += 1
        if j["verdict"] == "FAIL":
            out.append(key)

    return {"slug": slug, "checks": checks, "summary": summary,
            "out_of_band": out, "deliverable": not out}


def render(result):
    o = ["shape_fingerprint · %s" % (result["slug"] or "—")]
    sym = {"pass": "✓", "warn": "!", "FAIL": "✗", "fail": "✗",
           "no_band": "·", "no_measure": "?"}
    for c in result["checks"]:
        o.append("  %s %-22s 实测 %s  区间 %s ⇒ %s" % (
            sym.get(c["verdict"], "·"), c["key"], c["actual"],
            c["expected"], c["verdict"]))
    s = result["summary"]
    o.append("汇总：pass %d · warn %d · FAIL %d · no_band %d"
             % (s["pass"], s["warn"], s["fail"], s["no_band"]))
    return "\n".join(o)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="结构指纹回检（轻量闭式，不跑重自检）")
    ap.add_argument("preset")
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    # CLI 占位：实测产物由 chain/verify 阶段喂入；这里仅校验模块可导入。
    print("shape_fingerprint 模块就绪；指纹提取由装配产物调用 extract()。")
