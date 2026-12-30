# -*- coding: utf-8 -*-
"""装配：场 → 双层壳网格 + 每顶点通道（顶点着色，无贴图）。

输出顶点通道：
    P        位置（mm）
    N        法线
    C_albedo 漫反射色（线性 RGB）
    a_rough  粗糙度
    a_trans  透光强度（SSS 近似）
    a_tint   透光色（线性 RGB）
    a_sheen  绒光强度
    a_spec   高光强度
"""
from __future__ import annotations

import numpy as np

from .sources import Sources, _d 
from .shape_curve import parse_curve, parse_curve_slopes, eval_curve
from .fields import build_fields, FieldSet
from .pigment import build_vertex_shading

__all__ = ["PetalMesh", "build_petal_mesh"]


class PetalMesh:
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def summary(self) -> str:
        lo, hi = self.positions.min(axis=0), self.positions.max(axis=0)
        return ("花瓣网格 %d 顶点 / %d 三角面  "
                "尺寸 %.1f×%.1f×%.1f mm  厚度 %.3f~%.3f mm"
                % (self.n_verts, self.n_faces,
                   hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2],
                   self.thickness.min(), self.thickness.max()))

    def to_dict(self) -> dict:
        return {
            "positions": self.positions.tolist(),
            "faces": self.faces.tolist(),
            "uvs": self.uvs.tolist(),
            "albedo": self.albedo.tolist(),
            "rough": self.rough.tolist(),
            "trans": self.trans.tolist(),
            "tint": self.tint.tolist(),
            "sheen": self.sheen.tolist(),
            "spec": self.spec.tolist(),
            "thickness": self.thickness.tolist(),
            "side": self.side.tolist(),
        }


def _warp_u(nu):
    """横向参数：**三段式**加密。

    需要加密的两个区域：
      ① 中轴带 |u| < 0.16 —— 瓣中线纵沟（窄而深，必须多网格点才表达得出）
      ② 边缘带 |u| > 0.80 —— 边缘波纹
      ③ 中间疏（几乎是个平面，省面）
    """
    nu = int(nu)
    n_c = max(5, int(round(nu * 0.36)))          # 结构常数：中线加密带占横向总点数比例
    if (nu - n_c) % 2:                 # 两侧点数必须相等
        n_c += 1
    half = (nu - n_c) // 2
    if half < 3:
        return np.linspace(-1.0, 1.0, nu)

    n_e = max(2, int(round(half * 0.35)))    # 结构常数：边缘带占半侧点数比例
    n_m = half - n_e                          # 中间带

    c = np.linspace(-0.16, 0.16, n_c)                     # 结构常数：中线带边界 |u|=0.16（含端点）
    m = np.linspace(0.16, 0.80, n_m + 1)[1:]              # 结构常数：中间带 0.16→0.80（不含 0.16）
    e = np.linspace(0.80, 1.0, n_e + 1)[1:]               # 结构常数：边缘带 0.80→1.0（不含 0.80）
    right = np.concatenate([m, e])                        # 结构常数：半侧点列 0.16+ → 1.0
    left = -right[::-1]                                   # 结构常数：半侧点列 -1.0 → -0.16-
    u = np.concatenate([left, c, right])

    if len(u) != nu or np.any(np.diff(u) <= 0):
        return np.linspace(-1.0, 1.0, nu)                  # 兜底
    return u


def _warp_v(nv):
    """纵向参数：两端密、中间疏（余弦间距）。"""
    t = np.linspace(0.0, 1.0, nv)
    return 0.5 * (1.0 - np.cos(np.pi * t))


def _resample(F, Vt, Ut, v_src, u_src):
    """可分离双线性重采样：把高分辨率场采样到目标网格。"""
    tmp = np.empty((F.shape[0], len(Ut)), dtype=np.float64)
    for i in range(F.shape[0]):
        tmp[i] = np.interp(Ut, u_src, F[i])
    out = np.empty((len(Vt), len(Ut)), dtype=np.float64)
    for j in range(len(Ut)):
        out[:, j] = np.interp(Vt, v_src, tmp[:, j])
    return out


