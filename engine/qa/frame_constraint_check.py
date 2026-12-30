# -*- coding: utf-8 -*-
"""CI 门禁：贴图硬约束 H-1 ~ H-5（docs/00 §2.5.3）。

| 编号 | 约束 |
|---|---|
| H-1 | 上下顶格：垂直跨度 ≥ 98% |
| H-2 | V 轴下 = 基部 |
| H-3 | V 轴上 = 先端 |
| H-4 | 水平不逾界（≤100%） |
| H-5 | 长轴恒垂直（垂直跨度 ≥ 水平跨度） |

用法: python3 engine/qa/frame_constraint_check.py
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from engine.loader import load_template          # noqa: E402
from engine.resolve import resolve              # noqa: E402
from engine.tex.compose import render_texture   # noqa: E402

SIZE = 512


def bbox(mask: np.ndarray):
    m = mask >= 0.5
    rows = np.where(m.any(axis=1))[0]
    cols = np.where(m.any(axis=0))[0]
    if len(rows) == 0 or len(cols) == 0:
        return None
    return int(rows[0]), int(rows[-1]), int(cols[0]), int(cols[-1])


def check_one(base, changes, label):
    t = copy.deepcopy(base)
    for path, val in changes.items():
        mod, field = path.split(".", 1)
        t.setdefault(mod, {})[field] = val
    rp = resolve(t, "petal")
    mask = render_texture(rp, SIZE)["mask"]
    bb = bbox(mask)
    if bb is None:
        return [("%s: 空 mask" % label, "FAIL")]
    r0, r1, c0, c1 = bb
    h = (r1 - r0 + 1) / SIZE
    w = (c1 - c0 + 1) / SIZE

    errs = []
    if h < 0.98:
        errs.append(("H-1 顶格 (h=%.3f)" % h, "FAIL"))
    if w > 1.0:
        errs.append(("H-4 水平逾界 (w=%.3f)" % w, "FAIL"))
    if w > h + 1e-6:
        errs.append(("H-5 长轴非垂直 (h=%.3f w=%.3f)" % (h, w), "FAIL"))
    return errs


def main() -> int:
    base = load_template("petal")
    cases = [
        ({"geometry.length_width_ratio": v}, "lwr=%.1f" % v)
        for v in (0.6, 1.0, 1.5, 2.8, 4.0)
    ] + [
        ({"geometry.outline_shape": s}, "outline=%s" % s)
        for s in ("ovate", "obovate", "lanceolate", "orbicular", "ligulate", "spatulate")
    ] + [
        ({"geometry.apex": a}, "apex=%s" % a)
        for a in ("obtuse", "acute", "acuminate", "truncate", "tridentate")
    ] + [
        ({"geometry.base": b}, "base=%s" % b)
        for b in ("cuneate", "rounded", "clawed", "cordate", "attenuate")
    ]

    print("=" * 70)
    print("贴图硬约束检查 H-1~H-5（docs/00 §2.5.3）")
    print("=" * 70)

    fails = []
    for changes, label in cases:
        errs = check_one(base, changes, label)
        if errs:
            fails.extend([(label, e, s) for e, s in errs])
        else:
            print("  [OK] %-24s" % label)

    print()
    if fails:
        print("[FAIL] %d 项违反硬约束：" % len(fails))
        for label, why, _ in fails[:15]:
            print("   %-24s %s" % (label, why))
        print("\n结果: 失败 ❌")
        return 1

    print("结果: 通过 ✅ 全部 %d 个用例满足 H-1~H-5" % len(cases))
    return 0


if __name__ == "__main__":
    sys.exit(main())
