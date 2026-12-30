#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""整株轻量预览网格：快速骨架 → 低模枝干管 + 叶片 α 插片（preview_only）。

定位：只服务植物全流程平台的整株预览。复用 plant_shape_preview 的轻量骨架
与叶站采样，不走 generate_plant 的逐叶真实网格 / clone_mesh / 焊接 / 合组。

输出是 _mesh_payload 可直接编码的轻量网格对象：
  · 枝干：主干 44 环×16 边，一级枝 13×8，二级及以下 7×5，带顶点法线；
  · 叶：每簇 2 个正交 α 插片四边形（4 三角），默认最多 7000 簇；
  · 贴图：针叶用程序化针叶小枝卡，阔叶用程序化叶片卡；
  · 规模：典型整树约 10–15 万三角、4–8 MB（原先逐叶真实网格 276 万三角 / 155 MB）。
"""
from __future__ import annotations

import dataclasses
import hashlib
import io
import math
import os
import sys
import threading
import time
from collections import OrderedDict
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tools.plant_shape_preview as P  # noqa: E402


_TEX_CACHE: dict[str, bytes] = {}
_GEOM_CACHE: "OrderedDict[str, tuple[object, dict]]" = OrderedDict()
_SKEL_CACHE: "OrderedDict[str, dict]" = OrderedDict()
_CACHE_LIMIT = 8
_SKEL_LIMIT = 4
_CACHE_LOCK = threading.Lock()


# ───────────────────────── α 卡贴图（程序化，按 kind 缓存） ─────────────────────────
def _make_needle_sprig() -> Image.Image:
    """针叶小枝卡：中轴短枝 + 两列斜展针 + 顶端针扇。与 2026-12-22 轻量 3D 预览同款。"""
    S, final = 1024, 512
    img = Image.new("RGBA", (S, S), (38, 82, 46, 0))
    d = ImageDraw.Draw(img, "RGBA")
    r = np.random.default_rng(7)

    def ax(t):
        x = S * 0.50 + 10 * math.sin(t * math.pi * 1.05) + 6 * (t - 0.5)
        y = S * (0.955 - 0.905 * t)
        return x, y

    n = 24
    for i in range(n):
        t0_, t1_ = i / n, (i + 0.55) / n
        x0, y0 = ax(t0_)
        x1, y1 = ax(t1_)
        w0 = 15 * (1 - t0_) ** 0.7 + 5.0
        w1 = 15 * (1 - t1_) ** 0.7 + 5.0
        dx, dy = x1 - x0, y1 - y0
        L = max(math.hypot(dx, dy), 1e-6)
        nx_, ny_ = -dy / L, dx / L
        poly = [(x0 + nx_ * w0, y0 + ny_ * w0), (x1 + nx_ * w1, y1 + ny_ * w1),
                (x1 - nx_ * w1, y1 - ny_ * w1), (x0 - nx_ * w0, y0 - ny_ * w0)]
        k = 0.85 + 0.25 * r.random()
        d.polygon(poly, fill=(int(105 * k), int(82 * k), int(45 * k), 255))

    def needle(base, ang, length, width, col):
        ca, sa = math.cos(ang), math.sin(ang)
        tx, ty = ca, sa
        px, py = -sa, ca
        bend = (r.random() - 0.5) * 0.20 * length
        bx, by = base
        midx = bx + tx * length * 0.55 + px * bend
        midy = by + ty * length * 0.55 + py * bend
        tipx = bx + tx * length
        tipy = by + ty * length
        poly = [(bx + px * width, by + py * width),
                (midx + px * width * 0.72, midy + py * width * 0.72),
                (tipx, tipy),
                (midx - px * width * 0.72, midy - py * width * 0.72),
                (bx - px * width, by - py * width)]
        d.polygon(poly, fill=col)

    n_pairs = 22
    for j in range(n_pairs):
        t = 0.085 + 0.855 * (j / (n_pairs - 1))
        bx, by = ax(t)
        tx0, ty0 = ax(min(t + 0.006, 1.0))
        tx_, ty_ = ax(max(t - 0.006, 0.0))
        tang = math.atan2(ty0 - ty_, tx0 - tx_)
        for side in (-1.0, 1.0):
            tt = t + (0.012 if side > 0 else 0.0) + (r.random() - 0.5) * 0.025
            bx2, by2 = ax(min(max(tt, 0.03), 0.98))
            spread = math.radians(44.0 + 15.0 * r.random())
            ang = tang + side * spread + (r.random() - 0.5) * 0.10
            length = S * (0.145 + 0.115 * r.random()) * (1.0 - 0.30 * tt)
            width = S * (0.0048 + 0.0028 * r.random()) * (1.0 - 0.25 * tt)
            k = 0.62 + 0.48 * r.random() + (0.18 if side > 0 else 0.0)
            k += 0.14 * (tt - 0.5)
            col = (int(np.clip(34 * k, 0, 255)), int(np.clip(104 * k, 0, 255)),
                   int(np.clip(52 * k, 0, 255)), 255)
            needle((bx2, by2), ang, length, width, col)

    bx, by = ax(0.955)
    for m in range(7):
        ang = -math.pi / 2 + (m - 3) * 0.20 + (r.random() - 0.5) * 0.09
        length = S * (0.165 + 0.085 * r.random())
        width = S * (0.0048 + 0.0018 * r.random())
        k = 0.72 + 0.35 * r.random()
        col = (int(np.clip(40 * k, 0, 255)), int(np.clip(116 * k, 0, 255)),
               int(np.clip(58 * k, 0, 255)), 255)
        needle((bx, by), ang, length, width, col)
    return img.resize((final, final), Image.LANCZOS)


def _make_broad_leaf_card() -> Image.Image:
    """阔叶预热用的单片叶 α 卡：卵形/披针形轮廓 + 中脉 + 侧脉，绿色渐变。"""
    S, final = 1024, 512
    img = Image.new("RGBA", (S, S), (48, 102, 46, 0))
    d = ImageDraw.Draw(img, "RGBA")
    cx = S * 0.50
    y_base = S * 0.965
    y_tip = S * 0.055
    n = 64
    maxw = S * 0.30
    left, right, ys = [], [], []
    for i in range(n + 1):
        t = i / n
        shape = max(math.sin(math.pi * min(1.0, max(0.0, t))) ** 0.92, 1e-4)
        w = maxw * shape * (1.0 - 0.22 * t)
        x = cx + 0.015 * S * math.sin(t * math.pi)
        y = y_base + (y_tip - y_base) * t
        left.append((x - w, y))
        right.append((x + w, y))
        ys.append((t, x, w, y))
    # 分片填充渐变
    for i in range(n):
        t, x, w, y = ys[i]
        t2, x2, w2, y2 = ys[i + 1]
        k = 0.72 + 0.42 * t
        col = (int(np.clip(42 * k, 0, 255)), int(np.clip(106 * k, 0, 255)),
               int(np.clip(46 * k, 0, 255)), 255)
        d.polygon([left[i], right[i], right[i + 1], left[i + 1]], fill=col)
    # 中脉
    d.line([(cx, y_base), (cx + 0.015 * S, y_tip)], fill=(112, 142, 72, 255), width=max(3, int(S * 0.008)))
    # 侧脉
    for j in range(7):
        t = 0.16 + 0.68 * (j / 6.0)
        idx = int(round(t * n))
        _, x, w, y = ys[idx]
        for side in (-1.0, 1.0):
            ex = x + side * w * 0.78
            ey = y - (y_base - y_tip) * 0.12
            d.line([(x, y), (ex, ey)], fill=(104, 136, 68, 190), width=max(2, int(S * 0.0035)))
    return img.resize((final, final), Image.LANCZOS)


def preview_card_png(kind: str = "needle") -> bytes:
    """返回预览叶卡 PNG 字节（按 kind 缓存）。kind: needle / broad。"""
    k = "needle" if str(kind).lower() in ("needle", "sprig", "needle_sprig") else "broad"
    if k in _TEX_CACHE:
        return _TEX_CACHE[k]
    img = _make_needle_sprig() if k == "needle" else _make_broad_leaf_card()
    buf = io.BytesIO()
    img.save(buf, "PNG")
    data = buf.getvalue()
    _TEX_CACHE[k] = data
    return data


# ───────────────────────── 参数装载（支持平台 query 覆盖 preset） ─────────────────────────
def _load_params_from_qs(qs: dict):
    import tools.web_preview_server as W
    q = qs if "__sections__" in qs else W._load_preset(qs)
    sp = W._apply_stem(W._section_qs(q, "stem"))
    try:
        hg = float(W._height_gain(q))
        if abs(hg - 1.0) > 1e-9:
            sp = dataclasses.replace(sp, ref_length_mm=float(sp.ref_length_mm) * hg)
    except Exception:
        pass
    try:
        fmode = str((q.get("flower_mode") or ["none"])[0])
        if fmode in ("terminal", "both") and not bool(getattr(sp.assembly, "open_tip", False)):
            sp = dataclasses.replace(
                sp, assembly=dataclasses.replace(sp.assembly, open_tip=True))
    except Exception:
        pass
    lp = W._apply_leaf(W._section_qs(q, "leaf"))
    try:
        from engine.leaf.params import finalize_leaf_params
        finalize_leaf_params(lp)
    except Exception:
        pass
    return q, sp, lp


# ───────────────────────── 低模管网格（向量化采样 + 逐环展开） ─────────────────────────
def _resample_frame(pts, tang, radii, n):
    pts = np.asarray(pts, float)
    tang = np.asarray(tang, float)
    radii = np.asarray(radii, float)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    arc = np.concatenate([[0.0], np.cumsum(seg)])
    L = float(arc[-1])
    if L <= 1e-9:
        return None
    ss = np.linspace(0.0, L, int(n))
    idx = np.clip(np.searchsorted(arc, ss, side="left"), 1, len(arc) - 1)
    w = ((ss - arc[idx - 1]) / np.maximum(arc[idx] - arc[idx - 1], 1e-9))[:, None]
    p = pts[idx - 1] * (1 - w) + pts[idx] * w
    t = tang[idx - 1] * (1 - w) + tang[idx] * w
    t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-12)
    r = radii[idx - 1] * (1 - w[:, 0]) + radii[idx] * w[:, 0]
    return p, t, r


def _make_tube(verts, normals, colors, faces, pts, tang, radii, n_rings, sides,
               cap_base=False, color=(0.075, 0.047, 0.030)):
    res = _resample_frame(pts, tang, radii, n_rings)
    if res is None:
        return
    p, t, r = res
    ref = np.array([0.0, 0.0, 1.0])
    if abs(float(np.dot(t[0], ref))) > 0.9:
        ref = np.array([1.0, 0.0, 0.0])
    U = np.cross(t[0], ref)
    U /= max(float(np.linalg.norm(U)), 1e-12)
    Us = np.empty((len(p), 3), np.float64)
    Us[0] = U
    for i in range(1, len(p)):
        prev, cur = t[i - 1], t[i]
        v = np.cross(prev, cur)
        s = float(np.linalg.norm(v))
        c = float(np.dot(prev, cur))
        if s < 1e-7:
            un = Us[i - 1]
        else:
            axis = v / s
            ang = math.atan2(s, max(-1.0, min(1.0, c)))
            un = (Us[i - 1] * math.cos(ang) + np.cross(axis, Us[i - 1]) * math.sin(ang)
                  + axis * np.dot(axis, Us[i - 1]) * (1 - math.cos(ang)))
        un = un - cur * np.dot(un, cur)
        un /= max(float(np.linalg.norm(un)), 1e-12)
        Us[i] = un
    Vs = np.cross(t, Us)
    theta = np.linspace(0.0, 2.0 * math.pi, int(sides), endpoint=False)
    ct, st = np.cos(theta), np.sin(theta)
    # (nr, sides, 3)
    ring_p = p[:, None, :] + np.maximum(r, 0.0)[:, None, None] * (
        ct[None, :, None] * Us[:, None, :] + st[None, :, None] * Vs[:, None, :])
    ring_n = ct[None, :, None] * Us[:, None, :] + st[None, :, None] * Vs[:, None, :]
    base_idx = len(verts)
    nr = len(p)
    nv = nr * int(sides)
    verts.extend(ring_p.reshape(-1, 3).tolist())
    normals.extend(ring_n.reshape(-1, 3).tolist())
    colors.extend([tuple(color)] * nv)
    ns = int(sides)
    for i in range(nr - 1):
        a0 = base_idx + i * ns
        b0 = base_idx + (i + 1) * ns
        for j in range(ns):
            j2 = (j + 1) % ns
            faces.append((a0 + j, a0 + j2, b0 + j))
            faces.append((a0 + j2, b0 + j2, b0 + j))
    # 梢端锥尖
    tip_idx = len(verts)
    tip = p[-1] + t[-1] * max(float(r[-1]) * 0.2, 0.0)
    verts.append(tip.tolist())
    normals.append(t[-1].tolist())
    colors.append(tuple(color))
    last = base_idx + (nr - 1) * ns
    for j in range(ns):
        j2 = (j + 1) % ns
        faces.append((last + j, last + j2, tip_idx))
    if cap_base:
        cidx = len(verts)
        verts.append(p[0].tolist())
        normals.append((-t[0]).tolist())
        colors.append(tuple(color))
        for j in range(ns):
            j2 = (j + 1) % ns
            faces.append((base_idx + j2, base_idx + j, cidx))


# ───────────────────────── 轻量网格构建 ─────────────────────────
def _leaf_style(sp, lp, qs) -> str:
    forced = str((qs.get("preview_leaf_style") or ["auto"])[0]).strip().lower()
    if forced in ("needle", "blade"):
        return forced
    outline = str(getattr(lp, "outline_shape", "") or "").lower()
    lwr = float(getattr(lp, "length_width_ratio", 0.0) or 0.0)
    cform = str(getattr(sp, "crown_form", "") or "").lower()
    if outline in ("acicular", "needle", "needlelike") or (
            outline == "linear" and lwr >= 6.0 and cform in ("conical", "pyramidal")):
        return "needle"
    return "blade"


def _leaf_len_info(sp, lp):
    try:
        from engine.leaf.petiole import leaf_body_length_mm
        body_len = float(leaf_body_length_mm(lp))
    except Exception:
        body_len = float(getattr(lp, "ref_length_mm", 36.0) or 36.0)
    asm_lp = getattr(lp, "assembly", None)
    leaf_scale = float(getattr(asm_lp, "scale", 1.0) or 1.0)
    pet_len = float(getattr(lp, "petiole_length", 0.0) or 0.0) * float(
        getattr(lp, "ref_length_mm", 0.0) or 0.0)
    try:
        from engine.plant.allometry import clamp_leaf_scale
        from engine.leaf.petiole import petiole_diameter_mm as _pd
        arr = str(getattr(lp, "leaf_arrangement", ""))
        arr_n = int(getattr(asm_lp, "count", 1) or 1)
        if arr not in ("basal", "rosulate", "alternate", "opposite", "whorled",
                       "distichous", "decussate"):
            d_stem = float(sp.ref_length_mm) * float(sp.diameter_base)
            r_mid = 0.5 * d_stem
            arc = 2.0 * math.pi * r_mid / max(arr_n, 1)
            lw = float(getattr(lp, "length_width_ratio", 6.0) or 6.0) * body_len
            k = float(clamp_leaf_scale(
                lw, body_len + pet_len, arc,
                float(sp.internode_length) * float(sp.ref_length_mm),
                0.5 * _pd(lp), r_mid))
            if k < 0.999:
                leaf_scale *= k
    except Exception:
        pass
    try:
        from engine.leaf.phyllotaxy import arrangement_count
        per_station = int(arrangement_count(lp))
    except Exception:
        per_station = int(getattr(asm_lp, "count", 1) or 1)
    lwr = float(getattr(lp, "length_width_ratio", 6.0) or 6.0)
    leaf_len = max((body_len + pet_len) * leaf_scale, 1e-3)
    asm = getattr(lp, "assembly", None)
    cfg = {
        "scale_jitter": float(getattr(asm, "scale_jitter", 0.0) or 0.0),
        "tilt_deg": float(getattr(asm, "tilt_deg", 65.0) or 65.0),
        "tilt_jitter_deg": float(getattr(asm, "tilt_jitter_deg", 8.0) or 0.0),
        "curvature_deg": float(getattr(asm, "curvature_deg", 8.0) or 0.0),
        "radial_start_deg": float(getattr(asm, "radial_start_deg", 0.0) or 0.0),
        "radial_step_deg": float(getattr(asm, "radial_step_deg", 120.0) or 120.0),
        "radial_jitter_deg": float(getattr(asm, "radial_jitter_deg", 12.0) or 0.0),
        "phase": float(getattr(asm, "phase", 0.0) or 0.0),
        "leaf_arrangement": str(getattr(lp, "leaf_arrangement", "alternate") or "alternate"),
        "phyllotaxy_angle_deg": float(getattr(lp, "phyllotaxy_angle_deg", 137.5) or 137.5),
    }
    return leaf_len, lwr, per_station, cfg


def _build_cards(st_pos, st_tan, st_rad, stations_n, leaf_len, lwr,
                 per_station, leaf_style, seed=0, cfg=None):
    """生成叶簇 α 插片，返回 (verts, normals, uvs, faces, flex, n_leaf_est, K, proxy_mul)。"""
    cfg = cfg or {}
    n_st = int(len(st_pos))
    if n_st <= 0:
        z3 = np.zeros((0, 3), np.float32)
        return z3, z3, np.zeros((0, 2), np.float32), np.zeros((0, 3), np.int64), \
            np.zeros(0, np.float32), 0, 0, 1.0
    n_leaf_est = int(stations_n * max(int(per_station), 1))
    needle_mode = leaf_style == "needle"
    max_k_base = 7000 if needle_mode else 6000
    # 每站叶数变化要能在预览里看出来：按 count/3 调叶簇预算，上限最多 1.6×
    count_scale = max(0.5, min(1.6, max(int(per_station), 1) / 3.0))
    max_k = int(round(max_k_base * count_scale))
    K = int(min(max_k, max(1, n_leaf_est)))
    rng = np.random.default_rng(20261222 + int(seed or 0))
    offsets = rng.random(K)
    li = np.floor((np.arange(K, dtype=np.float64) + offsets) * (n_st / K)).astype(np.int64) % n_st
    p0 = st_pos[li]
    tn = st_tan[li]
    tn = tn / np.maximum(np.linalg.norm(tn, axis=1, keepdims=True), 1e-12)
    rd = st_rad[li]
    U, V = P._station_frame(tn)
    # 方位：按引擎叶序规则（alternate 黄金角推进 / whorled 同节多叶 radial_step）
    arr = str(cfg.get("leaf_arrangement", "alternate") or "alternate")
    cnt = max(int(per_station), 1)
    start = math.radians(float(cfg.get("radial_start_deg", 0.0) or 0.0))
    raw_step = float(cfg.get("radial_step_deg", 120.0) or 120.0)
    step_deg = (360.0 / cnt) if cnt > 1 else raw_step
    step = math.radians(step_deg)
    phi = math.radians(float(cfg.get("phyllotaxy_angle_deg", 137.5) or 137.5))
    rjit = math.radians(float(cfg.get("radial_jitter_deg", 12.0) or 0.0))
    phase = math.radians(float(cfg.get("phase", 0.0) or 0.0) * 360.0)
    li_f = li.astype(np.float64)
    if arr == "alternate":
        base_ang = start + phase + li_f * phi
    elif arr == "decussate":
        base_ang = start + phase + li_f * (math.pi * 0.5)
    else:
        base_ang = np.full(K, start + phase, np.float64)
    if arr == "distichous":
        ang = start + phase + ((li.astype(np.int64) + np.arange(K)) % 2) * math.pi
    else:
        k_idx = np.arange(K, dtype=np.float64) % cnt
        k_off = k_idx * step if cnt > 1 else np.zeros(K, np.float64)
        ang = base_ang + k_off
    ang = ang + rng.normal(0.0, rjit, K)
    radial = U * np.cos(ang)[:, None] + V * np.sin(ang)[:, None]
    upw = np.array([0.0, 1.0, 0.0])
    # tilt_deg：叶轴与母枝轴的夹角（0°=沿枝，90°=径向张开）
    tilt = np.radians(float(cfg.get("tilt_deg", 65.0) or 65.0))
    tilt += np.radians(float(cfg.get("tilt_jitter_deg", 8.0) or 0.0)) * rng.normal(0.0, 1.0, K)
    dirs = tn * np.cos(tilt)[:, None] + radial * np.sin(tilt)[:, None]
    dirs += upw[None, :] * 0.08
    # curvature_deg：叶尖拱垂（近似为方向向下弯）
    curv = math.radians(float(cfg.get("curvature_deg", 8.0) or 0.0))
    if abs(curv) > 1e-6:
        kk = math.sin(max(-1.2, min(1.2, curv))) * 0.55
        dirs[:, 1] -= kk
    dirs += rng.normal(0.0, 0.12, (K, 3))
    dirs /= np.maximum(np.linalg.norm(dirs, axis=1, keepdims=True), 1e-12)
    base = p0 + radial * np.maximum(rd, 0.0)[:, None] * 0.75
    roll = rng.random(K) * math.pi
    len_var = 0.82 + 0.42 * rng.random(K)
    y_frac = np.clip(p0[:, 1] / max(float(np.max(st_pos[:, 1])), 1e-9), 0.0, 1.0)
    len_var *= (1.08 - 0.16 * y_frac)
    sj = float(cfg.get("scale_jitter", 0.0) or 0.0)
    if sj > 1e-9:
        len_var *= np.clip(1.0 + sj * rng.normal(0.0, 1.0, K), 0.18, 2.2)
    proxy_mul = float(min(2.25, max(1.0, math.sqrt(n_leaf_est / max(K, 1)))))
    L0 = float(leaf_len * (1.55 if needle_mode else 1.0) * proxy_mul)
    lens = L0 * len_var
    if needle_mode:
        # 针叶小枝卡默认 0.80 宽长比；长宽比调小→卡更宽，调大→更窄
        wr = float(np.clip(0.80 * (7.0 / max(float(lwr), 0.8)) ** 0.65, 0.18, 1.5))
        widths = lens * wr
    else:
        widths = np.maximum(lens / max(float(lwr), 0.8), lens * 0.14)
    ref_up = np.array([0.0, 1.0, 0.0])
    e1 = np.cross(dirs, ref_up)
    bad = np.linalg.norm(e1, axis=1) < 1e-4
    if np.any(bad):
        e1[bad] = np.cross(dirs[bad], np.array([1.0, 0.0, 0.0]))
    e1 /= np.maximum(np.linalg.norm(e1, axis=1, keepdims=True), 1e-12)
    e2 = np.cross(dirs, e1)
    w1 = e1 * np.cos(roll)[:, None] + e2 * np.sin(roll)[:, None]
    w2 = np.cross(dirs, w1)
    w2 /= np.maximum(np.linalg.norm(w2, axis=1, keepdims=True), 1e-12)
    planes = np.stack([w1, w2], axis=1)                    # (K, 2, 3)
    hw = planes * (widths[:, None, None] * 0.5)
    b3 = base[:, None, :]
    tip3 = (base + dirs * lens[:, None])[:, None, :]
    v0 = b3 - hw
    v1 = b3 + hw
    v2 = tip3 + hw
    v3 = tip3 - hw
    verts = np.stack([v0, v1, v2, v3], axis=2).reshape(-1, 3)  # (K*2*4, 3)
    # 面法线 = wv × dir（与 (v0,v1,v2) 绕序一致）
    nrm_plane = np.cross(planes, dirs[:, None, :])
    nrm_plane /= np.maximum(np.linalg.norm(nrm_plane, axis=2, keepdims=True), 1e-12)
    normals = np.repeat(nrm_plane[:, :, None, :], 4, axis=2).reshape(-1, 3)
    uv_quad = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], np.float32)
    uvs = np.tile(uv_quad, (K * 2, 1))
    bi = np.arange(K * 2, dtype=np.int64) * 4
    f1 = bi[:, None] + np.array([0, 1, 2], np.int64)
    f2 = bi[:, None] + np.array([0, 2, 3], np.int64)
    faces = np.stack([f1, f2], axis=1).reshape(-1, 3)
    flex1 = np.array([0.05, 0.05, 0.45, 0.45], np.float32)
    flex = np.tile(flex1, K * 2)
    return (verts.astype(np.float64), normals.astype(np.float64), uvs,
            faces.astype(np.int64), flex, n_leaf_est, K, proxy_mul)


def _skeleton_bundle(sp, seed: int = 0) -> dict:
    """轻量骨架 + 枝干低模管（只依赖 stem/株高/seed，与叶参数无关）。"""
    import tools.web_preview_server as W
    try:
        sp_d = dataclasses.asdict(sp)
    except Exception:
        sp_d = repr(sp)
    key = hashlib.md5(repr((sp_d, int(seed))).encode("utf-8")).hexdigest()
    with _CACHE_LOCK:
        hit = _SKEL_CACHE.get(key)
        if hit is not None:
            _SKEL_CACHE.move_to_end(key)
            return hit
    ts = time.perf_counter()
    with W._ENGINE_PATCH_LOCK:
        restore = P._install_light_stem_mode()
        try:
            p_fin, info, calib = P._build_light_skeleton(sp, max_calib_rounds=2)
            branches = P._collect_branch_frames(info)
            import engine.stem.stem as S
            _main, trunk_frame = S.build_stem(p_fin)
        finally:
            restore()
    t_skel = time.perf_counter()
    # 截面边数：按引擎 twig_sides 口径走（>0 取显式值；0 沿用主轴；-1 自动≈主干 5 边）。
    # 预览层封顶 16 边，避免把 36 边写成重网格。
    try:
        _asm = getattr(sp, "assembly", None)
        _tw = float(getattr(_asm, "twig_sides", 0.0) or 0.0)
    except Exception:
        _tw = 0.0
    if _tw > 0:
        side_n = int(max(3, min(16, round(_tw))))
        trunk_ns = side_n
        br1_ns = side_n
        br2_ns = side_n
    elif _tw < 0:
        trunk_ns = 5
        br1_ns = 5
        br2_ns = 5
    else:  # 0 = 沿用主轴边数（预览主轴默认 16）
        trunk_ns = 16
        br1_ns = 16
        br2_ns = 16
    bv, bn, bc, bf = [], [], [], []
    tp = np.asarray(trunk_frame[0], float)
    tt = np.asarray(trunk_frame[1], float)
    trad = np.asarray(trunk_frame[4], float)
    _make_tube(bv, bn, bc, bf, tp, tt, trad, n_rings=44, sides=trunk_ns,
               cap_base=True, color=(0.080, 0.050, 0.031))
    for b in branches:
        order = int(b.get("order", 1) or 1)
        nr, ns = (13, br1_ns) if order == 1 else (7, br2_ns)
        col = (0.082, 0.052, 0.032) if order == 1 else (0.090, 0.058, 0.036)
        _make_tube(bv, bn, bc, bf, b["pts"], b["tang"], b["radii"],
                   n_rings=nr, sides=ns, cap_base=False, color=col)
    bark_v = np.ascontiguousarray(np.asarray(bv, np.float64).reshape(-1, 3), np.float32)
    bark_n = np.ascontiguousarray(np.asarray(bn, np.float64).reshape(-1, 3), np.float32)
    bark_c = np.ascontiguousarray(np.asarray(bc, np.float64).reshape(-1, 3), np.float32)
    bark_f = np.ascontiguousarray(np.asarray(bf, np.int64).reshape(-1, 3), np.uint32)
    lvls = []
    for order in sorted({int(b.get("order", 1) or 1) for b in branches}):
        bs = [b for b in branches if int(b.get("order", 1) or 1) == order]
        lens_mm = []
        for b in bs:
            pts = np.asarray(b["pts"], float)
            lens_mm.append(float(np.sum(np.linalg.norm(np.diff(pts, axis=0), axis=1))))
        lvls.append({"order": order, "n": len(bs),
                     "med_mm": round(float(np.median(lens_mm)), 1) if lens_mm else 0.0,
                     "max_mm": round(float(np.max(lens_mm)), 1) if lens_mm else 0.0})
    bundle = {
        "branches": branches, "trunk_frame": trunk_frame,
        "bark_v": bark_v, "bark_n": bark_n, "bark_c": bark_c, "bark_f": bark_f,
        "branch_levels": lvls,
        "ms_skeleton": round((t_skel - ts) * 1000.0, 1),
        "ms_bark": round((time.perf_counter() - t_skel) * 1000.0, 1),
    }
    with _CACHE_LOCK:
        _SKEL_CACHE[key] = bundle
        while len(_SKEL_CACHE) > _SKEL_LIMIT:
            _SKEL_CACHE.popitem(last=False)
    return bundle


def _preview_sig(q, sp, lp, leaf_on) -> str:
    try:
        sp_d = dataclasses.asdict(sp)
    except Exception:
        sp_d = repr(sp)
    try:
        lp_d = dataclasses.asdict(lp)
    except Exception:
        lp_d = repr(lp)
    seed = str((q.get("seed") or ["0"])[0])
    payload = repr((sp_d, lp_d, bool(leaf_on), seed,
                    str((q.get("leaves_mode") or ["on"])[0]),
                    str((q.get("preview_leaf_style") or ["auto"])[0])))
    return hashlib.md5(payload.encode("utf-8")).hexdigest()


def build_light_preview_geometry(qs: dict):
    """按 query 构建轻量整株预览网格，返回 (mesh_like, extra_stats)。

    两级缓存：完整几何（参数不变直接命中）+ 骨架/枝干低模管（只改叶参数时仍秒回）。
    命中返回同一对象；只读。"""
    import tools.web_preview_server as W
    t0 = time.perf_counter()
    q, sp, lp = _load_params_from_qs(qs)
    leaf_on = str((q.get("leaves_mode") or ["on"])[0]).lower() not in ("off", "0", "false", "no")
    seed = int(float((q.get("seed") or ["0"])[0] or 0))
    sig = _preview_sig(q, sp, lp, leaf_on)
    with _CACHE_LOCK:
        hit = _GEOM_CACHE.get(sig)
        if hit is not None:
            _GEOM_CACHE.move_to_end(sig)
            mesh, extra = hit
            extra2 = dict(extra)
            extra2["preview_cache_hit"] = True
            extra2["preview_build_ms"] = 0.0
            return mesh, extra2
    t1 = time.perf_counter()

    bundle = _skeleton_bundle(sp, seed)
    branches = bundle["branches"]
    trunk_frame = bundle["trunk_frame"]
    t2 = time.perf_counter()

    leaf_len, lwr, per_station, leaf_cfg = _leaf_len_info(sp, lp)
    if leaf_on:
        stations = P._collect_leaf_stations(sp, lp, trunk_frame, branches)
    else:
        stations = (np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0,)))
    st_pos, st_tan, st_rad = stations
    leaf_style = _leaf_style(sp, lp, q)
    (lv, ln, luv, lf, lflex, n_leaf_est, K, proxy_mul) = _build_cards(
        st_pos, st_tan, st_rad, len(st_pos), leaf_len, lwr, per_station,
        leaf_style, seed=seed, cfg=leaf_cfg)
    t3 = time.perf_counter()

    bark_v = bundle["bark_v"]
    bark_n = bundle["bark_n"]
    bark_c = bundle["bark_c"]
    bark_f = bundle["bark_f"]
    nb = len(bark_v)
    nbf = len(bark_f)
    t4 = time.perf_counter()

    if len(lf):
        # 叶卡顶点接在枝干之后
        lf = lf + nb
        luv64 = np.asarray(luv, np.float64)
        positions = np.concatenate([bark_v, lv.astype(np.float32)], axis=0)
        normals = np.concatenate([bark_n, ln.astype(np.float32)], axis=0)
        leaf_col = np.array([0.10, 0.24, 0.11], np.float32)
        # 叶用顶点色兜底（卡片材质 vertexColors=false 时由贴图决定）
        colors = np.concatenate([bark_c, np.tile(leaf_col, (len(lv), 1))], axis=0)
        faces = np.concatenate([bark_f.astype(np.int64), lf], axis=0).astype(np.uint32)
        uvs = np.concatenate([np.zeros((nb, 2), np.float32),
                              luv64.astype(np.float32)], axis=0)
        nv = len(positions)
        rough = np.concatenate([np.full(nb, 0.86, np.float32),
                                np.full(len(lv), 0.62, np.float32)])
        trans = np.concatenate([np.zeros(nb, np.float32),
                                np.full(len(lv), 0.18, np.float32)])
        sheen = np.concatenate([np.zeros(nb, np.float32),
                                np.full(len(lv), 0.12, np.float32)])
        flex = np.concatenate([np.zeros(nb, np.float32), np.asarray(lflex, np.float32)])
        thick = np.concatenate([np.full(nb, 0.010, np.float32),
                                np.full(len(lv), 0.004, np.float32)])
        nlf = len(lf)
        card_kind = "needle" if leaf_style == "needle" else "broad"
    else:
        positions = bark_v
        normals = bark_n
        colors = bark_c
        faces = bark_f
        uvs = np.zeros((nb, 2), np.float32)
        nv = nb
        rough = np.full(nb, 0.86, np.float32)
        trans = np.zeros(nb, np.float32)
        sheen = np.zeros(nb, np.float32)
        flex = np.zeros(nb, np.float32)
        thick = np.full(nb, 0.010, np.float32)
        nlf = 0
        card_kind = ""
    n_faces = len(faces)
    mat_ranges = [(0, nbf, "stem")]
    if nlf:
        mat_ranges.append((nbf, n_faces, "leaf_quad"))
    groups_idx = [{"mat": "stem", "start": 0, "count": int(nbf * 3)}]
    if nlf:
        groups_idx.append({"mat": "leaf_quad", "start": int(nbf * 3), "count": int(nlf * 3)})

    mesh = SimpleNamespace(
        positions=np.ascontiguousarray(positions, np.float32),
        normals=np.ascontiguousarray(normals, np.float32),
        albedo=np.ascontiguousarray(colors, np.float32),
        faces=np.ascontiguousarray(faces, np.uint32),
        uvs=np.ascontiguousarray(uvs, np.float32),
        rough=rough.astype(np.float32), trans=trans.astype(np.float32),
        sheen=sheen.astype(np.float32), flex=flex.astype(np.float32),
        thickness=thick.astype(np.float32),
        tint=np.zeros((nv, 3), np.float32),
        mat_ranges=mat_ranges, kind="preview",
        n_verts=int(nv), n_faces=int(n_faces),
        _preview_mesh=True,
    )
    card_tex = ("/api/preview-card.png?kind=" + card_kind) if card_kind else ""
    extra = {
        "preview_only": True,
        "preview_mode": "light",
        "preview_card_kind": card_kind,
        "preview_card_tex": card_tex,
        "preview_leaf_style": leaf_style,
        "preview_leaf_proxy": "needle_sprig" if leaf_style == "needle" else "broad_leaf_card",
        "preview_note": "轻量预览：低模枝干管 + α 插片叶；不走逐叶真实网格/焊接/正式导出。",
        "preview_cache_hit": False,
        "preview_build_ms": round((t4 - t0) * 1000.0, 1),
        "n_leaves": int(n_leaf_est),
        "leaf_clusters": int(K),
        "n_branches": int(len(branches)),
        "branch_levels": bundle["branch_levels"],
        "n_spurs": 0,
        "n_pedicels": 0,
        "n_flowers": 0,
        "n_flower_units": 0,
        "flower_mode": "none",
        "flower_path": "preview_omitted",
        "leaf_mode": "preview_" + leaf_style,
        "leaf_proxy_mul": round(proxy_mul, 3),
        "groups": groups_idx,
        "preview_timings_ms": {
            "params": round((t1 - t0) * 1000.0, 1),
            "skeleton": bundle["ms_skeleton"],
            "leaves": round((t3 - t2) * 1000.0, 1),
            "bark": bundle["ms_bark"],
            "total": round((t4 - t0) * 1000.0, 1),
        },
    }
    with _CACHE_LOCK:
        _GEOM_CACHE[sig] = (mesh, extra)
        while len(_GEOM_CACHE) > _CACHE_LIMIT:
            _GEOM_CACHE.popitem(last=False)
    return mesh, dict(extra)