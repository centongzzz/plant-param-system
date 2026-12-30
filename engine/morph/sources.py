# -*- coding: utf-8 -*-
"""花瓣形态发生的 32 个源参数（docs/88）。

**源参数 = 生物学上可独立设定的初始条件。**
其余一切都是派生量，由 fields.py 按植物学机制计算。

设计原则：
  - 每个参数都有植物学含义与文献出处
  - 有硬边界（生物学不可能的值直接拒绝）
  - 不含任何「效果参数」（如 cup_depth / buckle_gain），那些是派生量
"""
from __future__ import annotations

import io
import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

__all__ = ["Sources", "APEX_SHAPES", "BASE_SHAPES", "PIGMENT_CLASSES",
           "PIGMENT_PATTERNS", "SHEEN_DISTS"]

# ---- 数据层默认值（docs/00 §4.3 回退链第一级；与 leaf/stem 模块同一方式）----
_ROOT = Path(__file__).resolve().parent.parent.parent
_DEFAULTS = json.load(io.open(_ROOT / "schemas/_param_defaults.json",
                              encoding="utf-8"))


def _d(key: str, fallback=None):
    """读取数据层默认值（AGENTS.md 铁律 3：默认值只写在数据层）。"""
    return _DEFAULTS.get(key, fallback)


# ---- 枚举（来自 docs/10 与 FLOPO 术语表）----
APEX_SHAPES = ("obtuse", "rounded", "acute", "acuminate", "caudate", "cuspidate",
               "mucronate", "emarginate", "retuse", "truncate", "obcordate",
               "tridentate", "bifid", "fimbriate", "erose")

BASE_SHAPES = ("cuneate", "rounded", "cordate", "truncate", "oblique", "attenuate",
               "clawed", "auriculate", "hastate", "sagittate", "acuminate",
               "peltate", "cucullate")

PIGMENT_CLASSES = ("anthocyanin", "carotenoid", "flavonoid", "betalain",
                   "chlorophyll", "achromatic")

PIGMENT_PATTERNS = ("uniform", "base_heavy", "tip_heavy", "margin_heavy",
                    "vein_heavy", "throat_distinct")

SHEEN_DISTS = ("none", "uniform", "base", "margin", "center")

# 中脉（纵沟）色素类型 —— 依据 R2R3-MYB 对脉部色素的调控
#   anthocyanin_vein   VENOSA 类 MYB 促使花青素沿维管束累积（脉部深色）
#   carotenoid_guide   类胡萝卜素型蜜导（基部黄/橙色块）
#   chlorophyll_retained 叶绿体在中脉保留（绿色中线）
#   depigmented        脉部色素合成受抑制（白色/浅色中线）
#   none               与瓣面同色
MIDRIB_PIGMENTS = ("none", "anthocyanin_vein", "carotenoid_guide",
                   "chlorophyll_retained", "depigmented")

# 喉部去色素前沿的**过渡带锐度** —— 对应细胞成熟同步程度
#   sharp     细胞几乎同步成熟 → 边界锐利（部分整齐配色品种/明显花眼）
#   soft      中等不同步（多数种）
#   graded    高度不同步 → 长渐变，过渡带横跨半个瓣
#   diffused  几乎无边界，色素弥散（膜质薄瓣常见）
THROAT_SHARPNESS = ("sharp", "soft", "graded", "diffused")

# 喉部前沿的**不规则类别** —— 对应组织生长随机性的成因
#   none         完美椭圆（人工选育/高度整齐品种）
#   subtle       轻微低频波动（自然生长噪声）
#   lobed        与花瓣裂片同频的波状（裂片/齿裂的花）
#   erose        高频齿状/腐蚀状（边缘分生组织活性不均）
#   vein_banded  与维管束间距同频（脉间组织生长不均）
THROAT_IRREGULARITY = ("none", "subtle", "lobed", "erose", "vein_banded")


