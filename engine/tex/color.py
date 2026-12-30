# -*- coding: utf-8 -*-
"""L1–L2 色彩图层（完全参数驱动，无魔法数字）。

依据：docs/71 §3–§4 + docs/00 §3.7 色彩模型。

**数据驱动纪律**：本模块所有视觉效果强度均来自档案参数；
缺失时走 docs/00 §4.3 回退链（模板 → schema default），不做任何硬编码补偿。
"""
from __future__ import annotations

import numpy as np

from ..resolve import ResolvedProfile
from ..rng import derive_seed, noise2d

__all__ = ["build_color", "hsl_to_rgb"]

# 色素族 → 合法色相区间（这是植物学约束，非视觉效果调参）
# 色素族 → 合法色相区间（度）。
# 依据：花青素（anthocyanin）随 pH 呈红(≈350)/紫(≈290)/蓝(≈255)，
# 因此合法区间是 250–360 而非仅 300–360（原值会把紫罗兰 268° 拉成洋红）。
PIGMENT_HUE = {
    "anthocyanin": (250, 360), "carotenoid": (20, 60),
    "flavonoid": (30, 75), "betalain": (320, 360),
    "chlorophyll": (90, 150), "achromatic": (0, 360),
}

# 多尺度斑驳的尺度组合 —— 算法系数（噪声频率 + 权重），由词表 mottle_scale_mix 选择
MOTTLE_SCALES = {
    "large_dominant":  [(3.0, 0.55), (11.0, 0.30), (47.0, 0.15)],
    "medium_dominant": [(3.0, 0.25), (11.0, 0.55), (47.0, 0.20)],
    "fine_dominant":   [(3.0, 0.15), (11.0, 0.30), (47.0, 0.55)],
    "balanced":        [(3.0, 0.333), (11.0, 0.333), (47.0, 0.334)],
}


def hsl_to_rgb(h, s, l):
    """HSL → RGB，支持数组。h 单位度。"""
    h = np.asarray(h, float) % 360.0
    s = np.clip(np.asarray(s, float), 0, 1)
    l = np.clip(np.asarray(l, float), 0, 1)
    c = (1 - np.abs(2 * l - 1)) * s
    hp = h / 60.0        # 数学常数：HSL 色相六段
    x = c * (1 - np.abs(hp % 2 - 1))
    z = np.zeros_like(c)
    m = l - c / 2
    r = np.select([hp < 1, hp < 2, hp < 3, hp < 4, hp < 5, hp < 6], [c, x, z, z, x, c], default=z)
    g = np.select([hp < 1, hp < 2, hp < 3, hp < 4, hp < 5, hp < 6], [x, c, c, x, z, z], default=z)
    b = np.select([hp < 1, hp < 2, hp < 3, hp < 4, hp < 5, hp < 6], [z, z, x, c, c, x], default=z)
    return np.stack([r + m, g + m, b + m], axis=-1)


def _hsl(v):
    """从档案取 HSL；未填写返回 None（不猜默认色）。"""
    if isinstance(v, dict):
        hv, sv, lv = v.get("h"), v.get("s"), v.get("l")
        if hv is None or sv is None or lv is None:
            return None
        return (float(hv), float(sv), float(lv))
    return None


_CANON = None


def _canon(mod, key, default=0.0):
    """从 schemas/_param_defaults.json 取规范零值（数据层）。"""
    global _CANON
    if _CANON is None:
        try:
            import json as _json
            from ..loader import SCHEMA_DIR as _SD
            fp = _SD / "_param_defaults.json"
            _CANON = _json.load(open(fp, encoding="utf-8")) if fp.exists() else {}
        except Exception:
            _CANON = {}
    return _CANON.get(mod + "." + key, default)


def _fv(d, mod, key, default=0.0):
    """取浮点参数；缺失时用规范零值。"""
    x = d.get(key) if isinstance(d, dict) else None
    if x is None:
        x = _canon(mod, key, default)
    return float(x)


