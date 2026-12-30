# -*- coding: utf-8 -*-
"""花朵其余器官：花托 / 花梗 / 雄蕊 / 雌蕊。

植物学依据见 docs/95-flower-organs.md。
沿用花瓣项目的顶点通道约定（docs/94）：
    positions / normals / faces / albedo / rough / trans / sheen / spec / tint / thickness
"""
from __future__ import annotations

import numpy as np

from ..morph.pigment import hsl_to_rgb, srgb_to_linear

from ._defaults import _d

__all__ = ["OrganMesh", "merge", "build_organ_card", "build_receptacle", "build_pedicel",
           "build_stamens", "build_pistil",
           "build_nectary", "build_ovules", "build_bract", "build_calyx",
           "RECEPTACLE_SHAPES", "ANTHER_ATTACH", "STIGMA_TYPES", "OVARY_POS",
           "PLACENTATION"]

RECEPTACLE_SHAPES = ("domed", "flat", "cup", "conical")
ANTHER_ATTACH = ("basifixed", "dorsifixed", "versatile")
STIGMA_TYPES = ("capitate", "lobed", "plumose", "discoid")
OVARY_POS = ("superior", "half", "inferior")


class OrganMesh:
    """与花瓣网格同构的轻量容器。"""
    def __init__(self, positions, faces, normals, albedo, rough=None, trans=None,
                 sheen=None, spec=None, tint=None, thickness=None, kind="organ",
                 flex=None):
        self.positions = np.asarray(positions, np.float64)
        self.faces = np.asarray(faces, np.int32)
        n = len(self.positions)
        self.normals = np.asarray(normals, np.float32)
        self.albedo = np.asarray(albedo, np.float32)
        self.rough = np.full(n, _d("flower.coef.organ_rough"), np.float32) if rough is None else np.asarray(rough, np.float32)
        self.trans = np.full(n, _d("flower.coef.organ_trans"), np.float32) if trans is None else np.asarray(trans, np.float32)
        self.sheen = np.zeros(n, np.float32) if sheen is None else np.asarray(sheen, np.float32)
        self.spec = np.full(n, _d("flower.coef.organ_spec"), np.float32) if spec is None else np.asarray(spec, np.float32)
        self.tint = (np.tile(np.array(_d("flower.coef.organ_tint"), np.float32), (n, 1))
                     if tint is None else np.asarray(tint, np.float32))
        self.thickness = np.full(n, _d("flower.coef.organ_thickness"), np.float32) if thickness is None else np.asarray(thickness, np.float32)
        # **flex 摆幅权重（风动顶点动画用，0=锚定不动，1=最大摆动）**：
        # 容器层缺省全 0（锚定），由装配期 apply_flex_field 按器官类型/层级/轴向回填。
        self.flex = np.zeros(n, np.float32) if flex is None else np.asarray(flex, np.float32)
        self.kind = kind
        # 轴体归属（docs/232）：随网格携带，供 `_mat_label` 决定 rachis 材质组；
        # 非 rachis 部件为 None，不影响既有判定。
        self.axis_body = None
        # **可选的 UV 通道**（方片叶工作流用；3D 网格叶为 None ⇒ 零影响）
        # 命名用 `uvs`：与 engine/mesh/clean.py::weld_and_clean 的属性名一致
        #   ⇒ 焊点后自动按代表点重映射，不会被丢弃
        self.uvs = None
        self.n_verts = n
        self.n_faces = len(self.faces)


def clone_mesh(m: OrganMesh) -> OrganMesh:
    """复制一个 OrganMesh（各顶点属性为**独立数组**）。

    用途：整株装配时，同一器官参数相同 → 只生成**一次模板**，
    其余实例用 clone + 变换（否则每片叶都重跑七阶段流程）。
    ⚠ 必须显式 `.copy()`：`OrganMesh.__init__` 用的是 `np.asarray`，
    传入 ndarray 时**不会**复制，直接共享内存。
    """
    _out = OrganMesh(m.positions.copy(), m.faces.copy(), m.normals.copy(),
                      m.albedo.copy(), m.rough.copy(), m.trans.copy(),
                      m.sheen.copy(), m.spec.copy(), m.tint.copy(),
                      m.thickness.copy(), kind=m.kind,
                      flex=getattr(m, "flex", None).copy() if getattr(m, "flex", None) is not None else None)
    # **附带属性**（petal_mesh / petal_fields …）也要跟着克隆，
    # 否则缓存命中后取不到花朵的花瓣元数据（generate_full 读 m.petal_mesh）。
    for _k, _v in vars(m).items():
        if _k.startswith("petal_") and not hasattr(_out, _k):
            setattr(_out, _k, _v)
    if getattr(m, "uvs", None) is not None:
        _out.uvs = np.asarray(m.uvs).copy()
    for _k in ("mat_ranges", "leaf_quad", "flower_quad", "organ_quad",
               "flower_placements", "_zone_origin"):
        if hasattr(m, _k):
            setattr(_out, _k, getattr(m, _k))
    return _out


def build_organ_card(height_mm, width_mm, planes=3, mode="card", y_base=0.0,
                     color_hsl=None):
    """**花器官代理卡（docs/216 §14）**：雄蕊群 + 雌蕊 + 花药合成一枚卡。

    几何：`planes` 片竖直矩形，绕花轴 +Y 均匀分布（默认 3 片 = 6 三角）。
    （原 `mode="sdf"` 包围盒档 2026-11-24 废弃下线，见 docs/197。）
    贴图：`organ_quad` 属性带 tex/aspect/size，导出器据此挂 `organ_quad`
          材质组；标准 viewer 里它是一张带 α 的卡，
          我们的 viewer 里 POM 着色器接管。
    """
    H = float(height_mm)
    W = float(width_mm)
    th = float(_d("flower.coef.organ_card_thickness_mm"))
    P, F, N, UV = [], [], [], []
    base = float(y_base)

    def _quad(p0, p1, p2, p3, nn):
        i = len(P)
        P.extend([p0, p1, p2, p3])
        N.extend([nn, nn, nn, nn])
        UV.extend([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])
        F.extend([(i, i + 1, i + 2), (i, i + 2, i + 3)])

    n_pl = max(1, int(round(planes or 3)))
    for k in range(n_pl):
        a = np.pi * k / n_pl
        c, s_ = float(np.cos(a)), float(np.sin(a))
        ux, uz = c, s_
        _quad((-0.5 * W * ux, base, -0.5 * W * uz),
              (0.5 * W * ux, base, 0.5 * W * uz),
              (0.5 * W * ux, base + H, 0.5 * W * uz),
              (-0.5 * W * ux, base + H, -0.5 * W * uz),
              (-s_, 0.0, c))
    # 顶点色：没有贴图的查看器（8770 单花预览 / 线框调试）也要读成「花心」而不是
    # 一片深色星形 —— 下半奶白花丝、顶端 25% 转花药橙（与花心卡同色系）。
    _P = np.asarray(P, np.float64)
    _yn = np.clip((_P[:, 1] - base) / max(H, 1e-6), 0.0, 1.0)[:, None]
    _cream = np.array([[0.94, 0.91, 0.82]], np.float32)
    _anther = np.array([[0.92, 0.70, 0.24]], np.float32)
    _mix = np.clip((_yn - 0.62) / 0.28, 0.0, 1.0)
    _col = (_cream * (1.0 - _mix) + _anther * _mix).astype(np.float32)
    m = OrganMesh(_P, np.asarray(F, np.int32),
                  np.asarray(N, np.float32), _col, kind="organ_card")
    m.uvs = np.asarray(UV, np.float64)
    m.thickness = np.full(len(P), th, np.float32)
    m.organ_quad = {"size_mm": H, "width_mm": W, "planes": int(planes or 3),
                    "mode": str(mode).lower()}
    return m


