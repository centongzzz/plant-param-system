# -*- coding: utf-8 -*-
"""花序 inflorescence：多朵花的排列方式（四层装配链第三层）。

植物学依据（docs/96）：
  raceme     总状花序：花沿伸长的主轴（花轴 rachis）依次着生，**下位花先开**
  spike      穗状花序：同总状但无花梗（sessile）
  umbel      伞形花序：所有花梗从同一点发出，花在**同一高度**
  capitulum  头状花序：多数无梗花密集着生于**扁平的共同花托**上（菊科）
  cyme       聚伞花序：**顶花先开**，侧枝依次开花（有限花序）
  corymb     伞房花序：总状的变体，**所有花调整到同一高度**
"""
from __future__ import annotations

import math

import numpy as np
from dataclasses import dataclass, asdict

from ._defaults import _d
from .organs import OrganMesh, merge

__all__ = ["InflorescenceParams", "INFLORESCENCE_TYPES", "build_inflorescence",
           "normalize_infl_type"]

INFLORESCENCE_TYPES = ("raceme", "spike", "umbel", "capitulum", "cyme", "corymb")

# 词表旧前缀别名 → 引擎短名（schema 词表同时保留前缀与短名两套写法）。
_TYPE_ALIAS = {
    "inflorescence_raceme": "raceme",
    "inflorescence_spike": "spike",
    "inflorescence_umbel": "umbel",
    "inflorescence_capitulum": "capitulum",
    "inflorescence_cyme": "cyme",
    "inflorescence_corymb": "corymb",
}

# 词表有、引擎尚未实现独立拓扑的类型 → 最近似的已实现类型（降级近似）。
# 真实分枝/特化结构缺口登记在调研卡与 docs/106，不在此静默当作原生实现。
_TYPE_FALLBACK = {
    "panicle": "raceme",                  # 复总状 → 总状近似；二次分枝层级缺口
    "inflorescence_panicle": "raceme",
    "spadix": "spike",                    # 肉穗 → 穗状近似；佛焰苞缺口
    "inflorescence_spadix": "spike",
    "verticillaster": "raceme",           # 轮伞 → 总状轴近似；每节花数由 per_node 控制（docs/232）
    "inflorescence_verticillaster": "raceme",
    "thyrse": "cyme",                     # 聚伞圆锥 → 聚伞近似
    "inflorescence_thyrse": "cyme",
}

# 非花序拓扑：单花不建序轴，走顶生/腋生单花路径。
_SPECIAL_TYPES = {"solitary"}


def normalize_infl_type(raw):
    """把词表原始值归一化到引擎可实现类型。

    Returns:
        (canonical, note)：canonical 为 INFLORESCENCE_TYPES 之一、`solitary`、
        或无法识别的原值；note 记录别名/降级原因，空串表示直匹配，
        `"unsupported"` 表示引擎无近似落点。
    """
    t = str(raw or "").strip().lower()
    if not t:
        return "", ""
    if t in INFLORESCENCE_TYPES:
        return t, ""
    if t in _TYPE_ALIAS:
        return _TYPE_ALIAS[t], "别名 %s → %s" % (t, _TYPE_ALIAS[t])
    if t in _SPECIAL_TYPES:
        return t, ""
    if t in _TYPE_FALLBACK:
        fb = _TYPE_FALLBACK[t]
        return fb, "未实现类型 %s 降级近似为 %s" % (t, fb)
    return t, "unsupported"


@dataclass
class InflorescenceParams:
    inflorescence_type: str = "raceme"
    # **中心体形态**（docs/136 · 词表 axis_shape）：花序轴本体几何；**体的表面就是花的着生面**
    axis_shape: str = "tube"
    flower_count: int = 5
    axis_length_mm: float = _d("flower.coef.axis_length_mm")
    axis_radius_mm: float = _d("flower.coef.axis_radius_mm")
    # **legacy 绝对半径**（docs/232 §4 / P3）：仅 fleshy / receptacle / legacy 旧路径
    # 直接使用；continuum/slender/none 下它只是 L2 预览与回落兜底，真正半径由
    # axis_radius_ratio 从茎梢派生。新预设非肉质轴不要写这个值。
    # ---- 轴体归属（docs/232）------------------------------------------------
    # 轴要不要存在/谁造/多粗，是**花序类型的函数**，不是独立美术参数。
    # ""（legacy）   : 旧路径，`axis_shape` + 绝对 `axis_radius_mm` 自建轴（保持既有产物）
    # "continuum"    : 轴 = 茎的延续。**不建独立网格**，由装配层从茎梢/花梗延拓同一根管
    # "slender"      : 独立建但半径封顶（不允许比茎粗），默认不显形
    # "fleshy"       : 肉质轴（风信子/肉穗），才允许绝对半径 + axis_shape 形态
    # "receptacle"   : 花托（头状花序，走 capitulum 路径）
    # "none"         : 不建（禾草穗）
    axis_body: str = ""
    # 2026-12-01 振东：轴只做数学载体（花的着生面 / 粗细曲线 / 包围盒），
    # 默认**不渲染成网格**。关掉只跳过 `_axis_tube*` 的三角形，半径剖面照算，
    # 花的位置、朝向、簇形一个字节都不变（docs/236）。
    axis_render: bool = False
    axis_radius_ratio: float = 0.6   # continuum 派生：梢端半径 = 基部 × 该比值
    preview_spine: bool = False      # L2 单器官预览：continuum 也画一根细脊，否则花悬空
    branch_angle_deg: float = _d("flower.coef.branch_angle_deg")      # 花梗与主轴夹角
    spread_deg: float = _d("flower.coef.spread_deg")           # 螺旋发散角（向日葵式）
    # 序轴整穗俯仰下垂角（0=直立 +Y，90=水平，180=朝下）。整穗刚体俯仰近似；
    # 轴线本身的弧线下弯属后续缺口（docs 调研卡 E07）。
    axis_droop_deg: float = _d("flower.coef.axis_droop_deg", 0.0)
    # **茎上团簇撒点半径**（2026-12-07 振东）：axis_body=compressed（伞形/头状）时，
    # 一簇 n 朵花的梗根撒在半径该值的圆盘里。0 = 全部重合在轴心（旧行为）。
    # 只对「茎上团簇」生效；轴上开花（raceme/spike/panicle/spadix）一律取轴节点，不受影响。
    cluster_spread_mm: float = _d("flower.coef.cluster_spread_mm", 0.0)
    capitulum_radius_mm: float = _d("flower.coef.capitulum_radius_mm")    # 头状花序的花托半径
    # 花托**穹面高度**比：0.18=浅盘（向日葵），≈1.0=半球（绣球）。
    # ⚠ 引擎原来直接读数据层，导致这个参数是**死的** —— 预设里写了也没用。
    capitulum_dome_height_frac: float = _d("flower.coef.capitulum_dome_height_frac")
    color_hsl: tuple = tuple(_d("flower.coef.inflorescence_color_hsl"))
    # ---- docs/114 头状花序形态轴（A1/A2/A3/A4）----
    # 空串 / 0 ⇒ 走**旧路径**（保持既有预设的产物逐字节不变，docs/80 C-10-2）
    capitulum_shape: str = ""            # A4：词表 capitulum_shape
    disc_floret_style: str = ""          # A1：词表 disc_floret_style
    disc_floret_size_mm: float = 0.0     # A1：单枚盘花花冠直径 (mm)
    disc_floret_lobes: int = 0           # A1：花冠顶端裂片数
    ray_floret_count: int = 0            # A2：舌状花每轮片数（0 = 无舌状花）
    ray_whorl_count: int = 0             # A2：舌状花轮数
    ray_floret_length_mm: float = 0.0    # A2：单枚舌状花长 (mm)
    ray_floret_width_mm: float = 0.0     # A2：单枚舌状花最宽处 (mm)
    involucre_rows: tuple = ()           # A3：总苞片轮次
    involucre_color_hsl: tuple = tuple(_d("flower.coef.involucre_color_hsl"))
    # 盘花**独立色通道**（docs/105 F-03）：头状花序里舌状花与盘花常异色
    disc_color_hsl: tuple = tuple(_d("flower.coef.disc_color_hsl"))
    capitulum_floret_tilt_base: float = _d("flower.coef.capitulum_floret_tilt_base")
    capitulum_floret_tilt_gain: float = _d("flower.coef.capitulum_floret_tilt_gain")
    capitulum_disc_radius_frac: float = _d("flower.coef.capitulum_disc_radius_frac")
    # ---- 每节多花（docs/232 §3 · structure.per_node）------------------------
    # 每节着生花数：1 = 单花互生（默认，既有行为不变）；2 = 对生（180°）；
    # ≥3 = 轮生（360°/n 均分）。轮生节间沿轴交替错位（半节 + 黄金角偏置）。
    per_node: int = 1
    # 苞片：每节苞片数（0 = 无）；苞片贴轴生于花对下方，叶形小卡片。
    bract_per_node: int = 0
    # ---- 机制覆盖（docs/234 §5）------------------------------------------
    # 空串 = 跟随 `schemas/enums/inflorescence_type.json` 的 structure 档案。
    # 给了值 = 覆盖档案（例：丹参 raceme 档案是 pedicellate，物种实际是 short）。
    pedicel: str = ""
    axis_pattern: str = ""
    open_order: str = ""
    # 原始类型（归一化前）。plan 层靠它判断"词表有、引擎没实现"的类型，
    # 否则 panicle 在参数解析阶段就被换成 raceme，降级不可见（docs/234 §14 A1）。
    inflorescence_type_raw: str = ""


