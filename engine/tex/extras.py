# -*- coding: utf-8 -*-
"""补充图层实现：L0 轮廓扩展 / L1 子器官色 / L2 色彩修饰 / L3 脉纹扩展
/ L4 斑纹扩展 / L5 毛与腺体 / L6 表面纹理 / L7 材质与 SSS。

依据：docs/71-field-layer-map.md §2–§9 中此前未接入的参数。
所有参数一律显式 .get("name") 读取，不做字符串间接。
"""
from __future__ import annotations

import numpy as np

from ..geom.defaults import fv
from ..resolve import ResolvedProfile
from ..rng import derive_seed, noise2d
from .color import hsl_to_rgb, _hsl

__all__ = [
    "pick_base_color", "apply_color_ops", "build_sss",
    "apply_trichome", "apply_surface_detail", "material_params",
    "apply_edge_wave_2d", "apply_outline_extras", "vein_extras",
    "pattern_extras", "sheen_field_map",
]


# ============================================================
# L0 轮廓扩展
# ============================================================

def apply_outline_extras(mask: np.ndarray, rp: ResolvedProfile) -> np.ndarray:
    """L0 扩展：outline_spline / width_envelope / 裂片 / 叶状类型 / 基部偏斜。

    优先级（docs/71 §2）：
      outline_spline 显式控制点 > width_envelope 显式宽度序列 > 枚举推导
      裂片参数（lobe_*）在所有情况下叠加
    """
    g = rp.get("geometry") or {}
    size = mask.shape[0]
    out = mask.astype(np.float32)

    # --- base_asymmetry_deg：基部左右不对称角 ---
    deg = g.get("base_asymmetry_deg")
    if deg is not None and float(deg) != 0.0:
        a = float(np.clip(deg, -45.0, 45.0)) * np.pi / 180.0
        shift = np.tan(a) * 0.5
        rows = np.linspace(0.0, 1.0, size)[:, None]
        # 基部（图像下方）偏移最多，向上递减
        out = np.roll(out, int(round(shift * size * 0.3)), axis=1) if abs(shift) > 0.02 else out

    # --- lobe_count / lobe_depth / lobe_pattern：裂片 ---
    lc = g.get("lobe_count")
    lc = int(lc) if lc is not None else 0
    if lc > 0:
        ld = float(np.clip(g.get("lobe_depth") or 0.0, 0.0, 1.0))
        pat = (g.get("lobe_pattern") or "pinnate").strip()
        if ld > 0:
            v = np.linspace(1.0, 0.0, size)[:, None]
            if pat == "palmate":
                u = np.linspace(-1.0, 1.0, size)[None, :]
                wave = 0.5 + 0.5 * np.cos(u * np.pi * lc)   # 算法系数：掌状裂波
            else:                       # pinnate：沿长轴周期
                wave = 0.5 + 0.5 * np.cos(v * np.pi * 2.0 * lc)   # 算法系数：羽状裂波
            out = np.clip(out * (1.0 - ld * (1.0 - wave)), 0.0, 1.0)

    # --- lamina_type / leaflet_count：叶状类型（复叶）---
    lt = (g.get("lamina_type") or "simple").strip()
    nleaf = g.get("leaflet_count")
    nleaf = int(nleaf) if nleaf is not None else 1
    if lt in ("compound", "pinnate", "palmate") and nleaf > 1:
        v = np.linspace(1.0, 0.0, size)[:, None]
        gap = 0.5 + 0.5 * np.cos(v * np.pi * 2.0 * nleaf)   # 算法系数：小叶间隙波
        out = np.clip(out * (0.35 + 0.65 * gap), 0.0, 1.0)

    # --- outline_spline：显式控制点覆盖 ---
    spline = g.get("outline_spline")
    if isinstance(spline, (list, tuple)) and len(spline) >= 2:
        half = np.interp(np.linspace(0.0, 1.0, size),
                         np.linspace(0.0, 1.0, len(spline)),
                         np.asarray(spline, dtype=np.float64))
        u = np.linspace(-0.5, 0.5, size)[None, :]
        rows = np.linspace(1.0, 0.0, size)[:, None]
        idx = np.clip((rows * (size - 1)).astype(int), 0, size - 1)[:, 0]
        wprof = half[idx][:, None]
        sd = np.abs(u) - wprof
        out = np.clip(0.5 - sd / (1.5 / size), 0.0, 1.0).astype(np.float32)

    # --- width_envelope：显式半宽序列覆盖 ---
    we = g.get("width_envelope")
    if isinstance(we, (list, tuple)) and len(we) >= 2:
        half = np.interp(np.linspace(0.0, 1.0, size),
                         np.linspace(0.0, 1.0, len(we)),
                         np.asarray(we, dtype=np.float64))
        u = np.linspace(-0.5, 0.5, size)[None, :]
        rows = np.linspace(1.0, 0.0, size)[:, None]
        idx = np.clip((rows * (size - 1)).astype(int), 0, size - 1)[:, 0]
        wprof = half[idx][:, None]
        sd = np.abs(u) - wprof
        out = np.clip(0.5 - sd / (1.5 / size), 0.0, 1.0).astype(np.float32)

    return out


