# -*- coding: utf-8 -*-
"""片状器官低模模态（blade）：极简网格承载低频形变 + α 卡承载高频轮廓。

依据 `docs/216-blade-lowpoly-mode.md` §4。两条产线互不干扰：

  · 高模：`engine/leaf/lamina.py`（叶）/ `engine/morph/build.py::build_petal_mesh`（花）
    本模块**不修改**它们，只在低模分支里被调用。
  · 低模 blade：本模块。叶与花**共用同一套四参数解析曲面**，差别只在半宽包络取法。

曲面式（与听雨园 `tlBlade` 同构，已由 `exports/lowpoly_petal_probe` 实测验证）：

    X = u · H(v)                                          H(v) 半宽包络（mm）
    Z = fold·|X| − curl·v²·L + cup·H(v)·(1−u²) + tw·X·v − 0.6·cup·H(v)·u⁴

    fold = tan(fold_deg)      ← 横向 V 折
    curl = curl_ratio         ← 沿长轴端部下卷（v² 起翘，基部与尖端差分）
    cup  = cup_ratio          ← 横向杯形（中脉低、边缘高）
    tw   = tan(twist_deg)     ← 绕长轴扭转
    0.6  ← 听雨园原式系数（边缘翻转抑制），非可调，登记于 docs/216 §4.2

锯齿 / 叶裂 / 脉纹 / 斑点**零几何参数**：由 α 卡承担（本模块只给 UV）。
"""

from __future__ import annotations

import numpy as np

__all__ = [
    "BLADE_GRID",
    "blade_grid_shape",
    "blade_n_tri",
    "resolve_blade",
    "half_envelope_leaf",
    "blade_surface",
    "build_blade_geometry",
    "build_blade_leaf",
    "build_blade_leaf_mesh",
    "build_blade_petal",
]

# 拓扑档位 → (nu, nv)。三角数 = 2·(nu−1)·(nv−1)
def _d(path: str):
    """数据层默认值（`schemas/_param_defaults.json` 点路径键）。

    缺键**必须报错**（AGENTS 铁律 3：参数缺失不许猜默认值，默认值只写数据层）。
    """
    from .params import _d as _leaf_d   # 同包默认值表
    v = _leaf_d(path)
    if v is None:
        raise KeyError("缺数据层默认值：%s（先写 schemas/_param_defaults.json）" % path)
    return v


BLADE_GRID = {"grid12": (3, 4), "grid20": (4, 5)}

# 听雨园原式边缘翻转抑制系数（docs/216 §4.2 登记；值在数据层，非 preset 可调）
_CUP_EDGE_COEF = _d("leaf.blade.coef.cup_edge")

# 端部最小半宽（× 最大半宽）：包络在 v=0/1 处归零，若直接取零则整行顶点
# 退化成一条线 ⇒ 该行所有三角零面积、法线 NaN。留 3% 窄条，尖端形状由 α 卡承担。
_MIN_HALF_RATIO = _d("leaf.blade.coef.min_half_ratio")
# 花瓣端部半宽：叶尖要尖（3%），花瓣端部是宽瓣尾（22%）——同一网格口径、
# 仅端部夹值不同，避免玉兰/郁金香 9 片花瓣被压成"尖刺"三角（实测视觉判据）。
_PETAL_TIP_RATIO = _d("leaf.blade.coef.petal_tip_half_ratio")


def clamp_half(half_fn, half_max: float, tip_ratio: float | None = None):
    """包络 → 端部夹到最小半宽（保证网格无退化行）。

    `tip_ratio` 缺省 = 叶口径（3%）；花瓣传 `petal_tip_half_ratio`（数据层 0.22）。
    """
    r = _MIN_HALF_RATIO if tip_ratio is None else float(tip_ratio)
    w_min = r * float(half_max)
    return lambda v: np.maximum(np.asarray(half_fn(v), dtype=np.float64), w_min)


def blade_grid_shape(topology: str, nu: int | None = None,
                     nv: int | None = None) -> tuple[int, int]:
    """拓扑名 → (nu, nv)。显式 nu/nv 优先（精度档覆盖档位缺省）。"""
    if topology in BLADE_GRID:
        dnu, dnv = BLADE_GRID[topology]
        return (int(nu) if nu else dnu, int(nv) if nv else dnv)
    return (int(nu) if nu else 3, int(nv) if nv else 4)