def _mat_label(m):
    """部件 → 材质名（与 tools/plant_export_quad.py 的 usemtl 名一致）。"""
    _oq = getattr(m, "organ_quad", None)
    if _oq is not None:
        return "organ_quad"
    if getattr(m, "petal_quad", None) is not None:
        return "petal_quad"
    if getattr(m, "flower_quad", None) is not None:
        return "flower_quad"
    if getattr(m, "leaf_quad", None) is not None:
        return "leaf_quad"
    _k = str(getattr(m, "kind", "") or "")
    # **花序轴（rachis）材质归属（docs/232 §4 / A-31）**：
    # 旧实现把 rachis 强制归 `leaf` ⇒ 序轴永远绿（"紫色预设、绿色渲染"的根因）。
    # 归属按轴体声明（axis_body）走：
    #   continuum / slender → 与茎同组（stem）；fleshy / receptacle → 花被色组（flower）；
    #   未声明（legacy 旧路径）→ 保持既有 leaf 兜底，产物逐字节不变。
    if _k == "rachis":
        _body = str(getattr(m, "axis_body", "") or "").strip().lower()
        # 轴 = 茎（peduncle/rachis/pedicel 全是茎器官，fleshy 只是粗细描述，
        # 不改变归属）；只有花托（receptacle）属花。docs/234 §2 归属表。
        if _body in ("continuum", "slender", "fleshy", "none", ""):
            return "stem"
        if _body == "receptacle":
            return "flower"
        return "leaf"
    if _k in ("petiole", "stipule", "stipules"):
        return "leaf"
    # **花梗走顶点色组**（2026-11-30）：梗归 `stem` 组会被套上程序化树皮 shader，
    # 1.6 mm 的细杆在树皮斑纹下只剩一块死色，看起来就是「三角片」；梗有自己的
    # 顶点色，按花器官材质渲染色 + 法线插值才是圆柱观感（= 法线补偿生效的前提）。
    if _k in ("pedicel", "pedicel_ribbon", "peduncle"):
        return "flower"
    if _k == "lamina":
        return "leaf"
    if _k == "flower":
        return "flower"
    return "stem"


def merge(parts: list) -> OrganMesh:
    """把多个 OrganMesh 合成一个（顶点属性直接拼接）。"""
    if not parts:
        raise ValueError("empty")
    if len(parts) == 1:
        return parts[0]
    off = 0
    P, F, N, C, R, T, S, SP, TN, TH, FL = [], [], [], [], [], [], [], [], [], [], []
    for p in parts:
        P.append(p.positions); N.append(p.normals)
        F.append(p.faces + off)
        C.append(p.albedo); R.append(p.rough); T.append(p.trans)
        S.append(p.sheen); SP.append(p.spec); TN.append(p.tint); TH.append(p.thickness)
        _fl = getattr(p, "flex", None)
        FL.append(np.zeros(p.n_verts, np.float32) if _fl is None else np.asarray(_fl, np.float32))
        off += p.n_verts
    # 段内部件共享同一器官类型，保留首个非 merged 的原始 kind（叶卡/花卡/茎），
    # 供导出器按标签写材质组；全是 merged 才回落 merged。
    _kind = "merged"
    for p in parts:
        _k0 = str(getattr(p, "kind", "") or "")
        if _k0 and _k0 != "merged":
            _kind = _k0
            break
    _out = OrganMesh(np.concatenate(P), np.concatenate(F), np.concatenate(N),
                     np.concatenate(C), np.concatenate(R), np.concatenate(T),
                     np.concatenate(S), np.concatenate(SP), np.concatenate(TN),
                     np.concatenate(TH), kind=_kind,
                     flex=np.concatenate(FL))
    # UV：只要有**任一**部件带 uv 就拼接（缺 uv 的部件补 0）。
    #   · 3D 网格叶工作流：没有任何部件带 uv ⇒ 结果仍为 None，行为逐字节不变
    #   · 方片叶工作流：叶方片有 uv、茎/叶柄没有 ⇒ 补 0，长度与顶点一一对应
    #   ⚠ uv=0 只表示"该顶点不采样贴图"，导出时按材质分组（茎不贴叶图）
    if any(getattr(q, "uvs", None) is not None for q in parts):
        _uvs = []
        for q in parts:
            uv = getattr(q, "uvs", None)
            uv = np.zeros((q.n_verts, 2), np.float64) if uv is None else np.asarray(uv, np.float64)
            _uvs.append(uv.reshape(-1, 2))
        _out.uvs = np.concatenate(_uvs)
    # **部件 → 材质段**（docs/217 §9.3）：预览端据此把同一张网格拆成
    # 「顶点色 shader」+「α 卡贴图」两种材质；各部件若自带 mat_ranges（花朵网格）
    # 则按偏移继承，否则按部件标签推断。
    _ranges, _r0 = [], 0
    for q in parts:
        _rq = getattr(q, "mat_ranges", None)
        if _rq:
            _ranges.extend((_r0 + int(a), _r0 + int(b), str(mn)) for (a, b, mn) in _rq)
        else:
            _ranges.append((_r0, _r0 + int(q.n_faces), _mat_label(q)))
        _r0 += int(q.n_faces)
    if _ranges:
        _out.mat_ranges = _ranges
    # 传递方片附带属性（取首个携带该属性的部件），供导出器按标签写材质组
    for _attr in ("flower_quad", "leaf_quad", "organ_quad", "petal_quad"):
        for q in parts:
            if hasattr(q, _attr):
                setattr(_out, _attr, getattr(q, _attr))
                break
    # **花瓣卡面掩码**：合并后只有花瓣那一段三角要贴图，花器官必须继续走
    # 顶点色"flower"材质（否则整朵花都被当成卡，雄蕊会被贴上花瓣图）。
    _fo, _mask_parts = 0, []
    for q in parts:
        _nq = len(np.asarray(q.faces))
        if hasattr(q, "petal_quad"):
            _mask_parts.append((_fo, _fo + _nq, dict(q.petal_quad)))
        _fo += _nq
    if _mask_parts:
        _mask = np.zeros(len(np.asarray(_out.faces)), dtype=bool)
        for _a, _b, _info in _mask_parts:
            # 子部件自己已带 face_mask（花 → 花序 → 整株的多层合并）时按它的子掩码继承，
            # 否则整朵花（含花托/雄蕊/花梗）都会被当成"花瓣面"，器官被贴图裁掉。
            _sub = _info.get("face_mask")
            if _sub is not None and len(np.asarray(_sub).ravel()) == (_b - _a):
                _mask[_a:_b] = np.asarray(_sub, bool).ravel()
            else:
                _mask[_a:_b] = True
        _info = dict(_mask_parts[0][2])
        _info.pop("face_mask", None)
        _info["face_mask"] = _mask
        _out.petal_quad = _info
    return _out


