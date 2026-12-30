# -*- coding: utf-8 -*-
"""花朵网格装配：单片花瓣 → 按植物学构型排列成花。"""
from __future__ import annotations

import numpy as np

from ..morph.sources import Sources
from ..morph.build import build_petal_mesh
from ._defaults import _d
from .assemble import (FlowerParams, build_flower_placement,
                       build_whorl_placement, apply_placement)
from .collision import apply_margin_roll, separate_intersections

__all__ = ["build_flower_mesh"]


class FlowerMesh:
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def summary(self) -> str:
        lo, hi = self.positions.min(axis=0), self.positions.max(axis=0)
        return ("花朵 %d 瓣 / %d 顶点 / %d 三角面  直径%.1f×%.1f×%.1f mm"
                % (self.petal_count, self.n_verts, self.n_faces,
                   hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]))


def _rot_normals(N: np.ndarray, placement: dict) -> np.ndarray:
    """法线做与顶点**完全相同**的旋转（含自转，不含平移）。"""
    Nn = np.asarray(N, dtype=np.float64).copy()

    # ⓿ **翻面**（与 apply_placement 一致）：绕瓣长轴转 180°
    #    近轴面（+Z，含中脉凹槽）必须朝花轴**内侧**，否则花瓣正反面反了。
    Nn[:, 0] *= -1.0
    Nn[:, 2] *= -1.0

    # ⓿ 自转（与 apply_placement 一致）
    sr = float(placement.get("self_rot_deg", 0.0))
    if abs(sr) > 1e-9:
        a0 = np.deg2rad(sr)
        c0, s0 = np.cos(a0), np.sin(a0)
        Xa = Nn[:, 0] * c0 + Nn[:, 2] * s0
        Za = -Nn[:, 0] * s0 + Nn[:, 2] * c0
        Nn[:, 0] = Xa
        Nn[:, 2] = Za

    t = np.deg2rad(placement["tilt_deg"])
    ct, st = np.cos(t), np.sin(t)
    X1 = Nn[:, 0]
    Y1 = Nn[:, 1] * ct - Nn[:, 2] * st
    Z1 = Nn[:, 1] * st + Nn[:, 2] * ct
    a = np.deg2rad(placement["angle_deg"])
    ca, sa = np.cos(a), np.sin(a)
    X2 = X1 * ca + Z1 * sa
    Z2 = -X1 * sa + Z1 * ca
    out = np.stack([X2, Y1, Z2], axis=-1)
    ln = np.maximum(np.linalg.norm(out, axis=-1, keepdims=True), 1e-9)
    return out / ln


def _cup_across_width(pos, nrm, cup_deg):
    """把瓣片沿**宽度方向**弯成槽形（横向内凹 / cucullate）。

    **为什么必须有**（2026-11-03 振东：「单个花瓣还是平的，他们交叉在一起，
    而不是形成酒杯」）：
        只做「沿长的内卷」时，每枚花被片仍是一块**平板**，六块平板只能在
        空间里互相穿插，围不成筒。真实郁金香的花被片是**内凹（concave /
        cucullate）**的——横截面是圆弧，六片弧面拼起来才是闭合的酒杯。

    几何：把横截面当圆弧弯，弧长保持（不拉伸），曲率
        R = 瓣宽 / 包裹角，φ = x / R
        X' = R·sinφ,  Z' = R·(1−cosφ)   （中心最低、两侧抬向 +Z）
    再按 φ 旋转法线。

    Args:
        pos: (n,3) 局部坐标（+X 横向，+Y 沿长，+Z 近轴面）
        nrm: (n,3) 法线
        cup_deg: 横向包裹角（度）；0 = 平直
    """
    P = np.asarray(pos, np.float64).copy()
    N = np.asarray(nrm, np.float64)
    A = float(np.deg2rad(cup_deg))
    x = P[:, 0]
    wmax = float(np.max(np.abs(x))) if len(x) else 0.0
    if abs(A) < 1e-9 or wmax <= 1e-9:
        return P, N.astype(np.float32)
    R = (2.0 * wmax) / A                       # 弧长 2·wmax 对应总转角 A
    phi = x / R
    P[:, 0] = R * np.sin(phi)
    P[:, 2] = P[:, 2] + R * (1.0 - np.cos(phi))
    cph, sph = np.cos(phi), np.sin(phi)
    # 绕 Y 轴转 φ：x'' = x·cosφ + z·sinφ ; z'' = -x·sinφ + z·cosφ
    N2 = np.stack([N[:, 0] * cph + N[:, 2] * sph,
                   N[:, 1],
                   -N[:, 0] * sph + N[:, 2] * cph], axis=1)
    nn = np.linalg.norm(N2, axis=1, keepdims=True)
    return P, (N2 / np.maximum(nn, 1e-12)).astype(np.float32)



