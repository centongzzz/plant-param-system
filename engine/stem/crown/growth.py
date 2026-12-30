# -*- coding: utf-8 -*-
"""包络驱动生长（SCA-lite）：形状由包络定，植物学由局部规则定。

分工（docs/209 §5）：
    全局层（形状）  —— 包络 r(y) + 吸引点点云：决定「枝朝哪、长多长」
    局部层（植物学）—— 叶序方位 / 分枝角 / 顶端优势 / 管径（Leonardo）：保留引擎既有语义

与引擎的差别（唯一改动点）：引擎把「枝朝哪、长多长」交给
    length = L × branch_length_ratio × (1 − length_taper·u)（engine/stem/stem.py:2164-2166）
    方向 = tilt_deg / azimuth（engine/stem/stem.py:1795）
    —— 全局标量，没有任何冠幅约束；本模块把这两件事交给包络 + 吸引点。

触界停止：枝端一旦越出包络 r(y) 即停（docs/209 层 B2）。
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np

from .attractors import PointGrid
from .envelope import CrownEnvelope

UP = np.array([0.0, 1.0, 0.0])


# ---------------------------------------------------------------- 参数
@dataclass
class CrownParams:
    """从 preset 的 stem 段抽出的**局部植物学规则**（不含任何冠形目标量）。"""

    tilt_deg: float = 50.0
    tilt_taper: float = 0.0
    branch_angle_deg: float = 50.0
    bud_arrangement: str = "alternate"
    branch_order: int = 2
    max_branches: int = 2000
    up_bias: float = 0.2
    branch_diameter_ratio: float = 0.55
    count: int = 1
    divergence_deg: float = 137.5
    # ── 以下全部直通 preset（stem / stem.assembly 同名键），crownlab 早期版本没读 ──
    trunk_spacing_mm: float = 0.0      # 主干出枝间距（stem.assembly.branch_spacing_mm）；0 ⇒ 用 node_spacing_ratio
    sub_length_ratio: float = 0.0      # 二级枝长 / 母枝长（stem.assembly.sub_branch_length_ratio）
    radial_jitter_deg: float = 0.0     # 方位抖动 σ（stem.assembly.radial_jitter_deg）
    tilt_jitter_deg: float = 0.0       # 仰角抖动 σ（stem.assembly.tilt_jitter_deg）
    up_bias_jitter: float = 0.0        # 向上偏置抖动 σ（stem.assembly.up_bias_jitter）


# ---------------------------------------------------------------- 骨架
@dataclass
class Branch:
    order: int
    azimuth_deg: float
    parent: int
    points: np.ndarray
    radii: np.ndarray
    base_radius_mm: float = 0.0
    children: list = field(default_factory=list)

    @property
    def tip(self):
        return self.points[-1]


@dataclass
class Skeleton:
    trunk_points: np.ndarray
    trunk_radii: np.ndarray
    branches: list

    def all_points(self):
        if not self.branches:
            return np.asarray(self.trunk_points, float).reshape(-1, 3)
        return np.vstack([np.asarray(self.trunk_points, float).reshape(-1, 3)]
                         + [b.points for b in self.branches])

    def all_radii(self):
        if not self.branches:
            return np.asarray(self.trunk_radii, float).reshape(-1)
        return np.concatenate([np.asarray(self.trunk_radii, float).reshape(-1)]
                              + [b.radii for b in self.branches])

    def branch_points(self):
        if not self.branches:
            return np.zeros((0, 3), float)
        return np.vstack([b.points for b in self.branches])

    def tips(self):
        if not self.branches:
            return np.zeros((0, 3), float)
        return np.asarray([b.tip for b in self.branches], float)


# ---------------------------------------------------------------- 工具
def _dir(az_deg: float, tilt_deg: float) -> np.ndarray:
    """方位角 + 仰角 → 单位方向（仰角 0 = 沿 +Y，90 = 水平）。"""
    t = math.radians(tilt_deg)
    a = math.radians(az_deg)
    return np.array([math.sin(t) * math.cos(a), math.cos(t), math.sin(t) * math.sin(a)], float)


def _dir_from(parent: np.ndarray, az_deg: float, ang_deg: float) -> np.ndarray:
    """以**母枝切线**为轴，按分枝角 ang 与绕轴方位 az 构图子枝初始方向。

    原先用世界系 `_dir(az, tilt)`：母枝一旦弯走，子枝与母枝的实际夹角
    就可能到 120°+，随后被 cone 约束硬夹回来 ⇒ 节点处出现**直角折弯**。
    改成相对母枝切线构造，子枝与母枝夹角恒等于 ang（植物学分枝角）。
    """
    t = np.asarray(parent, float)
    nt = float(np.linalg.norm(t))
    if nt < 1e-9:
        return _dir(az_deg, ang_deg)
    t = t / nt
    ref = np.array([0.0, 0.0, 1.0])
    if abs(float(np.dot(t, ref))) > 0.9:
        ref = np.array([1.0, 0.0, 0.0])
    u = np.cross(ref, t)
    u /= max(float(np.linalg.norm(u)), 1e-12)
    v = np.cross(t, u)
    a = math.radians(az_deg)
    g = math.radians(ang_deg)
    orth = math.cos(a) * u + math.sin(a) * v
    return math.cos(g) * t + math.sin(g) * orth


def _node_azimuths(arrangement: str, node_idx: int, cnt: int, base_deg: float = 0.0):
    """叶序方位（docs/176 T2 规则；语义同 engine/stem/stem.py:1612-1644）。"""
    arr = str(arrangement or "alternate")
    n = max(1, int(cnt))
    if arr == "opposite":
        if n == 1:
            return [base_deg]
        return [base_deg + 180.0 * k for k in range(n)]
    if arr == "decussate":
        base = base_deg + 180.0 * (node_idx % 2) + 90.0 * ((node_idx // 2) % 4)
        return [base + 180.0 * k for k in range(n)]
    if arr == "whorled":
        sides = max(n, 3)
        base = base_deg + (node_idx % sides) * (360.0 / sides) \
            + (node_idx // sides) * (360.0 / (2.0 * sides))
        return [base + (360.0 / sides) * k for k in range(n)]
    # alternate：黄金角递进（137.5°）
    return [base_deg + 137.5 * node_idx + 137.5 * k for k in range(n)]


def _trunk_nodes(trunk_pts, y_base: float, spacing_mm: float):
    """主干上出枝的节点（按**弧长**等距插值，且不早于冠基）。

    节点沿主干轴线**插值**取点（不直接用主网格环）—— 否则出枝密度会被
    主干网格分辨率卡死（实测银杏主干只有 23 个环 ⇒ 每节一枝，冠太稀）。
    返回 [(u, 点, 切线)]。
    """
    pts = np.asarray(trunk_pts, float).reshape(-1, 3)
    if len(pts) < 2:
        return []
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    total = float(s[-1])
    out = []
    step = max(float(spacing_mm), 1e-6)
    k = 0
    while k * step <= total:
        target = k * step
        i = int(np.searchsorted(s, target, side="right") - 1)
        i = min(max(i, 0), len(pts) - 2)
        den = max(float(s[i + 1] - s[i]), 1e-9)
        a = (target - float(s[i])) / den
        p = pts[i] + (pts[i + 1] - pts[i]) * a
        if p[1] < y_base:
            k += 1
            continue
        tan = pts[i + 1] - pts[i]
        n = float(np.linalg.norm(tan))
        tan = tan / n if n > 1e-9 else np.array([0.0, 1.0, 0.0])
        out.append((float(p[1]), p, tan))
        k += 1
    return out


def _limit_angle(d: np.ndarray, ref: np.ndarray, max_deg: float) -> np.ndarray:
    """把 d 限制在相对 ref 的角度上限内（植物学分枝角约束）。"""
    nrm = float(np.linalg.norm(ref))
    if nrm < 1e-9:
        return d
    ref_u = ref / nrm
    c = float(np.clip(np.dot(d, ref_u), -1.0, 1.0))
    ang = math.degrees(math.acos(c))
    if ang <= max_deg:
        return d
    axis = np.cross(ref_u, d)
    if float(np.linalg.norm(axis)) < 1e-9:
        return ref_u.copy()
    axis /= np.linalg.norm(axis)
    k = math.radians(ang - max_deg)
    out = ref_u * math.cos(k) + np.cross(axis, ref_u) * math.sin(k)
    n = float(np.linalg.norm(out))
    return out / n if n > 1e-9 else d


# ---------------------------------------------------------------- 生长
def grow_crown(trunk_pts, trunk_radii, env: CrownEnvelope, attractors, params: CrownParams,
                cfg: dict, seed: int):
    """→ Skeleton。确定性：同 (params, env, attractors, seed) ⇒ 同骨架。"""
    trunk_pts = np.asarray(trunk_pts, float).reshape(-1, 3)
    trunk_radii = np.asarray(trunk_radii, float).reshape(-1)
    H = float(env.height_mm)
    step = float(cfg["growth"]["step_ratio"]) * H
    infl = float(cfg["growth"]["influence_ratio"]) * H
    kill = float(cfg["growth"]["kill_ratio"]) * H
    max_steps = int(cfg["growth"]["max_steps_per_branch"])
    node_spacing = float(cfg["growth"]["node_spacing_ratio"]) * H
    w_att = float(cfg["growth"]["attract_weight"])
    w_keep = float(cfg["growth"]["keep_weight"])
    w_up = float(cfg["growth"]["up_weight"])
    w_env_w = float(cfg["growth"]["envelope_weight"])
    max_ang = float(cfg["growth"]["max_tilt_from_parent_deg"])
    child_p = float(cfg["growth"]["child_spawn_prob"])
    diverg = float(cfg["growth"]["divergence_deg"])
    r_ratio = float(cfg["growth"]["branch_radius_ratio"])
    tip_ratio = float(cfg["growth"]["branch_tip_ratio"])
    leonardo = float(cfg["growth"]["leonardo_exponent"])
    az_jit = float(cfg["growth"]["child_azimuth_jitter_deg"])
    gate_order = int(cfg["growth"]["envelope_gate_order"])
    twig_len = float(cfg["growth"]["twig_len_ratio"]) * H
    up_decay = float(cfg["growth"]["up_bias_decay_ratio"]) * H
    max_turn = float(cfg["growth"]["max_turn_per_step_deg"])
    cap = min(int(params.max_branches), int(cfg["growth"]["crown_branch_budget"]))
    jit_az = float(params.radial_jitter_deg)
    jit_tilt = float(params.tilt_jitter_deg)
    jit_up = float(params.up_bias_jitter)
    sub_ratio = float(params.sub_length_ratio)
    trunk_sp = float(params.trunk_spacing_mm) or node_spacing
    probs = [float(v) for v in cfg["growth"]["child_spawn_prob_by_order"]]

    grid = PointGrid(attractors, cell=max(infl, 1e-6))
    active = np.ones(len(attractors), bool)
    rng = np.random.default_rng(int(seed))
    branches = []

    queue = deque()
    for ni, (uy, pt, tan) in enumerate(_trunk_nodes(trunk_pts, env.y_base, trunk_sp)):
        u = float(uy) / max(H, 1e-9)
        pr = float(np.interp(uy, trunk_pts[:, 1], trunk_radii))
        for az in _node_azimuths(params.bud_arrangement, ni, params.count,
                                 base_deg=float(params.branch_angle_deg) * 0.0):
            tilt = params.tilt_deg * (1.0 + params.tilt_taper * (0.5 - u))
            # 抖动直接取 preset：方位/仰角/向上偏置三路都按 σ 高斯扰动
            _az = az + (float(rng.normal(0.0, jit_az)) if jit_az > 0.0 else 0.0)
            _tl = tilt + (float(rng.normal(0.0, jit_tilt)) if jit_tilt > 0.0 else 0.0)
            _ub = w_up * (1.0 + (float(rng.normal(0.0, jit_up)) if jit_up > 0.0 else 0.0))
            queue.append((pt, tan.copy(), _az, _tl, 1, -1, pr, 0.0, _ub))

    while queue:
        start, pdir, az, tilt, order, parent_idx, parent_r, max_len, w_up_b = queue.popleft()
        if len(branches) >= cap:
            break
        br, kids = _grow_one(start, pdir, az, tilt, order, parent_idx, parent_r,
                             env, attractors, grid, active, cfg, rng,
                             step, infl, kill, max_steps, w_att, w_keep, w_up,
                             max_ang, child_p, diverg, r_ratio, int(params.branch_order),
                             w_env_w, node_spacing, az_jit,
                             gate_order, twig_len, probs, max_len, w_up_b, sub_ratio,
                             up_decay, max_turn)
        if br is None:
            continue
        idx = len(branches)
        branches.append(br)
        if parent_idx >= 0:
            branches[parent_idx].children.append(idx)
        for k in kids:
            k = list(k)
            k[5] = idx          # 子枝的父枝索引
            queue.append(tuple(k))

    _apply_pipe_model(branches, leonardo, r_ratio, tip_ratio)
    return Skeleton(trunk_points=trunk_pts, trunk_radii=trunk_radii, branches=branches)


def _grow_one(start, pdir, az, tilt, order, parent_idx, parent_r, env, attractors,
              grid, active, cfg, rng, step, infl, kill, max_steps,
              w_att, w_keep, w_up, max_ang, child_p, diverg, r_ratio, max_order,
              w_env_w, node_spacing=0.0, az_jit=0.0,
              gate_order=2, twig_len=1e18, probs=(0.55, 0.30),
              max_len=0.0, w_up_b=None, sub_ratio=0.0, up_decay=0.0,
              max_turn=0.0):
    """单根枝的生长（SCA 步进 + 触界停止）；返回 (Branch, 子枝规格列表)。"""
    d = _dir_from(pdir, az, tilt)      # 相对母枝切线，夹角恒 = tilt
    pts = [np.asarray(start, float)]
    kids = []
    tip = pts[0]
    n_child = 0
    s_acc = 0.0          # 沿枝累计弧长（侧芽出枝的间距判据）
    last_child_s = 0.0   # 上一次出次级枝时的弧长
    droop_rad = math.radians(float(env.droop_deg))
    for _ in range(max_steps):
        ai, _dist = grid.nearest(tip, infl, active)
        w = None
        if ai >= 0:
            to_a = attractors[ai] - tip
            n = float(np.linalg.norm(to_a))
            if n > 1e-9:
                cand = to_a / n
                if float(np.dot(cand, d)) > -0.25:      # 不往回折（避免自缠绕）
                    w = cand
        # **包络牵引**：朝当前高度上、本方位方向的包络边界走（形状约束的兜底；
        # 没有它，窄冠（锥形）会因为吸引点够不着而长成「一根棍」）。
        r_tip = math.hypot(float(tip[0]), float(tip[2]))
        r_env = float(env.radius_at(float(tip[1])))
        w_env = None
        if r_env > r_tip + 1e-6:
            az_dir = np.array([math.cos(math.radians(az)), 0.0,
                                math.sin(math.radians(az))], float)
            w_env = az_dir
        if w is None:
            _wup = (w_up if w_up_b is None else w_up_b)
            if up_decay > 0.0:
                _wup *= max(0.0, 1.0 - s_acc / up_decay)
            steer = w_keep * d + _wup * UP
        else:
            _wup2 = (w_up if w_up_b is None else w_up_b)
            if up_decay > 0.0:
                _wup2 *= max(0.0, 1.0 - s_acc / up_decay)
            steer = w_att * w + w_keep * d + _wup2 * UP
        # 向外张开只给一、二级枝（三级以上自由生长，避免冠内拉成网格）
        if w_env is not None and order <= gate_order:
            steer = steer + w_env_w * w_env
        nrm = float(np.linalg.norm(steer))
        if nrm < 1e-9:
            break
        steer = steer / nrm
        steer = _limit_angle(steer, pdir, max_ang)
        # 每步转角上限：以**当前方向**为基准做平滑，否则节点处出现折线（§自然度）
        if max_turn > 0.0:
            steer = _limit_angle(steer, d, max_turn)
        if droop_rad > 0.0:
            h = math.hypot(steer[0], steer[2])
            if h > 1e-6:
                steer = steer - np.array([0.0, math.tan(droop_rad) * h, 0.0])
                nrm = float(np.linalg.norm(steer))
                steer = steer / nrm if nrm > 1e-9 else steer
        d = steer
        nxt = tip + d * step
        if nxt[1] > env.y_top or nxt[1] < 0.0:
            break
        # 触界停止：**只对主干与一、二级枝**（order ≤ envelope_gate_order）生效。
        #   三级以上是末级细枝，包络不管——管了就会被撑到冠缘，冠内被填成实心。
        if order <= gate_order and math.hypot(nxt[0], nxt[2]) > float(env.radius_at(nxt[1])):
            break
        # 末级枝自带长度上限（逐级递减），替代包络约束
        if order > gate_order and (s_acc + step) >= twig_len:
            break
        # 二级枝长 = 母枝长 × sub_branch_length_ratio（preset 值），一级枝不限（由包络截）
        if max_len > 0.0 and (s_acc + step) >= max_len:
            break
        pts.append(nxt)
        tip = nxt
        s_acc += step
        if ai >= 0 and float(np.linalg.norm(attractors[ai] - tip)) <= kill:
            active[ai] = False          # 吸引点只做空间占用标记，不再决定分枝拓扑
        # **侧芽出枝**（植物学口径）：沿枝按 node_spacing 生次级枝，
        #   不是「长到吸引点才分叉」——后者会让拓扑变成稀疏的鱼骨。
        if order < max_order and (s_acc - last_child_s) >= node_spacing:
            last_child_s = s_acc
            _p = float(probs[min(max(order - 1, 0), len(probs) - 1)])
            if rng.random() < _p:
                n_child += 1
                _jaz = az + diverg * float(n_child) + float(rng.normal(0.0, az_jit))
                _cap = float(sub_ratio) * float(s_acc) if sub_ratio > 0.0 else 0.0
                kids.append((tip.copy(), d.copy(), _jaz, tilt,
                             order + 1, -1, 0.0, _cap, w_up_b))
    if len(pts) < 2:
        return None, []
    arr = np.asarray(pts, float)
    br = Branch(order=int(order), azimuth_deg=float(az % 360.0), parent=int(parent_idx),
                points=arr, radii=np.zeros(len(arr), float),
                base_radius_mm=float(parent_r) * float(r_ratio))
    return br, kids


def _apply_pipe_model(branches, exponent: float, r_ratio: float, tip_ratio: float):
    """管径法则（Leonardo / pipe model，docs/209 层 B3）：D^e = Σ d^e。

    两遍：
      A 自上而下 —— 给每枝一个正的基准半径（子枝 ≥ 父枝 × ratio）
      B 自下而上 —— 按子树截面面积守恒抬升母枝半径（子枝先于母枝处理）
    只做 A 会让末级枝半径为 0；只做 B 会让无子枝的末级枝半径为 0。
    """
    e = float(exponent)
    # ---- A：自上而下 ----
    for i in sorted(range(len(branches)), key=lambda k: branches[k].order):
        b = branches[i]
        if b.parent >= 0:
            p = branches[b.parent]
            b.base_radius_mm = max(b.base_radius_mm, p.base_radius_mm * float(r_ratio))
        if b.base_radius_mm <= 0.0:
            b.base_radius_mm = 1.0
    # ---- B：自下而上（Leonardo） ----
    for i in sorted(range(len(branches)), key=lambda k: -branches[k].order):
        b = branches[i]
        if not b.children:
            continue
        s = 0.0
        for k in b.children:
            s += (branches[k].base_radius_mm ** e)
        if s > 0.0:
            b.base_radius_mm = max(b.base_radius_mm, s ** (1.0 / e))
    # ---- 沿枝的半径剖面 ----
    for b in branches:
        u = np.linspace(0.0, 1.0, len(b.points))
        b.radii = b.base_radius_mm * (1.0 - (1.0 - float(tip_ratio)) * u)
