#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**方片叶片（quad / billboard）几何**：可选叶工作流，与 3D 网格叶并行。

为什么有它：3D 叶网格每片 60+ 顶点、且**做不出**扇形叉状脉这类"薄片细节"
（脉只在 2D 贴图里画，见 docs/158 P-02）。真实感很多来自贴图分辨率而非几何，
所以提供第二条路：**一张 α-cutout 方片**放进同一套装配（同样的站/朝向/尺度）。

局部坐标约定（与 `engine/leaf/lamina.py` 一致，装配层不用改）：
    · 原点 (0,0,0)   = **叶柄附着点** = 贴图底边中点
    · +Y             = 叶长方向（叶尖在 y = leaf_length_mm）
    · +Z             = 叶面法线（正反面由材质双面渲染）
    · ±X             = 叶宽方向

贴图约定（见 tools/plant_leaf_quad.py 输出 meta）：
    UV(0,0)=底左、UV(1,0)=底右、UV(1,1)=顶右、UV(0,1)=顶左
    ⇒ 贴图底边压在 y=0（叶柄末端），贴图顶边压在 y=leaf_length_mm（叶尖）

模式：
    cross=True  —— 两片正交（"X"形），静态资产用：任何角度看都有面积
    fold_deg>0  —— 沿中脉对折（V 形），给平片一点体积，避免"纸片反光"
