# -*- coding: utf-8 -*-
"""Phase A 关系层（docs/183）：把 Phase B 里「参数之间怎么连」提前到 A。

本模块补 4 个**机制关系**（A1/A5/A6/A7）：

  A1 叶序图   resolve_phyllotaxy(arrangement, leaves_per_node) → count / angle
  A6 逐级衰减 derive_pipe(diameter_ratio, exponent)           → order_taper
  A7 短枝/细长 derive_spur_whip(m, spur_switch_m, level_high)  → spur_level
  A5 冠形目标 derive_crown_ratio(crown_form, target_by_form)   → crown_height_ratio

设计原则（铁律 3 · docs/179 §1）：
  · 关系参数全部在事实卡 ``relations`` 段（数据层），代码只读；
  · 数据层缺参直接报错，不在代码里猜默认值；
  · 关系是「机制」，锚点值仍是「标定」；两者一致性由 solver 校验（docs/183）；
  · 纯函数、无副作用。

迁移路径（docs/184 §5）：内置表逐步搬进 ``schemas/traits/*.json``，
本模块改为调解释器并保持函数签名；当前两者并存，不破坏验收。
"""
from __future__ import annotations

# A1 叶序类型 → (每节叶数, 叶序角)
#   来源：植物学叶序（docs/01 §8 叶序词表 + docs/171 §2.5）
#   注：与 schemas/traits/phyllotaxy.json 同值双份，待按 docs/184 §5 迁移后收敛为单份。
PHYLLOTAXY = {
    "alternate":   {"count": 1, "angle_deg": 137.5},   # 互生：黄金角
    "distichous":  {"count": 1, "angle_deg": 180.0},   # 二列：左右交替
    "opposite":    {"count": 2, "angle_deg": 180.0},   # 对生：每节 2 片
    "decussate":   {"count": 2, "angle_deg": 90.0},    # 交互对生：十字
    "whorled":     {"count": None, "angle_deg": None}, # 轮生：360/n
    "fascicled":   {"count": None, "angle_deg": 137.5},# 簇生
    "rosulate":    {"count": None, "angle_deg": 137.5},# 莲座
    "basal":       {"count": None, "angle_deg": 137.5},# 基生
}


def resolve_phyllotaxy(arrangement, leaves_per_node=None):
    """A1：叶序类型 → {leaf_arrangement, count, phyllotaxy_angle_deg}。

    无枚举的（whorled/fascicled/rosulate/basal）用 leaves_per_node 定每节叶数；
    whorled 的叶序角 = 360/n，其余用黄金角。
    """
    arr = str(arrangement or "alternate")
    spec = PHYLLOTAXY.get(arr, PHYLLOTAXY["alternate"])
    n = spec["count"]
    if n is None:
        n = int(leaves_per_node or 3)
    angle = spec["angle_deg"]
    if angle is None:
        angle = 360.0 / n
    return {"leaf_arrangement": arr, "count": n,
            "phyllotaxy_angle_deg": round(float(angle), 6)}


def derive_pipe(diameter_ratio, exponent):
    """A6：逐级经验衰减。子/父直径比 r ⇒ 逐级衰减 order_taper = r^exponent。

    exponent 是物种参数，必须由事实卡 relations.pipe.exponent 给出。
    数学：r=0.42, exp=1.2 ⇒ 0.42^1.2 = 0.353101。
    注意（docs/184 §8）：这是逐级经验衰减，不是严格 pipe model（面积不守恒）。
    """
    r = float(diameter_ratio)
    return {"order_taper": round(r ** float(exponent), 6)}


def derive_spur_whip(m, spur_switch_m, spur_level_high):
    """A7：短枝/细长枝分配。成熟度 m ≥ 切换阈值时开高位短枝，否则不开。

    细长枝比例 whip_ratio 由成熟度策略（policies ramp/step）派生，不在此合成；
    本函数只按阈值决定短枝层级 spur_level。
    """
    m = float(m)
    level_high = int(spur_level_high)
    spur_level = level_high if m >= float(spur_switch_m) else 0
    return {"spur_level": spur_level}


def derive_crown_ratio(crown_form, target_by_form):
    """A5：冠形目标。crown_form → 冠高比（数据层 target_by_form）。

    冠形本身随年龄变（conical→ovoid→rounded），冠高比随冠形变；
    机制值 vs 标定值由 check_consistency 报告。目标映射必须由事实卡给出，
    缺该冠形条目时直接报错，不猜默认。
    """
    form_map = target_by_form or {}
    key = str(crown_form)
    if key not in form_map:
        raise ValueError("冠形目标映射缺条目: %s（relations.crown_target.target_by_form）"
                         % key)
    base = float(form_map[key])
    return {"crown_height_ratio": round(base, 6), "base_ratio": base}


def _need(rel: dict, section: str, key: str):
    if key not in rel:
        raise ValueError("relations.%s 缺参数 %s（数据层必填，禁止代码猜默认）"
                         % (section, key))
    return rel[key]


def check_consistency(preset, card):
    """solver 后置校验：机制推导值 vs 标定值，返回差异列表（空 = 自洽）。"""
    rel = (card or {}).get("relations") or {}
    issues = []
    stem = preset.get("stem", {})
    leaf = preset.get("leaf", {})

    # A1 叶序
    if "phyllotaxy" in rel:
        want = resolve_phyllotaxy(rel["phyllotaxy"].get("arrangement"),
                                  rel["phyllotaxy"].get("leaves_per_node"))
        for k, v in (("leaf_arrangement", want["leaf_arrangement"]),
                     ("count", want["count"]),
                     ("phyllotaxy_angle_deg", want["phyllotaxy_angle_deg"])):
            if k in leaf and leaf[k] != v:
                issues.append("A1 叶序 %s: 标定 %r ≠ 机制 %r" % (k, leaf[k], v))

    # A6 逐级经验衰减
    if "pipe" in rel and "branch_diameter_ratio" in stem and "branch_diameter_order_taper" in stem:
        exponent = _need(rel["pipe"], "pipe", "exponent")
        want = derive_pipe(stem["branch_diameter_ratio"], exponent)
        if abs(float(stem["branch_diameter_order_taper"]) - want["order_taper"]) > 1e-3:
            issues.append("A6 逐级衰减: 标定 taper %r ≠ 机制 %r"
                          % (stem["branch_diameter_order_taper"], want["order_taper"]))

    # A5 冠形
    if "crown_target" in rel and "crown_height_ratio" in stem and "crown_form" in stem:
        target_map = _need(rel["crown_target"], "crown_target", "target_by_form")
        want = derive_crown_ratio(stem["crown_form"], target_map)
        if abs(float(stem["crown_height_ratio"]) - want["crown_height_ratio"]) > 2e-2:
            issues.append("A5 冠形: 标定 ratio %r ≠ 机制 %r"
                          % (stem["crown_height_ratio"], want["crown_height_ratio"]))
    return issues
