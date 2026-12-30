# -*- coding: utf-8 -*-
"""花瓣 → 花朵 装配（植物学依据见 docs/92-flower-arrangement.md）。

**不是简单复制旋转**：花朵构型由两层植物学机制决定

  ① 花部排列 phyllotaxis —— 原基在花托上的**位置序列**
       whorl    轮状：同一半径、360/n 等分（多数双子叶）
       spiral   螺旋：连续原基间隔黄金角 137.5°（原始类群/多瓣花）
       alternate 互生：与相邻轮交错

  ② 花被卷叠式 aestivation —— 芽中花瓣**边缘谁压谁**
       valvate     镊合状：边缘相接，不重叠
       imbricate   覆瓦状：一片全外、一片全内，其余居中
       contorted   旋转状：每片一缘压下一片、另一缘被上一片压（风车状，最常见）
       quincuncial 五数覆瓦状：2 外 2 内 1 居中
       cochlear    螺卷状：一片最外，向内逐层包裹

  ③ 对称性 symmetry
       actinomorphic 辐射对称：n 重旋转对称
       zygomorphic  两侧对称：上下瓣形态/角度不同
"""
from __future__ import annotations

import numpy as np
from dataclasses import dataclass, field

from ._defaults import _d

__all__ = ["FlowerParams", "ASSEMBLY_KINDS", "AESTIVATIONS", "SYMMETRIES",
           "build_flower_placement"]


ASSEMBLY_KINDS = ("whorl", "spiral", "alternate")
AESTIVATIONS = ("auto", "valvate", "imbricate", "contorted", "quincuncial", "cochlear")
SYMMETRIES = ("actinomorphic", "zygomorphic")

GOLDEN_ANGLE = _d("flower.coef.golden_angle_deg")  # 度


# ------------------------------------------------------------------
# 参数适用性（单一事实源）
# ------------------------------------------------------------------
# 有些构型参数**只在特定组合下才有意义**（例：螺旋角只对螺旋排列有意义）。
# 以前这些参数在 preset 里写了值、引擎读了、但几何不变 ⇒ 表现为"假生效"。
# 现在由本模块统一声明适用条件：
#   · 检查器 / 工作流据此区分「真断链」与「本组合下不适用」
#   · preset 冲突检测据此提示"这个值写了也没用"

def overlap_mode(aestivation: str) -> str:
    """卷叠式 → `overlap_amount` 的作用通道。

    radial —— **分层式**：靠**着生半径错位**实现重叠（外层半径大 ⇒ 压在内层之上）
    edge   —— **等层式**（旋转状）：同层没法用半径分层 ⇒ 靠**边缘卷压**实现叠压
    none   —— **镊合状**：边缘相接、**本就不重叠** ⇒ overlap_amount 应为 0
    """
    if aestivation in ("imbricate", "quincuncial", "cochlear"):
        return "radial"
    if aestivation == "contorted":
        return "edge"
    return "none"


def _relax_applicable(fp) -> tuple:
    """relax_iters = 解算候选预算；**候选数 ≤ 预算** ⇒ 取多少都一样（不适用）。"""
    try:
        from .solver import candidate_count
        from ._defaults import _d
        n_cand = int(candidate_count(fp))
        budget = int(max(1, int(getattr(fp, "relax_iters", 3) or 3))
                      * float(_d("flower.coef.solver_attempt_per_relax")))
        ok = n_cand > budget
        return ok, ("需解算候选数(%d) > 预算(%d)；自转角模式 manual 时候选只有 %d 个"
                    % (n_cand, budget, n_cand))
    except Exception:
        return True, ""


def _has_curve(fp, which: str) -> bool:
    """花瓣是否带了**显式形状曲线**（纵向 / 横向）⇒ 对应滑杆被取代。"""
    key = "longitudinal_curve" if which == "longitudinal" else "transverse_curve"
    try:
        return bool(str(getattr(fp, key, "") or "").strip())
    except Exception:
        return False


