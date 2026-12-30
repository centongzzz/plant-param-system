# -*- coding: utf-8 -*-
"""算法原语注册表：数据层的 primitive 名 -> 代码实现函数。

**这是「属性→代码」的执行层。**
数据（enums/*.json 的 value.algorithm）声明 primitive + 参数，本模块按名分发。

数学约定（关键，见 docs/82 §5.2）：
  轮廓不用「包络 × 端部系数」（端点已归零，乘什么都无效），
  而用**两侧独立幂函数**：
      w_left(t)  = (t / wp) ** p          t <= wp
      w_right(t) = ((1-t)/(1-wp)) ** q    t >  wp
  p 只影响基部侧，q 只影响先端侧，互不泄漏。
  apex 的 curvature 调制 q，base 的 curvature 调制 p。

未注册 primitive -> 抛错（fail-fast）。
"""
from __future__ import annotations

from typing import Any, Callable

import numpy as np

__all__ = ["PRIMITIVES", "dispatch"]

PRIMITIVES: dict[str, Callable[..., Any]] = {}


def _reg(name: str):
    def deco(fn):
        PRIMITIVES[name] = fn
        return fn
    return deco


# ---------- 工具 ----------

def _getp(params: dict, key: str, default):
    v = params.get(key, default)
    return default if v is None else v


def _curve_factor(curvature) -> float:
    """曲率 -> 幂指数因子。曲率大 = 收口快 = 指数大。"""
    c = 1.0 if curvature is None else float(curvature)
    return float(np.clip(c, 0.15, 4.0)) ** 0.9


# ---------- L0 轮廓 ----------

@_reg("width_envelope")
def width_envelope(t, params: dict) -> np.ndarray:
    """包络：**两侧独立幂函数**，峰值位置精确可控。

    为什么不用 Beta：Beta 的峰值 tpk=p/(p+q)，一旦让 base/apex 的曲率独立影响
    两侧收口速度，峰值就会被改写（实测 widest_point=0.60 变成 0.75）。
    改用分段形式：

        w(t) = (t / wp) ** p            t <= wp     ← 基部侧
        w(t) = ((1-t)/(1-wp)) ** q      t >  wp     ← 先端侧

    - 峰值**恒在 wp**（构造保证，与 p、q 无关）
    - p 只影响基部侧的收窄速度（base.curvature 驱动）
    - q 只影响先端侧的收窄速度（apex.curvature 驱动）
    这正是 docs/83 与实测需要的两个自由度。

    params:
      widest_point  峰值位置（t=0 基部，t=1 先端）
      exponent      饱满度（outline_shape）
      base_curve    基部收口因子
      apex_curve    先端收口因子
      flat_top      平截
    """
    wp = float(np.clip(_getp(params, "widest_point", 0.5), 0.08, 0.92))
    expo = float(_getp(params, "exponent", 1.0))
    bf = _curve_factor(_getp(params, "base_curve", 1.0))
    af = _curve_factor(_getp(params, "apex_curve", 1.0))
    flat = bool(_getp(params, "flat_top", False))

    # 饱满度 -> 基准指数（exponent 小 = 指数小 = 更饱满）
    base_exp = float(np.clip(1.0 + (max(expo, 0.35) - 0.7) * 2.0, 0.35, 4.0))
    p = float(np.clip(base_exp * bf, 0.06, 8.0))
    q = float(np.clip(base_exp * af, 0.06, 8.0))
    if flat:
        q = 0.10      # 算法系数：平截端先端不收口

    tt = np.clip(np.asarray(t, dtype=np.float64), 0.0, 1.0)
    left = np.power(np.clip(tt / wp, 0.0, 1.0), p)
    right = np.power(np.clip((1.0 - tt) / (1.0 - wp), 0.0, 1.0), q)
    w = np.where(tt <= wp, left, right)
    return np.clip(w, 0.0, 1.0)


