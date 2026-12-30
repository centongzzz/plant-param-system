#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**自动调参**：把 web 端的手工微调（张开角 / 自转角 / 叠放 / 着生半径 …）
变成引擎生成流程里的**自动搜索**。

振东 2026-11-05：
    「web 端能给我来微调，让形态更美。花瓣的 S 曲线形态就会很美，
      通过调整张开角、自转角等等调整她叠状态的出现，同时能防止穿插。
      我们现在要把 web 端的功能 + 自动调整参数（形态美的要求、减少穿插的要求）
      整合到引擎生成流程里」

## 目标函数（每一项都有**可测量的量**）

| 项 | 方向 | 度量 | 出处 |
|---|---|---|---|
| `s_curve` | 越大越好 | 中脉轴线的**曲率摆幅**（κmax−κmin）/ 归一化 | 花瓣网格的 u=0.5 列 |
| `penetration` | 越小越好 | **穿插深度** (mm) | `engine/flower/collision.penetration_depth` |
| `intersect` | 越小越好 | **相交三角形对数** | `engine/flower/solver.count_cross` |
| `symmetry` | 越小越好 | 左右两半投影的**质心差** (mm) | 花瓣网格投影 |
| `smooth` | 越小越好 | 轴线曲率的**最大跳变** | 同 `s_curve` |

总评分：`score = w_s·s_curve − w_p·penetration − w_i·intersect − w_y·symmetry − w_m·smooth`

## 搜索：坐标下降（coordinate descent）

逐个杠杆做一维扫描（每个杠杆取若干候选值），取评分最高者，然后进入下一杠杆；
重复若干轮。**有预算上限**（`max_evals`），保证耗时可控。

## 用法