def applicable_params(fp) -> dict:
    """{参数名: (是否适用, 说明)} —— 供 pipeline 区分「失效」与「不适用」。"""
    w = max(1, int(getattr(fp, "whorls", 1)))
    lock = bool(getattr(fp, "symmetry_lock", True))
    return {
        "spiral_angle_deg": (
            fp.arrangement == "spiral",
            "需 arrangement=spiral（叶序螺旋角）；卷叠式不改变方位角分配"),
        "zygomorphy": (
            fp.symmetry == "zygomorphic",
            "需 symmetry=zygomorphic；辐射对称花没有两侧对称量"),
        "symmetry": (
            abs(float(getattr(fp, "zygomorphy", 0.0) or 0.0)) > 1e-12,
            "需 zygomorphy ≠ 0（否则改成两侧对称也没有不对称量）"),
        "overlap_amount": (
            overlap_mode(effective_aestivation(fp)) != "none",
            "镊合状(valvate)边缘相接不重叠 ⇒ 该值应为 0"),
        # 轮间自适应开启 ⇒ 下面 4 个手动滑杆被**自动派生值**取代（docs/10 §3.1.9）
        "whorl_angle_step_deg": (
            w > 1 and not bool(getattr(fp, "whorl_auto", True)),
            "需 whorls>1 且关闭「轮间自适应」"),
        "whorl_scale_step": (
            w > 1 and not bool(getattr(fp, "whorl_auto", True)),
            "需 whorls>1 且关闭「轮间自适应」"),
        "whorl_tilt_step_deg": (
            w > 1 and not bool(getattr(fp, "whorl_auto", True)),
            "需 whorls>1 且关闭「轮间自适应」"),
        "whorl_z_step": (
            w > 1 and not bool(getattr(fp, "whorl_auto", True)),
            "需 whorls>1 且关闭「轮间自适应」"),
        "tilt_jitter_deg": (not lock, "需 symmetry_lock=0"),
        # 形状曲线 vs 滑杆（docs/10 §3.1.7）：曲线串非空 ⇒ 对应滑杆被取代
        "longitudinal_growth_bias": (not _has_curve(fp, "longitudinal"),
                                     "需 longitudinal_curve 为空（曲线模式取代滑杆）"),
        "longitudinal_bend_pos": (not _has_curve(fp, "longitudinal"),
                                  "需 longitudinal_curve 为空（曲线模式取代滑杆）"),
        "lateral_growth_bias": (not _has_curve(fp, "transverse"),
                                "需 transverse_curve 为空（曲线模式取代滑杆）"),
        # 收拢分布指数：只有真的收拢时才有意义
        "petal_tip_inward_exp": (
            abs(float(getattr(fp, "petal_tip_inward_ratio", 0.0) or 0.0)) > 1e-12,
            "需 petal_tip_inward_ratio ≠ 0（不收拢时分布指数无意义）"),
        # 正反面色差：花瓣是**单面**网格 ⇒ 背面不参与渲染
        "ad_ab_color_ratio": (False,
                              "花瓣为单面网格 ⇒ 背面色差只在双面网格（叶）上可见"),
        # 解算松弛：= 解算**候选预算**；候选数 ≤ 预算时无差别
        "relax_iters": _relax_applicable(fp),
    }


def roll_signs(aestivation: str, n: int, whorls: int):
    """卷叠式 → 每片花瓣左右边缘的卷曲方向 σ_L, σ_R ∈ {-1,0,+1}。

    +1 = 该缘卷向外（压在邻居之上）
    -1 = 该缘卷向内（被邻居压住）
     0 = 不卷（镊合状边缘只是相接）
    """
    total = n * whorls
    rl = np.zeros(total)
    rr = np.zeros(total)
    if aestivation == "valvate":
        return rl, rr
    if aestivation == "contorted":
        # 每片：左缘外、右缘内 → 整体形成风车
        rl[:] = 1.0
        rr[:] = -1.0
    elif aestivation == "imbricate":
        # 一片全外、一片全内，其余不相压
        rl[0] = rr[0] = 1.0
        if total > 1:
            rl[1] = rr[1] = -1.0
    elif aestivation == "quincuncial":
        # 五数覆瓦：2 外、2 内、1 居中；与 _overlap_signs 同一排序。
        pattern = [1.0, 1.0, -1.0, -1.0, 0.0]
        for i in range(total):
            rl[i] = rr[i] = pattern[i % 5]
    elif aestivation == "cochlear":
        ranks = np.linspace(1.0, -1.0, total) if total > 1 else np.array([0.0])
        rl[:] = ranks
        rr[:] = ranks
    return rl, rr