def _v(d, key, default=None):
    """取参数值，None 则用 default（default 来自 schema）。"""
    x = d.get(key)
    return default if x is None else x


def _mottle(V, size, seed, mix_mode):
    """多尺度斑驳场 ∈ [-1,1]，权重由词表决定（非调参）。"""
    scales = MOTTLE_SCALES.get(mix_mode or "large_dominant", MOTTLE_SCALES["large_dominant"])
    acc = np.zeros((size, size), dtype=np.float64)
    for idx, (freq, weight) in enumerate(scales):
        acc += (noise2d((size, size), freq, seed + idx) - 0.5) * weight
    peak = np.abs(acc).max()
    if peak < 1e-9:
        return np.zeros((size, size), dtype=np.float32)
    return (acc / peak).astype(np.float32)


def build_color(rp: ResolvedProfile, size: int = 1024,
                mask: np.ndarray | None = None) -> np.ndarray:
    """生成 L1+L2 合成 albedo。全参数驱动。"""
    c = rp.get("color") or {}
    mat = rp.get("material") or {}
    meta = rp.get("meta") or {}
    seed = int(meta.get("global_seed") or 0)

    # 朝向：行 0 = 顶部 = 先端（V=1）；与 mask.py 的 H-2/H-3 一致
    v = np.linspace(1.0, 0.0, size)
    V, U = np.meshgrid(v, v, indexing="ij")
    X = U - 0.5

    # ---- 基色（必须由档案提供；模板给了词表首值时即为占位）----
    base = _hsl(c.get("base_color"))
    if base is None:
        raise ValueError(
            "color.base_color 未填写（h/s/l 任一为 null）。"
            "贴图生成必须有基色；请在档案或模板中提供，"
            "不允许管线静默猜测颜色。")
    base_h, base_s, base_l = base

    # 色素族约束（植物学限值，非效果调参）
    pcs = c.get("pigment_class") or []
    if isinstance(pcs, str):
        pcs = [pcs]
    for pc in pcs:
        rng_h = PIGMENT_HUE.get(pc)
        if rng_h and not (rng_h[0] <= base_h <= rng_h[1]):
            # 越界时就近吸附到区间端点（不是取中点，中点会丢失真实色相）
            d_lo = min(abs(base_h - rng_h[0]), abs(base_h + 360 - rng_h[0]))
            d_hi = min(abs(base_h - rng_h[1]), abs(base_h - 360 - rng_h[1]))
            base_h = float(rng_h[0] if d_lo <= d_hi else rng_h[1])

    # ---- 渐变 ----
    axis = c.get("gradient_axis") or "none"
    gstr = _fv(c, "color", "gradient_strength")
    apex = _hsl(c.get("color_apex")) or (base_h, base_s, base_l)
    cbas = _hsl(c.get("color_base")) or (base_h, base_s, base_l)

    h = np.full_like(V, base_h); s = np.full_like(V, base_s); l = np.full_like(V, base_l)

    # ---- 多段渐变（gradient_stops）优先 ----
    # 真实花瓣的 S/L 沿长轴不是线性的（实测紫罗兰：基部 S=0.04 → 中部 0.43 → 先端 0.32），
    # 两段线性无法表达「中部最饱和」。多段色标可任意逼近。
    stops = c.get("gradient_stops")
    if isinstance(stops, list) and len(stops) >= 2 and gstr > 0:
        ts = np.array([float(x.get("t", 0.0)) for x in stops])
        hs = np.array([float(x.get("h", 0.0)) for x in stops])
        ss = np.array([float(x.get("s", 0.0)) for x in stops])
        ls = np.array([float(x.get("l", 0.5)) for x in stops])
        # 色相走最短弧
        for i in range(1, len(hs)):
            while hs[i] - hs[i - 1] > 180.0:   # 算法系数：色相半周
                hs[i] -= 360.0
            while hs[i] - hs[i - 1] < -180.0:   # 算法系数：色相半周
                hs[i] += 360.0
        VV = np.clip(V, 0.0, 1.0)
        h = np.interp(VV, ts, hs) % 360.0
        s = np.clip(np.interp(VV, ts, ss), 0.0, 1.0)
        l = np.clip(np.interp(VV, ts, ls), 0.0, 1.0)
    elif gstr > 0:
        # 渐变两端：基部 = color_base，先端 = color_apex（未填则回退 base_color）
        # 修正：原实现从 base_color 起算，导致 color_base 从未生效。
        bh, bs, bl = cbas
        ah, as_, al = apex
        # 色相走最短弧（避免 350→10 绕远路）
        dh_raw = ah - bh
        dh = dh_raw - 360.0 * np.round(dh_raw / 360.0)

        if axis in ("base_to_apex", "apex_to_base"):
            t = V if axis == "base_to_apex" else (1.0 - V)
            t = np.clip(t * gstr, 0.0, 1.0)
            h = (bh + dh * t) % 360.0
            s = np.clip(bs + (as_ - bs) * t, 0.0, 1.0)
            l = np.clip(bl + (al - bl) * t, 0.0, 1.0)
        elif axis == "margin_to_center":
            d = np.clip(np.abs(X) * 2.0, 0, 1)
            t = np.clip((1.0 - d) * gstr, 0.0, 1.0)
            h = (bh + dh * t) % 360.0
            s = np.clip(bs + (as_ - bs) * t, 0.0, 1.0)
            l = np.clip(bl + (al - bl) * t, 0.0, 1.0)

    # ---- L2 多尺度斑驳（强度与增益全部来自参数）----
    cvn = c.get("color_variation_noise")
    amp = 0.0
    if isinstance(cvn, dict) and cvn.get("amplitude") is not None:
        amp = float(cvn["amplitude"])

    if amp > 0:
        mix = c.get("mottle_scale_mix")
        mseed = derive_seed(seed, "color.mottle")
        mot = _mottle(V, size, mseed, mix)

        l = np.clip(l + mot * amp * _fv(c, "color", "lightness_noise_gain"), 0.0, 1.0)
        s = np.clip(s + mot * amp * _fv(c, "color", "saturation_noise_gain"), 0.0, 1.0)
        h = (h + mot * amp * _fv(c, "color", "hue_shift_range_deg")) % 360.0

    # ---- 色素梯度（模式/指数/强度全部来自参数）----
    pgoal = c.get("pigment_gradient_mode")
    pfall = _fv(c, "color", "pigment_gradient_falloff")
    d_l = _fv(c, "color", "pigment_darken_amount")
    d_s = _fv(c, "color", "pigment_saturate_amount")
    if pgoal and (d_l > 0 or d_s > 0):
        if pgoal == "base_heavy":
            pg = np.clip(1.0 - V, 0.0, 1.0) ** (1.0 / max(pfall, 1e-3))
        elif pgoal == "apex_heavy":
            pg = np.clip(V, 0.0, 1.0) ** (1.0 / max(pfall, 1e-3))
        elif pgoal == "center_heavy":
            pg = np.clip(1.0 - np.abs(V - 0.5) * 2.0, 0.0, 1.0)
        else:
            pg = np.ones_like(V)
        l = np.clip(l - pg * d_l, 0.0, 1.0)
        s = np.clip(s + pg * d_s, 0.0, 1.0)

    # ---- 基部色晕 ----
    bb = c.get("base_blotch")
    if isinstance(bb, dict):
        bcol = _hsl(bb.get("color"))
        if bcol is not None:
            bsz = _fv(bb, "color", "size")
            bfe = _fv(bb, "color", "feather")
            r = np.sqrt((X / 0.5) ** 2 + (V / max(bsz, 1e-3)) ** 2)
            a = 1.0 - np.clip((r - (1 - bfe)) / max(bfe, 1e-3), 0.0, 1.0)
            a = a * a * (3 - 2 * a)
            h = h * (1 - a) + bcol[0] * a
            s = s * (1 - a) + bcol[1] * a
            l = l * (1 - a) + bcol[2] * a

    rgb = hsl_to_rgb(h, s, l)

    # ---- 边缘加深（强度/带宽来自参数）----
    if mask is not None:
        att = _fv(mat, "material", "color_attenuation")
        if att > 0:
            wid = _fv(mat, "material", "edge_attenuation_width")
            from .realism import edge_band_field
            ed = edge_band_field(mask, wid)
            rgb = rgb * (1.0 - ed * att)[..., None]
        rgb = rgb * mask[..., None]

    return np.clip(rgb, 0.0, 1.0).astype(np.float32)


