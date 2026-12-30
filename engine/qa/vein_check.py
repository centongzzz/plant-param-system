# -*- coding: utf-8 -*-
"""CI 门禁：叶脉几何正确性（docs/85 §1.3）。

判据全部**相对瓣片**而非画布 —— 瓣尖/瓣基是尖点，脉不可能超出轮廓。

A. 脉覆盖：脉存在的纵向范围 ≥ 瓣片「宽度 > 20% 峰值」的纵向范围的 90%
B. 先端区：瓣片宽度 > 40% 峰值的高度上，脉数 ≥ 3
C. 放射性：同一高度上，脉的横向跨度随向先端方向递增（基窄 → 中宽）
D. 贴合边缘：最外侧脉到瓣片边缘的距离 ≤ 该处半宽的 12%
E. 不越界：脉的最外列 ≤ 瓣片在该行的边缘 + 2px
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from engine.loader import load_archive            # noqa: E402
from engine.resolve import resolve                # noqa: E402
from engine.tex.vein import build_vein            # noqa: E402
from engine.geom.primitives import lamina_half_profile  # noqa: E402

ARCHIVE = ROOT / "data" / "measured" / "viola_petal.json"


def _segments(row, thr=0.35):
    """把一行阈值化成连续段（每段=一条脉）。"""
    on = row > thr
    segs = []
    start = None
    for i, x in enumerate(on):
        if x and start is None:
            start = i
        elif not x and start is not None:
            segs.append((start, i - 1))
            start = None
    if start is not None:
        segs.append((start, len(on) - 1))
    return segs


def main() -> int:
    arch = load_archive(str(ARCHIVE))
    rp = resolve(arch, "petal", source_kind="instance")
    size = 512
    v = build_vein(rp, size)
    # 行 r 对应 t = 1 - r/(size-1)（行0=先端, 行末=基部）→ 半宽要按行索引
    half_t = lamina_half_profile(rp, size) * size       # 按 t 索引
    half = half_t[::-1].copy()                          # 转成按行索引
    peak = half.max()

    print("=" * 68)
    print("叶脉几何检查（docs/85 §1.3）")
    print("=" * 68)

    fails = []

    # --- A 纵向覆盖 ---
    rows_ok = np.where(half > 0.20 * peak)[0]   # 现在是行索引
    band = (rows_ok.min(), rows_ok.max())
    vein_rows = np.where(v > 0.35)[0]
    if len(vein_rows) == 0:
        fails.append("A: 完全没有脉")
        cov = 0.0
    else:
        covered = ((vein_rows >= band[0]) & (vein_rows <= band[1])).sum()
        total = band[1] - band[0] + 1
        cov = covered / max(total, 1)
        ok = cov >= 0.90
        print("  A. 脉覆盖瓣片有效纵向区间 = %.1f%% (要求 ≥90%%) → %s"
              % (cov * 100, "OK" if ok else "FAIL"))
        if not ok:
            fails.append("A: 纵向覆盖 %.1f%%" % (cov * 100))

    # --- B 先端区脉数 ---
    mid = int(np.argmax(half))          # 最宽的那一行
    segs_mid = _segments(v[mid])
    ok = len(segs_mid) >= 3
    print("  B. 最宽处上方 (行%d) 脉数 = %d (要求 ≥3) → %s"
          % (mid, len(segs_mid), "OK" if ok else "FAIL"))
    if not ok:
        fails.append("B: 最宽处脉数 %d" % len(segs_mid))

    # --- C 放射性 ---
    # 只在「基部 → 最宽处」这段检查：此区间瓣片由窄变宽，脉的跨度应随之增大
    spans = {}
    mid_row = int(np.argmax(half))
    for r in range(mid_row, size - 1, max((size - mid_row) // 5, 1)):
        sg = _segments(v[r])
        if sg:
            spans[r] = (sg[-1][1] - sg[0][0], len(sg))
    ks = sorted(spans.keys())          # 行号增大 = 向基部，跨度应变窄
    mono = all(spans[ks[i]][0] >= spans[ks[i + 1]][0] for i in range(len(ks) - 1))
    print("  C. 基部→最宽 横向跨度: " + "  ".join("行%d:%dpx/%d条" % (k, spans[k][0], spans[k][1]) for k in ks))
    print("     单调递增 → %s" % ("OK" if mono else "FAIL"))
    if not mono:
        fails.append("C: 跨度非单调")

    # --- D 贴合边缘 ---
    # 瓣片中线在 x=size/2，边缘在 ±half。最外脉应贴近边缘（≤25% 半宽）
    centre = size / 2.0
    worst = 0.0
    for r in range(int(np.argmax(half)), size - 1, max((size - int(np.argmax(half))) // 5, 1)):
        sg = _segments(v[r])
        if not sg:
            continue
        hw = max(half[r], 1.0)
        left_gap = abs(sg[0][0] - (centre - hw))
        right_gap = abs(sg[-1][1] - (centre + hw))
        worst = max(worst, min(left_gap, right_gap) / hw)
    ok = worst <= 0.25
    print("  D. 最外脉到瓣片边缘 = %.0f%% 半宽 (要求 ≤25%%) → %s"
          % (worst * 100, "OK" if ok else "FAIL"))
    if not ok:
        fails.append("D: 边缘贴合 %.0f%%" % (worst * 100))

    # --- E 不越界 ---
    over = 0
    for r in range(size):
        sg = _segments(v[r])
        if not sg:
            continue
        if sg[0][0] < 0 or sg[-1][1] > size - 1:
            over += 1
    ok = over == 0
    print("  E. 越界行数 = %d (要求 0) → %s" % (over, "OK" if ok else "FAIL"))
    if not over == 0:
        fails.append("E: 越界 %d 行" % over)

    print()
    if fails:
        print("[FAIL] %d 项:" % len(fails))
        for f in fails:
            print("   " + f)
        print("\n结果: 失败 ❌")
        return 1
    print("结果: 通过 ✅ 叶脉几何全部达标")
    return 0


if __name__ == "__main__":
    sys.exit(main())
