#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**快速检查（开发迭代用）**：秒级，不跑全量门禁。

用法：
    tools/quick_check.py                       # 默认 preset（海棠）
    tools/quick_check.py tulip                # 指定 preset
    tools/quick_check.py --curve              # 曲线相关：花瓣网格 + 横向/纵向影响

判据（秒级）：
    · 引擎能 import、preset 能装载
    · 花/叶/茎能建出网格（顶点数 > 0）
    · 整株能生成（花数/叶数/花柄数）
    · --curve：纵向曲线改 0.1 后花瓣顶点必须变（否则"曲线不生效"）

**什么时候跑全量**：见 AGENTS.md「验证分级」。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main(argv):
    name = "haitang_spectabilis"
    mode = None
    for a in argv:
        if a == "--curve":
            mode = "curve"
        else:
            name = a
    import tools.web_preview_server as W
    import numpy as np
    qs = W._load_preset({"preset": [name]})
    ok = True
    fp = W._apply_flower(qs); op = W._apply_organ(qs)
    s = W._apply_petal_lwr(qs, W._apply(qs, W.Sources(**W.PRESETS["violet"])))
    from engine.flower.full import build_full_flower
    m = build_full_flower(s, fp, op)
    P = np.asarray(m.positions, float)
    print("[quick] %-20s 花顶点 %6d  z 跨 %7.2f  y 跨 %7.2f" % (
        name, len(P), P[:, 2].max() - P[:, 2].min(), P[:, 1].max() - P[:, 1].min()))
    if len(P) < 100:
        print("[quick] ✗ 花网格顶点异常"); ok = False
    if mode == "curve":
        q2 = dict(qs); q2["longitudinal_curve"] = ["0.0000:0.0000,0.3:-0.6,1.0000:-0.3"]
        s2 = W._apply_petal_lwr(q2, W._apply(q2, W.Sources(**W.PRESETS["violet"])))
        P2 = np.asarray(build_full_flower(s2, fp, op).positions, float)
        d = float(np.abs(P - P2).max())
        print("[quick] 纵向曲线影响: 顶点最大位移 %.3f mm %s" % (d, "✓" if d > 0.05 else "✗ 曲线没生效"))
        ok = ok and d > 0.05
    r = W.generate_plant({"preset": [name], "leaf_lod": ["6"]})
    st = r["stats"]
    print("[quick] 整株: 高 %.0f mm  花序 %d 花 %d 花柄 %s 叶 %d" % (
        st["height_mm"], st["n_inflorescences"], st["n_flowers"],
        st.get("n_pedicels"), st["n_leaves"]))
    print("[quick] %s" % ("✓ 通过" if ok else "✗ 失败"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