"""
from __future__ import annotations

import json
import os

import numpy as np

from engine.flower.organs import OrganMesh

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_DFLT_ASPECT = 1.2          # 贴图高/宽 的兜底（无 meta 时）  # 结构常数：缺 meta 时的贴图高宽比兜底（无 meta 的退化情形，非观感调参）


def load_tex_meta(png_path: str) -> dict:
    """读贴图旁的 `.meta.json`（由 tools/plant_leaf_quad.py 生成）；缺则给保守默认。"""
    p = png_path if os.path.isabs(png_path) else os.path.join(ROOT, png_path)
    mp = os.path.splitext(p)[0] + ".meta.json"
    meta = {}
    if os.path.exists(mp):
        try:
            with open(mp, encoding="utf-8") as fh:
                meta = json.load(fh)
        except Exception:
            meta = {}
    # **能不能信任 aspect**（docs/238 G-02）：setdefault 会在 meta 里凭空长出
    # aspect_h_over_w（默认 1.2），调用方就分不清「贴图真的写着比例」还是「兜底值」。
    # 用标记键把这件事记下来，宽度口径才有唯一答案。
    meta["_has_aspect"] = "aspect_h_over_w" in meta and float(
        meta.get("aspect_h_over_w") or 0.0) > 0.0
    meta.setdefault("aspect_h_over_w", _DFLT_ASPECT)
    meta["png"] = p
    meta["meta"] = mp if os.path.exists(mp) else None
    return meta


def _face_normals(P, F):
    """按面累加求顶点法线（面积加权）。

    折叠/多平面方片的法线**不能**继续用平片的 +Z（docs/238 G-01）：
    折 20° 的两半各偏 10°，顶点法线却全指向 +Z ⇒ 左半边拿背光项照成死黑，
    脊线处又没有明暗过渡（一眼看出来是纸片贴了个假法线）。
    """
    P = np.asarray(P, np.float64)
    F = np.asarray(F, np.int32)
    N = np.zeros_like(P)
    a = P[F[:, 0]]; b = P[F[:, 1]]; c = P[F[:, 2]]
    fn = np.cross(b - a, c - a)          # 未归一 ⇒ 天然按面积加权
    for k in range(3):
        np.add.at(N, F[:, k], fn)
    ln = np.linalg.norm(N, axis=1, keepdims=True)
    good = ln[:, 0] > 1e-12
    N[good] /= ln[good]
    N[~good] = np.array([0.0, 0.0, 1.0])
    return N.astype(np.float32)


def _quad_verts(w2, L, z=0.0, fold_deg=0.0):
    """一片方片的 4 个角（fold>0 时中间加脊：返回 6 点 4 面）。"""
    if fold_deg <= 1e-9:
        P = np.array([[-w2, 0.0, z], [w2, 0.0, z], [w2, L, z], [-w2, L, z]], np.float64)
        F = np.array([[0, 1, 2], [0, 2, 3]], np.int32)
        return P, F
    # 折叠：左右两半各绕中脉(+Y)转 ±fold/2 ⇒ 形成 V 形脊
    th = np.radians(float(fold_deg)) * 0.5
    xs = w2 * np.cos(th)
    zs = z + np.sign(-1.0) * 0.0     # 脊在 z=0
    rise = w2 * np.sin(th)
    P = np.array([
        [-w2 * np.cos(th) + 0.0, 0.0, -rise],   # 底左
        [0.0, 0.0, 0.0],                        # 底中（脊）
        [w2 * np.cos(th), 0.0, -rise],          # 底右
        [-w2 * np.cos(th), L, -rise],           # 顶左
        [0.0, L, 0.0],                          # 顶中
        [w2 * np.cos(th), L, -rise],            # 顶右
    ], np.float64)
    F = np.array([[0, 1, 4], [0, 4, 3], [1, 2, 5], [1, 5, 4]], np.int32)
    return P, F


def build_leaf_quad(length_mm: float, aspect_h_over_w: float = _DFLT_ASPECT,
                    width_mm: float = None, cross: bool = False, planes: int = 1,
                    fold_deg: float = 0.0, tex: str = "") -> OrganMesh:
    """构造方片叶模板（局部坐标，未装配）。

    length_mm        叶长（含贴图里的叶柄长度，与贴图一致：底边=叶柄末端）
    aspect_h_over_w  贴图高/宽；给了 width_mm 时以 width 为准
    cross            是否加第二片正交方片（静态资产建议 True）
    fold_deg         沿中脉对折角（0=纯平）
    """
    L = float(length_mm)
    if L <= 0:
        raise ValueError("leaf_length 必须 > 0")
    aspect = float(aspect_h_over_w) if aspect_h_over_w else _DFLT_ASPECT
    w = float(width_mm) if width_mm else L / max(aspect, 1e-6)
    w2 = w * 0.5

    P1, F1 = _quad_verts(w2, L, fold_deg=fold_deg)
    n1 = len(P1)
    uvs1 = np.array([[0.0, 0.0], [0.5, 0.0], [1.0, 0.0],
                     [0.0, 1.0], [0.5, 1.0], [1.0, 1.0]], np.float64)
    if n1 == 4:
        uvs1 = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], np.float64)
    P, F, UV = P1, F1, uvs1
    # 折叠时有真实脊线 ⇒ 法线按面算；纯平片保持精确 +Z（避免数值噪声）
    N1 = (_face_normals(P1, F1) if fold_deg > 1e-9
          else np.tile(np.array([0.0, 0.0, 1.0], np.float32), (len(P1), 1)))
    N = N1
    if cross:
        # **多平面"星形"片**（绕 +Y 每 180/planes 度一片）：静态资产从任何角度看都有叶片面积。
        # 2 片是"X"形；3 片（默认）在密冠里更不容易出现"细线/珠子"观感
        nplanes = max(2, int(planes))
        for k in range(1, nplanes):
            ang = np.pi * k / nplanes
            ca, sa = np.cos(ang), np.sin(ang)
            Pk = P1.copy()
            x = P1[:, 0] * ca + P1[:, 2] * sa
            z = -P1[:, 0] * sa + P1[:, 2] * ca
            Pk[:, 0], Pk[:, 2] = x, z
            Fk = F1 + k * n1
            # **法线随方片一起转**（否则第 2/3 片仍带 +Z 法线 ⇒ 背光/发黑）
            Nk = N1.copy()
            nx = N1[:, 0] * ca + N1[:, 2] * sa
            nz = -N1[:, 0] * sa + N1[:, 2] * ca
            Nk[:, 0], Nk[:, 2] = nx, nz
            P = np.vstack([P, Pk]); F = np.vstack([F, Fk]); UV = np.vstack([UV, uvs1])
            N = np.vstack([N, Nk])

    n = len(P)
    normals = np.asarray(N, np.float32).reshape(n, 3)
    albedo = np.tile(np.array([0.85, 0.9, 0.85], np.float32), (n, 1))  # 结构常数：方片占位顶点色（quad 工作流由贴图 map_Kd 覆盖，仅作无贴图基色）
    m = OrganMesh(P, F, normals, albedo, kind="leaf_quad")
    m.uvs = UV
    m.leaf_quad = {"length_mm": L, "width_mm": w, "aspect_h_over_w": aspect,
                   "cross": bool(cross), "planes": int(planes) if cross else 1,
                   "fold_deg": float(fold_deg), "tex": tex}
    return m


def build_flower_quad(size_mm: float, aspect_h_over_w: float = 1.0,
                      tex: str = "", cross: bool = False) -> OrganMesh:
    """花方片（alpha cutout）：低模花，代替 3D 花朵网格。

    局部坐标与花网格一致：原点在花底部中心（花梗顶端），+Y 向上展开，
    正面法线 +Z；4 顶点 2 三角，UV 覆盖整张贴图。装配层复用花的 R/位置/scale。

    cross=True  ⇒ 第二片正交（X 形），任何角度看都有花面面积（静态资产用）；
    cross=False ⇒ 单片。
    """
    L = float(size_mm)
    if L <= 0:
        raise ValueError("flower size 必须 > 0")
    aspect = float(aspect_h_over_w) if aspect_h_over_w else 1.0
    w = L / max(aspect, 1e-6)
    w2 = w * 0.5
    P1 = np.array([[-w2, 0.0, 0.0], [w2, 0.0, 0.0],
                  [w2, L, 0.0], [-w2, L, 0.0]], np.float64)
    F1 = np.array([[0, 1, 2], [0, 2, 3]], np.int32)
    UV1 = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], np.float64)
    N1 = np.tile(np.array([0.0, 0.0, 1.0], np.float32), (4, 1))
    P, F, UV, N = P1, F1, UV1, N1
    if cross:
        ca, sa = np.cos(np.pi / 2), np.sin(np.pi / 2)
        Pk = P1.copy()
        Pk[:, 0] = P1[:, 0] * ca + P1[:, 2] * sa
        Pk[:, 2] = -P1[:, 0] * sa + P1[:, 2] * ca
        Fk = F1 + len(P1)
        Nk = N1.copy()
        Nk[:, 0] = N1[:, 0] * ca + N1[:, 2] * sa
        Nk[:, 2] = -N1[:, 0] * sa + N1[:, 2] * ca
        P = np.vstack([P, Pk]); F = np.vstack([F, Fk])
        UV = np.vstack([UV, UV1]); N = np.vstack([N, Nk])
    n = len(P)
    normals = np.asarray(N, np.float32).reshape(n, 3)
    albedo = np.tile(np.array([0.9, 0.7, 0.8], np.float32), (n, 1))  # 结构常数：花方片占位顶点色（quad 工作流由贴图 map_Kd 覆盖，仅作无贴图基色）
    m = OrganMesh(P, F, normals, albedo, kind="flower_quad")
    m.uvs = UV
    m.flower_quad = {"size_mm": L, "width_mm": w,
                     "aspect_h_over_w": aspect, "tex": tex, "cross": bool(cross)}
    return m


def build_pedicel_ribbon(pts, radii, color) -> OrganMesh:
    """花柄窄条带（低模）：沿弯柄折线，每环只取 2 顶点（±U·r），相邻环 2 三角。

    代替 8 边圆管 _tube(...,8)：保留花柄的下垂弯曲，但面数从 (n-1)×16 降到
    (n-1)×2。RMF 平行移动标架与 _tube 一致，弯曲不退化。双面渲染。
    """
    P = np.asarray(pts, np.float64)
    R = np.asarray(radii, np.float64)
    n = len(P)
    if n < 2:
        raise ValueError("pedicel ribbon 需要至少 2 点")
    # 切线
    T = np.zeros((n, 3))
    T[1:-1] = P[2:] - P[:-2]
    T[0] = P[1] - P[0]
    T[-1] = P[-1] - P[-2]
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-12)
    # RMF 标架 U
    U = np.zeros((n, 3))
    ref = np.zeros(3)
    ref[int(np.argmin(np.abs(T[0])))] = 1.0
    U[0] = np.cross(T[0], ref)
    U[0] /= max(np.linalg.norm(U[0]), 1e-12)
    for i in range(1, n):
        ax = np.cross(T[i - 1], T[i])
        sn = np.linalg.norm(ax)
        cs = float(np.clip(np.dot(T[i - 1], T[i]), -1.0, 1.0))
        if sn < 1e-9:
            U[i] = U[i - 1] if cs > 0 else -U[i - 1]
            continue
        ax /= sn
        ang = np.arctan2(sn, cs)
        u = U[i - 1]
        U[i] = (u * np.cos(ang) + np.cross(ax, u) * np.sin(ang)
                + ax * np.dot(ax, u) * (1 - np.cos(ang)))
        U[i] -= T[i] * np.dot(U[i], T[i])
        U[i] /= max(np.linalg.norm(U[i]), 1e-12)
    # 每环 2 顶点（左/右）
    pos = np.stack([P - U * R[:, None], P + U * R[:, None]], axis=1).reshape(-1, 3)
    # 条带平面法线 = V = cross(T,U)
    Vf = np.cross(T, U)
    nrm = np.tile(Vf[:, None, :], (1, 2, 1)).reshape(-1, 3).astype(np.float32)
    faces = []
    for i in range(n - 1):
        l0, r0 = 2 * i, 2 * i + 1
        l1, r1 = 2 * (i + 1), 2 * (i + 1) + 1
        faces.append([l0, r1, r0])
        faces.append([l0, l1, r1])
    F = np.array(faces, np.int32)
    col = np.tile(np.asarray(color, np.float32), (len(pos), 1))
    m = OrganMesh(pos, F, nrm, col, kind="pedicel_ribbon")
    return m


def build_leaf_quad_from_params(lp, tex_meta=None, width_mm=None) -> OrganMesh:
    """按 LeafParams 出方片（叶长取 ref_length_mm；宽由贴图宽高比或 lwr 反解）。

    **宽度只有一个口径**（docs/238 G-02）：
      · 贴图 meta 里**真的写了** aspect_h_over_w ⇒ 以贴图为准（卡必须和图画同比例，
        否则一片叶被横向拉长，纹理里的脉序全歪）；
      · 没写（`_has_aspect` 假）⇒ 用叶参数 length_width_ratio 反解，
        而不是悄悄拿兜底 1.2 当真实比例。
    """
    meta = tex_meta or load_tex_meta(str(getattr(lp, "quad_tex", "") or ""))
    L = float(getattr(lp, "ref_length_mm", 0.0) or 0.0)
    _src = "explicit"
    if width_mm is None:
        lwr = float(getattr(lp, "length_width_ratio", 0.0) or 0.0)
        if meta.get("_has_aspect"):
            _asp = float(meta.get("aspect_h_over_w") or _DFLT_ASPECT)
            width_mm = L / max(_asp, 1e-6)
            _src = "texture_aspect"
            # 两者都对时记一下差多少：差 >15% 说明贴图和叶参数不是一套，
            # 这时**保贴图**（不能把图画拉歪），但要让调用方看得见。
            _w_lwr = (L / lwr) if lwr > 0 else None
            if _w_lwr and abs(_w_lwr - width_mm) / max(width_mm, 1e-9) > 0.15:
                _src = "texture_aspect(lwr冲突 %.2f→%.2f)" % (_w_lwr, width_mm)
        elif lwr > 0:
            width_mm = L / lwr
            _src = "length_width_ratio"
    planes = int(getattr(lp, "quad_planes", 1) or 1)
    if bool(getattr(lp, "quad_cross", False)):
        planes = max(planes, 3)              # 兼容旧键 quad_cross=true
    planes = int(np.clip(planes, 1, 3))
    m = build_leaf_quad(L, meta.get("aspect_h_over_w", _DFLT_ASPECT),
                        width_mm=width_mm, cross=(planes > 1), planes=planes,
                        tex=str(getattr(lp, "quad_tex", "") or ""))
    if isinstance(getattr(m, "leaf_quad", None), dict):
        m.leaf_quad["width_source"] = _src
    return m
