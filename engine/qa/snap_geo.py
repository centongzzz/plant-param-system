# -*- coding: utf-8 -*-
"""几何快照：验证「常数搬家 / 参数改动」是否改变几何。

用法:
    python3 engine/qa/snap_geo.py                  # 打印当前快照
    python3 engine/qa/snap_geo.py <输出.json>      # 同时写文件
    python3 engine/qa/snap_geo.py --check          # 与基线比对（不同则退出码 1）

**基线文件在仓库内** `engine/qa/geo_baseline.json` ——
不放 /tmp（/tmp 会被系统清理，基线丢了就失去回归保护）。

快照内容：positions + faces + colors 的 sha256（**不含法线**，
法线改动不算几何改动）。

⚠ **对 numpy 版本敏感**：numpy 2.4.4 → 2.5.4 就足以让 bud 的哈希变
（顶点数/面数不变，仅浮点位不同）。实测 2026-11-03：Homebrew 把 Python
升到 3.15、numpy 升到 2.5.4 后，bud 哈希 5f01b583 → fea66620。
⇒ 升级 numpy 后基线"不一致"是**正常**的，先确认顶点/面数相同再更新。
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

BASELINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "geo_baseline.json")


def _hash(d):
    if not isinstance(d, dict):
        return ["badtype", 0, 0]
    P = d.get("positions")
    F = d.get("faces")
    C = d.get("colors") or d.get("albedo")
    if P is None:
        return ["no-positions", 0, 0]
    P = np.ascontiguousarray(np.asarray(P, np.float64))
    F = np.ascontiguousarray(np.asarray(F, np.int64)) if F is not None else np.zeros((0, 3), np.int64)
    if C is None:
        C = np.zeros((0,), np.float32)
    elif isinstance(C, dict):
        # 2026-11-25：stem 颜色改为 dict 结构（n/k/runs 分组描述，任务 #6-9）——
        # 按确定性 JSON 序列化进哈希，保持「颜色变了 = 哈希变」的回归保护
        _cb = json.dumps(C, sort_keys=True, default=str).encode("utf-8")
        C = np.frombuffer(_cb, np.uint8)
    else:
        C = np.ascontiguousarray(np.asarray(C, np.float32))
    return [hashlib.sha256(P.tobytes() + F.tobytes() + C.tobytes()).hexdigest()[:16],
            int(len(P)), int(len(F))]


def snapshot():
    from tools.web_preview_server import (generate_flower, generate_bud,
                                          generate_inflorescence, generate_leaf,
                                          generate_stem)
    out = {}
    for name, fn in (("flower", generate_flower), ("bud", generate_bud),
                     ("inflorescence", generate_inflorescence),
                     ("leaf", generate_leaf), ("stem", generate_stem)):
        try:
            out[name] = _hash(fn({}))
        except Exception as e:                      # noqa: BLE001
            out[name] = ["ERR:" + str(e)[:70], 0, 0]
    return out


def main(argv):
    cur = snapshot()
    check = "--check" in argv
    argv = [a for a in argv if not a.startswith("--")]
    if check:
        if not os.path.exists(BASELINE):
            print("[baseline] 基线不存在:", BASELINE)
            print(json.dumps(cur, ensure_ascii=False, indent=1, sort_keys=True))
            return 2
        base = json.load(open(BASELINE, encoding="utf-8"))
        diff = [k for k in sorted(set(base) | set(cur)) if base.get(k) != cur.get(k)]
        if diff:
            print("[baseline] 几何已变更：")
            for k in diff:
                print("   %-14s %s → %s" % (k, base.get(k), cur.get(k)))
            print("   确认是预期改动后，更新基线：")
            print("     python3 engine/qa/snap_geo.py %s" % BASELINE)
            return 1
        print("[baseline] ALL_SAME ✓")
        return 0
    out = argv[0] if argv else None
    text = json.dumps(cur, ensure_ascii=False, indent=1, sort_keys=True)
    if out:
        with open(out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print("[baseline] 已写 %s" % out)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