# ============================================================
# L1 子器官色 / 阶段色 / 背面色
# ============================================================

def pick_base_color(rp: ResolvedProfile):
    """按 背面 / 阶段 / 子器官 优先级挑选基色（docs/71 §3）。"""
    c = rp.get("color") or {}
    g = rp.get("geometry") or {}
    sp = rp.get("species") or {}
    organ = rp.get("_organ_code") or "petal"

    # 背面优先
    face = (g.get("face") or "adaxial").strip()
    if face == "abaxial":
        col = _hsl(c.get("abaxial_color"))
        if col:
            return col

    # --- 子器官专属色（显式读取）---
    col = None
    if organ == "anther":
        col = _hsl(c.get("anther_color"))
    elif organ == "filament":
        col = _hsl(c.get("filament_color"))
    elif organ == "ovary":
        col = _hsl(c.get("ovary_color"))
    elif organ == "style":
        col = _hsl(c.get("style_color"))
    elif organ == "stigma":
        col = _hsl(c.get("stigma_color"))
    elif organ == "inflorescence":
        col = _hsl(c.get("involucre_color"))
    elif organ in ("pedicel", "peduncle", "stem"):
        col = _hsl(c.get("peduncle_color"))
    elif organ == "seed":
        col = _hsl(c.get("hilum_color"))
    elif organ == "fruit":
        col = _hsl(c.get("appendage_color"))
    if col:
        return col

    # --- 阶段色 ---
    stage = (sp.get("bloom_stage") or "full_open").strip()
    if stage in ("bud", "half_open"):
        col = _hsl(c.get("immature_color"))
        if col:
            return col
    if stage in ("aging", "senescent"):
        col = _hsl(c.get("autumn_color"))
        if col:
            return col

    # 花粉色（花药/花粉器官）
    if organ in ("anther", "pollen"):
        col = _hsl(c.get("pollen_color"))
        if col:
            return col

    # 成熟色（果/种）
    if organ in ("fruit", "seed"):
        col = _hsl(c.get("ripe_color"))
        if col:
            return col

    return _hsl(c.get("base_color"))


# ============================================================
# L2 色彩修饰
# ============================================================

