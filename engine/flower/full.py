# -*- coding: utf-8 -*-
"""完整花朵装配：花梗 → 花托 → 花瓣 → 雄蕊 → 雌蕊。

所有器官共享同一套顶点通道约定（docs/94）。
"""
from __future__ import annotations

import numpy as np
from dataclasses import dataclass

from ..morph.sources import Sources
from ._defaults import _d
from .assemble import FlowerParams
from .build_flower import build_flower_mesh
from .organs import (OrganMesh, merge, build_receptacle, build_pedicel,
                     build_stamens, build_pistil, build_nectary, build_ovules,
                     build_bract, build_organ_card, weld_meshes,
                     RECEPTACLE_SHAPES, ANTHER_ATTACH, STIGMA_TYPES, OVARY_POS,
                     PLACENTATION)

__all__ = ["FlowerOrganParams", "build_full_flower"]

PED_NTHETA = 24        # 花梗/花托接缝环的分段数（必须一致才能焊接）


@dataclass
class FlowerOrganParams:
    # ---- 花托 ----
    receptacle_shape: str = "domed"
    receptacle_radius_mm: float = _d("flower.coef.receptacle_radius_mm")
    receptacle_height_mm: float = _d("flower.coef.receptacle_height_mm")
    receptacle_color_hsl: tuple = tuple(_d("flower.coef.receptacle_color_hsl"))
    # ---- 花梗 ----
    pedicel_length_mm: float = _d("flower.coef.pedicel_length_mm")
    pedicel_radius_mm: float = _d("flower.coef.pedicel_radius_mm")
    pedicel_bend_deg: float = 0.0      # 花梗弯曲：0=昂头 90=侧向 170=垂吊
    pedicel_color_hsl: tuple = tuple(_d("flower.coef.pedicel_color_hsl"))
    # ---- 雄蕊 ----
    stamen_count: int = 5
    stamen_whorls: int = 1
    stamen_arrangement: str = "whorl"
    filament_length_mm: float = _d("flower.coef.filament_length_mm")
    filament_curve: float = _d("flower.coef.filament_curve")
    filament_radius_mm: float = _d("flower.coef.filament_radius_mm")
    anther_length_mm: float = _d("flower.coef.anther_length_mm")
    anther_width_mm: float = _d("flower.coef.anther_width_mm")
    anther_attach: str = "dorsifixed"
    anther_color_hsl: tuple = tuple(_d("flower.coef.anther_color_hsl"))
    filament_color_hsl: tuple = tuple(_d("flower.coef.filament_color_hsl"))
    stamen_insertion_ratio: float = _d("flower.coef.stamen_insertion_ratio")
    # ---- 雌蕊 ----
    carpel_count: int = 1
    ovary_length_mm: float = _d("flower.coef.ovary_length_mm")
    ovary_width_mm: float = _d("flower.coef.ovary_width_mm")
    style_length_mm: float = _d("flower.coef.style_length_mm")
    style_curve: float = 0.0
    stigma_type: str = "capitate"
    stigma_size_mm: float = _d("flower.coef.stigma_size_mm")
    ovary_position: str = "superior"
    ovary_color_hsl: tuple = tuple(_d("flower.coef.ovary_color_hsl"))
    style_color_hsl: tuple = tuple(_d("flower.coef.style_color_hsl"))
    stigma_color_hsl: tuple = tuple(_d("flower.coef.stigma_color_hsl"))
    # ---- 萼片 calyx（复用花瓣生成器）----
    show_calyx: bool = True
    n_sepal: int = 5
    calyx_scale: float = _d("flower.coef.calyx_scale")
    calyx_opening_deg: float = _d("flower.coef.calyx_opening_deg")
    calyx_color_hsl: tuple = tuple(_d("flower.coef.calyx_color_hsl"))
    # ---- 萼片形状（植物学：萼片是叶状器官，基部宽阔、顶端尖锐）----
    calyx_base_shape: str = "truncate"    # 基部形状：truncate=宽平 / rounded=圆 / cuneate=楔形（窄）
    calyx_apex_shape: str = "acute"       # 顶端形状
    calyx_width_ratio: float = _d("flower.coef.calyx_width_ratio")  # 形态系数：宽/长比，取值域 0.2~1.2
    calyx_base_width: float = _d("flower.coef.calyx_base_width")        # **基部宽度 / 最大宽度**（支撑逻辑：基部不能是尖）
    calyx_vein_count: int = 5
    # ---- 蜜腺 nectary ----
    show_nectary: bool = False
    nectary_radius_mm: float = _d("flower.coef.nectary_radius_mm")
    nectary_height_mm: float = _d("flower.coef.nectary_height_mm")
    nectary_color_hsl: tuple = tuple(_d("flower.coef.nectary_color_hsl"))
    # ---- 胚珠 / 胎座式 ----
    show_ovules: bool = False
    placentation: str = "axile"
    ovule_count: int = 12
    ovule_size_mm: float = _d("flower.coef.ovule_size_mm")
    ovule_color_hsl: tuple = tuple(_d("flower.coef.ovule_color_hsl"))
    # ---- 苞片 bract ----
    show_bract: bool = False
    bract_count: int = 1
    bract_length_mm: float = _d("flower.coef.bract_length_mm")
    bract_width_ratio: float = _d("flower.coef.bract_width_ratio")
    bract_angle_deg: float = _d("flower.coef.bract_angle_deg")
    bract_color_hsl: tuple = tuple(_d("flower.coef.bract_color_hsl"))
    # ---- 花器官渲染档（docs/216 §14）----
    #   mesh     : 实体花器官（雄蕊/雌蕊逐个建，现状）
    #   pom_card : 花器官合成一张卡（3 片交叉 = 6 tri），viewer 里视差着色
    #   （sdf 档 2026-11-24 废弃下线，见 docs/197）
    organ_render: str = "mesh"
    organ_card_tex: str = ""
    organ_card_planes: int = 3
    organ_card_width_ratio: float = _d("flower.coef.organ_card_width_ratio")
    # ---- 开关 ----
    show_receptacle: bool = True
    show_pedicel: bool = True
    show_stamens: bool = True
    show_pistil: bool = True


