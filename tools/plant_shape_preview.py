#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""形态验证版快速预览：preset → 整树骨架 + 叶着生近似 → 一张 3/4 视角 PNG。

定位：只验证**整棵树的形态**（轮廓 / 株高冠幅 / 分枝层级与密度 / 叶团分布），
不建单片叶网格、不做花瓣、不焊接、不导出网格、不跑验收闸。用于调参前的高频反馈环。

用法:
    python3 tools/plant_shape_preview.py dengguo_tashan_b
    python3 tools/plant_shape_preview.py <preset> --out /tmp/x.png --az 28 --el 8
    python3 tools/plant_shape_preview.py <preset> --no-leaves   # 只看骨架

输出：默认写 exports/shots/shape_<preset>.png，并在 stdout 打一行 JSON（含分阶段毫秒）。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

t_proc = time.perf_counter()

import numpy as np
from PIL import Image, ImageDraw, ImageFont


# ───────────────────────── 轻量骨架模式（只在本进程内 monkeypatch，退出还原） ─────────────────────────
class _LightMesh:
    """给 stem 求解器用的最小网格占位：只带中心线 frame 与包围点，不带三角面/法线/顶点色。"""

    def __init__(self, positions=None, frame=None, n_theta=0, uu=None, radii=None, kind="stem"):
        self.positions = np.asarray(positions if positions is not None else np.zeros((0, 3)), np.float64)
        self.normals = None
        self.albedo = None
        self.flex = None
        self.faces = None
        self.kind = kind
        self._n_theta = int(n_theta)
        self._frame = frame
        self._u = uu
        self._uu = None
        self._radius = radii
        self._theta = None
        self._ext_ring = None
        self.n_verts = int(len(self.positions))


def _fast_sweep(pts, tang, radii, p, n_theta=36, uu=None, base_ring_pos=None):
    """替代 _sweep：不生成管网格，只算中心线 frame + 4 个径向极值点（供冠幅测量）。"""
    pts = np.asarray(pts, np.float64)
    tang = np.asarray(tang, np.float64)
    radii = np.asarray(radii, np.float64)
    n = len(pts)
    if uu is None:
        uu = np.linspace(0.0, 1.0, n)
    t = tang / np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-12)
    ref = np.zeros_like(t)
    ref[:, 2] = 1.0
    U = np.cross(t, ref)
    bad = np.linalg.norm(U, axis=1) < 1e-6
    if np.any(bad):
        r2 = np.zeros_like(t)
        r2[:, 0] = 1.0
        U[bad] = np.cross(t[bad], r2[bad])
    U /= np.maximum(np.linalg.norm(U, axis=1, keepdims=True), 1e-12)
    V = np.cross(t, U)
    pos = np.concatenate([
        pts + U * radii[:, None], pts - U * radii[:, None],
        pts + V * radii[:, None], pts - V * radii[:, None],
    ], axis=0)
    lm = _LightMesh(pos, (pts, t, U, V, radii), n_theta,
                    np.repeat(uu, 4), np.repeat(radii, 4))
    lm._uu = np.asarray(uu, np.float64)
    return lm, lm._frame


def _fake_weld_meshes_batch(parts, tol=1e-4):
    ps = []
    for p in parts:
        if p is None:
            continue
        arr = getattr(p, "positions", None)
        if arr is not None and len(arr):
            ps.append(np.asarray(arr, np.float64))
    pos = np.concatenate(ps, axis=0) if ps else np.zeros((0, 3))
    return _LightMesh(pos), {"skipped": True, "reason": "shape_preview"}


def _install_light_stem_mode():
    """把 engine.stem.stem 的重网格步骤临时换成轻量占位；返回 restore()。"""
    import engine.stem.stem as S
    import engine.flower.organs as O
    import engine.plant.flex as F

    saved = {
        "S._sweep": S._sweep,
        "S._adaptive_arc": S._adaptive_arc,
        "S._surface_displace": S._surface_displace,
        "S._vertex_channels": S._vertex_channels,
        "S._add_branch_collars": S._add_branch_collars,
        "S._strip_faces_inside_trunk": S._strip_faces_inside_trunk,
        "S._post_clean_stem": S._post_clean_stem,
        "S.merge": S.merge,
        "O.weld_meshes_batch": O.weld_meshes_batch,
        "F.flex_stem": F.flex_stem,
        "F.flex_at": F.flex_at,
        "F.flex_fixed": F.flex_fixed,
    }
    branch_cache = dict(getattr(S, "_BRANCH_CACHE", {}))

    S._sweep = _fast_sweep
    S._adaptive_arc = lambda *a, **k: None
    S._surface_displace = lambda m, p: m
    S._vertex_channels = lambda m, p: m
    S._add_branch_collars = lambda *a, **k: None
    S._strip_faces_inside_trunk = lambda m, *a, **k: m
    S._post_clean_stem = lambda res, p: res
    S.merge = lambda parts: _fake_weld_meshes_batch(parts)[0]
    O.weld_meshes_batch = _fake_weld_meshes_batch
    F.flex_stem = lambda m, *a, **k: m
    F.flex_at = lambda *a, **k: 0.0
    F.flex_fixed = lambda *a, **k: None

    def restore():
        S._sweep = saved["S._sweep"]
        S._adaptive_arc = saved["S._adaptive_arc"]
        S._surface_displace = saved["S._surface_displace"]
        S._vertex_channels = saved["S._vertex_channels"]
        S._add_branch_collars = saved["S._add_branch_collars"]
        S._strip_faces_inside_trunk = saved["S._strip_faces_inside_trunk"]
        S._post_clean_stem = saved["S._post_clean_stem"]
        S.merge = saved["S.merge"]
        O.weld_meshes_batch = saved["O.weld_meshes_batch"]
        F.flex_stem = saved["F.flex_stem"]
        F.flex_at = saved["F.flex_at"]
        F.flex_fixed = saved["F.flex_fixed"]
        # 别把轻量占位结果留进引擎级缓存（同进程后续若跑真实生成会读到假网格）
        try:
            S._BRANCH_CACHE.clear()
            S._BRANCH_CACHE.update(branch_cache)
        except Exception:
            pass

    return restore


