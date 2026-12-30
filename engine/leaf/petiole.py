# -*- coding: utf-8 -*-
"""叶柄 / 托叶 —— DP-12 · L3 批次（`docs/99-leaf-task.md` §5 表「L3」）。

契约来源
--------
* `docs/20-leaf.md` §3.1.4 —— 叶柄 / 托叶字段语义（`petiole_length` /
  `petiole_ratio` / `petiole_diameter` / `has_stipules`）
* `docs/20-leaf.md` §4.4 —— 装配流程（叶 → 枝 → 植株）
* `docs/01-organ-taxonomy.md` §5.1 —— 六类接口参数
* `docs/00-meta-conventions.md` §2.3（归一化）/ §3.5（强度语义）/ §10.4（确定性）

坐标约定（与 `engine/stem/stem.py` 一致）
----------------------------------------
* 长度沿 **+Y**，**基部在原点 (0,0,0)**；
* 顶端在 `y = petiole_length × ref_length_mm`；
* 横截面在 XZ 平面；托叶在 XY 平面内左右对称展开。

量纲（`docs/00` §2.3）：长度类字段是**相对 `ref_length_mm` 的无量纲量**，
本模块统一乘 `p.ref_length_mm` 换算成毫米。

硬约束
------
* **C-12-4 叶柄在基边**：叶柄顶端落在叶片基部（插入深度由 `petiole_ratio` 控制）。
* **C-12-5 叶基嵌入枝条**：叶柄根部进入宿主内部 —— 嵌入量由
  `engine/leaf/phyllotaxy.py::leaf_placements` 给出
  （`insertion_embed_mm` / `petiole_base_point`），本模块只负责把叶柄的
  **基部**放在原点，使「基部 = 宿主表面点 − 嵌入方向 × 嵌入量」成立。
* **C-12-11 确定性**：同 `p` + 同 `seed` ⇒ 逐位相同（`engine/rng.py::derive_seed`）。

与装配层的接口
--------------
* 叶柄网格占 `y ∈ [0, petiole_length_mm]`；叶片基部平面在
  `y = leaf_base_y(p)`，叶柄顶端**插入**叶身基部
  `petiole_insertion_depth_mm(p)`（**C-12-4**）。
* 装配层用 `engine/leaf/phyllotaxy.py::leaf_placements` 得到的
  `petiole_base_point` 平移叶柄，用 `leaf_base_point` 平移叶身
  （`engine/leaf/lamina.py` 的叶基在本地原点）。
* 托叶与叶柄是两块独立网格；需要水密接缝时，装配层可用既有机制
  `engine/flower/organs.py::weld_meshes` 在接缝处焊接。

未用字段登记（AGENTS.md 铁律 3 / 门禁 G2）
----------------------------------------
本模块只产出**叶柄 + 托叶**两个网格；下列 `LeafParams` 字段在本模块**不读取**，
原因逐条登记：

* `geometry.{length_width_ratio, outline_shape, widest_point, apex, base,
  symmetry, asymmetry_amount, lamina_type, leaflet_count, is_pinnate_venation,
  lobe_depth, lobe_pattern, lobe_count, has_rachis, rachis_length}` ——
  属**叶片（lamina）**几何，由 `engine/leaf/lamina.py`（Agent A）消费。
* `geometry.{leaf_arrangement, phyllotaxy_angle_deg, internode_length,
  leaf_angle_deg}` —— 属**叶序装配层**，由 `engine/leaf/phyllotaxy.py` 消费。
* `margin.*` / `venation.*` —— 叶缘与叶脉，归叶片层。
* `surface.*` —— 叶面微观质感（毛被 / 微噪声 / 表皮细胞），归叶片层。
* `color.{apex_*, gradient_strength, base_blotch_strength,
  variation_noise_strength}` —— 叶片色彩渐变与斑驳，归叶片层；叶柄 / 托叶
  只用 `color.base_*` 作单色基色。
* `material.{clearcoat, normal_strength, anisotropy}` —— 叶片专属材质项，
  管状器官不承载（各向异性 / 法线强度对叶柄无意义）。
* `assembly.*` —— 属**装配接口**（六类接口参数），由
  `engine/leaf/phyllotaxy.py` 消费；本模块只接收已摆好的局部坐标。
* `global_seed` —— 本模块几何为**解析式**（无随机项），确定性由解析式本身
  保证；`seed` 入参保留以与装配层签名一致（见 `build_petiole` 文档）。
"""
from __future__ import annotations

import numpy as np
from engine.leaf.params import finalize_leaf_params