def applicable_organ_params(op) -> dict:
    """器官参数的**适用条件**（show_* 开关 / 形态分支）—— 单一事实源。

    例：`show_calyx=False` 时，萼片的所有尺寸参数都不会进网格
    ⇒ 它们不是"断链"，而是"当前组合下不适用"。
    检查器据此把这类参数单独归类，别混进"假生效"。
    """
    calyx = bool(getattr(op, "show_calyx", True))
    nect = bool(getattr(op, "show_nectary", False))
    ovul = bool(getattr(op, "show_ovules", False))
    stam = bool(getattr(op, "show_stamens", True))
    pist = bool(getattr(op, "show_pistil", True))
    recep = bool(getattr(op, "show_receptacle", True))
    bract = bool(getattr(op, "show_bract", False))
    pedi = bool(getattr(op, "show_pedicel", True))
    ped_len = float(getattr(op, "pedicel_length_mm", 0.0) or 0.0)
    ped_on = pedi and ped_len > 0.05
    stigma_lobed = str(getattr(op, "stigma_type", "capitate")) == "lobed"
    out = {}
    for k in ("n_sepal", "calyx_scale", "calyx_opening_deg", "calyx_base_shape",
              "calyx_apex_shape", "calyx_width_ratio", "calyx_base_width",
              "calyx_vein_count"):
        out[k] = (calyx, "需 show_calyx=True")
    for k in ("nectary_radius_mm", "nectary_height_mm"):
        out[k] = (nect, "需 show_nectary=True")
    for k in ("ovule_count", "ovule_size_mm", "placentation"):
        out[k] = (ovul, "需 show_ovules=True")
    out["carpel_count"] = (ovul or stigma_lobed,
                           "需 show_ovules=True 或 stigma_type=lobed（柱头分瓣数）")
    for k in ("pedicel_length_mm", "pedicel_radius_mm"):
        out[k] = (ped_on, "需 show_pedicel=True 且 pedicel_length_mm > 0.05")
    out["pedicel_bend_deg"] = (ped_on, "需 show_pedicel=True 且 pedicel_length_mm > 0.05")
    out["show_pedicel"] = (ped_on, "需 pedicel_length_mm > 0.05（柄长为 0 时不建花柄）")
    for k in ("stamen_count", "stamen_whorls", "stamen_arrangement",
              "filament_length_mm", "filament_curve", "filament_radius_mm",
              "anther_length_mm", "anther_width_mm", "anther_attach",
              "stamen_insertion_ratio"):
        out[k] = (stam, "需 show_stamens=True")
    for k in ("ovary_length_mm", "ovary_width_mm", "style_length_mm",
              "style_curve", "stigma_type", "stigma_size_mm",
              "ovary_position"):
        out[k] = (pist, "需 show_pistil=True")
    for k in ("bract_count", "bract_length_mm", "bract_width_ratio",
              "bract_angle_deg"):
        out[k] = (bract, "需 show_bract=True")
    # 花托：`show_receptacle=True` 才建 ⇒ 三个花托参数都只在它为真时有作用对象
    out["receptacle_shape"] = (recep, "需 show_receptacle=True")
    out["receptacle_height_mm"] = (recep, "需 show_receptacle=True")
    out["receptacle_radius_mm"] = (recep, "需 show_receptacle=True")
    return out


