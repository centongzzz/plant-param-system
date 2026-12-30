#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""冠形 / 枝序结构指纹探针（docs/176 T0）。

用途：把「不同物种长成同一株」从肉眼感受变成可测量指纹，供
`engine/qa/distinctiveness_check.py`（区分度门禁）与人工复盘共用。

指纹维度（全部可由数据层调，不写死）：
    height_mm / crown_mm / crown_ratio      —— 冠形（冠/高）
    n_branches / order_hist / spur_frac     —— 枝系规模与短枝比例
    opposite_pair_frac / azimuth_std_deg    —— 枝序（对生/轮生 可判）
    leaf_arrangement / leaf_lw / internode_leaf_ratio —— 叶层区分度
    crown_calib                             —— 冠形反解结果（target/measured/converged）

用法：
    python3 tools/crown_probe.py --preset prunus_persica --preset acer_pictum_quad_low
    python3 tools/crown_probe.py --preset ginkgo_ancient --json exports/_marks/crown.json
    python3 tools/crown_probe.py --preset X --check      # 冠形反解是否达标（失败 exit 1）

口径：冠幅 = max(ptp(X), ptp(Z))；株高 = ptp(Y)；均为米制，比值无量纲（docs/151 第 7 项）。
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.web_preview_server import _load_preset, _section_qs, _apply_stem  # noqa: E402
from engine.stem.stem import build_branch_system  # noqa: E402


def _circ_std_deg(values):
    if not values:
        return 0.0
    a = np.deg2rad(np.asarray(values, np.float64))
    R = float(np.hypot(np.mean(np.cos(a)), np.mean(np.sin(a))))
    return float(np.degrees(np.sqrt(max(0.0, -2.0 * np.log(max(R, 1e-12)))))) if R > 1e-12 else 180.0


def _opposite_pair_frac(az):
    """order-1 枝里，存在 180°±2° 对偶的占比（对生/交互对生的可判量）。"""
    if len(az) < 2:
        return 0.0
    a = np.asarray(az, np.float64) % 360.0
    n = 0
    for i in range(len(a)):
        d = np.abs((a - a[i] + 180.0) % 360.0 - 180.0)
        if np.sum(d <= 2.0) >= 2:      # 自身 + 对偶
            n += 1
    return float(n) / float(len(a))


def probe(preset: str) -> dict:
    qs = _load_preset({"preset": [preset]})
    sp = _apply_stem(_section_qs(qs, "stem"))
    mb = int(getattr(sp.assembly, "max_branches", 180) or 180)
    mesh, info = build_branch_system(sp, max_total=mb, return_info=True)
    P = np.asarray(mesh.positions, np.float64).reshape(-1, 3)
    H = float(np.ptp(P[:, 1]))
    C = float(max(np.ptp(P[:, 0]), np.ptp(P[:, 2])))
    parts = info.get("parts", [])
    kinds = [p.get("kind") for p in parts]
    br = info.get("branches", [])
    orders = {}
    for b in br:
        orders[str(int(b.get("order", 0)))] = orders.get(str(int(b.get("order", 0))), 0) + 1
    az1 = [float(b.get("azimuth_deg", 0.0)) for b in br if int(b.get("order", 0)) == 1]
    sec = qs.get("__sections__") or {}
    leaf = sec.get("leaf") or {}
    stem = sec.get("stem") or {}
    leaf_ref = float(leaf.get("ref_length_mm", 0.0) or 0.0)
    stem_ref = float(stem.get("ref_length_mm", 0.0) or 0.0)
    internode_mm = float(stem.get("internode_length", 0.0) or 0.0) * stem_ref
    return {
        "preset": preset,
        "species_hint": sec.get("species_hint", ""),
        "family": sec.get("family", ""),
        "height_mm": round(H, 1),   # 引擎位置单位=mm（ref_length_mm）
        "crown_mm": round(C, 1),
        "crown_ratio": round((C / H) if H > 1e-9 else 0.0, 3),
        "n_branches": len(br),
        "order_hist": orders,
        # 短枝比例：以「枝级记录」为分母（短枝也记在 branch_meshes 里，parts 只有主干 + 侧枝）
        "spur_frac": round(sum(1 for b in (info.get("branch_meshes") or [])
                               if str(b.get("kind")) == "spur")
                           / max(1, len(br) + sum(1 for b in (info.get("branch_meshes") or [])
                                                  if str(b.get("kind")) == "spur")), 3),
        "opposite_pair_frac": round(_opposite_pair_frac(az1), 3),
        "azimuth_std_deg": round(_circ_std_deg(az1), 1),
        "branching_pattern": str(getattr(sp, "branching_pattern", "")),
        "bud_arrangement": str(getattr(sp, "bud_arrangement", "")),
        "crown_form": str(getattr(sp, "crown_form", "")),
        "branch_length_ratio": float(getattr(sp.assembly, "branch_length_ratio", 0.0) or 0.0),
        "leaf_arrangement": str(leaf.get("leaf_arrangement", "")),
        "leaf_lw": float(leaf.get("length_width_ratio", 0.0) or 0.0),
        "internode_leaf_ratio": round(internode_mm / leaf_ref, 3) if leaf_ref > 1e-9 else 0.0,
        "crown_calib": info.get("crown_calib"),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="冠形/枝序结构指纹探针")
    ap.add_argument("--preset", action="append", required=True)
    ap.add_argument("--json", default="")
    ap.add_argument("--check", action="store_true", help="冠形反解达标检查（失败 exit 1）")
    a = ap.parse_args(argv)
    rows = []
    rc = 0
    for name in a.preset:
        r = probe(name)
        rows.append(r)
        print("%-26s H=%7.0f mm  冠=%7.0f mm  冠/高=%.2f  枝=%d  短枝=%.0f%%  对生偶=%.0f%%  模式=%s/%s/%s"
              % (name, r["height_mm"], r["crown_mm"], r["crown_ratio"], r["n_branches"],
                 r["spur_frac"] * 100, r["opposite_pair_frac"] * 100,
                 r["branching_pattern"], r["bud_arrangement"], r["crown_form"]))
        cc = r.get("crown_calib")
        if a.check and cc:
            tol = abs(cc["measured"] - cc["target"]) / max(cc["target"], 1e-9)
            print("    冠形反解：目标 %.2f / 实测 %.2f（偏差 %.1f%%，%s）"
                  % (cc["target"], cc["measured"], tol * 100,
                     "收敛" if cc.get("converged") else "未收敛"))
            if not cc.get("converged"):
                rc = 1
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        io.open(a.json, "w", encoding="utf-8").write(
            json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
        print("已写 %s" % a.json)
    return rc


if __name__ == "__main__":
    sys.exit(main())