def blade_n_tri(nu: int, nv: int) -> int:
    return int(2 * (nu - 1) * (nv - 1))


def _weighted_normals(pos: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """面面积加权顶点法线（card 口径最终曲面用；Color 口径仍走解析法线）。"""
    P = np.asarray(pos, np.float64).reshape(-1, 3)
    F = np.asarray(faces, np.int64).reshape(-1, 3)
    nrm = np.zeros_like(P)
    if len(F) == 0:
        return nrm
    e1 = P[F[:, 1]] - P[F[:, 0]]
    e2 = P[F[:, 2]] - P[F[:, 0]]
    fn = np.cross(e1, e2)
    area = 0.5 * np.linalg.norm(fn, axis=1)
    fn = fn / np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
    for i in range(3):
        np.add.at(nrm, F[:, i], fn * area[:, None])
    ln = np.linalg.norm(nrm, axis=1, keepdims=True)
    return nrm / np.maximum(ln, 1e-12)


def _as_bool(v, default: bool = True) -> bool:
    """query 字符串 → 布尔（"0"/"false"/"" 一律 False；不能直接 bool("0")）。"""
    if v is None:
        return default
    if isinstance(v, str):
        return v.strip().lower() not in ("0", "false", "no", "off", "")
    return bool(v)


def resolve_blade(section: dict | None, prefix: str = "leaf") -> dict:
    """读 preset 低模段 → 归一化形变参数（含拓扑与派生开关）。

    `section` 可传 preset 的 `leaf` / `flower` 段；低模段允许嵌套
    `leaf["lowpoly"]` 或扁平挂在 `geometry.lowpoly`，两处都认。
    """
    if section is not None and not isinstance(section, dict):
        # dataclass（LeafParams）：读扁平 lowpoly_* 字段
        lp = {}
        for k in ("topology", "nu", "nv", "fold_deg", "curl_ratio",
                  "cup_ratio", "twist_deg", "derive", "single_sided",
                  "blade_surface"):
            v = getattr(section, "lowpoly_" + k, None)
            if v is not None:
                lp[k] = v
        sec = {}
    else:
        sec = section or {}
        lp = sec.get("lowpoly") if isinstance(sec.get("lowpoly"), dict) else {}
        if not lp:
            geom = sec.get("geometry") if isinstance(sec.get("geometry"), dict) else {}
            lp = geom.get("lowpoly") if isinstance(geom.get("lowpoly"), dict) else {}

    topology = str(lp.get("topology") or
                   _d(f"{prefix}.geometry.lowpoly.topology"))
    nu = lp.get("nu") if lp.get("nu") is not None else \
        _d(f"{prefix}.geometry.lowpoly.nu")
    nv = lp.get("nv") if lp.get("nv") is not None else \
        _d(f"{prefix}.geometry.lowpoly.nv")
    nu = None if str(nu or 0).strip() in ("0", "", "None") else nu
    nv = None if str(nv or 0).strip() in ("0", "", "None") else nv
    have_size = bool(nu) or bool(nv)
    nu_i, nv_i = blade_grid_shape(topology, nu, nv)

    par = {
        "topology": topology,
        "nu": nu_i,
        "nv": nv_i,
        "n_tri": blade_n_tri(nu_i, nv_i),
        "fold_deg": float(lp.get("fold_deg", _d(
            f"{prefix}.geometry.lowpoly.fold_deg"))),
        "curl_ratio": float(lp.get("curl_ratio", _d(
            f"{prefix}.geometry.lowpoly.curl_ratio"))),
        "cup_ratio": float(lp.get("cup_ratio", _d(
            f"{prefix}.geometry.lowpoly.cup_ratio"))),
        "twist_deg": float(lp.get("twist_deg", _d(
            f"{prefix}.geometry.lowpoly.twist_deg"))),
        "derive": _as_bool(lp.get("derive",
                                 _d(f"{prefix}.geometry.lowpoly.derive")), True),
        "single_sided": _as_bool(lp.get("single_sided", True), True),
        "explicit_size": have_size,
    }
    _surf = str(lp.get("blade_surface") or
                _d(f"{prefix}.geometry.lowpoly.blade_surface")).strip().lower()
    par["surface"] = _surf if _surf in ("color", "card") else "color"
    par["restore_weight"] = float(_d("leaf.blade.card.restore_weight"))
    return par


# ---------------------------------------------------------------- 半宽包络
def half_envelope_leaf(p, v: np.ndarray | None = None,
                       n: int = 129) -> tuple[np.ndarray, np.ndarray]:
    """叶半宽包络（超椭圆剖面，**不含叶裂/锯齿** —— 高频轮廓归 α 卡）。

    与 `engine/leaf/lamina.py::_outline` 的包络同源（同一个
    `_super_envelope` 与 `resolve_leaf_outline`），因此 blade 叶的宏观
    轮廓与高模叶一致；差别只是 blade 不叠叶裂/波纹（那些由卡的 α 承担）。
    """
    from .lamina import _super_envelope, resolve_leaf_outline, _data_default

    L = float(p.ref_length_mm)
    code = str(p.outline_shape)
    prof = resolve_leaf_outline(code)
    env_p = dict(prof["envelope"]) if prof.get("known") else {}

    wp_env = float(env_p.get("widest_point", 0.5))
    wp_def = float(_data_default("leaf.geometry.widest_point", 0.5))
    wp = wp_env if abs(float(p.widest_point) - wp_def) < 1e-9 else float(p.widest_point)
    wp = float(np.clip(wp, 0.08, 0.92))

    lwr_env = float(env_p.get("lw_ratio", 2.0))
    _lwr_raw = _data_default("leaf.geometry.length_width_ratio")
    lwr_def = float(_lwr_raw) if _lwr_raw is not None else lwr_env
    lwr = (lwr_env if abs(float(p.length_width_ratio) - lwr_def) < 1e-9
           else float(p.length_width_ratio))
    lwr = float(np.clip(lwr, 0.05, 20.0))

    kb = float(env_p.get("exp_base")) if env_p.get("exp_base") is not None else 2.0
    kt = float(env_p.get("exp_tip")) if env_p.get("exp_tip") is not None else 2.0
    half_max = 0.5 * (L / lwr)

    vv = np.linspace(0.0, 1.0, n) if v is None else np.asarray(v, dtype=np.float64)
    half = half_max * _super_envelope(vv, wp, kb, kt)
    return vv, half


def _half_deriv(half_fn, v: np.ndarray) -> np.ndarray:
    """半宽对 v 的导数（中心差分；半宽本身是幂函数/插值，差分足够）。"""
    eps = 1e-4
    vp = np.clip(v + eps, 0.0, 1.0)
    vm = np.clip(v - eps, 0.0, 1.0)
    return (half_fn(vp) - half_fn(vm)) / (vp - vm + 1e-12)


# ---------------------------------------------------------------- 解析曲面
def blade_surface(u: np.ndarray, v: np.ndarray, half_fn, L: float,
                  par: dict) -> tuple[np.ndarray, np.ndarray]:
    """四参数解析曲面：返回 (P, N)，P=(...,3) mm，N 为单位法线（朝 +Z 面）。

    `u ∈ [-1,1]`（横向）、`v ∈ [0,1]`（长轴 0=基部）。法线由偏导叉积解析求得
    （docs/216 §6.3 断言：解析法线邻面夹角中位 ≤3°）。
    """
    fold = float(np.tan(np.deg2rad(par["fold_deg"])))
    curl = float(par["curl_ratio"])
    cup = float(par["cup_ratio"])
    tw = float(np.tan(np.deg2rad(par["twist_deg"])))

    H = half_fn(v)                      # 半宽 mm（与 u 同形广播）
    Hp = _half_deriv(half_fn, v)        # dH/dv

    X = u * H
    Y = v * L
    Z = (fold * np.abs(X)
         - curl * (v ** 2) * L
         + cup * H * (1.0 - u ** 2)
         + tw * X * v
         - _CUP_EDGE_COEF * cup * H * (u ** 4))

    # **card 口径**：轮廓归 α 卡，网格只表达中段曲面弯曲。
    # 基部 v=0 / 顶部 v=1 两行位移锁死（a=0），形变按 sin(πv) 包络到中段；
    # 再按 restore_weight 向静止平面部分还原，压住邻边 3D 边长漂移。
    if str(par.get("surface", "color")).strip().lower() == "card":
        _w = float(par["restore_weight"])
        _a = np.sin(np.pi * v)
        Z = Z * (_w * _a)

    # 偏导（mm / 参数域单位）
    su = np.sign(u) * fold * H
    dZ_du = (su - 2.0 * cup * H * u + tw * H * v
             - 4.0 * _CUP_EDGE_COEF * cup * H * (u ** 3))
    dZ_dv = (fold * np.abs(u) * Hp
             - 2.0 * curl * v * L
             + cup * Hp * (1.0 - u ** 2)
             + tw * u * (Hp * v + H))
    dX_dv = u * Hp

    tu = np.stack([H, np.zeros_like(H), dZ_du], -1)
    tv = np.stack([dX_dv, np.full_like(H, L), dZ_dv], -1)
    n = np.cross(tu, tv)
    nl = np.linalg.norm(n, axis=-1, keepdims=True)
    n = n / np.maximum(nl, 1e-12)
    # 统一朝 +Z（cross(tu,tv) 的 z 分量 = H·L > 0，已正向；此步仅防退化行）
    n[..., 2] = np.where(np.abs(n[..., 2]) < 1e-9, 1.0, n[..., 2])
    return np.stack([X, Y, Z], -1), n


def build_blade_geometry(nu: int, nv: int, half_fn, L: float, par: dict,
                         single_sided: bool = True) -> dict:
    """规则网格 → positions / faces / uvs / normals / v / u / half。

    UV = ((u+1)/2, v)：与高模 `build_petal_mesh` 的 UV 口径完全一致，
    因此同一张 α 卡在高模与低模之间可直接复用。
    """
    u = np.linspace(-1.0, 1.0, nu)
    v = np.linspace(0.0, 1.0, nv)
    U, V = np.meshgrid(u, v, indexing="xy")     # (nv, nu)

    P, N = blade_surface(U, V, half_fn, L, par)

    pos = P.reshape(-1, 3).astype(np.float64)
    norm = N.reshape(-1, 3).astype(np.float32)
    uvs = np.stack([(U + 1.0) * 0.5, V], -1).reshape(-1, 2)

    idx = np.arange(nv * nu).reshape(nv, nu)
    a = idx[:-1, :-1].ravel()
    b = idx[:-1, 1:].ravel()
    c = idx[1:, :-1].ravel()
    d = idx[1:, 1:].ravel()
    faces = np.concatenate([np.stack([a, b, c], 1), np.stack([b, d, c], 1)], 0)

    # card 口径的 Z 被端部权重 + 还原系数缩放，解析导数不再对应最终曲面 ⇒
    # 用最终位置按面面积加权重算顶点法线（color 口径仍走解析法线）。
    if str(par.get("surface", "color")).strip().lower() == "card":
        norm = _weighted_normals(pos, faces).astype(np.float32)
    if not single_sided:
        base = len(pos)
        pos = np.vstack([pos, pos.copy()])
        norm = np.vstack([norm, -norm])
        uvs = np.vstack([uvs, uvs])
        faces = np.vstack([faces, faces[:, ::-1] + base])

    return {
        "positions": pos, "faces": faces.astype(np.int32), "normals": norm,
        "uvs": uvs, "n_verts": len(pos), "n_faces": len(faces),
        "u": u, "v": v, "half": half_fn(v), "length_mm": float(L),
    }



# ---------------------------------------------------------------- 派生（高模场 → 四参数）
_LEAF_DERIVE_CACHE: dict = {}


def _bilinear(zg: np.ndarray, nu: int, nv: int, u: np.ndarray,
              v: np.ndarray) -> np.ndarray:
    """(nv,nu) 网格 → 任意 (u,v) 参数点双线性采样。"""
    fu = (np.asarray(u, dtype=np.float64) + 1.0) * 0.5 * (nu - 1)
    fv = np.asarray(v, dtype=np.float64) * (nv - 1)
    iu = np.clip(np.floor(fu).astype(int), 0, nu - 2)
    iv = np.clip(np.floor(fv).astype(int), 0, nv - 2)
    du = fu - iu
    dv = fv - iv
    r0 = zg[iv, iu] * (1 - du) + zg[iv, iu + 1] * du
    r1 = zg[iv + 1, iu] * (1 - du) + zg[iv + 1, iu + 1] * du
    return r0 * (1 - dv) + r1 * dv


def derive_fit(z_pts: np.ndarray, u: np.ndarray, v: np.ndarray,
               H: np.ndarray, L: float) -> dict:
    """高模中面 z（在 blade 网格点上）→ 最小二乘反解四参数。

    基函数与 `blade_surface` 逐项对应，因此派生的四参数**最优逼近**高模形变：
        Z ≈ c1·|X| + c2·(−v²L) + c3·(H(1−u²) − 0.6H·u⁴) + c4·X·v
    返回 fold_deg / curl_ratio / cup_ratio / twist_deg（度与无量纲），
    以及残差 RMS（mm）供门禁判断派生是否可信。
    """
    X = u * H
    b1 = np.abs(X)
    b2 = -(v ** 2) * L
    b3 = H * (1.0 - u ** 2) - _CUP_EDGE_COEF * H * (u ** 4)
    b4 = X * v
    A = np.stack([b1.ravel(), b2.ravel(), b3.ravel(), b4.ravel()], -1)
    z = np.asarray(z_pts, dtype=np.float64).ravel()
    c, *_ = np.linalg.lstsq(A, z, rcond=None)
    resid = float(np.sqrt(np.mean((A @ c - z) ** 2)))
    return {
        "fold_deg": float(np.degrees(np.arctan(c[0]))),
        "curl_ratio": float(c[1]),
        "cup_ratio": float(c[2]),
        "twist_deg": float(np.degrees(np.arctan(c[3]))),
        "resid_mm": resid,
    }


def derive_leaf_params(p, par: dict) -> dict:
    """叶：用**高模产线本身**在 33×33 LOD 上跑一次 → 中面 z → 最小二乘反解四参数。

    为什么不用 `build_fields` 的 z：叶的中面在生长场里是平的（docs/20 §5.3
    "叶无 deformation 阶段"），横向杯形 `_cup_radial`、纵向弓形 `_arch_lamina`、
    叶尖卷曲 `_curl_tip` 全在 `build_leaf_lamina` 里后处理 ⇒ 只采样场会得到
    全零四参数（实测 maple：fold/curl/cup/twist 全 0）。因此派生必须走
    `build_leaf_lamina`，但把分辨率压到 33×33，并按参数签名缓存。
    """
    from .lamina import build_leaf_lamina, _warp_u, _warp_v

    key = (str(p.outline_shape), round(float(p.ref_length_mm), 3),
           round(float(p.length_width_ratio), 4), round(float(p.widest_point), 4),
           str(p.apex), str(p.base), str(p.symmetry),
           round(float(getattr(p, "margin_curl_angle_deg", 0.0) or 0.0), 2),
           round(float(getattr(p, "leaf_angle_deg", 0.0) or 0.0), 2))
    if key in _LEAF_DERIVE_CACHE:
        return _LEAF_DERIVE_CACHE[key]

    L = float(p.ref_length_mm)
    vv, half = half_envelope_leaf(p)
    half_max = float(half.max())
    n = 33
    mesh = build_leaf_lamina(p, nu=n, nv=n)
    u = _warp_u(n)                 # 高模同款参数域（边缘加密）
    v = _warp_v(n)
    U, V = np.meshgrid(u, v, indexing="xy")
    z = np.asarray(mesh.positions[:, 2], dtype=np.float64).reshape(n, n)
    hf = clamp_half(lambda t: np.interp(np.asarray(t, np.float64), vv, half),
                    half_max)
    fit = derive_fit(z, U, V, hf(V), L)
    _LEAF_DERIVE_CACHE[key] = fit
    return fit


# ---------------------------------------------------------------- 叶
def build_blade_leaf(p, par: dict | None = None, single_sided: bool = True) -> dict:
    """单片 blade 叶几何（未装配、局部坐标：Y 沿叶长、Z 朝正面）。

    调用方负责打 `kind="leaf_quad"` / 挂 α 卡 / UV。高频轮廓（叶裂、锯齿、
    脉纹）不在几何里，由卡的 α 承担（docs/216 §2）。
    """
    par = dict(par or resolve_blade(
        {"lowpoly": p.blade_section} if hasattr(p, "blade_section") else None,
        "leaf"))
    if par.get("derive"):
        par.update({k: v for k, v in derive_leaf_params(p, par).items()
                    if k != "resid_mm"})
    vv, half = half_envelope_leaf(p)
    L = float(p.ref_length_mm)

    def half_fn(v):
        return np.interp(np.asarray(v, dtype=np.float64), vv, half)

    half_fn = clamp_half(half_fn, float(half.max()))
    # **card 口径**：轮廓/瓣形归 α 卡，几何用常量半宽矩形网格（与花瓣卡同口径，
    # docs/216 §13）—— 端部行不再被包络压向中脉、相邻点保持规则网格边距；
    # 收窄/尖刺剪影全由卡的 alpha 裁出。包络剖面仍保留给卡↔包络校验。
    if str(par.get("surface", "color")).strip().lower() == "card":
        _hmax = float(np.max(half_fn(np.linspace(0.0, 1.0, 129))))
        half_fn = (lambda v, _h=_hmax:
                   np.full(np.asarray(v, dtype=np.float64).shape, _h))
    g = build_blade_geometry(par["nu"], par["nv"], half_fn, L, par,
                             single_sided=single_sided)
    g["outline_half"] = half          # 包络半宽剖面（给 card_envelope_match 用）
    g["outline_v"] = vv
    g["blade_par"] = dict(par)        # 生效参数（derive 后的真值）
    return g


# ---------------------------------------------------------------- 花
def build_blade_leaf_mesh(p, par: dict | None = None):
    """blade 叶 → `OrganMesh`（装配层零改动：位置/法线/UV/顶点通道齐全）。

    通道取自高模 LOD33 的 `build_leaf_lamina`（同一套颜色/厚度/脉纹规则），
    按参数域最近邻映射到 12/20 点网格上；几何由本模块解析曲面给出。
    `kind="leaf_quad"` + `uvs` ⇒ 导出器走 α 卡材质分组（DITHERED）。
    """
    from engine.flower.organs import OrganMesh
    from .lamina import build_leaf_lamina, _warp_u, _warp_v

    par = par or resolve_blade(p, "leaf")
    g = build_blade_leaf(p, par)
    n = int(g["positions"].shape[0])

    nref = 33
    ref = build_leaf_lamina(p, nu=nref, nv=nref)
    uw, vw = _warp_u(nref), _warp_v(nref)

    u = g["uvs"][:, 0] * 2.0 - 1.0            # UV → 参数域
    v = g["uvs"][:, 1]
    iu = np.clip(np.searchsorted(uw, u), 0, nref - 1)
    iv = np.clip(np.searchsorted(vw, v), 0, nref - 1)
    cell = iv * nref + iu

    def chan(name, ncomp, default, flat=False):
        """flat=True 返回 1-D（OrganMesh 标量通道口径，必须与叶柄一致才能 merge）。"""
        a = getattr(ref, name, None)
        if a is None:
            base = np.tile(np.asarray(default, np.float32), (n, 1))
            return base[:, 0] if flat else base
        a = np.asarray(a, np.float32)
        if a.ndim == 1:
            return a[cell] if flat else a[cell][:, None]
        return a[cell][:, 0] if (flat and a.shape[1] == 1) else a[cell]

    lam = OrganMesh(
        g["positions"].astype(np.float64),
        g["faces"].astype(np.int32),
        g["normals"].astype(np.float32),
        chan("albedo", 3, tuple(_d("leaf.blade.fallback.albedo_rgb"))),
        kind="leaf_quad",
    )
    lam.uvs = g["uvs"].astype(np.float64)
    lam.rough = chan("rough", 1, _d("leaf.blade.fallback.rough"), flat=True)
    lam.trans = chan("trans", 1, _d("leaf.blade.fallback.trans"), flat=True)
    lam.sheen = chan("sheen", 1, 0.0, flat=True)
    lam.tint = chan("tint", 3, (1.0, 1.0, 1.0))
    lam.spec = chan("spec", 1, 0.5, flat=True) if getattr(ref, "spec", None) is not None \
        else np.full(n, 0.5, np.float32)
    th = getattr(ref, "thickness", None)
    lam.thickness = np.full(n, float(np.mean(np.asarray(th, np.float32)))
                            if th is not None and np.asarray(th).size else _d("leaf.blade.fallback.thickness"),
                            np.float32)
    bp = g.get("blade_par", par)
    lam.leaf_quad = {
        "length_mm": float(g["length_mm"]),
        "width_mm": float(np.max(g["half"]) * 2.0),
        "topology": str(bp["topology"]),
        "surface": str(bp.get("surface", "color")),
        "n_tri": int(g["n_faces"]),
        "derive": bool(bp.get("derive")),
        "fold_deg": float(bp["fold_deg"]),
        "curl_ratio": float(bp["curl_ratio"]),
        "cup_ratio": float(bp["cup_ratio"]),
        "twist_deg": float(bp["twist_deg"]),
    }
    lam.n_verts = n
    lam.n_faces = int(g["faces"].shape[0])
    return lam


def build_blade_petal(s, single_sided: bool = True, field_nu: int = 33,
                      field_nv: int = 33, par: dict | None = None,
                      nu: int | None = None, nv: int | None = None):
    """单片 blade 花瓣 → `PetalMesh`（字段与高模 `build_petal_mesh` 完全同构，
    因此 `assemble` / `apply_placement` / 材质链路零改动）。

    与旧 `lowpoly` 盘的区别：极坐标盘（49v/80f）→ 规则网格（12v/12f 或 20v/24f），
    四参数在 12v 上**真生效**（旧 4v 卡 fold/cup 结构性失效）。
    """
    from ..morph.build import PetalMesh, build_fields, build_vertex_shading

    par = par or resolve_blade(getattr(s, "blade_section", None), "flower")
    nu = int(nu or par["nu"])
    nv = int(nv or par["nv"])

    # 低精度场：12~20 点网格不需要 400×600 场（旧低模用 60×40，此处更省）
    _fn = max(int(field_nu), 33)
    _fv = max(int(field_nv), 33)
    f = build_fields(s, nv=_fv, nu=_fn)
    v_src = f.V[:, 0]
    half_1d = 0.5 * (np.interp(np.linspace(0, 1, 129), v_src, f.half)
                     + np.interp(np.linspace(0, 1, 129), v_src, f.half_r))
    vv = np.linspace(0.0, 1.0, 129)

    def half_fn0(v):
        return np.interp(np.asarray(v, dtype=np.float64), vv, half_1d)

    half_fn = clamp_half(half_fn0, float(half_1d.max()), _PETAL_TIP_RATIO)
    # **α 卡模式**（docs/216 §13）：有花瓣卡时几何只做"卡匹配矩形"——
    #   半宽 = 瓣长/(2·aspect)，UV 0..1 正好铺满整张卡；轮廓/锯齿/瓣形全部交给
    #   卡的 alpha。四参数（fold/curl/cup/twist）仍作用在同一矩形网格上。
    _card = str((par or {}).get("petal_quad_tex") or "")
    _card_meta = None
    if _card:
        from .quad import load_tex_meta
        import os as _os
        _base = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
        _abs = _card if _os.path.isabs(_card) else _os.path.join(_base, _card)
        _card_meta = load_tex_meta(_abs)
        _asp = float((_card_meta or {}).get("aspect_h_over_w") or 1.0)
        _w2 = float(s.length_mm) / (2.0 * _asp)
        half_fn = (lambda v, _w=_w2: np.full(np.asarray(v, dtype=np.float64).shape, _w))
    elif str((par or {}).get("surface", "color")).strip().lower() == "card":
        # 无卡贴图的 card 口径：同样走常量半宽矩形，端部行不被包络压向中脉
        _w2 = float(half_1d.max())
        half_fn = (lambda v, _w=_w2: np.full(np.asarray(v, dtype=np.float64).shape, _w))
    L = float(s.length_mm)
    par = dict(par)
    if par.get("derive"):
        zg = np.asarray(f.z, dtype=np.float64)
        zg = zg.reshape(_fv, _fn) if zg.ndim == 2 else zg
        u_g = np.linspace(-1.0, 1.0, nu)
        v_g = np.linspace(0.0, 1.0, nv)
        Ug, Vg = np.meshgrid(u_g, v_g, indexing="xy")
        fit = derive_fit(_bilinear(zg, _fn, _fv, Ug, Vg), Ug, Vg,
                         half_fn(Vg), L)
        par.update({k: v for k, v in fit.items() if k != "resid_mm"})
    g = build_blade_geometry(nu, nv, half_fn, L, par, single_sided=single_sided)

    # 顶点通道：在网格点上直接采样场（厚度/脉纹/中脉）+ 高模同款色素器
    u_src = f.U[0, :]
    vv_g = np.linspace(0, 1, nv)
    thick = np.interp(vv_g, v_src, np.asarray(f.thickness).reshape(len(v_src), -1)[:, 0]
                      if np.asarray(f.thickness).ndim > 1 else f.thickness)
    vein = np.interp(vv_g, v_src, np.asarray(f.vein).reshape(len(v_src), -1)[:, 0]
                     if np.asarray(f.vein).ndim > 1 else f.vein)
    midrib = np.interp(vv_g, v_src, np.asarray(getattr(f, "midrib", np.zeros(len(v_src)))
                                               ).reshape(len(v_src), -1)[:, 0]
                       if np.asarray(getattr(f, "midrib", np.zeros(1))).ndim > 1
                       else getattr(f, "midrib", np.zeros(len(v_src))))
    thick_c = np.broadcast_to(thick[:, None], (nv, nu)).copy()
    vein_c = np.broadcast_to(vein[:, None], (nv, nu)).copy()
    mid_c = np.broadcast_to(midrib[:, None], (nv, nu)).copy()

    U, V = np.meshgrid(g["u"], g["v"], indexing="xy")
    Z = g["positions"][:, 2].reshape(nv, nu)

    class _F:
        pass
    fw = _F()
    fw.V, fw.U = V, U
    fw.thickness = thick_c
    fw.vein = vein_c
    fw.midrib = mid_c
    fw.half = half_fn0(vv_g)[:, None]
    fw.length_mm = L
    fw.z = Z

    ad = build_vertex_shading(s, fw, "adaxial")
    ab = build_vertex_shading(s, fw, "abaxial")

    def flat(a):
        arr = np.asarray(a, dtype=np.float32)
        return arr.reshape(-1, *arr.shape[2:])

    m = PetalMesh(
        positions=g["positions"].astype(np.float64),
        faces=g["faces"].astype(np.int32),
        uvs=g["uvs"].astype(np.float64),
        normals=g["normals"].astype(np.float32),
        albedo=flat(ad["albedo"]), rough=flat(ad["rough"]), trans=flat(ad["trans"]),
        tint=flat(ad["tint"]), sheen=flat(ad["sheen"]), spec=flat(ad["spec"]),
        thickness=g["positions"].shape[0] and thick_c.reshape(-1).astype(np.float32),
        side=np.zeros(g["positions"].shape[0], dtype=np.int8),
        fields=f, sources=s,
    )
    m.n_verts = g["positions"].shape[0]
    m.n_faces = g["faces"].shape[0]
    m.curl = None
    # 只有 card 口径才挂卡属性；color 口径不设 petal_quad ⇒ _mat_label 回落
    # 实体花瓣（flower）走顶点色 shader，不被当成 α 卡段。
    if str(par.get("surface", "color")).strip().lower() == "card":
        _pq = {"size_mm": float(s.length_mm), "surface": "card"}
        if _card:
            _pq["tex"] = _card
            _pq["aspect_h_over_w"] = float((_card_meta or {}).get("aspect_h_over_w") or 1.0)
        m.petal_quad = _pq
    return m