# ---------------- 基础几何 helper ----------------

def _hsl_lin(h, s, l):
    return srgb_to_linear(hsl_to_rgb(h, s, l)).astype(np.float32)


def _revolve(profile_r, profile_y, n_theta=32, close_bottom=True, close_top=True):
    """绕 Y 轴旋转一条剖面 (r, y)。

    Returns:
        positions (n,3), faces (m,3), normals (n,3)
    """
    pr = np.asarray(profile_r, np.float64)
    py = np.asarray(profile_y, np.float64)
    nh = len(pr)
    th = np.linspace(0, 2*np.pi, n_theta, endpoint=False)
    ct, st = np.cos(th), np.sin(th)

    X = pr[:, None] * ct[None, :]
    Z = pr[:, None] * st[None, :]
    Y = np.broadcast_to(py[:, None], X.shape)
    pos = np.stack([X, Y, Z], -1).reshape(-1, 3)

    idx = np.arange(nh * n_theta).reshape(nh, n_theta)
    a = idx[:-1, :].ravel()
    b = idx[1:, :].ravel()
    a_r = np.roll(idx[:-1, :], -1, axis=1).ravel()
    b_r = np.roll(idx[1:, :], -1, axis=1).ravel()
    f = np.concatenate([np.stack([a, b, b_r], 1), np.stack([a, b_r, a_r], 1)], 0)

    # 法线：用参数曲面梯度
    dZ = np.gradient(pos.reshape(nh, n_theta, 3), axis=0)
    dT = np.gradient(pos.reshape(nh, n_theta, 3), axis=1)
    nrm = np.cross(dT, dZ)
    ln = np.linalg.norm(nrm, axis=-1, keepdims=True)
    nrm = nrm / np.maximum(ln, 1e-12)
    nrm = nrm.reshape(-1, 3)
    # 保证朝外
    radial = pos.copy(); radial[:, 1] = 0
    flip = np.sum(nrm * radial, -1) < 0
    nrm[flip] *= -1
    return pos, f.astype(np.int32), nrm.astype(np.float32)


def _tube(pts, radii, n_theta=16, return_normals=True):
    """沿折线生成管状体，使用**平行移动标架**（rotation-minimizing frame）。

    为什么不能用固定参考向量：
        旧实现 U = cross(T, [0,0,1])。当切线接近 (0,0,1)（即花梗弯 90°）时
        cross → 0，标架退化，管子会**裂开/扭转**。实测 90° 时 |cross| = 0，
        89° 时只有 0.017 —— 数值上也不稳。

    平行移动标架：从初始 U0 出发，每一步把 U 按"把 T[i-1] 转到 T[i] 的最小旋转"
    一起转过去。这样标架沿曲线连续，任何弯曲角都不会退化。

    Returns:
        (pos, faces, normals)  当 return_normals=True
        (pos, faces)           否则
    """
    P = np.asarray(pts, np.float64)
    R = np.asarray(radii, np.float64)
    n = len(P)
    if n < 2:
        raise ValueError("_tube 需要至少 2 个点")

    # ---- 切线 ----
    T = np.zeros((n, 3))
    T[1:-1] = P[2:] - P[:-2]
    T[0] = P[1] - P[0]
    T[-1] = P[-1] - P[-2]
    tl = np.linalg.norm(T, axis=1, keepdims=True)
    T /= np.maximum(tl, 1e-12)

    # ---- 平行移动标架 ----
    U = np.zeros((n, 3))
    # 初始 U0：取与 T0 最不平行的坐标轴做叉积
    a = np.abs(T[0])
    ref = np.zeros(3)
    ref[int(np.argmin(a))] = 1.0
    U[0] = np.cross(T[0], ref)
    U[0] /= max(np.linalg.norm(U[0]), 1e-12)

    for i in range(1, n):
        ax = np.cross(T[i - 1], T[i])
        sn = np.linalg.norm(ax)
        cs = float(np.clip(np.dot(T[i - 1], T[i]), -1.0, 1.0))
        if sn < 1e-9:
            if cs > 0:
                U[i] = U[i - 1]                  # 方向不变
            else:
                # 180° 反转：绕任意垂直于 T 的轴转
                perp = U[i - 1]
                U[i] = -perp
            continue
        ax /= sn
        ang = np.arctan2(sn, cs)
        # Rodrigues 旋转 U[i-1]
        u = U[i - 1]
        U[i] = (u * np.cos(ang) + np.cross(ax, u) * np.sin(ang)
                + ax * np.dot(ax, u) * (1 - np.cos(ang)))
        # 再正交化，抑制漂移
        U[i] -= T[i] * np.dot(U[i], T[i])
        U[i] /= max(np.linalg.norm(U[i]), 1e-12)

    V = np.cross(T, U)

    th = np.linspace(0, 2 * np.pi, n_theta, endpoint=False)
    ct, st = np.cos(th), np.sin(th)

    # 顶点
    ring = (U[:, None, :] * ct[None, :, None] + V[:, None, :] * st[None, :, None])
    pos = (P[:, None, :] + ring * R[:, None, None]).reshape(-1, 3)

    # 法线：径向 + 锥度修正
    dr = np.gradient(R) if n > 1 else np.zeros(n)
    slope = dr / np.maximum(tl.ravel(), 1e-12)
    nrm = (U[:, None, :] * ct[None, :, None] + V[:, None, :] * st[None, :, None]
           - T[:, None, :] * slope[:, None, None])
    nl = np.linalg.norm(nrm, axis=-1, keepdims=True)
    nrm = (nrm / np.maximum(nl, 1e-12)).reshape(-1, 3)

    # ---- 面 ----
    idx = np.arange(n * n_theta).reshape(n, n_theta)
    a = idx[:-1].ravel(); b = idx[1:].ravel()
    a_r = np.roll(idx[:-1], -1, axis=1).ravel()
    b_r = np.roll(idx[1:], -1, axis=1).ravel()
    f = np.concatenate([np.stack([a, b, b_r], 1), np.stack([a, b_r, a_r], 1)], 0)

    if return_normals:
        return pos, f.astype(np.int32), nrm.astype(np.float32)
    return pos, f.astype(np.int32)