def srgb_to_hsl(r, g, b):
    """sRGB 0..255 → HSL(H 0..360, S/L 0..1)。"""
    r, g, b = [max(0.0, min(255.0, float(x))) / 255.0 for x in (r, g, b)]  # 归一化：sRGB 8bit 分量 → 0..1（标准色空间换算的固定刻度）
    mx, mn = max(r, g, b), min(r, g, b)
    l = (mx + mn) / 2.0
    d = mx - mn
    if d < 1e-9:
        return (0.0, 0.0, float(l))
    s_ = d / (2.0 - mx - mn) if l > 0.5 else d / (mx + mn)
    if mx == r:
        h = ((g - b) / d) % 6.0  # 算法系数：HSV 色相扇区数 6（标准 HSV 换算公式的常数）
    elif mx == g:
        h = (b - r) / d + 2.0
    else:
        h = (r - g) / d + 4.0  # 算法系数：HSV 色相扇区偏移 4（标准 HSV 换算公式的常数）
    return (float(h * 60.0), float(s_), float(l))  # 算法系数：每扇区 60°（HSV 色相 → 角度的换算常数）


def parse_color_spec(spec):
    """**颜色规格 → (h, s, l)**（HSL：H 0..360，S/L 0..1）。

    接受的写法（preset 里都能用）：
      "352,0.85,0.42"     HSL（H 用度，S/L 用 0..1）—— 既有格式
      "214,38,60"         sRGB 0..255（第二个数 > 1 ⇒ 判为 RGB）
      "#D6263C" / "#D63"  sRGB 十六进制
      "rgb(214,38,60)"    sRGB 0..255
      "hsl(352,0.85,0.42)" 显式 HSL
    """
    import re as _re
    if spec is None:
        return None
    if isinstance(spec, (tuple, list)) and len(spec) >= 3:
        return (float(spec[0]), float(spec[1]), float(spec[2]))
    t = str(spec).strip()
    if not t:
        return None
    low = t.lower()
    if low.startswith("hsl(") and low.endswith(")"):
        parts = [float(x) for x in t[4:-1].split(",")]
        return (parts[0], parts[1], parts[2]) if len(parts) >= 3 else None
    if low.startswith("rgb(") and low.endswith(")"):
        parts = [float(x) for x in t[4:-1].split(",")]
        return srgb_to_hsl(*parts[:3]) if len(parts) >= 3 else None
    if t.startswith("#"):
        hx = t[1:]
        if len(hx) == 3:
            hx = "".join(ch * 2 for ch in hx)
        if len(hx) >= 6:
            return srgb_to_hsl(int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16))
        return None
    parts = [float(x) for x in t.replace(";", ",").split(",") if x.strip() != ""]
    if len(parts) < 3:
        return None
    if parts[0] > 360.0 or parts[1] > 1.0 or parts[2] > 1.0:
        return srgb_to_hsl(*parts[:3])       # sRGB
    return (parts[0], parts[1], parts[2])     # HSL