def _axis_profile(shape, length, radius, n=16):
    """**中心体**的半径剖面（docs/136 · 词表 `axis_shape`）。

    返回 `(ys, radii)`：沿 +Y 的高度序列与对应半径。
    · tube    圆柱：等半径
    · capsule 胶囊：两端半球帽（帽高 = 半径），总高 = length + 2×radius
    · cone    锥体：r ∝ (1-t)^1.2（向上收尖）
    · spindle 纺锤：r ∝ sin(πt)^0.6（中间鼓）
    · sphere  球：r ∝ sin(πt)^0.5
    """
    shape = str(shape or "tube")
    L = float(length)
    R = float(radius)
    if shape == "cone":
        ys = np.linspace(0.0, L, int(n))
        t = ys / max(L, 1e-9)
        return ys, R * (1.0 - t) ** 1.2
    if shape == "spindle":
        ys = np.linspace(0.0, L, int(n))
        t = ys / max(L, 1e-9)
        return ys, R * np.sin(np.pi * t) ** 0.6
    if shape == "sphere":
        ys = np.linspace(0.0, L, int(n))
        t = ys / max(L, 1e-9)
        return ys, R * np.sin(np.pi * t) ** 0.5
    if shape == "capsule":
        cap = max(R, 1e-6)
        H = L + 2.0 * cap
        ys = np.linspace(0.0, H, int(n) + 10)
        out = []
        for y in ys:
            if y < cap:
                d = (cap - y) / cap
            elif y > L + cap:
                d = (y - (L + cap)) / cap
            else:
                out.append(R)
                continue
            out.append(R * float(np.sqrt(max(0.0, 1.0 - d * d))))
        return ys, np.asarray(out, np.float64)
    ys = np.linspace(0.0, L, int(n))
    return ys, np.full(len(ys), R, np.float64)


def _axis_radius_at(ys, radii, y):
    """按剖面取某个高度的半径（花着生面）。"""
    if len(ys) == 0:
        return 0.0
    i = int(np.clip(np.searchsorted(ys, y), 0, len(radii) - 1))
    return float(radii[i])


def _axis_tube(points, radius, color_hsl, n_theta=10, shape="tube", length=None,
               axis_body=""):
    """花序**中心体**网格（docs/136）：按 `axis_shape` 的剖面生成。"""
    from .organs import _tube, _hsl_lin
    if str(shape or "tube") == "tube":
        pos, f, nrm = _tube(points, np.full(len(points), radius), n_theta)
    else:
        L = float(length) if length is not None else float(points[-1][1] - points[0][1])
        ys, radii = _axis_profile(shape, L, radius, n=len(points) + 10)
        base = float(points[0][1])
        pts = np.stack([np.zeros(len(ys)), ys + base, np.zeros(len(ys))], -1)
        pos, f, nrm = _tube(pts, radii, n_theta)
    col = _hsl_lin(*color_hsl)
    _m = OrganMesh(pos, f, nrm, np.tile(col, (len(pos), 1)), kind="rachis")
    _m.axis_body = str(axis_body or "").strip().lower()
    return _m


def _axis_tube_radii(points, radii, color_hsl, n_theta=10, kind="stem", axis_body=""):
    """按**逐环半径**生成轴网格（continuum 细脊 / slender 封顶后共用）。"""
    from .organs import _tube, _hsl_lin
    pos, f, nrm = _tube(points, np.asarray(radii, np.float64), n_theta)
    col = _hsl_lin(*color_hsl)
    _m = OrganMesh(pos, f, nrm, np.tile(col, (len(pos), 1)), kind=kind)
    _m.axis_body = str(axis_body or "").strip().lower()
    return _m