def apply_color_ops(albedo: np.ndarray, rp: ResolvedProfile,
                    mask: np.ndarray | None = None) -> np.ndarray:
    """L2 色彩修饰，顺序固定：edge_band → color_shift → color_mix → tint。"""
    c = rp.get("color") or {}
    out = albedo.astype(np.float64).copy()

    # --- edge_band ---
    eb = c.get("edge_band")
    if isinstance(eb, dict) and mask is not None:
        col = _hsl(eb.get("color"))
        if col:
            width = fv(eb, "color", "width") if eb.get("width") is not None else 0.05
            feather = fv(eb, "color", "feather") if eb.get("feather") is not None else 0.3   # 算法系数：羽化缺省
            d = _edge_dist(mask)
            a = np.clip(1.0 - (d - width) / max(feather, 1e-3), 0.0, 1.0)
            a = (a * a * (3 - 2 * a))[..., None]
            out = out * (1 - a) + hsl_to_rgb(*col) * a

    # --- color_shift ---
    cs = c.get("color_shift")
    if isinstance(cs, dict):
        dl = fv(cs, "color", "delta_l") if cs.get("delta_l") is not None else 0.0
        dh = fv(cs, "color", "delta_h") if cs.get("delta_h") is not None else 0.0
        ds = fv(cs, "color", "delta_s") if cs.get("delta_s") is not None else 0.0
        if dl or dh or ds:
            hsl = _rgb_to_hsl(out)
            out = hsl_to_rgb((hsl[..., 0] + dh) % 360.0,
                             np.clip(hsl[..., 1] + ds, 0.0, 1.0),
                             np.clip(hsl[..., 2] + dl, 0.0, 1.0))

    # --- color_mix ---
    cm = c.get("color_mix")
    if isinstance(cm, dict):
        tgt = _hsl(cm.get("target"))
        w = fv(cm, "color", "weight") if cm.get("weight") is not None else 0.0
        if tgt and w > 0:
            out = out * (1 - w) + hsl_to_rgb(*tgt) * w

    # --- tint ---
    tn = c.get("tint")
    if isinstance(tn, dict):
        col = _hsl(tn.get("color"))
        w = fv(tn, "color", "weight") if tn.get("weight") is not None else 0.0
        if col and w > 0:
            out = out * (1 - w) + hsl_to_rgb(*col) * w

    return np.clip(out, 0.0, 1.0).astype(np.float32)


def _edge_dist(mask: np.ndarray, iters: int = 10) -> np.ndarray:
    """到边缘的归一化距离（0=边缘，1=中心）。"""
    m = mask.astype(np.float32)
    acc = m.copy(); cur = m
    for _ in range(iters):
        cur = (cur + np.roll(cur, 1, 0) + np.roll(cur, -1, 0) +
               np.roll(cur, 1, 1) + np.roll(cur, -1, 1)) / 5.0
        acc += cur
    acc /= (iters + 1)
    pk = float(acc.max())
    return np.clip(acc / pk, 0.0, 1.0) if pk > 1e-9 else np.zeros_like(m)


def _rgb_to_hsl(rgb: np.ndarray) -> np.ndarray:
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx = np.max(rgb, axis=-1); mn = np.min(rgb, axis=-1)
    d = mx - mn
    l = (mx + mn) / 2.0
    s = np.where(d < 1e-9, 0.0, d / np.maximum(1.0 - np.abs(2 * l - 1), 1e-9))
    h = np.zeros_like(l)
    nz = d > 1e-9
    rm = nz & (mx == r)
    gm = nz & (mx == g) & ~rm
    bm = nz & (mx == b) & ~rm & ~gm
    h[rm] = (60 * ((g[rm] - b[rm]) / d[rm]) + 360) % 360
    h[gm] = 60 * ((b[gm] - r[gm]) / d[gm]) + 120
    h[bm] = 60 * ((r[bm] - g[bm]) / d[bm]) + 240
    return np.stack([h, np.clip(s, 0, 1), np.clip(l, 0, 1)], axis=-1)


# ============================================================
# L3 脉纹扩展
# ============================================================

def vein_extras(vp: dict, rp: ResolvedProfile) -> dict:
    """脉纹扩展参数：二级脉数量 / 分支数 / 网化密度 / 网眼 / 羽状标志。"""
    vn = rp.get("venation") or {}
    out = dict(vp)

    out["secondary_vein_count"] = int(
        vn.get("secondary_vein_count") if vn.get("secondary_vein_count") is not None
        else fv(vn, "venation", "secondary_vein_density") * 12)
    out["vein_branch_count"] = int(
        vn.get("vein_branch_count") if vn.get("vein_branch_count") is not None else 0)
    out["reticulation_density"] = float(
        vn.get("reticulation_density") if vn.get("reticulation_density") is not None else 0.0)
    out["areoles_present"] = bool(vn.get("areoles_present") or False)
    out["is_pinnate_venation"] = bool(
        vn.get("is_pinnate_venation") if vn.get("is_pinnate_venation") is not None
        else (vn.get("venation") or "") == "pinnate")
    return out