@_reg("apex_shape")
def apex_shape(V, X, half_w, params: dict) -> np.ndarray:
    """先端局部特征（尾突 / 中央凹陷 / 齿 / 平截切边）。

    注意：整体收口速度由 width_envelope 的 q 指数控制，
    本原语只加「局部」形态，作用在 t>0.55 区域。
    """
    t = np.asarray(V, dtype=np.float64)
    w = np.maximum(np.asarray(half_w, dtype=np.float64), 1e-6)
    xn = np.asarray(X, dtype=np.float64) / w

    a = np.ones_like(t)

    # 尾突：先端保留一条细窄延长（叠加而非乘法，避免被归零吃掉）
    tail = float(_getp(params, "tail", 0.0))
    if tail > 0:
        # t 进入 0.88 之后，宽度不再掉到 0，而是保持 tail 比例的细条
        zone = np.clip((t - 0.88) / 0.12, 0.0, 1.0)
        a = np.maximum(a, tail * zone * 3.0)

    # 中央凹陷（倒心形/微凹）：顶端中线附近被挖掉
    indent = float(_getp(params, "indent", 0.0))
    if indent > 0:
        top = np.clip((t - 0.88) / 0.12, 0.0, 1.0)
        mid = np.exp(-(xn ** 2) / 0.08)
        a = a * (1.0 - indent * top * mid * 4.0)   # 算法系数：凹陷增益

    # 端部齿：t>0.85 区域沿横向的周期齿
    notches = int(_getp(params, "notches", 0) or 0)
    ndep = float(_getp(params, "notch_depth", 0.0))
    if notches > 0 and ndep > 0:
        zone = np.clip((t - 0.85) / 0.15, 0.0, 1.0)
        wave = 0.5 + 0.5 * np.cos(xn * np.pi * notches)
        a = a * (1.0 - ndep * zone * wave * 2.5)   # 算法系数：齿深增益

    # 平截：末 2% 硬切（保持宽度到 0.98）
    if params.get("flat_top"):
        a = a * np.where(t < 0.98, 1.0, np.clip((1.0 - t) / 0.02, 0.0, 1.0))

    return np.where(t > 0.5, np.clip(a, 0.0, 1.5), 1.0)


@_reg("base_shape")
def base_shape(V, X, half_w, params: dict) -> np.ndarray:
    """基部局部特征（爪 / 凹口 / 耳 / 偏斜）。

    整体收窄速度由 width_envelope 的 p 指数控制，
    本原语只加「局部」形态，作用在 t<0.45 区域。
    """
    t = np.asarray(V, dtype=np.float64)
    w = np.maximum(np.asarray(half_w, dtype=np.float64), 1e-6)
    xn = np.asarray(X, dtype=np.float64) / w

    b = np.ones_like(t)

    # 爪状：基部一段被显著收窄
    claw = float(_getp(params, "claw_ratio", 0.0))
    if claw > 0:
        cz = np.clip((claw - t) / max(claw, 1e-3), 0.0, 1.0)
        b = b * (1.0 - cz * 0.85)   # 算法系数：爪部收窄比例

    # 凹口（心形/箭形）：基部中线凹入
    nd = float(_getp(params, "notch_depth", 0.0))
    if nd > 0:
        kb = np.clip((0.30 - t) / 0.30, 0.0, 1.0)
        mid = np.exp(-(xn ** 2) / 0.10)
        b = b * (1.0 - nd * kb * mid * 2.5)   # 算法系数：基部凹口增益

    # 偏斜（oblique/hastate）：左右不等
    asym = float(_getp(params, "asymmetry", 0.0))
    if asym != 0.0:
        kb = np.clip((0.45 - t) / 0.45, 0.0, 1.0)
        side = np.where(xn < 0, 1.0 + asym * kb, 1.0 - asym * kb)
        b = b * np.clip(side, 0.2, 1.8)

    # 平底
    if params.get("flat_bottom"):
        b = b * np.where(t > 0.03, 1.0, np.clip(t / 0.03, 0.0, 1.0))

    return np.where(t < 0.5, np.clip(b, 0.0, 1.8), 1.0)


@_reg("margin_wave")
def margin_wave(t, params: dict) -> np.ndarray:
    """边缘齿/波位移。params: family, amplitude"""
    family = params.get("family", "sine")
    amp = float(_getp(params, "amplitude", 1.0))
    if family == "none" or amp <= 0:
        return np.zeros_like(np.asarray(t, dtype=np.float64))
    tt = np.asarray(t, dtype=np.float64)
    if family == "triangle":
        ph = (tt * 12.0) % 1.0   # 算法系数：三角波周期
        return amp * (2.0 * np.abs(ph - 0.5) - 0.5)   # 算法系数：三角波幅
    if family == "low_sine":
        return amp * np.sin(tt * 2.0 * np.pi * 3.0)
    if family == "mid_sine":
        return amp * np.sin(tt * 2.0 * np.pi * 5.0)   # 算法系数：中频
    if family == "high_sine":
        return amp * np.sin(tt * 2.0 * np.pi * 11.0)   # 算法系数：高频
    return amp * np.sin(tt * 2.0 * np.pi * 8.0)  # 算法系数：正弦缺省频率


# ---------- L3–L7 原语（配置对象，由 tex 层消费）----------

@_reg("vein_pattern")
def vein_pattern(params: dict) -> dict:
    return {"family": params.get("family", "radial"),
            "ray_count": int(_getp(params, "ray_count", 8)),
            "spread": float(_getp(params, "spread", 0.62)),
            "fade": params.get("fade", "apex")}


@_reg("vein_color")
def vein_color(params: dict) -> dict:
    return {"delta_l": float(_getp(params, "delta_l", 0.0))}


@_reg("micro_surface")
def micro_surface(params: dict) -> dict:
    return {"cell": params.get("cell", "smooth"),
            "freq_scale": float(_getp(params, "freq_scale", 1.0)),
            "amp_scale": float(_getp(params, "amp_scale", 1.0))}


