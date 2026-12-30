# -*- coding: utf-8 -*-
"""3D 花瓣渲染入口（形态发生 + 顶点着色，无贴图）。

用法:
    python3 -m engine.morph_render --out /tmp/p.png --res 1024 --samples 192
    python3 -m engine.morph_render --preset violet --glb /tmp/p.glb
    python3 -m engine.morph_render --sweep thickness_center_mm 0.2,0.35,0.6
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import numpy as np
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.morph.sources import Sources
from engine.morph.build import build_petal_mesh
from engine.morph.bake import bake_maps

BLENDER = Path("/Volumes/flash/Game Dev/tools/blender/blender.sh")
SCENE = Path(__file__).resolve().parent / "blender_backend" / "scene_vcol.py"

# 测试预设是**数据**不是代码（violet/rose/daisy 三个渲染用例），
# 从 presets/morph_render_cases.json 读取，避免代码里散写观感常数。
_CASES_PATH = ROOT / "presets" / "morph_render_cases.json"
with open(_CASES_PATH, encoding="utf-8") as _f:
    PRESETS = {k: {kk: (tuple(vv) if isinstance(vv, list) else vv)
                   for kk, vv in v.items()}
               for k, v in json.load(_f).items()}


def render(s: Sources, out: str, res=1024, samples=192, exposure=0.0,
           engine="CYCLES", glb=None, save_blend=None, tex_size=1024,
           yaw=0.0) -> dict:
    t0 = time.time()
    mesh = build_petal_mesh(s)

    tmp = Path(tempfile.mkdtemp(prefix="morph_"))

    bm = None
    if tex_size > 0:
        # ---- 高模烘焙三张图 ----
        from PIL import Image as _Im
        bm = bake_maps(s, size=tex_size, nu_low=s.nu, nv_low=s.nv)
        p_alb = tmp / "albedo.png"; _Im.fromarray(bm["albedo"]).save(p_alb)
        p_nor = tmp / "normal.png"; _Im.fromarray(bm["normal"]).save(p_nor)
        p_thk = tmp / "thickness.png"; _Im.fromarray(bm["thickness"]).save(p_thk)
        if glb:
            import shutil as _sh
            _sh.copy(str(p_thk), str(Path(glb).with_name(Path(glb).stem + "_thickness.png")))
        payload = {"mesh": mesh.to_dict(), "length_mm": s.length_mm,
                   "tex_albedo": str(p_alb), "tex_normal": str(p_nor),
                   "tex_thickness": str(p_thk)}
    else:
        payload = {"mesh": mesh.to_dict(), "length_mm": s.length_mm}
    jp = tmp / "m.json"
    jp.write_text(json.dumps(payload), encoding="utf-8")

    out_p = Path(out); out_p.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(BLENDER), "-b", "--factory-startup", "-P", str(SCENE), "--",
           "--input", str(jp), "--out", str(out_p),
           "--res", str(res), "--samples", str(samples),
           "--engine", engine, "--exposure", str(exposure), "--yaw", str(yaw)]
    if save_blend:
        cmd += ["--save-blend", str(save_blend)]
    if glb:
        cmd += ["--glb", str(glb)]

    pr = subprocess.run(cmd, capture_output=True, text=True)
    if "RENDER_OK" not in pr.stdout:
        raise RuntimeError("Blender 失败:\n" + pr.stdout[-1500:] + "\n" + pr.stderr[-1500:])

    st = dict(mesh.fields.state)
    st["seconds"] = round(time.time() - t0, 1)
    st["mesh"] = mesh.summary()
    st["png"] = str(out_p)
    st["glb"] = str(glb) if glb else None
    st["thickness_max_mm"] = bm["thickness_max_mm"] if bm else None
    return st


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m engine.morph_render")
    ap.add_argument("--out", default="out3d/petal_morph.png")
    ap.add_argument("--res", type=int, default=1024)
    ap.add_argument("--samples", type=int, default=192)
    ap.add_argument("--exposure", type=float, default=0.0)
    ap.add_argument("--engine", default="CYCLES")
    ap.add_argument("--tex-size", type=int, default=1024)
    ap.add_argument("--no-bake", action="store_true", help="跳过烘焙，纯几何+顶点色")
    ap.add_argument("--yaw", type=float, default=0.0)
    ap.add_argument("--glb")
    ap.add_argument("--save-blend")
    ap.add_argument("--nu", type=int, default=18)
    ap.add_argument("--nv", type=int, default=28)
    ap.add_argument("--preset", default="violet", choices=sorted(PRESETS))
    ap.add_argument("--set", action="append", default=[],
                    help="覆盖源参数，如 --set thickness_center_mm=0.5")
    args = ap.parse_args(argv)

    s = Sources(**PRESETS[args.preset])
    s.nu, s.nv = args.nu, args.nv
    for kv in args.set:
        k, v = kv.split("=", 1)
        cur = getattr(s, k)
        if isinstance(cur, bool):
            setattr(s, k, v.lower() in ("1", "true", "yes"))
        elif isinstance(cur, int):
            setattr(s, k, int(float(v)))
        elif isinstance(cur, float):
            setattr(s, k, float(v))
        elif isinstance(cur, tuple):
            setattr(s, k, tuple(float(x) for x in v.split(",")))
        else:
            setattr(s, k, v)

    st = render(s, args.out, res=args.res, samples=args.samples,
                exposure=args.exposure, engine=args.engine,
                glb=args.glb, save_blend=args.save_blend,
                tex_size=0 if args.no_bake else args.tex_size, yaw=args.yaw)
    print("渲染完成: %s" % st["png"])
    print("  %s" % st["mesh"])
    print("  κ=%.4f/mm  波长=%.2fmm  振幅=%.3fmm  脉覆盖=%.1f%%"
          % (st["kappa_t_max"], st["wavelength_mm"], st["amp_max_mm"], st["vein_cov"] * 100))
    print("  耗时 %.1fs" % st["seconds"])
    if st.get("glb"):
        print("  GLB: %s" % st["glb"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