@dataclass
class FlowerParams:
    petal_count: int = 5                 # 花被数（merosity，最大 100）
    arrangement: str = "whorl"           # 花部排列
    # ⚠ 2026-11-06 振东（默认模型「花瓣扭着插进花心」）：默认曾为 "contorted"
    #   ⇒ 默认五数花全部旋转状（schemas/_preset_required.json 已记为缺陷）。
    #   改为 "valvate"（镊合状，边缘相接不重叠）⇒ 默认模型的花瓣不再螺旋自转。
    aestivation: str = "valvate"        # 花被卷叠式（默认镊合状：边缘相接不重叠；auto = 按「枚数 × 轮数」自动解析）
    # **轮间自适应**（docs/10 §3.1.9）：按植物学规则由「枚数 × 轮数」派生
    # 逐轮的错位角 / 缩放 / 张开角 / 着生高度 / 叠压 ⇒ 手动轮间滑杆自动失效。
    whorl_auto: bool = True
    # 轮间**着生高度分布**（flat=同高 / dome=隆起内轮渐高 / cup=杯壁 / staggered=交错）
    # ⚠ 总升高有预算上限（≤0.14×瓣长）⇒ 20 轮也不会把内轮抬成台阶
    whorl_z_mode: str = "flat"
    whorls: int = 1                      # 轮数（最大 5）
    symmetry: str = "actinomorphic"      # 对称性
    opening_angle_deg: float = _d("flower.coef.opening_angle_deg")      # 花瓣张开角（0=闭合，90=平展）
    insertion_radius: float = _d("flower.coef.insertion_radius")      # 着生半径 / 瓣长
    spiral_angle_deg: float = GOLDEN_ANGLE
    overlap_amount: float = _d("flower.coef.overlap_amount")         # 卷叠造成的径向错位（/瓣长）
    whorl_scale_step: float = _d("flower.coef.whorl_scale_step")       # 内轮缩放（适度缩小可减小圈间高度）
    whorl_tilt_step_deg: float = 0.0     # 圈间仰角差（0=同仰角，实测最优）
    whorl_z_step: float = _d("flower.coef.whorl_z_step")           # 圈间着生高度（/瓣长）：花托隆起
    whorl_angle_step_deg: float = -1.0   # 相邻轮角度偏移；-1 = 自动(360/2n)
    tilt_jitter_deg: float = 0.0         # 单瓣角度抖动（0=严格轴对称）
    symmetry_lock: bool = True           # 锁定轴对称：强制抖动=0、卷叠取对称型
    zygomorphy: float = _d("flower.coef.zygomorphy")             # 两侧对称强度
    roll_gain: float = _d("flower.coef.roll_gain")               # 边缘卷曲量倍率（× 厚度）
    self_rotation_deg: float = 0.0       # 沿自身中脉轴自转角（度）
    # 默认 **manual**（docs/93 v7 口径）：严格用 `self_rotation_deg` 的值
    #   → 滑杆真正控制「绕**花瓣自身中脉轴（局部 Y）**的自转」。
    #   auto = 解算器在 sr0+k·5° 上自己搜（折扇叠瓦避同圈穿插），
    #   会覆盖滑杆值 —— 需要避穿插时可在 Web 端下拉手动切到 auto。
    self_rotation_mode: str = "manual"
    # **花被片沿长的向内弯曲**（incurved / connivent）——郁金香/百合杯状花冠的关键。
    # 0 = 平直（旧行为，无回归）；正值 = 先端向花轴内侧卷。植学术语见
    # docs/102-tulip-perianth.md：perigone cyathiform, tepala erecto-conniventia。
    tip_incurvature_deg: float = _d("flower.coef.tip_incurvature_deg")
    # **花被片横向内凹**（cupped / cucullate）——杯状花冠的第二个关键自由度。
    # 每片沿**宽度**方向弯成槽形，六片才能围成筒；否则只是六块平板互相穿插。
    # 0 = 平直（旧行为，无回归）；正值 = 两侧边向近轴面抬起。
    petal_cup_deg: float = _d("flower.coef.petal_cup_deg")
    # **花瓣上部相对花轴的偏移方向**（只改径向，**不动垂直位置**）。
    # 正值 = 上部向花轴**收拢**（越靠先端收得越多 → 聚拢成杯/花苞状）；
    # 负值 = 上部向外张（平展碗状）。
    # 与 `longitudinal_growth_bias`（纵向生长差，管的是**拱形/卷曲**）互补：
    # 一个管"弯不弯"，一个管"往哪偏"。
    petal_tip_inward_ratio: float = _d("flower.coef.petal_tip_inward_ratio")
    # 收拢量沿瓣长的分布指数（越大越集中在先端）；1 = 线性
    petal_tip_inward_exp: float = _d("flower.coef.petal_tip_inward_exp")
    petal_width_scale: float = 1.0       # 花瓣横向缩放（花苞期纵向卷紧）
    relax_iters: int = 3                 # 穿插松弛迭代次数（0=关闭）
    seed: int = 20261102


