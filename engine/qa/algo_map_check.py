# -*- coding: utf-8 -*-
"""CI 门禁：视觉相关枚举的每个值必须有 algorithm 映射。

依据：docs/82 属性映射规范 §3 + docs/80 DP-01

规则：
  1. 器官 schema 实际使用的枚举词表 -> 每个值必须有 algorithm 或显式 null
  2. algorithm.primitive 必须是代码里存在的原语
  3. algorithm.source 必须标注
"""
from __future__ import annotations
import io, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
ENUMS = ROOT / "schemas" / "enums"
ENGINE = ROOT / "engine"

VISUAL_ENUMS = [
    "outline_shape", "apex", "base", "symmetry", "margin_type",
    "venation", "vein_color_mode", "epidermal_cell", "surface_quality",
    "striation_direction", "trichome_type", "sheen_distribution",
    "pigment_class", "gradient_axis", "pattern_type", "pattern_position",
    "spot_shape", "stripe_direction", "cup_shape", "face",
    # docs/114 头状花序形态轴
    "capitulum_shape", "disc_floret_style", "involucre_appendage",
]
LABEL_ONLY_OK = {"face", "symmetry"}


def known_primitives():
    prims = set()
    for p in ENGINE.rglob("*.py"):
        if "__pycache__" in str(p):
            continue
        try:
            src = io.open(p, encoding="utf-8").read()
        except UnicodeDecodeError:
            continue
        for m in re.finditer(r"def\s+([a-z0-9_]+)\(", src):
            prims.add(m.group(1))
    return prims


def main():
    prims = known_primitives()
    total = 0
    missing, bad_prim, no_source = [], [], []
    print("=" * 70)
    print("算法映射检查（docs/82 / DP-01）")
    print("=" * 70)
    for enum_id in VISUAL_ENUMS:
        p = ENUMS / (enum_id + ".json")
        if not p.exists():
            continue
        d = json.load(io.open(p, encoding="utf-8"))
        vals = [v for v in d.get("values", []) if isinstance(v, dict)]
        total += len(vals)
        for v in vals:
            code = v["value"]
            if "algorithm" not in v:
                if enum_id in LABEL_ONLY_OK:
                    continue
                missing.append((enum_id, code))
                continue
            algo = v["algorithm"]
            if algo is None:
                continue
            prim = algo.get("primitive")
            if prim and prim != "none" and prim not in prims:
                bad_prim.append((enum_id, code, prim))
            if not algo.get("source"):
                no_source.append((enum_id, code))
    print("检查词表 %d 个，值总数 %d" % (len(VISUAL_ENUMS), total))
    print()
    ok = True
    if missing:
        ok = False
        print("[FAIL] 缺 algorithm 映射 (%d):" % len(missing))
        by = {}
        for e, c in missing:
            by.setdefault(e, []).append(c)
        for e, cs in by.items():
            print("   %-22s %s" % (e, ", ".join(cs[:8]) + (" ..." if len(cs) > 8 else "")))
        print()
    if bad_prim:
        ok = False
        print("[FAIL] primitive 未实现 (%d):" % len(bad_prim))
        for e, c, pr in bad_prim[:10]:
            print("   %s.%s -> %s" % (e, c, pr))
        print()
    if no_source:
        ok = False
        print("[FAIL] 缺 source (%d):" % len(no_source))
        for e, c in no_source[:10]:
            print("   %s.%s" % (e, c))
        print()
    if ok:
        print("结果: 通过 OK 全部视觉枚举值已映射")
        return 0
    print("结果: 失败 修复方式见 docs/82")
    return 1


if __name__ == "__main__":
    sys.exit(main())