# 结构常数：源参数的生物学硬边界（docs/88）——越界直接拒绝，不做静默夹紧。
# 本表是**校验约束**，不参与任何几何/着色计算，故不属于「可调观感系数」。
_BOUNDS = {
    "polarity_ad_ab": (0.0, 1.0, "[0,1]"),
    "lateral_growth_bias": (-1.0, 1.0, "[-1,1]"),
    "auxin_peak_pos": (0.05, 0.95, "[0.05,0.95]"),
    "auxin_spread": (0.05, 0.8, "[0.05,0.8]"),
    "growth_anisotropy": (1.0, 6.0, "[1,6]"),
    "margin_activity": (0.0, 0.8, "[0,0.8]"),
    "longitudinal_growth_bias": (-1.0, 1.0, "[-1,1]"),
    # 瓣尖卷曲（docs/10 §3.1.8）：卷尺式
    "curl_radius_ratio": (0.0, 0.9, "[0,0.9]"),
    "curl_turns": (-2.5, 2.5, "[-2.5,2.5]"),
    "curl_start_ratio": (0.0, 0.9, "[0,0.9]"),
    "curl_gap_ratio": (0.0, 1.0, "[0,1]"),
    # 纵向生长差时，弯曲**沿瓣长的曲率峰值位置**（0=基部最大 1=先端最大）
    "longitudinal_bend_pos": (0.0, 1.0, "[0,1]"),
    "apex_arrest_length": (0.02, 0.9, "[0.02,0.9]"),
    "arrest_indent": (0.0, 0.8, "[0,0.8]"),
    "thickness_center_mm": (0.05, 2.0, "[0.05,2]"),
    "thickness_tip_ratio": (0.1, 1.0, "[0.1,1]"),
    "cell_size_um": (5.0, 200.0, "[5,200]"),
    "lignin_ratio": (1.0, 10.0, "[1,10]"),
    "vein_primary_count": (3, 200, "[3,200]"),
    "vein_branch_orders": (0, 4, "[0,4]"),
    "midrib_groove_ratio": (0.0, 1.5, "[0,1.5]"),
    "midrib_groove_width": (0.01, 0.5, "[0.01,0.5]"),
    "vein_groove_ratio": (0.0, 1.0, "[0,1]"),
    "vein_density": (0.0, 1.0, "[0,1]"),
    "pigment_concentration": (0.0, 1.0, "[0,1]"),
    "throat_wobble": (0.0, 2.5, "[0,2.5]"),
    "throat_radius": (0.05, 0.70, "[0.05,0.70]"),
    "throat_depig_strength": (0.0, 1.0, "[0,1]"),
    "base_arrest_width": (0.0, 0.95, "[0,0.95]"),
    "ad_ab_color_ratio": (0.0, 1.0, "[0,1]"),
    "cuticle_waxiness": (0.0, 1.0, "[0,1]"),
    "curve_amplitude": (0.0, 1.0, "[0,1]"),
    "midrib_pigment_strength": (0.0, 1.0, "[0,1]"),
    "nu": (2, 512, "[2,512]"),
    "nv": (2, 768, "[2,768]"),
}

# 枚举型源参数的合法取值（docs/88）——查表，不是数值系数
_ENUM_FIELDS = {
    "throat_sharpness": THROAT_SHARPNESS,
    "throat_irregularity": THROAT_IRREGULARITY,
    "apex_arrest_shape": APEX_SHAPES,
    "base_arrest_shape": BASE_SHAPES,
    "pigment_class": PIGMENT_CLASSES,
    "pigment_pattern": PIGMENT_PATTERNS,
    "midrib_pigment": MIDRIB_PIGMENTS,
    "sheen_distribution": SHEEN_DISTS,
}


def curve_mode_applicability(s) -> dict:
    """**形状滑杆的适用性**（单一事实源，供检查器/工作流判断"不适用"）。

    ⚠ **2026-11-06 振东：「去掉曲线逻辑，还原纵向生长差、左右生长差」**
    ⇒ 「自定义曲线模式」（`longitudinal_curve` / `transverse_curve` 直接给出剖面）
    **已下线**：它把这两个滑杆判成"不适用"（静默失效），而且曲线的基部段会形成
    折角（郁金香实测基部 ~70° 转角 ⇒ "花瓣扭着插进花心"）。
    ⇒ 现在**只有滑杆模式**：`longitudinal_growth_bias`（纵向生长差）/
      `longitudinal_bend_pos`（弯折峰位）/ `lateral_growth_bias`（左右生长差）
      ⇒ 三个滑杆**恒适用**，基部切线由梁弯曲保证水平（θ(0)=0）。
    """
    return {
        "longitudinal_growth_bias": (True, ""),
        "longitudinal_bend_pos": (True, ""),
        "lateral_growth_bias": (True, ""),
        "curl_radius_ratio": (True, ""),
        "curl_turns": (True, ""),
        "curl_start_ratio": (True, ""),
        "curl_gap_ratio": (True, ""),
        "curve_amplitude": (False, "自定义曲线模式已下线（2026-11-06）"),
    }