def _overlap_signs(aestivation: str, n: int, whorls: int) -> np.ndarray:
    """卷叠式 → 每片花瓣的径向层级（+1 最外 / 0 中 / -1 最内）。

    这是"谁压谁"的量化：外层花瓣半径更大，物理上压在里层之上。
    """
    total = n * whorls
    s = np.zeros(total, dtype=np.float64)

    if aestivation == "valvate":
        return s                                    # 全部同层，边缘相接

    if aestivation == "imbricate":
        # 一片全外、一片全内，其余居中
        s[0] = 1.0
        if total > 1:
            s[1] = -1.0
        return s

    if aestivation == "contorted":
        # 旋转状：**每片花瓣地位等价**（都是一缘压人、一缘被压），
        # 所以径向层级必须**全相同** → 保持 n 重旋转对称。
        # 风车效果由「自转角 + 边缘卷曲方向」制造，不靠奇偶交替。
        # （旧实现用 [+0.55,-0.55,...] 只在偶数 n 下对称，n=5 必然偏）
        return np.zeros(total)

    if aestivation == "quincuncial":
        # 五数：2 外、2 内、1 居中
        pattern = [1.0, 1.0, -1.0, -1.0, 0.0]
        for i in range(total):
            s[i] = pattern[i % 5]
        return s

    if aestivation == "cochlear":
        # 螺卷状：从最外到最内单调递减
        if total == 1:
            return s
        s = np.linspace(1.0, -1.0, total)
        return s

    return s


def _whorl_plan(fp: FlowerParams) -> dict:
    """轮间自适应方案（植物学规则，单一事实源）。"""
    from .whorl_rules import derive_whorl_plan
    return derive_whorl_plan(int(fp.petal_count), int(fp.whorls),
                             float(fp.opening_angle_deg),
                             str(getattr(fp, "whorl_z_mode", "flat")))


def effective_aestivation(fp: FlowerParams) -> str:
    """生效的卷叠式：自适应开启时按 n/轮数 纠正非法组合（n<5 的 contorted 会自交叠穿）。"""
    from .whorl_rules import resolve_aestivation
    if not bool(getattr(fp, "whorl_auto", True)):
        return str(fp.aestivation)
    return resolve_aestivation(int(fp.petal_count), int(fp.whorls), str(fp.aestivation))


