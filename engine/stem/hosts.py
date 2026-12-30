# -*- coding: utf-8 -*-
"""茎 → 叶 的**宿主接口**（DP-12 与 DP-11 的接缝）。

契约：docs/99-leaf-task.md §2.3（叶 → 枝 → 植株）
本模块只负责回答一个问题：**叶可以着生在哪里、长什么样地着生**。

输出 `host_stations()` 的每一项是一个「着生站」：
    {
      "index":     int,          # 站序号
      "u":         float,        # 沿轴的归一化位置 0..1
      "position":  (3,) float,   # 着生点（枝轴上）
      "tangent":   (3,) float,   # 该处轴切线（单位向量）
      "U":         (3,) float,   # 局部标架 U（法向）
      "V":         (3,) float,   # 局部标架 V（切向环向）
      "radius":    float,        # 该处宿主半径（mm）
      "order":     int,          # 宿主枝的级数（0=主干）
    }

叶的着生方位由叶自己的 `assembly.radial_start_deg` / `radial_step_deg` /
`radial_jitter_deg` 决定，叶轴倾角由 `assembly.tilt_deg` 决定 —— 宿主只提供
**位置 + 标架 + 半径**，不替叶做决定（docs/01 §5.1 六类接口参数）。
"""
from __future__ import annotations

import numpy as np

__all__ = ["host_stations", "station_frame", "spine_key_points"]

_ORTHO_EPS = 1.0 - 0.05    # 结构常数：正交判定容差
# 侧枝叶站（2026-11-08）：改为**按枝长/节间自适应**，不再固定枝梢 2 点。
# 旧实现 `_BRANCH_LEAF_FRACS=(0.72,0.92)` 让每根侧枝 72% 长度无叶（山茶实测量化）。
# 系数全部在数据层 schemas/_param_defaults.json::stem.coef.branch_leaf_*


def station_frame(tangent):
    """由切线构造正交标架 (U, V)，与 `engine/stem/stem.py` 的 RMF 一致。"""
    t = np.asarray(tangent, np.float64)
    n = np.linalg.norm(t)
    t = t / n if n > 1e-12 else np.array([0.0, 1.0, 0.0])
    ref = np.array([0.0, 1.0, 0.0])
    if abs(float(np.dot(t, ref))) > _ORTHO_EPS:
        ref = np.array([1.0, 0.0, 0.0])
    if t.ndim == 1:
        # 逐站调用（整株 2.4 万次）⇒ 标量叉积，表达式与 np.cross 相同、结果逐位一致
        from .stem import _cross3
        u = _cross3(t[0], t[1], t[2], ref[0], ref[1], ref[2])
    else:
        u = np.cross(t, ref)
    nu = np.linalg.norm(u)
    u = u / nu if nu > 1e-12 else np.array([1.0, 0.0, 0.0])
    if t.ndim == 1:
        v = _cross3(t[0], t[1], t[2], u[0], u[1], u[2])
    else:
        v = np.cross(t, u)
    return u, v


def twist_station_frame(u, v, twist_deg):
    """把着生站标架绕切线旋转 twist_deg（度），与茎截面的扭转同步。

    `station_frame()` 只由切线决定 U/V（不依赖 RMF 沿程历史），所以茎的扭转不会
    自动传到这里 —— 不补这一步，`twist_deg_per_m` 只会转管道自身，叶子仍按旧方位
    展开，扭转在画面上等于没做（2026-12-01）。
    """
    a = float(twist_deg)
    if abs(a) < 1e-12:
        return u, v
    r = np.deg2rad(a)
    c, s = np.cos(r), np.sin(r)
    return u * c + v * s, v * c - u * s


