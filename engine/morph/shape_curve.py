# -*- coding: utf-8 -*-
"""形状曲线（shape curve）：把「弯曲形状」从几个滑杆变成可编辑的曲线。

**动机**（2026-11-03 振东）：滑杆只能表达"最弯的地方在哪"这类**单参数**分布，
想要更自由的形态（例如基部强弯、中段直、先端反弯）就得能直接画曲线。
做法与 Blender F-Curve / CSS cubic-bezier 一致：关键点 + Catmull-Rom 插值。

**参数格式**（数据层是字符串，见 `Sources.longitudinal_curve` /
`Sources.transverse_curve`）：

    "v1:val1,v2:val2,..."

* `v` ∈ [0,1] —— 位置（纵向：0=基部 1=先端；横向：0=左缘 0.5=中脉 1=右缘）
* `val` ∈ [-1,1] —— **归一化形状**（最终曲率 = val × 对应滑杆的幅度）
* **空串 = 滑杆模式**（用滑杆公式，几何逐位不变）

曲线值是**形状**而非绝对曲率：幅度仍由「纵向生长差 / 左右生长差」滑杆控制。
"""
from __future__ import annotations

import numpy as np

# 曲线点位上限（与前端一致，防止手滑写出一万点）
MAX_POINTS = 12


def parse_curve_slopes(text: str) -> list[float | None]:
    """解析每点的**显式切线**（斜率 dy/dv），与 `parse_curve` 同序同长。

    格式：`"v:val[:slope]"` —— 老数据（只有 v:val）⇒ 全部 None（走 PCHIP）。
    有 slope ⇒ 用**立方 Hermite**（切线显式）⇒ **加点不改变曲线形状**
    （贝塞尔式：插入点取样当前曲线的 y 与斜率 ⇒ 形状不变且处处切线连续）。
    """
    if not text:
        return []
    out: list[float | None] = []
    for chunk in str(text).strip().split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        parts = chunk.split(":")
        if len(parts) < 2:
            continue
        try:
            v = float(parts[0])
        except Exception:
            continue
        try:
            val = float(parts[1])
        except Exception:
            continue
        sl = None
        if len(parts) >= 3:
            try:
                sl = float(parts[2])
            except Exception:
                sl = None
        out.append(sl)
    return out


def parse_curve(text: str) -> list[tuple[float, float]]:
    """解析 `'v:val,v:val,...'` → `[(v, val), ...]`（升序、去重、范围夹取）。

    **容错**：任何非法输入都退化成 `[]`（= 滑杆模式），不抛异常。
    """
    if not text:
        return []
    try:
        raw = str(text).strip()
        if not raw:
            return []
        pts: list[tuple[float, float]] = []
        for chunk in raw.split(","):
            chunk = chunk.strip()
            if not chunk:
                continue
            if ":" not in chunk:
                continue
            # **容忍第三段（显式切线）**："v:val[:slope]"
            # （此前 split(":",1) 遇到 3 段会 float() 抛错 ⇒ 整条曲线退化成滑杆模式）
            parts = chunk.split(":")
            v = float(parts[0])
            val = float(parts[1])
            if not (np.isfinite(v) and np.isfinite(val)):
                continue
            v = min(max(v, 0.0), 1.0)
            val = min(max(val, -1.0), 1.0)
            pts.append((v, val))
        if len(pts) < 2:
            return []
        # 同一 v 只保留最后一个；按 v 升序
        dedup: dict[float, float] = {}
        for v, val in pts:
            dedup[v] = val
        pts = sorted(dedup.items())
        if len(pts) < 2:
            return []
        if len(pts) > MAX_POINTS:
            pts = pts[:MAX_POINTS]
        return pts
    except Exception:
        return []


