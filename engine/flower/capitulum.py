# -*- coding: utf-8 -*-
"""头状花序形态轴实现（docs/114-capitulum-morphology.md）。

四条形态轴：
  A1 盘区类型   floret_type：disc（管状盘花）/ ligulate（舌状花填充盘区）
  A2 舌状花     ray_whorl_count + ray_floret_count（可多轮）
  A3 总苞       involucre.rows[]（多轮 / 反折 / 刺 / 膜质附属片）
  A4 花盘形状   capitulum_shape（母线指数由 schemas/enums/capitulum_shape.json 提供）

**铁律 3**：本模块内不出现观感数值字面量 —— 系数一律取自
数据层 `schemas/_param_defaults.json` 的 `flower.coef.*`，
或 `AlgoRegistry`（枚举 → 算法参数）。数学/结构常数用注释标注。

装配保持纯函数：不读时钟、不读文件系统、不用全局 RNG。
"""
from __future__ import annotations

import numpy as np

from ..geom.algo_registry import registry
from ._defaults import _d
from .organs import OrganMesh, _hsl_lin

__all__ = ["rot_mesh_to_axis", "rot_mesh_to_frame", "radial_frame",
           "capitulum_profile", "capitulum_surface_point",
           "build_capitulum_base", "build_disc_florets",
           "build_ray_florets", "build_involucre",
           "CAPITULUM_SHAPES", "DISC_FLORET_STYLES", "INVOLUCRE_APPENDAGES"]

GOLDEN_ANGLE_DEG = _d("flower.coef.golden_angle_deg")


def _enum_values(enum_id: str) -> tuple:
    """词表取值集合（单一真源 = schemas/enums/<enum_id>.json）。"""
    import io as _io
    import json as _json
    from pathlib import Path
    p = (Path(__file__).resolve().parent.parent.parent
         / "schemas" / "enums" / (enum_id + ".json"))
    d = _json.load(_io.open(p, encoding="utf-8"))
    return tuple(v["value"] for v in d.get("values", []) if isinstance(v, dict))


CAPITULUM_SHAPES = _enum_values("capitulum_shape")
DISC_FLORET_STYLES = _enum_values("disc_floret_style")
INVOLUCRE_APPENDAGES = _enum_values("involucre_appendage")


# ---------------------------------------------------------------- 工具
def rot_mesh_to_axis(mesh: OrganMesh, axis, src_axis=(0.0, 1.0, 0.0)) -> OrganMesh:
    """把 mesh 的 `src_axis`（默认 **+Y = 花轴**）旋到 `axis`（法线同步旋转）。

    ⚠ **花瓣的长轴是 +X，不是 +Y**：本引擎的花被片在局部坐标里沿 +X 伸展
    （花瓣基部在原点，花轴为 +Y）。所以：
      · **盘花**（小花）按花轴定向 ⇒ 源轴 = +Y；
      · **舌状花**（单枚带状花被片）要沿径向铺开 ⇒ 源轴 = +X。

    返回**新**对象（不复用入参）—— 调用方的模板 mesh 有缓存，
    原地改会污染缓存（历史坑：同一网格被多次累加）。
    """
    import copy as _cp
    src = np.array(src_axis, dtype=np.float64)
    tgt = np.asarray(axis, dtype=np.float64)
    n = float(np.linalg.norm(tgt))
    if n < 1e-12:
        return _cp.deepcopy(mesh)
    tgt = tgt / n
    v = np.cross(src, tgt)
    c = float(np.dot(src, tgt))
    vn = float(np.linalg.norm(v))
    if vn < 1e-12:
        R = np.eye(3) if c > 0 else -np.eye(3)
    else:
        vx = np.array([[0.0, -v[2], v[1]], [v[2], 0.0, -v[0]], [-v[1], v[0], 0.0]])
        R = np.eye(3) + vx + vx @ vx * ((1.0 - c) / (vn * vn))
    out = _cp.deepcopy(mesh)
    out.positions = np.asarray(out.positions, np.float64) @ R.T
    out.normals = np.asarray(out.normals, np.float64) @ R.T
    return out