def _bend_along_length(pos, nrm, V, angle_deg, exp=None):
    """把瓣片沿自身长度弯曲（先端内卷/外翻）。

    植物学术语：tepala **erecto-conniventia**（花被片直立靠合）——
    郁金香、百合等杯状花冠的每一枚花被片都不是平板，而是沿长**向内弯**，
    六枚合起来才围成一个闭合的酒杯。没有这个自由度，只能做出张开的碗。

    几何：把瓣片当沿 +Y 的梁，按累计转角 φ(v)=A·v^exp 弯成圆弧，
    再把每个顶点（含法线）搬到弯曲后的局部标架（同 `_arch_lamina` 的思路）。

    Args:
        pos: (n,3) 局部坐标（基部原点，+Y 沿瓣长，+Z 为近轴面）
        nrm: (n,3) 法线
        V:   (n,)  0=基部 1=先端
        angle_deg: 先端累计转角（正 = 向 +Z 卷，即向近轴面内卷）
        exp: 转角沿长的分布指数；>1 表示基部几乎不弯、先端弯得多
    """
    from ..morph.sources import _d
    if exp is None:
        exp = float(_d("flower.coef.tip_incurvature_exp"))
    A = float(np.deg2rad(angle_deg))
    if abs(A) < 1e-9 or len(pos) == 0:
        return pos, nrm
    P = np.asarray(pos, np.float64).copy()
    N = np.asarray(nrm, np.float64)
    v = np.clip(np.asarray(V, np.float64), 0.0, 1.0)
    L = float(P[:, 1].max())
    if L <= 1e-9:
        return pos, nrm
    # 中心线（Y-Z 平面）按弧长数值积分
    n_tab = 129
    ts = np.linspace(0.0, 1.0, n_tab)
    ph = A * np.power(ts, exp)
    seg = L / (n_tab - 1)
    cy = np.r_[0.0, np.cumsum(np.cos(ph[:-1]) * seg)]
    cz = np.r_[0.0, np.cumsum(np.sin(ph[:-1]) * seg)]
    s_ = v * (n_tab - 1)
    i0 = np.clip(s_.astype(np.int64), 0, n_tab - 2)
    fr = s_ - i0
    CY = cy[i0] + (cy[i0 + 1] - cy[i0]) * fr
    CZ = cz[i0] + (cz[i0 + 1] - cz[i0]) * fr
    PH = ph[i0] + (ph[i0 + 1] - ph[i0]) * fr
    cph, sph = np.cos(PH), np.sin(PH)
    x = P[:, 0]
    z = P[:, 2]
    P2 = np.stack([x, CY - z * sph, CZ + z * cph], axis=1)
    N2 = np.stack([N[:, 0], N[:, 1] * cph - N[:, 2] * sph,
                   N[:, 1] * sph + N[:, 2] * cph], axis=1)
    nn = np.linalg.norm(N2, axis=1, keepdims=True)
    N2 = N2 / np.maximum(nn, 1e-12)
    return P2, N2.astype(np.float32)