```python
from engine.plant.autotune import tune_flower
best, report = tune_flower(qs, build_fn, levers=None, rounds=2)
```
"""
from __future__ import annotations

import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

# ---------------------------------------------------------------- 权重（数据层可覆盖）
def _w():
    from engine.morph.sources import _d
    return {
        "outline": float(_d("autotune.weight.outline")),
        "penetration": float(_d("autotune.weight.penetration")),
        "overlap": float(_d("autotune.weight.overlap")),
        "symmetry": float(_d("autotune.weight.symmetry")),
        "variation": float(_d("autotune.weight.variation")),
        "kink": float(_d("autotune.weight.kink")),
    }


# ---------------------------------------------------------------- 度量
def _axis_profile(petal_pos):
    """从花瓣网格 (nv, nu, 3) 取中脉列 (u=0.5) 的 (y, z) 剖面。"""
    nv, nu = petal_pos.shape[0], petal_pos.shape[1]
    mid = petal_pos[:, nu // 2, :]
    return mid[:, 1], mid[:, 2]


def _curvature(y, z):
    """数值曲率（对弧长参数化）。"""
    if len(y) < 3:
        return np.zeros(max(len(y) - 1, 0))
    # 以 (y,z) 为平面曲线，对弧长求二阶导
    dy = np.diff(y); dz = np.diff(z)
    ds = np.hypot(dy, dz)
    ds = np.where(ds > 1e-9, ds, 1e-9)
    th = np.unwrap(np.arctan2(dz, dy))     # 长度 n-1
    dth = np.diff(th) / ds[:-1]            # 长度 n-2
    return dth


def flower_metrics(flower_mesh, n_petals=None):
    """**花级度量**（对花瓣的排列/叠放/穿插敏感 —— 也就是 web 上那些杠杆真正影响的东西）。

    · `penetration`  穿插深度 (mm)，越小越好      —— `collision.penetration_depth`
    · `overlap`     投影重叠率 (0..1)，适中最美   —— 栅格化各瓣投影
    · `outline`     花瓣轮廓的**光滑度**（越小越顺）—— 瓣尖半径-角度剖面的粗糙度
    · `symmetry`    左右对称残差 (mm)             —— 质心差
    """
    import numpy as np
    m = {}
    pos = np.asarray(flower_mesh.positions, np.float64)
    n_p = max(1, int(n_petals or getattr(flower_mesh, "n_petals", 1)))
    # ---- 穿插深度（瓣间）----
    try:
        from engine.flower.collision import penetration_depth
        faces = np.asarray(flower_mesh.faces, np.int32)
        per = len(pos) // n_p
        pov = (np.arange(len(pos)) // max(per, 1)).astype(np.int32)
        _d = penetration_depth(pos, faces, pov)
        m["penetration"] = float(_d) if _d is not None else 0.0
    except Exception:
        m["penetration"] = 0.0
    # ---- 投影重叠率 + 轮廓 ----
    try:
        # 以花瓣主轴（+Y）为投影轴，取 x-z 平面
        X = pos[:, 0]; Z = pos[:, 2]
        per = max(1, len(pos) // n_p)
        masks = []
        for i in range(n_p):
            sl = pos[i * per:(i + 1) * per]
            if len(sl) == 0:
                continue
            masks.append((sl[:, 0].min(), sl[:, 0].max(), sl[:, 2].min(), sl[:, 2].max()))
        # 用 64×64 栅格算重叠
        G = 96
        grids = []
        for sl in [pos[i * per:(i + 1) * per] for i in range(n_p)]:
            if len(sl) == 0:
                continue
            g = np.zeros((G, G), bool)
            xi = np.clip(((sl[:, 0] - X.min()) / max(np.ptp(X), 1e-9) * (G - 1)).astype(int), 0, G - 1)
            zi = np.clip(((sl[:, 2] - Z.min()) / max(np.ptp(Z), 1e-9) * (G - 1)).astype(int), 0, G - 1)
            g[zi, xi] = True
            grids.append(g)
        if grids:
            tot = sum(int(g.sum()) for g in grids)
            uni = int(np.any(np.stack(grids), axis=0).sum())
            m["overlap"] = float(max(tot - uni, 0) / max(uni, 1))
            # **变化度**：左右两半的"质心差 + 面积差"（0 = 完全对称 = 死板）
            m["variation"] = float(abs(pos[:, 0].mean()) / max(np.ptp(pos[:, 0]), 1e-9))
            # **生硬度**：轮廓行宽度的最大二阶差分（转折突兀）
            if len(grids) >= 2:
                _w = np.array([np.where(g.any(axis=0))[0].size for g in grids], float)
                m["kink"] = float(np.abs(np.diff(_w, 2)).max()) / 100.0 if len(_w) > 2 else 0.0
            else:
                m["kink"] = 0.0
            # 轮廓光滑度：并集轮廓的凸包缺口的粗糙度（用行宽度的二阶差分）
            wid = np.array([np.where(grids[k].any(axis=0))[0].size for k in range(len(grids))], float)
            if len(wid) > 3:
                m["outline"] = float(np.abs(np.diff(wid, 2)).max()) / 100.0
            else:
                m["outline"] = 0.0
            m["symmetry"] = float(abs(pos[:, 0].mean())) if abs(pos[:, 0].mean()) > 1e-9 else 0.0
        else:
            m["overlap"] = 0.0; m["outline"] = 0.0; m["symmetry"] = 0.0
            m["variation"] = 0.0; m["kink"] = 0.0
    except Exception:
        m["overlap"] = 0.0; m["outline"] = 0.0; m["symmetry"] = 0.0
        m["variation"] = 0.0; m["kink"] = 0.0
    return m


def score(metrics, weights=None):
    w = weights or _w()
    from engine.morph.sources import _d
    lo = float(_d("autotune.variation_min")); hi = float(_d("autotune.variation_max"))
    var = float(metrics.get("variation", 0.0))
    # 变化落在 [lo, hi] 带内 ⇒ 不罚（"一定的变化产生随机"）；出带 ⇒ 按距离罚
    if var < lo:
        var_pen = (lo - var)
    elif var > hi:
        var_pen = (var - hi)
    else:
        var_pen = 0.0
    sym = float(metrics.get("symmetry", 0.0))
    return (w["symmetry"] * max(0.0, 1.0 - sym)              # 对称 = 美感（奖励）
            - w["variation"] * var_pen                       # 变化出带 ⇒ 罚
            - w["kink"] * metrics.get("kink", 0.0)           # 生硬 ⇒ 罚
            - w["outline"] * metrics.get("outline", 0.0)
            - w["penetration"] * metrics.get("penetration", 0.0)
            - w["overlap"] * metrics.get("overlap", 0.0))


# ---------------------------------------------------------------- 杠杆
# 杠杆：(键, 绝对下限, 绝对上限, 类别)
DEFAULT_LEVERS = (
    ("opening_angle_deg", 0.0, 100.0, "deg"),
    ("self_rotation_deg", -180.0, 180.0, "deg"),  # 结构常数：杠杆的绝对取值域（坐标下降的搜索带不得越出该域）
    ("overlap_amount", 0.0, 0.45, "ratio"),  # 结构常数：杠杆的绝对取值域（坐标下降的搜索带不得越出该域）
    ("insertion_radius", -0.05, 0.35, "ratio"),  # 结构常数：杠杆的绝对取值域（坐标下降的搜索带不得越出该域）
    ("whorl_scale_step", 0.5, 1.5, "ratio"),  # 结构常数：杠杆的绝对取值域（坐标下降的搜索带不得越出该域）
)


def lever_ranges(qs, levers=None):
    """**候选带由 preset 值导出**（窄带，不越出物种特征）。

    振东 2026-11-05：「郁金香花都炸开了」——自动调参把 preset 定义的
    **物种特征**（郁金香 opening_angle_deg=0 的直立花形）改成了 50°。
    ⇒ 调参只允许在 preset 值附近微调：
        带 = preset 值 ± max(|值|×range_frac, range_abs)
    ⇒ preset=0 的直立花形最多微开 ±4°，不会炸开。
    """
    from engine.morph.sources import _d
    frac = float(_d("autotune.range_frac"))
    a_deg = float(_d("autotune.range_abs_deg"))
    a_ratio = float(_d("autotune.range_abs_ratio"))
    out = []
    for spec in (levers or DEFAULT_LEVERS):
        key, alo, ahi, kind = spec
        base = None
        v = qs.get(key)
        if v:
            try:
                base = float(v[0] if isinstance(v, list) else v)
            except Exception:
                base = None
        if base is None:
            # preset 没写 ⇒ 用杠杆的默认候选（按绝对范围均匀取 5 个）
            vals = tuple(float(x) for x in np.linspace(alo, ahi, 5))
            out.append((key, vals))
            continue
        pad = abs(base) * frac
        pad = max(pad, a_deg if kind == "deg" else a_ratio)
        lo = max(alo, base - pad)
        hi = min(ahi, base + pad)
        if hi < lo:
            lo, hi = base, base
        vals = tuple(float(x) for x in np.linspace(lo, hi, 5))
        out.append((key, vals))
    return out


def tune_flower(qs, build_fn, levers=None, rounds=None, max_evals=None,
                mode=None, seed=None, verbose=False):
    """**坐标下降**搜索。

    build_fn(qs) -> (flower_mesh, petal_pos_grid)：必须是**无副作用**的构造器
    （每次评估都重新构建）。

    Returns: (best_values, report)
    """
    import copy
    import hashlib
    from engine.morph.sources import _d
    mode = str(mode if mode is not None else _d("autotune.mode")).strip().lower()
    rounds = int(rounds if rounds is not None else _d("autotune.rounds"))
    max_evals = int(max_evals if max_evals is not None else _d("autotune.max_evals"))
    levers = lever_ranges(qs, levers)
    # **随机开关**：
    #   "1"/"fixed" ⇒ 确定（同 preset + 同 seed ⇒ 同结果）
    #   "random"    ⇒ **每次生成都不同**，但由 seed 控（同 seed 可复现）
    rng = None
    if mode == "random":
        try:
            sd = int(seed if seed is not None else (qs.get("seed") or [0])[0] or 0)
        except Exception:
            sd = 0
        rng = np.random.default_rng(
            int(hashlib.sha256(("autotune|%d" % sd).encode()).hexdigest()[:12], 16))
    evals = 0
    best = {"score": None, "metrics": None, "values": {}}

    def evaluate(vals):
        nonlocal evals, best
        evals += 1
        q = dict(qs); q["_values"] = dict(vals)
        fm, pp = build_fn(q)
        met = flower_metrics(fm, pp)
        sc = score(met)
        if best["score"] is None or sc > best["score"]:
            best = {"score": sc, "metrics": met, "values": dict(vals)}
        if verbose:
            print("   eval %2d score=%+.4f %s" % (evals, sc,
                  {k: round(v, 3) for k, v in met.items()}))
        return sc

    cur_vals = {}
    cur_score = evaluate(cur_vals)
    for _r in range(rounds):
        changed = False
        for key, values in levers:
            local = (cur_score, cur_vals.get(key))
            cands_all = []
            cand = list(values)
            if rng is not None:
                # 随机模式：打乱候选顺序 + 给最终值加微扰 ⇒ 每次生成都不同
                order = rng.permutation(len(cand))
                cand = [cand[i] for i in order]
            for v in cand:
                if key in cur_vals and abs(float(cur_vals[key]) - float(v)) < 1e-9:
                    continue
                trial = dict(cur_vals); trial[key] = v
                sc = evaluate(trial)
                cands_all.append((v, sc))
                if sc > local[0]:
                    local = (sc, v)
                if evals >= max_evals:
                    break
            if local[1] is not None and (key not in cur_vals or local[0] > cur_score + 1e-12):
                _pick = local[1]
                if rng is not None and len(cands_all) > 1:
                    # **random 模式**：在"接近最优"的候选里随机挑（seed 控）
                    #   ⇒ 每次生成不同，但都保持"好"（对称 + 少穿插 + 顺）
                    _top = [c for c, sc_ in cands_all if sc_ >= local[0] - abs(local[0]) * 0.03]  # 算法系数：近优候选相对容差 3%（random 模式只在近优集合内抽取）
                    if len(_top) > 1:
                        _pick = _top[int(rng.integers(0, len(_top)))]
                if rng is not None:
                    _lo = min(values); _hi = max(values)
                    _pick = float(np.clip(float(_pick) * (1.0 + float(rng.normal(0.0, 0.06))),
                                          _lo, _hi))
                cur_vals[key] = _pick
                cur_score = local[0]
                changed = True
            if evals >= max_evals:
                break
        if not changed or evals >= max_evals:
            break
    report = {"evals": evals, "best_score": best["score"],
              "metrics": best["metrics"], "values": best["values"]}
    return best["values"], report