def _from_petal_mesh(m) -> OrganMesh:
    o = OrganMesh(m.positions, m.faces, m.normals, m.albedo,
                  m.rough, m.trans, m.sheen, m.spec, m.tint, m.thickness,
                  kind="petals")
    # **花瓣 α 卡**（docs/216 §13）：把卡信息与 UV 一起带进合并网格，
    # 导出器据此把花瓣面单独归到 petal_quad 材质组（花器官仍走 flower 材质）。
    for _k in ("petal_quad",):
        if hasattr(m, _k):
            setattr(o, _k, dict(getattr(m, _k)))
            # 卡模式必须带 UV（否则 merge 之后花瓣面没有 vt，只能整朵走顶点色）
            _uv = getattr(m, "uvs", None)
            if _uv is not None:
                import numpy as _np
                o.uvs = _np.asarray(_uv, dtype="float64").reshape(-1, 2)
    return o


def build_full_flower(s: Sources, fp: FlowerParams, op: FlowerOrganParams,
                      maturity=None):
    """装配完整花朵。

    几何约定：花梗向下（y<0），花托 0..H，花瓣/雄蕊/雌蕊着生在花托顶部。

    ⚠ **花朵级缓存**（docs/139 分层模型链）：同一组 (花瓣几何, 构型, 器官)
    ⇒ **返回同一份网格的克隆**，不重新装配。
    ⇒ 花序里的每一朵花 = 花朵 tab 那一份的克隆 ⇒ 两个 tab 逐位一致。
    """
    from .cache import sig, obj_dict, flower_cache
    from .organs import clone_mesh
    from ..mesh import lod as _lod
    from . import lowpoly as _lp
    # ⚠ lod 比率必须进缓存键：否则第一次 dec=1 装配的结果会一直被复用 ⇒
    #   「花瓣减面不继承到花朵」的第二个原因（实测 /api/flower-full dec=0.25 面数不变）
    _key = sig({"s": obj_dict(s), "fp": obj_dict(fp), "op": obj_dict(op),
                "maturity": maturity, "lod": round(_lod.get_ratio(), 4),
                "lp": _lp.fingerprint()})
    _hit = flower_cache.get(_key)
    if _hit is not None:
        return clone_mesh(_hit)
    _m = _build_full_flower_uncached(s, fp, op, maturity)
    flower_cache.put(_key, _m)
    return clone_mesh(_m)