# ───────────────────────── 参数加载与骨架求解 ─────────────────────────
def _load_params(preset_arg: str):
    import tools.web_preview_server as W
    name = os.path.basename(str(preset_arg).strip())
    if name.endswith(".json"):
        name = name[:-5]
    qs = W._load_preset({"preset": [name]})
    sp = W._apply_stem(W._section_qs(qs, "stem"))
    # 与 generate_plant 同口径的株高个体系数（默认 seed_variation 关时 = 1）
    try:
        hg = float(W._height_gain(qs))
        if abs(hg - 1.0) > 1e-9:
            from dataclasses import replace as _rp
            sp = _rp(sp, ref_length_mm=float(sp.ref_length_mm) * hg)
    except Exception:
        pass
    lp = W._apply_leaf(W._section_qs(qs, "leaf"))
    try:
        from engine.leaf.params import finalize_leaf_params
        finalize_leaf_params(lp)
    except Exception:
        pass
    return name, qs, sp, lp


def _build_light_skeleton(sp, max_total=None, max_calib_rounds=2):
    """复刻 build_branch_system 的冠形反解流程，但只出中心线骨架。

    R2 的 envelope+conical 场景里，反解目标是让冠/高贴近 0.62；轻量中心线骨架
    与真实管网格的实测冠/高现在基本一致（2026-12-22 裁掉二级枝反向拉长后，
    实测 real 0.5858 vs light 0.5849），因此直接用 raw 判定收敛，不再做缩放近似。
    """
    import engine.stem.stem as S

    mode = str(getattr(sp, "crown_mode", "legacy") or "legacy")
    env = S._build_crown_env(sp) if mode == "envelope" else None
    cf = str(getattr(sp, "crown_form", "") or "none")
    if bool(getattr(sp, "crown_profile", False)):
        prof = S._apply_crown_profile(sp, cf)
        if prof is not None and prof is not sp:
            sp = prof
            if mode == "envelope":
                env = S._build_crown_env(sp)
    else:
        sp = S._with_crown_form_taper(sp, cf)

    tgt, cf_name = S._crown_target(sp)
    if float(getattr(getattr(sp, "assembly", None), "limb_len_ratio", 0.0) or 0.0) > 0.0:
        tgt = None
    if max_total is None:
        max_total = int(getattr(getattr(sp, "assembly", None), "max_branches", 180) or 180)
    max_total = int(max_total)

    if tgt is None or float(tgt) <= 0.0:
        mesh, info = S._build_branch_system_once(sp, max_total, True, env=env)
        info.setdefault("crown_mode", mode)
        info["crown_calib"] = {"skipped": True, "reason": "no crown target / limb_len_ratio"}
        return sp, info, {"iter": 0, "skipped": True}

    tol = float(S._d("stem.coef.crown_ratio_tolerance"))
    damp = float(S._d("stem.coef.crown_calib_damping"))
    lmin = float(S._d("stem.coef.crown_lratio_min"))
    lmax = float(S._d("stem.coef.crown_lratio_max"))
    lr = float(S._eff_branch_length_ratio(sp))
    trace = []
    p_final = sp
    info = None
    raw = 0.0
    lr_used = lr
    converged = False
    for it in range(max(1, int(max_calib_rounds))):
        lr_used = lr
        p_i = S._with_branch_length_ratio(sp, lr)
        mesh, info = S._build_branch_system_once(p_i, max_total, True, env=env)
        raw = float(S._measured_crown_ratio(mesh))
        trace.append({"iter": it, "branch_length_ratio": round(lr, 4),
                      "measured": round(raw, 4)})
        p_final = p_i
        if abs(raw - float(tgt)) <= tol * float(tgt):
            converged = True
            break
        nxt = lr * (float(tgt) / max(raw, 1e-9)) ** damp
        nxt = float(min(max(nxt, lmin), lmax))
        if abs(nxt - lr) < 1e-4:
            break
        lr = nxt
    info["crown_mode"] = mode
    info["crown_calib"] = {
        "target": float(tgt), "measured": raw,
        "crown_form": cf_name, "branch_length_ratio": round(float(lr_used), 4),
        "iter": len(trace) - 1, "converged": bool(converged),
        "trace": trace, "preview_approx": True,
    }
    return p_final, info, info["crown_calib"]


