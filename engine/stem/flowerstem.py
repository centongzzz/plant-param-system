# -*- coding: utf-8 -*-
"""花茎段（flower stem segment）· docs/116。

**为什么要有这个对象**：菊科的头状花序**没有花梗** —— 花直接坐在茎顶。
所以"花下面那截柄"不是花柄，而是**茎的最上段**。它必须能：

1. **弯曲**（`bend_deg`）：垂头 / 倾头是茎的姿态，不是花被硬掰出来的；
2. **膨大成花托**（`diameter_ratio_tip`）：花盘与茎之间不留台阶；
3. **决定是否着生花盘**（`bear_capitulum`）："这段长不长头"属于茎的语义；
4. **区分同株不同枝**（`bearing_mode` / `bearing_branch_orders`）：
   有的枝顶长花盘、有的枝只长叶。

本模块只提供**几何与选择**；装配层（`tools/web_preview_server.py`）负责
把花盘摆到花茎段的先端。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

try:
    from ..flower._defaults import _d
except ImportError:                                   # pragma: no cover
    from engine.flower._defaults import _d

from ..flower.organs import OrganMesh

__all__ = ["FlowerStemParams", "select_bearing_stations", "build_flower_stem",
           "flower_stem_frame", "flower_stem_active", "flower_stem_segment",
           "FLOWER_BEARING_MODES"]

# 词表取值集合（单一真源 = schemas/enums/flower_bearing.json）
def _enum_values(enum_id: str) -> tuple:
    import io as _io
    import json as _json
    from pathlib import Path
    p = (Path(__file__).resolve().parent.parent.parent
         / "schemas" / "enums" / (enum_id + ".json"))
    d = _json.load(_io.open(p, encoding="utf-8"))
    return tuple(v["value"] for v in d.get("values", []) if isinstance(v, dict))


FLOWER_BEARING_MODES = _enum_values("flower_bearing")


@dataclass
class FlowerStemParams:
    """镜像 `schemas/stem.schema.json#properties/flower_stem`（docs/116 §1.1）。"""

    enabled: bool = bool(_d("stem.flower_stem.enabled"))
    length_ratio: float = float(_d("stem.flower_stem.length_ratio"))
    bend_deg: float = float(_d("stem.flower_stem.bend_deg"))
    bend_direction_deg: float = float(_d("stem.flower_stem.bend_direction_deg"))
    diameter_ratio_base: float = float(_d("stem.flower_stem.diameter_ratio_base"))
    diameter_ratio_tip: float = float(_d("stem.flower_stem.diameter_ratio_tip"))
    bear_capitulum: bool = bool(_d("stem.flower_stem.bear_capitulum"))
    bearing_mode: str = str(_d("stem.flower_stem.bearing_mode"))
    bearing_ratio: float = float(_d("stem.flower_stem.bearing_ratio"))
    bearing_nodes: tuple = tuple(_d("stem.flower_stem.bearing_nodes") or ())
    bearing_branch_orders: tuple = tuple(
        _d("stem.flower_stem.bearing_branch_orders") or ())


# ------------------------------------------------------------------ 选站

def select_bearing_stations(stations, p: FlowerStemParams, seed: int = 0):
    """挑出**着生花盘**的站（docs/116 §1.2）。

    纯函数：同样的 `(stations, p, seed)` 必得同样的结果（C-09）。
    随机只发生在 `ratio` 模式，且用**子种子** `flower_stem.bearing`（L4：
    随机只在装配层）。
    """
    if not p.bear_capitulum:
        return []
    mode = str(p.bearing_mode)
    if mode == "none":
        return []
    st = list(stations)
    orders = tuple(int(o) for o in (p.bearing_branch_orders or ()))
    if orders:
        st = [s for s in st if int(s.get("order", 0)) in orders]
    if not st:
        return []
    n = len(st)
    if mode == "all":
        return st
    if mode == "list":
        want = set(int(i) for i in (p.bearing_nodes or ()))
        return [s for i, s in enumerate(st) if i in want]
    if mode == "alternating":
        return st[::2]
    if mode == "apex":
        # 只取轴的最顶端站（u=1）：顶生头状花序（向日葵）
        ap = [s_ for s_ in st
              if float(s_.get("u", 0.0)) >= 1.0 - 1e-9]
        return ap if ap else st[-1:]
    ratio = float(p.bearing_ratio)
    if mode == "top":
        # 顶部**轴向比例**：u ≥ 1 - ratio 的站（ratio 是轴长比例，不是站数比例）
        us = [float(s_.get("u", 0.0)) for s_ in st]
        cut = 1.0 - ratio
        sel = [s_ for s_, u in zip(st, us) if u >= cut - 1e-12]
        if not sel:
            sel = [st[-1]]
        return sel
    if mode == "ratio":
        k = int(round(ratio * n))
        if k <= 0:
            return []
        if k >= n:
            return st
        rs = np.random.default_rng([int(seed), 0xF10E])   # 子种子：flower_stem.bearing
        pick = sorted(int(i) for i in rs.choice(n, size=k, replace=False))
        return [st[i] for i in pick]
    return st


# ------------------------------------------------------------------ 几何

def flower_stem_frame(station, p: FlowerStemParams):
    """由着生站 + 花茎段参数求圆弧的 (d1 弯曲方位, d2 起始切向)。

    d1 = 弯曲方向（垂直于切向），d2 = 切向在垂直于 d1 平面内的分量（起始方向）。
    """
    t0 = np.asarray(station.get("tangent", (0.0, 1.0, 0.0)), np.float64)
    n0 = float(np.linalg.norm(t0))
    t0 = t0 / n0 if n0 > 1e-12 else np.array([0.0, 1.0, 0.0])
    U = np.asarray(station.get("U", (1.0, 0.0, 0.0)), np.float64)
    V = np.asarray(station.get("V", (0.0, 0.0, 1.0)), np.float64)
    phi = np.deg2rad(float(p.bend_direction_deg))
    d1 = np.cos(phi) * U + np.sin(phi) * V
    d1 = d1 - t0 * float(np.dot(d1, t0))
    n1 = float(np.linalg.norm(d1))
    d1 = d1 / n1 if n1 > 1e-12 else np.array([1.0, 0.0, 0.0])
    d2 = t0 - d1 * float(np.dot(t0, d1))
    n2 = float(np.linalg.norm(d2))
    d2 = d2 / n2 if n2 > 1e-12 else t0
    return d1, d2, t0


def build_flower_stem(station, p: FlowerStemParams, length_mm: float,
                      radius_base_mm: float, radius_tip_mm: float,
                      color_rgb, segments: int = None, radial: int = None):
    """沿**圆弧**扫掠的锥管 = 花茎段。

    返回 `(OrganMesh, tip_point, tip_tangent)`；`tip_tangent` 用于给花盘定向
    （花盘轴 = 花茎段先端切线 ⇒ 弯多少，花就低多少头）。
    """
    seg_n = int(segments if segments is not None else _d("stem.flower_stem.segments"))
    rad_n = int(radial if radial is not None else _d("stem.flower_stem.radial_segments"))
    L = float(length_mm)
    beta = np.deg2rad(float(p.bend_deg))
    base = np.asarray(station.get("position", (0.0, 0.0, 0.0)), np.float64)
    d1, d2, t0 = flower_stem_frame(station, p)

    ts = np.linspace(0.0, 1.0, max(2, seg_n + 1))
    if abs(beta) < 1e-6:                       # 直立：直线
        centers = base[None, :] + (L * ts)[:, None] * d2[None, :]
        tangents = np.repeat(d2[None, :], len(ts), axis=0)
    else:
        R_arc = L / beta
        ang = beta * ts
        centers = (base[None, :]
                   + R_arc * (np.sin(ang)[:, None] * d1[None, :]
                              + (1.0 - np.cos(ang))[:, None] * d2[None, :]))
        tangents = (np.cos(ang)[:, None] * d2[None, :]
                    + np.sin(ang)[:, None] * d1[None, :])

    # 平行移动标架（避免扭转翻转）
    U0 = np.asarray(station.get("U", (1.0, 0.0, 0.0)), np.float64)
    n = U0 - tangents[0] * float(np.dot(U0, tangents[0]))
    nn = float(np.linalg.norm(n))
    n = n / nn if nn > 1e-12 else np.array([1.0, 0.0, 0.0])
    normals = [n]
    for i in range(1, len(ts)):
        a, b = tangents[i - 1], tangents[i]
        v = np.cross(a, b)
        s = float(np.linalg.norm(v))
        c = float(np.dot(a, b))
        if s > 1e-9:
            vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [v[1], -v[0], 0]])
            rot = np.eye(3) + vx + vx @ vx * ((1.0 - c) / (s * s))
        else:
            rot = np.eye(3)
        n = rot @ n
        n = n - tangents[i] * float(np.dot(n, tangents[i]))
        ln = float(np.linalg.norm(n))
        n = n / ln if ln > 1e-12 else n
        normals.append(n)
    normals = np.asarray(normals)

    radii = np.linspace(float(radius_base_mm), float(radius_tip_mm), len(ts))
    theta = np.linspace(0.0, 2.0 * np.pi, rad_n, endpoint=False)
    pos = []
    for i in range(len(ts)):
        b = np.cross(tangents[i], normals[i])
        ring = (centers[i][None, :]
                + radii[i] * (np.cos(theta)[:, None] * normals[i][None, :]
                              + np.sin(theta)[:, None] * b[None, :]))
        pos.append(ring)
    pos = np.concatenate(pos, axis=0)

    faces = []
    for i in range(len(ts) - 1):
        for k in range(rad_n):
            k2 = (k + 1) % rad_n
            a0 = i * rad_n + k
            b0 = (i + 1) * rad_n + k
            faces.append([a0, b0, ((i + 1) * rad_n + k2)])
            faces.append([a0, ((i + 1) * rad_n + k2), (i * rad_n + k2)])
    faces = np.asarray(faces, np.int32)

    nrm = np.zeros_like(pos)
    for f in faces:
        p0, p1, p2 = pos[f[0]], pos[f[1]], pos[f[2]]
        nv = np.cross(p1 - p0, p2 - p0)
        lnn = float(np.linalg.norm(nv))
        if lnn > 1e-12:
            nv = nv / lnn
        for vi in f:
            nrm[vi] += nv
    ln = np.linalg.norm(nrm, axis=1, keepdims=True)
    nrm = nrm / np.maximum(ln, 1e-12)

    col = np.asarray(color_rgb, np.float64).reshape(1, 3)
    albedo = np.tile(col, (len(pos), 1))
    mesh = OrganMesh(pos, faces, nrm, albedo, kind="flower_stem")
    return mesh, centers[-1].copy(), tangents[-1].copy()


# ------------------------------------------------------------------ 装配侧入口

def flower_stem_active(stem_params) -> bool:
    """该茎是否走**花茎段路径**（`enabled` 开关，docs/116）。

    false ⇒ 花盘直接坐在着生点（旧路径，既有预设产物不变）。
    """
    fs = getattr(stem_params, "flower_stem", None)
    return bool(fs is not None and fs.enabled)


def flower_stem_segment(station, stem_params, p: FlowerStemParams, color,
                        length_mm=None, radius_base_mm=None, radius_tip_mm=None):
    """在**着生站**上长一段花茎段（引擎侧算长度与半径）。

    长度 = `length_ratio × stem.ref_length_mm`；
    半径 = 站上的**主茎局部半径** × `diameter_ratio_base/tip`
    ⇒ 花茎段与主茎**共用半径基准**，不会各长各的（这正是"叶柄与茎没有共用半径"的修法）。

    返回 `(mesh, tip_point, tip_tangent)`。
    """
    length = (float(length_mm) if length_mm is not None
              else float(p.length_ratio) * float(stem_params.ref_length_mm))
    r_stem = float(station.get("radius", 0.0))
    r0 = (float(radius_base_mm) if radius_base_mm is not None
          else r_stem * float(p.diameter_ratio_base))
    r1 = (float(radius_tip_mm) if radius_tip_mm is not None
          else r_stem * float(p.diameter_ratio_tip))
    return build_flower_stem(station, p, length, r0, r1, color)