def build_whorl_placement(fp: FlowerParams, w: int,
                          tilt_step: float = None, scale_step: float = None,
                          width_scale: float = None, rng=None) -> list:
    """生成**单独一圈**的放置参数（供逐圈解算使用）。

    圈级参数 tilt_step / scale_step 可被解算器覆写 —— 同一圈所有花瓣共享，
    所以调整不会破坏 n 重旋转对称（花保持圆）。
    """
    if rng is None:
        rng = np.random.default_rng(fp.seed + w * 7919)
    # 对称锁定：抖动归零
    jit = 0.0 if getattr(fp, "symmetry_lock", True) else float(fp.tilt_jitter_deg)
    n = max(1, int(fp.petal_count))
    whorls = max(1, int(fp.whorls))
    total = n * whorls
    # 轮间角偏移：-1 表示自动取半个扇区（错位排列），0 = 对位
    # ── 轮间关系：自适应（植物学规则）优先 ─────────────────────────────
    _auto = bool(getattr(fp, "whorl_auto", True))
    _plan = None
    if _auto:
        _plan = _whorl_plan(fp)                       # 逐轮派生
        _wk = _plan["whorls_plan"][min(w, len(_plan["whorls_plan"]) - 1)]
        ang_step = float(_wk["angle_offset_deg"])
        scale_whorl = float(_wk["scale"])
        tilt_whorl = float(_wk["tilt_deg"])
        z_whorl = float(_wk["z_ratio"])
        ov_gain = float(_wk["overlap_gain"])
    else:
        was_ = float(fp.whorl_angle_step_deg)
        ang_step = (180.0 / n) if was_ < 0 else was_   # 结构常数：度制半圈换算
        scale_whorl = float(scale_step if scale_step is not None
                            else fp.whorl_scale_step) ** w
        tilt_whorl = float(fp.opening_angle_deg
                           - w * (fp.whorl_tilt_step_deg if tilt_step is None else tilt_step))
        z_whorl = float(getattr(fp, "whorl_z_step",
                                _d("flower.coef.whorl_auto_z_step"))) * w
        ov_gain = 1.0
    self_rot = getattr(fp, "self_rotation_deg", 0.0)
    width_scale = 1.0 if width_scale is None else float(width_scale)

    aest = effective_aestivation(fp)
    signs = _overlap_signs(aest, n, whorls)
    rl, rr = roll_signs(aest, n, whorls)

    out = []
    for k in range(n):
        i = w * n + k

        # ---------- ① 方位角 ----------
        if fp.arrangement == "spiral":
            # 只有**螺旋排布**（phyllotaxis）才按螺旋角递进。
            # 螺卷状花被（cochlear）是**边缘压叠**图案（如豌豆、旱金莲），
            # 不是叶序 ⇒ 仍按 360/n 等分（2026-11-07 修：旧实现套了 137.5°，
            # 5 枚时相邻间隔变成 137.5/82.5 ⇒ 形态不成立、看着像某片花瓣"跑偏"）
            ang = (k + w * n) * fp.spiral_angle_deg
        elif fp.arrangement == "alternate":
            ang = (k / n) * 360.0 + w * (180.0 / n)   # 结构常数：度制整圈/半圈换算
        else:
            ang = (k / n) * 360.0
        ang += float(_wk["angle_offset_deg"]) if _auto else (w * ang_step)
        if aest == "contorted":
            ang += 180.0 / n * 0.5   # 结构常数：半个扇区错位
        ang += float(rng.normal(0.0, jit))

        # ---------- ② 张开角：内圈更直立 ----------
        tilt = tilt_whorl
        if fp.symmetry == "zygomorphic":
            rel = np.deg2rad(ang)
            tilt += fp.zygomorphy * _d("flower.coef.zygomorphy_tilt_deg") * np.cos(rel)
        tilt = float(np.clip(tilt + rng.normal(0.0, jit), -10.0, 100.0))

        # ---------- ③ 半径：同轮共用着生环，卷叠只作用于瓣缘 ----------
        # 覆瓦/五数覆瓦/螺卷是**瓣缘谁压谁**，不是把某一片的基部整片搬离
        # 花轴。旧实现把 signs 同时加到 radius 与 tilt 上，导致同轮总有一片
        # 被甩到更外圈；现统一着生半径与轮级张开角，保留 signs 供层序/瓣缘
        # 卷曲使用，从几何上消除单瓣偏心。
        radius = float(fp.insertion_radius)

        # ---------- ④ 缩放：内圈更小 ----------
        sc = float(scale_whorl)
        if fp.symmetry == "zygomorphic":
            sc *= 1.0 + _d("flower.coef.zygomorphy_scale_gain") * fp.zygomorphy * np.cos(np.deg2rad(ang))

        out.append({
            "angle_deg": float(ang), "tilt_deg": tilt,
            "radius": radius, "scale": sc,
            "whorl": w,
            # 契约 A-04（docs/01 §5.7）：`whorl_index` 必须连续（1,2,3…）且不跳号。
            # `whorl` 是 0-based 的内部索引；对外契约用 1-based 的 `whorl_index`。
            "whorl_index": w + 1,
            "is_outer": w == 0,
            "width_scale": width_scale,
            "z_offset_ratio": float(z_whorl),
            "self_rot_deg": float(self_rot) * (1.0 if k % 2 == 0 else 1.0),

            "roll_l": float(rl[i]), "roll_r": float(rr[i]),
            "z_layer": float(signs[i]) - 0.5 * w,
        })
    return out


