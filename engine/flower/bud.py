# -*- coding: utf-8 -*-
"""花苞 flower bud：同一朵花的**早期发育态**。

植物学依据（docs/96-flower-bud.md）：

花苞不是"另一种花"，而是花在 **anthesis（开放）之前的发育阶段**。
同一套器官、同一套源参数，只是被**发育阶段**这一个变量重新调配：

    花蕾期 → 破蕾 → 初绽 → 半开 → 盛开

关键植物学规律（真实观测）：

1. **向顶发育**：萼片最先分化、最外、包裹最紧；花瓣在其内；雄雌蕊最后。
   花苞期萼片几乎包住整个花，所以**花苞的外形 = 萼片外形**。

2. **花瓣在芽内是压缩折叠的**：
   - 旋转状（contorted）在芽内表现为**螺旋卷折**，是花苞的典型特征
   - 花瓣被压缩 → 边缘生长素过剩 → **皱褶**（margin_activity 高）
   - 开放过程中皱褶逐渐展平

3. **萼片与花瓣的开放不同步**：
   - 萼片先张开（释放花瓣），且常在开花后**反折**
   - 花瓣随后展开
   所以 sepal_angle 是 stage 的**二阶**函数（前期慢、后期快）

4. **花苞形状由萼片轮廓决定**：
   卵形 ovoid / 球形 globose / 圆锥 conical / 纺锤 spindle

数据流（严格单向）：

    bud_stage → 花冠张开角、花瓣长度、萼片包裹度、皱褶强度、花托伸长
              → 几何（花瓣/萼片/雄蕊/雌蕊）
              → 着色（花苞期叶绿素比例高，花色淡）
"""
from __future__ import annotations

import copy
import numpy as np
from dataclasses import dataclass

from ..morph.sources import Sources
from .assemble import FlowerParams
from ._defaults import _d
from .full import FlowerOrganParams

__all__ = ["BudParams", "BUD_SHAPES", "BUD_STAGES", "derive_bud", "bud_stage_name"]

BUD_SHAPES = ("ovoid", "globose", "conical", "spindle")
BUD_STAGES = ("bud", "cracking", "half_open", "full")


@dataclass
class BudParams:
    # ---- 主控：发育阶段 ----
    bud_stage: float = _d("flower.coef.bud_stage")          # 0=紧闭花蕾 → 1=盛开
    # ---- 花苞形状（由萼片轮廓决定）----
    bud_shape: str = "ovoid"
    bud_slenderness: float = 1.0     # 细长程度倍率
    # ---- 花瓣在芽内的折叠 ----
    bud_twist: float = _d("flower.coef.bud_twist")          # 旋转状螺旋卷折强度（0-1）
    bud_crinkle: float = _d("flower.coef.bud_crinkle")        # 压缩皱褶强度（0-1），随开放展开
    # ---- 萼片包裹 ----
    sepal_wrap: float = _d("flower.coef.sepal_wrap")         # 萼片包裹度（0-1）
    # ---- 色：花苞期叶绿素比例高 ----
    bud_green_mix: float = _d("flower.coef.bud_green_mix")      # 花苞基色掺绿的强度


BUD_SHAPE_ASPECT = {
    # (高度/宽度, 顶部收束指数)
    "ovoid":   (1.45, 1.00),
    "globose": (1.00, 0.80),
    "conical": (1.85, 1.35),
    "spindle": (2.10, 1.20),
}


def bud_stage_name(stage: float) -> str:
    s = float(stage)
    if s < _d("flower.coef.bud_stage_bud_end"):
        return "花蕾期"
    if s < _d("flower.coef.bud_stage_cracking_end"):
        return "破蕾"
    if s < _d("flower.coef.bud_stage_half_open_end"):
        return "初绽"
    if s < _d("flower.coef.bud_stage_full_end"):
        return "半开"
    return "盛开"


