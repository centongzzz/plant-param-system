"""花序规则层（docs/234 §4.2）——**只出布局数据，不出网格**。

花序在植物学上是"专门承托花的变态枝系统"：轴、梗、花柄都是茎，苞片是叶，
只有花托往上才是花。所以这一层不造任何几何，只把"花长在茎的哪些点、什么角度、
多长的梗、配几枚苞片"算成一份 `FloralPlan`，交给装配层去长。

设计约束（docs/234 §4.2）:
  1. 点位必须来自 host station 或 `spine_key_points` 采样点，不许另起局部坐标系；
  2. 每个 slot 带 node_index + slot 可回溯；
  3. total_flowers == Σ len(slots)；
  4. zone.consumes_mm 必须由 stem 兑现（主茎造到 L_veg + consumes）。

机制全部从数据层读（schemas/enums/inflorescence_type.json 的 structure 块 +
schemas/_param_defaults.json），代码里不写默认数值。
"""
from __future__ import annotations

import json, math, os
from dataclasses import dataclass, field, asdict
from typing import Any

import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_CACHE: dict[str, Any] = {}


# ---------------------------------------------------------------- 数据层读取

def _load_json(rel: str):
    p = os.path.join(_ROOT, rel)
    key = "json:" + rel
    if key not in _CACHE:
        with open(p, encoding="utf-8") as f:
            _CACHE[key] = json.load(f)
    return _CACHE[key]


def coef(key: str):
    """数据层系数（`schemas/_param_defaults.json`）。缺失即报错，不猜默认值。"""
    d = _load_json("schemas/_param_defaults.json")
    if key not in d:
        raise KeyError(f"[plan] 数据层缺系数 {key}")
    return d[key]


def profile(canonical: str) -> dict:
    """花序类型的机制档案（structure 块）。"""
    e = _load_json("schemas/enums/inflorescence_type.json")
    for v in e["values"]:
        if v["value"] == canonical or v["value"] == "inflorescence_" + canonical:
            return dict(v.get("structure") or {})
    # 别名缺失时退一步：按 inflorescence_ 前缀补
    raise KeyError(f"[plan] 词表无此花序类型: {canonical}")


MECH_KEYS = ("branching", "axis_pattern", "per_node", "pedicel", "axis_body", "open_order", "unit")

# 词表登记但引擎尚未实现的类型（D5：显式报错，不许降级）
_UNIMPLEMENTED_TYPES = {"hollow"}


# ---------------------------------------------------------------- 数据类

@dataclass
class Bract:
    kind: str            # bract / bracteole / involucre / spathe / glume
    angle_deg: float
    length_mm: float
    width_ratio: float
    position: str        # subtend / involucre / sheathe


@dataclass
class Slot:
    slot: int
    angle_deg: float
    pedicel_mm: float
    pedicel_r_mm: float
    tilt_deg: float
    scale: float
    open_rank: int
    children: Any = None   # 复花序子轴（一层，自身不再递归）
    # **撒点偏移**（2026-12-07 振东）：相对 node 轴心的 3D 偏移 (mm)。
    # 茎上团簇（axis_body=compressed）用它把 n 朵花的梗根撒在半径 `cluster_spread_mm`
    # 的圆盘里 —— 一簇花共用一个簇根，但每朵花有自己的落点，梗不再穿成一束。
    # None/零向量 = 落在轴心（轴上开花一律如此）。
    offset: Any = None


@dataclass
class Node:
    node_index: int
    u: float
    s_mm: float
    position: list
    tangent: list
    U: list
    V: list
    radius: float
    open_rank: int
    bracts: list
    slots: list


@dataclass
class Zone:
    mode: str
    u_start: float
    u_end: float
    s_start_mm: float
    s_end_mm: float
    peduncle_mm: float
    consumes_mm: float
    order: int = 0


