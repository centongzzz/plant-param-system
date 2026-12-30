# -*- coding: utf-8 -*-
"""叶序 / 叶着生装配 —— DP-12 · L3 批次（`docs/99-leaf-task.md` §5 表「L3」）。

契约来源
--------
* `docs/20-leaf.md` §3.1.5 —— 叶序与着生角度（`leaf_arrangement` /
  `phyllotaxy_angle_deg` / `leaf_angle_deg` / `internode_length`）
* `docs/20-leaf.md` §4.4 —— 装配流程（叶 → 枝 → 植株）
* `docs/01-organ-taxonomy.md` §5.1 —— 六类接口参数 / §5.5 着生模式 / §5.7 A-01~A-07
* `docs/60-whole-plant.md` §3.3.1 接口字段表 / §3.3.2 散布分布 / §3.3.4 一致性规则
* `docs/00-meta-conventions.md` §3.5 强度语义 / §10.4 确定性

输入
----
`stations`：`engine/stem/hosts.py::host_stations()` 的着生站列表，每项含
`{index, u, position, tangent, U, V, radius, order}`。

输出
----
placement 列表，每项含 `docs/01` §5.1 的六类接口参数：
`insertion_point` / `insertion_axis` / `attachment_type` / `count` /
`radial_*` / `tilt_*` / `scale`（另附 `leaf_axis` 与腋芽点）。

硬约束
------
* **C-12-5 叶基嵌入枝条**：`insertion_point` 落在宿主**表面**
  （= `position + 径向 × radius`，并向内微量内缩 1.5% × 半径，保证严格
  在表面之内）；叶柄根部再向内嵌入 8% × 半径（`petiole_base_point`，
  径向距 / 宿主半径 = 0.92 < 1 → 已进入宿主内部）。
  精确表面点另存为 `surface_point`。
* **C-12-6 叶面朝树冠外**：`leaf_axis` 指向树冠外侧，且随方位角变化。
* **C-12-7 叶序正确**：`alternate` 相邻叶方位差 = `phyllotaxy_angle_deg`；
  `opposite` = 180°；`decussate` 相邻节差 90°；`whorled` 同节 360/count；
  `basal` / `rosulate` 集中在基部。
* **C-12-8 叶腋芽**：腋芽点落在叶与宿主轴的夹角内侧。
* **C-12-9 A-01**：`count > 1` 时 `radial_step_deg` ≡ `360 / count`
  （档案值不符时按 `count` 推导并记 `warnings`）。
* **C-12-11 确定性**：同 `p` + 同 `seed` ⇒ 逐位相同（`engine/rng.py::derive_seed`）。

未用字段登记（AGENTS.md 铁律 3 / 门禁 G2）
----------------------------------------
本模块只做**叶序排布与着生位姿**；下列 `LeafParams` 字段在本模块**不读取**，
原因逐条登记：

* `geometry.{length_width_ratio, outline_shape, widest_point, apex, base,
  symmetry, asymmetry_amount, lamina_type, leaflet_count, is_pinnate_venation,
  lobe_depth, lobe_pattern, lobe_count, has_rachis, rachis_length}` ——
  属**叶片（lamina）**几何，由 `engine/leaf/lamina.py`（Agent A）消费。
* `geometry.{petiole_length, petiole_ratio, petiole_diameter, has_stipules,
  stipule_length, stipule_width, stipule_direction, leaf_thickness}` ——
  属**叶柄 / 托叶**几何，由 `engine/leaf/petiole.py` 消费。
* `geometry.internode_length` —— 叶侧的节间长与茎侧**基准不同**
  （叶侧相对叶长、茎侧相对茎长，`docs/20` §3.1.5），着生站由宿主
  `engine/stem/hosts.py` 给出，本模块不再二次决定站位。
* `margin.*` / `venation.*` / `surface.*` / `color.*` / `material.*` ——
  叶片外观与微观质感，归叶片层；本模块只输出位姿与接口参数。
* `ref_length_mm` —— 着生站坐标与宿主半径已是毫米量纲，无需再乘标尺。
* `assembly.{count_distribution, phase, distribution}` ——
  `count_distribution` 的区间取值由 `assembly.count` 单值覆盖；
  `phase` / `distribution` 属**枝 → 植株**层的散布（`docs/60` §3.3.2），
  由整株装配层消费。
* `global_seed` —— 已用于派生子种子（`derive_seed`），是**读取**项。

已知偏差
--------
* `leaf_angle_deg`（`docs/20` §3.1.5：叶面法线与茎轴的夹角）在本模块实现为
  **叶片绕中轴（叶柄方向）的扭转角**。原因：叶面法线必须 ⟂ 中轴（叶身长轴
  沿叶柄方向），此时法线与宿主轴的夹角被 `assembly.tilt_deg` 唯一确定
  （= 90° + tilt），两者几何互斥，无法同时满足；故保留参数的**几何效力**
  （扭转）并在此登记差异。
"""
from __future__ import annotations