def _pchip_slopes(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """PCHIP（Fritsch–Carlson 单调三次 Hermite）的节点切线。

    **为什么不用 Catmull-Rom**：Catmull-Rom 在**点间距不均**时切线不匹配，
    会产生**过冲（overshoot）**与折角 —— 表现为
    ① 曲线不平滑 ② 动一个点的 Y 值，别处也跟着大幅变化（2026-11-03 反馈）。
    PCHIP 保证**单调性**（无过冲）且切线连续 ⇒ 响应局部、可预期。
    """
    n = len(x)
    if n < 2:
        return np.zeros(n)
    h = np.diff(x)
    d = np.diff(y) / np.where(h > 1e-12, h, 1.0)
    m = np.zeros(n)
    if n == 2:
        m[0] = m[1] = d[0]
        return m
    # 端点：单边三点公式（Fritsch–Carlson）
    def _end(h0, h1, d0, d1):
        s = ((2.0 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
        if s * d0 <= 0.0:
            return 0.0
        if abs(s) > 3.0 * abs(d0):
            return 3.0 * d0
        return s
    m[0] = _end(h[0], h[1], d[0], d[1])
    m[-1] = _end(h[-1], h[-2], d[-1], d[-2])
    # 内部节点：加权调和平均（保单调）
    for i in range(1, n - 1):
        if d[i - 1] * d[i] <= 0.0:
            m[i] = 0.0
        else:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    return m



def _catmull_rom_eval(pts, xq):
    """**向心 Catmull-Rom**（α=0.5）插值求值。

    为什么不用 PCHIP：PCHIP 在**局部极值处会压平**（斜率置 0）⇒ 曲线
    看起来"顿一下"，不满足"加点自动平滑"；且加点的邻域形状变化大。
    向心 Catmull-Rom：过节点、C1 连续、不过冲、点距不均也不出尖点
    （centripetal 参数化保证无自交/尖点）。

    与前端 `web/index.html` 的 `catmullRom` **逐位一致**（同一套算式）。
    """
    P = np.asarray(pts, dtype=np.float64)
    v = P[:, 0]
    y = P[:, 1]
    n = len(P)
    if n == 1:
        return np.full_like(xq, y[0])
    out = np.empty_like(xq)
    xq = np.clip(xq, v[0], v[-1])
    for i in range(n - 1):
        msk = (xq >= v[i]) & ((xq <= v[i + 1]) if i == n - 2 else (xq < v[i + 1]))
        if not np.any(msk):
            continue
        # 端点处复制控制点（自然延拓）
        p0 = P[i - 1] if i - 1 >= 0 else P[i]
        p1 = P[i]
        p2 = P[i + 1]
        p3 = P[i + 2] if i + 2 < n else P[i + 1]
        # **向心参数化** t 增量 = |ΔP|^0.5
        def _dt(a, b):
            d = float(np.hypot(b[0] - a[0], b[1] - a[1]))
            return max(d ** 0.5, 1e-12)
        t0 = 0.0
        t1 = t0 + _dt(p0, p1)
        t2 = t1 + _dt(p1, p2)
        t3 = t2 + _dt(p2, p3)
        t = t1 + (xq[msk] - v[i]) / max(float(v[i + 1] - v[i]), 1e-12) * (t2 - t1)
        A1 = ((t1 - t) / (t1 - t0))[:, None] * p0 + ((t - t0) / (t1 - t0))[:, None] * p1
        A2 = ((t2 - t) / (t2 - t1))[:, None] * p1 + ((t - t1) / (t2 - t1))[:, None] * p2
        A3 = ((t3 - t) / (t3 - t2))[:, None] * p2 + ((t - t2) / (t3 - t2))[:, None] * p3
        B1 = ((t2 - t) / (t2 - t0))[:, None] * A1 + ((t - t0) / (t2 - t0))[:, None] * A2
        B2 = ((t3 - t) / (t3 - t1))[:, None] * A2 + ((t - t1) / (t3 - t1))[:, None] * A3
        C = ((t2 - t) / (t2 - t1))[:, None] * B1 + ((t - t1) / (t2 - t1))[:, None] * B2
        out[msk] = C[:, 1]
    return out

def eval_curve(pts: list[tuple[float, float]], x, slopes=None) -> np.ndarray:
    """**PCHIP（单调三次 Hermite）**插值求值。

    前端曲线绘制用**同一套**算法（`web/index.html` 的 `curveEval`），
    保证「画的」与「算的」一致。

    Args:
        pts: `parse_curve` 的结果（至少 2 点，v 升序）
        x:   标量或数组，查询位置（会被夹到 [v0, v_last]）
    Returns:
        与 x 同形的 float 数组
    """
    xa = np.atleast_1d(np.asarray(x, dtype=np.float64))
    if len(pts) < 2:
        return np.zeros_like(xa)
    P = np.asarray(pts, dtype=np.float64)
    v = P[:, 0]
    y = P[:, 1]
    if slopes is not None and len(slopes) == len(P) and any(
            sl is not None for sl in slopes):
        # **显式切线模式**（贝塞尔式）：有切线的点用它，没切线的点用 PCHIP 推导
        m = list(_pchip_slopes(v, y))
        for i, sl in enumerate(slopes):
            if sl is not None:
                m[i] = float(sl)
        m = np.asarray(m, dtype=np.float64)
    else:
        # **默认：向心 Catmull-Rom**（平滑、无极值压平）
        return _catmull_rom_eval(pts, xa)
    out = np.empty_like(xa)
    xq = np.clip(xa, v[0], v[-1])
    for i in range(len(P) - 1):
        msk = (xq >= v[i]) & (xq <= v[i + 1] if i == len(P) - 2 else xq < v[i + 1])
        if not np.any(msk):
            continue
        h = v[i + 1] - v[i]
        t = (xq[msk] - v[i]) / h if h > 1e-12 else np.zeros(int(msk.sum()))
        t2 = t * t
        t3 = t2 * t
        h00 = 2 * t3 - 3 * t2 + 1
        h10 = t3 - 2 * t2 + t
        h01 = -2 * t3 + 3 * t2
        h11 = t3 - t2
        out[msk] = (h00 * y[i] + h10 * h * m[i]
                    + h01 * y[i + 1] + h11 * h * m[i + 1])
    miss = np.isnan(out)
    if np.any(miss):
        out[miss] = y[0]
    return out