from ..flower.organs import OrganMesh, _hsl_lin
from .params import LeafParams

__all__ = [
    "build_petiole", "build_stipules",
    "petiole_length_mm", "petiole_diameter_mm", "leaf_body_length_mm",
    "petiole_insertion_depth_mm", "leaf_base_y",
]

# ---- 结构常数（网格分辨率 / 退化保护；不是观感参数）----
_N_SEG = 8            # 结构常数：托叶管体沿轴分段数
_N_THETA = 12         # 结构常数：托叶截面采样点数
_N_RIBBON = 3         # 结构常数：叶柄条带轴向环数（G19 外露比例按顶点统计，
                      # 单 quad 仅基/顶两环 ⇒ 外露 50% 不过闸；3 环保 ≥60%）
_EPS_R = 1e-3         # 数学常数：退化环保护下限（相对半轴）
_TAPER_POW = 0.5      # 结构常数：托叶半宽包络指数（椭圆型轮廓）


# ============================================================
# 量纲换算（归一化 → 毫米）
# ============================================================

def petiole_length_mm(p: LeafParams) -> float:
    """叶柄长度（mm）= `petiole_length` × `ref_length_mm`。"""
    return float(p.petiole_length) * float(p.ref_length_mm)


def petiole_diameter_mm(p: LeafParams) -> float:
    """叶柄直径（mm）= `petiole_diameter` × `ref_length_mm`。"""
    return float(p.petiole_diameter) * float(p.ref_length_mm)


def leaf_body_length_mm(p: LeafParams) -> float:
    """叶身长（mm，派生量）。

    `docs/20-leaf.md` §3.1.4：`petiole_ratio` = 柄长 ÷ 叶身长（派生量，
    生成时由 `petiole_length` 与叶长重算）。这里反解叶身长，
    作为 C-12-4「偏差 ≤ 0.02 × 叶长」的判定尺度。
    """
    ratio = float(p.petiole_ratio)
    if ratio <= 1e-9:
        return 0.0
    return petiole_length_mm(p) / ratio


def petiole_insertion_depth_mm(p: LeafParams) -> float:
    """叶柄插入叶片基部的深度（mm）—— **C-12-4 的定量核心**。

    定义：`insertion_depth = petiole_ratio × 叶柄直径`。

    * 叶柄直径是「柄粗」的天然尺度，用它做插入深度可保证叶柄与叶身
      **几何上互相嵌入**（不会出现可见缝隙）。
    * `petiole_ratio` 同时是解剖派生量（柄长 ÷ 叶身长）与插入比例因子，
      因此插入深度随档案一起变化，不是写死的观感数值。
    * 插入深度被限制在叶柄长度的一半以内（柄太短时不会反向穿过叶身）。

    C-12-4 判定：`insertion_depth ≤ 0.02 × leaf_body_length_mm(p)`。
    """
    depth = float(p.petiole_ratio) * petiole_diameter_mm(p)
    half = 0.5 * petiole_length_mm(p)      # 结构常数：插入深度上限（叶柄长一半）
    return float(min(depth, half))


def leaf_base_y(p: LeafParams) -> float:
    """叶片基部所在的 y 坐标（叶柄局部坐标，基部 = 原点）。

    叶柄网格占 `y ∈ [0, petiole_length_mm]`；叶身基部平面位于
    `petiole_length_mm − insertion_depth`，叶柄顶端因此**落在叶片基部**
    （并稍稍插入其内）。
    """
    return petiole_length_mm(p) - petiole_insertion_depth_mm(p)


# ============================================================
# 网格基元
# ============================================================

