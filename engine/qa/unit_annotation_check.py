# -*- coding: utf-8 -*-
"""P0-4 门禁：每个数值参数必须标注 **unit / normalization**（docs/117 P0-4）。

教训：器官之间尺度对不上，根因是"有的乘自己器官的 ref、有的给绝对 mm、
有的当半径有的当直径"，而 schema 里没有任何标注能暴露这件事。
本门禁要求：所有 number/integer 属性必须有 unit（mm/deg/…）或
normalization（absolute/dimensionless）。
"""
from __future__ import annotations
import glob, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main() -> int:
    bad, total = [], 0
    for f in sorted(glob.glob(os.path.join(ROOT, "schemas", "*.schema.json"))):
        if os.path.basename(f).startswith("_"):
            continue
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        def walk(node, path):
            nonlocal total
            if not isinstance(node, dict):
                return
            props = node.get("properties")
            if isinstance(props, dict):
                for k, v in props.items():
                    if not isinstance(v, dict):
                        continue
                    t = v.get("type")
                    tl = t if isinstance(t, list) else [t]
                    if {x for x in tl} & {"number", "integer"}:
                        total += 1
                        if "unit" not in v and "normalization" not in v:
                            bad.append("%s.%s" % (os.path.basename(f), ".".join(path + [k])))
                    walk(v, path + [k])
            for k2, v2 in node.items():
                if k2 != "properties" and isinstance(v2, dict):
                    walk(v2, path + [k2])
        walk(d, [])
    print("=" * 70)
    print("P0-4 单位/归一化标注检查")
    print("=" * 70)
    print("数值参数 %d 个，未标注 %d 个" % (total, len(bad)))
    if bad:
        for b in bad[:10]:
            print("  [x]", b)
        print("\n结果: 失败 - 请补 unit / normalization")
        return 1
    print("\n结果: 通过 - 全部数值参数已标注单位/归一化")
    return 0


if __name__ == "__main__":
    sys.exit(main())