def arc_path(base_pos, base_dir, bend_dir, length_mm, bend_deg, n_seg=14):
    """广义圆弧：任意起点 + 任意初始方向 + 任意弯曲方向。

        position(u) = P0 + R·[sin(uθ)·d0 + (1−cos(uθ))·b]
        tangent(u)  = cos(uθ)·d0 + sin(uθ)·b

    其中 d0 = base_dir（初始生长方向），b = bend_dir（弯曲朝向，须 ⟂ d0），
    θ = bend_deg，R = length/θ。

    这样花梗可以挂在**任意朝向的枝条**上：只要给出枝条的切线作为 base_dir，
    花梗就会顺着枝条长出去，再按 bend_deg 弯曲。

    Returns:
        pts (n,3), tangents (n,3)
    """
    d0 = np.asarray(base_dir, np.float64)
    d0 = d0 / max(np.linalg.norm(d0), 1e-12)
    b = np.asarray(bend_dir, np.float64)
    b = b - d0 * np.dot(b, d0)                 # 投影到 d0 的法平面
    nb = np.linalg.norm(b)
    if nb < 1e-9:
        b = np.zeros(3); b[int(np.argmin(np.abs(d0)))] = 1.0
        b = b - d0 * np.dot(b, d0)
        nb = np.linalg.norm(b)
    b = b / nb

    L = max(float(length_mm), 1e-6)
    th = np.deg2rad(float(np.clip(bend_deg, 0.0, 179.0)))
    u = np.linspace(0, 1, n_seg)
    if th < 1e-6:
        pts = np.asarray(base_pos, np.float64)[None, :] + d0[None, :] * (L * u)[:, None]
        tang = np.tile(d0, (n_seg, 1))
    else:
        R = L / th
        pts = (np.asarray(base_pos, np.float64)[None, :]
               + R * (np.sin(u * th)[:, None] * d0[None, :]
                      + (1.0 - np.cos(u * th))[:, None] * b[None, :]))
        tang = (np.cos(u * th)[:, None] * d0[None, :]
                + np.sin(u * th)[:, None] * b[None, :])
    return pts, tang


# ---------------- 网格焊接 ----------------

def weld_meshes(a, b, tol=0.02, verbose=False):
    """把两块网格在**接缝处焊接**（合并重合顶点），而不是简单拼装。

    为什么要焊接（振东 2026-10-03）：
        - 简单 concatenate 会留下重合但不共享的顶点 → 接缝处有裂缝、
          法线不连续（高光断开）、无法做水密 / 3D 打印 / 细分
        - 焊接后两块网格共享接缝顶点，法线取平均 → 表面连续

    算法：
        1. 用 KD 网格把 b 的顶点按 tol 分桶
        2. 对 a 的每个顶点找 b 中距离 < tol 的顶点
        3. 合并为同一索引（法线取平均后归一）
        4. 剔除因合并退化的三角形

    Returns:
        OrganMesh, 统计 dict(merged_verts, merged_faces, seam_verts)
    """
    from collections import defaultdict

    P = np.concatenate([a.positions, b.positions], 0)
    N = np.concatenate([a.normals, b.normals], 0)
    C = np.concatenate([a.albedo, b.albedo], 0)
    R = np.concatenate([a.rough, b.rough], 0)
    Tr = np.concatenate([a.trans, b.trans], 0)
    S = np.concatenate([a.sheen, b.sheen], 0)
    SP = np.concatenate([a.spec, b.spec], 0)
    TN = np.concatenate([a.tint, b.tint], 0)
    TH = np.concatenate([a.thickness, b.thickness], 0)
    FA = np.concatenate([
        np.zeros(a.n_verts, np.float32) if getattr(a, "flex", None) is None else np.asarray(a.flex, np.float32),
        np.zeros(b.n_verts, np.float32) if getattr(b, "flex", None) is None else np.asarray(b.flex, np.float32)])
    F = np.concatenate([a.faces, b.faces + a.n_verts], 0)

    # 空间分桶
    cell = max(tol, 1e-6)
    lo = P.min(0)
    key = np.floor((P - lo) / cell).astype(np.int64)
    buckets = defaultdict(list)
    for i, k in enumerate(map(tuple, key)):
        buckets[k].append(i)

    parent = np.arange(len(P))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    merged = 0
    seen = set()
    for i in range(len(P)):
        ki = key[i]
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for j in buckets.get((ki[0]+dx, ki[1]+dy, ki[2]+dz), ()):
                        if j <= i:
                            continue
                        if np.linalg.norm(P[i] - P[j]) < tol:
                            ri, rj = find(i), find(j)
                            if ri != rj:
                                parent[rj] = ri
                                merged += 1

    roots = np.array([find(i) for i in range(len(P))])
    uniq = np.unique(roots)
    remap = -np.ones(len(P), np.int64)
    remap[uniq] = np.arange(len(uniq))

    # 新顶点 = 组内平均
    newP = np.zeros((len(uniq), 3))
    newN = np.zeros((len(uniq), 3))
    newC = np.zeros((len(uniq), 3))
    newR = np.zeros(len(uniq)); newT = np.zeros(len(uniq))
    newS = np.zeros(len(uniq)); newSP = np.zeros(len(uniq))
    newTN = np.zeros((len(uniq), 3)); newTH = np.zeros(len(uniq))
    newFA = np.zeros(len(uniq))
    cnt = np.zeros(len(uniq))
    for i in range(len(P)):
        g = remap[roots[i]]
        newP[g] += P[i]; newN[g] += N[i]; newC[g] += C[i]
        newR[g] += R[i]; newT[g] += Tr[i]; newS[g] += S[i]
        newSP[g] += SP[i]; newTN[g] += TN[i]; newTH[g] += TH[i]
        newFA[g] += FA[i]
        cnt[g] += 1
    cnt = np.maximum(cnt, 1)[:, None]
    newP /= cnt; newN /= cnt; newC /= cnt
    newR = newR / cnt.ravel(); newT = newT / cnt.ravel()
    newS = newS / cnt.ravel(); newSP = newSP / cnt.ravel()
    newTN /= cnt; newTH = newTH / cnt.ravel()
    newFA = newFA / cnt.ravel()
    nl = np.linalg.norm(newN, axis=1, keepdims=True)
    newN /= np.maximum(nl, 1e-12)

    # 面重映射 + 剔除退化
    NF = remap[roots[F]]
    good = ((NF[:, 0] != NF[:, 1]) & (NF[:, 1] != NF[:, 2]) & (NF[:, 0] != NF[:, 2]))
    n_dropped = int((~good).sum())

    return OrganMesh(newP, NF[good], newN, newC, newR, newT, newS, newSP, newTN, newTH,
                     kind="welded", flex=newFA.astype(np.float32)), {
        "merged_verts": merged,
        "seam_verts": int(len(uniq) - (a.n_verts + b.n_verts - merged)),
        "dropped_faces": n_dropped,
        "verts_before": a.n_verts + b.n_verts,
        "verts_after": len(uniq),
    }