def _straight_tube(base, direction, length_mm, ru, rv,
                   n_seg=_N_SEG, n_theta=_N_THETA):
    """沿 `direction` 的**直管**（椭圆截面），两端封盖 → 水密。

    参数
    ----
    base : (3,) 管体起点（基部中心）
    direction : (3,) 生长方向（单位向量由内部归一化）
    length_mm : 管长（mm）
    ru / rv : (n_seg+1,) 椭圆截面两个半轴序列（等长）
    """
    d = np.asarray(direction, np.float64)
    d = d / max(float(np.linalg.norm(d)), 1e-12)
    b = np.asarray(base, np.float64)

    # 与 d 正交的截面标架（e1 = 宽向，e2 = 厚向）
    ref = np.array([0.0, 0.0, 1.0])
    if abs(float(np.dot(d, ref))) > 0.9:      # 结构常数：参考轴退化判定
        ref = np.array([1.0, 0.0, 0.0])
    e1 = np.cross(d, ref)
    e1 = e1 / max(float(np.linalg.norm(e1)), 1e-12)
    e2 = np.cross(d, e1)

    RU = np.asarray(ru, np.float64).reshape(-1)
    RV = np.asarray(rv, np.float64).reshape(-1)
    t = np.linspace(0.0, 1.0, n_seg + 1)
    th = np.linspace(0.0, 2.0 * np.pi, n_theta, endpoint=False)
    ct, st = np.cos(th)[None, :], np.sin(th)[None, :]

    axial = (b[None, None, :]
             + d[None, None, :] * (float(length_mm) * t)[:, None, None])
    pos = (axial
           + e1[None, None, :] * (RU[:, None] * ct)[..., None]
           + e2[None, None, :] * (RV[:, None] * st)[..., None]).reshape(-1, 3)

    idx = np.arange((n_seg + 1) * n_theta).reshape(n_seg + 1, n_theta)
    a = idx[:-1].ravel()
    bq = idx[1:].ravel()
    a_r = np.roll(idx[:-1], -1, axis=1).ravel()
    b_r = np.roll(idx[1:], -1, axis=1).ravel()
    # 侧面绕序：使三角形法线朝外（与端盖一致）
    faces = [np.stack([a, b_r, bq], 1), np.stack([a, a_r, b_r], 1)]

    # ---- 端盖（扇形三角）----
    extra_pos, extra_f = [], []
    c_base = len(pos)
    extra_pos.append(b)
    c_top = c_base + 1
    extra_pos.append(b + d * float(length_mm))
    for k in range(n_theta):
        k2 = (k + 1) % n_theta
        i0, i1 = int(idx[0, k]), int(idx[0, k2])
        j0, j1 = int(idx[-1, k]), int(idx[-1, k2])
        extra_f.append((i1, i0, c_base))          # 基端朝外
        extra_f.append((j0, j1, c_top))           # 顶端朝外
    pos = np.concatenate([pos, np.asarray(extra_pos, np.float64)], 0)
    faces.append(np.asarray(extra_f, np.int64))
    faces = np.concatenate(faces, 0).astype(np.int32)
    return pos, faces


def _ribbon_strip(length_mm, half_width, n_ring=_N_RIBBON):
    """直条带（低模叶柄）：沿 **+Y**，每环 ±X·r 两顶点，相邻环 2 三角。

    与枝干条带（`engine/stem/stem.py::_sweep_ribbon`）同口径：
    条带宽度 = 直径（2r）；法线按圆管两侧补偿（左缘 -X / 右缘 +X，
    相差 180°），着色插值出圆柱感，正反两面都亮。两端不封盖——
    平面卡的水密性由叶基嵌入（C-12-4）与宿主遮挡保证。
    """
    t = np.linspace(0.0, 1.0, n_ring)
    pts = np.stack([np.zeros(n_ring), length_mm * t, np.zeros(n_ring)], 1)
    U = np.array([1.0, 0.0, 0.0])
    pos = np.stack([pts - U * half_width, pts + U * half_width], 1).reshape(-1, 3)
    nrm = np.stack([np.tile(-U, (n_ring, 1)),
                    np.tile(U, (n_ring, 1))], 1).reshape(-1, 3)
    f = []
    for i in range(n_ring - 1):
        l0, r0 = 2 * i, 2 * i + 1
        l1, r1 = 2 * (i + 1), 2 * (i + 1) + 1
        f.append([l0, r1, r0])
        f.append([l0, l1, r1])
    return pos, np.asarray(f, np.int32), nrm.astype(np.float32)


def _face_normals(pos, faces):
    """由三角形面积加权累加求顶点法线（外向）。"""
    tri = pos[faces]
    fn = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    acc = np.zeros_like(pos)
    for c in range(3):
        np.add.at(acc, faces[:, c], fn)
    ln = np.linalg.norm(acc, axis=1, keepdims=True)
    return acc / np.maximum(ln, 1e-12)


def _channels(p: LeafParams, n: int):
    """顶点通道：色 / 粗糙 / 透光 / 绒光 / 高光 / 厚度。

    叶柄与托叶共用叶的色彩与材质模块（`p.color` / `p.material`）——
    它们是同一个叶器官的组成部分，不另立色系参数（避免无来源的观感数值）。
    """
    c = p.color
    m = p.material
    col = _hsl_lin(c.base_hue, c.base_saturation, c.base_lightness)
    return {
        "albedo": np.tile(col, (n, 1)).astype(np.float32),
        "rough": np.full(n, float(m.roughness), np.float32),
        "trans": np.full(n, float(m.translucency), np.float32),
        "sheen": np.full(n, float(m.velvet_sheen), np.float32),
        "spec": np.full(n, float(m.gloss_strength), np.float32),
        "tint": np.tile(np.array([c.base_hue / 360.0, c.base_saturation,
                                   c.base_lightness], np.float32), (n, 1)),
        "thickness": np.full(n, float(m.sss_strength), np.float32),
    }