import numpy as np

from ..morph.sources import _d

from ..flower._defaults import _d

from ..rng import derive_seed
from ..stem.hosts import station_frame
from .params import LeafParams

__all__ = ["leaf_placements", "arrangement_count", "effective_radial_step"]

# ---- 结构常数（非观感参数）----
_EMBED_FRAC = 0.08        # 结构常数：叶柄根部嵌入宿主表面的比例（× 宿主半径）
_SURFACE_INSET = 0.015    # 结构常数：着生点相对宿主表面的微量内缩（× 宿主半径）
                           # （保证 `insertion_point` 严格位于宿主表面之内，
                           #   同时仍满足「着生点 ≈ 宿主表面」（误差 < 2%））
_TILT_LIMIT = 90.0        # 结构常数：张开角有效区间（与宿主轴的夹角）
_ANGLE_LIMIT = 90.0       # 结构常数：叶面法线与宿主轴夹角的有效区间
_AXIS_EPS = 1e-9          # 数学常数：单位向量归一化下限

# 叶序 → 该节最少叶数（`docs/01` §5.5 着生模式）
_MIN_COUNT = {
    "alternate": 1, "distichous": 1, "basal": 1, "rosulate": 1,
    "opposite": 2, "decussate": 2, "whorled": 1,
}
# 相邻节之间的方位推进（度）
_NODE_STEP = {
    "decussate": 90.0,      # 交互对生：相邻节旋转 90°
    "distichous": 180.0,    # 二列：两列相对
}


# ============================================================
# 计数与 A-01
# ============================================================

def arrangement_count(p: LeafParams) -> int:
    """每节的叶数（`count` + `count_distribution` 的六类接口参数）。

    取 `max(叶序隐含的最少叶数, assembly.count)`：
    * `opposite` / `decussate` 隐含 2（对生成对）；
    * `whorled` / `basal` / `rosulate` 完全由 `assembly.count` 决定；
    * `alternate` / `distichous` 默认 1，用户可用 `assembly.count` 放大成簇。
    """
    arr = str(p.leaf_arrangement)
    base = _MIN_COUNT.get(arr, 1)
    return int(max(base, int(p.assembly.count)))


def effective_radial_step(p: LeafParams, count: int | None = None):
    """**A-01**：`radial_step_deg` ≡ `360 / count`（`count ≥ 2`）。

    返回 `(step, source, warnings)`：
    * `count ≥ 2` → step = 360 / count；若档案的 `assembly.radial_step_deg`
      与之不符，**由 count 覆盖**并记一条 warning（`docs/01` §5.7 A-01，Warn 级）。
    * `count == 1` → 环内步长无意义（`docs/01` §5.2：置 null），此处返回档案值。
    """
    n = int(arrangement_count(p)) if count is None else int(count)
    asm = p.assembly
    warnings = []
    if n > 1:
        step = 360.0 / n
        if abs(float(asm.radial_step_deg) - step) > 1e-6:
            warnings.append(
                "A-01: assembly.radial_step_deg=%.6f 与 360/count=%.6f 不一致，"
                "已按 count 推导" % (float(asm.radial_step_deg), step))
        return step, "derived_from_count", warnings
    if abs(float(asm.radial_step_deg) - 360.0) > 1e-6:
        warnings.append(
            "A-01: count=1 时 radial_step_deg 无意义（docs/01 §5.2），"
            "沿用档案值 %.6f" % float(asm.radial_step_deg))
    return float(asm.radial_step_deg), "assembly", warnings


# ============================================================
# 方位角排布（C-12-7）
# ============================================================