def rot_mesh_to_frame(mesh: OrganMesh, R3) -> OrganMesh:
    """用显式 3×3 标架旋转 mesh（列 = 局部轴在世界的像）。

    为什么不用 `rot_mesh_to_axis`（最小旋转）：舌状花要求
    **长轴 → 径向** 且 **面法线 → 朝上**，而最小旋转只保证长轴到位，
    面法线会随方位角翻转（ang=90° 时花瓣会朝下）。
    """
    import copy as _cp
    out = _cp.deepcopy(mesh)
    out.positions = np.asarray(out.positions, np.float64) @ np.asarray(R3, np.float64).T
    out.normals = np.asarray(out.normals, np.float64) @ np.asarray(R3, np.float64).T
    return out


def radial_frame(ang: float) -> np.ndarray:
    """舌状花标架：列 = [切向, 径向, 上]。

    ⇒ 局部 +Y（瓣片长轴）→ 径向；局部 +Z（近轴面）→ +Y（花盘正面朝上）。
    """
    ca, sa = np.cos(ang), np.sin(ang)
    tangential = np.array([-sa, 0.0, ca])
    radial = np.array([ca, 0.0, sa])
    up = np.array([0.0, 1.0, 0.0])
    return np.stack([tangential, radial, up], axis=1)


# ---------------------------------------------------------------- A4 花盘母线
def capitulum_profile(shape: str, R: float, H: float):
    """花盘母线 f(t) -> (r, z)。t=0 边缘，t=1 中心。

    母线指数来自 `schemas/enums/capitulum_shape.json` 的 algorithm.params
    （经 AlgoRegistry 读取）—— 代码内不写死指数。
    """
    params = registry().params("capitulum_shape", shape)
    p = float(params["radial_exp"])
    q = float(params["height_exp"])

    def f(t):
        t = float(np.clip(t, 0.0, 1.0))
        r = R * (np.cos(t * np.pi * 0.5) ** p)
        z = H * (np.sin(t * np.pi * 0.5) ** q)
        return float(r), float(z)
    return f


def capitulum_surface_point(profile, R: float, H: float,
                            radius: float, angle: float, y_base: float = 0.0):
    """花盘母线上半径 `radius` 处的点与法线。

    返回 (pos[3], normal[3])：局部坐标 **+Y 为花盘轴**，XZ 为盘面。
    法线由母线切向 (dr, dz) 旋 90° 得到 ⇒ 盘花"贴伏"在曲面上（F-01）。
    """
    iters = int(_d("flower.coef.capitulum_profile_bisect_iters"))
    lo, hi = 0.0, 1.0
    for _ in range(iters):
        mid = (lo + hi) * 0.5
        r_mid, _z_mid = profile(mid)
        if r_mid > radius:
            lo = mid
        else:
            hi = mid
    t = (lo + hi) * 0.5
    r, z = profile(t)
    dt = 1.0 / float(iters)
    r1, z1 = profile(max(0.0, t - dt))
    r2, z2 = profile(min(1.0, t + dt))
    dr, dz = (r2 - r1), (z2 - z1)
    # 母线切向 (dr, dz) 在 (径向, Y) 平面内；法线 = (dz, -dr)
    n_rad = dz
    n_y = -dr
    ln = float(np.hypot(n_rad, n_y))
    if ln < 1e-12:
        n_rad, n_y = 0.0, 1.0
        ln = 1.0
    n_rad, n_y = n_rad / ln, n_y / ln
    ca, sa = np.cos(angle), np.sin(angle)
    pos = np.array([r * ca, y_base + z, r * sa], np.float64)
    nrm = np.array([n_rad * ca, n_y, n_rad * sa], np.float64)
    return pos, nrm


