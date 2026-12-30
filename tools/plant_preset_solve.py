#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase A 求解 CLI（docs/179）：高层输入 → 完整 preset JSON。

用法:
  python3 tools/plant_preset_solve.py                         # 全默认（中间档）
  python3 tools/plant_preset_solve.py --age-class ancient
  python3 tools/plant_preset_solve.py --age 120
  python3 tools/plant_preset_solve.py --set crown_height_ratio=0.85
  python3 tools/plant_preset_solve.py --out presets/my_ginkgo.json

退出码: 0 成功；2 输入/求解失败。
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _parse_set(tokens):
    overrides = {}
    for tok in tokens:
        if "=" not in tok:
            raise ValueError("--set 必须是 key=value，收到 %r" % tok)
        key, raw = tok.split("=", 1)
        try:
            val = json.loads(raw)
        except Exception:
            val = raw
        overrides[key.strip()] = val
    return overrides


def main(argv=None):
    ap = argparse.ArgumentParser(description="Phase A 确定性 preset 求解（docs/179）")
    ap.add_argument("--species", default="ginkgo_biloba")
    ap.add_argument("--age", dest="age_years", default=None, type=float)
    ap.add_argument("--age-class", dest="age_class", default=None,
                    choices=["sapling", "mature", "ancient"])
    ap.add_argument("--seed", default=None, type=int)
    ap.add_argument("--set", dest="sets", default=[], action="append",
                    help="目标覆盖 key=value，可多次")
    ap.add_argument("--name", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)

    inputs = {"species": a.species}
    if a.age_years is not None:
        inputs["age_years"] = a.age_years
    if a.age_class is not None:
        inputs["age_class"] = a.age_class
    if a.seed is not None:
        inputs["seed"] = a.seed
    try:
        inputs["overrides"] = _parse_set(a.sets)
        from engine.phase_a import decompose
        preset, trace = decompose(inputs)
    except Exception as exc:  # noqa: BLE001
        print("✗ 求解失败: %s: %s" % (type(exc).__name__, exc))
        return 2

    name = a.name or ("%s_%g" % (a.species, trace["intent"]["age_years"]))
    out = a.out or os.path.join(ROOT, "exports", "_marks", "phase_a", name + ".json")
    if not os.path.isabs(out):
        out = os.path.join(ROOT, out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with io.open(out, "w", encoding="utf-8") as fh:
        json.dump(preset, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    m = trace["macro"]
    print("✓ preset 已生成: %s" % os.path.relpath(out, ROOT))
    print("  键数 stem/leaf: %d/%d" % (trace["key_counts"]["stem"],
                                       trace["key_counts"]["leaf"]))
    print("  年龄 %g（%s）⇒ H=%.1f mm, D_base=%.2f mm, D_tip=%.2f mm, m=%.4f"
          % (trace["intent"]["age_years"], trace["intent"]["age_class"],
             m["H"], m["D_base"], m["D_tip"], m["m"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