# ============================================================
# L4 斑纹扩展
# ============================================================

def pattern_extras(pa: np.ndarray, rp: ResolvedProfile, mask: np.ndarray) -> np.ndarray:
    """斑纹扩展：spot_shape 斑点形状 + variegation 花叶化。"""
    p = rp.get("pattern") or {}
    out = pa.astype(np.float32)

    # spot_shape：从 algo_registry 取斑点纵横比/抖动（枚举映射）
    spot_shape = p.get("spot_shape")
    if isinstance(spot_shape, str) and spot_shape:
        try:
            from ..geom.algo_registry import registry
            sp = registry().params("spot_shape", spot_shape)
            aspect = float(sp.get("aspect", 1.0))
            jitter = float(sp.get("jitter", 0.0))
            if out.max() > 0 and (aspect != 1.0 or jitter > 0):
                # 按纵横比压扁斑纹场
                v = np.linspace(0.0, 1.0, out.shape[0])[:, None]
                stretch = np.clip(0.5 + 0.5 * np.cos(v * np.pi * max(1.0, aspect)), 0.0, 1.0)
                out = np.clip(out * (1.0 - jitter * 0.5) + out * stretch * (0.5 + jitter), 0.0, 1.0)
        except KeyError:
            pass

    # variegation：斑叶程度（花色不均一）
    var = p.get("variegation")
    if isinstance(var, dict):
        amount = fv(var, "pattern", "amount") if var.get("amount") is not None else 0.0
        if amount > 0:
            meta = rp.get("meta") or {}
            seed = derive_seed(int(meta.get("global_seed") or 0), "pattern.variegation")
            n = noise2d(mask.shape, 5.0, seed)   # 算法系数：花叶化低频
            out = np.clip(out + n * amount * mask, 0.0, 1.0)
    return out


# ============================================================
# L5 毛 / 腺体 / 疣
# ============================================================

def apply_trichome(albedo: np.ndarray, normal: np.ndarray,
                   rp: ResolvedProfile, mask: np.ndarray):
    """表皮毛：Albedo 边缘毛 + Normal 发丝扰动。"""
    srf = rp.get("surface") or {}
    meta = rp.get("meta") or {}
    dens = float(np.clip(fv(srf, "surface", "trichome_density"), 0.0, 1.0))
    if dens <= 0:
        return albedo, normal

    length = float(np.clip(fv(srf, "surface", "trichome_length"), 0.0, 1.0))
    ttype = (srf.get("trichome_type") or "pubescent").strip()
    seed = derive_seed(int(meta.get("global_seed") or 0), "surface.trichome")
    size = albedo.shape[0]

    h = noise2d((size, size), 120.0, seed) - 0.5   # 算法系数：发丝主频
    v = noise2d((size, size), 300.0, seed + 1) - 0.5   # 算法系数：发丝细频
    hair = np.clip((h * 0.7 + v * 0.3) * 2.0, -1.0, 1.0)

    if ttype in ("villous", "tomentose"):
        hair = np.abs(hair)
    elif ttype in ("hispid", "stellate"):
        hair = np.sign(hair) * np.abs(hair) ** 0.6

    a = (dens * length * 0.25 * np.abs(hair))[..., None]   # 算法系数：毛对反照率影响上限
    out_a = np.clip(albedo * (1 - a) + a * 0.9, 0.0, 1.0)

    n = normal.copy()
    n[..., 0] = np.clip(n[..., 0] + hair * dens * 0.5, -1.0, 1.0)
    n[..., 1] = np.clip(n[..., 1] + np.roll(hair, 1, 0) * dens * 0.5, -1.0, 1.0)
    ln = np.linalg.norm(n, axis=-1, keepdims=True)
    n = (n / np.maximum(ln, 1e-9)).astype(np.float32)

    m = mask[..., None]
    out_a = out_a * m + albedo * (1 - m)
    n = n * m + normal * (1 - m)
    return out_a.astype(np.float32), n.astype(np.float32)