@dataclass
class Sources:
    """32 个源参数。"""

    # ---------- A 身份与极性（3）----------
    identity: str = "petal"                 # 器官身份
    polarity_ad_ab: float = float(_d("morph.coef.polarity_ad_ab"))        # 上下表皮分化强度 → 曲率、正面色
    lateral_growth_bias: float = 0.0        # 左右生长差 → 不对称

    # ---------- B 生长场（5）----------
    auxin_peak_pos: float = float(_d("morph.coef.auxin_peak_pos"))        # 生长素峰值位置 → 形状类别
    auxin_spread: float = float(_d("morph.coef.auxin_spread"))            # 生长素扩散宽度 → 形状宽窄
    growth_anisotropy: float = float(_d("morph.coef.growth_anisotropy"))  # G_pd/G_ml → 长宽比
    margin_activity: float = float(_d("morph.coef.margin_activity"))      # 边缘分生组织活性 → 波纹
    longitudinal_growth_bias: float = float(_d("morph.coef.longitudinal_growth_bias"))  # 沿长轴生长差 → 弓形/反折
    # 纵向弯曲的**曲率峰值位置**（0=基部最大，0.5=均匀，1=先端最大）。
    # 纵向生长差此前是**恒定曲率**（圆弧），峰位被固定在中部；现在可调。
    longitudinal_bend_pos: float = float(_d("morph.coef.longitudinal_bend_pos"))
    # ---------- 瓣尖卷曲（卷尺式）· 纵向生长差的新实现（docs/10 §3.1.8）----------
    # 把瓣尖那一段卷成平面螺旋（卷轴 = 瓣宽方向 X），弧长守恒、构造上不穿插。
    # 求解：engine/morph/curl.py（卷曲程度优先，半径可自动收紧）。
    curl_radius_ratio: float = float(_d("morph.coef.curl_radius_ratio"))  # 卷曲半径 / 瓣长（上限见 schema）
    curl_turns: float = float(_d("morph.coef.curl_turns"))                # 圈数（带符号 = 卷向）
    curl_start_ratio: float = float(_d("morph.coef.curl_start_ratio"))    # 基部平直段占比（0=自动）
    curl_gap_ratio: float = float(_d("morph.coef.curl_gap_ratio"))        # 圈间净间隙 / 瓣厚
    # **形状曲线**（可编辑，取代滑杆的峰位分布；幅度仍由滑杆控制）。
    # 格式 "v:val,v:val,..."；空串 = 用滑杆公式（几何逐位不变）。
    # 详见 engine/morph/shape_curve.py
    longitudinal_curve: str = ""
    # 横向弯曲的形状曲线（v: 0=左缘 0.5=中脉 1=右缘）
    transverse_curve: str = ""
    # **曲线幅度**（0..1）：曲线模式的整体缩放。
    # 曲线值直接就是形状（按瓣长/半宽缩放）⇒ 幅度 1.0 时"动一点 Y 值，
    # 花瓣变化就特别大"（2026-11-03 反馈「很难调试」）⇒ 提供幅度滑杆精调。
    curve_amplitude: float = float(_d("morph.coef.curve_amplitude"))

    # ---------- C 端部抑制（4）----------
    apex_arrest_shape: str = "obtuse"
    apex_arrest_length: float = float(_d("morph.coef.apex_arrest_length"))  # 前沿推进长度（渐尖程度）
    base_arrest_shape: str = "attenuate"
    base_arrest_width: float = 0.0            # 基部宽度下限（/最大宽）：支撑逻辑
    arrest_indent: float = 0.0              # 前沿中央凹陷（倒心/微凹）

    # ---------- D 材料与力学（5）----------
    # 边缘权重指数（原 fields.py 写死 1.6；现由档案 deformation.growth_edge_weight_exponent 驱动）
    edge_weight_exponent: float = float(_d("morph.coef.edge_weight_exponent"))
    thickness_center_mm: float = float(_d("morph.coef.thickness_center_mm"))
    thickness_tip_ratio: float = float(_d("morph.coef.thickness_tip_ratio"))  # 先端/基部厚度比
    cell_size_um: float = float(_d("morph.coef.cell_size_um"))            # 细胞直径 → 微观皱褶尺度
    lignin_ratio: float = float(_d("morph.coef.lignin_ratio"))             # 维管/叶肉刚度比
    twist_gradient: float = 0.0             # 螺旋扭转

    # ---------- E 维管（4）----------
    vein_primary_count: int = 90
    vein_branch_orders: int = 2
    vein_branch_angle: float = float(_d("morph.coef.vein_branch_angle"))  # 分枝角（弧度）
    vein_density: float = float(_d("morph.coef.vein_density"))            # 三级网脉密度
    vein_groove_ratio: float = float(_d("morph.coef.vein_groove_ratio"))  # 脉沟深度 / 中心厚度（向内凹）
    midrib_groove_ratio: float = float(_d("morph.coef.midrib_groove_ratio"))  # **瓣中线纵沟**深度 / 中心厚度
    midrib_groove_width: float = float(_d("morph.coef.midrib_groove_width"))  # 纵沟半宽（u 单位）

    # ---------- F 着色（7）----------
    pigment_class: str = "anthocyanin"
    pigment_pattern: str = "base_heavy"
    pigment_concentration: float = float(_d("morph.coef.pigment_concentration"))
    base_color_hsl: tuple = tuple(_d("morph.coef.base_color_hsl"))    # 主色（受 pigment_class 约束）
    throat_color_hsl: tuple = tuple(_d("morph.coef.throat_color_hsl"))   # 喉部/蜜导色
    throat_radius: float = float(_d("morph.coef.throat_radius"))          # 喉部去色素区纵向半轴（/瓣长）
    throat_depig_strength: float = 1.0       # 去色素强度（萼片=0，因为萼片全绿无白喉）
    throat_sharpness: str = "soft"           # 过渡带锐度（细胞成熟同步程度）
    throat_irregularity: str = "subtle"       # 前沿不规则类别（生长噪声成因）
    throat_wobble: float = 1.0                # 不规则幅度倍率
    ad_ab_color_ratio: float = float(_d("morph.coef.ad_ab_color_ratio"))  # 背面/正面色差（0=同色）
    vein_color_delta: float = float(_d("morph.coef.vein_color_delta"))    # 脉色相对瓣面的明度偏移
    translucency_tint_hsl: tuple = tuple(_d("morph.coef.translucency_tint_hsl"))
    midrib_pigment: str = "anthocyanin_vein"   # 中脉（纵沟）色素类型
    midrib_pigment_strength: float = float(_d("morph.coef.midrib_pigment_strength"))  # 中脉色素强度

    # ---------- G 表面（3）----------
    sheen_distribution: str = "base"
    cuticle_waxiness: float = float(_d("morph.coef.cuticle_waxiness"))
    dev_stage: float = 1.0                  # 0=S1...1=S7 成熟

    # ---------- 几何尺度 ----------
    length_mm: float = float(_d("morph.coef.length_mm"))
    nu: int = 160
    nv: int = 240

    # ============================================================
    def validate(self) -> None:
        """生物学边界校验，越界直接抛错（不静默夹紧）。"""
        e = []
        for k, (lo, hi, label) in _BOUNDS.items():
            if not (lo <= getattr(self, k) <= hi):
                e.append("%s ∈ %s" % (k, label))
        for k, allowed in _ENUM_FIELDS.items():
            if getattr(self, k) not in allowed:
                e.append("%s ∈ %s" % (k, allowed))
        if e:
            raise ValueError("源参数越界:\n  " + "\n  ".join(e))

    def to_dict(self) -> dict:
        return asdict(self)


