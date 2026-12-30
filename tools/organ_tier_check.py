#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**O1–O6 · 花器官交付档体检**（docs/217 §9.2 / §9.5）。

判据只查"资产齐备 + 参数区间 + 实例一致"，不假装能判视觉：

    O1 档位合法        organ_render ∈ enums/organ_render.json
    O2 卡资产齐备      pom_card 必须有 organ_card_tex，文件存在、>20 KB、RGBA
    O3 卡透明度        卡必须有非零 alpha 覆盖率（否则是一张纯色方块）
    O4 高度图          pom_card 若有 organ_card_height_tex，必须可读且峰值 > 128
    O5 参数区间        organ_card_planes ∈ [1,6]，organ_card_width_ratio ∈ [0.2,1.2]
    O6 实例一致        有导出产物时：GLB 含 EXT_mesh_gpu_instancing，侧车 count 与
                       manifest.instancing 一致，残差 ≤ 0.01 mm

退出码：0 通过 / 1 不通过 / 2 用法或输入缺失。

用法：
    python3 tools/organ_tier_check.py <preset> [--out exports/<preset>_<tier>]
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIN_CARD_BYTES = 20_000


def _read_json(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def _glb_json(path):
    with open(path, "rb") as fh:
        head = fh.read(20)
        if len(head) < 20:
            return None
        magic, _ver, _ln = struct.unpack("<III", head[:12])
        clen, ctype = struct.unpack("<II", head[12:20])
        if magic != 0x46546C67 or ctype != 0x4E4F534A:
            return None
        return json.loads(fh.read(clen).decode("utf-8", "ignore"))


def _png_alpha(path):
    """返回 (w,h,alpha_coverage)；只读最小信息，失败返回 None。"""
    try:
        from PIL import Image
    except Exception:
        return None
    try:
        im = Image.open(path)
        w, h = im.size
        if im.mode not in ("RGBA", "LA", "P"):
            return None
        im = im.convert("RGBA")
        a = im.getchannel("A")
        hist = a.histogram()
        covered = sum(hist[16:])
        total = float(w * h) or 1.0
        return w, h, covered / total
    except Exception:
        return None


def _png_peak(path):
    try:
        from PIL import Image
    except Exception:
        return None
    try:
        import numpy as _np
        im = Image.open(path).convert("L")
        return int(_np.asarray(im).max())
    except Exception:
        return None


def check(preset, out_dir=None):
    checks, failures = {}, []

    def fail(cid, msg):
        failures.append({"check": cid, "reasons": [msg]})

    # O1 档位
    pre_path = os.path.join(ROOT, "presets", preset + ".json")
    if not os.path.isfile(pre_path):
        return {"preset": preset, "pass": False,
                "failures": [{"check": "O0", "reasons": ["preset 不存在: " + pre_path]}]}
    pre = _read_json(pre_path)
    # O1 判据 = **本次导出的档**（manifest 的 tier），不是 preset 声明值：
    # 同一 preset 可按用途出三档，preset 的 organ_render 只是缺省。
    tier = str(((pre.get("flower") or {}).get("organ_render") or "mesh")).lower()
    if out_dir:
        _man = os.path.join(out_dir, preset + ".quad.json")
        if os.path.isfile(_man):
            _mj = _read_json(_man)
            tier = str(_mj.get("tier") or _mj.get("organ_render_effective") or tier).lower()
    enum_p = os.path.join(ROOT, "schemas", "enums", "organ_render.json")
    ok_vals = {v["value"] for v in _read_json(enum_p).get("values", [])}
    checks["O1_tier"] = {"value": tier, "pass": tier in ok_vals}
    if tier not in ok_vals:
        fail("O1", "organ_render=%r 不在 %s" % (tier, sorted(ok_vals)))

    fl = pre.get("flower") or {}
    planes = int(fl.get("organ_card_planes") or 3)
    ratio = fl.get("organ_card_width_ratio")
    checks["O5_params"] = {"planes": planes, "width_ratio": ratio,
                           "pass": (1 <= planes <= 6) and
                                   (ratio is None or 0.2 <= float(ratio) <= 1.2)}
    if not checks["O5_params"]["pass"]:
        fail("O5", "organ_card_planes/width_ratio 越界：%s / %s" % (planes, ratio))

    if tier != "mesh":
        tex = str(fl.get("organ_card_tex") or "").strip()
        ab = os.path.join(ROOT, tex) if tex and not os.path.isabs(tex) else tex
        ok = bool(ab) and os.path.isfile(ab) and os.path.getsize(ab) >= MIN_CARD_BYTES
        cov = _png_alpha(ab) if ok else None
        checks["O2_card"] = {"path": tex, "exists": bool(ok),
                             "bytes": (os.path.getsize(ab) if ok else 0),
                             "pass": ok}
        if not ok:
            fail("O2", "档 %s 需要 organ_card_tex（存在且 ≥%d KB）：%r"
                 % (tier, MIN_CARD_BYTES // 1000, tex))
        checks["O3_alpha"] = {"coverage": (round(cov[2], 3) if cov else None),
                              "pass": bool(cov and cov[2] > 0.02)}
        if cov is None:
            fail("O3", "卡读不出 alpha（需要 RGBA 且 PIL 可用）")
        elif cov[2] <= 0.02:
            fail("O3", "alpha 覆盖 %.3f ≤ 0.02：这张卡几乎是纯色方块" % cov[2])

        htex = str(fl.get("organ_card_height_tex") or "").strip()
        if htex:
            hb = os.path.join(ROOT, htex) if not os.path.isabs(htex) else htex
            peak = _png_peak(hb) if os.path.isfile(hb) else None
            checks["O4_height"] = {"path": htex, "peak": peak,
                                   "pass": peak is not None and peak > 128}
            if not checks["O4_height"]["pass"]:
                fail("O4", "高度图缺失/过暗（peak=%r）：%r" % (peak, htex))

    # O6 实例一致（有导出目录才判）
    cand = out_dir
    if cand is None:
        cand = os.path.join("exports", "%s_%s" % (preset, tier))
    d = cand if os.path.isabs(cand) else os.path.join(ROOT, cand)
    glb = os.path.join(d, preset + ".glb")
    man = os.path.join(d, preset + ".quad.json")
    side = os.path.join(d, preset + "_instances.json")
    if os.path.isdir(d) and os.path.isfile(glb):
        js = _glb_json(glb)
        inst = "EXT_mesh_gpu_instancing" in ((js or {}).get("extensionsUsed") or [])
        checks["O6_instancing"] = {"path": os.path.relpath(glb, ROOT),
                                   "bytes": os.path.getsize(glb), "pass": inst}
        if not inst:
            fail("O6", "GLB 不含 EXT_mesh_gpu_instancing（每朵/每片各存一份几何）")
        if os.path.isfile(side):
            sd = _read_json(side)
            nodes = sd.get("nodes") or {}
            counts = {k: int((v or {}).get("count") or 0) for k, v in nodes.items()}
            checks["O6_sidecar"] = {"path": os.path.relpath(side, ROOT), "counts": counts,
                                    "pass": any(counts.values())}
            if not any(counts.values()):
                fail("O6", "侧车 JSON 没有任何实例记录")
            if os.path.isfile(man):
                m = _read_json(man)
                ins = m.get("instancing") or {}
                bad = []
                for k, v in counts.items():
                    if int(ins.get(k) or 0) != v:
                        bad.append("%s: manifest %s vs 侧车 %s" % (k, ins.get(k), v))
                res = float(ins.get("residual_mm") or 0.0)
                checks["O6_manifest"] = {"pass": not bad and res <= 0.01,
                                         "residual_mm": res, "mismatch": bad}
                if bad:
                    fail("O6", "实例数不一致：" + "; ".join(bad))
                if res > 0.01:
                    fail("O6", "Kabsch 残差 %.4f mm > 0.01" % res)

    return {"preset": preset, "tier": tier, "checks": checks,
            "pass": not failures, "failures": failures}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("preset")
    ap.add_argument("--out", default=None, help="导出目录（缺省 exports/<preset>_<tier>）")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rep = check(a.preset, a.out)
    if a.json:
        print(json.dumps(rep, ensure_ascii=False))
    else:
        for cid, v in (rep.get("checks") or {}).items():
            print("%-14s %s  %s" % (cid, "✓" if v.get("pass") else "✗",
                                   json.dumps({k: x for k, x in v.items() if k != "pass"},
                                              ensure_ascii=False)))
        for f in rep.get("failures") or []:
            print("✗ %s: %s" % (f["check"], "; ".join(f["reasons"])))
        print(("通过" if rep.get("pass") else "不通过") + "（tier=%s）" % rep.get("tier"))
    return 0 if rep.get("pass") else 1


if __name__ == "__main__":
    sys.exit(main())