def _collect_branch_frames(info):
    out = []
    for rec in (info.get("branch_meshes") or []):
        mesh = rec.get("mesh")
        frame = getattr(mesh, "_frame", None) if mesh is not None else None
        if frame is None:
            spine = rec.get("spine")
            _spos = spine.get("pos") if isinstance(spine, dict) else None
            if _spos is not None and len(_spos) >= 2:
                pts = np.asarray(_spos, np.float64)
                tan = np.asarray(spine["tangent"], np.float64)
                radii = np.full(len(pts), 1.5, np.float64)
                out.append({"order": int(rec.get("order", 1) or 1),
                            "pts": pts, "tang": tan, "radii": radii,
                            "is_leader": bool(rec.get("is_leader")),
                            "kind": rec.get("kind", "branch")})
            continue
        pts = np.asarray(frame[0], np.float64)
        tan = np.asarray(frame[1], np.float64)
        radii = np.asarray(frame[4], np.float64) if len(frame) > 4 else np.ones(len(pts))
        if len(pts) < 2:
            continue
        out.append({"order": int(rec.get("order", 1) or 1),
                    "pts": pts, "tang": tan, "radii": radii,
                    "is_leader": bool(rec.get("is_leader")),
                    "kind": rec.get("kind", "branch")})
    return out


# ───────────────────────── 叶站近似采样（不跑 leaf_placements） ─────────────────────────
def _station_frame(t):
    t = t / np.maximum(np.linalg.norm(t, axis=-1, keepdims=True), 1e-12)
    ref = np.zeros_like(t)
    ref[..., 2] = 1.0
    U = np.cross(t, ref)
    bad = np.linalg.norm(U, axis=-1, keepdims=True) < 1e-6
    if np.any(bad):
        ref2 = np.zeros_like(t)
        ref2[..., 0] = 1.0
        U = np.where(bad, np.cross(t, ref2), U)
    U = U / np.maximum(np.linalg.norm(U, axis=-1, keepdims=True), 1e-12)
    V = np.cross(t, U)
    return U, V


def _sample_stations_along(pts, tang, radii, s0, s1, spacing, min_st, max_st):
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    arc = np.concatenate([[0.0], np.cumsum(seg)])
    L = float(arc[-1])
    if L <= 1e-9:
        return None
    n = int(round((s1 - s0) / max(spacing, 1e-6)))
    n = int(np.clip(n, int(min_st), int(max_st)))
    if n <= 0:
        return None
    ss = np.linspace(float(s0), float(s1), n, dtype=np.float64)
    idx = np.searchsorted(arc, ss, side="left")
    idx = np.clip(idx, 1, len(arc) - 1)
    denom = np.maximum(arc[idx] - arc[idx - 1], 1e-9)
    w = ((ss - arc[idx - 1]) / denom)[:, None]
    p = pts[idx - 1] * (1.0 - w) + pts[idx] * w
    tg = tang[idx - 1] * (1.0 - w) + tang[idx] * w
    tg = tg / np.maximum(np.linalg.norm(tg, axis=1, keepdims=True), 1e-12)
    r = radii[idx - 1] * (1.0 - w[:, 0]) + radii[idx] * w[:, 0]
    return p, tg, r


def _collect_leaf_stations(sp, lp, trunk_frame, branches):
    from engine.geom.defaults import canon

    asm = getattr(sp, "assembly", None)
    min_st = int(canon("stem", "coef.branch_leaf_min_stations"))
    max_st = int(canon("stem", "coef.branch_leaf_max_stations"))
    start_f = float(canon("stem", "coef.branch_leaf_start_frac"))
    end_f = float(canon("stem", "coef.branch_leaf_end_frac"))
    gain = float(canon("stem", "coef.branch_leaf_spacing_gain"))
    a_max = int(getattr(asm, "leaf_max_stations", 0) or 0)
    if a_max > 0:
        max_st = a_max
    a_end = float(getattr(asm, "leaf_end_frac", 0.0) or 0.0)
    if a_end > 0.0:
        end_f = float(np.clip(a_end, start_f + 1e-3, 1.0))
    density = float(getattr(asm, "leaf_density_per_length", 0.0) or 0.0)
    if density > 0.0:
        base_spacing = 1000.0 / density
    else:
        base_spacing = max(float(sp.internode_length) * float(sp.ref_length_mm) * max(gain, 1e-6), 1e-6)
        lsp = float(getattr(asm, "leaf_spacing_mm", 0.0) or 0.0)
        if lsp > 0.0:
            base_spacing = lsp
    min_order = int(getattr(asm, "leaf_min_order", 0) or 0)

    P, T, R = [], [], []

    # 主干叶站：与 hosts.host_stations 同规则（leaf_spacing_mm>0 用弧长插值，否则节点位）
    if float(getattr(asm, "leaf_trunk_keep", 1.0) or 0.0) > 0.5:
        t_pts, t_tang, t_rad = (np.asarray(trunk_frame[0], np.float64),
                                np.asarray(trunk_frame[1], np.float64),
                                np.asarray(trunk_frame[4], np.float64))
        if len(t_pts) >= 2:
            seg = np.linalg.norm(np.diff(t_pts, axis=0), axis=1)
            arc = np.concatenate([[0.0], np.cumsum(seg)])
            tot = max(float(arc[-1]), 1e-9)
            lsp = float(getattr(asm, "leaf_spacing_mm", 0.0) or 0.0)
            if lsp > 0.0:
                u0 = float(getattr(asm, "start_ratio", 0.0) or 0.0)
                u1 = float(np.clip(a_end if a_end > 0 else 0.95, u0 + 1e-3, 1.0))
                res = _sample_stations_along(t_pts, t_tang, t_rad, u0 * tot, u1 * tot,
                                             lsp, 2, 5000)
                if res is not None:
                    P.append(res[0]); T.append(res[1]); R.append(res[2])
            else:
                try:
                    from engine.stem.stem import _node_positions
                    nodes = np.asarray(_node_positions(sp), np.float64)
                    sr = float(getattr(asm, "start_ratio", 0.0) or 0.0)
                    nodes = np.array([u for u in nodes if (u < 1.0 - 1e-9 and u >= sr
                                                           and (a_end <= 0 or u <= a_end))])
                    if len(nodes):
                        idx = np.searchsorted(arc, nodes * tot)
                        idx = np.clip(idx, 1, len(arc) - 1)
                        denom = np.maximum(arc[idx] - arc[idx - 1], 1e-9)
                        w = ((nodes * tot - arc[idx - 1]) / denom)[:, None]
                        p = t_pts[idx - 1] * (1.0 - w) + t_pts[idx] * w
                        tg = t_tang[idx - 1] * (1.0 - w) + t_tang[idx] * w
                        tg /= np.maximum(np.linalg.norm(tg, axis=1, keepdims=True), 1e-12)
                        rr = t_rad[idx - 1] * (1.0 - w[:, 0]) + t_rad[idx] * w[:, 0]
                        P.append(p); T.append(tg); R.append(rr)
                except Exception:
                    pass

    # 侧枝叶站：逐枝按弧长等距布站（与 hosts.host_stations 同一公式）
    whip_sp = float(getattr(asm, "whip_leaf_spacing_mm", 0.0) or 0.0)
    for b in branches:
        if int(b["order"]) < min_order:
            continue
        pts, tang, radii = b["pts"], b["tang"], b["radii"]
        seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        L = float(np.sum(seg))
        if L <= 1e-6:
            continue
        spacing = whip_sp if (b.get("is_leader") and whip_sp > 0.0) else base_spacing
        res = _sample_stations_along(pts, tang, radii, start_f * L, end_f * L,
                                     spacing, min_st, max_st)
        if res is None:
            continue
        P.append(res[0]); T.append(res[1]); R.append(res[2])

    if not P:
        return (np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0,)))
    return (np.concatenate(P, 0), np.concatenate(T, 0), np.concatenate(R, 0))


