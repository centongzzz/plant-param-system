# -*- coding: utf-8 -*-
"""贴图输出：RGBA 透明底规范。

依据：docs/00 §9.4（通道集）+ 振东 2026-11-01 规格变更：
      贴图输出为 RGBA，原纯黑背景改为透明（alpha=0）。
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any
import numpy as np

__all__ = ["write_texture_set", "write_sidecar"]

# 8-bit 量化刻度（算法系数：PNG 的 L/A 通道固定 0–255）
_U8_SCALE = 255.0   # 算法系数：PNG 的 L/A 通道固定 0–255


def _to_u8(a):
    return (np.clip(a, 0.0, 1.0) * _U8_SCALE + 0.5).astype(np.uint8)


def write_texture_set(images, outdir, basename, sidecar=None, mask_threshold=0.5,
                      validate=False, rp=None):
    """写出贴图组。

    `validate=True` ⇒ 写盘后**自动跑 T-1~T-8 断言**，有 Error 级失败即抛错 ✓
    （DP-05 交付要求：「每张输出自动跑断言，失败即报错」）。
    需要 `rp`（解析后的档案）才能跑依赖档案的断言；没给 rp 时只跑
    不依赖档案的项（T-6 顶格 / T-7 背景）✓。
    """
    from PIL import Image
    outdir = Path(outdir); outdir.mkdir(parents=True, exist_ok=True)
    paths = {}
    mask = images.get("mask")
    mask_bin = (mask >= mask_threshold).astype(np.float32) if mask is not None else None

    if "albedo" in images:
        rgb = np.clip(images["albedo"], 0.0, 1.0)
        if mask is not None:
            rgb = rgb * mask[..., None]
            alpha = np.clip(mask, 0.0, 1.0)
        else:
            alpha = np.ones(rgb.shape[:2], dtype=np.float32)
        rgba = np.concatenate([rgb, alpha[..., None]], axis=-1)
        p = outdir / ("%s_albedo.png" % basename)
        Image.fromarray(_to_u8(rgba), mode="RGBA").save(p)
        paths["albedo"] = p

    if mask_bin is not None:
        p = outdir / ("%s_mask.png" % basename)
        Image.fromarray((mask_bin * 255).astype(np.uint8), mode="L").save(p)
        paths["mask"] = p

    if "normal" in images:
        n = np.clip((images["normal"] + 1.0) * 0.5, 0.0, 1.0)
        p = outdir / ("%s_normal.png" % basename)
        Image.fromarray(_to_u8(n), mode="RGB").save(p)
        paths["normal"] = p

    if "roughness" in images:
        r = images["roughness"]
        if r.ndim == 3: r = r[..., 0]
        p = outdir / ("%s_roughness.png" % basename)
        Image.fromarray((np.clip(r, 0, 1) * 255).astype(np.uint8), mode="L").save(p)
        paths["roughness"] = p

    if "sss" in images:
        sss = np.clip(images["sss"], 0.0, 1.0)
        if sss.ndim == 2: sss = np.repeat(sss[..., None], 3, axis=-1)
        p = outdir / ("%s_sss.png" % basename)
        Image.fromarray(_to_u8(sss), mode="RGB").save(p)
        paths["sss"] = p

    if sidecar is not None:
        paths["sidecar"] = write_sidecar(sidecar, outdir, basename)
    # ── 写盘后自动跑断言（DP-05「每张输出自动跑断言，失败即报错」✓）──
    if validate:
        _validate_written(images, paths, rp, basename)

    return paths


def write_sidecar(meta, outdir, basename):
    outdir = Path(outdir)
    p = outdir / ("%s.json" % basename)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return p


def _validate_written(images, paths, rp, basename):
    """写盘后跑断言（DP-05）✓。有 Error 级失败 ⇒ 抛 ValueError ✓。"""
    import numpy as np
    from PIL import Image
    rgba = msk = None
    if "albedo" in paths:
        rgba = np.asarray(Image.open(paths["albedo"]).convert("RGBA"), np.int32)
    if "mask" in paths:
        msk = (np.asarray(Image.open(paths["mask"]).convert("L"), np.float32)
               / _U8_SCALE)
    if rgba is None:
        return
    if rp is None:
        # 无档案 ⇒ 只跑不依赖档案的项
        from ..qa.texture_assert import t6, t7
        ok, msg, _c = t6(msk, {}, rgba.shape[0])
        if not ok:
            raise ValueError(f"[{basename}] T-6 失败：{msg}")
        ok, msg, _c = t7(rgba, rgba.shape[0])
        if not ok:
            raise ValueError(f"[{basename}] T-7 失败：{msg}")
        return
    from ..qa.texture_assert import validate_texture_set
    fails, warns = validate_texture_set(rp, images, rgba, msk, case=str(basename))
    for w in warns:
        print(f"[texture_assert] [!] {w['rule']} {w['case']} {w['msg']} ⇢ {w['deviation']}")
    if fails:
        raise ValueError("[%s] 贴图断言失败：%s" % (
            basename, "; ".join(f"{f['rule']} {f['msg']}" for f in fails)))