def weld_meshes_batch(parts, tol=1e-4):
    """把**多个**网格一次性焊接（合并重合顶点）。**向量化实现**。

    与 `weld_meshes(a, b)` 的区别：不是两两焊，而是全部拼好后**一次**合并。

    为什么必须这样（2026-11-03 实测）：`build_branch_system` 原先逐枝增量焊接，
    每接一根枝就把整张累积网格重焊一遍 → **O(N²)**：
        22 枝 5.6s / 34 枝 12.2s / 66 枝 44.2s / **261 枝（竹子）152s**
    cProfile 显示 `weld_meshes` 占 98.4%，而真正建几何的 `_sweep` 只占 0.9%。

    实现要点：接缝顶点是**精确重合**的（子枝第 0 环位置直接复父枝那一圈），
    因此用「量化键精确匹配」即可，不需要 weld_meshes 的 27 邻域搜索。

    Args:
        parts: OrganMesh 列表
    Returns:
        (OrganMesh, 统计 dict)
    """
    if not parts:
        raise ValueError("weld_meshes_batch: 空列表")
    if len(parts) == 1:
        return parts[0], {"verts_before": parts[0].n_verts,
                          "verts_after": parts[0].n_verts, "merged": 0,
                          "dropped_faces": 0}

    P = np.concatenate([q.positions for q in parts], 0)
    N = np.concatenate([q.normals for q in parts], 0)
    C = np.concatenate([q.albedo for q in parts], 0)
    R = np.concatenate([q.rough for q in parts], 0)
    Tr = np.concatenate([q.trans for q in parts], 0)
    S = np.concatenate([q.sheen for q in parts], 0)
    SP = np.concatenate([q.spec for q in parts], 0)
    TN = np.concatenate([q.tint for q in parts], 0)
    TH = np.concatenate([q.thickness for q in parts], 0)
    FL = np.concatenate([
        np.zeros(q.n_verts, np.float32) if getattr(q, "flex", None) is None
        else np.asarray(q.flex, np.float32) for q in parts], 0)
    offs = np.concatenate([[0], np.cumsum([q.n_verts for q in parts])])
    F = np.concatenate([q.faces + int(offs[i]) for i, q in enumerate(parts)], 0)

    # UV：任一部件带 uv 就拼接（缺 uv 补 0）；焊点组内取均值，与其余通道一致。
    _has_uv = any(getattr(q, "uvs", None) is not None for q in parts)
    if _has_uv:
        UV = np.concatenate([
            np.zeros((q.n_verts, 2), np.float64) if getattr(q, "uvs", None) is None
            else np.asarray(q.uvs, np.float64).reshape(-1, 2)
            for q in parts], 0)
    else:
        UV = None

    # 量化键 → 分组（接缝顶点精确重合，故精确匹配即可）
    cell = max(float(tol), 1e-9)
    key = np.round(P / cell).astype(np.int64)
    uk, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    n_new = len(uk)
    cnt = np.bincount(inv, minlength=n_new).astype(np.float64)

    def _avg(A):
        A = np.asarray(A, np.float64)
        if A.ndim == 1:
            out = np.zeros(n_new, np.float64)
            np.add.at(out, inv, A)
            return out / np.maximum(cnt, 1.0)
        out = np.zeros((n_new,) + A.shape[1:], np.float64)
        np.add.at(out, inv, A)
        return out / np.maximum(cnt.reshape((-1,) + (1,) * (A.ndim - 1)), 1.0)

    newP = _avg(P); newN = _avg(N); newC = _avg(C)
    nl = np.linalg.norm(newN, axis=1, keepdims=True)
    newN = newN / np.maximum(nl, 1e-12)
    newR = _avg(R); newT = _avg(Tr); newS = _avg(S)
    newSP = _avg(SP); newTN = _avg(TN); newTH = _avg(TH)
    newF = _avg(FL).astype(np.float32)

    NF = inv[F]
    good = ((NF[:, 0] != NF[:, 1]) & (NF[:, 1] != NF[:, 2]) & (NF[:, 0] != NF[:, 2]))
    m = OrganMesh(newP, NF[good], newN, newC, newR, newT, newS, newSP, newTN,
                  newTH, kind="welded", flex=newF)
    if UV is not None:
        m.uvs = _avg(UV).reshape(n_new, 2)
    return m, {"verts_before": len(P), "verts_after": n_new,
               "merged": int(len(P) - n_new),
               "dropped_faces": int((~good).sum())}


# ---------------- 花托 ----------------

def build_receptacle(shape="domed",
                     radius_mm=_d("flower.coef.receptacle_radius_mm"),
                     height_mm=_d("flower.coef.receptacle_height_mm"),
                     y_base=0.0,
                     color_hsl=tuple(_d("flower.coef.receptacle_color_hsl")),
                     n_theta=36, n_h=14, base_ring=None, axis=None):
    """花托：绕花轴的旋转体。

    **焊接支持**：如果传入 `base_ring`（下游花梗的顶端接缝环），
    花托的**第一圈就原样使用这些顶点**，于是两块网格在接缝处共享顶点，
    法线可以平均 → 真正的水密焊接，而不是拼装。

    Args:
        base_ring: (n_theta, 3) 接缝环顶点；None 则自己生成
        axis: 花轴方向；None = +Y
    """
    t = np.linspace(0, 1, n_h)
    if shape == "domed":
        rr = np.sqrt(np.clip(1.0 - t**2, 0, 1))
    elif shape == "conical":
        rr = (1.0 - t) ** 1.2
    elif shape == "cup":
        rr = 1.0 - _d("flower.coef.receptacle_cup_taper") * t
    else:                                        # flat
        rr = np.ones_like(t)
    rr = rr * radius_mm
    hh = height_mm * t

    ax = np.array([0.0, 1.0, 0.0]) if axis is None else np.asarray(axis, np.float64)
    ax = ax / max(np.linalg.norm(ax), 1e-12)

    if base_ring is not None:
        # ---- 从接缝环长起：第 0 圈 = 接缝环 ----
        BR = np.asarray(base_ring, np.float64)
        nth = len(BR)
        center0 = BR.mean(0)
        r0 = np.linalg.norm(BR - center0, axis=1).mean()
        scale = rr / max(r0, 1e-12)
        scale[0] = 1.0                     # **第 0 圈 = 接缝环，原样不缩放**
        rings = []
        for i in range(n_h):
            rings.append(center0 + ax * hh[i] + (BR - center0) * scale[i])
        pos = np.concatenate(rings, 0)
        idx = np.arange(n_h * nth).reshape(n_h, nth)
        n_theta = nth
    else:
        th = np.linspace(0, 2*np.pi, n_theta, endpoint=False)
        ct, st = np.cos(th), np.sin(th)
        # 以 ax 为轴建正交基
        ref = np.array([0.0, 0.0, 1.0])
        if abs(np.dot(ax, ref)) > 0.9:   # 容差：轴向与参考轴近平行判定
            ref = np.array([1.0, 0.0, 0.0])
        e1 = np.cross(ax, ref); e1 /= max(np.linalg.norm(e1), 1e-12)
        e2 = np.cross(ax, e1)
        base = np.array([0.0, y_base, 0.0])
        pos = (base[None, None, :]
               + ax[None, None, :] * hh[:, None, None]
               + e1[None, None, :] * (rr[:, None] * ct[None, :])[..., None]
               + e2[None, None, :] * (rr[:, None] * st[None, :])[..., None]
               ).reshape(-1, 3)
        idx = np.arange(n_h * n_theta).reshape(n_h, n_theta)

    a = idx[:-1].ravel(); b = idx[1:].ravel()
    a_r = np.roll(idx[:-1], -1, axis=1).ravel()
    b_r = np.roll(idx[1:], -1, axis=1).ravel()
    f = np.concatenate([np.stack([a, b, b_r], 1), np.stack([a, b_r, a_r], 1)], 0)

    P3 = pos.reshape(n_h, n_theta, 3)
    du = np.gradient(P3, axis=0); dv = np.gradient(P3, axis=1)
    nrm = np.cross(dv, du)
    nl = np.linalg.norm(nrm, axis=-1, keepdims=True)
    nrm = nrm / np.maximum(nl, 1e-12)
    nrm = nrm.reshape(-1, 3)
    P3r = pos.reshape(n_h, n_theta, 3)
    radial = (P3r - P3r[:, :1, :]).reshape(-1, 3)
    radial = radial - ax[None, :] * (radial @ ax)[:, None]
    flip = np.sum(nrm * radial, -1) < 0
    nrm[flip] *= -1

    col = _hsl_lin(*color_hsl)
    return OrganMesh(pos, f.astype(np.int32), nrm.astype(np.float32),
                     np.tile(col, (len(pos), 1)), kind="receptacle")