def derive_bud(s: Sources, fp: FlowerParams, op: FlowerOrganParams,
               bp: BudParams):
    """**单参数向下派生**：由 bud_stage 算出所有器官状态。

    Returns:
        (s2, fp2, op2, derived)  派生后的三个参数对象 + 派生量字典
    """
    st = float(np.clip(bp.bud_stage, 0.0, 1.0))
    e = st ** 1.35                     # 开放曲线的缓起快放

    s2 = copy.copy(s)
    fp2 = copy.copy(fp)
    op2 = copy.copy(op)

    # ---------- ① 花冠：张开角 ----------
    angle_full = float(fp.opening_angle_deg)
    angle_bud = _d("flower.coef.bud_angle_closed_deg")
    fp2.opening_angle_deg = angle_bud + (angle_full - angle_bud) * e

    # ---------- ② 花冠：花瓣长度（芽内未完全伸长）----------
    scale_petal = 0.52 + 0.48 * (st ** 0.85)
    s2.length_mm = float(s.length_mm) * scale_petal

    # ---------- ②b 花冠：花瓣横向卷紧 ----------
    # 芽内花瓣是**纵向卷紧**的（像雪茄），不会展示全部宽度。
    # 不收窄的话花苞会被花瓣宽度撑得极胖，萼片包不住也不像花苞。
    fp2.petal_width_scale = 0.34 + 0.66 * (st ** 0.9)
    # 芽内不做穿插解算（内部花瓣本来就该压缩重叠）
    fp2.relax_iters = 0
    fp2.self_rotation_mode = "manual"
    fp2.self_rotation_deg = 0.0

    # ---------- ③ 花瓣压缩→皱褶 ----------
    crinkle = (1.0 - e) * float(bp.bud_crinkle)
    s2.margin_activity = float(s.margin_activity) + _d("flower.coef.bud_crinkle_margin_gain") * crinkle
    s2.arrest_indent = float(s.arrest_indent) + _d("flower.coef.bud_crinkle_indent_gain") * crinkle
    # 芽内螺旋卷折
    s2.twist_gradient = float(s.twist_gradient) + _d("flower.coef.bud_twist_gain") * float(bp.bud_twist) * (1.0 - st)

    # ---------- ④ 萼片：先包紧，后张开反折 ----------
    aspect, taper = BUD_SHAPE_ASPECT.get(bp.bud_shape, BUD_SHAPE_ASPECT["ovoid"])
    # 萼片张开角：前期近乎闭合，后期快速外张（二阶）
    sepal_open = 6.0 + 78.0 * (st ** 2.1)
    op2.calyx_opening_deg = sepal_open
    # 萼片长度：花苞期要能包住整朵花 → 相对更长
    op2.calyx_scale = (_d("flower.coef.bud_calyx_scale_base") + _d("flower.coef.bud_calyx_scale_gain") * (1.0 - st)) * float(bp.sepal_wrap) \
                      * aspect ** 0.55 / float(bp.bud_slenderness) ** 0.3
    # 花苞期萼片更宽（包裹），开放后变窄
    op2.n_sepal = max(3, int(op.n_sepal))

    # ---------- ⑤ 花托/花梗 ----------
    op2.receptacle_height_mm = float(op.receptacle_height_mm) * (_d("flower.coef.bud_receptacle_height_base") + _d("flower.coef.bud_receptacle_height_gain") * st)
    op2.receptacle_radius_mm = float(op.receptacle_radius_mm) * (_d("flower.coef.bud_receptacle_radius_base") + _d("flower.coef.bud_receptacle_radius_gain") * st)
    # 芽期花梗略短且更直立
    if getattr(op, "pedicel_bend_deg", 0.0):
        op2.pedicel_bend_deg = float(op.pedicel_bend_deg) * (_d("flower.coef.bud_pedicel_bend_base") + _d("flower.coef.bud_pedicel_bend_gain") * st)

    # ---------- ⑥ 雄蕊/雌蕊：芽内未伸长 ----------
    elong = _d("flower.coef.bud_elong_base") + _d("flower.coef.bud_elong_gain") * st
    op2.filament_length_mm = float(op.filament_length_mm) * elong
    op2.anther_length_mm = float(op.anther_length_mm) * (_d("flower.coef.bud_anther_length_base") + _d("flower.coef.bud_anther_length_gain") * st)
    op2.style_length_mm = float(op.style_length_mm) * elong
    # 花药在芽内尚未开裂，颜色偏淡（类胡萝卜素未积累）
    ah, as_, al = op.anther_color_hsl
    op2.anther_color_hsl = (ah, as_ * (_d("flower.coef.bud_anther_sat_base") + _d("flower.coef.bud_anther_sat_gain") * st), al + _d("flower.coef.bud_anther_light_gain") * (1.0 - st))

    # ---------- ⑦ 色：花苞期叶绿素比例高 ----------
    bh, bs, bl = s.base_color_hsl
    gm = float(bp.bud_green_mix) * (1.0 - st) ** 1.2
    # 向绿色（叶绿素）混合
    green_h, green_s, green_l = _d("flower.coef.bud_green_hsl")
    s2.base_color_hsl = (
        (bh * (1 - gm) + green_h * gm) % 360,
        bs * (1 - gm) + green_s * gm,
        bl * (1 - gm) + green_l * gm,
    )

    # ---------- ⑧ 花苞包络壳（萼片构成）----------
    # openness 与 stage 反向：花蕾期完全闭合，盛开时完全外张
    shell_open = float(np.clip(st ** 1.6, 0.0, 1.0))
    op2.bud_shell = {
        "shape": bp.bud_shape,
        "slenderness": float(bp.bud_slenderness),
        "openness": shell_open,
        "wrap": float(bp.sepal_wrap),
        "bulge": _d("flower.coef.bud_shell_bulge"),
        "twist_deg": _d("flower.coef.bud_shell_twist_deg") * float(bp.bud_twist) * (1.0 - st),
        "margin": _d("flower.coef.bud_shell_margin"),
        "color_hsl": (
            _d("flower.coef.bud_shell_color_h"),
            _d("flower.coef.bud_shell_color_s")
            * (_d("flower.coef.bud_shell_color_s_base_frac")
               + _d("flower.coef.bud_shell_color_s_stage_gain") * st),
            _d("flower.coef.bud_shell_color_l")
            + _d("flower.coef.bud_shell_color_l_stage_gain") * st,
        ),
    }
    # 花苞期萼片数量稍多更自然（包裹更密）
    if st < _d("flower.coef.bud_sepal_extra_stage"):
        op2.n_sepal = max(int(op.n_sepal), 5)

    derived = {
        "stage": st,
        "stage_name": bud_stage_name(st),
        "opening_angle_deg": float(fp2.opening_angle_deg),
        "petal_scale": float(scale_petal),
        "petal_length_mm": float(s2.length_mm),
        "sepal_opening_deg": float(sepal_open),
        "sepal_scale": float(op2.calyx_scale),
        "crinkle": float(crinkle),
        "twist": float(s2.twist_gradient),
        "receptacle_h": float(op2.receptacle_height_mm),
        "bud_aspect": float(aspect),
        "shell_open": float(shell_open),
        "petal_width_scale": float(fp2.petal_width_scale),
        "green_mix": float(gm),
    }
    return s2, fp2, op2, derived
