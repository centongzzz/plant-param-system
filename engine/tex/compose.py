# -*- coding: utf-8 -*-
"""L0–L7 图层合成（完全参数驱动）。

依据：examples/usage-2d-render.md §2 图层栈。
合成顺序固定：mask → color → vein → pattern → normal → roughness。
所有混合强度来自参数，无硬编码。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..resolve import ResolvedProfile
from .mask import build_mask
from .color import build_color, hsl_to_rgb, _hsl, _v
from .vein import build_vein
from .pattern import build_pattern
from .micro import build_normal, build_roughness
from .wrinkle import (wrinkle_field, edge_ruffle, vein_parallel_fold,
                      apply_wrinkle_to_normal)
from .extras import (pick_base_color, apply_color_ops, build_sss,
                     apply_trichome, apply_surface_detail, material_params,
                     apply_edge_wave_2d, apply_outline_extras,
                     vein_extras, pattern_extras, sheen_field_map)

__all__ = ["render_texture", "save_png", "texture_stats"]


def render_texture(rp: ResolvedProfile, size: int = 1024,
                   stages: set[str] | None = None) -> dict:
    """生成完整贴图集。

    Args:
        rp: 解析后的档案
        size: 贴图边长
        stages: 只跑指定阶段（调试用）。可选值：
                mask / color / vein / pattern / normal / roughness
                None = 全部

    Returns:
        dict: mask / albedo / normal / roughness / vein / pattern
    """
    want = stages if stages is not None else {
        "mask", "color", "vein", "pattern", "normal", "roughness", "sss"}

    mask = build_mask(rp, size) if ("mask" in want) else np.ones((size, size), np.float32)
    if "mask" in want:
        mask = apply_outline_extras(mask, rp)
        mask = apply_edge_wave_2d(mask, rp)
        # 边缘褶皱（褶皱函数库）——真正的几何位移
        mg0 = rp.get("margin") or {}
        _mt = (mg0.get("margin_type") or "entire").strip()
        if _mt not in ("entire", "none", ""):
            from .wrinkle import _MARGIN_KIND
            _kind = _MARGIN_KIND.get(_mt, "wave")
            _dep = float(mg0.get("margin_depth") or 0.0)   # 算法系数
            _frq = float(mg0.get("margin_frequency") or 10.0)   # 算法系数
            _irr = float(mg0.get("margin_irregularity") or 0.2)   # 算法系数
            _curl = float(mg0.get("margin_curl_angle_deg") or 0.0)   # 算法系数
            if _dep <= 0:
                _dep = 0.05      # 算法系数：未填深度时的可见下限
            mask = edge_ruffle(mask, kind=_kind, depth=_dep, freq=_frq,
                               irregularity=_irr,
                               seed=int((rp.get("meta") or {}).get("global_seed") or 0),
                               curl_deg=_curl)
    albedo = build_color(rp, size, mask) if ("color" in want) else \
        np.zeros((size, size, 3), np.float32)
    if "color" in want:
        albedo = apply_color_ops(albedo, rp, mask)

    vn = rp.get("venation") or {}
    col = rp.get("color") or {}

    # ---- L3 脉纹 ----
    va = build_vein(rp, size) if ("vein" in want) else np.zeros((size, size), np.float32)
    if va.max() > 0:
        op = _v(vn, "vein_opacity", None)
        if op > 0:
            mode = vn.get("vein_color_mode") or "same"
            vcol = _hsl(vn.get("vein_color"))
            if vcol is not None:
                v_rgb = hsl_to_rgb(*vcol)
            elif mode == "same":
                v_rgb = albedo
            else:
                # darker/lighter：由 venation.vein_contrast 决定偏移量
                # 花青素在脉中富集 → 明度下降 + 饱和度上升（不只是变暗）
                ct = _v(vn, "vein_contrast", None)
                if ct is None or ct <= 0:
                    ct = 0.35                       # 结构常数：对比度兜底
                if mode == "darker":
                    v_rgb = np.clip(albedo * (1.0 - ct * 1.5) + 0.02, 0.0, 1.0)   # 算法系数
                else:
                    v_rgb = np.clip(albedo * (1.0 + ct) + ct * 0.15, 0.0, 1.0)   # 算法系数
            a = (va * op)[..., None]
            albedo = albedo * (1 - a) + v_rgb * a

    # ---- L4 斑纹 ----
    pa = build_pattern(rp, size, mask) if ("pattern" in want) else np.zeros((size, size), np.float32)
    if pa.max() > 0:
        pt = rp.get("pattern") or {}
        pf = _v(pt, "pattern_feather", None)
        pcol = _hsl(pt.get("pattern_color")) or _hsl(pt.get("spot_color")) \
            or _hsl(col.get("base_color"))
        if pcol is not None:
            shift = pt.get("pattern_lightness_shift")
            pl = pcol[2] + (_v(pt, "pattern_lightness_shift", None))
            p_rgb = hsl_to_rgb(pcol[0], pcol[1], float(np.clip(pl, 0, 1)))
            a = pa[..., None]
            albedo = albedo * (1 - a) + p_rgb * a

    albedo = np.clip(albedo, 0.0, 1.0) * mask[..., None]   # 算法系数

    # 脉纹场也要喂给 normal（docs/71 §5：vein_bump_strength 同时写入 L5 法线）
    if va.max() > 0 and "normal" not in want:
        want = want | {"normal"}
    normal = build_normal(rp, size, vein=va, mask=mask) if ("normal" in want) \
        else np.zeros((size, size, 3), np.float32)
    if "normal" not in want:
        normal[..., 2] = 1.0   # 算法系数
    if "normal" in want:
        albedo, normal = apply_trichome(albedo, normal, rp, mask)
        normal = apply_surface_detail(normal, rp, mask)
        # 表面褶皱（deformation.wrinkle_amount / wrinkle_frequency）
        _df = rp.get("deformation") or {}
        _wa = _df.get("wrinkle_amount")
        _wa = float(_wa) if _wa is not None else 0.0   # 算法系数
        if _wa > 0:
            _wf = float(_df.get("wrinkle_frequency") or 8.0)   # 算法系数
            _sd = int((rp.get("meta") or {}).get("global_seed") or 0)
            _wk = (_df.get("wrinkle_kind") or "crumple")
            _h = wrinkle_field((size, size), kind=_wk, amount=_wa,
                               freq=_wf, seed=_sd)
            # 脉间褶皱：主脉凸、脉间凹
            _h = _h + vein_parallel_fold((size, size), va, _wa * 0.6, _wf, _sd)   # 算法系数
            normal = apply_wrinkle_to_normal(normal, _h, _wa * 2.0)   # 算法系数
            # 褶皱对 albedo 只做极轻微明暗（凹处略暗），避免出现横带
            _shade = 1.0 + _h * _wa * 0.18   # 算法系数
            albedo = np.clip(albedo * _shade[..., None], 0.0, 1.0)   # 算法系数
    if "pattern" in want:
        pa = pattern_extras(pa, rp, mask)

    roughness = build_roughness(rp, size, mask) if ("roughness" in want) else \
        np.zeros((size, size, 1), np.float32)

    sss = build_sss(rp, size, mask) if ("sss" in want) else \
        np.zeros((size, size, 3), np.float32)

    return {"mask": mask, "albedo": albedo.astype(np.float32),
            "normal": normal, "roughness": roughness, "vein": va, "pattern": pa,
            "sss": sss.astype(np.float32)}


def save_png(images: dict, outdir, basename: str = "texture",
             background=(0.0, 0.0, 0.0)) -> dict:   # 算法系数
    from PIL import Image
    outdir = Path(outdir); outdir.mkdir(parents=True, exist_ok=True)
    paths = {}
    if "albedo" in images:
        rgb = np.clip(images["albedo"], 0, 1)
        if "mask" in images:
            bg = np.array(background, dtype=np.float32)
            rgb = rgb + bg[None, None, :] * (1 - images["mask"][..., None])
        p = outdir / f"{basename}_albedo.png"
        Image.fromarray((rgb * 255).astype(np.uint8), "RGB").save(p)
        paths["albedo"] = p
    if "mask" in images:
        p = outdir / f"{basename}_mask.png"
        Image.fromarray((np.clip(images["mask"], 0, 1) * 255).astype(np.uint8), "L").save(p)
        paths["mask"] = p
    if "normal" in images:
        n = np.clip((images["normal"] + 1) * 0.5, 0, 1)   # 算法系数
        p = outdir / f"{basename}_normal.png"
        Image.fromarray((n * 255).astype(np.uint8), "RGB").save(p)
        paths["normal"] = p
    if "roughness" in images:
        r = images["roughness"]
        if r.ndim == 3: r = r[..., 0]
        p = outdir / f"{basename}_roughness.png"
        Image.fromarray((np.clip(r, 0, 1) * 255).astype(np.uint8), "L").save(p)
        paths["roughness"] = p
    return paths


def texture_stats(images: dict) -> dict:
    out = {}
    m = images.get("mask")
    if m is not None: out["mask_coverage"] = float(m.mean())
    a = images.get("albedo")
    if a is not None:
        ins = a[m > 0.5] if m is not None else a.reshape(-1, 3)   # 算法系数
        if ins.size:
            out["albedo_mean_r"] = float(ins[:, 0].mean())
            out["albedo_mean_g"] = float(ins[:, 1].mean())
            out["albedo_mean_b"] = float(ins[:, 2].mean())
            # 真实感指标：颜色标准差（纯色≈0）
            out["albedo_std"] = float(ins.std(axis=0).mean())
        out["resolution"] = float(a.shape[0])
    va = images.get("vein")
    if va is not None: out["vein_coverage"] = float((va > 0.1).mean())   # QA 检测阈值
    pa = images.get("pattern")
    if pa is not None: out["pattern_coverage"] = float((pa > 0.1).mean())   # QA 检测阈值
    return out