def _floret_blob(size_mm, color_hsl, n_theta=None, n_ring=None):
    """肉穗上的单枚小花：一枚小凸包（顶稍平，带环状隆起）。

    不用整朵花模板：模板按花瓣尺寸长（190mm 级），80 枚小花实测 57 万三角，
    而小花实际只有 2–4mm ⇒ 用 60 三角的凸包表达密度与形体。
    """
    n_theta = int(n_theta or _d("infl.floret_sides"))
    n_ring = int(n_ring or _d("infl.floret_rings"))
    _r = max(float(size_mm), 0.5) * 0.5
    from .organs import _hsl_lin, OrganMesh
    _h, _s2, _l2 = tuple(color_hsl)[:3]
    l, a, b = _hsl_lin(_h, _s2, _l2)
    col = np.array([l, a, b], np.float64)
    ring_t = np.linspace(0.0, 1.0, int(n_ring))
    pos = [(0.0, 0.0, 0.0)]
    for t in ring_t[1:]:
        rad = _r * float(np.sin(np.pi * 0.5 * t)) ** 0.85
        y = float(size_mm) * t
        for k in range(int(n_theta)):
            ang = 2.0 * math.pi * k / int(n_theta)
            pos.append((rad * math.cos(ang), y, rad * math.sin(ang)))
    pos.append((0.0, float(size_mm), 0.0))     # 顶
    P = np.asarray(pos, np.float64)
    f = []
    for k in range(int(n_theta)):               # 底扇
        f.append((0, 1 + k, 1 + (k + 1) % int(n_theta)))
    rings = int(n_ring) - 1
    for i in range(rings - 1):                  # 环带
        b0 = 1 + i * int(n_theta)
        b1 = b0 + int(n_theta)
        for k in range(int(n_theta)):
            k2 = (k + 1) % int(n_theta)
            f.append((b0 + k, b1 + k, b1 + k2))
            f.append((b0 + k, b1 + k2, b0 + k2))
    top = len(P) - 1
    b0 = 1 + (rings - 1) * int(n_theta)
    for k in range(int(n_theta)):               # 顶扇
        f.append((b0 + k, top, b0 + (k + 1) % int(n_theta)))
    F = np.asarray(f, np.int32)
    nrm = np.zeros_like(P)
    for tri in F:
        e1 = P[tri[1]] - P[tri[0]]
        e2 = P[tri[2]] - P[tri[0]]
        nn = np.cross(e1, e2)
        ln = np.linalg.norm(nn)
        if ln > 1e-12:
            nn /= ln
            for vi in tri:
                nrm[vi] += nn
    ln = np.linalg.norm(nrm, axis=1)
    ln[ln < 1e-12] = 1.0
    nrm /= ln[:, None]
    return OrganMesh(P, F, nrm,
                     np.tile(col * _d("infl.floret_color_gain"), (len(P), 1)),
                     kind="flower")


def _scale_mesh_to_height(mesh, target_mm):
    """把小花网格整体缩到目标高度（模板按花瓣尺寸长，尺度不通用）。"""
    if mesh is None:
        return mesh
    try:
        p = np.asarray(mesh.positions, np.float64)
        if p.size == 0:
            return mesh
        h = float(p[:, 1].max() - p[:, 1].min())
        if h <= 1e-6 or target_mm <= 0:
            return mesh
        k = float(target_mm) / h
        if abs(k - 1.0) < 1e-6:
            return mesh
        mesh.positions = p * k
        return mesh
    except Exception:
        return mesh


def _rot_mesh_to_axis(mesh, axis):
    """把 mesh 的 **+Y 轴**（花轴）旋到 `axis`，同时旋转法线。

    返回**新的** mesh —— `build_one_flower` 有缓存，直接改会污染缓存对象
    （历史坑：同一网格被多次累加，高度从 63mm 变 142mm）。
    """
    import copy as _cp
    src = np.array([0.0, 1.0, 0.0])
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


def _capitulum_legacy(build_one_flower, ip, y_base, parts, flowers, n):
    """头状花序**旧路径**（未启用 docs/114 形态轴时走这里）。

    保持既有预设的产物**逐字节不变**（docs/80 C-10-2）；
    新形态轴路径见 `build_inflorescence` 的 capitulum 分支。
    """
    R = float(ip.capitulum_radius_mm)
    nh = 8; nt = 24
    rr = np.linspace(0, R, nh)
    yy = y_base + ip.capitulum_dome_height_frac * R * (1 - (rr / max(R, 1e-6)) ** 2)
    from .organs import _revolve, _hsl_lin
    pos, f, nrm = _revolve(rr[1:], yy[1:], nt)
    col = _hsl_lin(*ip.color_hsl)
    parts.append(OrganMesh(pos, f, nrm, np.tile(col, (len(pos), 1)),
                           kind="capitulum_base"))
    # 花：按黄金角螺旋铺满圆盘（与真实菊科的头状花序一致）
    ga = np.deg2rad(ip.spread_deg)
    _dome = ip.capitulum_dome_height_frac
    # 倾角读 ip（dataclass 缺省即回落 _d，docs/00 §4.3 回退链）；此前两条路径
    # 都只读全局 _d ⇒ preset/UI 的 tilt 滑杆是死参数（docs/117 P2-1）。
    _tilt_b = float(ip.capitulum_floret_tilt_base)
    _tilt_g = float(ip.capitulum_floret_tilt_gain)
    for i in range(n):
        rad = R * _d("flower.coef.capitulum_disc_radius_frac") * np.sqrt((i + 0.5) / n)
        ang = i * ga
        x = rad * np.cos(ang); z = rad * np.sin(ang)
        sc = (_d("flower.coef.capitulum_flower_scale_base")
              + _d("flower.coef.capitulum_flower_scale_gain") * (1.0 - rad / max(R, 1e-6)))
        # **小花的朝向**（F-01）：真实菊科的头状花序里，小花**不是竖着**长，
        # 而是随半径由**近直立**渐变为**水平放射**（外围的舌状花几乎平伸）。
        _ratio = rad / max(R, 1e-6)
        _tilt = np.deg2rad(_tilt_b + _tilt_g * _ratio)
        _axis = (np.sin(_tilt) * np.cos(ang), np.cos(_tilt), np.sin(_tilt) * np.sin(ang))
        _y = y_base + _dome * R * (1.0 - _ratio ** 2)
        flowers.append((_rot_mesh_to_axis(build_one_flower(0.0, False), _axis),
                        (x, _y, z), 0.0))