def build_flower_placement(fp: FlowerParams) -> list:
    """全部圈的放置参数（未解算版本，向后兼容）。"""
    out = []
    for w in range(max(1, int(fp.whorls))):
        out.extend(build_whorl_placement(fp, w))
    return out


def apply_placement(positions: np.ndarray, placement: dict,
                    length_mm: float, V=None,
                    inward_ratio: float = 0.0, inward_exp: float = 2.0) -> np.ndarray:
    """把单片花瓣的顶点变换到花上的位置。

    花瓣局部坐标：基部在原点，沿 +Y 伸展，面朝 +Z（**近轴面**）。
    步骤：翻面 → 向外倾斜 → 绕花轴旋转 → 径向平移 → 径向收拢。

    **翻面（⓪）**：绕瓣长轴（Y）转 180°，即 (x,y,z)→(−x,y,−z)。
        为什么必须翻：花瓣的**近轴面是 +Z**（中脉凹槽在这一侧 ——
        `engine/morph/fields.py` 里 `z_groove` 让中线 z 变低，从 +Z 看是槽）。
        若不翻，+Z 法线在放置后**径向朝外**，等于把近轴面摆到了花外侧，
        凹槽（中脉）朝外 —— **花瓣正反面反了**（2026-11-03 振东指出，
        判定依据正是「从叶脉凹的方向看」）。
        翻面是**真旋转**（det=+1），不改变面绕序，法线同步翻即可。
    """
    P = np.asarray(positions, dtype=np.float64).copy()

    # ⓿ 翻面：绕瓣长轴转 180°（法线用同一映射，见 build_flower._rot_normals）
    P[:, 0] *= -1.0
    P[:, 2] *= -1.0

    # ⓿ **沿自身中脉轴自转**（折扇式叠瓦：相邻花瓣绕各自长轴错开，
    #    叶片像扇骨一样互相错位，不穿插）
    sr = float(placement.get("self_rot_deg", 0.0))
    if abs(sr) > 1e-9:
        a0 = np.deg2rad(sr)
        c0, s0 = np.cos(a0), np.sin(a0)
        Xa = P[:, 0] * c0 + P[:, 2] * s0
        Za = -P[:, 0] * s0 + P[:, 2] * c0
        P[:, 0] = Xa
        P[:, 2] = Za

    # ① 倾斜（绕 X 轴，使 +Y 偏向 +Z）
    t = np.deg2rad(placement["tilt_deg"])
    ct, st = np.cos(t), np.sin(t)
    X = P[:, 0]
    Y = P[:, 1]
    Z = P[:, 2]
    X1 = X
    Y1 = Y * ct - Z * st
    Z1 = Y * st + Z * ct

    # ② 绕花轴（Y）旋转
    a = np.deg2rad(placement["angle_deg"])
    ca, sa = np.cos(a), np.sin(a)
    X2 = X1 * ca + Z1 * sa
    Z2 = -X1 * sa + Z1 * ca
    Y2 = Y1

    # ③ 缩放（width_scale 只收窄横向，保持长度）
    s = placement["scale"]
    ws = float(placement.get("width_scale", 1.0))
    X2 *= s * ws
    Y2 *= s
    Z2 *= s

    # ④ 圈间高度偏移（花托隆起，内圈着生更高）
    Y2 += float(placement.get("z_offset_ratio", 0.0)) * length_mm

    # ⑤ 径向平移（着生点）
    r = placement["radius"] * length_mm
    # 该片花瓣的方位方向
    X2 += r * sa
    Z2 += r * ca

    # ⑥ **径向收拢**：把花瓣**上部**朝花轴拉，**垂直位置（Y2）不动**。
    #    收拢量随沿瓣长坐标 v 增大 → 越靠先端聚拢越多（花苞/杯状）。
    if abs(float(inward_ratio)) > 1e-12 and V is not None:
        rr = np.hypot(X2, Z2)
        vv = np.clip(np.asarray(V, dtype=np.float64), 0.0, 1.0) ** float(inward_exp)
        dr = float(inward_ratio) * length_mm * vv
        nr = np.maximum(rr - dr, 1e-6)
        k = np.where(rr > 1e-9, nr / np.maximum(rr, 1e-9), 1.0)
        X2 = X2 * k
        Z2 = Z2 * k

    return np.stack([X2, Y2, Z2], axis=-1)