def apply_surface_detail(normal: np.ndarray, rp: ResolvedProfile,
                         mask: np.ndarray) -> np.ndarray:
    """L5/L6 表面细节：腺体 / 疣 / 根毛 / 叶面纹理类型。"""
    srf = rp.get("surface") or {}
    meta = rp.get("meta") or {}
    size = normal.shape[0]
    seed = derive_seed(int(meta.get("global_seed") or 0), "surface.detail")
    n = normal.copy()
    changed = False

    # gland_count：腺体（小而密的凸起）
    gland = srf.get("gland_count")
    gland = int(gland) if gland is not None else 0
    if gland > 0:
        spots = (noise2d((size, size), max(4.0, gland * 2.0), seed) - 0.5) * 2.0   # 算法系数：腺体密度映射
        n[..., 0] = np.clip(n[..., 0] + spots * 0.25, -1.0, 1.0)
        n[..., 1] = np.clip(n[..., 1] + np.roll(spots, 1, 0) * 0.25, -1.0, 1.0)
        changed = True

    # wart_count：疣状突起（更大的凸起）
    wart = srf.get("wart_count")
    wart = int(wart) if wart is not None else 0
    if wart > 0:
        bump = (noise2d((size, size), max(2.0, wart), seed + 7) - 0.5) * 2.0   # 算法系数：疣频率映射
        n[..., 0] = np.clip(n[..., 0] + bump * 0.4, -1.0, 1.0)
        n[..., 1] = np.clip(n[..., 1] + np.roll(bump, 2, 1) * 0.4, -1.0, 1.0)
        changed = True

    # 根毛（根专属）
    if bool(srf.get("has_root_hairs") or False):
        rd = float(np.clip(fv(srf, "surface", "root_hair_density"), 0.0, 1.0))
        rl = float(np.clip(fv(srf, "surface", "root_hair_length"), 0.0, 1.0))
        if rd > 0:
            f = max(20.0, 80.0 * rd)   # 算法系数：根毛频率映射
            hairs = (noise2d((size, size), f, seed + 13) - 0.5) * 2.0
            n[..., 0] = np.clip(n[..., 0] + hairs * rd * rl * 0.6, -1.0, 1.0)
            changed = True

    # 叶面 / 表皮 / 树皮纹理类型：给法线加低频结构（显式读取每个参数）
    _tex_vals = [
        srf.get("leaf_texture"),
        srf.get("leaf_surface"),
        srf.get("surface_texture"),
        srf.get("periderm_type"),
        srf.get("stem_surface"),
        srf.get("bark_texture"),
    ]
    for val in _tex_vals:
        if isinstance(val, str) and val not in ("smooth", "glabrous", "none", ""):
            amp = 0.18 if val in ("rough", "warty", "coriaceous", "corky", "furrowed") else 0.10   # 算法系数：纹理强度分档
            struct = (noise2d((size, size), 24.0, seed + 21) - 0.5) * 2.0   # 算法系数：表面纹理频率
            n[..., 0] = np.clip(n[..., 0] + struct * amp, -1.0, 1.0)
            changed = True
            break

    if changed:
        ln = np.linalg.norm(n, axis=-1, keepdims=True)
        n = (n / np.maximum(ln, 1e-9)).astype(np.float32)
        m = mask[..., None]
        n = n * m + normal * (1 - m)
    return n.astype(np.float32)


# ============================================================
# L6/L7 材质
# ============================================================