@_reg("material_preset")
def material_preset(params: dict) -> dict:
    return {"roughness": float(_getp(params, "roughness", 0.5)),
            "clearcoat": float(_getp(params, "clearcoat", 0.0)),
            "sss": float(_getp(params, "sss", 0.0)),
            "sheen": float(_getp(params, "sheen", 0.0))}


@_reg("striation_field")
def striation_field(params: dict) -> dict:
    return {"direction": params.get("direction", "none"),
            "freq_scale": float(_getp(params, "freq_scale", 1.0))}


@_reg("trichome_layer")
def trichome_layer(params: dict) -> dict:
    return {"length_scale": float(_getp(params, "length_scale", 1.0)),
            "density_scale": float(_getp(params, "density_scale", 1.0)),
            "style": params.get("style", "simple")}


@_reg("sheen_field")
def sheen_field(params: dict) -> dict:
    return {"distribution": params.get("distribution", "uniform")}


@_reg("hue_constraint")
def hue_constraint(params: dict) -> dict:
    return {"h_min": float(_getp(params, "h_min", 0.0)),
            "h_max": float(_getp(params, "h_max", 360.0)),
            "force_desaturate": bool(params.get("force_desaturate", False))}


@_reg("gradient_field")
def gradient_field(params: dict) -> dict:
    return {"axis": params.get("axis", "none"),
            "mode": params.get("mode", "linear")}


@_reg("pattern_generator")
def pattern_generator(params: dict) -> dict:
    return {"kind": params.get("kind", "none"),
            "spacing_field": params.get("spacing_field", "uniform")}


@_reg("position_weight")
def position_weight(params: dict) -> dict:
    return {"t_min": float(_getp(params, "t_min", 0.0)),
            "t_max": float(_getp(params, "t_max", 1.0))}


@_reg("spot_mask")
def spot_mask(params: dict) -> dict:
    return {"aspect": float(_getp(params, "aspect", 1.0)),
            "jitter": float(_getp(params, "jitter", 0.0))}


@_reg("stripe_field")
def stripe_field(params: dict) -> dict:
    return {"angle_deg": float(_getp(params, "angle_deg", 0.0))}


@_reg("deform_2d")
def deform_2d(params: dict) -> dict:
    return {"degrade": params.get("degrade", "none"),
            "strength": float(_getp(params, "strength", 0.0))}


@_reg("micro_normal")
def micro_normal(params: dict, size: int, seed: int) -> np.ndarray:
    from ..rng import noise2d
    cell = params.get("cell", "smooth")
    freq = float(_getp(params, "frequency", 90.0))      # 算法系数：微观频率缺省
    amp = float(_getp(params, "amplitude", 0.3))      # 算法系数：微观振幅缺省
    if cell == "smooth" or amp <= 0:
        return np.zeros((size, size), dtype=np.float32)
    h = noise2d((size, size), max(1.0, freq), seed)
    return np.clip((h - 0.5) * amp + 0.5, 0.0, 1.0).astype(np.float32)


@_reg("identity")
def identity(*args, **kwargs):
    return None


def dispatch(name: str, *args, **kwargs):
    if name not in PRIMITIVES:
        raise KeyError("未注册 primitive: %r。已注册: %s" % (name, sorted(PRIMITIVES)))
    return PRIMITIVES[name](*args, **kwargs)


def lamina_half_profile(rp, n: int = 128) -> np.ndarray:
    """瓣片半宽剖面（归一化到画幅宽的比例），从基部(0)到先端(1)。

    单一事实来源：mesh 与 vein 都用它，保证「网格轮廓」与「脉的可达边界」一致。
    优先用档案里的实测 width_envelope，否则用枚举包络。
    """
    g = rp.get("geometry") or {}
    v = np.linspace(0.0, 1.0, n)

    we = g.get("width_envelope")
    if isinstance(we, (list, tuple)) and len(we) >= 2:
        return np.interp(v, np.linspace(0.0, 1.0, len(we)),
                         np.asarray(we, dtype=np.float64))

    from .algo_registry import registry
    reg = registry()
    env_p = reg.params("outline_shape", g.get("outline_shape") or "obovate")
    ap = reg.params("apex", g.get("apex") or "obtuse")
    bp = reg.params("base", g.get("base") or "rounded")
    wp = g.get("widest_point")
    wp = float(wp) if wp is not None else float(env_p.get("widest_point", 0.5))
    lwr = float(g.get("length_width_ratio") or 1.0)
    env = width_envelope(v, {
        "widest_point": wp,
        "exponent": float(env_p.get("exponent", 1.0)),
        "base_curve": bp.get("curvature", 1.0),
        "apex_curve": ap.get("curvature", 1.0),
    })
    return env * 0.5 / max(lwr, 1e-6)