def _build_from_plan(build_one_flower, ip, plan, y_base: float = 0.0,
                     build_floret=None, build_pedicel=None):
    """按 `FloralPlan` 摆花（T18）。**不再有任何类型分支**。

    轴向：plan 给的是茎坐标（弧长 s、点、切向、U/V、体半径）；
    花从轴**表面**沿 (切向 × cos(张角) + 径向 × sin(张角)) 长出，
    梗长、方位、开序全部由 slot 决定。复花序的侧枝由 slot.children 给出。
    """
    parts, flowers, placements = [], [], []
    # 肉穗花序的着生单元是**小花（floret）**，不是整朵花：直接复用盘花模板
    _unit = str((plan.meta or {}).get("unit") or "flower")
    _floret_mm = float(getattr(ip, "disc_floret_size_mm", 0.0) or 0.0)
    if _floret_mm <= 0.0:
        _floret_mm = max(_d("infl.floret_min_mm"),
                         float(getattr(ip, "axis_radius_mm", 0.0) or 0.0)
                         * _d("infl.floret_size_axis_frac"))

    def _emit(node, node_index, slot):
        pos = np.asarray(node["position"], np.float64)
        T = np.asarray(node["tangent"], np.float64)
        U = np.asarray(node["U"], np.float64) if "U" in node else np.zeros(3)
        V = np.asarray(node["V"], np.float64) if "V" in node else np.zeros(3)
        r = float(node.get("radius") or 0.0)
        ang = np.deg2rad(float(slot["angle_deg"]))
        radial = U * math.cos(ang) + V * math.sin(ang)
        if not np.any(radial):
            radial = np.array([math.cos(ang), 0.0, math.sin(ang)])
        a = np.deg2rad(float(slot["tilt_deg"]))
        axis = T * math.cos(a) + radial * math.sin(a)
        _n = float(np.linalg.norm(axis))
        axis = axis / _n if _n > 1e-9 else np.array([0.0, 1.0, 0.0])
        ped = float(slot["pedicel_mm"])
        # **梗根落在宿主轴上，不预抬一个半径**（2026-12-07 振东报「起点悬浮」）：
        # 模板装配时原点被放到**枝条表面点**（`host_attach_point`），而 `pos` 是轴心。
        # 这里再加 `radial*r` ⇒ 梗根外移一个半径，克隆后正好悬在枝条外 ~4mm。
        # 梗从轴心长出、穿过轴面（轴本来就不建网格），视觉上就是「从枝里生出来」。
        # 茎上团簇的撒点偏移（槽自带；轴上开花恒 None ⇒ 仍落在轴心）
        _off = slot.get("offset") if isinstance(slot, dict) else None
        base = pos
        if _off:
            try:
                base = pos + np.asarray(_off, np.float64).reshape(3)
            except Exception:
                base = pos
        # ⚠ **不要再 `base + axis*ped`**（2026-11-30 振东报「花朵悬浮」）：
        # 花网格自己就带一根梗 —— `build_one_flower(ped, True)` 的梗从局部原点
        # 沿 +Y 长 ped，花再长在梗顶。再按 `base + axis*ped` 平移 = 把整朵花连梗
        # 多推出去一个 ped ⇒ 梗底离着生面正好一个 ped，看上去悬空（实测 gap 随
        # axis_length 线性涨：L=4/8/12/24 → 6.7/11.5/18.3/33.3）。落到 `base` 即可。
        #
        # **一朵花一根花柄**（2026-12-07）：器官层 `build_pedicel` 是 24 边圆管
        # （672 面/根），150 朵就是 10 万面，整株不能用。改由调用方（web 装配层）
        # 传入 `build_pedicel` 低面数直连梗生成器；此时花要按柄长推出去一个 ped。
        # 没有回调（CLI / 单花预览）时保持旧行为：花落在 `base`。
        final = base
        if build_pedicel is not None and ped > 1e-9 and _unit != "floret":
            _pg = None
            try:
                _pg = build_pedicel(base, axis, ped)
            except Exception:
                _pg = None
            if _pg is not None:
                parts.append(_pg)
                final = base + axis * ped
        if _unit == "floret":
            mesh = _floret_blob(_floret_mm, ip.color_hsl)
        else:
            mesh = build_one_flower(ped, ped > 1e-9)
        flowers.append((_rot_mesh_to_axis(mesh, axis),
                        (float(final[0]), float(final[1] + y_base), float(final[2])),
                        float(slot["angle_deg"])))
        placements.append(((float(final[0]), float(final[1] + y_base), float(final[2])),
                           float(slot["angle_deg"]), int(node_index), int(slot["slot"])))

    nodes = [n if isinstance(n, dict) else asdict(n) for n in plan.nodes]
    for node in nodes:
        for slot in node["slots"]:
            ch = slot.get("children") if isinstance(slot, dict) else None
            if ch:
                for ci, cnode in enumerate(ch.get("nodes") or []):
                    for cslot in cnode["slots"]:
                        _emit(cnode, int(slot["slot"]) * 1000 + ci, cslot)
            else:
                _emit(node, int(node["node_index"]), slot)

    # 轴体归属（docs/234 §3）：continuum 归茎（这里不建）；slender/fleshy/receptacle
    # 归花序自己 ⇒ 必须建，否则少了整根轴（郁金香实测少 160 verts）
    # ⚠ 轴体口径来自 **plan 的机制**：`InflorescenceParams.axis_body` 只是用户覆盖位，
    # 没填时是空串（spadix 实测为空 ⇒ 走进 spindle 通用分支，穗比花细，轴花分家）
    _body = str((plan.meta or {}).get("mech", {}).get("axis_body")
                or getattr(ip, "axis_body", "") or "").strip().lower()
    if _body not in ("continuum", "none") \
            and not bool(getattr(ip, "preview_spine", False)):
        _L = float(ip.axis_length_mm)
        _shape = str(getattr(ip, "axis_shape", "tube") or "tube")
        _R0 = float(ip.axis_radius_mm)
        if _body == "slender":
            _R0 = min(_R0, 1.2)
        try:
            _y0 = (float(nodes[0]["position"][1]) if nodes
                   else float(getattr(plan.zone, "s_start_mm", 0.0)))
            _prof = (plan.meta or {}).get("body_profile")
            # **轴必须穿过节点的实际位置**：节点在茎坐标系里（会跟着茎的弯曲偏移，
            # 马蹄莲实测偏到 x=-10~-17），若照 x=z=0 竖直建轴，轴与花会分家。
            _base = (np.array([n["position"] for n in nodes], np.float64)
                     if len(nodes) >= 2 else None)
            if _body == "fleshy" and _prof:
                # 肉穗：网格照规则层给的剖面建（节点半径同源，花才落在表面上）
                _t = np.array([float(a) for a, _ in _prof])
                _r = np.maximum(np.array([float(b) for _, b in _prof]), 1e-4)
                _pts = _base if _base is not None else np.stack(
                    [np.zeros(len(_t)), _y0 + _t * _L, np.zeros(len(_t))], -1)
                _r2 = np.interp(np.linspace(0.0, 1.0, len(_pts)), _t, _r)
                _r2 = np.maximum(_r2, 1e-4)
                # **轴永不建网格**（2026-11-30 振东）：剖面 _r2 只服务于花着生面，
                # 网格一律不输出；要"看得见轴"由花自己铺出来。

            else:
                _pts = _base if _base is not None else None
                if _pts is None:
                    _py, _pr = _axis_profile(_shape, _L, _R0, n=16)
                    _pts = np.stack([np.zeros(len(_py)),
                                     _y0 + _py,
                                     np.zeros(len(_py))], -1)

        except Exception:
            pass

    # 预览态也不补细脊：轴只做数学载体（2026-11-30 振东）
    # 苞片（叶器官，plan 已给规格）
    # ⚠ 苞片必须和花一样**摆在节点上**：build_bract 只给 y，x/z 留在世界原点
    #   ⇒ 苞片串成一根离茎 20+mm 的"绿柱子"（2026-11-26 用户指认的悬空绿柱）。
    #   这里按节点标架旋转（宽→切向、长→切线、倾→径向）+ 平移到茎表面。
    for node in nodes:
        for br in node.get("bracts") or []:
            try:
                from .organs import build_bract
                _bkw = {"y_base": 0.0, "count": 1,
                        "angle_deg": float(ip.branch_angle_deg)}
                if float(br.get("length_mm") or 0.0) > 0:
                    _bkw["length_mm"] = float(br["length_mm"])
                if float(br.get("width_ratio") or 0.0) > 0:
                    _bkw["width_ratio"] = float(br["width_ratio"])
                b = build_bract(**_bkw)
                if b is not None and getattr(b, "n_verts", 0):
                    _pos = np.asarray(node["position"], np.float64)
                    _T = np.asarray(node["tangent"], np.float64)
                    _U = np.asarray(node.get("U", [1, 0, 0]), np.float64)
                    _V = np.asarray(node.get("V", [0, 0, 1]), np.float64)
                    _ba = math.radians(float(br["angle_deg"]))
                    _rad = _U * math.cos(_ba) + _V * math.sin(_ba)
                    _rn = float(np.linalg.norm(_rad))
                    _rad = _rad / _rn if _rn > 1e-9 else np.array([1.0, 0, 0])
                    _w = np.cross(_T, _rad)
                    _wn = float(np.linalg.norm(_w))
                    _w = _w / _wn if _wn > 1e-9 else np.array([0.0, 1.0, 0.0])
                    _Rb = np.stack([_w, _T, _rad], axis=1)
                    _r_node = float(node.get("radius") or 0.0)
                    b.positions = (np.asarray(b.positions, np.float64).reshape(-1, 3)
                                   @ _Rb.T + _pos + _rad * _r_node)
                    if getattr(b, "normals", None) is not None and len(b.normals):
                        b.normals = np.asarray(b.normals, np.float64) @ _Rb.T
                    parts.append(b)
            except Exception:
                pass

    for mesh, trans, _yaw in flowers:
        if mesh is None:
            continue
        _nm = OrganMesh(
            mesh.positions + np.array(trans, np.float64),
            mesh.faces, mesh.normals, mesh.albedo,
            mesh.rough, mesh.trans, mesh.sheen, mesh.spec,
            mesh.tint, mesh.thickness, kind=mesh.kind)
        _nm.uvs = getattr(mesh, "uvs", None)
        # **段表与花瓣卡必须跟着搬**（2026-12-12）：重建 OrganMesh 时只拷
        #   flower_quad/leaf_quad，`mat_ranges`（含 petal_quad 瓣段）与 `petal_quad`
        #   （含 face_mask 瓣面掩码）都丢 ⇒ 花序/整株里每朵花整朵被兜底判 stem，
        #   前端只挂顶点色，花瓣贴图与 α 裁形全消失（花朵 tab 却正常）。
        for _attr in ("flower_quad", "leaf_quad", "organ_quad", "petal_quad"):
            if hasattr(mesh, _attr):
                setattr(_nm, _attr, getattr(mesh, _attr))
        if getattr(mesh, "mat_ranges", None):
            _nm.mat_ranges = list(mesh.mat_ranges)
        parts.append(_nm)

    # **局部化**：plan 给的是茎坐标（弧长 s，绝对），装配层会把这个模板平移到
    # 着生点（`_place_mesh(q, R, station)`）。若模板自己带着绝对 y，就会**二次计入**
    # 基准（丹参实测：簇内部 480–600 再叠 +598 ⇒ 花飘到 1.08–1.20m，与主茎断开
    # 420mm，整株包围盒被撑到 1205mm ⇒ "茎变长 + 断裂"）。
    # 契约：花序模板原点 = 花序基部，y_min = 0。
    # ⚠ 必须减**完整 3D 原点**（zone_origin.position），不能只减 y：
    # 茎是弯的，节点 x/z 是绝对值（丹参 z≈22–34）。只减 y 时模板带着绝对 x/z，
    # 装配再加一次着生点 ⇒ 花簇横向整体偏 7–22mm，花在茎"旁边"而不是茎上。
    # **对齐点 = 首个承花节点（梗根的公共起点）**（2026-12-07 振东报「花梗起点悬浮」）：
    # 旧实现减 `zone_origin.position`（茎弧长 s_start 的插值点），它与首个节点差
    # 可达 17mm（umbel 实测：zone_origin z=+8.0、node0 z=-8.6）⇒ 模板原点到梗根之间
    # 空出 17mm，克隆到叶腋后梗根浮在枝条旁边。契约改为「模板原点 = 首个承花节点」，
    # 梗根就落在原点，装配时原点对着生点即贴住枝条。
    _zo = (plan.meta or {}).get("zone_origin") or {}
    _org = None
    try:
        if nodes:
            _org = [float(v) for v in nodes[0]["position"]]
    except Exception:
        _org = None
    if _org is None:
        _org = _zo.get("position")
    if _org is None:
        _ybase = float(getattr(getattr(plan, "zone", None), "s_start_mm", 0.0) or 0.0)
        _org = [0.0, _ybase, 0.0]
    _dy = np.asarray(_org, np.float64).reshape(3)
    if np.abs(_dy).max() > 1e-9:
        for _p in parts:
            _p.positions = np.asarray(_p.positions, np.float64).reshape(-1, 3) - _dy
        # placements 是 tuple：(位置三元组, 角度, node, slot)，位置在 [0]
        for _i, _pl in enumerate(placements):
            _xyz = np.asarray(_pl[0], np.float64).reshape(3) - _dy
            placements[_i] = ((tuple(float(v) for v in _xyz),) + tuple(_pl[1:]))

    _merged = merge(parts) if parts else None
    if _merged is not None:
        _merged.flower_placements = placements
        _merged._zone_origin = dict(_zo) if _zo else None
    return _merged