def _bend_section_arc(X, Z, kappa_rows, seg_shape=None):
    """把每个**横截面**弯成圆弧：弧长守恒 ⇒ 只卷曲、**不拉伸**。

    横向弯曲的**曲率沿瓣长可变**（`kappa_rows`：逐行曲率 1/mm）：
    峰值位置由 `Sources.lateral_bend_pos` 控制（0=基部最大，1=先端最大），
    这样才能做出「基部兜」/「先端兜」等不同形态，而不是处处等曲率。

    植物学/几何依据：
        「左右生长差」= 沿**宽度**方向的差分生长 → 瓣面横向卷曲（兜/反兜）。
        若把 z 直接叠成抛物线（z = ½κx²），平直截面被"拉"成抛物线，
        截面弧长变长 = 材料被拉伸（用户：「不应该让花瓣拉伸，只是卷曲」）。

    做法（梁弯曲的标准做法）：
        1. 沿截面求弧长坐标 s（中点为 0，带符号）
        2. 每段切线角 α 加上 s/R  → 曲率恒为 1/R
        3. 按**原段长**重新积分回位置 ⇒ 弧长严格不变
        中点固定不动 ⇒ 着生点稳定。

    Args:
        X, Z: (nv, nu) 截面网格（行=沿长，列=沿宽）
        kappa_rows: (nv,) 逐行横向曲率（1/mm，带符号：正=兜，负=反兜）
                     |κ|≈0 的行**不弯**（曲率 0 ⇒ R→∞）
        seg_shape: (nu−1,) 逐**段**的曲率倍率（横向形状曲线求值，u 轴）。
                     None = 均匀（滑杆模式）
    Returns:
        (X2, Z2) 弯折后的同形状数组
    """
    nu = X.shape[1]
    mid = nu // 2
    outX = np.empty_like(X)
    outZ = np.empty_like(Z)
    for v in range(X.shape[0]):
        kv = float(kappa_rows[v])
        if abs(kv) < 1e-12:
            continue                     # 该行曲率为 0 ⇒ 不弯
        R = 1.0 / kv
        x = X[v]
        z = Z[v]
        dx = np.diff(x)
        dz = np.diff(z)
        seg = np.hypot(dx, dz)                     # 每段弧长（保持不变）
        cum = np.concatenate([[0.0], np.cumsum(seg)])
        s_mid = (cum[:-1] + seg * 0.5) - cum[mid]   # 段中点相对中点的带符号弧长
        # 逐段曲率 → 切角增量（段中点约定，与"均匀曲率"旧式一致）
        if seg_shape is None:
            dth = kv * seg
        else:
            dth = kv * seg_shape * seg
        ang = np.arctan2(dz, dx).copy()
        if nu - 1 > mid:                            # 右半：自中点向前累加
            dth_r = dth[mid:]
            c_r = np.cumsum(dth_r)
            ang[mid:] += np.concatenate([[0.0], c_r[:-1]]) + 0.5 * dth_r
        if mid > 0:                                 # 左半：自中点向后累加
            dth_l = dth[:mid][::-1]
            c_l = np.cumsum(dth_l)
            ang[:mid] += -(np.concatenate([[0.0], c_l[:-1]]) + 0.5 * dth_l)[::-1]
        cx = np.cos(ang) * seg
        cz = np.sin(ang) * seg
        # ⚠ 必须**从中点向两侧分别积分**：
        #   右半段从中点向前积分，左半段从中点**向后**积分。
        #   若把整条截面（含左半段）一次性向前积分，左半段会被整体平移
        #   一个弧长 → 截面偏到一侧、轴心另一侧空了（2026-11-03 用户指出）。
        fx = np.concatenate([[0.0], np.cumsum(cx[mid:])])
        fz = np.concatenate([[0.0], np.cumsum(cz[mid:])])
        # 左半段：从 mid-1 段往回累加（顶点 0..mid-1，共 mid 个）
        sx = np.cumsum(cx[:mid][::-1])[::-1]
        sz = np.cumsum(cz[:mid][::-1])[::-1]
        bx = -sx
        bz = -sz
        outX[v] = np.concatenate([x[mid] + bx, x[mid] + fx])
        outZ[v] = np.concatenate([z[mid] + bz, z[mid] + fz])
    return outX, outZ