# ---------------------------------------------------------------- 花托（盘基）
def build_capitulum_base(shape: str, R: float, H: float,
                         y_base: float = 0.0, color_hsl=(0, 0, 0)) -> OrganMesh:
    """花盘（共同花托）：母线旋转成闭合曲面。

    ⚠ 旧实现把 r=0 那一圈丢掉 ⇒ **盘心有洞**（实测）。
    本实现补上中心点扇面与底盖 ⇒ 单一流形闭合。
    """
    rings = int(_d("flower.coef.capitulum_base_rings"))
    sides = int(_d("flower.coef.capitulum_base_sides"))
    profile = capitulum_profile(shape, R, H)
    ts = np.linspace(0.0, 1.0, rings, endpoint=False)
    prof = [profile(float(t)) for t in ts]
    pr = np.array([p[0] for p in prof], np.float64)
    py = np.array([p[1] for p in prof], np.float64) + y_base
    th = np.linspace(0.0, 2.0 * np.pi, sides, endpoint=False)
    ct, st = np.cos(th), np.sin(th)
    X = pr[:, None] * ct[None, :]
    Z = pr[:, None] * st[None, :]
    Y = np.broadcast_to(py[:, None], X.shape)
    pos = np.stack([X, Y, Z], -1).reshape(-1, 3)
    idx = np.arange(len(pr) * sides).reshape(len(pr), sides)
    a = idx[:-1, :].ravel()
    b = idx[1:, :].ravel()
    a_r = np.roll(idx[:-1, :], -1, axis=1).ravel()
    b_r = np.roll(idx[1:, :], -1, axis=1).ravel()
    faces = np.concatenate([np.stack([a, b, b_r], 1), np.stack([a, b_r, a_r], 1)], 0)
    # 中心扇面（补洞）
    r_c, z_c = profile(1.0)
    center_idx = len(pos)
    pos = np.concatenate([pos, np.array([[0.0, y_base + z_c, 0.0]])], 0)
    last = idx[-1]
    for j in range(sides):
        jn = (j + 1) % sides
        faces = np.concatenate([faces, np.array([[last[j], last[jn], center_idx]])], 0)
    # 底盖（盘底封口）
    bottom_idx = len(pos)
    pos = np.concatenate([pos, np.array([[0.0, y_base, 0.0]])], 0)
    first = idx[0]
    for j in range(sides):
        jn = (j + 1) % sides
        faces = np.concatenate([faces, np.array([[first[jn], first[j], bottom_idx]])], 0)
    # 法线：参数曲面梯度（与 organs._revolve 同法）
    nh = len(pr)
    dZ = np.gradient(pos[:nh * sides].reshape(nh, sides, 3), axis=0)
    dT = np.gradient(pos[:nh * sides].reshape(nh, sides, 3), axis=1)
    nrm = np.cross(dT, dZ)
    ln = np.linalg.norm(nrm, axis=-1, keepdims=True)
    nrm = nrm / np.maximum(ln, 1e-12)
    nrm = nrm.reshape(-1, 3)
    radial = pos[:nh * sides].copy()
    radial[:, 1] = 0.0
    flip = np.sum(nrm * radial, -1) < 0
    nrm[flip] *= -1.0
    # 中心与底盖的法线（轴向）
    nrm = np.concatenate([nrm,
                          np.array([[0.0, 1.0, 0.0]]),
                          np.array([[0.0, -1.0, 0.0]])], 0)
    col = _hsl_lin(*color_hsl)
    return OrganMesh(pos, faces.astype(np.int32), nrm.astype(np.float32),
                      np.tile(col, (len(pos), 1)), kind="capitulum_base")