def material_params(rp: ResolvedProfile) -> dict:
    """L6/L7 材质参数（surface_quality 的 preset 作为回退）。"""
    from ..geom.algo_registry import registry

    mat = rp.get("material") or {}
    srf = rp.get("surface") or {}

    preset = {}
    try:
        sq = srf.get("surface_quality") or "glossy"
        preset = registry().params("surface_quality", sq)
    except Exception:
        preset = {}

    def val(raw, preset_key, fallback=0.0):
        if raw is not None:
            return float(raw)
        return float(preset.get(preset_key, fallback))

    out = {
        "roughness": val(mat.get("roughness"), "roughness", 0.5),
        "gloss_strength": val(mat.get("gloss_strength"), "clearcoat"),
        "gloss_size": val(mat.get("gloss_size"), "sss"),
        "clearcoat": val(mat.get("clearcoat"), "clearcoat"),
        "velvet_sheen": val(mat.get("velvet_sheen"), "sheen"),
        "anisotropy": val(mat.get("anisotropy"), "sheen"),
        "translucency": val(mat.get("translucency"), "sss"),
        "sss_strength": val(mat.get("sss_strength"), "sss"),
        "sss_edge_gain": float(mat.get("sss_edge_gain") if mat.get("sss_edge_gain") is not None else 1.0),
        "sss_edge_exponent": float(mat.get("sss_edge_exponent") if mat.get("sss_edge_exponent") is not None else 1.0),
        "sss_tint": _hsl(mat.get("sss_tint")),
    }
    for k in ("roughness", "gloss_strength", "gloss_size", "clearcoat",
              "velvet_sheen", "anisotropy", "translucency", "sss_strength"):
        out[k] = float(np.clip(out[k], 0.0, 1.0))
    return out


def sheen_field_map(rp: ResolvedProfile, size: int) -> np.ndarray:
    """sheen_distribution：绒面光泽的空间分布权重。"""
    srf = rp.get("surface") or {}
    dist = (srf.get("sheen_distribution") or "uniform").strip()
    if dist == "base":
        v = np.linspace(1.0, 0.0, size)[:, None]
        return np.broadcast_to(v, (size, size)).astype(np.float32)
    if dist == "margin":
        v = np.linspace(1.0, 0.0, size)[:, None]
        u = np.linspace(1.0, 0.0, size)[None, :]
        return np.minimum(v, u).astype(np.float32)
    return np.ones((size, size), dtype=np.float32)


# ============================================================
# L7 SSS 通道
# ============================================================

def build_sss(rp: ResolvedProfile, size: int, mask: np.ndarray) -> np.ndarray:
    """SSS / Translucency 通道。"""
    m = material_params(rp)
    c = rp.get("color") or {}

    tint = m.get("sss_tint") or _hsl(c.get("translucent_tint"))
    if tint is None:
        base = _hsl(c.get("base_color")) or (0.0, 0.0, 0.8)   # 结构常数：缺色时中性浅灰
        tint = (base[0], base[1] * 0.5, min(1.0, base[2] + 0.25))   # 算法系数：SSS 色偏亮偏淡

    d = _edge_dist(mask)
    edge = np.clip(1.0 - d, 0.0, 1.0) ** max(1e-3, m["sss_edge_exponent"])
    g = np.clip(edge * m["sss_edge_gain"], 0.0, 1.0)
    total = np.clip(m["sss_strength"] * g + m["translucency"] * 0.5 * mask, 0.0, 1.0)
    # 乘以 sheen/gloss 分布（薄处更透）
    total = total * sheen_field_map(rp, size)

    return (total[..., None] * np.broadcast_to(hsl_to_rgb(*tint), (size, size, 3))).astype(np.float32)


# ============================================================
# G 形变 2D 降级
# ============================================================

def apply_edge_wave_2d(mask: np.ndarray, rp: ResolvedProfile) -> np.ndarray:
    """edge_wave_2d：2D 专有的边缘起伏（docs/10 §5.2）。"""
    df = rp.get("deformation") or {}
    raw = df.get("edge_wave_2d")
    amp = fv(df, "deformation", "edge_wave_2d") if raw is not None else 0.0
    if amp <= 0:
        return mask
    size = mask.shape[0]
    meta = rp.get("meta") or {}
    seed = derive_seed(int(meta.get("global_seed") or 0), "deformation.edge_wave")
    wave = (noise2d((size, size), 6.0, seed) - 0.5) * 2.0   # 算法系数：边缘起伏低频
    edge = np.clip(1.0 - np.abs(mask - 0.5) * 2.0, 0.0, 1.0)
    return np.clip(mask + wave * amp * edge * 1.2, 0.0, 1.0).astype(np.float32)