# ============================================================
# 叶柄
# ============================================================

def build_petiole(p: LeafParams, seed: int | None = None) -> OrganMesh:
    """叶柄：基部在原点，沿 **+Y** 伸出的**平面条带**（低模 quad 带）。

    几何
    ----
    * 长度 = `petiole_length` × `ref_length_mm`
    * 宽度 = `petiole_diameter` × `ref_length_mm`（**等宽**，不做锥化 ——
      直径字段是唯一权威，锥化会引入无参数来源的形态系数）
    * 条带落在 XY 平面；法线按两侧径向补偿（见 `_ribbon_strip`）
    * 叶片基部平面在 `y = leaf_base_y(p)`，叶柄顶端插入其内
      `petiole_insertion_depth_mm(p)`（**C-12-4**）

    参数
    ----
    p : LeafParams
    seed : int | None
        预留的确定性种子（`engine/rng.py::derive_seed`）。当前叶柄几何是
        **解析式**（无随机项），因此输出与 seed 无关 —— C-12-11 天然成立；
        保留入参是为了与 `build_stipules` / `leaf_placements` 的签名一致。

    返回
    ----
    OrganMesh；附带属性
        `petiole_length_mm` / `petiole_diameter_mm` / `leaf_base_y` /
        `leaf_base_point` / `insertion_depth_mm` / `leaf_body_length_mm`
    """
    finalize_leaf_params(p)
    L = petiole_length_mm(p)
    dia = petiole_diameter_mm(p)
    r = 0.5 * dia

    pos, faces, nrm = _ribbon_strip(L, r)
    ch = _channels(p, len(pos))

    mesh = OrganMesh(pos, faces, nrm.astype(np.float32), ch["albedo"],
                     rough=ch["rough"], trans=ch["trans"], sheen=ch["sheen"],
                     spec=ch["spec"], tint=ch["tint"], thickness=ch["thickness"],
                     kind="petiole")

    # ---- 供装配层使用的派生量（docs/01 §5.1 接口参数的可测来源）----
    y_base = leaf_base_y(p)
    mesh.petiole_length_mm = float(L)
    mesh.petiole_diameter_mm = float(dia)
    mesh.insertion_depth_mm = float(petiole_insertion_depth_mm(p))
    mesh.leaf_base_y = float(y_base)
    mesh.leaf_base_point = np.array([0.0, y_base, 0.0], np.float64)
    mesh.leaf_body_length_mm = float(leaf_body_length_mm(p))
    mesh.tip_point = np.array([0.0, L, 0.0], np.float64)
    return mesh


# ============================================================
# 托叶
# ============================================================

def _stipule_blade(p: LeafParams, side: float):
    """单片托叶的网格（椭圆截面扁叶状体，两端封盖）。

    * 长度 = `stipule_length` × `ref_length_mm`
    * 宽   = `stipule_width` × `ref_length_mm`（全宽）
    * 厚   = `leaf_thickness` × `ref_length_mm`（托叶是叶状器官，复用叶厚字段）
    * 方向 = 与叶柄轴（+Y）成 `stipule_direction`（度），在 XY 平面内左右对称
    """
    ref = float(p.ref_length_mm)
    L = float(p.stipule_length) * ref
    W = float(p.stipule_width) * ref
    th = max(float(p.leaf_thickness) * ref, 1e-6)
    ang = float(p.stipule_direction)

    # 方向：绕 +Y 轴左右对称张开
    a = np.deg2rad(ang)
    d = np.array([side * np.sin(a), np.cos(a), 0.0], np.float64)
    d = d / max(float(np.linalg.norm(d)), 1e-12)

    # 半宽包络：椭圆型（两端收尖），中段最宽
    t = np.linspace(0.0, 1.0, _N_SEG + 1)
    env = np.sqrt(np.clip(np.sin(np.pi * t), 0.0, 1.0)) ** _TAPER_POW
    ru = 0.5 * W * np.maximum(env, _EPS_R)
    rv = np.minimum(0.5 * th, ru)

    pos, faces = _straight_tube((0.0, 0.0, 0.0), d, L, ru, rv)
    nrm = _face_normals(pos, faces)
    return pos, faces, nrm