# ───────────────────────── 3/4 视角栅格化 ─────────────────────────
def _render_shape(branches, trunk_frame, stations, leaf_info, preset_name, out_path,
                  width=900, height=1100, az_deg=28.0, el_deg=8.0, ssaa=2,
                  max_leaf_cards=8000, draw_leaves=True, leaf_style="blade"):
    bg = (236, 236, 236)            # 整树预览：中性灰 #ececec
    W, H = int(width * ssaa), int(height * ssaa)

    # 汇总几何包围盒
    all_pts = [np.asarray(trunk_frame[0], np.float64)]
    for b in branches:
        all_pts.append(b["pts"])
    P = np.concatenate(all_pts, 0)
    ymin, ymax = float(np.min(P[:, 1])), float(np.max(P[:, 1]))
    # 叶片外扩一点留给边框
    leaf_len = float(leaf_info.get("len", 0.0) or 0.0)
    pad_w = max(abs(float(np.max(P[:, 0]) - np.min(P[:, 0]))), abs(float(np.max(P[:, 2]) - np.min(P[:, 2]))))
    pad = max(ymax - ymin, pad_w * 1.05) * 0.08 + leaf_len * 0.5
    xmin, xmax = float(np.min(P[:, 0])) - leaf_len, float(np.max(P[:, 0])) + leaf_len
    zmin, zmax = float(np.min(P[:, 2])) - leaf_len, float(np.max(P[:, 2])) + leaf_len
    ymin -= leaf_len * 0.3
    ymax += leaf_len * 0.3

    # 相机基（正交投影，3/4 侧视；不因透视夸大/缩小树冠）
    az = math.radians(float(az_deg))
    el = math.radians(float(el_deg))
    right = np.array([math.cos(az), 0.0, -math.sin(az)], np.float64)
    cam = np.array([math.sin(az) * math.cos(el), math.sin(el), math.cos(az) * math.cos(el)], np.float64)
    up = np.cross(cam, right)
    up /= max(np.linalg.norm(up), 1e-12)

    # 投影全部骨架点确定屏幕包围盒（orthographic）
    Q = np.stack([P[:, 0] * right[0] + P[:, 1] * right[1] + P[:, 2] * right[2],
                  P[:, 0] * up[0] + P[:, 1] * up[1] + P[:, 2] * up[2], P[:, 2] * 0 - P[:, 1] * 0], axis=1)
    qx_min, qx_max = float(np.min(Q[:, 0])), float(np.max(Q[:, 0]))
    qy_min, qy_max = float(np.min(Q[:, 1])), float(np.max(Q[:, 1]))
    qx_span = max(qx_max - qx_min, 1e-6)
    qy_span = max(qy_max - qy_min, 1e-6)

    margin_x = 0.07 * W
    margin_top = 0.055 * H
    margin_bottom = 0.115 * H
    scale = min((W - 2 * margin_x) / max(qx_span, qy_span * 0.45),
                (H - margin_top - margin_bottom) / qy_span)
    cx_world = 0.5 * (qx_min + qx_max)
    cy_bottom = qy_min

    def project(p):
        p = np.asarray(p, np.float64)
        sx = (p[:, 0] * right[0] + p[:, 1] * right[1] + p[:, 2] * right[2])
        sy = (p[:, 0] * up[0] + p[:, 1] * up[1] + p[:, 2] * up[2])
        sd = (p[:, 0] * cam[0] + p[:, 1] * cam[1] + p[:, 2] * cam[2])
        X = (sx - cx_world) * scale + 0.5 * W
        Y = (qy_max - sy) * scale + margin_top
        return np.stack([X, Y], axis=1), sd

    img = Image.new("RGB", (W, H), bg)
    draw = ImageDraw.Draw(img, "RGBA")

    # depth 归一化
    all_sd = []
    trunk_pts = np.asarray(trunk_frame[0], np.float64)
    trunk_tan = np.asarray(trunk_frame[1], np.float64)
    trunk_rad = np.asarray(trunk_frame[4], np.float64)
    _, sd0 = project(P)
    dmin, dmax = float(np.min(sd0)), float(np.max(sd0))
    dspan = max(dmax - dmin, 1e-6)

    def depth_shade(sd, base_rgb, lo=0.72, hi=1.12):
        t = np.clip((sd - dmin) / dspan, 0.0, 1.0)
        k = lo + (hi - lo) * t
        return tuple(int(max(0, min(255, c * k))) for c in base_rgb)

    # ── 枝干：深度排序后画成变宽折线 ──
    branch_items = []
    max_radius = float(np.max(trunk_rad)) if len(trunk_rad) else 1.0
    max_radius = max(max_radius, 0.5)

    def add_polyline(pts, radii, base_rgb, step=1, is_trunk=False):
        n = len(pts)
        if n < 2:
            return
        # 抽稀长折线（保留形状足够）
        if n > 14 and not is_trunk:
            sel = np.unique(np.linspace(0, n - 1, 12).astype(int))
            pts = pts[sel]; radii = radii[sel]
        xy, sd = project(pts)
        for i in range(len(pts) - 1):
            mid = 0.5 * (sd[i] + sd[i + 1])
            r_mm = 0.5 * (float(radii[i]) + float(radii[i + 1]))
            # 像素宽：真实半径换算，夹到可见范围；主干用真实直径 2r，避免基部被放大
            wpx = max(1.0, min(max_radius * scale * 2.2,
                               r_mm * scale * (2.0 if is_trunk else 2.8)))
            wpx = int(round(max(1.0, wpx)))
            branch_items.append((float(mid), i, (xy[i][0], xy[i][1], xy[i + 1][0], xy[i + 1][1]),
                                 wpx, depth_shade(float(mid), base_rgb, 0.60, 1.10),
                                 bool(is_trunk and i == 0)))
    for b in branches:
        add_polyline(b["pts"], b["radii"], (86, 65, 48))
    add_polyline(trunk_pts, trunk_rad, (92, 70, 52), is_trunk=True)
    branch_items.sort(key=lambda it: it[0])
    for _, _, (x0, y0, x1, y1), wpx, col, flat_base in branch_items:
        draw.line([(x0, y0), (x1, y1)], fill=col + (255,), width=wpx)
        # 关节点圆帽（避免折线拐角/端头过细）；主干基部不画圆帽，保持平切底口
        r = wpx * 0.5
        if not flat_base:
            draw.ellipse([x0 - r, y0 - r, x0 + r, y0 + r], fill=col + (255,))
        draw.ellipse([x1 - r, y1 - r, x1 + r, y1 + r], fill=col + (255,))

    n_leaf_est = 0
    n_leaf_drawn = 0
    if draw_leaves and len(stations[0]) > 0:
        st_pos, st_tan, st_rad = stations
        n_st = len(st_pos)
        per_station = int(leaf_info.get("per_station", 1) or 1)
        n_leaf_est = n_st * per_station          # 与真实叶站×每站叶数同口径（估算值）
        needle_mode = (str(leaf_style).lower() == "needle")
        cards_per_station = 2 if needle_mode else per_station
        total_cards = n_st * max(cards_per_station, 1)
        k = min(total_cards, int(max_leaf_cards))
        if k > 0:
            # 均匀覆盖整株（等间隔取样，避免只取前/后段）
            if k == total_cards:
                li = np.arange(total_cards, dtype=np.int64)
            else:
                li = np.linspace(0, total_cards - 1, k).astype(np.int64)
            cps = max(cards_per_station, 1)
            si = li // cps
            lj = li % cps
            sp_pts = st_pos[si]
            sp_tan = st_tan[si]
            sp_rad = st_rad[si]
            U, V = _station_frame(sp_tan)
            # 黄金角 + 同站 1–2 张卡反向展开，让叶团朝四周散开
            ga = 2.399963229728653
            ang = ga * li.astype(np.float64) + lj.astype(np.float64) * math.pi
            radial = U * np.cos(ang)[:, None] + V * np.sin(ang)[:, None]
            upw = np.array([0.0, 1.0, 0.0])
            dirs = (radial * 0.92 + sp_tan * 0.24
                    + upw[None, :] * (0.15 + 0.09 * ((lj % 2) - 0.5))[:, None])
            dirs /= np.maximum(np.linalg.norm(dirs, axis=1, keepdims=True), 1e-12)
            base = sp_pts + radial * np.maximum(sp_rad, 0.0)[:, None] * 0.7

            if needle_mode:
                # 针叶簇小枝卡：比单片叶长一些（一小段带针枝片），采样稀疏时略放大叶团覆盖
                proxy_mul = float(min(2.25, max(1.0, math.sqrt(n_leaf_est / max(k, 1)))))
                l_len = leaf_len * 1.55 * proxy_mul
            else:
                proxy_mul = float(min(2.2, max(1.0, math.sqrt(n_leaf_est / max(k, 1)))))
                l_len = leaf_len * proxy_mul
            l_wid = max(l_len / max(float(leaf_info.get("lwr", 6.0) or 6.0), 1.0), l_len * 0.16)
            tips = base + dirs * l_len
            xy_base, sd_base = project(base)
            xy_tip, _ = project(tips)

            # 屏幕空间卡轴（billboard）；正对相机导致投影过短时给一个固定屏幕方向兜底
            dv = xy_tip - xy_base
            dl = np.linalg.norm(dv, axis=1)
            exp_px = l_len * scale
            if needle_mode:
                too_short = dl < max(1.5, 0.30 * exp_px)
                if np.any(too_short):
                    fa = ga * li.astype(np.float64) + lj.astype(np.float64) * 2.1
                    dv[too_short, 0] = np.cos(fa[too_short]) * exp_px * 0.85
                    dv[too_short, 1] = np.sin(fa[too_short]) * exp_px * 0.85
                    dl = np.maximum(np.linalg.norm(dv, axis=1), 1e-9)
            nx = np.where(dl > 1e-6, -dv[:, 1] / np.maximum(dl, 1e-9), 0.0)
            ny = np.where(dl > 1e-6, dv[:, 0] / np.maximum(dl, 1e-9), 1.0)

            def _h01(seed, salt):
                x = (int(seed) * 747796405 + int(salt) * 2891336453 + 1) & 0xFFFFFFFF
                x = ((x ^ (x >> 16)) * 2246822519) & 0xFFFFFFFF
                x = ((x ^ (x >> 13)) * 3266489917) & 0xFFFFFFFF
                return ((x ^ (x >> 16)) & 0xFFFFFF) / float(0xFFFFFF)

            if needle_mode:
                # ── 针叶簇代理：短枝轴 + 两列斜展短针 + 顶端针丛 ──
                twig_items = []
                for q in range(len(li)):
                    tv = float(np.clip((sd_base[q] - dmin) / dspan, 0.0, 1.0))
                    twig_items.append((float(sd_base[q]), int(li[q]), q, tv))
                twig_items.sort(key=lambda it: it[0])

                line_w = max(1, int(round(1.05 * ssaa)))
                twig_w = max(1, int(round(1.35 * ssaa)))
                two_pi = 2.0 * math.pi
                cosf, sinf = math.cos, math.sin
                draw_line = draw.line
                for _, seed_i, q, tv in twig_items:
                    x0, y0 = float(xy_base[q, 0]), float(xy_base[q, 1])
                    dx, dy = float(dv[q, 0]), float(dv[q, 1])
                    dlq = max(float(dl[q]), 1.0)
                    ux, uy = dx / dlq, dy / dlq
                    px_, py_ = -uy, ux
                    # 深度/个体色：深松绿→中松绿，前面更亮
                    kk = 0.72 + 0.42 * tv
                    br = int(max(0, min(255, 50 * kk)))
                    bgc = int(max(0, min(255, 104 * kk)))
                    bb = int(max(0, min(255, 58 * kk)))
                    # 短枝轴
                    tw_col = (int(max(0, min(255, 96 * kk))),
                              int(max(0, min(255, 82 * kk))),
                              int(max(0, min(255, 48 * kk))), 248)
                    draw_line([(x0, y0), (x0 + dx * 0.95, y0 + dy * 0.95)],
                              fill=tw_col, width=twig_w)
                    # 两列细针（沿枝交错，向斜前展开；越靠梢略短）
                    n_pairs = 7
                    for j in range(n_pairs):
                        tbase = 0.12 + 0.80 * (j / float(n_pairs - 1))
                        for side in (-1.0, 1.0):
                            h1 = _h01(seed_i, j * 2 + (0 if side < 0 else 1) + 3)
                            h2 = _h01(seed_i, j * 2 + (0 if side < 0 else 1) + 41)
                            h3 = _h01(seed_i, j * 2 + (0 if side < 0 else 1) + 97)
                            tt = tbase + (0.025 if side > 0 else 0.0) + (h3 - 0.5) * 0.035
                            tt = min(max(tt, 0.08), 0.94)
                            a_deg = 37.0 + 13.0 * h1
                            a_rad = a_deg * math.pi / 180.0
                            ca, sa = cosf(a_rad), sinf(a_rad)
                            ndx = ux * ca + px_ * side * sa
                            ndy = uy * ca + py_ * side * sa
                            nl = dlq * (0.235 + 0.105 * h2) * (1.0 - 0.16 * tbase)
                            sx = x0 + dx * tt
                            sy = y0 + dy * tt
                            # 针尖略下垂 + 轻微前伸
                            ex = sx + ndx * nl
                            ey = sy + ndy * nl + 0.035 * nl
                            kc = kk * (0.88 if side < 0 else 1.0) * (0.90 + 0.18 * h3)
                            col = (int(max(0, min(255, br * kc))),
                                   int(max(0, min(255, bgc * kc))),
                                   int(max(0, min(255, bb * kc))), 236)
                            draw_line([(sx, sy), (ex, ey)], fill=col, width=line_w)
                    # 顶端小针丛（3 根）
                    tipx = x0 + dx * 0.90
                    tipy = y0 + dy * 0.90
                    for m, adeg in enumerate((-21.0, 0.0, 21.0)):
                        hm = _h01(seed_i, 151 + m)
                        ar = adeg * math.pi / 180.0
                        ca, sa = cosf(ar), sinf(ar)
                        ndx = ux * ca + px_ * sa
                        ndy = uy * ca + py_ * sa
                        nl = dlq * (0.20 + 0.06 * hm)
                        kc = kk * (0.94 + 0.12 * hm)
                        col = (int(max(0, min(255, br * kc))),
                               int(max(0, min(255, bgc * kc))),
                               int(max(0, min(255, bb * kc))), 236)
                        draw_line([(tipx, tipy), (tipx + ndx * nl, tipy + ndy * nl)],
                                  fill=col, width=line_w)
                n_leaf_drawn = len(twig_items)
            else:
                wpx = max(1.2, (l_wid * scale) * 0.5)
                mx = xy_base[:, 0] + dv[:, 0] * 0.45
                my = xy_base[:, 1] + dv[:, 1] * 0.45
                leaf_items = []
                base_green = (58, 108, 62)
                for q in range(len(li)):
                    sdq = float(sd_base[q])
                    tv = np.clip((sdq - dmin) / dspan, 0.0, 1.0)
                    jitter = ((int(li[q]) * 2654435761) & 0xFFFF) / 65535.0
                    kk = 0.66 + 0.38 * tv + 0.10 * (jitter - 0.5)
                    col = (int(max(0, min(255, base_green[0] * kk))),
                           int(max(0, min(255, base_green[1] * kk))),
                           int(max(0, min(255, base_green[2] * kk))))
                    x0, y0 = xy_base[q]
                    x1, y1 = xy_tip[q]
                    wv = float(wpx)
                    poly = [
                        (float(x0), float(y0)),
                        (float(mx[q] + nx[q] * wv), float(my[q] + ny[q] * wv)),
                        (float(x1), float(y1)),
                        (float(mx[q] - nx[q] * wv), float(my[q] - ny[q] * wv)),
                    ]
                    leaf_items.append((sdq, poly, col))
                leaf_items.sort(key=lambda it: it[0])
                for _, poly, col in leaf_items:
                    draw.polygon(poly, fill=col + (208,))
                n_leaf_drawn = len(leaf_items)

    # 底部信息条（小字）
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", max(12, int(13 * ssaa)))
    except Exception:
        font = ImageFont.load_default()
    proxy_word = ("needle sprigs" if str(leaf_style).lower() == "needle" else "cards")
    label = ("%s   h %.0f mm   crown %.0f mm   branches %d   leaves ~%d%s"
             % (preset_name, ymax - ymin, pad_w, len(branches), n_leaf_est,
                "" if not draw_leaves else " (%s %d)" % (proxy_word, n_leaf_drawn)))
    lx, ly = int(0.035 * W), int(H - 0.055 * H)
    draw.text((lx, ly), label, fill=(88, 88, 88, 235), font=font)

    if ssaa > 1:
        img = img.resize((int(width), int(height)), Image.LANCZOS)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    img.save(out_path, "PNG", optimize=False)
    return {
        "width": int(width), "height": int(height),
        "height_mm": round(float(ymax - ymin), 1),
        "crown_mm": round(float(pad_w), 1),
        "leaf_est": int(n_leaf_est), "leaf_cards": int(n_leaf_drawn),
        "leaf_style": str(leaf_style), "leaf_proxy": ("needle_sprig" if str(leaf_style).lower() == "needle" else "diamond_card"),
    }