def _station_azimuths(arr: str, si: int, count: int, step: float,
                       start_deg: float, phi_deg: float):
    """某一节上各叶的方位角（度，绕宿主轴，从 U 轴起算）。

    * `alternate`  —— 相邻节推进 `phyllotaxy_angle_deg`（黄金角）
    * `distichous` —— 两列相对，相邻节推进 180°
    * `opposite`   —— 同节成对（步长 180° = 360/2）
    * `decussate`  —— 对生且相邻节旋转 90°
    * `whorled`    —— 同节 count 叶，步长 360/count
    * `basal` / `rosulate` —— 全部集中在基部一节
    """
    if arr in ("basal", "rosulate"):
        base = float(start_deg)
    elif arr == "alternate":
        base = float(start_deg) + si * float(phi_deg)
    elif arr == "decussate":
        base = float(start_deg) + si * _NODE_STEP["decussate"]
    elif arr == "distichous":
        base = float(start_deg) + (si % 2) * _NODE_STEP["distichous"]
    else:                      # opposite / whorled：各节同方位
        base = float(start_deg)
    if arr == "distichous":
        # 二列互生：每节 1 叶，**相邻节在相对的两列**（0°/180°）。
        # ⚠ 2026-11-08 修复（狗尾草）：奇偶必须取**节序号 si**，不是节内序号 k。
        #   旧实现 θ = θ₀ + (k mod 2)·180°，而 count=1 ⇒ k=0 ⇒ θ ≡ θ₀
        #   ⇒ 全部叶片落在**同一条母线**上（横向离散度只剩抖动）⇒ 视觉上「叶全长在一侧」。
        #   正确式：θ(i,k) = θ₀ + ((si + k) mod 2)·180°（相邻节交替、两列相对）。
        return [float(start_deg) + ((int(si) + int(k)) % 2) * _NODE_STEP["distichous"]
                for k in range(max(int(count), 1))]
    if count <= 1:
        return [base]
    return [base + k * step for k in range(count)]


# ============================================================
# 主入口
# ============================================================