def _build_full_flower_uncached(s: Sources, fp: FlowerParams, op: FlowerOrganParams,
                                 maturity=None):
    """（未缓存的）花朵装配本体。"""
    # ---------- 成熟度轴（seed 派生）----------
    # 形态语言沿用**曲线模式**（郁金香经验）：成熟度只调"开合"，
    # 不做 bud.py 那种"缩窄+缩短"的假花苞。
    if maturity is not None and float(maturity) < 0.999:
        import copy as _cp
        m_ = float(np.clip(float(maturity), 0.0, 1.0))
        s, fp, op = _cp.copy(s), _cp.copy(fp), _cp.copy(op)
        _closed = float(_d("flower.coef.maturity_closed_angle_deg"))
        fp.opening_angle_deg = _closed + (float(fp.opening_angle_deg) - _closed) * m_
        _lr = float(_d("flower.coef.maturity_bud_length_ratio"))
        s.length_mm = float(s.length_mm) * (_lr + (1.0 - _lr) * m_)
        _cc = float(_d("flower.coef.maturity_closed_calyx_deg"))
        op.calyx_opening_deg = _cc + (float(op.calyx_opening_deg) - _cc) * m_
        _gm = float(_d("flower.coef.maturity_bud_green_mix")) * (1.0 - m_)
        if _gm > 0.0:
            _h, _sa, _li = s.base_color_hsl
            _ks = float(_d("flower.coef.maturity_green_sat_keep"))
            _kl = float(_d("flower.coef.maturity_green_light_keep"))
            s.base_color_hsl = (_h * (1.0 - _gm), _sa * (1.0 - _gm * _ks),
                                _li * (1.0 - _gm * _kl))

    flower_parts = []       # 花梗以上的所有器官（局部坐标：基部在原点，+Y 向上）
    stem_parts = []         # 花梗本身
    # **无萼片 ⇒ 不建花托**：花托外露要么被萼片包裹、要么被被片基部盖住；
    # 两者皆无时它就是花与茎之间那一截"光杆绿托"（2026-11-05 振东指出）。
    if not op.show_calyx:
        H = 0.0
    else:
        H = op.receptacle_height_mm if op.show_receptacle else 0.0

    # ============================================================
    # **数据流：从下往上（向顶 / acropetal）**
    # 植物学：花器官按 acropetal 顺序发生 —— 萼片最先、着生最低；
    #        花瓣次之；雄蕊再上；心皮最高（位于中心顶部）。
    # 所有器官的 Y 位置都由花托高度按此顺序派生，**不再手动指定**。
    # ============================================================
    y_att   = H                 # 花瓣着生面（沿用旧变量名，供花瓣整体平移）
    y_sepal = H * _d("flower.coef.organ_y_sepal_ratio")   # 萼片：最低、最外
    # **无萼片 ⇒ 花被片直接从花托基部着生**（花托不外露）
    # 依据：花托外露要么被萼片包裹（蔷薇科/菊科），要么被被片基部盖住（郁金香等）；
    #       两者皆无 ⇒ 露出一截"光杆绿托"（2026-11-05 振东指出的深绿分支）
    _y_petal_ratio = (0.0 if not op.show_calyx
                      else float(_d("flower.coef.organ_y_petal_ratio")))
    y_petal = H * _y_petal_ratio   # 花瓣：中
    y_stam  = H * _d("flower.coef.organ_y_stamen_ratio")   # 雄蕊：上
    y_pist  = H * _d("flower.coef.organ_y_pistil_margin")  # 雌蕊：最高、居中
    # ---------- **子房位置**（上位 / 下位）----------
    # 上位子房(superior)：子房在花瓣着生面**之上**（郁金香、百合）
    # 下位子房(inferior)：子房**沉进花托**、低于花瓣着生面（苹果、石榴）
    _ov_pos = str(getattr(op, "ovary_position", "superior"))
    if _ov_pos in ("inferior", "half"):
        # 下位(inferior)全沉、半下位(half)沉一半
        _f = 1.0 if _ov_pos == "inferior" else 0.5
        y_pist = y_pist - _f * float(getattr(op, "ovary_length_mm", 0.0) or 0.0)

    # ---------- 花梗（先建，提供花朵的着生点与朝向）----------
    ped_frame = None
    bend = 0.0
    if op.show_pedicel and op.pedicel_length_mm > 0.05:
        ped_mesh, ped_frame = build_pedicel(
            length_mm=op.pedicel_length_mm, radius_mm=op.pedicel_radius_mm,
            top_radius=op.pedicel_radius_mm * _d("flower.coef.pedicel_top_radius_ratio"),   # 轻微喇叭，不做接缝
            y_top=0.0, bend_deg=op.pedicel_bend_deg,
            base_dir=(0.0, 1.0, 0.0), bend_dir=(0.0, 0.0, 1.0),
            color_hsl=op.pedicel_color_hsl,
            n_theta=PED_NTHETA)
        stem_parts.append(ped_mesh)

    # ---- 花朵局部坐标系 → 世界坐标系的变换 ----
    # 注：花梗顶端标架 frame 里 V = cross(T,U)，导致 [U,T,V] 是**左手系**
    # (det = -1)，直接当旋转矩阵用会把法线翻向 → 全表面被当成背面 →
    # 菲涅尔透光项恒为 1 → 整朵花"泛光"。这里改用右手系 Rx 旋转。
    # frame 仍然返回，留给后续花茎装配用。
    if ped_frame is not None:
        T_w = ped_frame["pos"]
    else:
        T_w = np.zeros(3)
    bend = np.deg2rad(float(np.clip(op.pedicel_bend_deg, 0.0, 179.0)))
    R_w = np.eye(3)

    # ---------- 苞片（花下，最外层）----------
    if op.show_bract and op.bract_count > 0:
        flower_parts.append(build_bract(
            length_mm=op.bract_length_mm, width_ratio=op.bract_width_ratio,
            y_base=_d("flower.coef.bract_y_base_mm"), angle_deg=op.bract_angle_deg,
            color_hsl=op.bract_color_hsl, count=op.bract_count))

    # ---------- 花托 ----------
    if op.show_receptacle:
        flower_parts.append(build_receptacle(
            shape=op.receptacle_shape,
            radius_mm=op.receptacle_radius_mm,
            height_mm=op.receptacle_height_mm,
            y_base=0.0, color_hsl=op.receptacle_color_hsl))

    # ---------- 花瓣（已有生成器，整体上移到着生面）----------
    pm = build_flower_mesh(s, fp)
    petal_org = _from_petal_mesh(pm)
    flower_parts.append(petal_org)

    # ---------- 花器官代理卡（pom_card）----------
    #   卡片模式：雄蕊/雌蕊/蜜腺/胚珠一律不建（省 900+ tri），
    #   改为一枚「花心卡」（几何 6 或 12 tri），贴图承担花丝/花药/柱头。
    #   安装位置与实体雄蕊同一 y_base ⇒ 装上层完全无感。
    _org_mode = str(getattr(op, "organ_render", "mesh") or "mesh").strip().lower()
    _card_on = _org_mode == "pom_card"
    if _card_on:
        _Hcard = (float(op.filament_length_mm) + float(op.anther_length_mm)
                  if (op.show_stamens and op.stamen_count > 0)
                  else float(op.style_length_mm) + float(op.stigma_size_mm))
        _Hcard = max(_Hcard, float(op.receptacle_height_mm) * 2.0)
        _Wcard = float(getattr(op, "organ_card_width_ratio",
                               _d("flower.coef.organ_card_width_ratio"))) * float(s.length_mm)
        _card = build_organ_card(
            height_mm=_Hcard, width_mm=_Wcard,
            planes=int(getattr(op, "organ_card_planes", 3) or 3),
            mode="card",
            y_base=y_stam)
        _card.organ_quad["tex"] = str(getattr(op, "organ_card_tex", "") or "")
        _card.organ_quad["model"] = "seedream_5.5(transparent)"
        flower_parts.append(_card)

    # ---------- 雄蕊 ----------
    if op.show_stamens and op.stamen_count > 0 and not _card_on:
        flower_parts.append(build_stamens(
            count=op.stamen_count, whorls=op.stamen_whorls,
            arrangement=op.stamen_arrangement,
            filament_length_mm=op.filament_length_mm,
            filament_curve=op.filament_curve,
            filament_radius_mm=op.filament_radius_mm,
            anther_length_mm=op.anther_length_mm,
            anther_width_mm=op.anther_width_mm,
            anther_attach=op.anther_attach,
            insertion_ratio=op.stamen_insertion_ratio,
            y_base=y_stam,
            receptacle_radius_mm=op.receptacle_radius_mm,
            anther_color_hsl=op.anther_color_hsl,
            filament_color_hsl=op.filament_color_hsl))

    # ---------- 蜜腺（雄蕊基部）----------
    if op.show_nectary and not _card_on:
        flower_parts.append(build_nectary(
            radius_mm=op.nectary_radius_mm, height_mm=op.nectary_height_mm,
            y_base=y_stam, color_hsl=op.nectary_color_hsl))

    # ---------- 胚珠（子房内部）----------
    if op.show_ovules and not _card_on:
        flower_parts.append(build_ovules(
            placentation=op.placentation, carpel_count=op.carpel_count,
            ovary_length_mm=op.ovary_length_mm, ovary_width_mm=op.ovary_width_mm,
            y_base=y_pist, ovule_count=op.ovule_count,
            ovule_size_mm=op.ovule_size_mm, color_hsl=op.ovule_color_hsl))

    # ---------- 雌蕊 ----------
    if op.show_pistil and not _card_on:
        flower_parts.append(build_pistil(
            carpel_count=op.carpel_count,
            ovary_length_mm=op.ovary_length_mm,
            ovary_width_mm=op.ovary_width_mm,
            style_length_mm=op.style_length_mm,
            style_curve=op.style_curve,
            stigma_type=op.stigma_type,
            stigma_size_mm=op.stigma_size_mm,
            ovary_position=op.ovary_position,
            y_base=y_pist,
            ovary_color_hsl=op.ovary_color_hsl,
            style_color_hsl=op.style_color_hsl,
            stigma_color_hsl=op.stigma_color_hsl))

    # ---------- 萼片 ----------
    if op.show_calyx and op.n_sepal > 0:
        shell = getattr(op, "bud_shell", None)
        if shell:
            # **花苞：包络壳**。先由花瓣实际范围反推包络尺寸，
            # 保证萼片一定能包住内部（萼片在内层器官之外 → 永不被穿透）
            from .bud_shell import (envelope_from_petals,
                                    build_sepal_shell_from_leaf)
            from .build_flower import build_petal_mesh
            inner = [o for o in flower_parts
                     if getattr(o, "kind", "") != "sepal"]
            if inner:
                allp = np.concatenate([o.positions for o in inner], 0)
            else:
                allp = petal_org.positions
            R_env, H_env = envelope_from_petals(
                allp, y_attach=y_petal,
                shape=shell.get("shape", "ovoid"),
                slenderness=shell.get("slenderness", 1.0),
                margin=shell.get("margin",
                                 _d("flower.coef.bud_envelope_margin_fallback")))
            # **继承花朵的萼片设计**：先用真萼片生成器做一片，
            # 再把它包裹到包络面上 → 有真萼片的形态/叶脉/颜色，又贴合成花苞外壳
            # 用花瓣生成器（叶绿素源参数）构一份**单萼片**，
            # 拿它的 UV/半宽轮廓/颜色去生成包络壳 → 真正继承萼片设计
            base_sep = build_petal_mesh(
                _calyx_sources(
                    s, op.calyx_scale, op.calyx_color_hsl,
                    base_shape=op.calyx_base_shape,
                    apex_shape=op.calyx_apex_shape,
                    width_ratio=op.calyx_width_ratio,
                    base_width=op.calyx_base_width,
                    vein_count=op.calyx_vein_count),
                single_sided=True)
            flower_parts.append(build_sepal_shell_from_leaf(
                base_sep, R_env, H_env,
                n_sepal=int(op.n_sepal),
                shape=shell.get("shape", "ovoid"),
                openness=float(shell.get("openness", 0.0)),
                wrap=float(shell.get("wrap", 1.0)),
                y_base=y_sepal,
                gap_frac=_d("flower.coef.sepal_leaf_gap_frac"),
                # **宽/长比控制萼片在花苞上的覆盖度**（否则归一化后完全失效）
                coverage=float(np.clip(
                    getattr(op, "calyx_width_ratio",
                            _d("flower.coef.calyx_width_ratio"))
                    / _d("flower.coef.calyx_width_ratio"),   # 归一化：萼片基准宽/长比
                    0.30, 1.05))))   # 结构常数：覆盖度裁剪上下界
        else:
            from .assemble import build_flower_placement
            _pls = build_flower_placement(fp)
            _petal_max_tilt = max(
                (float(p["tilt_deg"]) for p in _pls),
                default=float(fp.opening_angle_deg))
            _petal_ins_r = max(
                (float(p["radius"]) for p in _pls),
                default=float(fp.insertion_radius)) * s.length_mm
            flower_parts.append(build_calyx_mesh(
                s, fp, n_sepal=op.n_sepal, y_base=y_sepal,
                scale=op.calyx_scale, opening_deg=op.calyx_opening_deg,
                color_hsl=op.calyx_color_hsl,
                petal_max_tilt_deg=_petal_max_tilt,
                petal_base_y=y_petal,
                receptacle_radius_mm=op.receptacle_radius_mm,
                petal_length_mm=s.length_mm))

    # ============================================================
    # **花梗弯曲决定花朵朝向**：把整朵花按顶端切线旋转，再移到着生点
    # R_x(θ) 把 (0,1,0) 映射到 (0,cosθ,sinθ) —— 正是花梗顶端切线
    # ============================================================
    if abs(bend) > 1e-9:
        cb, sb = np.cos(bend), np.sin(bend)
        R_w = np.array([[1.0, 0.0, 0.0],
                        [0.0, cb, -sb],
                        [0.0, sb, cb]])
    for org in flower_parts:
        org.positions = org.positions @ R_w.T + T_w
        org.normals = (org.normals @ R_w.T).astype(np.float32)

    # 注：**此处不做焊接**。焊接接口（weld_meshes / base_ring）预留给
    # 后续「花茎 → 花梗」装配，当前花朵内部各器官保持独立拼装。
    # **部件 → 材质段**（docs/216 §14）：导出器按段切 usemtl，不再靠 UV 猜
    #   （cards 的 uv 也是 0..1，UV 判定会把花心卡误判成花瓣）
    _ranges, _off = [], 0
    for _o in flower_parts:
        _oq = getattr(_o, "organ_quad", None)
        if _oq is not None:
            _mt = "organ_quad"
        elif getattr(_o, "petal_quad", None) is not None:
            _mt = "petal_quad"
        else:
            _mt = "flower"
        _ranges.append((_off, _off + int(_o.n_faces), _mt))
        _off += int(_o.n_faces)
    parts = list(stem_parts) + flower_parts
    full = merge(parts)
    full.mat_ranges = _ranges
    full.weld_stats = None
    full.petal_mesh = pm
    full.petal_fields = getattr(pm.petal_mesh, "fields", None)
    full.receptacle_height = y_att
    full.organ_y = {"sepal": y_sepal, "petal": y_petal,
                    "stamen": y_stam, "pistil": y_pist}
    full.pedicel_top = T_w
    full.bend_deg = float(op.pedicel_bend_deg)
    return full


