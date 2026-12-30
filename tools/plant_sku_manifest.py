# -*- coding: utf-8 -*-
"""**多 SKU 交付索引**（docs/217 §9.6，P2 #9）。

一个物种按 **交付用途** 出两档（mesh / pom_card；sdf 档 2026-11-24 废弃下线），每档都是独立可交付资产
（GLB + 生长点侧车 + manifest）。本工具不重新生成几何，只把已出的档位汇总成
`assets/<preset>/sku.json`，给上架/分发/前端选档一个单一入口。

档位来自 `schemas/_tier_map.json`（用途槽 closeup / whole / sea），**不是 preset 里的形态参数**。

用法：
    python3 tools/plant_sku_manifest.py <preset> [--out assets/<preset>/sku.json]
    python3 tools/plant_sku_manifest.py <preset> --require mesh,pom_card      # 缺档退出 1
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TIERS = ("mesh", "pom_card")
SLOT_OF = {"mesh": "closeup", "pom_card": "whole"}


def _tier_map(preset: str) -> dict:
    f = ROOT / "schemas" / "_tier_map.json"
    d = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    out = dict(d.get("default") or {})
    out.update((d.get("species") or {}).get(preset) or {})
    return out


def _one(preset: str, tier: str) -> dict | None:
    d = ROOT / "exports" / ("%s_%s" % (preset, tier))
    man = d / ("%s.quad.json" % preset)
    if not man.is_file():
        return None
    m = json.loads(man.read_text(encoding="utf-8"))
    glb = d / ("%s.glb" % preset)
    side = d / ("%s_instances.json" % preset)
    stats = m.get("stats") or {}
    inst = m.get("instancing") or {}
    ent = {
        "tier": str(m.get("tier") or tier),
        "slot": SLOT_OF.get(tier, ""),
        "dir": os.path.relpath(d, ROOT),
        "organ_render": m.get("organ_render_effective") or m.get("organ_render") or "",
        "files": {
            "glb": (os.path.relpath(glb, ROOT) if glb.is_file() else ""),
            "manifest": os.path.relpath(man, ROOT),
            "sidecar": (os.path.relpath(side, ROOT) if side.is_file() else ""),
        },
        "glb_mb": (round(glb.stat().st_size / 1048576.0, 2) if glb.is_file() else 0.0),
        "geometry": {
            "tris": int(stats.get("tris") or 0),
            "verts": int(stats.get("verts") or 0),
            "flower_parts": int(stats.get("flower_parts") or 0),
        },
        "instancing": {
            "flower": int(inst.get("flower") or 0),
            "leaf": int(inst.get("leaf") or 0),
            "sidecar_count": int(inst.get("sidecar_count") or inst.get("flower") or 0),
            "residual_mm": float(inst.get("residual_mm") or 0.0),
        },
        "organ_card_sha1": (m.get("organ_card") or {}).get("sha1", ""),
        "verify": "tools/organ_tier_check.py %s --out %s --json" % (preset, os.path.relpath(d, ROOT)),
    }
    return ent


def build(preset: str, require: list[str] | None = None) -> dict:
    tmap = _tier_map(preset)
    skus, missing = [], []
    for t in TIERS:
        e = _one(preset, t)
        if e is None:
            missing.append(t)
            continue
        skus.append(e)
    doc = {
        "preset": preset,
        "doctrine": "档位 = 交付用途（特写/整株/花海），不是形态参数；CLI --tier 与导出 query 可覆盖",
        "default_by_use": tmap,
        "recommended": {tmap.get("closeup", "mesh"): "closeup",
                        tmap.get("whole", "pom_card"): "whole",
                        tmap.get("sea", "pom_card"): "sea"},
        "skus": skus,
        "missing_tiers": missing,
        "entry": "8770 工作台「工艺」tab 导出区 / 8911 验收页",
        "no_zip": True,
    }
    if require:
        lack = [t for t in require if t in missing]
        doc["require"] = {"tiers": require, "missing": lack, "pass": not lack}
    return doc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("preset")
    ap.add_argument("--out", default="")
    ap.add_argument("--require", default="")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    req = [x.strip() for x in a.require.split(",") if x.strip()] if a.require else None
    doc = build(a.preset, req)
    out = Path(a.out) if a.out else (ROOT / "assets" / a.preset / "sku.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if a.json:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    else:
        print("[sku] %s → %s" % (a.preset, os.path.relpath(out, ROOT)))
        for s in doc["skus"]:
            print("  %-9s %-8s %8d tri %6d parts %7.2f MB inst=%d"
                  % (s["tier"], s["slot"], s["geometry"]["tris"],
                     s["geometry"]["flower_parts"], s["glb_mb"], s["instancing"]["flower"]))
        if doc["missing_tiers"]:
            print("  缺档：%s" % ",".join(doc["missing_tiers"]))
    if req and not doc.get("require", {}).get("pass", True):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