@dataclass
class FloralPlan:
    zone: Zone
    nodes: list
    meta: dict = field(default_factory=dict)

    # --- 派生 ---
    @property
    def total_flowers(self) -> int:
        # 挂了子轴的 slot 本身不是花（它是"这条侧枝"，花在子轴节点上）；
        # 头状花序整个头是**一个**单元，花数 = 盘花/舌花的朵数（unit.head.disc_count）
        n = 0
        for nd in self.nodes:
            for sl in nd.slots:
                ch = sl.children
                if isinstance(ch, dict):
                    if "head" in ch:
                        n += int(ch["head"].get("disc_count") or 0)
                    else:
                        n += sum(len(c.get("slots") or []) for c in (ch.get("nodes") or []))
                else:
                    n += 1
        return n

    def to_dict(self) -> dict:
        d = asdict(self)
        d["meta"]["total_flowers"] = self.total_flowers
        return d

    def dumps(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- 轴线采样

def _arc_table(spine: list) -> dict:
    pos = np.array([p["position"] for p in spine], float)
    tan = np.array([p["tangent"] for p in spine], float)
    U = np.array([p["U"] for p in spine], float)
    V = np.array([p["V"] for p in spine], float)
    rad = np.array([float(p["radius"]) for p in spine], float)
    seg = np.linalg.norm(np.diff(pos, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    return {"pos": pos, "tan": tan, "U": U, "V": V, "rad": rad,
            "s": s, "u": np.array([float(p["u"]) for p in spine], float),
            "total": float(s[-1]) if len(s) else 0.0}


def _sample_at(tb: dict, s_mm: float) -> dict:
    """按弧长取点位；超出末端沿末段切线线性外推（不新建坐标系）。"""
    s, pos, tan, U, V, rad, u = tb["s"], tb["pos"], tb["tan"], tb["U"], tb["V"], tb["rad"], tb["u"]
    if len(s) == 0:
        raise ValueError("[plan] 脊柱为空")
    if s_mm <= s[-1]:
        i = int(np.searchsorted(s, s_mm, side="right") - 1)
        i = max(0, min(i, len(s) - 2)) if len(s) > 1 else 0
        if len(s) == 1:
            return {"position": pos[0], "tangent": tan[0], "U": U[0], "V": V[0],
                    "radius": rad[0], "u": float(u[0])}
        w = (s_mm - s[i]) / max(s[i + 1] - s[i], 1e-9)
        return {"position": pos[i] * (1 - w) + pos[i + 1] * w,
                "tangent": _unit(tan[i] * (1 - w) + tan[i + 1] * w),
                "U": _unit(U[i] * (1 - w) + U[i + 1] * w),
                "V": _unit(V[i] * (1 - w) + V[i + 1] * w),
                "radius": float(rad[i] * (1 - w) + rad[i + 1] * w),
                "u": float(u[i]) + (float(u[i + 1]) - float(u[i])) * w}
    ds = s_mm - s[-1]
    return {"position": pos[-1] + tan[-1] * ds, "tangent": tan[-1].copy(),
            "U": U[-1].copy(), "V": V[-1].copy(), "radius": float(rad[-1]),
            "u": float(u[-1]) + ds / max(tb["total"], 1e-9)}


def _unit(v):
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-12 else v


# ---------------------------------------------------------------- 机制求解

def _resolve_mech(ip, prof: dict) -> dict:
    """机制 = 档案默认值 + 参数覆盖。未知值直接报错（不许静默降级）。"""
    m = {k: prof.get(k) for k in MECH_KEYS}
    if m["branching"] is None:
        raise KeyError("[plan] 档案缺 branching")
    if m["axis_pattern"] is None:
        raise KeyError("[plan] 档案缺 axis_pattern")
    if m["pedicel"] is None:
        raise KeyError("[plan] 档案缺 pedicel")
    if m["axis_body"] is None:
        raise KeyError("[plan] 档案缺 axis_body")
    m["open_order"] = m.get("open_order") or "acropetal"
    m["unit"] = m.get("unit") or "flower"

    # per_node：参数 > 档案；档案可能是区间列表（verticillaster 的 [2,6]）
    pn = getattr(ip, "per_node", None)
    arch_pn = m.get("per_node")
    if isinstance(arch_pn, (list, tuple)):
        if pn is None or int(pn) == 1:
            pn = int(min(arch_pn))
    m["per_node"] = "all" if arch_pn == "all" else max(1, int(pn if pn is not None else (arch_pn or 1)))

    # 参数可覆盖的四个机制：空串 = 跟随档案
    for k in ("axis_body", "pedicel", "axis_pattern", "open_order"):
        v = str(getattr(ip, k, "") or "").strip().lower()
        if v:
            m[k] = v
    return m


def fleshy_radius(t: float, r0: float) -> float:
    """肉穗轴（spadix）半径剖面：基部略收、中上段最粗、顶端圆头。

    轴体半径属于**轴体机制**，由规则层算。若沿用茎半径撒点，
    花会全部落在膨大体内侧（肉穗上看不见花）。
    """
    t = min(max(float(t), 0.0), 1.0)
    base = float(coef("infl.fleshy_base_taper"))
    apex = float(coef("infl.fleshy_apex_taper"))
    rnd = float(coef("infl.fleshy_round_from"))
    body = r0 * (base + (1.0 - base) * min(1.0, t / max(rnd, 1e-6)))
    body *= 1.0 - apex * (t ** 3)
    if t > rnd:
        k = (t - rnd) / max(1.0 - rnd, 1e-6)
        body *= float(math.sqrt(max(0.0, 1.0 - k * k)))
    return max(body, 1e-6)


def fleshy_profile(r0: float, n=None) -> list:
    """[t, r] 采样表，给几何层照着建网格（单一事实源）。"""
    n = int(n or coef("infl.fleshy_profile_samples"))
    return [[round(i / max(n - 1, 1), 4), round(fleshy_radius(i / max(n - 1, 1), r0), 4)]
            for i in range(n)]


def _pedicel_mm(tier: str, rank: int, n: int, radius: float) -> float:
    if tier == "sessile":
        return 0.0
    if tier == "short":
        return float(coef("flower.coef.pedicel_short_mm"))
    if tier == "immersed":
        return float(coef("flower.coef.pedicel_immersed_frac")) * radius
    if tier in ("pedicellate_unequal", "unequal"):
        base = float(coef("flower.coef.pedicel_unequal_base_mm"))
        fall = float(coef("flower.coef.pedicel_unequal_falloff"))
        # 下长上短：伞房/聚伞的经典剖面
        return base * (1.0 - fall * (rank / max(n - 1, 1)))
    if tier in ("pedicellate_equal", "equal"):
        # 等长梗（伞形）：不按 rank 递减，固定 pedicellate 档长度
        return float(coef("flower.coef.pedicel_pedicellate_mm"))
    return float(coef("flower.coef.pedicel_pedicellate_mm"))


def _node_angle(i: int, pattern: str, spread_deg: float, per_node: int) -> float:
    """节点（一级承花站）的基准方位角（度，绕主轴，从 U 轴起算）。

    五态口径对齐叶序表 `engine/leaf/phyllotaxy.py::_station_azimuths`：
      * ``spiral`` / ``alternate`` —— 螺旋 / 互生：相邻节按发散角 ``spread_deg``
        递推（黄金角），方位绕轴满布；互生不是二列。
      * ``distichous`` —— 二列：奇偶节相对 180°，严格两列。
      * ``opposite`` —— 对生：节点层固定方位，同节成对（0/180）由 slot 环内
        循环 ``k·360/per_node`` 给，节点层不再叠翻转。
      * ``whorled`` —— 轮生：同节环内均分 360/n，相邻轮沿轴错位半环。
    """
    if pattern in ("spiral", "alternate"):
        return (i * spread_deg) % 360.0
    if pattern == "distichous":
        return (i * 180.0) % 360.0
    if pattern == "opposite":
        return 0.0
    if pattern == "whorled":
        return (i * (360.0 / max(per_node, 1))) % 360.0
    raise ValueError(f"[plan] 未知 axis_pattern: {pattern}")


def _open_rank(i: int, n: int, order: str) -> int:
    if order == "acropetal":
        return i
    if order == "basipetal":
        return n - 1 - i
    if order == "centripetal":
        # 向心：中心先开 ⇒ 距中心的环数即排序号
        return int(round(abs(i - (n - 1) / 2.0)))
    raise ValueError(f"[plan] 未知 open_order: {order}")


def _bract_role(prof: dict, tier: str) -> tuple[str, str]:
    """(kind, position)。苞片归属叶，这里只给规格。"""
    bp = prof.get("bract_position") or "subtend"
    if tp_is_spadix(prof):
        return "spathe", "sheathe"
    if bp == "involucre":
        return "involucre", "involucre"
    return "bract", "subtend"


def tp_is_spadix(prof: dict) -> bool:
    return str(prof.get("axis_body")) == "fleshy"


def _build_compound(tb: dict, ip, mech: dict, prof: dict, s_start: float, s_end: float,
                   n_flowers: int, bract_kind: str, bract_pos: str,
                   bract_len: float, bract_wr: float, n_bract: int) -> tuple:
    """复花序（panicle）：主轴挂一级侧枝，侧枝自己再长花。

    规则全部来自数据层：
      infl.branch_spacing_mm        侧枝间距（主轴节点间隔）
      infl.child_axis_frac          侧枝长度 = 该系数 × 花序轴向长度（自下而上递减）
      infl.child_radius_frac_start  侧枝起端半径 = 系数 × 主轴局部半径
      infl.child_radius_frac_end    侧枝末端半径
    花数用 divmod 精确分配（P1 守恒不受影响）。
    """
    span = max(s_end - s_start, 1e-6)
    per_node = mech["per_node"]
    spacing = float(coef("infl.branch_spacing_mm"))
    n_branch = int(max(1, min(n_flowers, round(span / max(spacing, 1e-6)))))
    base, rem = divmod(n_flowers, n_branch)
    counts = [base + (1 if i < rem else 0) for i in range(n_branch)]

    frac = float(coef("infl.child_axis_frac"))
    r0f = float(coef("infl.child_radius_frac_start"))
    r1f = float(coef("infl.child_radius_frac_end"))

    nodes = []
    for i in range(n_branch):
        s_mm = s_start + span * ((i + 0.5) / n_branch)
        pt = _sample_at(tb, s_mm)
        rank = _open_rank(i, n_branch, mech["open_order"])
        ang0 = _node_angle(i, mech["axis_pattern"], float(ip.spread_deg), max(per_node, 1))
        radius = max(float(pt["radius"]), 1e-4)
        U, V, T = _unit(pt["U"]), _unit(pt["V"]), _unit(pt["tangent"])

        bracts = []
        for b in range(n_bract):
            b_ang = (ang0 + (0.0 if n_bract == 1 else b * (360.0 / n_bract))) % 360.0
            bracts.append(Bract(kind=bract_kind, angle_deg=_r4(b_ang),
                                length_mm=_r4(bract_len), width_ratio=_r4(bract_wr),
                                position=bract_pos))

        # 侧枝方向：局部切向按 branch_angle 下压 + 方位角绕轴
        tilt = math.radians(float(ip.branch_angle_deg))
        radial = U * math.cos(math.radians(ang0)) + V * math.sin(math.radians(ang0))
        direction = _unit(T * math.cos(tilt) + radial * math.sin(tilt))

        # 下长上短：底枝最长，顶枝最短（圆锥形轮廓）
        taper = 1.0 - float(coef("infl.branch_taper")) * (i / max(n_branch - 1, 1))
        child_len = frac * span * taper
        total_i = int(counts[i])
        n_child_nodes = max(1, int(math.ceil(total_i / max(per_node, 1))))
        c_r0 = radius * r0f
        c_r1 = radius * r1f

        child_nodes = []
        for j in range(n_child_nodes):
            t = (j + 0.5) / n_child_nodes
            cpos = pt["position"] + direction * (child_len * t)
            c_radius = max(c_r0 + (c_r1 - c_r0) * t, 1e-4)
            c_rank = _open_rank(j, n_child_nodes, mech["open_order"])
            k_here = min(per_node, total_i - j * per_node) if per_node != "all" else total_i
            slots_c = []
            for k in range(max(int(k_here), 0)):
                ang = (ang0 + (k * 360.0 / max(per_node, 1))) % 360.0
                slots_c.append(Slot(
                    slot=k, angle_deg=_r4(ang),
                    pedicel_mm=_r4(_pedicel_mm(mech["pedicel"], c_rank, n_child_nodes, c_radius)),
                    pedicel_r_mm=_r4(c_radius * float(coef("infl.pedicel_radius_frac"))),
                    tilt_deg=_r4(float(ip.branch_angle_deg)),
                    scale=1.0, open_rank=int(c_rank),
                ))
            child_nodes.append({
                "node_index": j, "u": _r4(pt["u"]),
                "s_mm": _r4(s_mm + child_len * t),
                "position": [_r4(v) for v in cpos],
                "tangent": [_r4(v) for v in direction],
                "radius": _r4(c_radius),
                "open_rank": int(c_rank),
                "bracts": [],
                "slots": [asdict(x) for x in slots_c],
            })

        # 主轴节点自身不挂花，一个 slot 承载整条侧枝
        owner = Slot(slot=0, angle_deg=_r4(ang0), pedicel_mm=0.0,
                     pedicel_r_mm=_r4(radius), tilt_deg=_r4(float(ip.branch_angle_deg)),
                     scale=1.0, open_rank=int(rank),
                     children={"length_mm": _r4(child_len),
                               "angle_deg": _r4(ang0),
                               "direction": [_r4(v) for v in direction],
                               "radius_start_mm": _r4(c_r0),
                               "radius_end_mm": _r4(c_r1),
                               "nodes": child_nodes})

        nodes.append(Node(node_index=i, u=_r4(pt["u"]), s_mm=_r4(s_mm),
                          position=[_r4(v) for v in pt["position"]],
                          tangent=[_r4(v) for v in T],
                          U=[_r4(v) for v in U], V=[_r4(v) for v in V],
                          radius=_r4(radius), open_rank=int(rank),
                          bracts=bracts, slots=[owner]))

    return nodes, {"n_branches": n_branch, "slots_per_node": 1}


def _build_cyme(tb, ip, mech, s_start, s_end, n_flowers):
    """聚伞（合轴）：顶花先开，两侧对生侧枝替代主轴再顶花（docs/234 §5）。

    一层 children：顶花 1 朵，剩余花分到左右两侧枝；侧枝内部按总状排花，
    第二层二叉递归仍登记缺口（docs/234 §16.6 缺口 1）。花数 divmod 守恒。
    """
    span = max(s_end - s_start, 1e-6)
    pt = _sample_at(tb, s_end)
    r = max(float(pt["radius"]), 1e-4)
    T = _unit(pt["tangent"])
    U, V = _unit(pt["U"]), _unit(pt["V"])
    tilt = math.radians(float(ip.branch_angle_deg))
    per_node = max(int(mech["per_node"]), 1)

    top_rank = _open_rank(0, n_flowers, mech["open_order"])
    top_ped = _pedicel_mm(mech["pedicel"], top_rank, n_flowers, r)
    # 顶花是终端直立花，方位角无意义；取 90° 仅占位，避开两侧枝 0°/180°（P4 去重）。
    top_slot = Slot(
        slot=0, angle_deg=90.0, pedicel_mm=_r4(top_ped),
        pedicel_r_mm=_r4(r * float(coef("infl.pedicel_radius_frac"))),
        tilt_deg=_r4(float(ip.branch_angle_deg)), scale=1.0, open_rank=int(top_rank))

    rest = max(n_flowers - 1, 0)
    n_branch = 2 if rest > 0 else 0
    per = int(math.ceil(rest / 2)) if n_branch else 0
    counts = [per, rest - per] if n_branch else []

    frac = float(coef("flower.coef.cyme_pedicel_frac"))
    r0f = float(coef("infl.child_radius_frac_start"))
    r1f = float(coef("infl.child_radius_frac_end"))
    child_len = frac * span

    owner_slots = [top_slot]
    for bi in range(n_branch):
        ang0 = bi * 180.0
        radial = U * math.cos(math.radians(ang0)) + V * math.sin(math.radians(ang0))
        direction = _unit(T * math.cos(tilt) + radial * math.sin(tilt))
        c_r0 = r * r0f
        c_r1 = r * r1f
        total_i = int(counts[bi])
        n_child = max(1, int(math.ceil(total_i / per_node)))
        child_nodes = []
        for j in range(n_child):
            t = (j + 0.5) / n_child
            cpos = pt["position"] + direction * (child_len * t)
            c_radius = max(c_r0 + (c_r1 - c_r0) * t, 1e-4)
            c_rank = _open_rank(j, n_child, mech["open_order"])
            k_here = min(per_node, total_i - j * per_node)
            slots_c = []
            for k in range(max(int(k_here), 0)):
                ang = (ang0 + (k * 360.0 / per_node)) % 360.0
                slots_c.append(Slot(
                    slot=k, angle_deg=_r4(ang),
                    pedicel_mm=_r4(_pedicel_mm(mech["pedicel"], c_rank, n_child, c_radius)),
                    pedicel_r_mm=_r4(c_radius * float(coef("infl.pedicel_radius_frac"))),
                    tilt_deg=_r4(float(ip.branch_angle_deg)), scale=1.0,
                    open_rank=int(c_rank)))
            child_nodes.append({
                "node_index": j, "u": _r4(pt["u"]),
                "s_mm": _r4(s_end + child_len * t),
                "position": [_r4(v) for v in cpos],
                "tangent": [_r4(v) for v in direction],
                "radius": _r4(c_radius), "open_rank": int(c_rank),
                "bracts": [], "slots": [asdict(x) for x in slots_c]})
        owner = Slot(
            slot=bi + 1, angle_deg=_r4(ang0), pedicel_mm=0.0,
            pedicel_r_mm=_r4(r), tilt_deg=_r4(float(ip.branch_angle_deg)),
            scale=1.0, open_rank=int(top_rank),
            children={"length_mm": _r4(child_len), "angle_deg": _r4(ang0),
                      "direction": [_r4(v) for v in direction],
                      "radius_start_mm": _r4(c_r0), "radius_end_mm": _r4(c_r1),
                      "nodes": child_nodes})
        owner_slots.append(owner)

    cyme_node = Node(
        node_index=0, u=_r4(pt["u"]), s_mm=_r4(s_end),
        position=[_r4(v) for v in pt["position"]], tangent=[_r4(v) for v in T],
        U=[_r4(v) for v in U], V=[_r4(v) for v in V], radius=_r4(r),
        open_rank=int(top_rank), bracts=[], slots=owner_slots)
    return [cyme_node], {"n_branches": n_branch, "slots_per_node": per_node}


# ---------------------------------------------------------------- 主入口

def plan_inflorescence(ip, sp=None, spine: list | None = None, mode: str = "terminal",
                       n_spine: int = 72) -> FloralPlan:
    """把花序参数算成布局。不产生任何网格。

    参数
    ----
    ip    : InflorescenceParams（含 type / flower_count / axis_length_mm / per_node / bract_per_node ...）
    sp    : StemParams（给 spine 时才需要）
    spine : `spine_key_points()` 的输出；不给就用 sp 现算
    mode  : zone 模式（terminal 为 P1 唯一验证项）
    """
    from engine.flower.inflorescence import normalize_infl_type

    raw = str(getattr(ip, "inflorescence_type_raw", "") or ip.inflorescence_type or "").strip().lower()
    # D5：词表里存在但引擎未实现的类型，必须在**归一化之前**拦下，
    # 否则 panicle 会被 normalize 悄悄换成 raceme，看起来"通过"（评审 §14 A1 同源问题）
    if raw in _UNIMPLEMENTED_TYPES:
        raise NotImplementedError(
            f"[plan] 未实现花序类型 {raw}（需 slot.children 一层子轴，T11a）"
        )
    # 词表里就有这个类型 ⇒ 直接用它的档案（panicle 必须走复花序，不能被归一成 raceme）
    try:
        prof = profile(raw)
        canon, note = raw, ""
    except KeyError:
        canon, note = normalize_infl_type(raw or "raceme")
        prof = profile(canon)
    mech = _resolve_mech(ip, prof)

    degraded = ""
    if mech["branching"] == "racemose_compound" and not prof.get("child_axis"):
        raise NotImplementedError(
            "[plan] 复花序缺 child_axis 档案，需要 slot.children 一层子轴（T11a）"
        )
    if mech["unit"] == "head" and canon != "capitulum":
        raise NotImplementedError(f"[plan] unit=head 只对 capitulum 开放，收到 {canon}")

    if spine is None:
        if sp is None:
            raise ValueError("[plan] 缺 spine 或缺 sp")
        from engine.stem.hosts import spine_key_points
        spine = spine_key_points(sp, int(n_spine))

    tb = _arc_table(spine)
    H = tb["total"]
    consumes = float(ip.axis_length_mm)
    if consumes <= 1e-9 and int(ip.flower_count) > 1:
        raise ValueError("[plan] axis_length_mm=0 但 flower_count>1：花无处可放")

    s_end = H + max(0.0, consumes - H)
    s_start = max(0.0, s_end - max(consumes, 0.0))
    # u 的口径必须跟脊柱一致：脊柱的 u 是按标称长度归一化的，不等于 s/H，
    # 所以这里从 arc table 插值取 u（芒果实测 s/H 与 u 差 30 倍，按占比算会张冠李戴）
    u_start = float(_sample_at(tb, s_start)["u"])
    u_end = float(_sample_at(tb, s_end)["u"])
    # **花序基部原点**（3D，不是只有 y）：模板要局部化到这一点，装配层再按同一
    # 原点摆放。丹参实测只减 y ⇒ 花簇整体横向偏 6.5–7.5mm（花在茎旁边，看着悬空）。
    _o = _sample_at(tb, s_start)
    origin_pos = [float(v) for v in _o["position"]]
    origin_tan = [float(v) for v in _o["tangent"]]
    origin_u = [float(v) for v in _o["U"]]
    _zone_origin = {"position": origin_pos, "tangent": origin_tan, "U": origin_u}

    n_flowers = int(ip.flower_count)
    per_node = mech["per_node"]

    unit = mech["unit"]
    bract_kind, bract_pos = _bract_role(prof, mech["pedicel"])
    bract_len = float(coef("flower.coef.bract_length_mm"))
    bract_wr = float(coef("flower.coef.bract_width_ratio"))
    n_bract = int(getattr(ip, "bract_per_node", 0) or 0)
    if bract_kind == "spathe":
        n_bract = 1
    elif bract_kind == "involucre":
        n_bract = max(n_bract, 1)

    if unit == "head":
        # 头状花序：花头是**一个**单元，落在花梗顶端。plan 只出 1 槽，
        # 头内部（盘花/舌花/总苞）属于"单元生长"，由几何层按 capitulum 参数长。
        head_y = s_end
        pt = _sample_at(tb, head_y)
        r = max(float(pt["radius"]), 1e-4)
        bracts_h = []
        for b in range(max(1, n_bract)):
            bracts_h.append(Bract(kind="involucre",
                                  angle_deg=_r4(b * (360.0 / max(1, n_bract))),
                                  length_mm=_r4(bract_len * 0.5),
                                  width_ratio=_r4(bract_wr), position="involucre"))
        head_slot = Slot(slot=0, angle_deg=0.0, pedicel_mm=0.0, pedicel_r_mm=_r4(r),
                         tilt_deg=0.0, scale=1.0, open_rank=0,
                         children={"head": {
                             "radius_mm": float(getattr(ip, "capitulum_radius_mm", 0.0) or 0.0),
                             "disc_count": int(n_flowers),
                             "ray_count": int(getattr(ip, "ray_floret_count", 0) or 0),
                             "shape": str(getattr(ip, "capitulum_shape", "") or ""),
                         }})
        head_node = Node(node_index=0, u=_r4(pt["u"]), s_mm=_r4(head_y),
                         position=[_r4(v) for v in pt["position"]],
                         tangent=[_r4(v) for v in _unit(pt["tangent"])],
                         U=[_r4(v) for v in _unit(pt["U"])],
                         V=[_r4(v) for v in _unit(pt["V"])],
                         radius=_r4(r), open_rank=0,
                         bracts=bracts_h, slots=[head_slot])
        return FloralPlan(
            zone=Zone(mode=str(mode), u_start=_r4(u_start), u_end=_r4(u_end),
                      s_start_mm=_r4(s_start), s_end_mm=_r4(s_end),
                      peduncle_mm=0.0, consumes_mm=_r4(consumes)),
            nodes=[head_node],
            meta={"type": canon, "unit": "head", "degraded_from": degraded or None,
                  "mech": {k: mech[k] for k in MECH_KEYS}, "stem_length_mm": _r4(H),
                  "zone_origin": _zone_origin,
                  "zone_extrapolated_mm": _r4(max(0.0, consumes - H)),
                  "n_nodes": 1, "slots_per_node": 1, "n_units": 1},
        )

    if str(mech["axis_body"]) == "compressed":
        # 伞形花序：节间短缩，花梗从主轴顶端同一点放射；等长梗，端点排在上半球
        # 伞面——中心梗近直立，外缘梗斜展。仰角按等面积环带分层（余弦从顶角 1
        # 线性到外缘 cos(tilt_max)），方位绕轴均分（docs/234 §5）。
        pt = _sample_at(tb, s_end)
        r = max(float(pt["radius"]), 1e-4)
        ped_len = max(float(ip.axis_length_mm)
                      * float(coef("flower.coef.umbel_pedicel_frac")), 1e-4)
        tilt_max = math.radians(float(ip.branch_angle_deg))
        cos_max = math.cos(tilt_max)
        # **茎上团簇撒点**（2026-12-07 振东）：一簇 n 朵花共用一个簇根（node = 茎面点），
        # 但每朵花的梗根落在半径 `spread` 的圆盘里 —— 一簇看起来是一束，不是一根针尖。
        # 等面积递进（内密外疏）+ 方位均分，`sqrt` 让点密度在圆盘内均匀。
        # spread=0 ⇒ 全部回到轴心（旧行为）。
        spread = max(0.0, float(getattr(ip, "cluster_spread_mm", 0.0) or 0.0))
        _U = np.asarray(pt["U"], np.float64)
        _V = np.asarray(pt["V"], np.float64)
        slots = []
        for k in range(n_flowers):
            ang = (k * 360.0 / max(n_flowers, 1)) % 360.0
            t = (k + 0.5) / max(n_flowers, 1)
            cos_t = 1.0 - t * (1.0 - cos_max)
            tilt = math.degrees(math.acos(max(-1.0, min(1.0, cos_t))))
            rank = _open_rank(k, n_flowers, mech["open_order"])
            _off = None
            if spread > 1e-9:
                _or = spread * math.sqrt((k + 0.5) / max(n_flowers, 1))
                _oa = math.radians(ang)
                _ov = (_U * math.cos(_oa) + _V * math.sin(_oa)) * _or
                _off = [_r4(v) for v in _ov]
            slots.append(Slot(
                slot=k, angle_deg=_r4(ang),
                pedicel_mm=_r4(ped_len),
                pedicel_r_mm=_r4(r * float(coef("infl.pedicel_radius_frac"))),
                tilt_deg=_r4(tilt), scale=1.0, open_rank=int(rank),
                offset=_off,
            ))
        comp_node = Node(node_index=0, u=_r4(pt["u"]), s_mm=_r4(s_end),
                         position=[_r4(v) for v in pt["position"]],
                         tangent=[_r4(v) for v in _unit(pt["tangent"])],
                         U=[_r4(v) for v in _unit(pt["U"])],
                         V=[_r4(v) for v in _unit(pt["V"])],
                         radius=_r4(r), open_rank=0, bracts=[], slots=slots)
        return FloralPlan(
            zone=Zone(mode=str(mode), u_start=_r4(u_start), u_end=_r4(u_end),
                      s_start_mm=_r4(s_start), s_end_mm=_r4(s_end),
                      peduncle_mm=0.0, consumes_mm=_r4(consumes)),
            nodes=[comp_node],
            meta={"type": canon, "body": "compressed", "degraded_from": degraded or None,
                  "mech": {k: mech[k] for k in MECH_KEYS}, "stem_length_mm": _r4(H),
                  "zone_origin": _zone_origin,
                  "zone_extrapolated_mm": _r4(max(0.0, consumes - H)),
                  "n_nodes": 1, "slots_per_node": n_flowers, "unit": unit},
        )

    if bool(prof.get("child_axis")) or mech["branching"] == "racemose_compound":
        # 复花序的每根侧枝都由一枚苞片承托（植物学上侧枝=腋生枝，必有苞片）
        n_bract = max(n_bract, 1)
        nodes, cinfo = _build_compound(tb, ip, mech, prof, s_start, s_end, n_flowers,
                                       bract_kind, bract_pos, bract_len, bract_wr, n_bract)
        n_nodes = len(nodes)
        slots_per_node = cinfo["slots_per_node"]
        plan = FloralPlan(
            zone=Zone(mode=str(mode), u_start=_r4(u_start), u_end=_r4(u_end),
                      s_start_mm=_r4(s_start), s_end_mm=_r4(s_end),
                      peduncle_mm=0.0, consumes_mm=_r4(consumes)),
            nodes=nodes,
            meta={
                "type": canon, "compound": True,
                "degraded_from": degraded or None,
                "mech": {k: mech[k] for k in MECH_KEYS},
                "stem_length_mm": _r4(H), "zone_origin": _zone_origin,
                "zone_extrapolated_mm": _r4(max(0.0, consumes - H)),
                "n_nodes": n_nodes, "n_branches": cinfo["n_branches"],
                "slots_per_node": slots_per_node,
                "unit": unit,
            },
        )
        return plan

    if mech["branching"] == "cymose":
        # 聚伞合轴：顶花 + 两侧枝 children（一层）；二层二叉递归见 §16.6 缺口 1。
        nodes, cinfo = _build_cyme(tb, ip, mech, s_start, s_end, n_flowers)
        plan = FloralPlan(
            zone=Zone(mode=str(mode), u_start=_r4(u_start), u_end=_r4(u_end),
                      s_start_mm=_r4(s_start), s_end_mm=_r4(s_end),
                      peduncle_mm=0.0, consumes_mm=_r4(consumes)),
            nodes=nodes,
            meta={"type": canon, "compound": True, "degraded_from": degraded or None,
                  "mech": {k: mech[k] for k in MECH_KEYS}, "stem_length_mm": _r4(H),
                  "zone_origin": _zone_origin,
                  "zone_extrapolated_mm": _r4(max(0.0, consumes - H)),
                  "n_nodes": len(nodes), "n_branches": cinfo["n_branches"],
                  "slots_per_node": cinfo["slots_per_node"], "unit": unit},
        )
        return plan

    _is_solitary = str(mech["axis_body"]) == "none"
    if _is_solitary:
        # 单生花：不成花序，主轴顶端只挂 1 朵（docs/234 §5 · axis_body=none）
        n_nodes, slots_per_node = 1, 1
    elif per_node == "all":
        n_nodes, slots_per_node = 1, n_flowers
    else:
        n_nodes = max(1, int(math.ceil(n_flowers / per_node)))
        slots_per_node = per_node

    # 肉穗轴：节点半径来自轴体剖面，不用茎半径
    _fleshy = str(mech["axis_body"]) == "fleshy"
    _r0 = float(getattr(ip, "axis_radius_mm", 0.0) or 0.0)
    _fl_prof = fleshy_profile(_r0) if (_fleshy and _r0 > 1e-6) else None

    nodes = []
    for i in range(n_nodes):
        if _is_solitary:
            s_mm = s_end
        elif n_nodes > 1:
            s_mm = s_start + (s_end - s_start) * ((i + 0.5) / n_nodes)
        else:
            # **单节点（伞形/伞房）必须落在轴顶**：放在区段中点时，节点埋在茎的
            # 末段里，花梗整根从茎内部往上走 → 看不见梗、顶点还跟茎焊在一起，
            # 法线被茎顶掉（2026-11-30 振东报「这个三角」）。轴顶才是花序撒点。
            s_mm = s_end
        pt = _sample_at(tb, s_mm)
        rank = _open_rank(i, n_nodes, mech["open_order"])
        ang0 = _node_angle(i, mech["axis_pattern"], float(ip.spread_deg), slots_per_node)
        radius = max(float(pt["radius"]), 1e-4)
        if _fl_prof is not None:
            # 肉穗顶部留裸尖（不育区），节点只撒在可育段
            _ster = float(coef("infl.fleshy_sterile_frac"))
            t_node = 0.02 + (1.0 - _ster - 0.02) * ((i + 0.5) / max(n_nodes, 1))
            radius = max(float(np.interp(t_node, [a for a, _ in _fl_prof],
                                         [b for _, b in _fl_prof])), 1e-4)

        bracts = []
        for b in range(n_bract):
            b_ang = (ang0 + (0.0 if n_bract == 1 else b * (360.0 / n_bract))) % 360.0
            scale = 1.0
            if unit == "head":
                scale = 0.5  # 头状的总苞只包托盘，不按整株叶尺度
            bracts.append(Bract(kind=bract_kind, angle_deg=_r4(b_ang),
                                length_mm=_r4(bract_len * scale),
                                width_ratio=_r4(bract_wr), position=bract_pos))

        slots = []
        for k in range(slots_per_node):
            if unit == "head":
                ang = 0.0  # 整头 1 个单元
            else:
                ang = (ang0 + (k * 360.0 / max(slots_per_node, 1))) % 360.0
            ped = _pedicel_mm(mech["pedicel"], rank, n_nodes, radius)
            slots.append(Slot(
                slot=k, angle_deg=_r4(ang), pedicel_mm=_r4(ped),
                pedicel_r_mm=_r4(radius * float(coef("infl.pedicel_radius_frac"))),
                tilt_deg=_r4(float(ip.branch_angle_deg)),
                scale=1.0, open_rank=int(rank),
            ))

        nodes.append(Node(
            node_index=i, u=_r4(pt["u"]), s_mm=_r4(s_mm),
            position=[_r4(v) for v in pt["position"]],
            tangent=[_r4(v) for v in _unit(pt["tangent"])],
            U=[_r4(v) for v in _unit(pt["U"])],
            V=[_r4(v) for v in _unit(pt["V"])],
            radius=_r4(radius), open_rank=int(rank),
            bracts=bracts, slots=slots,
        ))

    plan = FloralPlan(
        zone=Zone(mode=str(mode), u_start=_r4(u_start), u_end=_r4(u_end),
                  s_start_mm=_r4(s_start), s_end_mm=_r4(s_end),
                  peduncle_mm=0.0, consumes_mm=_r4(consumes)),
        nodes=nodes,
        meta={
            "type": canon,
            "degraded_from": degraded or None,
            "mech": {k: mech[k] for k in MECH_KEYS},
            "stem_length_mm": _r4(H), "zone_origin": _zone_origin,
            "zone_extrapolated_mm": _r4(max(0.0, consumes - H)),
            "unit": unit,
            "n_nodes": n_nodes,
            "slots_per_node": slots_per_node,
            "body_profile": _fl_prof,
        },
    )
    return plan


def _r4(v) -> float:
    return float(round(float(v), 4))


__all__ = ["FloralPlan", "Zone", "Node", "Slot", "Bract",
           "plan_inflorescence", "profile", "coef", "MECH_KEYS"]