# ---------------- 萼片 / 苞片（复用花瓣生成器）----------------

def _calyx_sources(s, scale, color_hsl, base_shape="truncate",
                   apex_shape="acute",
                   width_ratio=_d("flower.coef.calyx_width_ratio"),
                   base_width=_d("flower.coef.calyx_base_width"), vein_count=5):
    """**萼片源参数的唯一真源**（花朵 tab 与花苞 tab 共用）。

    萼片 = 花瓣生成器 + 这套生物/力学参数覆盖：
      - 更短更窄（scale ~0.6）
      - 无波纹（margin_activity 极低）
      - 更厚（×1.8）
      - 叶绿素绿（非花青素）
      - 无绒光、蜡质厚

    花朵 tab 的 build_calyx_mesh 和 花苞 tab 的包络壳都调用这里，
    保证两边永远是**同一片萼片**。
    """
    import copy as _c
    sc = _c.copy(s)
    sc.nu, sc.nv = min(s.nu, 30), min(s.nv, 24)
    sc.length_mm = float(s.length_mm) * float(scale)
    # 宽/长比：半宽 = 0.5·L/anisotropy → anisotropy = 1/width_ratio
    # 半宽 = 0.5·L/anisotropy；anisotropy 有效范围 [1,6] → 宽/长比最大 1.0
    sc.growth_anisotropy = float(np.clip(1.0 / max(width_ratio, 1e-3), 1.0, 6.0))
    sc.margin_activity = _d("flower.coef.calyx_margin_activity")
    sc.thickness_center_mm = float(s.thickness_center_mm) * _d("flower.coef.calyx_thickness_gain")
    sc.apex_arrest_shape = apex_shape
    # **基部形状**：萼片基部宽阔才像"长在花托上"。
    # cuneate（楔形）会把宽度在基部收成 0 → 看起来悬空、没有支撑。
    sc.base_arrest_shape = base_shape
    sc.midrib_groove_ratio = _d("flower.coef.calyx_midrib_groove_ratio")
    sc.vein_primary_count = int(vein_count)
    sc.pigment_class = "chlorophyll"
    sc.base_color_hsl = tuple(color_hsl)
    sc.pigment_pattern = "uniform"
    sc.pigment_concentration = _d("flower.coef.calyx_pigment_concentration")
    # **萼片没有喉部去色区**：throat 是花瓣的特征（蜜导/白喉）。
    # 萼片是全绿实心的，若沿用花瓣默认 throat_color_hsl=(350,0.1,0.96) 近白，
    # 基部会出现一圈白 —— 花朵里被花瓣挡住看不见，花苞里萼片在最外层就露出来了。
    # throat_radius 有效范围 [0.05,0.70]，取最小值 + 喉色=萼片绿 → 实际不可见
    sc.throat_radius = 0.05
    sc.throat_color_hsl = tuple(color_hsl)
    sc.throat_depig_strength = 0.0          # 萼片无白喉（去色素区是花瓣特征）
    sc.midrib_pigment = "chlorophyll_retained"
    sc.midrib_pigment_strength = _d("flower.coef.calyx_midrib_pigment_strength")
    sc.sheen_distribution = "none"
    sc.cuticle_waxiness = _d("flower.coef.calyx_cuticle_waxiness")
    # 基部宽度下沉到**生长模型**（fields._base_arrest 的 floor 参数），
    # 这样形状枚举仍然生效，且花苞路径自动继承
    sc.base_arrest_width = float(np.clip(base_width, 0.0, 0.95))
    return sc