# ---------------- 花梗 ----------------

def build_pedicel(length_mm=_d("flower.coef.pedicel_length_mm"),
                  radius_mm=_d("flower.coef.pedicel_radius_fallback_mm"),
                  y_top=0.0, bend_deg=0.0,
                  base_dir=(0.0, 1.0, 0.0), bend_dir=(0.0, 0.0, 1.0),
                  base_pos=None, top_radius=None,
                  color_hsl=tuple(_d("flower.coef.pedicel_color_hsl")),
                  n_theta=14, n_seg=14):
    """花梗：从着生点沿任意方向生长，可弯曲。

    **参数化设计（装配用）**：
        base_pos  着生点（挂在哪根枝条的哪个位置）
        base_dir  初始生长方向（= 枝条切线 / 表面法线，决定花梗朝哪长）
        bend_dir  弯曲方向（须 ⟂ base_dir）
        bend_deg  总弯曲角（0=直，90=侧向，170=垂吊）

    几何：等曲率圆弧（见 arc_path）。

    Returns:
        mesh        OrganMesh
        frame       dict(
                       pos=顶端中心, tangent=顶端切线,
                       U/V=顶端标架, radius=顶端半径,
                       ring=(n_theta,3) 顶端接缝环 —— **给下游焊接用**
                    )
    """
    P0 = np.zeros(3) if base_pos is None else np.asarray(base_pos, np.float64)
    pts, tang = arc_path(P0, base_dir, bend_dir, length_mm, bend_deg, n_seg)

    # **喇叭状张开**：基部半径 radius_mm → 顶端 top_radius（= 花托底半径），
    # 这样顶端接缝环能和花托底环**精确重合**，可以焊接
    r_top = radius_mm if top_radius is None else float(top_radius)
    rs = np.linspace(radius_mm, r_top, n_seg)
    pos, f, nrm = _tube(pts, rs, n_theta)
    col = _hsl_lin(*color_hsl)
    mesh = OrganMesh(pos, f, nrm, np.tile(col, (len(pos), 1)), kind="pedicel")

    # 顶端接缝环（_tube 的最后一圈，原样给出）
    ring = pos.reshape(n_seg, n_theta, 3)[-1]

    # 顶端标架：从平行移动标架里取（与 _tube 内部一致）
    Tt = tang[-1] / max(np.linalg.norm(tang[-1]), 1e-12)
    a = np.abs(Tt); ref = np.zeros(3); ref[int(np.argmin(a))] = 1.0
    U = np.cross(Tt, ref); U /= max(np.linalg.norm(U), 1e-12)
    V = np.cross(Tt, U)

    frame = {"pos": pts[-1].copy(), "tangent": Tt, "U": U, "V": V,
             "radius": float(rs[-1]), "ring": ring, "n_theta": n_theta}
    return mesh, frame


# ---------------- 雄蕊 ----------------

def _anther(center, direction, length_mm, width_mm, attach, n_theta=12, n_seg=8,
            color_hsl=tuple(_d("flower.coef.anther_color_hsl"))):
    """花药：细长椭球，带纵向沟（两药室）。"""
    d = np.asarray(direction, np.float64)
    d /= max(np.linalg.norm(d), 1e-12)
    # 椭球剖面
    t = np.linspace(-1, 1, n_seg)
    r = width_mm * 0.5 * np.sqrt(np.clip(1 - t**2, 0, 1))
    y = t * length_mm * 0.5
    pos, f, nrm = _revolve(r, y, n_theta)
    # 沿 Y 的椭球，需旋转到 direction
    ref = np.array([0.0, 1.0, 0.0])
    axis = np.cross(ref, d)
    s = np.linalg.norm(axis)
    if s < 1e-9:
        R = np.eye(3) if d[1] > 0 else np.diag([1.0, -1.0, 1.0])
    else:
        axis /= s
        ang = np.arccos(np.clip(np.dot(ref, d), -1, 1))
        K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
        R = np.eye(3) + np.sin(ang)*K + (1-np.cos(ang))*(K @ K)
    pos = pos @ R.T + np.asarray(center, np.float64)
    nrm = nrm @ R.T
    col = _hsl_lin(*color_hsl)
    return OrganMesh(pos, f, nrm, np.tile(col, (len(pos), 1)), kind="anther")


def build_stamens(count=5, whorls=1, arrangement="whorl",
                  filament_length_mm=_d("flower.coef.filament_length_mm"),
                  filament_curve=_d("flower.coef.filament_curve"),
                  filament_radius_mm=_d("flower.coef.filament_radius_mm"),
                  anther_length_mm=_d("flower.coef.anther_length_mm"),
                  anther_width_mm=_d("flower.coef.anther_width_mm"),
                  anther_attach="dorsifixed",
                  insertion_ratio=_d("flower.coef.stamen_insertion_ratio"),
                  y_base=0.0,
                  receptacle_radius_mm=_d("flower.coef.receptacle_radius_mm"),
                  anther_color_hsl=tuple(_d("flower.coef.anther_color_hsl")),
                  filament_color_hsl=tuple(_d("flower.coef.filament_color_hsl")),
                  seed=None):
    """雄蕊群：每枚 = 花丝 + 花药。"""
    if seed is None:
        seed = 20261102          # 默认值（可被调用方 seed 覆盖）
    rng = np.random.default_rng(seed)
    n = max(1, int(count)); wh = max(1, int(whorls))
    total = n * wh
    parts = []
    fcol = _hsl_lin(*filament_color_hsl)

    for w in range(wh):
        for k in range(n):
            if arrangement == "spiral":
                ang = np.deg2rad((k + w * n) * _d("flower.coef.stamen_spiral_angle_deg"))
            else:
                ang = np.deg2rad((k / n) * 360.0 + w * (180.0 / n))   # 结构常数：度制整圈/半圈换算
            r0 = receptacle_radius_mm * insertion_ratio * (1.0 + _d("flower.coef.stamen_radial_wobble") * w)
            y0 = y_base + _d("flower.coef.stamen_whorl_height_frac") * w * filament_length_mm * _d("flower.coef.stamen_whorl_height_scale")

            # 花丝：从着生点向外上方弯
            m = 8
            tt = np.linspace(0, 1, m)
            rad = filament_length_mm * tt
            bend = filament_curve * filament_length_mm * (tt ** 2) * 0.5
            px = (r0 + bend) * np.cos(ang)
            pz = (r0 + bend) * np.sin(ang)
            py = y0 + rad
            pts = np.stack([px, py, pz], -1)
            rs = filament_radius_mm * (1.0 - _d("flower.coef.filament_taper") * tt)
            pos_f, f_f, nrm_f = _tube(pts, rs, 10)
            parts.append(OrganMesh(pos_f, f_f, nrm_f,
                                   np.tile(fcol, (len(pos_f), 1)), kind="filament"))

            # 花药：方向顺着花丝末端切线
            tip = pts[-1]
            tang = pts[-1] - pts[-2]
            tang /= max(np.linalg.norm(tang), 1e-12)
            if anther_attach == "basifixed":
                ctr = tip + tang * anther_length_mm * 0.5
            elif anther_attach == "versatile":
                ctr = tip
            else:  # dorsifixed
                ctr = tip + tang * anther_length_mm * _d("flower.coef.anther_dorsifixed_offset")
            parts.append(_anther(ctr, tang, anther_length_mm, anther_width_mm,
                                 anther_attach, color_hsl=anther_color_hsl))

    return merge(parts)