def build_inflorescence(build_one_flower, ip: InflorescenceParams,
                        y_base=0.0, build_one_ray=None, build_floret=None,
                        plan=None, build_pedicel=None):
    """把 N 朵花按花序类型摆好。

    Args:
        build_one_flower: callable(petal_scale, with_pedicel) -> OrganMesh
                          返回一朵花（局部坐标：基部在原点，向上为 +Y）
        build_one_ray: callable(whorl_index, scale) -> OrganMesh
                       舌状花模板（docs/114 A2）。为 None 时不生成舌状花。
        build_floret: callable(style, scale, radius_ratio, lobes, height_gain)
                      -> OrganMesh  盘花模板（docs/114 A1）。
                      为 None 时退化为普通花朵模板。
    """
    # **规则层入口**（docs/234 · T18）：给 plan 就完全按 plan 摆花，
    # 分支内不再自己算位置 —— 撒点规则只有 plan 一处事实源。
    if plan is not None:
        if str((plan.meta or {}).get("mech", {}).get("unit") or "") == "head":
            # 头状：整头是一个单元 ⇒ 位置由 plan 给（花梗顶端），
            # 头内部（盘花/舌花/总苞）仍由 capitulum 参数生长 ⇒ 回到原分支，
            # 只是 y_base 改由 plan 定（不再自带 y=0 局部原点）。
            # 头状：整株装配里花序模板是**局部坐标**（克隆后再变换），
            # 用 plan 的茎弧长 s_mm 会把头放到世界高度 1400mm 之外（实测头消失）
            _y = float(y_base)
            m = build_inflorescence(build_one_flower, ip, y_base=_y,
                                    build_one_ray=build_one_ray,
                                    build_floret=build_floret, plan=None)
            if m is not None:
                m.flower_placements = [((0.0, _y, 0.0), 0.0, 0, 0)]
            return m
        return _build_from_plan(build_one_flower, ip, plan, y_base,
                                build_floret=build_floret,
                                build_pedicel=build_pedicel)

    n = max(1, int(ip.flower_count))
    t, _tnote = normalize_infl_type(ip.inflorescence_type)
    parts = []
    flowers = []
    # **花着生位置快照**（QA/装配层用）：每朵花 (position, yaw, node, slot)，
    # 与 `flowers` 平行；不参与合并几何。
    flower_placements: list = []

    if t in ("raceme", "spike", "corymb"):
        # **轴体归属**（docs/232）：先按 `axis_body` 决定"这根轴谁来造"，再决定几何。
        L = float(ip.axis_length_mm)
        _shape = str(getattr(ip, "axis_shape", "tube") or "tube")
        _body = str(getattr(ip, "axis_body", "") or "").strip().lower()
        _ratio = float(getattr(ip, "axis_radius_ratio", 0.6) or 0.6)
        _R0 = float(ip.axis_radius_mm)
        if _body == "continuum":
            # 轴 = 茎的延续：**默认不建独立网格**（由装配层从茎梢/花梗延拓同一根管），
            # 这里只给剖面 —— 花的着生半径按该剖面走，L2 预览才画一根细脊。
            _prof_y = np.linspace(0.0, L, 16)
            _prof_r = _R0 * (1.0 - (1.0 - float(np.clip(_ratio, 0.0, 1.5)))
                             * (_prof_y / max(L, 1e-9)))
            _H = float(L)

        elif _body == "slender":
            # 细轴：独立建，但半径有硬上限（结构常数 1.2mm）——不允许"轴比茎粗"
            _prof_y = np.linspace(0.0, L, 16)
            _prof_r = np.full(len(_prof_y), min(_R0, 1.2))
            _H = float(L)
            pts = np.stack([np.zeros(len(_prof_y)), y_base + _prof_y,
                            np.zeros(len(_prof_y))], -1)

        elif _body == "none":
            # 无中心体：禾草穗/草质花序 —— 只留小花本身（轴不建，避免"光滑柱体"）
            _prof_y = np.linspace(0.0, L, 16)
            _prof_r = np.zeros_like(_prof_y)
            _H = float(L)
        else:
            # legacy / fleshy / receptacle：旧路径（fleshy 才允许绝对半径 + axis_shape）
            if _shape != "none" and _body != "receptacle":
                _prof_y, _prof_r = _axis_profile(_shape, L, _R0, n=16)
                _H = float(_prof_y[-1])        # 中心体总高（含胶囊端帽）
                pts = np.stack([np.zeros(len(_prof_y)), y_base + _prof_y,
                                np.zeros(len(_prof_y))], -1)

            else:
                _prof_y = np.linspace(0.0, L, 16)
                _prof_r = np.zeros_like(_prof_y)
                _H = float(L)
        for i in range(n):
            f = i / max(n - 1, 1)
            if t == "spike":
                yy = y_base + L * f
                flowers.append((build_one_flower(0.0, False), (0.0, yy, 0.0), 0.0))
            else:
                # **每节多花**（docs/232 §3）：per_node=1 走原螺旋互生；
                # 2 = 对生（180°），≥3 = 轮生（360°/k）；节间沿轴交替错位。
                k = max(1, int(getattr(ip, "per_node", 1) or 1))
                node = i // k
                slot = i % k
                n_nodes = max(1, (n + k - 1) // k)
                f = node / max(n_nodes - 1, 1)
                _node_twist = np.deg2rad(ip.spread_deg) * (node % 2)
                ang = (2 * np.pi * slot / k) + _node_twist if k > 1 \
                    else np.deg2rad(i * ip.spread_deg)
                if t == "corymb":
                    yy = y_base + _d("flower.coef.corymb_pedicel_base_frac") * L          # 花梗长补偿，顶端齐平
                    ped = L * (1.0 - _d("flower.coef.corymb_pedicel_falloff") * f)
                else:
                    yy = y_base + _H * f
                    ped = (_d("flower.coef.raceme_pedicel_frac") * L / max(n, 1)
                           + _d("flower.coef.raceme_pedicel_min_mm"))
                # **苞片**（docs/232）：每节 bract_per_node 枚，贴轴生于花对下方；
                # 只在每个节的第一枚花上挂，避免同节重复生成。
                _nb = int(getattr(ip, "bract_per_node", 0) or 0)
                if _nb > 0 and slot == 0 and t != "spike":
                    from .organs import build_bract
                    _bract = build_bract(y_base=yy, count=_nb, angle_deg=ip.branch_angle_deg)
                    if _bract is not None and getattr(_bract, "n_verts", 0):
                        parts.append(_bract)
                a = np.deg2rad(ip.branch_angle_deg)
                # **花从花序轴的**表面**长出**（不是从轴心）：
                #   花序轴半径 axis_radius_mm = 花梗着生的圆柱面半径
                #   ⇒ 密总状花序（风信子/丁香）才能形成"一柱花"的形态；
                #   此前花梗从轴心出发 ⇒ 簇的粗细与轴半径无关（调不动）。
                # **花着生在中心体的表面上**（按该高度的体半径）⇒
                # 胶囊体的**顶部端帽上也有花**（此前只到轴顶 ⇒ 顶部光秃）
                _r_at = _axis_radius_at(_prof_y, _prof_r, _H * f)
                dx = (_r_at + ped * np.sin(a)) * np.cos(ang)
                dz = (_r_at + ped * np.sin(a)) * np.sin(ang)
                dy = ped * np.cos(a)
                # **单花朝外**：花绕中轴各方位**径向生长**，花轴 = 花梗方向
                # （branch_angle_deg = 与中轴夹角；90° = 水平向外）。
                # 旧行为只算了方位角却从不施加 ⇒ 全部花直立朝上、彼此穿插。
                _ax = np.array([dx, dy, dz], np.float64)
                _n = float(np.linalg.norm(_ax))
                _ax = _ax / _n if _n > 1e-9 else np.array([0.0, 1.0, 0.0])
                flowers.append((_rot_mesh_to_axis(build_one_flower(ped, True), _ax),
                                (dx, yy + dy, dz), np.degrees(ang)))
                flower_placements.append(((dx, yy + dy, dz), np.degrees(ang),
                                          node, slot))

    elif t == "umbel":
        L = float(ip.axis_length_mm)
        _body = str(getattr(ip, "axis_body", "") or "").strip().lower()
        pts = np.stack([np.zeros(10),
                        np.linspace(y_base - _d("flower.coef.umbel_axis_drop_mm"),
                                    y_base, 10),
                        np.zeros(10)], -1)

        for i in range(n):
            ang = 2 * np.pi * i / n
            a = np.deg2rad(ip.branch_angle_deg)
            ped = L * _d("flower.coef.umbel_pedicel_frac")
            dx = ped * np.sin(a) * np.cos(ang)
            dz = ped * np.sin(a) * np.sin(ang)
            dy = ped * np.cos(a)
            # **梗必须朝外长，花不能平移出去**（2026-11-30 振东报「花朵悬浮」）：
            # 旧写法只把花位移到 (dx,dy,dz)，网格却仍是竖直的 ⇒ 梗垂在花底、底端悬在
            # 轴面外 ped*sin(a) 处（实测 100° 时花到茎最近 35.8 单位）。把花轴旋到
            # 分支方向后，梗底正好落回轴顶 (0,y_base,0)，花朝向也跟着向外。
            _ax = np.array([np.sin(a) * np.cos(ang), np.cos(a), np.sin(a) * np.sin(ang)])
            # 同上：梗已含在网格里（局部原点=梗底），落到轴顶即可，不能再位移 (dx,dy,dz)
            flowers.append((_rot_mesh_to_axis(build_one_flower(ped, True), _ax),
                            (0.0, y_base, 0.0), np.degrees(ang)))

    elif t == "capitulum":
        if (ip.capitulum_shape or ip.ray_floret_count > 0
                or ip.disc_floret_style or ip.involucre_rows):
            # ===== docs/114 形态轴路径（A1/A2/A3/A4）=====
            from .capitulum import (capitulum_profile, build_capitulum_base,
                                    build_disc_florets, build_ray_florets,
                                    build_involucre)
            R = float(ip.capitulum_radius_mm)
            H = ip.capitulum_dome_height_frac * R
            profile = capitulum_profile(ip.capitulum_shape, R, H)
            parts.append(build_capitulum_base(ip.capitulum_shape, R, H,
                                              y_base, ip.color_hsl))
            n_disc = int(ip.flower_count)
            if n_disc > 0 and build_one_flower is not None:
                def _floret(style, scale, radius_ratio, lobes, height_gain):
                    if build_floret is not None:
                        return build_floret(style, scale, radius_ratio,
                                           lobes, height_gain)
                    return build_one_flower(0.0, False)
                for mesh, pos, yaw in build_disc_florets(
                        _floret, n_disc, profile, R, H, y_base,
                        ip.capitulum_disc_radius_frac, ip.disc_floret_style,
                        ip.disc_floret_size_mm, ip.disc_floret_lobes,
                        tilt_base=ip.capitulum_floret_tilt_base,
                        tilt_gain=ip.capitulum_floret_tilt_gain):
                    flowers.append((mesh, (pos[0], pos[1], pos[2]), yaw))
            if ip.ray_floret_count > 0 and build_one_ray is not None:
                whorls = []
                for wi in range(max(1, int(ip.ray_whorl_count))):
                    whorls.append({
                        "count": int(ip.ray_floret_count),
                        "length": float(ip.ray_floret_length_mm),
                        "width": float(ip.ray_floret_width_mm),
                        "inset": 0.0, "z_offset": 0.0,
                        "angle_offset": wi * (np.pi / max(1, int(ip.ray_floret_count))),
                    })
                def _ray(whorl_index, scale):
                    return build_one_ray(whorl_index, scale)
                for mesh, pos, yaw in build_ray_florets(
                        _ray, whorls, profile, R, H, y_base):
                    flowers.append((mesh, (pos[0], pos[1], pos[2]), yaw))
            inv = build_involucre(ip.involucre_rows, R, H, y_base,
                                   ip.involucre_color_hsl)
            if inv is not None:
                parts.append(inv)
            # ---- 形态轴路径结束 ----
        else:
            _capitulum_legacy(build_one_flower, ip, y_base, parts, flowers, n)

    else:  # cyme 聚伞
        L = float(ip.axis_length_mm)
        # 顶花 + 两个侧枝，再递归
        flowers.append((build_one_flower(0.0, False),
                        (0.0, y_base + L, 0.0), 0.0))
        lvl = 1
        while len(flowers) < n and lvl < 5:
            nb = min(2 ** lvl, n - len(flowers))
            for k in range(nb):
                ang = np.pi * k / max(nb - 1, 1) + np.pi / 4
                ped = L * _d("flower.coef.cyme_pedicel_frac") / lvl
                dx = ped * np.cos(ang); dz = ped * np.sin(ang)
                dy = ped * _d("flower.coef.cyme_pedicel_dy_frac")
                _ax = np.array([np.cos(ang), _d("flower.coef.cyme_pedicel_dy_frac"),
                                np.sin(ang)])
                _ax = _ax / max(float(np.linalg.norm(_ax)), 1e-9)
                flowers.append((_rot_mesh_to_axis(build_one_flower(ped, True), _ax),
                                (0.0, y_base + L * (1 - _d("flower.coef.cyme_level_height_frac") * lvl), 0.0),
                                np.degrees(ang)))
            lvl += 1

    # ---------- 摆放 ----------
    # **必须复制**：build_one_flower 有缓存，会返回同一个网格对象；
    # 直接原地平移会让缓存对象被多次累加（实测高度从 63mm 变 142mm）
    for mesh, trans, yaw in flowers:
        if mesh is None:
            continue
        _nm = OrganMesh(
            mesh.positions + np.array(trans, np.float64),
            mesh.faces, mesh.normals, mesh.albedo,
            mesh.rough, mesh.trans, mesh.sheen, mesh.spec,
            mesh.tint, mesh.thickness, kind=mesh.kind)
        # 复制可选 UV 与方片附带属性（花/叶 α 卡），否则序模板合并后贴图通道丢失
        _nm.uvs = getattr(mesh, "uvs", None)
        # **段表与花瓣卡必须跟着搬**（2026-12-12）：重建 OrganMesh 时只拷
        #   flower_quad/leaf_quad，`mat_ranges`（含 petal_quad 瓣段）与 `petal_quad`
        #   （含 face_mask 瓣面掩码）都丢 ⇒ 花序/整株里每朵花整朵被兜底判 stem，
        #   前端只挂顶点色，花瓣贴图与 α 裁形全消失（花朵 tab 却正常）。
        for _attr in ("flower_quad", "leaf_quad", "organ_quad", "petal_quad"):
            if hasattr(mesh, _attr):
                setattr(_nm, _attr, getattr(mesh, _attr))
        if getattr(mesh, "mat_ranges", None):
            _nm.mat_ranges = list(mesh.mat_ranges)
        parts.append(_nm)

    _merged = merge(parts) if parts else None
    if _merged is not None:
        _merged.flower_placements = flower_placements
    return _merged


# 机制变量对"任何有轴的花序"都成立：用这个标记，而不是把 17 个类型逐个写一遍。
_ALL_AXIAL = "*"

# 逐类型适用性矩阵（与 `build_inflorescence` 六分支一一对应；docs/114 四轴、
# docs/136 中心体）。值 = (适用类型集合 或 _ALL_AXIAL, 不适用原因)。
_INFL_MATRIX = {
    "axis_length_mm": ({"raceme", "spike", "corymb", "umbel", "cyme"},
                       "该类型不建花序轴/花梗长"),
    "axis_radius_mm": ({"raceme", "spike", "corymb", "umbel"},
                       "该类型无中心体圆柱面"),
    "axis_shape": ({"raceme", "spike", "corymb"},
                   "中心体形态仅总状/穗状/伞房适用"),
    "branch_angle_deg": ({"raceme", "corymb", "umbel"},
                         "该类型花梗不按张角放射"),
    "spread_deg": ({"raceme", "corymb", "spadix"},
                   "该类型不按螺旋方位角排布"),
    "capitulum_radius_mm": ({"capitulum"}, "仅头状花序适用"),
    "capitulum_dome_height_frac": ({"capitulum"}, "仅头状花序适用"),
    "capitulum_shape": ({"capitulum"}, "仅头状花序适用"),
    "capitulum_disc_radius_frac": ({"capitulum"}, "仅头状花序新形态轴路径适用"),
    "capitulum_floret_tilt_base": ({"capitulum"}, "仅头状花序盘花倾角适用"),
    "capitulum_floret_tilt_gain": ({"capitulum"}, "仅头状花序盘花倾角适用"),
    "disc_floret_style": ({"capitulum"}, "仅头状花序盘花适用"),
    "disc_floret_size_mm": ({"capitulum"}, "仅头状花序盘花适用"),
    "disc_floret_lobes": ({"capitulum"}, "仅头状花序盘花适用"),
    "ray_floret_count": ({"capitulum"}, "仅头状花序舌状花适用"),
    "ray_whorl_count": ({"capitulum"}, "仅头状花序舌状花适用"),
    "ray_floret_length_mm": ({"capitulum"}, "仅头状花序舌状花适用"),
    "ray_floret_width_mm": ({"capitulum"}, "仅头状花序舌状花适用"),
    # ---- 机制变量（docs/234 §3）：与"美术键"不同，它们是花序的**结构词表**，
    # 对任何有轴的花序都成立（顶生单花除外），所以用 _ALL_AXIAL 标记，
    # 不再逐类型硬编码集合，避免词表加了类型而矩阵漏改。
    "axis_body": (_ALL_AXIAL, "顶生单花无花序轴"),
    "axis_pattern": (_ALL_AXIAL, "顶生单花无花序轴"),
    "per_node": (_ALL_AXIAL, "顶生单花无花序轴"),
    "bract_per_node": (_ALL_AXIAL, "顶生单花无花序轴"),
    "pedicel": (_ALL_AXIAL, "顶生单花无花序轴"),
    "open_order": (_ALL_AXIAL, "顶生单花无花序轴"),
}


def applicable_infl_params(ip, flower_mode="terminal") -> dict:
    """花序参数的**适用条件** —— 单一事实源（检查器与 web 面板共用）。

    · **顶生单花**（`flower_mode=terminal`）：植株走"顶生单花"通道，非头状花序的
      轴/排列参数没有作用对象；
    · **头状花序**（`inflorescence_type=capitulum`）：docs/116 花茎段路径允许
      terminal + capitulum（echinacea 即此组合），故 capitulum 组不被 terminal 判死；
    · 其余键按 `_INFL_MATRIX` 的逐类型集合判定。
    """
    terminal = str(flower_mode) == "terminal"
    itype, _ = normalize_infl_type(getattr(ip, "inflorescence_type", ""))
    out = {}
    # 常驻：类型 + 花数 + 花序/花托颜色
    for k in ("inflorescence_type", "flower_count", "color_hsl"):
        out[k] = (not terminal or itype == "capitulum",
                  "顶生单花不建花序" if terminal else "常驻")
    for k, (types, why) in _INFL_MATRIX.items():
        _has_axis = itype != "inflorescence_solitary" if isinstance(types, str) \
            else itype in types
        ok = _has_axis and (not terminal or itype == "capitulum")
        _t_ok = itype != "inflorescence_solitary" if isinstance(types, str) else (itype in types)
        out[k] = (ok, why if not _t_ok else
                  ("顶生单花不建花序" if terminal else "适用"))
    return out
