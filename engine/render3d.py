# -*- coding: utf-8 -*-
"""3D 渲染入口：numpy 生成网格 → Blender 渲染出图。

**这是「3D 流程」的统一入口，对应 2D 流程的 engine/generate.py。**

用法:
    python3 -m engine.render3d --archive data/measured/viola_petal.json \\
        --out /tmp/out.png --res 1024 --samples 256

    python3 -m engine.render3d --archive ... --view tilt --save-blend /tmp/x.blend
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

import numpy as np                                    # noqa: E402

from .loader import load_archive, load_template       # noqa: E402
from .resolve import resolve                          # noqa: E402
from .mesh.lamina import build_lamina_shell           # noqa: E402
from .geom.defaults import fv                         # noqa: E402
from .geom.algo_registry import registry              # noqa: E402

BLENDER_SH = Path("/Volumes/flash/Game Dev/tools/blender/blender.sh")
SCENE_SCRIPT = Path(__file__).resolve().parent / "blender_backend" / "scene_lamina.py"

__all__ = ["render_lamina", "material_params"]


def material_params(rp) -> dict:
    """从档案推导 Blender Principled BSDF 参数。"""
    mat = rp.get("material") or {}
    srf = rp.get("surface") or {}

    preset = {}
    try:
        sq = srf.get("surface_quality") or "thin_membranous"
        preset = registry().params("surface_quality", sq)
    except Exception:
        pass

    def pick(key, pkey, fallback=0.0):
        v = mat.get(key)
        if v is not None:
            return float(v)
        return float(preset.get(pkey, fallback))

    sss = pick("sss_strength", "sss")
    # 关键：散射尺度必须 **远小于** 厚度（0.35mm），否则光在薄片里全散射 → 颜色洗白
    # 实测：scale=1.6 时 S 从 0.33 掉到 0.10；scale=0.06 保住 0.19
    scale = 0.02 + 0.10 * sss   # 算法系数

    return {
        "roughness": pick("roughness", "roughness", 0.45),   # 算法系数
        "sss_strength": min(0.6, sss * 0.8),   # 算法系数
        "sss_radius": (1.0, 0.55, 0.75),   # 算法系数
        "sss_scale": scale,
        "clearcoat": pick("clearcoat", "clearcoat"),
        "coat_roughness": 0.22,
        "velvet_sheen": pick("velvet_sheen", "sheen"),
        "sheen_roughness": 0.35,
        "translucency": pick("translucency", "sss"),
        "ior": 1.44,
        "specular": 0.32,
        "sheen_tint": _sheen_tint(rp),
        "base_color_fallback": _sheen_tint(rp),
    }


def _sheen_tint(rp):
    """绒光色：取中部色标的 sRGB，避免白色泛白。"""
    from .tex.color import hsl_to_rgb, _hsl
    c = rp.get("color") or {}
    st = c.get("gradient_stops")
    if isinstance(st, list) and st:
        mid = st[len(st) // 2]
        rgb = hsl_to_rgb(float(mid.get("h", _dv("render3d.coef.base_color_h"))),
                         float(mid.get("s", _dv("render3d.coef.stop_sat_default"))),
                         min(1.0, float(mid.get("l", _dv("render3d.coef.stop_lig_default")))
                             * _dv("render3d.coef.mid_light_gain")))
        return tuple(float(min(1.0, x * _dv("render3d.coef.tint_scale")
                          + _dv("render3d.coef.tint_offset"))) for x in rgb)
    b = _hsl(c.get("base_color")) or (_dv("render3d.coef.base_color_h"),
                                     _dv("render3d.coef.base_color_s"),
                                     _dv("render3d.coef.base_color_l"))
    rgb = hsl_to_rgb(*b)
    return tuple(float(min(1.0, x * _dv("render3d.coef.tint_scale")
                          + _dv("render3d.coef.tint_offset"))) for x in rgb)


def _generate_textures(rp, outdir, size=1024) -> dict:
    """生成完整 PBR 贴图集，供 Blender 材质与 GLB 内嵌使用。"""
    from .tex.compose import render_texture
    from .tex.extras import material_params as mp
    from .io.writer import write_texture_set
    import numpy as _np

    imgs = render_texture(rp, size)

    # 厚度图：由网格厚度场栅格化（薄处透光强）
    tmap = imgs["mask"] * _dv("render3d.coef.thick_map_scale")
    try:
        vnorm = imgs["vein"]
        tmap = tmap * (1.0 - _dv("render3d.coef.thick_shade_gain") * vnorm)
    except Exception:
        pass
    imgs["thickness"] = tmap.astype(_np.float32)

    paths = write_texture_set(imgs, outdir, "petal")
    # 额外写厚度图
    from PIL import Image
    p = outdir / "petal_thickness.png"
    Image.fromarray((_np.clip(tmap, 0, 1) * 255).astype(_np.uint8), mode="L").save(p)
    paths["thickness"] = p
    return paths


def render_lamina(rp, out_png: str | Path, res: int = 1024, samples: int = 256,
                  nu: int = 128, nv: int = 192, length_mm: float | None = None,
                  tex_size: int = 1024,   # 算法系数
                  view: str = "front", engine: str = "CYCLES",
                  save_blend: str | None = None,
                  glb: str | None = None,
                  keep_json: bool = False) -> dict:
    """生成网格并用 Blender 渲染。

    Returns:
        {"png": path, "mesh": summary, "seconds": float, "json": path}
    """
    t0 = time.time()
    mesh = build_lamina_shell(rp, nu=nu, nv=nv, length_mm=length_mm)

    # ---- 生成完整贴图（albedo / normal / roughness / thickness）----
    texdir = Path(tempfile.mkdtemp(prefix="lamina_tex_"))
    tex_paths = _generate_textures(rp, texdir, tex_size)

    payload = {
        "mesh": mesh.to_dict(),
        "material": material_params(rp),
        "length_mm": length_mm,
        "view": view,
        "textures": {k: str(v) for k, v in tex_paths.items()},
    }

    tmpdir = Path(tempfile.mkdtemp(prefix="lamina_"))
    json_path = tmpdir / "lamina.json"
    json_path.write_text(json.dumps(payload), encoding="utf-8")

    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)

    cmd = [str(BLENDER_SH), "-b", "--factory-startup",
           "-P", str(SCENE_SCRIPT), "--",
           "--input", str(json_path),
           "--out", str(out_png),
           "--samples", str(samples),
           "--res", str(res),
           "--engine", engine]
    if save_blend:
        cmd += ["--save-blend", str(save_blend)]
    if glb:
        cmd += ["--glb", str(glb)]

    proc = subprocess.run(cmd, capture_output=True, text=True)
    ok = ("RENDER_OK" in proc.stdout) and out_png.exists()
    if not ok:
        tail = (proc.stdout or "")[-1500:] + "\n" + (proc.stderr or "")[-1500:]
        raise RuntimeError("Blender 渲染失败:\n" + tail)

    result = {
        "png": str(out_png),
        "glb": str(glb) if glb else None,
        "mesh": mesh.summary(),
        "verts": mesh.n_verts,
        "tris": mesh.n_faces,
        "seconds": round(time.time() - t0, 2),
        "json": str(json_path) if keep_json else None,
    }
    if not keep_json:
        try:
            json_path.unlink()
            tmpdir.rmdir()
        except OSError:
            pass
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m engine.render3d")
    ap.add_argument("--archive", help="档案 JSON（默认用 petal 模板）")
    ap.add_argument("--template", default="petal")
    ap.add_argument("--out", default="out3d/petal.png")
    ap.add_argument("--res", type=int, default=1024)
    ap.add_argument("--samples", type=int, default=256)
    ap.add_argument("--nu", type=int, default=128)
    ap.add_argument("--nv", type=int, default=192)
    ap.add_argument("--length", type=float, default=30.0, help="瓣片长度 mm")   # 算法系数
    ap.add_argument("--view", default="front", choices=["front", "tilt", "side"])
    ap.add_argument("--engine", default="CYCLES")
    ap.add_argument("--save-blend")
    ap.add_argument("--glb", help="导出 GLB 路径")
    ap.add_argument("--tex-size", type=int, default=1024)
    args = ap.parse_args(argv)

    if args.archive:
        arch = load_archive(args.archive)
        organ = (arch.get("species") or {}).get("organ_code") or args.template
        rp = resolve(arch, organ, source_kind="instance")
    else:
        rp = resolve(load_template(args.template), args.template)

    r = render_lamina(rp, args.out, res=args.res, samples=args.samples,
                      nu=args.nu, nv=args.nv, length_mm=args.length,
                      tex_size=args.tex_size,
                      view=args.view, engine=args.engine,
                      save_blend=args.save_blend, glb=args.glb)
    print("渲染完成: %s" % r["png"])
    print("  %s" % r["mesh"])
    if r.get("glb"):
        print("  GLB: %s" % r["glb"])
    print("  耗时 %.1fs" % r["seconds"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