# ---------------- 雌蕊 ----------------

def build_pistil(carpel_count=1,
                 ovary_length_mm=_d("flower.coef.ovary_length_mm"),
                 ovary_width_mm=_d("flower.coef.ovary_width_mm"),
                 style_length_mm=_d("flower.coef.style_length_mm"),
                 style_curve=0.0,
                 stigma_type="capitate",
                 stigma_size_mm=_d("flower.coef.stigma_size_mm"),
                 ovary_position="superior", y_base=0.0,
                 ovary_color_hsl=tuple(_d("flower.coef.ovary_color_hsl")),
                 style_color_hsl=tuple(_d("flower.coef.style_color_hsl")),
                 stigma_color_hsl=tuple(_d("flower.coef.stigma_color_hsl")),
                 n_theta=20):
    """雌蕊：子房 + 花柱 + 柱头。"""
    parts = []
    # ---------- 子房：椭球 ----------
    t = np.linspace(-1, 1, 14)
    r_o = ovary_width_mm * 0.5 * np.sqrt(np.clip(1 - t**2, 0, 1)) ** 0.75
    y_o = y_base + ovary_length_mm * (t * 0.5 + 0.5)
    pos, f, nrm = _revolve(r_o, y_o, n_theta)
    col = _hsl_lin(*ovary_color_hsl)
    parts.append(OrganMesh(pos, f, nrm, np.tile(col, (len(pos), 1)), kind="ovary"))

    y_top = y_base + ovary_length_mm

    # ---------- 花柱：管 ----------
    if style_length_mm > 0.05:
        m = 8
        tt = np.linspace(0, 1, m)
        bend = style_curve * style_length_mm * (tt ** 2) * 0.5
        pts = np.stack([bend, y_top + style_length_mm * tt, np.zeros_like(tt)], -1)
        rs = np.full(m, max(_d("flower.coef.style_min_radius_mm"),
                            ovary_width_mm * _d("flower.coef.style_radius_ratio")))
        pos_s, f_s, nrm_s = _tube(pts, rs, 12)
        sc = _hsl_lin(*style_color_hsl)
        parts.append(OrganMesh(pos_s, f_s, nrm_s, np.tile(sc, (len(pos_s), 1)), kind="style"))
        y_top = y_top + style_length_mm
        x_top = bend[-1]
    else:
        x_top = 0.0

    # ---------- 柱头 ----------
    stc = _hsl_lin(*stigma_color_hsl)
    if stigma_type == "capitate":
        t = np.linspace(-1, 1, 10)
        r = stigma_size_mm * 0.5 * np.sqrt(np.clip(1 - t**2, 0, 1))
        y = y_top + stigma_size_mm * (t * 0.5 + 0.5)
        pos, f, nrm = _revolve(r, y, n_theta)
        pos[:, 0] += x_top
        parts.append(OrganMesh(pos, f, nrm, np.tile(stc, (len(pos), 1)), kind="stigma"))
    elif stigma_type == "lobed":
        nl = max(2, int(carpel_count))
        for i in range(nl):
            a = 2*np.pi*i/nl
            t = np.linspace(-1, 1, 8)
            r = stigma_size_mm * _d("flower.coef.stigma_lobe_radius") * np.sqrt(np.clip(1 - t**2, 0, 1))
            y = y_top + stigma_size_mm * _d("flower.coef.stigma_lobed_height") * (t*0.5+0.5)
            pos, f, nrm = _revolve(r, y, 12)
            pos[:, 0] += x_top + stigma_size_mm * _d("flower.coef.stigma_lobe_offset") * np.cos(a)
            pos[:, 2] += stigma_size_mm * _d("flower.coef.stigma_lobe_offset") * np.sin(a)
            parts.append(OrganMesh(pos, f, nrm, np.tile(stc, (len(pos), 1)), kind="stigma"))
    elif stigma_type == "plumose":
        # 羽状：多根细丝
        nb = 14
        for i in range(nb):
            a = 2*np.pi*i/nb
            m = 5
            tt = np.linspace(0, 1, m)
            rr = stigma_size_mm * tt
            pts = np.stack([x_top + rr*np.cos(a),
                            y_top + stigma_size_mm * _d("flower.coef.stigma_plumose_height") * tt,
                            rr*np.sin(a)], -1)
            pos_s, f_s, nrm_s = _tube(pts, np.full(
                m, max(_d("flower.coef.stigma_hair_min_radius_mm"),
                       stigma_size_mm * _d("flower.coef.stigma_hair_radius_ratio"))), 6)
            parts.append(OrganMesh(pos_s, f_s, nrm_s, np.tile(stc, (len(pos_s), 1)), kind="stigma"))
    else:  # discoid
        t = np.linspace(0, 1, 6)
        r = stigma_size_mm * _d("flower.coef.stigma_discoid_radius") * (1 - t * _d("flower.coef.stigma_discoid_taper"))
        y = y_top + stigma_size_mm * _d("flower.coef.stigma_discoid_height") * t
        pos, f, nrm = _revolve(r, y, n_theta)
        pos[:, 0] += x_top
        parts.append(OrganMesh(pos, f, nrm, np.tile(stc, (len(pos), 1)), kind="stigma"))

    return merge(parts)


# ---------------- 蜜腺 nectary ----------------

def build_nectary(radius_mm=_d("flower.coef.nectary_radius_mm"),
                  height_mm=_d("flower.coef.nectary_height_mm"), y_base=0.0,
                  color_hsl=tuple(_d("flower.coef.nectary_color_hsl")), n_theta=32):
    """蜜腺：雄蕊基部的环状/盘状腺体。"""
    t = np.linspace(0, 1, 8)
    # 环状：外圈厚、内圈薄
    r = radius_mm * (_d("flower.coef.nectary_radius_base")
                     + _d("flower.coef.nectary_radius_gain") * t)
    y = y_base + height_mm * (np.sin(np.pi * t) * _d("flower.coef.nectary_dome_gain")
                              + _d("flower.coef.nectary_base_offset"))
    pos, f, nrm = _revolve(r, y, n_theta)
    col = _hsl_lin(*color_hsl)
    return OrganMesh(pos, f, nrm, np.tile(col, (len(pos), 1)),
                     rough=np.full(len(pos), _d("flower.coef.nectary_rough"), np.float32),
                     trans=np.full(len(pos), _d("flower.coef.nectary_trans"), np.float32),
                     kind="nectary")


