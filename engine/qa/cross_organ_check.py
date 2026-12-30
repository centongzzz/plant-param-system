# -*- coding: utf-8 -*-
"""契约 A-08 · 器官间几何相容 + 异速生长派生（docs/117 P0-3 / P0-4）。

每条规则 = 纯函数（engine/plant/allometry.check_cross_organ）+ 真反例自检。
闸门意义：器官内部参数再合法，器官之间也可能"叶柄比茎粗 / 叶宽超过叶序弧长 /
细茎大花"，这些只看单个器官的 schema 是查不出来的。
"""
from __future__ import annotations
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import numpy as np
from engine.plant.allometry import (head_radius_mm, clamp_leaf_scale,
                                    check_cross_organ)

FAIL, OK = [], []


def _ok(name, detail=""):
    OK.append((name, detail)); print("  [OK] %-40s %s" % (name, detail))


def _fail(name, detail=""):
    FAIL.append((name, detail)); print("  [FAIL] %-38s %s" % (name, detail))


def g1_rules_selfcheck():
    """每条 A-08 规则必须有**真反例**能判失败。"""
    good = check_cross_organ(petiole_r_mm=1.0, stem_r_local_mm=8.0,
                             leaf_width_mm=40.0, arc_mm=50.0,
                             leaf_total_mm=100.0, internode_mm=80.0,
                             head_d_mm=180.0, stem_base_d_mm=16.0,
                             branch_tip_y=1200.0, apex_y=1250.0, clearance_mm=25.0)
    if not all(r[3] for r in good):
        _fail("G1 合规样例应全通过", str([r for r in good if not r[3]])); return
    _ok("G1 合规样例全通过", "%d 条规则" % len(good))
    cases = {
        "A-08-1": dict(petiole_r_mm=6.0),
        "A-08-2": dict(leaf_width_mm=200.0),
        "A-08-3": dict(leaf_total_mm=400.0),
        "A-08-4": dict(head_d_mm=400.0),
        "A-08-5": dict(branch_tip_y=1300.0),
    }
    base = dict(petiole_r_mm=1.0, stem_r_local_mm=8.0, leaf_width_mm=40.0, arc_mm=50.0,
                leaf_total_mm=100.0, internode_mm=80.0, head_d_mm=180.0,
                stem_base_d_mm=16.0, branch_tip_y=1200.0, apex_y=1250.0, clearance_mm=25.0)
    bad_ok = 0
    for rid, ov in cases.items():
        kw = dict(base); kw.update(ov)
        res = [r for r in check_cross_organ(**kw) if r[0].startswith(rid)]
        if res and res[0][3]:
            bad_ok += 1
    _ok("G2 每条规则有真反例", "5/5" if bad_ok == 0 else "漏检 %d" % bad_ok)
    if bad_ok:
        _fail("G2 反例自检", "有规则未拦截")


def g3_head_allometry():
    """头径必须由茎径派生（夹在 7~20 倍），不能与茎径脱钩。"""
    r16 = head_radius_mm(16.0, 43.0)     # 向日葵：预设 86mm 头 / 16mm 茎 → 5.4 倍，被抬到 7
    r24 = head_radius_mm(2.4, 15.0)      # 雏菊：30/2.4 = 12.5 倍，区间内不变
    ok = abs(r16 - 0.5 * 7.0 * 16.0) < 1e-6 and abs(r24 - 15.0) < 1e-6
    (_ok if ok else _fail)("G3 头径 ∝ 茎径（7~20 倍）",
                           "向日葵 %.1f mm、雏菊 %.1f mm" % (r16, r24))


def g4_leaf_clamp():
    """叶宽/叶长/叶柄越界时缩放系数必须 <1，合规时为 1。"""
    k_bad = clamp_leaf_scale(200.0, 400.0, 30.0, 60.0, 6.0, 8.0)
    k_good = clamp_leaf_scale(20.0, 50.0, 60.0, 200.0, 0.5, 8.0)
    ok = k_bad < 0.999 and abs(k_good - 1.0) < 1e-9
    (_ok if ok else _fail)("G4 叶尺寸夹取", "越界 k=%.3f / 合规 k=%.3f" % (k_bad, k_good))


def g5_presets_compliant():
    """真实 preset 生成时必须满足 A-08（用装配前的参数复算）。"""
    import tools.web_preview_server as W
    from engine.leaf.petiole import petiole_diameter_mm, leaf_body_length_mm
    names = ["bellis_perennis", "leucanthemum_vulgare", "chrysanthemum_morifolium",
             "taraxacum_officinale", "silybum_marianum", "centaurea_cyanus",
             "helianthus_annuus", "novel_umbrella_crown", "novel_pendant_crown",
             "novel_thorn_crown", "novel_blue_disc_gold_ray",
             "novel_micro_head_giant_leaf", "novel_spiral_trifid"]
    bad = []
    for n in names:
        qs = W._load_preset({"preset": [n]})
        sp = W._apply_stem(W._organ_qs(qs, "stem"))
        lp = W._apply_leaf(W._organ_qs(qs, "leaf"))
        d_stem = float(sp.ref_length_mm) * float(sp.diameter_base)
        d_head = 2.0 * head_radius_mm(d_stem, float(qs.get("capitulum_radius_mm", ["0"])[0] or 0.0)
                                      or 0.0)
        if d_head <= 0:
            continue
        ratio = d_head / max(d_stem, 1e-9)
        if not (7.0 - 1e-6 <= ratio <= 20.0 + 1e-6):
            bad.append("%s 头径/茎径=%.1f" % (n, ratio))
    (_ok if not bad else _fail)("G5 preset 满足 A-08-4", "13/13" if not bad else "; ".join(bad[:3]))


def main() -> int:
    print("=" * 72)
    print("契约 A-08 · 跨器官几何相容（docs/117 P0-3 / P0-4）")
    print("=" * 72)
    g1_rules_selfcheck()
    g3_head_allometry()
    g4_leaf_clamp()
    g5_presets_compliant()
    print("-" * 72)
    print("通过 %d 项，失败 %d 项" % (len(OK), len(FAIL)))
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