def build_flower_mesh(s: Sources, fp: FlowerParams) -> FlowerMesh:
    """单片花瓣生成一次 → **逐圈解算** → 按植物学构型排列成花。

    穿插修正策略（docs/93）：
      外圈先定 → 内圈只对已解圈避让 → 每圈只调**圈级参数**（保持旋转对称）
    """
    # 瓣数多时降低单瓣分辨率（控制总面数）
    n_total = int(fp.petal_count) * int(fp.whorls)
    if n_total > 200:
        s.nu, s.nv = min(s.nu, 12), min(s.nv, 9)
    elif n_total > 60:
        s.nu, s.nv = min(s.nu, 16), min(s.nv, 12)
    elif n_total > 24:
        s.nu, s.nv = min(s.nu, 22), min(s.nv, 17)
    from .cache import sig, petal_cache, flower_cache
    from ..mesh import lod as _lod

    # ---------- ① 花瓣网格缓存（花瓣实例化：一次生成，N 瓣共享）----------
    # **减面比率进缓存键**：花瓣 tab / 花朵 / 花序 / 整株 只要 ratio 相同就命中**同一份**
    # 已减面的花瓣网格 ⇒ 减面沿链继承，而不是各自在 payload 上各减一次。
    _lr = _lod.get_ratio()
    from . import lowpoly as _lp
    pm_key = sig({**s.to_dict(), "_kind": "petal",
                  "nu": s.nu, "nv": s.nv, "lod": round(_lr, 4),
                  "lp": _lp.fingerprint()})
    pm = petal_cache.get(pm_key)
    if pm is None:
        pm = build_petal_mesh(s, single_sided=True)
        pm = _lod.apply_to(pm)
        petal_cache.put(pm_key, pm)
    # ---------- ② 花苞：花瓣横向卷紧 ----------
    # 必须在**放置之前**、于花瓣自身局部坐标里收窄 X（横向）。
    # 芽内花瓣纵向卷紧，不会展示全部宽度，否则花苞会被撑得很胖。
    _ws = float(getattr(fp, "petal_width_scale", 1.0))
    if abs(_ws - 1.0) > 1e-6:
        import copy as _cpw
        pm = _cpw.deepcopy(pm)
        pm.positions[:, 0] *= _ws
        # 非均匀缩放后的法线：n' ∝ (n.x/ws, n.y, n.z)
        _nn = pm.normals.astype(np.float64).copy()
        _nn[:, 0] /= _ws
        _nn /= np.maximum(np.linalg.norm(_nn, axis=1, keepdims=True), 1e-12)
        pm.normals = _nn.astype(np.float32)

    base_pos = pm.positions
    base_nrm = pm.normals
    base_faces = pm.faces
    nv, nf = pm.n_verts, pm.n_faces

    Uflat = pm.uvs[:, 0] * 2.0 - 1.0
    Vflat = pm.uvs[:, 1]

    # ---------- 解算用**粗代理**（解出参数后，再用同一组参数生成全分辨率）----------
    import copy as _copy
    s_lo = _copy.copy(s)
    s_lo.nu, s_lo.nv = 14, 11
    pm_lo = petal_cache.get(pm_key + "_lo")
    if pm_lo is None:
        pm_lo = build_petal_mesh(s_lo, single_sided=True)
        petal_cache.put(pm_key + "_lo", pm_lo)
    Uflat_lo = pm_lo.uvs[:, 0] * 2.0 - 1.0
    Vflat_lo = pm_lo.uvs[:, 1]

    # ---------- 边缘卷曲（每片按自身卷叠符号；同轮着生环不变）----------
    roll_base = fp.roll_gain * float(s.thickness_center_mm)
    # **片状低模不套瓣缘卷曲**（2026-11-23）：grid12 只有 3 列（左缘/中脉/右缘），
    # `apply_margin_roll` 的"边缘带"没有带，位移直接落到整片 ⇒ 左缘 +d、右缘 −d
    # 等价于把整片绕长轴转一个角（实测 ~7°）。用户看到的「花瓣默认自带自转角、
    # 怎么调都不消失」就是它 + preset 的 self_rotation=20° 叠加。
    # 片状的边缘卷曲属于高频细节 → 归 α 卡；低频形变由 fold/cup 四参数负责。
    from . import lowpoly as _lpw
    _blade_wf = _lpw.is_blade()
    # 卷叠只改变瓣缘谁压谁，不再整瓣平移/改变轮级张开角。
    # contorted 的 overlap_amount 叠加到边缘卷压；valvate 不参与。
    from .assemble import roll_signs, _overlap_signs, overlap_mode
    from .assemble import effective_aestivation as _eff_aest
    _aest = _eff_aest(fp)
    if overlap_mode(_aest) == "edge":
        _ov = float(getattr(fp, "overlap_amount", 0.0) or 0.0)
        if abs(_ov) > 1e-9:
            roll_base += (_ov * float(s.length_mm)
                          * _d("flower.coef.overlap_edge_roll_gain"))
    rl_s, rr_s = roll_signs(_aest, int(fp.petal_count), int(fp.whorls))

    # **花被片沿长的向内弯曲 / 横向杯凹**：与卷叠符号无关的法线只需按
    # 变体缓存；不同模式的花瓣可拥有不同瓣缘，但基部仍在同一着生环。
    _ti = float(getattr(fp, "tip_incurvature_deg", 0.0) or 0.0)
    _cup = float(getattr(fp, "petal_cup_deg", 0.0) or 0.0)
    _variant_cache = {}

    def _petal_variant(roll_l, roll_r, lo=False):
        key = (round(float(roll_l), 6), round(float(roll_r), 6), bool(lo))
        hit = _variant_cache.get(key)
        if hit is not None:
            return hit
        if lo:
            pos0, nrm0, uu, vv = pm_lo.positions, pm_lo.normals, Uflat_lo, Vflat_lo
        else:
            pos0, nrm0, uu, vv = base_pos, base_nrm, Uflat, Vflat
        _rl_v = 0.0 if _blade_wf else float(roll_l) * roll_base
        _rr_v = 0.0 if _blade_wf else float(roll_r) * roll_base
        rolled = apply_margin_roll(pos0, nrm0, uu, vv, _rl_v, _rr_v)
        nrm_eff = nrm0
        if abs(_ti) > 1e-9:
            rolled, nrm_eff = _bend_along_length(rolled, nrm0, vv, _ti)
        if abs(_cup) > 1e-9:
            rolled, nrm_eff = _cup_across_width(rolled, nrm_eff, _cup)
        _variant_cache[key] = (rolled, nrm_eff)
        return rolled, nrm_eff

    # ---------- 径向收拢参数（花瓣上部朝花轴聚拢；不动垂直位置）----------
    _inr = float(getattr(fp, "petal_tip_inward_ratio", 0.0) or 0.0)
    _ine = float(getattr(fp, "petal_tip_inward_exp", 2.0) or 2.0)

    # ---------- 逐圈解算（带缓存）----------
    total_petals = int(fp.petal_count) * int(fp.whorls)
    from .solver import solve_whorls
    from .cache import solve_cache

    # 解算只与**几何**有关，颜色变了不该重算
    SHAPE_KEYS = ("nu", "nv", "length_mm", "growth_anisotropy", "auxin_peak_pos",
                  "auxin_spread", "margin_activity", "polarity_ad_ab",
                  "longitudinal_growth_bias", "lateral_growth_bias",
                  "curl_radius_ratio", "curl_turns", "curl_start_ratio",
                  "curl_gap_ratio",
                  "apex_arrest_shape", "apex_arrest_length", "base_arrest_shape",
                  "arrest_indent", "thickness_center_mm", "thickness_tip_ratio",
                  "midrib_groove_ratio", "midrib_groove_width", "twist_gradient",
                  "vein_primary_count", "vein_branch_orders", "vein_density",
                  "vein_groove_ratio", "cell_size_um", "lignin_ratio")
    sd = s.to_dict()
    shape_sig = sig({k: sd.get(k) for k in SHAPE_KEYS} | {"_lo": (14, 11)})
    fpd = {k: v for k, v in fp.__dict__.items()}
    # **低模/片状工作流的指纹必须进缓存键**（2026-11-23 修）：blade 的四参数只改
    # `lowpoly._BLADE_PAR`，不在 `shape_sig` / `fp` 里 ⇒ 换了 fold/twist/拓扑仍命中
    # 旧 placements（实测 twist 0/20、grid12/grid20 返回逐顶点相同），花 tab 滑杆全空转。
    try:
        from . import lowpoly as _lpw
        _lp_fp = _lpw.fingerprint()
    except Exception:
        _lp_fp = "high"
    solve_key = sig({"shape": shape_sig, "fp": fpd, "lowpoly": _lp_fp})

    def make_whorl(w, ts, ss, ws, sr):
        old_sr = fp.self_rotation_deg
        fp.self_rotation_deg = sr
        pls = build_whorl_placement(fp, w, ts, ss, ws,
                                    rng=np.random.default_rng(fp.seed + w * 7919))
        fp.self_rotation_deg = old_sr
        pos = np.concatenate([
            apply_placement(
                _petal_variant(pl.get("roll_l", 0.0),
                               pl.get("roll_r", 0.0), lo=True)[0],
                pl, s.length_mm, V=Vflat_lo,
                inward_ratio=_inr, inward_exp=_ine)
            for pl in pls], 0)
        faces_w = np.concatenate(
            [pm_lo.faces + i * pm_lo.n_verts for i in range(len(pls))], 0)
        return pls, pos[faces_w]

    # **高速通道**（2026-11-06）：枚数 > solver_max_petals 时跳过逐圈碰撞松弛。
    #   理由：轮间自适应已保证「角度互生 + 内轮渐小 + 着生升高有预算」
    #   ⇒ 布局本身不叠；20 轮 = 100 枚时松弛要 28s，UI 无法接受。
    _fast = total_petals > int(_d("flower.coef.solver_max_petals"))
    cached = solve_cache.get(solve_key)
    if _fast and cached is None:
        placements, per_whorl_tris, solve_log = [], [], {"fast_path": True}
        for _w in range(int(fp.whorls)):
            pls, tris = make_whorl(_w, fp.whorl_tilt_step_deg,
                                   fp.whorl_scale_step, None,
                                   fp.self_rotation_deg)
            placements.extend(pls)
            per_whorl_tris.append(tris)
    elif cached is not None:
        placements, per_whorl_tris, solve_log = cached
    else:
        # **relax_iters = 解算的重试预算**（每圈解穿插失败后的再试次数）
        # 逐顶点排斥会破坏 n 重旋转对称（见 solver.py 开头）⇒ 松弛必须走**圈级**参数
        _budget = int(max(1, int(getattr(fp, "relax_iters", 3) or 3)))
        _attempts = int(max(1, round(_budget
                            * float(_d("flower.coef.solver_attempt_per_relax")))))
        _cell = 2.5  # 结构常数：碰撞网格 cell 边长(mm)
        placements, per_whorl_tris, solve_log = solve_whorls(
            fp, make_whorl, base_pos, None, cell=_cell,
            max_attempt=_attempts)
        solve_cache.put(solve_key, (placements, per_whorl_tris, solve_log))

    # ---------- 按解算结果组装 ----------
    pos_all, nrm_all = [], []
    for pl in placements:
        _rolled, _nrm = _petal_variant(pl.get("roll_l", 0.0),
                                       pl.get("roll_r", 0.0), lo=False)
        pos_all.append(apply_placement(_rolled, pl, s.length_mm,
                                       V=Vflat, inward_ratio=_inr,
                                       inward_exp=_ine))
        nrm_all.append(_rot_normals(_nrm, pl))
    positions = np.concatenate(pos_all, 0)
    normals = np.concatenate(nrm_all, 0).astype(np.float32)

    total_n = len(placements)
    faces = np.concatenate([base_faces + i * nv for i in range(total_n)], 0)

    def tile(a):
        arr = np.asarray(a)
        return np.tile(arr, (total_n,) + (1,) * (arr.ndim - 1))

    albedo = tile(pm.albedo); rough = tile(pm.rough)
    trans = tile(pm.trans); tint = tile(pm.tint)
    sheen = tile(pm.sheen); spec = tile(pm.spec)
    uvs = tile(pm.uvs)
    th = pm.thickness
    thickness = np.concatenate(
        [th * (1.0 + _d("flower.coef.whorl_thickness_gain")
               * (1 - pl["whorl"])) for pl in placements], 0)

    relax_stats = {"solver": solve_log}

    m = FlowerMesh(
        positions=positions.astype(np.float64),
        faces=faces.astype(np.int32),
        uvs=uvs.astype(np.float64),
        normals=normals,
        albedo=albedo, rough=rough, trans=trans, tint=tint,
        sheen=sheen, spec=spec, thickness=thickness,
        petal_count=total_n,
        placements=placements,
        petal_mesh=pm,
        flower_params=fp,
        relax_stats=relax_stats,
        sources=s,
    )
    m.n_verts = len(positions)
    m.n_faces = len(faces)
    # **花瓣 α 卡**（docs/216 §13）：整朵花瓣段都来自同一张卡 ⇒ 卡信息随花朵
    # 网格上传，导出器据此把花瓣面单独归到 petal_quad 材质组。
    if hasattr(pm, "petal_quad"):
        m.petal_quad = dict(pm.petal_quad)
    return m