# ---------------- 胚珠 / 胎座式 ----------------

PLACENTATION = ("axile", "parietal", "free_central", "marginal", "basal", "apical")


def build_ovules(placentation="axile", carpel_count=1,
                 ovary_length_mm=_d("flower.coef.ovary_length_mm"),
                 ovary_width_mm=_d("flower.coef.ovary_width_mm"), y_base=0.0,
                 ovule_count=12,
                 ovule_size_mm=_d("flower.coef.ovule_size_mm"),
                 color_hsl=tuple(_d("flower.coef.ovule_color_hsl")), n_theta=10):
    """胚珠：按胎座式摆在子房内部。

    胎座式（placentation）—— 胚珠着生的位置：
      axile        中轴胎座：胚珠沿中轴辐射排列（心皮数决定角度）
      parietal     侧膜胎座：胚珠贴壁，沿子房内壁
      free_central 特立中央胎座：中央柱上
      marginal     边缘胎座：单心皮，沿一条缝
      basal        基生胎座：胚珠在子房基部
      apical       顶生胎座：胚珠在子房顶部
    """
    out = []
    nc = max(1, int(carpel_count))
    y0 = y_base + ovary_length_mm * _d("flower.coef.ovule_span_start")
    y1 = y_base + ovary_length_mm * _d("flower.coef.ovule_span_end")
    rv = ovary_width_mm * 0.5 * _d("flower.coef.ovule_axis_radius_ratio")   # 胚珠离轴距离

    def _ovule(center):
        t = np.linspace(-1, 1, 6)
        r = ovule_size_mm * 0.5 * np.sqrt(np.clip(1 - t**2, 0, 1))
        y = t * ovule_size_mm * 0.5
        pos, f, nrm = _revolve(r, y, n_theta)
        pos[:, 0] += center[0]; pos[:, 1] += center[1]; pos[:, 2] += center[2]
        col = _hsl_lin(*color_hsl)
        return OrganMesh(pos, f, nrm, np.tile(col, (len(pos), 1)),
                         rough=np.full(len(pos), _d("flower.coef.ovule_rough"), np.float32),
                         trans=np.full(len(pos), _d("flower.coef.ovule_trans"), np.float32),
                         kind="ovule")

    n = max(1, int(ovule_count))
    if placentation == "basal":
        out.append(_ovule((0.0, y0, 0.0)))
    elif placentation == "apical":
        out.append(_ovule((0.0, y1, 0.0)))
    elif placentation == "marginal":
        for i in range(n):
            yy = y0 + (y1 - y0) * i / max(n - 1, 1)
            out.append(_ovule((rv * _d("flower.coef.marginal_ovule_radius_frac"), yy, 0.0)))
    elif placentation == "free_central":
        for i in range(n):
            yy = y0 + (y1 - y0) * i / max(n - 1, 1)
            a = 2 * np.pi * i / n * 1.0
            _rf = _d("flower.coef.free_central_ovule_radius_frac")
            out.append(_ovule((rv * _rf * np.cos(a), yy, rv * _rf * np.sin(a))))
    elif placentation == "parietal":
        for i in range(n):
            a = 2 * np.pi * (i % nc) / nc
            yy = y0 + (y1 - y0) * (i / max(n, 1))
            out.append(_ovule((rv * np.cos(a), yy, rv * np.sin(a))))
    else:  # axile
        per = max(1, n // nc)
        for c in range(nc):
            a = 2 * np.pi * c / nc
            for k in range(per):
                yy = y0 + (y1 - y0) * (k / max(per - 1, 1))
                _rf = _d("flower.coef.axile_ovule_radius_frac")
                out.append(_ovule((rv * _rf * np.cos(a), yy, rv * _rf * np.sin(a))))
    return merge(out)


# ---------------- 苞片 bract ----------------

def build_bract(length_mm=_d("flower.coef.bract_length_mm"),
                width_ratio=_d("flower.coef.bract_width_ratio"), y_base=0.0,
                angle_deg=_d("flower.coef.bract_angle_deg"),
                color_hsl=tuple(_d("flower.coef.bract_color_hsl")),
                count=1, n_theta=26, n_h=10):
    """苞片：花下的叶状结构（简化叶片：中脉 + 叶面）。"""
    out = []
    L = float(length_mm)
    W = L * float(width_ratio)
    for c in range(max(1, int(count))):
        az = 2 * np.pi * c / max(1, int(count))
        # 叶片参数面
        u = np.linspace(-1, 1, n_theta // 2 + 1)
        v = np.linspace(0, 1, n_h)
        U, V = np.meshgrid(u, v, indexing="ij")
        # 叶形：椭圆半宽
        half = W * 0.5 * np.sqrt(np.clip(1 - (2*V - 1)**2, 0, 1)) ** 0.7
        X = U * half
        Y = V * L
        Z = -_d("flower.coef.bract_midrib_groove") * W * (U**2)    # 中脉下凹
        pos = np.stack([X, Y, Z], -1).reshape(-1, 3)
        # 绕基部倾斜
        a = np.deg2rad(angle_deg)
        ca, sa = np.cos(a), np.sin(a)
        Yr = pos[:, 1] * ca - pos[:, 2] * sa
        Zr = pos[:, 1] * sa + pos[:, 2] * ca
        pos = np.stack([pos[:, 0], Yr, Zr], -1)
        # 绕花轴
        cb, sb = np.cos(az), np.sin(az)
        X2 = pos[:, 0] * cb + pos[:, 2] * sb
        Z2 = -pos[:, 0] * sb + pos[:, 2] * cb
        pos = np.stack([X2, pos[:, 1] + y_base, Z2], -1)
        # 索引
        nu2, nv2 = U.shape
        idx = np.arange(nu2 * nv2).reshape(nu2, nv2)
        aa = idx[:-1, :-1].ravel(); bb = idx[:-1, 1:].ravel()
        cc = idx[1:, :-1].ravel(); dd = idx[1:, 1:].ravel()
        f = np.concatenate([np.stack([aa, bb, cc], 1), np.stack([bb, dd, cc], 1)], 0)
        # 法线
        P3 = pos.reshape(nu2, nv2, 3)
        du = np.gradient(P3, axis=0); dv = np.gradient(P3, axis=1)
        nrm = np.cross(du, dv)
        nrm = nrm / np.maximum(np.linalg.norm(nrm, axis=-1, keepdims=True), 1e-12)
        nrm = nrm.reshape(-1, 3).astype(np.float32)
        col = _hsl_lin(*color_hsl)
        out.append(OrganMesh(pos, f, nrm, np.tile(col, (len(pos), 1)),
                             rough=np.full(len(pos), _d("flower.coef.bract_rough"), np.float32),
                             trans=np.full(len(pos), _d("flower.coef.bract_trans"), np.float32),
                             kind="bract"))
    return merge(out)