def leaf_placements(p: LeafParams, stations: list, seed: int | None = None,
                    cancel_check=None) -> list:
    """按叶序在宿主着生站上排布叶片，返回 placement 列表。

    每个 placement：

    ==================  =====================================================
    键                   含义
    ==================  =====================================================
    `station_index`      着生站在 `stations` 中的序号
    `azimuth_deg`        绕宿主轴的方位角（度，从站标架 U 轴起算）
    `tilt_deg`           叶（叶柄）轴与宿主轴的夹角（度，0 = 平行于宿主轴）
    `scale`              叶的缩放（`assembly.scale` × 抖动）
    `insertion_point`    叶柄根部**着生点**（宿主表面上、微微内缩 1.5% 半径）
    `surface_point`      宿主表面的精确点（= position + 径向 × radius）
    `insertion_axis`     叶柄初始生长方向（单位向量）
    `leaf_axis`          叶面法线（取**指向树冠外侧**的一支）
    `attachment_type`    着生模式（= `leaf_arrangement`）
    `count`              该节的叶数
    `radial_step_deg`    环内方位步长（A-01）
    `petiole_base_point` 叶柄根部实际落点（**已嵌入宿主内部**）
    `insertion_embed_mm` 嵌入深度（mm）
    `axillary_bud_point` 腋芽着生点（C-12-8）
    `warnings`           装配一致性告警（如 A-01 覆盖）
    ==================  =====================================================

    确定性：`seed`（缺省用 `p.global_seed`）经 `engine/rng.py::derive_seed`
    派生子种子；不读系统时间 / 文件系统 / 全局 RNG ⇒ **C-12-11**。

    `leaf_axis` 的符号约定
    ---------------------
    `leaf_axis` 是**叶面平面**的法线，取指向树冠外（与宿主径向同向）的一支；
    `engine/leaf/lamina.py` 的本地 +Z 是叶片的**正面（adaxial）**，
    装配层可按需要把 lamina 的 +Z 对齐到 `leaf_axis` 或其反向 ——
    两者给出**同一个叶面平面**，只是「正面朝上」还是「正面朝外」的差别。

    装配示例（叶 → 枝）
    ------------------
    ```
    for pl in leaf_placements(p, host_stations(stem_params)):
        pet = build_petiole(p)
        pet.positions += np.asarray(pl["petiole_base_point"])   # 叶柄根部落在宿主内
        lam = build_leaf_lamina(p)                              # 叶基在原点
        lam.positions += pet.leaf_base_point                    # 叶身基部接到叶柄
        lam.positions = _rot_to(lam.positions, pl["insertion_axis"], pl["leaf_axis"])
    ```
    """
    st_list = list(stations)
    if not st_list:
        return []

    base_seed = int(seed) if seed is not None else int(p.global_seed)
    arr = str(p.leaf_arrangement)
    asm = p.assembly
    count = arrangement_count(p)
    step, step_src, warnings = effective_radial_step(p, count)
    phi = float(p.phyllotaxy_angle_deg)
    start = float(asm.radial_start_deg)

    # 基生 / 莲座：全部集中在最基部的一节
    base_station = 0
    # ⚠ 2026-11-08 修复（狗尾草 E06）：**只有基生/莲座**才把叶集中在基部站。
    # 旧实现把「二列 distichous」「交互对生 decussate」也归到基部 ⇒
    #   禾草/竹类（二列互生于各节）整株只长 1 片叶（实测：24 个站 → 1 个 placement；
    #   竹类 preset 至今只有 1 片叶）。「叶集中在基部」是**基生/莲座**的性质；
    #   君子兰这类改用 leaf_arrangement=basal 表达（数据层同步）。
    if arr in ("basal", "rosulate"):
        keys = [(int(st.get("order", 0)), float(st.get("u", 0.0)))
                for st in st_list]
        base_station = int(min(range(len(keys)), key=lambda i: keys[i]))

    out = []
    for si, st in enumerate(st_list):
        # 可选取消回调（web 整株新请求顶旧请求用）：不传时行为与原函数完全一致
        if cancel_check is not None:
            cancel_check()
        if arr in ("basal", "rosulate") and si != base_station:
            continue
        # ---- 短枝（机制 A）：每节 1 叶，方位按**黄金角累加**（不是同点多个方位角）----
        _is_spur_st = str(st.get("kind") or "") == "spur"
        if _is_spur_st:
            _k = int(st.get("node_index") or 0)
            _n_leaf = int(getattr(p, "spur_leaf_per_node", 1) or 1)
            _en = bool(getattr(p, "spur_jitter_enable", True))
            _div = float(getattr(p, "spur_divergence_jitter_deg", 0.0) or 0.0) if _en else 0.0
            _rngd = np.random.default_rng(derive_seed(base_seed, "leaf.spur.div.%d.%d" % (si, _k)))
            _dth = float(_rngd.normal(0.0, _div)) if _div > 0 else 0.0
            az_list = [(start + _k * phi + _dth + j * (360.0 / max(_n_leaf, 1)))
                       for j in range(max(_n_leaf, 1))]
        else:
            az_list = _station_azimuths(arr, si, count, step, start, phi)
        # **节内公抖 + 单叶私抖**（docs/238 G-03）：旧版每片叶一个独立种子流，
        # 同一节的若干叶是**互相独立**的高斯样本 —— 每一圈都散得很平均，整株像被
        # 喷了均匀噪声，没有"这一侧整体偏一点、那一侧整体转一点"的节奏（真植物
        # 同侧叶子是连带偏的）。现在把抖动拆成「本节公共偏移 × share + 本叶私有 ×
        # (1-share)」：同节叶子一起偏、彼此还留差量。share=0 退回旧口径。
        _share = float(np.clip(float(_d("leaf.assembly.common_jitter_share", 0.5)), 0.0, 1.0))
        _com = (0.0, 0.0, 0.0)
        if _share > 1e-9:
            _rgc = np.random.default_rng(
                derive_seed(base_seed, "leaf.phyllotaxis.com.%d" % si))
            # 三个标准正态：方位 / 倾角 / 尺度各一支（同一节共用）
            _com = (float(_rgc.normal(0.0, 1.0)), float(_rgc.normal(0.0, 1.0)),
                    float(_rgc.normal(0.0, 1.0)))
        for k, az0 in enumerate(az_list):
            rng = np.random.default_rng(
                derive_seed(base_seed, "leaf.phyllotaxis.%d.%d" % (si, k)))

            # ---- 抖动（装配层抖动量，docs/01 §5.1）----
            az = float(az0)
            # ⚠ 2026-11-08（狗尾草）：**二列互生**的方位抖动必须**量化压小**——
            # 植物学上二列是严格的两行对生（0°/180°），抖动只应表现为行内的小摆动；
            # 若沿用普通叶的抖动幅度，两行会被打散成"左右各一堆"的大差异。
            _js = 1.0
            if arr == "distichous":
                _js = float(_d("leaf.assembly.distichous_jitter_scale"))
            if float(asm.radial_jitter_deg) > 0.0:
                _sg = float(asm.radial_jitter_deg) * _js
                az += _sg * _share * _com[0] + _sg * (1.0 - _share) * float(rng.normal(0.0, 1.0))
            # **向光性倾角偏置**（docs/117 P3-3）
            from ..plant.allometry import phototropic_tilt_bias
            _pb = float(phototropic_tilt_bias(
                float(np.degrees(az)) if 'az' in locals() else 0.0))
            if arr == "distichous":
                # 二列叶的向光偏置同样压小（否则一侧的叶明显更倒 ⇒ 左右差异）
                _pb *= float(_d("leaf.assembly.distichous_phototropic_scale"))
            tilt = float(asm.tilt_deg) + _pb
            if float(asm.tilt_jitter_deg) > 0.0:
                _st = float(asm.tilt_jitter_deg)
                tilt += _st * _share * _com[1] + _st * (1.0 - _share) * float(rng.normal(0.0, 1.0))
            # **异形叶梯度**（docs/117 P3-5）：顶部叶小于基部叶
            from ..plant.allometry import acropetal_scale
            _u = float(st.get("u", 0.0))
            sc = float(asm.scale) * float(acropetal_scale(_u))
            if float(asm.scale_jitter) > 0.0:
                _ss = float(asm.scale_jitter)
                sc *= 1.0 + _ss * _share * _com[2] + _ss * (1.0 - _share) * float(rng.normal(0.0, 1.0))
            # ---- 短枝簇（docs/164）：大小多样性靠"沿节梯度 + 少量随机"，不是纯随机 ----
            if _is_spur_st and bool(getattr(p, "spur_jitter_enable", True)):
                _sid = int(st.get("spur_id") or 0)
                _nn = max(int(st.get("spur_nodes") or 1), 2)
                _kk = int(st.get("node_index") or 0)
                _grad = float(getattr(p, "spur_scale_gradient", 0.0) or 0.0)
                _sig = float(getattr(p, "spur_scale_jitter", 0.0) or 0.0)
                # 簇间强：每根短枝一个整体系数
                _rg_s = np.random.default_rng(derive_seed(base_seed, "leaf.spur.sc.outer.%d" % _sid))
                _outer = 1.0 + float(_rg_s.normal(0.0, _sig)) if _sig > 0 else 1.0
                # 簇内弱：单叶小随机（0.35×σ）
                _rg_i = np.random.default_rng(derive_seed(base_seed, "leaf.spur.sc.inner.%d.%d" % (_sid, _kk)))
                _inner = 1.0 + float(_rg_i.normal(0.0, 0.35 * _sig)) if _sig > 0 else 1.0  # 算法系数：簇内抖动 σ = 簇间 σ 的 0.35 倍（分层噪声配比）
                # 沿节序渐变：基部大、顶端小（±grad/2）
                _t = (_kk / float(_nn - 1)) - 0.5
                _g = 1.0 - _grad * _t
                sc *= max(_outer * _inner * _g, 1e-3)
            sc = max(sc, 1e-6)

            w = list(warnings)
            if tilt < 0.0 or tilt > _TILT_LIMIT:
                w.append("tilt_deg=%.3f 超出 [0, %.1f]，已截断"
                         % (tilt, _TILT_LIMIT))
                tilt = float(np.clip(tilt, 0.0, _TILT_LIMIT))

            # ---- 宿主标架 ----
            T = np.asarray(st["tangent"], np.float64)
            T = T / max(float(np.linalg.norm(T)), _AXIS_EPS)
            if "U" in st and "V" in st:
                U = np.asarray(st["U"], np.float64)
                V = np.asarray(st["V"], np.float64)
            else:
                U, V = station_frame(T)
            P = np.asarray(st["position"], np.float64)
            R = float(st["radius"])

            # ---- 径向（方位角方向）与表面点 ----
            a = np.deg2rad(az)
            radial = U * np.cos(a) + V * np.sin(a)
            radial = radial - T * float(np.dot(radial, T))
            radial = radial / max(float(np.linalg.norm(radial)), _AXIS_EPS)
            # 宿主表面点 + 微量内缩（严格在表面之内，且与表面相差 < 2%）
            surface_point = P + radial * R
            insertion_point = P + radial * (R * (1.0 - _SURFACE_INSET))

            # ---- 叶柄轴（张开角：0 = 平行于宿主轴，docs/60 §3.3.1）----
            tr = np.deg2rad(tilt)
            axis = T * np.cos(tr) + radial * np.sin(tr)
            axis = axis / max(float(np.linalg.norm(axis)), _AXIS_EPS)

            # ---- 叶面法线：指向树冠外，随方位角变化（C-12-6）----
            # ① 叶面 ⟂ 叶柄轴（叶片中轴沿叶柄方向）→ 基础法线取「径向外侧」
            #    的那一个：n0 = radial·cos(tilt) − T·sin(tilt)，
            #    n0·radial = cos(tilt) > 0（朝树冠外），与宿主轴夹角 = 90° + tilt。
            # ② `leaf_angle_deg` = 叶片绕中轴（叶柄方向）的**扭转角**
            #    （docs/20 §3.1.5 写作「叶面法线与茎轴的夹角」；该定义在
            #     「叶面 ⟂ 中轴」的几何下与 `assembly.tilt_deg` 互斥，
            #     故按扭转角实现 —— 登记为已知偏差，见文件末尾「已知偏差」）。
            # 基础法线：**重力设定角**（叶片背腹性 => 上表面朝上）。
            # 取世界竖直方向在垂直于叶轴平面内的分量；叶轴接近竖直时
            # （模长趋 0）退化为原来的径向外侧法线。
            #
            # **加径向外分量**（docs/238 G-03）：只取世界竖直方向的投影 ⇒ 同一株上
            # 每一片叶的法线都是"同一根竖直线的投影"，整棵树像插了一圈平行的硬纸板，
            # 侧面看全是"翻白"的叶背。真叶片的上表面除了朝上，还顺枝干方向**向外翻**
            # （叶镶嵌：外侧叶把叶面斜向光、内侧叶更平）。这里按
            # `leaf.coef.normal_radial_blend` 把竖直分量与径向外分量混起来，
            # 0 = 纯旧口径（全部朝上），0.45 = 默认（明显有翻转层次）。
            _up0 = np.array([0.0, 1.0, 0.0])
            _n_up = _up0 - axis * float(np.dot(_up0, axis))
            _ln_up = float(np.linalg.norm(_n_up))
            _blend = float(np.clip(float(_d("leaf.coef.normal_radial_blend", 0.45)), 0.0, 1.0))
            # 径向外向"上"：把 radial 在垂直于 axis 平面内的分量（radial 已 ⟂ T，
            # 但 axis 含 tilt 分量 ⇒ 再正交一次）
            _n_out = radial - axis * float(np.dot(radial, axis))
            _ln_out = float(np.linalg.norm(_n_out))
            if _ln_up > _AXIS_EPS:
                n0 = _n_up / _ln_up
                if _blend > 1e-9 and _ln_out > _AXIS_EPS:
                    # 混合后再正交化（保证 n0 ⟂ axis，否则绕轴 roll 的基准会歪）
                    _mix = n0 * (1.0 - _blend) + (_n_out / _ln_out) * _blend
                    _mix = _mix - axis * float(np.dot(_mix, axis))
                    _lmx = float(np.linalg.norm(_mix))
                    if _lmx > _AXIS_EPS:
                        n0 = _mix / _lmx
                # **重力设定角 GSA**（docs/117 P3-4）：把叶面法线从"纯竖直"
                # 绕叶轴偏转设定角度（物种差异：禾草叶近直立、水生叶浮水）
                _gsa = float(_d("leaf.coef.gravitropic_setpoint_deg"))
                if abs(_gsa) > 1e-9:
                    _ax = axis
                    _g = np.deg2rad(_gsa)
                    _perp = np.cross(_ax, n0)
                    _lp2 = float(np.linalg.norm(_perp))
                    if _lp2 > _AXIS_EPS:
                        _perp = _perp / _lp2
                        n0 = n0 * np.cos(_g) + _perp * np.sin(_g)
                        n0 = n0 / max(float(np.linalg.norm(n0)), _AXIS_EPS)
            else:
                n0 = radial * np.cos(tr) - T * np.sin(tr)
                n0 = n0 / max(float(np.linalg.norm(n0)), _AXIS_EPS)
            # ══════════ roll（绕叶轴的扭转）由**重力**派生 ══════════
            # 生物学依据：
            #   · 叶片是**背腹性器官**（dorsiventral）⇒ 上表面朝上是硬约束，
            #     不允许自由滚转；
            #   · **横向重力响应**（transverse gravitropism / GSA）：叶柄通过
            #     **扭转（petiole twist）**把叶面调到接近水平，使叶面法线指向重力
            #     方向（Koller 1990, Plant Cell Environ. 13:615；Ehleringer &
            #     Forseth 1980；Moulia & Fournier 2009）；
            #   · 叶柄扭转受结构限制 ⇒ 扭转角必须夹取。
            # ⇒ roll 是派生量；`leaf_angle_deg` 只作为**偏离重力设定角的小偏置**。
            _up = np.array([0.0, 1.0, 0.0])
            _nt = _up - axis * float(np.dot(_up, axis))
            _lnt = float(np.linalg.norm(_nt))
            twist_deg = 0.0
            if _lnt > _AXIS_EPS:
                _nt = _nt / _lnt
                _ang = np.arctan2(float(np.dot(np.cross(n0, _nt), axis)),
                                  float(np.dot(n0, _nt)))
                twist_deg = float(np.degrees(_ang))
            _lim = float(_d("leaf.coef.roll_limit_deg"))
            _w = float(_d("leaf.coef.roll_param_weight"))
            _tw_raw = float(twist_deg) + _w * float(p.leaf_angle_deg)
            # **软膝饱和**（docs/238 G-03）：硬 clip 会让一整圈叶里相当一部分都停在
            # ±limit 上 —— 法线出现"平台"，相邻叶该有差的地方变成同一个朝向，
            # 画面上就是一圈重复的盘。这里 |x|≤0.6lim 线性（小角度物理正确），
            # 超出后用 tanh 渐近逼近 lim：单调、连续、不会重叠。
            _keep = 0.6 * _lim
            if abs(_tw_raw) <= _keep or _keep <= 1e-9:
                twist = float(np.clip(_tw_raw, -_lim, _lim))
            else:
                _ex = (abs(_tw_raw) - _keep) / max(_lim - _keep, 1e-9)
                twist = float(np.sign(_tw_raw) * (_keep + (_lim - _keep) * np.tanh(_ex)))
            twist = float(np.clip(twist, -_lim, _lim))
            tw = np.cross(axis, n0)          # 绕中轴扭转的方向
            ntw = float(np.linalg.norm(tw))
            if ntw < _AXIS_EPS:
                tw = np.zeros(3)
            else:
                tw = tw / ntw
            leaf_axis = n0 * np.cos(np.deg2rad(twist)) + tw * np.sin(np.deg2rad(twist))
            leaf_axis = leaf_axis / max(float(np.linalg.norm(leaf_axis)), _AXIS_EPS)

            # ---- 短枝簇（docs/164）簇内单叶层：锚点偏移 + twist + pitch ----
            if _is_spur_st and bool(getattr(p, "spur_jitter_enable", True)):
                _sid = int(st.get("spur_id") or 0)
                _kk2 = int(st.get("node_index") or 0)
                _rg_a = np.random.default_rng(derive_seed(base_seed, "leaf.spur.anchor.%d.%d" % (_sid, _kk2)))
                _ax_mm = float(getattr(p, "spur_anchor_jitter_mm", 0.0) or 0.0)
                _rd_mm = float(getattr(p, "spur_anchor_radial_mm", 0.0) or 0.0)
                if _ax_mm > 0 or _rd_mm > 0:
                    _dax = float(_rg_a.normal(0.0, _ax_mm)) if _ax_mm > 0 else 0.0     # mm
                    _phi_a = float(_rg_a.uniform(0.0, 2 * np.pi))
                    _drd = float(_rg_a.normal(0.0, _rd_mm)) if _rd_mm > 0 else 0.0     # mm
                    _perp = U * np.cos(_phi_a) + V * np.sin(_phi_a)
                    P = P + T * _dax + _perp * _drd
                    surface_point = P + radial * R
                    insertion_point = P + radial * (R * (1.0 - _SURFACE_INSET))
                    base_point = P + radial * (R * (1.0 - _EMBED_FRAC))
                    bud_point = P + bis * R
                # twist：绕叶柄轴的扭转（叶面滚转）——把叶面从"全朝上"变成微斜
                _tw_j = float(getattr(p, "spur_twist_jitter_deg", 0.0) or 0.0)
                if _tw_j > 0:
                    _rg_t = np.random.default_rng(derive_seed(base_seed, "leaf.spur.twist.%d.%d" % (_sid, _kk2)))
                    _lim2 = float(_d("leaf.coef.roll_limit_deg"))
                    twist = float(np.clip(twist + float(_rg_t.normal(0.0, _tw_j)), -_lim2, _lim2))
                    tw2 = np.cross(axis, n0)
                    n2 = float(np.linalg.norm(tw2))
                    if n2 > _AXIS_EPS:
                        tw2 = tw2 / n2
                        leaf_axis = (n0 * np.cos(np.deg2rad(twist)) + tw2 * np.sin(np.deg2rad(twist)))
                        leaf_axis = leaf_axis / max(float(np.linalg.norm(leaf_axis)), _AXIS_EPS)
                # pitch：绕**横轴**俯仰（上翘/下垂）
                _pt_j = float(getattr(p, "spur_pitch_jitter_deg", 0.0) or 0.0)
                if _pt_j > 0:
                    _rg_p = np.random.default_rng(derive_seed(base_seed, "leaf.spur.pitch.%d.%d" % (_sid, _kk2)))
                    _p = np.deg2rad(float(_rg_p.normal(0.0, _pt_j)))
                    _lat = np.cross(leaf_axis, axis)
                    _ln3 = float(np.linalg.norm(_lat))
                    if _ln3 > _AXIS_EPS:
                        _lat = _lat / _ln3
                        leaf_axis = (leaf_axis * np.cos(_p) + np.cross(_lat, leaf_axis) * np.sin(_p))
                        leaf_axis = leaf_axis / max(float(np.linalg.norm(leaf_axis)), _AXIS_EPS)

            # ---- 叶柄根部嵌入宿主（C-12-5）----
            embed = _EMBED_FRAC * R
            base_point = P + radial * (R * (1.0 - _EMBED_FRAC))

            # ---- 腋芽（C-12-8）：叶与宿主轴夹角的内侧中线 ----
            bis = T + axis
            nb = float(np.linalg.norm(bis))
            if nb < _AXIS_EPS:
                bis = T.copy()
            else:
                bis = bis / nb
            bud_point = P + bis * R

            # ---- 颜色层（docs/164）：色相/明度抖动，簇间强、簇内弱 ----
            # 2026-12-01：原来只在 `kind=="spur"` 的站点上算 ⇒ 全株 565 张卡里只有 147 张
            # （带短枝的）有逐叶色差，其余 418 张叶子全一个色，网页上的「色相/明度抖动」
            # 滑杆对它们完全无效。现在**每个叶站点**都算：短枝仍按 spur_id 做簇（种子不变，
            # 带短枝的卡逐字节不变）；非短枝按站点下标分组，簇内二次抖动照旧 0.35σ。
            _tint = None
            if bool(getattr(p, "spur_jitter_enable", True)):
                _hj = float(getattr(p, "hue_jitter", 0.0) or 0.0)
                _vj = float(getattr(p, "value_jitter", 0.0) or 0.0)
                if _hj > 0 or _vj > 0:
                    import colorsys as _cs
                    if _is_spur_st:
                        _sid_c = int(st.get("spur_id") or 0)
                        _grp_key = "leaf.spur.color.%d" % _sid_c
                        _grp_key_in = "leaf.spur.color.in.%d.%d"
                        _grp_id_in = (_sid_c, int(st.get("node_index") or 0))
                    else:
                        _grp_key = "leaf.station.color.%d" % si
                        _grp_key_in = "leaf.station.color.in.%d.%d"
                        _grp_id_in = (si, k)
                    _rg_c = np.random.default_rng(derive_seed(base_seed, _grp_key))
                    _rg_c2 = np.random.default_rng(derive_seed(base_seed, _grp_key_in % _grp_id_in))
                    _h_shift = float(_rg_c.normal(0.0, _hj)) + float(_rg_c2.normal(0.0, 0.35 * _hj))  # 算法系数：簇内二次抖动 σ = 主抖动的 0.35 倍（分层噪声配比）
                    _v_shift = float(_rg_c.normal(0.0, _vj)) + float(_rg_c2.normal(0.0, 0.35 * _vj))  # 算法系数：簇内二次抖动 σ = 主抖动的 0.35 倍（分层噪声配比）
                    _tint = (1.0 + _v_shift, _h_shift)      # (明度倍率, 色相偏移 0–1)

            # 绕叶轴（叶柄方向）自转随机：只滚叶片自身，叶柄/叶基着生点不动。
            _roll_jit = float(getattr(asm, "roll_jitter_deg", 0.0) or 0.0)
            _roll_deg = float(rng.uniform(-_roll_jit, _roll_jit)) if _roll_jit > 0 else 0.0

            out.append({
                "station_index": int(si),
                "albedo_tint": _tint,
                "azimuth_deg": float(az),
                "tilt_deg": float(tilt),
                "scale": float(sc),
                "roll_deg": _roll_deg,
                "insertion_point": tuple(float(x) for x in insertion_point),
                "insertion_axis": tuple(float(x) for x in axis),
                "leaf_axis": tuple(float(x) for x in leaf_axis),
                "attachment_type": arr,
            # 契约 A-05（docs/01 §5.7）：同一父级下、同 `organ_code` 的
            # `attachment_type` 必须一致 ⇒ placement 必须带 organ_code 才能分组校验。
            "organ_code": "leaf",
                "count": int(count),
                "radial_step_deg": float(step),
                "radial_step_source": step_src,
                "radial_dir": tuple(float(x) for x in radial),
                "surface_point": tuple(float(x) for x in surface_point),
                "petiole_base_point": tuple(float(x) for x in base_point),
                "insertion_embed_mm": float(embed),
                "axillary_bud_point": tuple(float(x) for x in bud_point),
                "axillary_bud_dir": tuple(float(x) for x in bis),
                "host_order": int(st.get("order", 0)),
                "host_u": float(st.get("u", 0.0)),
                "host_radius_mm": float(R),
                "warnings": w,
            })
    return out