# ---------------------------------------------------------------- A1 盘花
def build_disc_florets(build_floret, count: int, profile, R: float, H: float,
                       y_base: float = 0.0, radius_frac: float = None,
                       style: str = "papillate", size_mm: float = 1.0,
                       lobes: int = 5, tilt_base: float = None,
                       tilt_gain: float = None):
    """盘花：黄金角铺盘 + **贴伏母线法线**。

    build_floret(style, scale, radius_ratio) -> OrganMesh（+Y 为小花长轴）
    返回 [(mesh, pos, yaw), ...]
    """
    n = int(count)
    if n <= 0:
        return []
    if radius_frac is None:
        radius_frac = float(_d("flower.coef.capitulum_disc_radius_frac"))
    ga = np.deg2rad(GOLDEN_ANGLE_DEG)
    size_gain = float(_d("flower.coef.disc_floret_size_gain"))
    height_gain = float(_d("flower.coef.disc_floret_height_gain"))
    # **盘花倾角/尺寸的预设通道**（原先只在旧路径里被读 => 新路径下是死参数，
    # docs/117 P2-1）。现在作为**对贴伏法线的小偏置**：中心近直立、外缘更平铺。
    # tilt 缺省回落 _d（回退链）；显式传 None ⇒ 用全局系数。
    tilt_base = (float(_d("flower.coef.capitulum_floret_tilt_base"))
                 if tilt_base is None else float(tilt_base))
    tilt_gain = (float(_d("flower.coef.capitulum_floret_tilt_gain"))
                 if tilt_gain is None else float(tilt_gain))
    scale_base = float(_d("flower.coef.capitulum_flower_scale_base"))
    scale_gain = float(_d("flower.coef.capitulum_flower_scale_gain"))
    out = []
    for i in range(n):
        t = (i + 0.5) / n
        rad = R * float(radius_frac) * np.sqrt(t)
        ang = i * ga
        pos, nrm = capitulum_surface_point(profile, R, H, rad, ang, y_base)
        ratio = rad / max(R, 1e-6)
        # 预设倾角（相对花托法线）→ 绕切向微转法线
        extra = np.deg2rad(tilt_base + tilt_gain * ratio)
        if abs(extra) > 1e-9:
            tang = np.array([-np.sin(ang), 0.0, np.cos(ang)])
            ax = np.cross(nrm, tang)
            na = float(np.linalg.norm(ax))
            if na > 1e-9:
                ax = ax / na
                c, s_ = np.cos(extra), np.sin(extra)
                nrm = nrm * c + np.cross(ax, nrm) * s_ + ax * float(np.dot(ax, nrm)) * (1 - c)
                nrm = nrm / max(float(np.linalg.norm(nrm)), 1e-12)
        sc = (1.0 + size_gain * (1.0 - ratio)) * (scale_base + scale_gain * ratio)
        mesh = build_floret(style, sc, ratio, lobes, height_gain)
        if mesh is None:
            continue
        out.append((rot_mesh_to_axis(mesh, nrm), pos, 0.0))
    return out


# ---------------------------------------------------------------- A2 舌状花
def build_ray_florets(build_ray, whorls, profile, R: float, H: float,
                      y_base: float = 0.0, angle_step_ratio: float = 0.5):
    """舌状花：多轮，挂在花托**边缘**，长轴沿径向平铺。

    build_ray(whorl_index, scale) -> OrganMesh（+Y 为舌片长轴）
    whorls: [{count, length, width, inset, z_offset, angle_offset}]
    返回 [(mesh, pos, yaw), ...]
    """
    inset_ratio = float(_d("flower.coef.capitulum_ray_whorl_inset_ratio"))
    z_step_ratio = float(_d("flower.coef.capitulum_ray_whorl_z_step_ratio"))
    scale_step = float(_d("flower.coef.capitulum_ray_whorl_scale_step"))
    out = []
    for wi, w in enumerate(whorls or []):
        n = int(w.get("count", 0))
        if n <= 0:
            continue
        inset = float(w.get("inset", 0.0)) + inset_ratio * R * wi
        rad = max(R - inset, 1e-6)
        z_off = float(w.get("z_offset", 0.0)) + z_step_ratio * R * wi
        ang0 = float(w.get("angle_offset", 0.0))
        # 契约 A-01：环状排列角步长 = 360 / count
        step = 2.0 * np.pi / n
        for i in range(n):
            ang = ang0 + i * step
            # 舌状花平铺：长轴沿径向（水平），高度取该半径处的盘面高度
            pos, nrm = capitulum_surface_point(profile, R, H, rad, ang, y_base)
            axis = np.array([np.cos(ang), 0.0, np.sin(ang)], np.float64)
            sc = scale_step ** wi
            mesh = build_ray(wi, sc)
            if mesh is None:
                continue
            # 显式标架：瓣片长轴 → 径向，瓣面 → 朝上（不随方位角翻转）
            out.append((rot_mesh_to_frame(mesh, radial_frame(ang)),
                        pos + np.array([0.0, z_off, 0.0]), 0.0))
    return out


