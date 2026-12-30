# -*- coding: utf-8 -*-
"""树冠包络（CrownEnvelope）：把「冠形」从涌现结果变成显式目标。

为什么需要（docs/209 §2 缺口 2）：
    引擎只有标量冠/高比 + 全局枝长梯度（engine/stem/stem.py:1567-1590、1647-1706），
    枝端不受任何包络约束 ⇒ 个别枝挑出、冠层空心、冠形（vase/rounded/conical）
    只能靠人手凑 length_taper / tilt_taper。

本模块的约定：
    · 冠幅口径与引擎一致：冠幅 = max(ptp(X), ptp(Z))，株高 = ptp(Y)
      （engine/stem/stem.py:1604-1609）；故 R_max = crown_ratio × 株高 / 2
    · 剖面控制点（t, w）全部在 data/crown_profiles.json —— 代码里不写形态数字
    · t = 冠内归一化高度（0 = 冠基 = 裸干段顶，1 = 冠顶 = 株高）
    · w = 归一化半径（该形态最大半径处 w = 1）
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

_DATA = Path(__file__).resolve().parent / "data"
_PROFILES = json.loads((_DATA / "crown_profiles.json").read_text(encoding="utf-8"))
FORMS = tuple(_PROFILES["forms"].keys())


def form_profile(form: str):
    """→ (xs, ys)：该形态的剖面控制点。"""
    f = _PROFILES["forms"].get(str(form))
    if f is None:
        raise KeyError("未知 crown_form：%r（可用：%s）" % (form, ", ".join(FORMS)))
    pts = f["profile"]
    return np.array([p[0] for p in pts], float), np.array([p[1] for p in pts], float)


def form_target_ratio(form: str) -> float:
    """该形态的**规范**目标冠/高（与引擎 stem.coef.crown_form_<form>_ratio 同值，见 tests）。"""
    f = _PROFILES["forms"].get(str(form))
    if f is None:
        raise KeyError("未知 crown_form：%r" % (form,))
    return float(f.get("target_ratio", 0.0))


def form_droop_deg(form: str) -> float:
    f = _PROFILES["forms"].get(str(form))
    return float((f or {}).get("droop_deg", 0.0))


# ---------------------------------------------------------------- 插值
def _pchip_slopes(xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Fritsch–Carlson 单调三次插值斜率（不过冲、不外插）。"""
    n = len(xs)
    if n == 2:
        return np.array([(ys[1] - ys[0]) / (xs[1] - xs[0])] * 2, float)
    h = np.diff(xs)
    d = np.diff(ys) / h
    m = np.zeros(n, float)
    for i in range(1, n - 1):
        if d[i - 1] * d[i] <= 0.0:
            m[i] = 0.0
        else:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])

    def _end(h0, h1, d0, d1):
        mm = ((2.0 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
        if mm * d0 <= 0.0:
            return 0.0
        if abs(mm) > 3.0 * abs(d0):
            return 3.0 * d0
        return mm

    m[0] = _end(h[0], h[1], d[0], d[1])
    m[-1] = _end(h[-1], h[-2], d[-1], d[-2])
    return m


def _pchip_eval(xs, ys, m, x):
    """向量化 Hermite 求值。"""
    x = np.atleast_1d(np.asarray(x, float))
    idx = np.clip(np.searchsorted(xs, x) - 1, 0, len(xs) - 2)
    h = xs[idx + 1] - xs[idx]
    t = (x - xs[idx]) / h
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return h00 * ys[idx] + h10 * h * m[idx] + h01 * ys[idx + 1] + h11 * h * m[idx + 1]


# ---------------------------------------------------------------- 包络
@dataclass
class CrownEnvelope:
    """隐式冠包络：给定高度 y 给出该高度允许的最大水平半径。

    参数（全部来自档案/数据层，代码不写死）：
        form         crown_form 枚举（none/conical/columnar/ovoid/rounded/vase/weeping）
        height_mm    株高（= 冠顶高度；包络上界 = 株高）
        crown_ratio  目标冠/高（冠幅 ÷ 株高）；冠幅 = 2 × r_max
        base_ratio   冠基起始高度比例（= assembly.start_ratio，裸干段）
        top_ratio    冠顶截断比例（默认 1.0 = 到株高）
    """

    form: str = "none"
    height_mm: float = 1000.0
    crown_ratio: float = 0.95
    base_ratio: float = 0.0
    top_ratio: float = 1.0

    _xs: np.ndarray = field(init=False, repr=False, default=None)
    _ys: np.ndarray = field(init=False, repr=False, default=None)
    _m: np.ndarray = field(init=False, repr=False, default=None)

    def __post_init__(self):
        self.form = str(self.form)
        if self.form not in FORMS:
            raise KeyError("未知 crown_form：%r（可用：%s）" % (self.form, ", ".join(FORMS)))
        self.height_mm = float(self.height_mm)
        self.crown_ratio = float(self.crown_ratio)
        self.base_ratio = float(self.base_ratio)
        self.top_ratio = float(self.top_ratio)
        if self.height_mm <= 0.0:
            raise ValueError("株高必须 > 0")
        if self.crown_ratio <= 0.0:
            raise ValueError("冠/高必须 > 0（crown_ratio=0 表示无冠形目标，不该建包络）")
        self._xs, self._ys = form_profile(self.form)
        self._m = _pchip_slopes(self._xs, self._ys)
        self.y_base = self.base_ratio * self.height_mm
        self.y_top = self.top_ratio * self.height_mm
        self.crown_span = max(self.y_top - self.y_base, 1e-9)
        # 冠幅 = 2 × r_max（口径同 engine/stem/stem.py:1604-1609）
        self.r_max = 0.5 * self.crown_ratio * self.height_mm
        self.droop_deg = form_droop_deg(self.form)
        # ⚠ 2026-11-29 性能：`radius_at` 在 `_crown_env_limit` 里被调用 13 万次/次构建
        #   （每根枝按 7.5mm 步进测包络），每次一次 PCHIP（纯 Python）⇒ 3.8 s。
        #   这里在构造时把剖面预算成 LUT（2048 点，误差 <1e-3 mm），radius_at 改 np.interp。
        _n = 2048
        self._lut_t = np.linspace(0.0, 1.0, _n)
        self._lut_w = np.clip(_pchip_eval(self._xs, self._ys, self._m, self._lut_t), 0.0, 1.0)

    # ---- 剖面 ----
    def profile_w(self, t):
        """归一化剖面 w(t)：t∈[0,1] → w∈[0,1]（外插端夹紧）。"""
        t = np.clip(np.atleast_1d(np.asarray(t, float)), 0.0, 1.0)
        return np.clip(_pchip_eval(self._xs, self._ys, self._m, t), 0.0, 1.0)

    def radius_at(self, y):
        """高度 y 处的包络半径（mm）；冠外为 0。标量入参 ⇒ 标量返回。

        ⚠ 2026-11-29：走构造时预建的 LUT（`np.interp`，C 速度），不再逐次 PCHIP。
        与 PCHIP 的偏差 < 1e-3 mm（2048 点），几何不可见。
        """
        arr = np.asarray(y, float)
        scalar = bool(arr.ndim == 0)
        y = np.atleast_1d(arr)
        t = (y - self.y_base) / self.crown_span
        w = np.interp(t, self._lut_t, self._lut_w, left=0.0, right=0.0)
        w = np.where((y >= self.y_base) & (y <= self.y_top), w, 0.0)
        out = self.r_max * w
        return float(out[0]) if scalar else out

    def contains(self, pts, tol_mm: float = 0.0):
        """点集是否落在包络内（返回逐点 bool 数组）。"""
        p = np.atleast_2d(np.asarray(pts, float))
        r = np.hypot(p[:, 0], p[:, 2])
        lim = self.radius_at(p[:, 1]) + float(tol_mm)
        ok = (p[:, 1] >= self.y_base - tol_mm) & (p[:, 1] <= self.y_top + tol_mm) & (r <= lim)
        return ok

    # ---- 采样辅助 ----
    def sample_interior(self, n: int, rng, margin_mm: float = 0.0):
        """在包络内均匀采样 n 个点（拒绝采样，确定性由 rng 决定）。"""
        out = []
        guard = 0
        r_lim = max(self.r_max - margin_mm, 1e-6)
        while len(out) < n and guard < 200:
            guard += 1
            m = max(n * 3, 16)
            y = rng.uniform(self.y_base + margin_mm, self.y_top - margin_mm, m)
            rr = r_lim * np.sqrt(rng.uniform(0.0, 1.0, m))
            th = rng.uniform(0.0, 2.0 * np.pi, m)
            cand = np.stack([rr * np.cos(th), y, rr * np.sin(th)], axis=1)
            ok = self.contains(cand, tol_mm=0.0)
            if margin_mm > 0.0:
                ok &= np.hypot(cand[:, 0], cand[:, 2]) <= self.radius_at(cand[:, 1]) - margin_mm
            for q in cand[ok]:
                out.append(q)
                if len(out) >= n:
                    break
        return np.asarray(out[:n], float).reshape(-1, 3)

    def shell_volume(self, bins: int = 64) -> float:
        """包络体积（mm³，数值积分）。"""
        y = np.linspace(self.y_base, self.y_top, int(bins))
        r = self.radius_at(y)
        return float(np.sum(np.pi * r * r) * (self.crown_span / max(len(y) - 1, 1)))

    def profile_table(self, bins: int = 12):
        """→ [(t, w_target, r_target_mm)] 供探针与报告使用。"""
        t = np.linspace(0.0, 1.0, int(bins))
        w = self.profile_w(t)
        return [(float(tt), float(ww), float(self.r_max * ww))
                for tt, ww in zip(t, w)]
