# -*- coding: utf-8 -*-
"""叶的**连续过渡层**（DP-12 §2.5 · lerp）。

契约：`docs/99-leaf-task.md` C-12-20 ~ C-12-23

## 为什么需要它

用户要求：选一个叶形 = 一整片叶的完整态；想单独调「叶基」时给一条滑条，
在「当前叶形的叶基」与「所选枚举值的叶基」之间 **lerp**。

## 两种插值机制（按维度性质区分）

| 维度 | 机制 | 为什么 |
|---|---|---|
| `apex` / `base` | **参数空间插值** | 各值的 `algorithm.params` **结构同构**（同一组数值键），逐键线性插值即可；t=0/1 天然精确 |
| `margin` / `venation` | **场空间交叉淡化**（后续批次） | 各值的波形族/脉序族**结构不同**（圆滑波 vs 窄脉冲），参数插值无意义；改为各自生成位移场再按 t 交叉淡化 |

## 同族约束（C-12-21）

只有同一 `family` 的两个值才能连续过渡；跨族（如 `peltate` 的叶心着生 vs `cuneate`
的楔形）在几何上不是同一条曲线族 → 必须**离散切换**，本模块会明确返回 `ok=False`。
"""
from __future__ import annotations

from .params import enum_entry  # noqa: F401  (enum_family 保留给描述性分组)

__all__ = ["DIMS", "ENUM_OF", "blend_params", "can_blend", "resolve_blend",
           "blend_enum_params", "topology_target"]

# 维度 → 词表 id
ENUM_OF = {
    "apex": "apex",
    "base": "base",
    "margin": "leaf_margin",
    "venation": "leaf_venation",
}
DIMS = tuple(ENUM_OF)


# 拓扑变化：这些值一出现，就不能与其它值连续过渡（不是同一条曲线族）
#   叶基 peltate：叶柄改接到叶片**中心**（下表面），着生点拓扑变了
_TOPOLOGY_BREAK = {
    "base": {"peltate"},
    "apex": set(),
}


def can_blend(dim: str, a: str, b: str) -> bool:
    """两个枚举值能否做**参数空间**连续过渡。

    判据不是"同族"，而是"**没有拓扑变化**"：
      · `apex` / `base` 的各值共享同一组参数
        （curvature / cap_ratio / notch_depth / claw_ratio / asymmetry / tail / indent…），
        楔形→圆钝→心形只是 `notch_depth` 从 0 长起来，**是连续的** ✓
      · 唯一例外是 `base: peltate`（叶柄改接叶片中心）→ 拓扑变化，必须离散切换 ✗

    注：`margin` / `venation` 的波形族结构不同，参数插值无意义，
    计划用**场空间交叉淡化**（DP-12 §2.5 批次 L5），本函数对它们返回 False。
    """
    if a == b:
        return True
    enum_id = ENUM_OF.get(dim)
    if not enum_id:
        return False
    if dim not in ("apex", "base"):
        return False                       # margin/venation 走场交叉淡化，未实现
    ea, eb = enum_entry(enum_id, a), enum_entry(enum_id, b)
    if not ea or not eb:
        return False
    if not (ea.get("algorithm") or {}).get("params"):
        return False
    if not (eb.get("algorithm") or {}).get("params"):
        return False
    brk = _TOPOLOGY_BREAK.get(dim, set())
    return not ((a in brk) ^ (b in brk))     # 恰好一个是拓扑断点 → 不可过渡


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _has_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def blend_params(dim: str, a: str, b: str, t: float) -> dict:
    """参数空间插值：逐键 `lerp(param_a, param_b, t)`。

    - 数值键：线性插值
    - 布尔/枚举/字符串：`t < 0.5` 取 a，否则取 b（离散切换，插值无意义）
    - 任一侧缺失的键：取存在的一侧
    """
    enum_id = ENUM_OF[dim]
    pa = dict(((enum_entry(enum_id, a) or {}).get("algorithm") or {}).get("params") or {})
    pb = dict(((enum_entry(enum_id, b) or {}).get("algorithm") or {}).get("params") or {})
    t = float(min(max(t, 0.0), 1.0))
    out = {}
    for k in set(pa) | set(pb):
        va, vb = pa.get(k), pb.get(k)
        if k not in pa:
            out[k] = vb
            continue
        if k not in pb:
            out[k] = va
            continue
        if _has_num(va) and _has_num(vb):
            out[k] = float(va) * (1.0 - t) + float(vb) * t
        else:
            out[k] = va if t < 0.5 else vb
    return out


def resolve_blend(spec: dict) -> dict:
    """把 `LeafParams.blend` 归一化成 {dim: {"from","to","t","ok"}}。"""
    if not spec:
        return {}
    out = {}
    for dim, item in dict(spec).items():
        if dim not in ENUM_OF or not isinstance(item, dict):
            continue
        to = item.get("to")
        if not to:
            continue
        try:
            t = float(item.get("t", 0.0))
        except Exception:
            continue
        t = min(max(t, 0.0), 1.0)
        out[dim] = {"to": str(to), "t": t}
    return out


def topology_target(dim: str, spec_entry):
    """若过渡目标是**拓扑断点**且 t≥0.5，返回该目标值（调用方需整体切换着生方式）。

    例：叶基 → `peltate`（叶柄改接叶片中心）。这类变化不能"半程"：
    要么还是叶缘着生（t<0.5），要么整个换成叶心着生（t≥0.5）。
    """
    if not spec_entry:
        return None
    to = spec_entry.get("to")
    brk = _TOPOLOGY_BREAK.get(dim, set())
    if to in brk and float(spec_entry.get("t", 0.0)) >= 0.5:
        return str(to)
    return None


def blend_enum_params(dim: str, current: str, spec_entry, fallback: str) -> dict:
    """**核心入口**：返回该维度实际生效的参数。

    - 无过渡（或 t=0）→ 当前值参数（**逐位等于**原结果，C-12-20）
    - t=1 → 目标值参数（**逐位等于**把枚举改成目标值的结果）
    - 0<t<1 → 参数空间插值；跨族时退化为离散（t<0.5 当前 / 否则目标），并置 `_blend_ok=False`

    返回的 dict 里 `_blend_ok` / `_blend_realized_t` 供门禁与前端显示。
    """
    enum_id = ENUM_OF[dim]
    base = enum_entry(enum_id, current)
    base_p = dict(((base or {}).get("algorithm") or {}).get("params") or {})
    if not base_p:
        # 当前值无 algorithm 参数 → 回退到同词表缺省值
        fb = enum_entry(enum_id, fallback)
        base_p = dict(((fb or {}).get("algorithm") or {}).get("params") or {})
    if not spec_entry:
        base_p.pop("_blend_ok", None)
        return base_p
    to = spec_entry.get("to")
    t = float(spec_entry.get("t", 0.0))
    tp = dict(((enum_entry(enum_id, to) or {}).get("algorithm") or {}).get("params") or {})
    if not tp:
        base_p["_blend_ok"] = False
        return base_p
    if t <= 0.0:
        base_p["_blend_ok"] = True
        base_p["_blend_realized_t"] = 0.0
        return base_p
    if t >= 1.0:
        tp["_blend_ok"] = True
        tp["_blend_realized_t"] = 1.0
        return tp
    ok = can_blend(dim, current, to)
    real_t = t if ok else (0.0 if t < 0.5 else 1.0)
    p = blend_params(dim, current, to, real_t)
    p["_blend_ok"] = ok
    p["_blend_realized_t"] = real_t
    return p