def _widen_calyx_base(pm, base_width=_d("flower.coef.calyx_base_width"),
                      zone=_d("flower.coef.calyx_base_widen_zone")):
    """把萼片**基部**一段的横向宽度抬到 base_width × 最大半宽。

    支撑逻辑：萼片是叶状器官，基部着生在花托上，必须有一定宽度才"有支撑"。
    纯生长模型（如 cuneate 楔形）会把基部收成 0 → 视觉上悬空、没根。

    做法：在 v ∈ [0, zone] 内，把半宽从 base_width×max 平滑过渡到自然值。
    """
    if base_width <= 0.001:   # 容差：基部宽度退化阈值
        return
    import numpy as _np
    v = pm.uvs[:, 1]
    x = pm.positions[:, 0].copy()
    ax = _np.abs(x)
    hmax = float(ax.max()) if ax.size else 0.0
    if hmax <= 1e-9:
        return
    floor = base_width * hmax
    t = _np.clip(v / zone, 0.0, 1.0)            # 0=基部 1=zone 外
    blend = t * t * (3.0 - 2.0 * t)             # smoothstep
    target = _np.maximum(ax, floor)
    new = ax + (target - ax) * (1.0 - blend)
    sign = _np.sign(x)
    sign[sign == 0] = 1.0
    pm.positions[:, 0] = sign * new