# ── 形状曲线与换算系数（**算法系数**，不是可调参数）──
# 曲线格式：'v:val,...'（v∈[0,1] 沿长轴，val∈[-1,1] 归一化形状）
# 见 engine/morph/shape_curve.py::parse_curve ✓
_CUP_CURVE = "0:0,0.5:0.5,1:1"          # 算法系数：杯状（纵向凹）
_REVOLUTE_CURVE = "0:0,0.5:-0.5,1:-1"   # 算法系数：反卷（纵向凸）
_GALEATE_CURVE = "0:0,0.3:0.62,1:0.8"   # 算法系数：盔状（先陡后缓）
_MARGIN_CURL_FULL_DEG = 180.0          # 算法系数：边缘卷曲角度满量程（度）
_MARGIN_ACTIVITY_MAX = 0.8             # 算法系数：边缘活性上限（同 margin_activity 值域）


def from_archive(archive: dict) -> Sources:
    """从档案 JSON 构造 Sources（缺省用植物学默认值）。"""
    s = Sources()
    g = archive.get("geometry") or {}
    df = archive.get("deformation") or {}
    vn = archive.get("venation") or {}
    c = archive.get("color") or {}
    sp = archive.get("species") or {}

    s.identity = sp.get("organ_code") or s.identity

    # 生长场
    def num(d, k, cur):
        v = d.get(k)
        return cur if v is None else float(v)

    s.auxin_peak_pos = num(g, "widest_point", s.auxin_peak_pos)
    s.growth_anisotropy = num(g, "length_width_ratio", s.growth_anisotropy)
    s.apex_arrest_shape = g.get("apex") or s.apex_arrest_shape
    s.base_arrest_shape = g.get("base") or s.base_arrest_shape

    # ── docs/10 §3.1 声明落 3D、但此前**未接线**的字段（2026-11-04 补）──
    # 形状曲线格式：'v:val,v:val,...'（v∈[0,1] 沿长轴，val∈[-1,1] 归一化形状）
    # 见 engine/morph/shape_curve.py::parse_curve ✓
    cup_shape = str(df.get("cup_shape") or "flat")
    cup_depth = float(df.get("cup_depth") or 0.0)
    # ⚠ 2026-11-06：**不再用曲线串实现杯形**（曲线模式已下线）⇒ 改接到
    #    **纵向生长差滑杆**（κl × 峰位 w(v)）：
    #      cup     纵向凹（杯）  ⇒ 负曲率、峰位靠基部（0.35）
    #      revolute 纵向凸（反卷）⇒ 正曲率、峰位居中（0.5）
    #      galeate 盔状（先陡后缓）⇒ 正曲率、峰位靠基部（0.2）
    #    深度 cup_depth 缩放幅度（滑杆是 ±1 归一值 ⇒ 乘进去）。
    _cup_bias, _cup_pos = {
        "cup": (-0.85, 0.35), "revolute": (0.85, 0.5), "galeate": (0.85, 0.2),
    }.get(cup_shape, (0.0, 0.5))
    if cup_shape != "flat":
        _d_scale = float(min(max(cup_depth, 0.0), 1.0)) if cup_depth > 0.0 else 1.0
        s.longitudinal_growth_bias = _cup_bias * _d_scale
        s.longitudinal_bend_pos = _cup_pos
    s.longitudinal_curve = ""            # 曲线模式已下线（保留字段以兼容旧档案）
    # 瓣尖卷曲（docs/10 §3.1.8）：档案 geometry / deformation 均可给
    for _k in ("curl_radius_ratio", "curl_turns", "curl_start_ratio", "curl_gap_ratio"):
        _v = df.get(_k, g.get(_k))
        if _v is not None:
            try:
                setattr(s, _k, float(_v))
            except (TypeError, ValueError):
                pass
    # 横向卷曲：符号 = 方向，幅度 = 强度 ✓
    # ⚠ 2026-11-05：原先喂给 **transverse_curve**（截面 z 剖面）⇒ 花瓣**左右不对称**，
    #    该曲线已移除（横向弯曲只剩「左右生长差」这一条对称通道）。
    #    ⇒ 现在横向卷曲直接接到 **左右生长差**（圆弧弯，弧长守恒、左右对称）。
    tc = df.get("transverse_curl")
    if tc is not None:
        s.lateral_growth_bias = min(max(float(tc), -1.0), 1.0)
    # ⚠ 形状曲线**规格串**（docs/10 §3.1.7 新增字段 ✓）：
    #   非空时**取代**滑杆，直接决定网格的 z 剖面 ✓
    # ⚠ `longitudinal_curve_spec` / `transverse_curve_spec` 已**失效**（2026-11-06 曲线模式下线）
    #   ⇒ 读进来但不生效（静默失效风险 ⇒ 已在 curve_mode_applicability 标注）。

    # 边缘内卷/反卷：角度 → 边缘活性强度（**符号丢失**，见 docs/106 缺口 M-01）✓
    mca = (archive.get("margin") or {}).get("margin_curl_angle_deg")
    if mca is not None:
        s.margin_activity = float(min(max(abs(float(mca)) / _MARGIN_CURL_FULL_DEG
                                          * _MARGIN_ACTIVITY_MAX, 0.0),
                                      _MARGIN_ACTIVITY_MAX))

    s.margin_activity = num(df, "growth_edge_strain_tip", s.margin_activity)
    s.longitudinal_growth_bias = num(df, "longitudinal_curve", s.longitudinal_growth_bias)
    # 档案已有的「上下表皮分化差」⇒ 内核的横向曲率 polarity_ad_ab ✓
    # （docs/10 §3.1.7 的 cup_depth/cup_shape 是**效果**参数 ✓，
    #   而 polarity_ad_ab 是**机制**参数 ⇒ 二者并存，各管各的 ✓）
    s.polarity_ad_ab = num(df, "growth_adaxial_abaxial_diff", s.polarity_ad_ab)
    s.twist_gradient = num(df, "twist", s.twist_gradient)
    # ⚠ 2026-11-09 接线：draw 档案的 `deformation.thickness` 是**相对 ref_length 的比例**
    #   （schema default 0.015），生产路径用绝对值 thickness_center_mm（mm）。
    #   为**不改变既有几何**，按「相对默认值的倍数」映射：thickness == 默认 ⇒ 倍数 1.0。
    _th_rel = df.get("thickness")
    if _th_rel is not None:
        try:
            _ratio = float(_th_rel) / 0.015
            s.thickness_center_mm = s.thickness_center_mm * min(max(_ratio, 0.05), 20.0)
        except (TypeError, ValueError):
            pass
    # 边缘权重指数（docs/10 §3.1：deformation.growth_edge_weight_exponent）
    s.edge_weight_exponent = num(df, "growth_edge_weight_exponent", s.edge_weight_exponent)
    s.thickness_center_mm = num(df, "thickness_center_mm", s.thickness_center_mm)
    s.thickness_tip_ratio = num(df, "thickness_tip_decay", 1.0 - s.thickness_tip_ratio)
    s.thickness_tip_ratio = 1.0 - s.thickness_tip_ratio

    s.vein_primary_count = int(num(vn, "vein_count_multiplier", 1.0) * 5) or s.vein_primary_count
    s.vein_branch_orders = int(vn.get("vein_branch_count") or s.vein_branch_orders)
    s.vein_density = num(vn, "reticulation_density", s.vein_density)

    # ⚠ 档案里**没有** `gradient_stops`（那是 web 预设的字段 ✗）⇒
    #   档案的基色在 `color.base_color` / `color.color_base` ⇒ 桥必须读它们
    #   （实测：档案路的 base_color_hsl 落回默认 (3,4,2) ⇒ 颜色整个丢了 ✗）
    def _hsl_of(node):
        if not isinstance(node, dict):
            return None
        if "h" in node:
            return (float(node["h"]), float(node.get("s", 0.0)), float(node.get("l", 0.0)))
        return None
    stops = c.get("gradient_stops")
    if isinstance(stops, list) and stops:
        mid = stops[len(stops) // 2]
        s.base_color_hsl = (float(mid.get("h", s.base_color_hsl[0])),
                            float(mid.get("s", s.base_color_hsl[1])),
                            float(mid.get("l", s.base_color_hsl[2])))
    else:
        # ⚠ 优先取**声明基色** `color.base_color`（档案的"主色" ✓），
        #   `color.color_base` 是**渐变**的基端（语义不同 ✗）
        _bc = _hsl_of(c.get("base_color")) or _hsl_of(c.get("color_base"))
        if _bc is not None:
            s.base_color_hsl = _bc
        _ac = _hsl_of(c.get("color_apex"))
        if _ac is not None:
            s.throat_color_hsl = _ac
    # ⚠ 档案的色素字段与内核的 pigment_* 语义对应（此前没映射 ⇒ 档案路的
    #   色素全走默认 ✗）：gradient_mode ⇔ pigment_pattern ✓
    #   darken_amount ⇔ pigment_concentration ✓（同为 0–1 的"色素浓度"✓）
    _pg = c.get("pigment_gradient_mode")
    if isinstance(_pg, str) and _pg:
        # ⚠ 两套词表不同（档案：base_heavy/apex_heavy/center_heavy ✓
        #   内核：uniform/base_heavy/tip_heavy/margin_heavy/vein_heavy/throat_distinct ✓）
        _pg_map = {"base_heavy": "base_heavy", "apex_heavy": "tip_heavy",
                   "center_heavy": "uniform", "throat_distinct": "throat_distinct",
                   "margin_heavy": "margin_heavy", "vein_heavy": "vein_heavy"}
        _mapped = _pg_map.get(_pg)
        if _mapped:
            s.pigment_pattern = _mapped
    _pc = c.get("pigment_darken_amount")
    if _pc is not None:
        s.pigment_concentration = float(_pc)
    s.pigment_class = c.get("pigment_class") or s.pigment_class
    if isinstance(s.pigment_class, list):
        s.pigment_class = s.pigment_class[0] if s.pigment_class else "anthocyanin"

    # 长度（缺省取数据层值）
    s.length_mm = float(_d("morph.coef.length_mm"))
    return s
