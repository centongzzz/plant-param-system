#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**资产分级导出**（docs/219）：一次装配按档位出低模产物。

档位定义见 docs/219-asset-tiers.md。默认 t3（远景档）。

用法：
  python3 tools/plant_tiers.py <preset>                 # 默认 t3
  python3 tools/plant_tiers.py <preset> --tier t2
  python3 tools/plant_tiers.py <preset> --tier all      # t1+t2+t3

各档只换「叶/花分辨率 + 减面 + 枝干杠杆」，几何事实（物种参数）逐档保持一致：
  t1  实体 mesh 叶 + 低模 3D 花 + 花心 mesh + decimate 1.0
  t2  quad 叶卡 + 低模 3D 花 + 花心 pom_card + decimate 0.6 + leaf-lod 12
  t3  quad 叶卡 + 低模 3D 花 + decimate 0.4 + leaf-lod 12 + 枝干引擎默认（条带按直径自适应）
      （quad 花卡 + 条带实测不可用：花实例 0、枝条削成线，2026-11-25）
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY_EXE = sys.executable

# 档位 = (叶模式, 花流程, 花器官档, 减面, 叶LOD, 枝干覆盖)
TIERS = {
    "t1": dict(leaf_mode="mesh", flower="lowpoly", organ="mesh", decimate=1.0, leaf_lod=None,
               stem={}),
    "t2": dict(leaf_mode="quad", flower="lowpoly", organ="pom_card", decimate=0.6, leaf_lod=12,
               stem={}),   # 枝干不覆盖：走引擎默认（自适应密度 + 按直径决定条带）
    "t3": dict(leaf_mode="quad", flower="lowpoly", organ="pom_card", decimate=0.4, leaf_lod=12,
               stem={}),   # 枝干不覆盖：引擎按直径/枝序自己决定条带，不许一刀切
}


def _stem_apply(preset, overrides):
    """把枝干五杠杆覆盖写进 stem 段（只改 L5 表现层，不动植物学数值）。"""
    if not overrides:
        return preset
    d = json.loads(json.dumps(preset))
    stem = d.get("stem", {})
    for k, v in overrides.items():
        stem[k] = v
    d["stem"] = stem
    return d


def export_tier(name, tier, out_root):
    cfg = TIERS[tier]
    src = os.path.join(ROOT, "presets", name + ".json")
    if not os.path.isfile(src):
        raise SystemExit("preset 不存在: %s" % src)
    preset = json.load(open(src, encoding="utf-8"))
    out = os.path.join(out_root, tier)
    os.makedirs(out, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(_stem_apply(preset, cfg["stem"]), f, ensure_ascii=False)
        tmp = f.name
    cmd = [PY_EXE, os.path.join(ROOT, "tools", "plant_export_quad.py"), name,
           "--out", out, "--name", "%s_%s" % (name, tier),
           "--leaf-mode", cfg["leaf_mode"],
           "--flower-workflow", cfg["flower"],
           "--organ-render", cfg["organ"],
           "--decimate", str(cfg["decimate"]),
           "--preset-json", tmp]
    if cfg["leaf_lod"]:
        cmd += ["--leaf-lod", str(cfg["leaf_lod"])]
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    os.unlink(tmp)
    if r.returncode != 0:
        print(r.stdout[-2000:]); print(r.stderr[-2000:])
        raise SystemExit("tier %s 导出失败（exit=%s）" % (tier, r.returncode))
    line = [l for l in (r.stdout or "").splitlines() if "GLB" in l]
    print("  %s %s" % (tier, (line[-1].strip() if line else "ok")))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("preset")
    ap.add_argument("--tier", default="t3", choices=("t0", "t1", "t2", "t3", "t4", "all"))
    ap.add_argument("--out", default=None, help="输出根目录（缺省 exports/<preset>/tiers）")
    a = ap.parse_args()
    if a.tier in ("t0", "t4"):
        print("档 %s 不在本工具范围（t0=--single 参考卡；t4=花海实例化，见 docs/219 §4）" % a.tier)
        return 2
    tiers = ["t1", "t2", "t3"] if a.tier == "all" else [a.tier]
    root = a.out or os.path.join(ROOT, "exports", a.preset, "tiers")
    for t in tiers:
        export_tier(a.preset, t, root)
    print("产物：%s" % os.path.relpath(root, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