def build_calyx_mesh(s: Sources, fp: FlowerParams, n_sepal=5,
                     y_base=0.0,
                     scale=_d("flower.coef.calyx_fallback_scale"),
                     opening_deg=_d("flower.coef.calyx_fallback_opening_deg"),
                     color_hsl=tuple(_d("flower.coef.calyx_color_hsl")),
                     petal_max_tilt_deg=None,
                     petal_base_y=0.0,
                     receptacle_radius_mm=0.0,
                     petal_length_mm=None):
    """萼片：**直接复用花瓣生成器**，只换热力学/形态源参数。

    植物学差异（相对花瓣）：
      - 更短更窄（scale ~0.6）
      - 绿色（叶绿素，非花青素）
      - 更厚、更粗糙

    **层级保证（docs/10 花被层序）**：萼片是最外、最下一轮花被，无论花瓣
    张开角/纵向位置怎么改，萼片都必须位于所有花瓣**下一层**。约束全部
    反推自花瓣实际放置参数，且**基部始终贴在花托 rim 上**（不下沉、不悬空）：
      ① 张开角：先取「萼片设定角」与「最张开花瓣角 + 反折余量」的较大值，
         再按先端高度反解所需反折角，保证萼片先端不越过花瓣着生面；
      ② 纵向：锚点保持在花托上的萼片着生高度（y_base），层级靠反折角与
         径向位置实现，不靠把锚点沉到花托下方；
      ③ 径向：基部落在花托半径上，扇出在花瓣背后/外侧。
    """
    from .build_flower import build_petal_mesh
    from .organs import OrganMesh

    sc = _calyx_sources(
        s, scale, color_hsl,
        base_shape=getattr(fp, "calyx_base_shape", "truncate"),
        apex_shape=getattr(fp, "calyx_apex_shape", "acute"),
        width_ratio=getattr(fp, "calyx_width_ratio",
                            _d("flower.coef.calyx_width_ratio")),
        base_width=getattr(fp, "calyx_base_width",
                           _d("flower.coef.calyx_base_width")),
        vein_count=getattr(fp, "calyx_vein_count", 5))

    pm = build_petal_mesh(sc, single_sided=True)

    import numpy as _np

    # ---------- 萼片层级：由花瓣实际放置参数反推约束（基部贴花托，不下沉）--------
    Lp = s.length_mm if petal_length_mm is None else float(petal_length_mm)
    Ls = float(sc.length_mm)
    y_anchor = float(y_base)
    # ① 张开角下限：不小于最张开的花瓣 + 反折余量，避免直立插进花冠
    _reflex = float(_d("flower.coef.calyx_reflex_gain_deg"))
    if petal_max_tilt_deg is not None:
        opening_eff = max(float(opening_deg),
                          float(petal_max_tilt_deg) + _reflex)
    else:
        opening_eff = float(opening_deg)
    # ② 先端高度约束：tip_Y ≈ y_anchor + Ls·cosA ≤ 花瓣着生面 − 余量
    #    反解所需反折角；锚点不动，只调角度。
    _below = float(_d("flower.coef.calyx_layer_below_margin")) * Lp
    if Ls > 1e-9:
        cos_max = (float(petal_base_y) - _below - y_anchor) / Ls
        if cos_max < 1.0:
            cos_max = float(_np.clip(cos_max, -1.0, 1.0))
            opening_eff = max(opening_eff,
                              float(_np.degrees(_np.arccos(cos_max))))
    opening_eff = float(_np.clip(opening_eff, 0.0, 100.0))
    # ③ 径向：基部落在花托 rim 上（花托缺失时退回到径向余量环）
    _rmargin = float(_d("flower.coef.calyx_layer_radial_margin")) * Lp
    r0 = max(float(receptacle_radius_mm), _rmargin)

    # 按萼片数环绕排列
    parts = []
    for k in range(int(n_sepal)):
        ang = 2 * _np.pi * k / max(1, int(n_sepal))
        # 与花瓣错位半格
        ang += _np.pi / max(1, int(n_sepal))
        base = pm.positions.copy()
        # ⓿ 与花瓣同一约定：先绕瓣长轴翻 180°（近轴面朝向一致）
        base[:, 0] *= -1.0
        base[:, 2] *= -1.0
        A = _np.deg2rad(opening_eff)
        ca, sa = _np.cos(A), _np.sin(A)
        Yr = base[:, 1] * ca - base[:, 2] * sa
        Zr = base[:, 1] * sa + base[:, 2] * ca
        cb, sb = _np.cos(ang), _np.sin(ang)
        X2 = base[:, 0] * cb + Zr * sb
        Z2 = -base[:, 0] * sb + Zr * cb
        # ⑤ 径向外移到花瓣着生环之外
        X2 += r0 * sb
        Z2 += r0 * cb
        pos = _np.stack([X2, Yr + y_anchor, Z2], -1)
        # 法线同步翻面 + 旋转
        N = pm.normals.copy()
        N[:, 0] *= -1.0
        N[:, 2] *= -1.0
        Ny = N[:, 1] * ca - N[:, 2] * sa
        Nz = N[:, 1] * sa + N[:, 2] * ca
        NX = N[:, 0] * cb + Nz * sb
        NZ = -N[:, 0] * sb + Nz * cb
        nrm = _np.stack([NX, Ny, NZ], -1)
        nrm /= _np.maximum(_np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
        parts.append(OrganMesh(pos, pm.faces, nrm, pm.albedo,
                               pm.rough, pm.trans, pm.sheen, pm.spec,
                               pm.tint, pm.thickness, kind="sepal"))

    from .organs import merge as _merge
    return _merge(parts)