def host_stations(stem_params, branch_info=None, leaf_spacing_mm=None):
    """从茎参数导出叶的着生站列表。

    参数
    ----
    stem_params : StemParams
    branch_info : dict | None
        `build_branch_system(..., return_info=True)` 的 info；给出时，
        每根枝也会贡献自己的着生站（叶可以长在侧枝上）。
    leaf_spacing_mm : float | None
        侧枝上的叶间距（mm）。缺省 = 主干节间物理长度
        （`internode_length × ref_length_mm × branch_leaf_spacing_gain`）。

    返回
    ----
    list[dict]，按 (order, u) 排序。
    """
    from ..rng import derive_seed
    from .stem import (StemParams, build_stem, _sample_u, _node_positions,
                       _axis_curve, _radius_profile, stem_twist_deg)

    p = stem_params if isinstance(stem_params, StemParams) else StemParams(**stem_params)
    mesh, frame = build_stem(p)
    pts, tang, U, V, radii = frame
    # ⚠ 必须用与 pts **同长度**的采样序列：茎密度自适后不再是固定 72 段
    #   （原写死 72 ⇒ 节点索引越界 IndexError）
    # 必须用 build_stem **实际采样**的 u 序列（节点补顶后长度不再等于 72/固定值）
    uu = np.asarray(getattr(mesh, "_uu", _sample_u(p, len(pts))), np.float64)
    nodes = _node_positions(p)

    out = []
    _asm = getattr(p, "assembly", None)
    _trunk_keep = float(getattr(_asm, "leaf_trunk_keep", 1.0) or 0.0) > 0.5
    _lsp0 = float(getattr(_asm, "leaf_spacing_mm", 0.0) or 0.0)
    _mef0 = float(getattr(_asm, "leaf_end_frac", 0.0) or 0.0)
    if not _trunk_keep:
        pass                                    # 主干裸：不产主干叶站，叶只从侧枝来
    elif _lsp0 > 0.0:
        # ── 长枝密排模式：沿主干按叶间距在轴曲线上插值布站，不绑定稀疏几何环 ──
        #   低模几何环按 axial_spacing 稀疏（约200mm），若叶站寄生在环上会被强制稀疏、
        #   顶端主干暴露；这里按真实叶间距（银杏长枝15–40mm）独立插值。
        _seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        _arc = np.concatenate([[0.0], np.cumsum(_seg)])
        _tot = max(_arc[-1], 1e-9)
        _u0 = float(getattr(_asm, "start_ratio", 0.0) or 0.0)
        _u1 = float(np.clip(_mef0 if _mef0 > 0 else 0.95, _u0 + 1e-3, 1.0))
        _s0, _s1 = _u0 * _tot, _u1 * _tot
        _ss = list(np.arange(_s0, _s1 + 1e-9, _lsp0))
        if not _ss or abs(_ss[-1] - _s1) > _lsp0 * 0.5:
            _ss.append(_s1)                  # 补末端站，确保铺到 leaf_end_frac
        for ni, s in enumerate(_ss):
            # 弧长 → 归一化 u（按弧长比例），再在几何环上线性插值
            fu = float(np.interp(s, _arc, uu))
            pos = np.array([np.interp(fu, uu, pts[:, k]) for k in range(3)])
            tg = np.array([np.interp(fu, uu, tang[:, k]) for k in range(3)])
            tg /= max(np.linalg.norm(tg), 1e-12)
            rad = float(np.interp(fu, uu, radii))
            u, v = station_frame(tg)
            u, v = twist_station_frame(u, v, float(stem_twist_deg(p, fu)))
            out.append({
                "index": len(out), "u": fu, "position": pos, "tangent": tg,
                "U": u, "V": v, "radius": rad, "order": 0, "node_index": ni,
            })
    else:
        # 旧行为：找出每个节点在采样序列里最近的站
        for ni, u_node in enumerate(nodes):
            # 顶端节不产站（顶生花位置）
            if float(u_node) >= 1.0 - 1e-9:
                continue
            # 裸干段：start_ratio 以下不长叶
            _sr = float(getattr(getattr(p, "assembly", None), "start_ratio", 0.0) or 0.0)
            if _sr > 0.0 and float(u_node) < _sr:
                continue
            # 顶部留白：leaf_end_frac 以上不长叶（T-14/O-09；与长枝密排段、侧枝段同口径）
            _ef = float(getattr(getattr(p, "assembly", None), "leaf_end_frac", 0.0) or 0.0)
            if _ef > 0.0 and float(u_node) > _ef:
                continue
            j = int(np.argmin(np.abs(uu - float(u_node))))
            j = min(max(j, 1), len(uu) - 2)
            u, v = station_frame(tang[j])
            u, v = twist_station_frame(u, v, float(stem_twist_deg(p, uu[j])))
            out.append({
                "index": len(out),
                "u": float(uu[j]),
                "position": np.asarray(pts[j], np.float64),
                "tangent": np.asarray(tang[j], np.float64),
                "U": u, "V": v,
                "radius": float(radii[j]),
                "order": 0,
                "node_index": ni,
            })

    # ── 侧枝着生站：按枝长自适应（2026-11-08 修）────────────────────────
    # 旧实现固定枝梢 2 点（0.72/0.92）⇒ 长枝 72% 裸杆、叶/花只堆在枝梢。
    # 新实现：站数 n ≈ 枝长 ÷ 叶间距，沿枝从 start_frac 铺到 end_frac；
    # 叶间距缺省取主干节间物理长度，系数在数据层（stem.coef.branch_leaf_*）。
    from ..geom.defaults import canon as _canon
    _min_st = int(_canon("stem", "coef.branch_leaf_min_stations"))
    _max_st = int(_canon("stem", "coef.branch_leaf_max_stations"))
    _asm_max = int(getattr(getattr(p, "assembly", None), "leaf_max_stations", 0) or 0)
    if _asm_max > 0:
        _max_st = _asm_max        # 古树/大树：单枝叶站上限可配置（默认 24 会显得稀疏）
    _start_f = float(_canon("stem", "coef.branch_leaf_start_frac"))
    _end_f = float(_canon("stem", "coef.branch_leaf_end_frac"))
    _asm_end = float(getattr(getattr(p, "assembly", None), "leaf_end_frac", 0.0) or 0.0)
    if _asm_end > 0.0:
        _end_f = float(np.clip(_asm_end, _start_f + 1e-3, 1.0))   # 可铺到接近顶芽
    _gain = float(_canon("stem", "coef.branch_leaf_spacing_gain"))
    if _min_st < 1 or _max_st < _min_st or not (0.0 <= _start_f < _end_f <= 1.0) or _gain <= 0.0:
        raise RuntimeError(
            "数据层缺/非法 stem.coef.branch_leaf_*（schemas/_param_defaults.json）")
    _base_spacing = leaf_spacing_mm
    if _base_spacing is None:
        _base_spacing = max(float(p.internode_length) * float(p.ref_length_mm)
                            * max(_gain, 1e-6), 1e-6)
    # 密度优先（站/米）：>0 ⇒ 叶间距 = 1000 / 密度，覆盖 leaf_spacing_mm 与节间派生
    _ldens = float(getattr(getattr(p, "assembly", None), "leaf_density_per_length", 0.0) or 0.0)
    if _ldens > 0.0:
        _base_spacing = 1000.0 / _ldens   # 结构常数：1 m = 1000 mm（密度→间距换算）
    _lsp = float(getattr(getattr(p, "assembly", None), "leaf_spacing_mm", 0.0) or 0.0)
    if _ldens <= 0.0 and _lsp > 0.0:
        _base_spacing = _lsp                 # 长枝型：叶直接沿长枝密排（真实节间15–40mm）

    bms = (branch_info or {}).get("branch_meshes") or []
    _min_ord = int(getattr(getattr(p, "assembly", None), "leaf_min_order", 0) or 0)
    for bi, rec in enumerate(bms):
        # 内膛裸枝：枝序低于 leaf_min_order 的枝不出叶/花站（桃=3，叶只挂末梢短枝）
        if _min_ord > 0 and int(rec.get("order", 1) or 1) < _min_ord:
            continue
        # **无网格短枝**（spur_stem_mesh=0）：只有骨架线，直接按节点出站（4 mm 细枝看不见，省顶点）
        _spine = rec.get("spine")
        if _spine and rec.get("mesh") is None:
            _su = np.asarray(_spine["u"], np.float64)
            _sp = np.asarray(_spine["pos"], np.float64)
            _stg = np.asarray(_spine["tangent"], np.float64)
            _spm = rec.get("spur") or {}
            _nodes = _spm.get("u_nodes") or list(_su)
            for _k, _uv in enumerate((_nodes[1:] if len(_nodes) > 1 else _nodes)):
                _j = int(np.argmin(np.abs(_su - float(_uv))))
                _tv = _stg[min(_j, len(_stg) - 1)]
                _tv = _tv / max(float(np.linalg.norm(_tv)), 1e-12)
                _u2, _v2 = station_frame(_tv)
                out.append({
                    "index": len(out), "u": float(_su[_j]), "position": _sp[_j].copy(),
                    "tangent": _tv.copy(), "U": _u2, "V": _v2,
                    "radius": float(_spm.get("radius_mm") or 2.0),
                    "order": int(rec.get("order", 1) or 1), "node_index": int(_k),
                    "kind": "spur", "spur_id": int(bi),
                    "spur_nodes": int(_spm.get("nodes") or 0),
                    "spur_internode_mm": float(_spm.get("internode_mm") or 0.0),
                    "leaf_per_node": 1,
                })
            continue
        mm = rec["mesh"]
        mm0 = rec["mesh"]
        nt = int(getattr(mm0, "_n_theta", None) or rec.get("n_theta") or 36)
        P = np.asarray(mm.positions, np.float64)
        uu = np.unique(getattr(mm, "_u", np.linspace(0, 1, len(P) // max(nt, 1))))
        # 每环中心（用于枝长 + 切线）
        centers = []
        for uval in uu:
            idx = np.where(np.isclose(getattr(mm, "_u", uu), uval))[0]
            if len(idx) < nt:
                continue
            centers.append((float(uval), P[idx[:nt]].mean(axis=0)))
        if len(centers) < 2:
            # 极短枝：保底枝梢 1 站
            centers = [(float(uu[-1]), P[-nt:].mean(axis=0))] if len(P) >= nt else []
            if not centers:
                continue
        # ── **短枝（机制 A）**：站点取短枝自己的**节点位置**，每节 1 站 ──
        #   与「沿枝等距撒点」(n = 枝长/间距, linspace) 本质不同：
        #   短枝的节间距 = spur_internode_mm，簇内叶插入点轴向跨度 ≈ (nodes-1)×节间。
        _sp = rec.get("spur") if rec.get("kind") == "spur" else None
        if _sp and _sp.get("u_nodes"):
            _uu_all = np.asarray(getattr(mm, "_u", uu), np.float64)
            _nodes_u = [float(v) for v in _sp["u_nodes"]]
            for _k, _uv in enumerate(_nodes_u[1:] if len(_nodes_u) > 1 else _nodes_u):
                _j = int(np.argmin(np.abs(_uu_all - _uv)))
                _idx2 = np.where(np.isclose(_uu_all, _uu_all[_j]))[0]
                if len(_idx2) < nt:
                    continue
                _c = P[_idx2[:nt]].mean(axis=0)
                if _j + 1 < len(centers):
                    _t = centers[min(_j, len(centers) - 1)][1]
                    _tv = (centers[min(_j + 1, len(centers) - 1)][1] - _t) if len(centers) > 1 else np.array([0.0, 1.0, 0.0])
                else:
                    _tv = np.array([0.0, 1.0, 0.0])
                _nl2 = float(np.linalg.norm(_tv))
                _tv = _tv / _nl2 if _nl2 > 1e-12 else np.array([0.0, 1.0, 0.0])
                # 簇排布层（docs/164）：节间距扰动 σ=spur_internode_jitter_mm（>0.5 会破坏簇跨度约束）
                _jit_mm = float(getattr(p, "spur_internode_jitter_mm", 0.0) or 0.0)
                _spr_nodes = int(_sp.get("nodes") or 0)
                if _jit_mm > 0.0 and _spr_nodes > 0:
                    _node_gap = max(float(_sp.get("internode_mm") or 0.0), 1e-6)
                    _frac_j = min(0.45, _jit_mm / max(_node_gap * max(_spr_nodes - 1, 1), 1e-6))  # 结构常数：抖动上限 = 节间距的 45%（防止簇排布跨簇重叠的硬夹取）
                    _rg_j = np.random.default_rng(
                        derive_seed(int(getattr(p, "global_seed", 0) or 0),
                                    "stem.spur.internode.%d.%d" % (bi, _k)))
                    _c = _c + _tv * float(_rg_j.normal(0.0, _jit_mm))
                _u2, _v2 = station_frame(_tv)
                _r2 = float(np.linalg.norm(P[_idx2[:nt]] - _c, axis=1).mean())
                out.append({
                    "index": len(out), "u": float(_uu_all[_j]), "position": _c,
                    "tangent": _tv, "U": _u2, "V": _v2, "radius": max(_r2, 1e-6),
                    "order": int(rec.get("order", 1) or 1), "node_index": int(_k),
                    "kind": "spur", "spur_id": int(bi),
                    "spur_nodes": int(_sp.get("nodes") or 0),
                    "spur_internode_mm": float(_sp.get("internode_mm") or 0.0),
                    "leaf_per_node": 1,
                })
            continue

        # ── 沿枝轴弧长插值布站（2026-11-10 修：细长枝叶成簇）─────────────
        # 旧实现把 n 个期望位置 argmin 吸附到稀疏低模几何环（axial_spacing≈200 mm）
        # ⇒ 5~6 个相邻叶站落到**同一环**（position/tangent/标架完全相同）；
        #   137.5° 螺旋只改方位角、不改位置 ⇒ 5~6 叶从**一个点**放射，视觉成簇。
        # 主干段早已按弧长插值（本函数上半段同口径），侧枝/细长枝却沿用吸附口径
        # ⇒ 只有侧枝成簇。这里统一为弧长插值：叶间距决定真实轴向间距。
        _cp = np.array([c[1] for c in centers], np.float64)
        _cu = np.array([c[0] for c in centers], np.float64)
        _seg = np.linalg.norm(np.diff(_cp, axis=0), axis=1)
        _arc = np.concatenate([[0.0], np.cumsum(_seg)])
        _L = float(_arc[-1])
        # 各环切线（中心差分）与半径（环顶点到环心的平均距离）
        _ctan = np.zeros_like(_cp)
        if len(_cp) >= 2:
            _ctan[0] = _cp[1] - _cp[0]
            _ctan[-1] = _cp[-1] - _cp[-2]
            if len(_cp) >= 3:
                _ctan[1:-1] = _cp[2:] - _cp[:-2]
        _cn = np.linalg.norm(_ctan, axis=1)
        _cn[_cn < 1e-12] = 1.0
        _ctan = _ctan / _cn[:, None]
        _P_u = getattr(mm, "_u", uu)
        _crad = np.ones(len(_cu), np.float64)
        for _k in range(len(_cu)):
            _idx = np.where(np.isclose(_P_u, _cu[_k]))[0]
            if len(_idx) >= nt:
                _crad[_k] = max(float(np.linalg.norm(
                    P[_idx[:nt]] - _cp[_k], axis=1).mean()), 1e-6)
        # whip（细长枝）用单独的密排间距；普通枝沿用 _base_spacing
        _whip_sp = float(getattr(getattr(p, "assembly", None),
                                 "whip_leaf_spacing_mm", 0.0) or 0.0)
        _branch_spacing = (_whip_sp if (rec.get("is_leader") and _whip_sp > 0.0)
                           else _base_spacing)
        _s0 = _start_f * _L
        _s1 = _end_f * _L
        n = int(round((_s1 - _s0) / _branch_spacing)) if _L > 0 else _min_st
        n = int(np.clip(n, _min_st, _max_st))
        _ss = np.array([_s1], np.float64) if n <= 1 else np.linspace(_s0, _s1, n)
        for _s in _ss:
            _fu = float(np.interp(_s, _arc, _cu))
            _c = np.array([np.interp(_s, _arc, _cp[:, _k]) for _k in range(3)])
            _t = np.array([np.interp(_s, _arc, _ctan[:, _k]) for _k in range(3)])
            _tn = float(np.linalg.norm(_t))
            _t = _t / _tn if _tn > 1e-12 else np.array([0.0, 1.0, 0.0])
            _r = float(np.interp(_s, _arc, _crad))
            _u2, _v2 = station_frame(_t)
            out.append({
                "index": len(out),
                "u": _fu,
                "position": _c,
                "tangent": _t,
                "U": _u2, "V": _v2,
                "radius": max(_r, 1e-6),
                "order": int(rec.get("order", 1) or 1),
                "node_index": None,
                "branch_index": bi,
            })
    # ⚠ 2026-11-29：把**落在主干内部**的站点丢掉。
    #   实测 `sparse_tree_01`：主干下部仍有叶子"长在树干里"——那些站点来自
    #   一级枝根部（u≈0 的环），其位置被后处理的"径向贴合"推到了主干表面附近，
    #   仍落在主干半径以内 ⇒ 叶卡在树干内壁上。判据用几何而不是参数：
    #   站点到主干轴线的水平距离 < 该处主干半径 × 1.02 ⇒ 丢掉。
    try:
        _uu_tr = np.asarray(getattr(mesh, "_uu", _sample_u(p, len(pts))), np.float64)
        _tp = np.asarray(pts, np.float64)
        _tr = np.asarray(radii, np.float64)
        _keep = []
        for st in out:
            # 主干自己的节站（order=0）按构造就落在轴线上（叶从茎表面横向长出），
            # 一律保留；本判据只针对侧枝站（树冠内膛 / 贴干的枝根）。
            # 2026-12-12 修：旧版对 order=0 也做径向判据 ⇒ 直立单茎草本（卷丹/毛地黄）
            # 的主干节站全部 rr≈0 < 0.95r 被删光 ⇒ 整株 0 片叶。
            if int(st.get("order", 0) or 0) <= 0:
                _keep.append(st)
                continue
            q = np.asarray(st["position"], np.float64)
            # 用「到主干折线的最近点」取局部半径（searchsorted 按 y 在弯干/坛状干上会取错段，
            # 实测把 candelabra_01 的全部站点都误删了 ⇒ 0 片叶）
            _d2 = ((_tp - q[None, :]) ** 2).sum(1)
            _i = int(np.argmin(_d2))
            _r_trunk = float(_tr[_i])
            _q_axis = _tp[_i]
            _rr = float(np.hypot(q[0] - _q_axis[0], q[2] - _q_axis[2]))
            # 只丢「明显在树干内部」的站（<0.95×半径）；贴表面的（≈1.0）必须留，
            # 否则短枝（枝上全部站点都在基部附近）会被整枝删光 —— 实测 candelabra 0 片叶。
            if _rr >= _r_trunk * 0.95:
                _keep.append(st)
        if len(_keep) != len(out):
            for _i, _st in enumerate(_keep):
                _st["index"] = _i
            out = _keep
    except Exception:
        pass
    return out


def spine_key_points(stem_params, n: int = 72):
    """**茎的 3D 关键点位**（脊柱采样）：位置 + 切线 + 标架 + 半径。

    这是花/叶/枝**共享的唯一数据源**：花盘不是"摆"上去的，而是
    **在点位上生成**——点位来自茎自己的轴线（含花茎段弯曲），
    所以接合处按构造对齐，不需要靠截图调。
    """
    from .stem import StemParams, build_stem, _sample_u
    p = stem_params if isinstance(stem_params, StemParams) else StemParams(**stem_params)
    _mesh, frame = build_stem(p)
    pts, tang, U, V, radii = frame
    uu = _sample_u(p, int(n))
    k = min(len(uu), len(pts))
    out = []
    for i in range(k):
        out.append({
            "index": i,
            "u": float(uu[i]),
            "position": np.asarray(pts[i], np.float64),
            "tangent": np.asarray(tang[i], np.float64),
            "U": np.asarray(U[i], np.float64),
            "V": np.asarray(V[i], np.float64),
            "radius": float(radii[i]),
            "order": 0,
        })
    return out