# ---------------------------------------------------------------- A3 总苞（F-02）
def build_involucre(rows, R: float, H: float, y_base: float = 0.0,
                    color_hsl=(0, 0, 0)) -> OrganMesh:
    """总苞片：多轮、径向扫掠、可反折、先端可带刺/膜质附属物。

    rows: [{row_index, count, length, width, base_radius, tip_radius,
            base_z, tip_z, tilt_deg, appendage}]
    单位：length/width = mm；radius = 花盘半径的倍数；z = mm（相对花盘边缘平面）。
    厚度：沿法线生成背面（F-02 要真实体积，总苞片才有厚度感）。
    """
    width_exp = float(_d("flower.coef.involucre_width_profile_exp"))
    taper_start = float(_d("flower.coef.involucre_width_taper_start"))
    taper_amt = float(_d("flower.coef.involucre_width_taper_amt"))
    rise_exp = float(_d("flower.coef.involucre_rise_exp"))
    camber = float(_d("flower.coef.involucre_camber_ratio"))
    thick = float(_d("flower.coef.involucre_thickness_mm"))
    nu = int(_d("flower.coef.involucre_bract_segments"))
    nv = int(_d("flower.coef.involucre_bract_width_segments"))
    rows = rows or []
    all_pos, all_faces = [], []
    offset = 0
    col = _hsl_lin(*color_hsl)
    for row in rows:
        n = int(row.get("count", 0))
        if n <= 0:
            continue
        L = float(row.get("length", 0.0))
        W = float(row.get("width", 0.0))
        r0 = float(row.get("base_radius", 0.0)) * R
        r1 = float(row.get("tip_radius", 0.0)) * R
        z0 = float(row.get("base_z", 0.0))
        z1 = float(row.get("tip_z", 0.0))
        tilt = np.deg2rad(float(row.get("tilt_deg", 0.0)))
        app = str(row.get("appendage", "none") or "none")
        app_params = registry().params("involucre_appendage", app)
        app_len = float(app_params["appendage_len_ratio"]) * L
        app_wid = float(app_params["appendage_width_ratio"]) * W
        # **苞片几何语义**（docs/114 §2.5）：
        #   基部半径(base_radius) 决定"长在哪"；
        #   长度(length) + 倾角(tilt_deg) 决定"伸多远、往哪翘"；
        #   ⇒ 先端位置 = 基部 + length·(cos tilt, sin tilt)（径向, 高度）
        #   tip_radius / tip_z 若给出（>0）则**覆盖**派生值（用于反折等特例）。
        ct0, st0 = np.cos(tilt), np.sin(tilt)
        run = L * ct0
        rise = L * st0
        if float(row.get("tip_radius", 0.0)) > 0:
            run = (r1 - r0)
        if row.get("tip_z", None) is not None:
            rise = (z1 - z0)
        step = 2.0 * np.pi / n            # 契约 A-01：radial_step_deg = 360/count
        ct, st = np.cos(tilt), np.sin(tilt)
        for i in range(n):
            ang = float(row.get("angle_offset", 0.0)) + i * step
            ca, sa = np.cos(ang), np.sin(ang)
            vs = []
            for iu in range(nu + 1):
                u = iu / nu
                rr = r0 + run * u
                zz = z0 + rise * (np.sin(u * np.pi * 0.5) ** rise_exp)
                half = 0.5 * W * (np.sin(np.pi * min(1.0, u * 0.93)) ** width_exp)
                half *= 1.0 - taper_amt * max(0.0, (u - taper_start) / max(1e-6, 1.0 - taper_start))
                for iv in range(nv + 1):
                    v = -1.0 + 2.0 * iv / nv
                    yy = zz + camber * W * (1.0 - v * v) * np.sin(np.pi * u)
                    # 绕切向轴旋转：正 tilt = 先端抬起（直立），负 = 外翻反折
                    xr = rr * ct - yy * st
                    yr = rr * st + yy * ct
                    vs.append([xr * ca - v * half * sa, yr, xr * sa + v * half * ca])
            vs = np.array(vs, np.float64)
            fs = []
            for iu in range(nu):
                for iv in range(nv):
                    a0 = offset + iu * (nv + 1) + iv
                    b0 = offset + (iu + 1) * (nv + 1) + iv
                    # 三角化（与其它器官的面元数一致，便于 merge）
                    fs.append([a0, b0, b0 + 1])
                    fs.append([a0, b0 + 1, a0 + 1])
            if app != "none" and app_len > 0:
                tip_iu = nu
                tip_iv = nv // 2
                p_tip = vs[tip_iu * (nv + 1) + tip_iv]
                radial = np.array([np.cos(ang), 0.0, np.sin(ang)], np.float64)
                if app == "spine":
                    _base = float(_d("flower.coef.involucre_appendage_base_ratio"))
                    _drop = float(_d("flower.coef.involucre_appendage_drop_ratio"))
                    tri = [p_tip + radial * app_len,
                           p_tip + radial * app_len * _base - np.array([0.0, app_len * _drop, 0.0]),
                           p_tip + radial * app_len * _base]
                else:
                    w2 = 0.5 * app_wid
                    tan = np.array([-np.sin(ang), 0.0, np.cos(ang)], np.float64)
                    _drop = float(_d("flower.coef.involucre_membrane_drop_ratio"))
                    tri = [p_tip + radial * app_len + tan * w2,
                           p_tip + radial * app_len - np.array([0.0, app_len * _drop, 0.0]),
                           p_tip + radial * app_len - tan * w2]
                b = offset + len(vs)
                vs = np.concatenate([vs, np.array(tri, np.float64)], 0)
                fs.append([b, b + 1, b + 2])
            fn = np.zeros_like(vs)
            for f in fs:
                # f 是**全局**索引（带 offset），vs 是本苞片的局部数组
                lf = [f[0] - offset, f[1] - offset, f[2] - offset]
                p0, p1, p2 = vs[lf[0]], vs[lf[1]], vs[lf[2]]
                nvec = np.cross(p1 - p0, p2 - p0)
                lnn = float(np.linalg.norm(nvec))
                if lnn > 1e-12:
                    nvec = nvec / lnn
                for vi in lf:
                    fn[vi] += nvec
            lnn = np.linalg.norm(fn, axis=1, keepdims=True)
            fn = fn / np.maximum(lnn, 1e-12)
            all_pos.append(vs)
            all_faces.append(np.array(fs, np.int32))
            offset += len(vs)
    if not all_pos:
        return None
    pos = np.concatenate(all_pos, 0)
    faces = np.concatenate(all_faces, 0)
    # 顶点法线（跨苞片累加后归一）
    fn = np.zeros_like(pos)
    for f in faces:
        p0, p1, p2 = pos[f[0]], pos[f[1]], pos[f[2]]
        nvec = np.cross(p1 - p0, p2 - p0)
        lnn = float(np.linalg.norm(nvec))
        if lnn > 1e-12:
            nvec = nvec / lnn
        for vi in f:
            fn[vi] += nvec
    lnn = np.linalg.norm(fn, axis=1, keepdims=True)
    fn = fn / np.maximum(lnn, 1e-12)
    # 背面层（厚度）
    n_front = len(pos)
    back = pos - fn * thick
    pos = np.concatenate([pos, back], 0)
    fn = np.concatenate([fn, -fn], 0)
    back_faces = (faces[:, ::-1] + n_front)
    return OrganMesh(pos, np.concatenate([faces, back_faces], 0),
                      fn.astype(np.float32),
                      np.tile(col, (len(pos), 1)), kind="involucre")