def build_petal_mesh(s: Sources, single_sided: bool = True,
                     field_nu: int = 400, field_nv: int = 600) -> PetalMesh:
    """完整装配：源参数 → 高分辨率场 → 重采样到稀疏 warp 网格 → 顶点通道。

    面数控制：
      - `single_sided=True`：单层曲面 + 双面材质（省一半）
      - 网格用 `_warp_u/_warp_v`：边缘与两端加密、中间稀疏（曲率变化小的地方省面）
    """
    s.validate()

    # ---------- ① 高分辨率均匀场（保证物理量准确）----------
    f_hi = build_fields(s, nv=field_nv, nu=field_nu)
    v_src = f_hi.V[:, 0]
    u_src = f_hi.U[0, :]

    # ---------- ② 目标稀疏 warp 网格 ----------
    nv, nu = s.nv, s.nu
    Uu = _warp_u(nu)                    # (nu,) 边缘密
    Vv = _warp_v(nv)                    # (nv,) 两端密
    V, U = np.meshgrid(Vv, Uu, indexing="ij")

    # ---------- ③ 采样场 ----------
    Z = _resample(f_hi.z, Vv, Uu, v_src, u_src)
    thick = _resample(f_hi.thickness, Vv, Uu, v_src, u_src)
    vein = _resample(f_hi.vein, Vv, Uu, v_src, u_src)
    midrib = _resample(getattr(f_hi, "midrib", np.zeros_like(f_hi.vein)),
                       Vv, Uu, v_src, u_src)
    # half / half_r 是逐行的一维剖面（只沿 v）
    half_1d = 0.5 * (np.interp(Vv, v_src, f_hi.half)
                     + np.interp(Vv, v_src, f_hi.half_r))
    half_c = np.broadcast_to(half_1d[:, None], (nv, nu)).copy()

    # 扭转启用时，fields 已同时旋转 X/Z；不能在此重新用未扭转的
    # U*half_c 覆盖 X，否则只剩下 Z 的投影，实测扭转角会饱和。
    X = (_resample(f_hi.x, Vv, Uu, v_src, u_src)
         if hasattr(f_hi, "x") else U * half_c)
    # ⚠ Y 必须保持 **Y = V · length_mm**（花瓣局部 Y = 瓣长轴）。
    #   曾试过把 Y 改成"弧长守恒重映射后的轴线"，结果**破坏了自转角**：
    #   自转是绕花瓣**自身长轴**旋转的（apply_placement 的第一道变换，
    #   绕局部 Y），一旦轴线被弯成曲线，绕全局局部-Y 转就不是绕自身轴了
    #   → 花瓣被扭转而不是自转（2026-11-03 振东发现）。
    #   纵向弯曲只改 z（形状弯曲），不改轴线参数化。
    Y = V * s.length_mm
    # ---------- 基部倾角（纵向曲线的**左端节点**）----------
    # 把 (Y, Z) 绕**基部**（原点）旋转 θ ⇒ 花瓣整体倾斜，基部仍贴着花托

    # ---------- ③b 横向弯曲 ----------
    # **两种互斥机制**：
    #  ① 滑杆模式（transverse_curve 为空）：圆弧弯 —— 弧长守恒 ⇒ 只卷曲不拉伸
    #  ② 曲线模式：**曲线直接就是截面的 z 剖面**（缩放到该行半宽）——
    #     用户预期「曲线能应用到花瓣上、收效明显」，此前经由"曲率"通道
    #     效果极弱（2026-11-03 反馈）。
    _kl = float(getattr(f_hi, "kappa_lat", 0.0) or 0.0)
    # ---------- ③b 横向弯曲（两条路）----------
    # ① **横向兜形曲线**（transverse_curve）：中脉锚定、**左右对称**的截面 z 剖面
    #    （u=0 左缘 / 0.5 中脉 / 1 右缘；f(0)=f(1)=0 ⇒ 中脉相对下凹 ⇒ "兜"）
    #    —— 它是**花瓣互相叠住**的关键（郁金香没有它就散成尖片）。
    #    独立增益 morph.coef.transverse_curve_gain（默认 1.0，不吃纵向的放大）。
    # ② **左右生长差**（lateral_growth_bias）→ 圆弧弯：弧长守恒、左右对称。
    #    弯曲程度由引擎侧 lateral_bend_gain 放大。
    # ⚠ 2026-11-06 振东：横向**只用滑杆模式**（左右生长差 ⇒ 圆弧弯，弧长守恒、左右对称）
    #   原先的 transverse_curve 分支（自定义曲线）已**移除**。
    _bend_normals = False
    if abs(_kl) > 1e-12:
        # 滑杆模式：沿瓣长均匀曲率的圆弧弯
        X, Z = _bend_section_arc(X, Z, np.full(nv, _kl, dtype=np.float64))
        _bend_normals = True

    # ---------- ③c 瓣尖卷曲（卷尺式，docs/10 §3.1.8）----------
    # 把瓣尖一段卷成平面螺旋（卷轴 = 瓣宽方向 X）：
    #   · 弧长守恒（脊线按弧长积分）· 基部固定（θ(0)=0）· 构造上不穿插（螺距 ≥ 瓣厚）
    # 卷曲启用时**抑制纵向弓形**（纵向生长差的新实现只走卷曲这一条）
    from .curl import plan_curl, curl_active
    _curl = None
    _curl_normals = False
    if curl_active(s):
        # 卷曲启用 ⇒ 抑制「纵向弓形」（纵向生长差只走卷曲这一条）
        _zl = getattr(f_hi, "z_long", None)
        if _zl is not None:
            Z = Z - _resample(_zl, Vv, Uu, v_src, u_src)
        _mid = nu // 2
        _zm = Z[:, _mid:_mid + 1]                          # 每行截面基准（u=0 处）
        _off = Z - _zm                                     # 截面起伏（径向偏移）
        _relief = float(np.max(np.abs(_off)))              # 横截面径向起伏（mm）
        _curl = plan_curl(s, nv=nv, relief_mm=_relief)
        if _curl.get("active"):
            # 卷区**压平**截面（真卷尺就是平带子）：按累计转角渐入，
            # 残余起伏 (1−flatten)×relief 已被 plan_curl 计入螺距 ⇒ 不穿插
            # 压平过渡必须完整落在卷曲起点之前：若在卷内过渡，外圈的卷边会横向
            # 探出、插进内一圈（实测最小间距 0.134mm < 瓣厚 0.35）。
            _fl = float(_d("morph.coef.curl_flatten_ratio"))
            if _fl > 0.0:
                _s0 = float(_curl["straight_mm"])
                _ramp = min(float(_d("morph.coef.curl_flatten_ramp_max"))
                            * s.length_mm,
                            max(2.0 * _curl["radius_mm"]
                                * float(_d("morph.coef.curl_entry_ratio")),
                                0.05 * s.length_mm))
                _sm = Vv * s.length_mm
                _w = np.clip((_sm - (_s0 - _ramp)) / max(_ramp, 1e-9), 0.0, 1.0)
                _w = _w * _w * (3.0 - 2.0 * _w)            # smoothstep
                _off = _off * (1.0 - _fl * _w)[:, None]
            _th = _curl["theta"][:, None]
            _st, _ct = np.sin(_th), np.cos(_th)
            Y = _curl["y"][:, None] - _off * _st
            Z = _curl["z"][:, None] + _off * _ct
            _curl_normals = True

    # ---------- ③c 边缘波皱（边缘弧长加权 → 面外起皱）----------
    #   边缘比中央长 ⇒ 平面装不下 ⇒ 必须沿 z 起皱（不能靠 x 缩放：那只是重参数化）
    #   margin_activity=0 ⇒ amplitude 恒 0 ⇒ 几何逐位不变
    _amp = _resample(getattr(f_hi, "edge_ripple", None) if getattr(f_hi, "edge_ripple", None) is not None
                     else np.zeros_like(f_hi.thickness), Vv, Uu, v_src, u_src)
    if np.abs(_amp).max() > 1e-12:
        _wl = np.interp(Vv, v_src, np.asarray(getattr(f_hi, "edge_wave_mm",
                          np.full_like(v_src, max(s.length_mm / 3.6, 0.5))), np.float64))
        _phase = 2.0 * np.pi * (V * s.length_mm) / np.maximum(_wl[:, None], 1e-6)
        #   振幅上限 = 瓣长 12%（防止过大振幅自交）
        _amax = 0.12 * s.length_mm
        _sc = min(float(_d("morph.coef.edge_ripple_mm")), _amax / max(_amp.max(), 1e-9))
        Z = Z + _amp * _sc * np.sin(_phase)

    # ---------- ④ 法线 ----------
    # ⚠ 网格行/列是**非均匀**的（余弦 warp / 曲率自适应）⇒ 必须用
    #   `np.gradient(Z, 坐标数组)` 的**非均匀**差分。
    #   用默认的等距差分会把「局部间距 / 平均间距」的误差带进法线 ——
    #   而行距沿长度剧烈变化（两端密、中间疏）⇒ 法线倾角周期起伏
    #   ⇒ 表面出现**横向条带**（2026-11-03 振东：「网格上就不够平滑」）。
    dZdv = np.gradient(Z, Vv, axis=0)          # dZ/dv
    dZdu = np.gradient(Z, Uu, axis=1)          # dZ/du
    if _curl_normals:
        # 卷曲后 Y 不再是 V·length ⇒ 必须用**真实网格**的离散切线叉积重算法线
        dXdu = np.gradient(X, Uu, axis=1)
        dYdu = np.gradient(Y, Uu, axis=1)
        dXdv = np.gradient(X, Vv, axis=0)
        dYdv = np.gradient(Y, Vv, axis=0)
        tu = np.stack([dXdu, dYdu, dZdu], axis=-1)
        tv = np.stack([dXdv, dYdv, dZdv], axis=-1)
        nvec = np.cross(tu, tv)
        nvec = nvec / np.maximum(np.linalg.norm(nvec, axis=-1, keepdims=True), 1e-12)
        nx, ny, nz = nvec[..., 0], nvec[..., 1], nvec[..., 2]
    elif _bend_normals:
        # 横向弯折改变了截面切向 → 法线用**离散切线叉积**重算
        dXdu = np.gradient(X, Uu, axis=1)      # dX/du
        dXdv = np.gradient(X, Vv, axis=0)      # dX/dv
        tu = np.stack([dXdu, np.zeros_like(dXdu), dZdu], axis=-1)
        tv = np.stack([dXdv, np.full_like(dXdv, s.length_mm), dZdv], axis=-1)
        nvec = np.cross(tu, tv)
        nvec = nvec / np.maximum(np.linalg.norm(nvec, axis=-1, keepdims=True), 1e-12)
        nx, ny, nz = nvec[..., 0], nvec[..., 1], nvec[..., 2]
    else:
        # X = U·half_c ⇒ dX/du = half_c；Y = V·length_mm ⇒ dY/dv = length_mm
        # ⚠ 横向尺度用**最大半宽**（常量）：瓣基 half_c→0，逐行相除会让
        #   首末行的法线退化（实测 row0/row29 变成 (-1,0,0)）⇒ 出现折角。
        dZ_dX = dZdu / max(float(half_c.max()), 1e-9)
        dZ_dY = dZdv / max(s.length_mm, 1e-9)
        nx, ny, nz = -dZ_dX, -dZ_dY, np.ones_like(Z)
        nl = np.sqrt(nx ** 2 + ny ** 2 + nz ** 2)
        nx, ny, nz = nx / nl, ny / nl, nz / nl

    # ---------- ⑤ 顶点通道（在 warp 网格上直接算）----------
    class _F:  # 轻量容器：让 pigment 模块可用
        pass
    fw = _F()
    fw.V, fw.U = V, U
    fw.thickness = thick
    fw.vein = vein
    fw.midrib = midrib          # ← 中脉掩膜（供中脉色素使用）
    fw.half = half_1d[:, None]  # 物理半宽（去色素前沿用）
    fw.length_mm = float(s.length_mm)
    # ---------- 基部倾角：已移除（只服务于"自定义曲线模式"，该模式已下线）----------
    # 现在基部切线由滑杆模式保证为水平（梁弯曲 θ(0)=0）⇒ 花瓣平放插进花托。
    fw.z = Z
    ad = build_vertex_shading(s, fw, "adaxial")
    ab = build_vertex_shading(s, fw, "abaxial")

    def flat(a):
        arr = np.asarray(a, dtype=np.float32)
        return arr.reshape(-1, *arr.shape[2:])

    pos = np.stack([X, Y, Z], -1).reshape(-1, 3)
    norm = np.stack([nx, ny, nz], -1).reshape(-1, 3)
    uvs = np.stack([(U + 1.0) * 0.5, V], -1).reshape(-1, 2)

    albedo = flat(ad["albedo"])
    rough = flat(ad["rough"])
    trans = flat(ad["trans"])
    tint = flat(ad["tint"])
    sheen = flat(ad["sheen"])
    spec = flat(ad["spec"])
    thick_flat = thick.reshape(-1).astype(np.float32)
    side = np.zeros(nv * nu, dtype=np.int8)

    # ---------- ⑥ 面（单层曲面，材质双面）----------
    idx = np.arange(nv * nu).reshape(nv, nu)
    a = idx[:-1, :-1].ravel(); b = idx[:-1, 1:].ravel()
    c = idx[1:, :-1].ravel();  d = idx[1:, 1:].ravel()
    faces = np.concatenate([np.stack([a, b, c], 1), np.stack([b, d, c], 1)], 0)

    m = PetalMesh(
        positions=pos.astype(np.float64),
        faces=faces.astype(np.int32),
        uvs=uvs.astype(np.float64),
        normals=norm.astype(np.float32),
        albedo=albedo, rough=rough, trans=trans, tint=tint,
        sheen=sheen, spec=spec, thickness=thick_flat, side=side,
        fields=f_hi, sources=s,
    )
    m.n_verts = len(pos)
    m.n_faces = len(faces)
    m.curl = _curl
    return m