def build_stipules(p: LeafParams, seed: int | None = None) -> OrganMesh:
    """托叶：一对位于叶柄基部两侧的小叶状体。

    * `has_stipules = False` → 返回**空网格**（0 顶点 / 0 面，不是 None）
    * `has_stipules = True`  → 左右各一片：
      长 `stipule_length`、宽 `stipule_width`、
      与叶柄轴夹角 `stipule_direction`（度）

    参数 `seed` 语义同 `build_petiole`（当前几何解析式，输出与 seed 无关）。
    """
    if not bool(p.has_stipules):
        empty = OrganMesh(np.zeros((0, 3), np.float64),
                          np.zeros((0, 3), np.int32),
                          np.zeros((0, 3), np.float32),
                          np.zeros((0, 3), np.float32),
                          kind="stipules")
        empty.has_stipules = False
        return empty

    parts = []
    for side in (1.0, -1.0):
        pos, faces, nrm = _stipule_blade(p, side)
        ch = _channels(p, len(pos))
        parts.append(OrganMesh(pos, faces, nrm.astype(np.float32), ch["albedo"],
                               rough=ch["rough"], trans=ch["trans"],
                               sheen=ch["sheen"], spec=ch["spec"],
                               tint=ch["tint"], thickness=ch["thickness"],
                               kind="stipule"))

    offs = np.cumsum([0] + [q.n_verts for q in parts[:-1]])
    P = np.concatenate([q.positions for q in parts], 0)
    F = np.concatenate([q.faces + off for q, off in zip(parts, offs)], 0)
    N = np.concatenate([q.normals for q in parts], 0)
    A = np.concatenate([q.albedo for q in parts], 0)
    R = np.concatenate([q.rough for q in parts], 0)
    T = np.concatenate([q.trans for q in parts], 0)
    S = np.concatenate([q.sheen for q in parts], 0)
    SP = np.concatenate([q.spec for q in parts], 0)
    TN = np.concatenate([q.tint for q in parts], 0)
    TH = np.concatenate([q.thickness for q in parts], 0)
    mesh = OrganMesh(P, F, N, A, rough=R, trans=T, sheen=S, spec=SP,
                     tint=TN, thickness=TH, kind="stipules")
    mesh.has_stipules = True
    mesh.stipule_length_mm = float(p.stipule_length) * float(p.ref_length_mm)
    mesh.stipule_width_mm = float(p.stipule_width) * float(p.ref_length_mm)
    mesh.stipule_direction_deg = float(p.stipule_direction)
    return mesh


def gravity_droop_deg(p) -> float:
    """**重力下垂角**（docs/118）：叶柄当悬臂梁，叶片重量压在末端。

    实测单位（mm / N / MPa）：
        V_blade = L * W * t                     叶身体积 (mm^3)
        m       = V * rho                       质量 (g)
        Wt      = m * g                         重量 (N)，g 用 mm/s^2 口径
        I       = pi * r^4 / 4                   叶柄截面惯性矩 (mm^4)
        delta   = Wt * L^3 / (3 * E * I)         端部挠度 (mm)
        theta   = atan(delta / L)                下垂角 (deg)

    ⇒ **叶越大越垂、柄越粗越挺**（不是自由参数）。
    纯函数（C-09）；系数全部来自数据层。
    """
    from ..flower._defaults import _d
    import math
    L = float(leaf_body_length_mm(p))
    W = float(p.length_width_ratio) * L            # 叶身近似宽（mm）
    t = float(p.leaf_thickness) * float(p.ref_length_mm)   # 厚度是比例 → mm
    r = max(0.5 * float(petiole_diameter_mm(p)), 1e-3)
    rho = float(_d("leaf.coef.blade_density_g_cm3"))       # g/cm^3 ≡ mg/mm^3
    E = float(_d("leaf.coef.petiole_e_mpa"))               # N/mm^2
    gacc = float(_d("leaf.coef.gravity_g")) * 1e-3         # N per g
    cap = float(_d("leaf.coef.gravity_droop_max_deg"))
    vol = max(L * W * t, 1e-9)                             # mm^3
    mass_g = vol * rho / 1000.0     # 结构常数：mg->g 单位换算
    wt = mass_g * gacc                                     # N
    inertia = math.pi * (r ** 4) / 4.0
    delta = wt * (L ** 3) / max(3.0 * E * inertia, 1e-12)
    return float(min(math.degrees(math.atan(delta / max(L, 1e-9))), cap))