# ───────────────────────── CLI ─────────────────────────
def main(argv=None):
    ap = argparse.ArgumentParser(description="植物形态快速预览（骨架+叶团近似，不跑整株网格）")
    ap.add_argument("preset", help="preset 名（不含 .json）")
    ap.add_argument("--out", default=None, help="输出 PNG 路径（默认 exports/shots/shape_<preset>.png）")
    ap.add_argument("--width", type=int, default=900)
    ap.add_argument("--height", type=int, default=1100)
    ap.add_argument("--ssaa", type=int, default=2, help="超采样倍数（默认 2）")
    ap.add_argument("--az", type=float, default=28.0, help="相机方位角（度）")
    ap.add_argument("--el", type=float, default=8.0, help="相机俯角（度）")
    ap.add_argument("--leaf-cards", type=int, default=None, help="最多画多少张叶代理/针叶簇（默认 needle 3600 / blade 8000）")
    ap.add_argument("--leaf-style", choices=["auto", "blade", "needle"], default="auto",
                    help="叶代理形态：auto=窄长叶+锥形冠用针叶簇，blade=旧菱形片，needle=强制针叶簇")
    ap.add_argument("--calib-rounds", type=int, default=2, help="冠形反解最多轮数（预览用 1–2 轮）")
    ap.add_argument("--no-leaves", action="store_true", help="只画枝干骨架")
    ap.add_argument("--no-cache", action="store_true", help="（保留参数，当前无盘缓存）")
    a = ap.parse_args(argv)

    t0 = time.perf_counter()
    timings = {}
    timings["import_ms"] = round((t0 - t_proc) * 1000.0, 1)

    name, qs, sp, lp = _load_params(a.preset)
    t1 = time.perf_counter()
    timings["params_ms"] = round((t1 - t0) * 1000.0, 1)

    restore = _install_light_stem_mode()
    try:
        p_fin, info, calib = _build_light_skeleton(sp, max_calib_rounds=int(a.calib_rounds))
        branches = _collect_branch_frames(info)
        import engine.stem.stem as S
        main_mesh, trunk_frame = S.build_stem(p_fin)
    finally:
        restore()
    t2 = time.perf_counter()
    timings["skeleton_ms"] = round((t2 - t1) * 1000.0, 1)

    # 叶参数（尺寸与每站叶数）
    try:
        from engine.leaf.petiole import leaf_body_length_mm, leaf_body_width_mm  # noqa
    except Exception:
        leaf_body_length_mm = None
    try:
        from engine.leaf.phyllotaxy import arrangement_count
        per_station = int(arrangement_count(lp))
    except Exception:
        per_station = int(getattr(getattr(lp, "assembly", None), "count", 1) or 1)
    try:
        from engine.leaf.petiole import leaf_body_length_mm as _lbl_fn
        body_len = float(_lbl_fn(lp))
    except Exception:
        body_len = float(getattr(lp, "ref_length_mm", 30.0) or 30.0)
    asm_lp = getattr(lp, "assembly", None)
    leaf_scale = float(getattr(asm_lp, "scale", 1.0) or 1.0)
    pet_len = float(getattr(lp, "petiole_length", 0.0) or 0.0) * float(getattr(lp, "ref_length_mm", 0.0) or 0.0)
    # 与 generate_plant 同口径的叶尺度夹取（轮生/互生等豁免，只影响需要夹的物种）
    try:
        from engine.plant.allometry import clamp_leaf_scale
        from engine.leaf.petiole import petiole_diameter_mm as _pd
        arr = str(getattr(lp, "leaf_arrangement", ""))
        arr_n = int(getattr(asm_lp, "count", 1) or 1)
        if arr not in ("basal", "rosulate", "alternate", "opposite", "whorled", "distichous", "decussate"):
            d_stem = float(sp.ref_length_mm) * float(sp.diameter_base)
            r_mid = 0.5 * d_stem
            arc = 2.0 * math.pi * r_mid / max(arr_n, 1)
            lw = float(getattr(lp, "length_width_ratio", 6.0) or 6.0) * body_len
            k = float(clamp_leaf_scale(lw, body_len + pet_len, arc,
                                       float(sp.internode_length) * float(sp.ref_length_mm),
                                       0.5 * _pd(lp), r_mid))
            if k < 0.999:
                leaf_scale *= k
    except Exception:
        pass
    lwr = float(getattr(lp, "length_width_ratio", 6.0) or 6.0)
    leaf_len = max((body_len + pet_len) * leaf_scale, 1e-3)
    leaf_info = {"len": leaf_len, "lwr": lwr, "per_station": per_station}

    t3 = time.perf_counter()
    stations = _collect_leaf_stations(sp, lp, trunk_frame, branches)
    t4 = time.perf_counter()
    timings["stations_ms"] = round((t4 - t3) * 1000.0, 1)

    # 叶代理风格：auto 时，窄长叶（linear/针状、长宽比>=6）+ 锥形冠 → 针叶簇
    leaf_style = str(a.leaf_style).lower()
    if leaf_style == "auto":
        outline = str(getattr(lp, "outline_shape", "") or "").lower()
        lwr0 = float(getattr(lp, "length_width_ratio", 0.0) or 0.0)
        cform = str(getattr(sp, "crown_form", "") or "").lower()
        if outline in ("acicular", "needle", "needlelike") or (
                outline == "linear" and lwr0 >= 6.0 and cform in ("conical", "pyramidal")):
            leaf_style = "needle"
        else:
            leaf_style = "blade"
    max_cards = int(a.leaf_cards) if a.leaf_cards is not None else (3600 if leaf_style == "needle" else 8000)
    leaf_info["style"] = leaf_style

    out_path = a.out or os.path.join(ROOT, "exports", "shots", "shape_%s.png" % name)
    out_path = os.path.abspath(out_path)
    stats = _render_shape(branches, trunk_frame, stations, leaf_info, name, out_path,
                          width=a.width, height=a.height, az_deg=a.az, el_deg=a.el,
                          ssaa=a.ssaa, max_leaf_cards=max_cards,
                          draw_leaves=not a.no_leaves, leaf_style=leaf_style)
    t5 = time.perf_counter()
    timings["render_ms"] = round((t5 - t4) * 1000.0, 1)
    timings["total_ms"] = round((t5 - t_proc) * 1000.0, 1)

    # 冠/高比用整树（枝干+叶团粗估）实际包围盒，便于判断锥形冠是否在带内
    crown_ratio = (stats["crown_mm"] / max(stats["height_mm"], 1e-9)) if stats["height_mm"] > 0 else 0.0
    out = {
        "ok": True,
        "preset": name,
        "png": out_path,
        "size_bytes": int(os.path.getsize(out_path)) if os.path.exists(out_path) else 0,
        "timings_ms": timings,
        "branches": len(branches),
        "branch_orders": sorted(set(int(b["order"]) for b in branches)),
        "leaf_stations": int(len(stations[0])),
        "leaf_per_station": int(per_station),
        "leaf_est": int(stats["leaf_est"]),
        "leaf_cards": int(stats["leaf_cards"]),
        "leaf_style": stats["leaf_style"],
        "leaf_proxy": stats["leaf_proxy"],
        "leaf_len_mm": round(float(leaf_len), 2),
        "height_mm": stats["height_mm"],
        "crown_mm": stats["crown_mm"],
        "crown_ratio": round(float(crown_ratio), 3),
        "crown_calib": calib,
        "preview_approx": True,
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
