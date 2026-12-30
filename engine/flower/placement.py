# -*- coding: utf-8 -*-
"""花序 / 花的整株着生位姿 —— DP-13 · 装配层。

契约来源
--------
* `docs/60-whole-plant.md` §3.1.4 —— `flower_density_per_length`（单位枝长花序数）
* `docs/60-whole-plant.md` §3.1.5 —— `flower_profile_ref`（花档案引用）
* `docs/60-whole-plant.md` §2.3 —— 花序的八个结构维度
* `docs/01-organ-taxonomy.md` §5.5 着生模式 / §5.7 A-01~A-07
* `docs/00-meta-conventions.md` §10.4 确定性

植物学依据（着生位置）
----------------------
* **顶生 `terminal`**：花序着生于主茎顶端。无限花序（总状 raceme、穗状 spike、
  伞形 umbel、头状 capitulum）多为此类 —— 主轴顶端的原基持续分化。
* **腋生 `axillary`**：花序着生于叶腋（叶与茎的夹角处）。有限花序
  （聚伞 cyme、轮伞 verticillaster、圆锥 panicle 侧枝）多为此类。
* 两者可同时存在（`both`）：如圆锥花序主轴顶生 + 侧枝腋生。

与叶序的关系
------------
腋生花序的着生点**直接复用** `engine/leaf/phyllotaxy.py::leaf_placements()`
已经算好的 `axillary_bud_point` / `axillary_bud_dir` —— 叶腋就是腋芽位置，
花序从腋芽发育而来。这样避免重复实现"叶腋在哪"。

输入
----
`stations`：`engine/stem/hosts.py::host_stations()` 的着生站列表，每项含
`{index, u, position, tangent, U, V, radius, order, ...}`。
`leaf_placements`：`leaf_placements()` 的输出（腋生模式必需）。

输出
----
placement 列表，每项：

====================  =====================================================
键                    含义
====================  =====================================================
`station_index`       着生站在 `stations` 中的序号
`mode`                `"terminal"` / `"axillary"`
`azimuth_deg`         绕宿主轴的方位角（度）
`tilt_deg`            花序轴与宿主轴的夹角（度）
`scale`               花序整体缩放
`insertion_point`     着生点（世界坐标，mm）
`insertion_axis`      宿主在该处的轴切线（单位向量）
`flower_axis`         花序轴方向（单位向量）—— 花序网格的 +Y 对齐到它
====================  =====================================================

硬约束
------
* **C-13-1 顶生必须落在主茎顶端**：`station.order == 0` 且 `u` 最大；
  不允许落在侧枝梢（否则"顶生"变成"枝顶生"）。
* **C-13-2 腋生必须落在叶腋**：位置 = 对应叶 placement 的
  `axillary_bud_point`；没有 `leaf_placements` 时腋生模式返回空列表并给出原因。
* **C-13-3 确定性**：同输入 + 同 seed ⇒ 逐位相同。
"""
from __future__ import annotations

import numpy as np

from ..morph.sources import _d
from ..rng import derive_seed

# 着生模式
FLOWER_MODES = ("terminal", "axillary", "both")


from engine.morph.sources import _d  # noqa: E402  数据层默认值读取

# 结构常数：单位换算（每米长度 → 花序数）
_MM_PER_M = 1000.0   # 数学常数：mm ↔ m 单位换算


def _unit(v) -> np.ndarray:
    a = np.asarray(v, np.float64)
    n = float(np.linalg.norm(a))
    return a / n if n > 1e-12 else np.array([0.0, 1.0, 0.0])


def _main_apex(stations: list):
    """主茎顶端站。C-13-1。

    ⚠ 2026-11-03 修（用户：「茎和花不连接」「找本质原因」）：
    原实现返回「`order==0` 中 u 最大的**叶站**」—— 叶站不在茎尖
    （`_node_positions` 把 u=1.0 让给了顶花），且茎是**弯的**，
    于是顶花被接在最后一个叶节上，与茎尖之间出现空隙。

    现在：优先用调用方注入的 `apex=True` 站（= 茎网格的**真实顶端**），
    没有注入时退回「最高主站」。
    """
    main = [s for s in stations if int(s.get("order", 0)) == 0]
    if not main:
        main = list(stations)
    if not main:
        return None
    tagged = [s for s in main if s.get("apex")]
    if tagged:
        return tagged[0]
    return max(main, key=lambda s: float(s.get("u", 0.0)))


def _azimuth_of(vec, station) -> float:
    """把方向投影到站的 (U, V) 基，返回方位角（度）。"""
    u = np.asarray(station.get("U", [1.0, 0.0, 0.0]), np.float64)
    v = np.asarray(station.get("V", [0.0, 0.0, 1.0]), np.float64)
    t = np.asarray(station.get("tangent", [0.0, 1.0, 0.0]), np.float64)
    d = np.asarray(vec, np.float64)
    d = d - t * float(np.dot(d, t))
    if np.linalg.norm(d) < 1e-12:
        return 0.0
    return float(np.degrees(np.arctan2(float(np.dot(d, v)), float(np.dot(d, u)))))


def applicable_plant_params(flower_mode: str) -> dict:
    """**植株层（装配通道）参数**的适用条件 —— 单一事实源。

    `flower_mode` 决定走哪条装配通道：
      · `terminal` 顶生单花：花**直插茎顶**（茎就是花梗），只有一朵
      · `axillary` 腋生簇生：短枝 → 撒点 → 花柄 → 插花
      · `both`     两者都有

    只对**簇生**通道有作用对象的参数，在顶生单花下**不适用**（不是 bug）。
    """
    m = str(flower_mode or "terminal")
    clustered = m in ("axillary", "both")
    return {
        "flower_density": (
            clustered,
            "需 flower_mode ≠ terminal（顶生单花恒 1 朵，没有簇生密度）"),
        "flower_peduncle_mm": (
            clustered,
            "需 flower_mode ≠ terminal（顶生单花：茎就是花梗，显式 0，不建花序梗）"),
    }


def flower_placements(*, mode: str = "terminal", stations: list,
                      leaf_placements: list | None = None,
                      density_per_length: float | None = None,
                      ref_length_mm: float | None = None,
                      tilt_deg: float | None = None,
                      tilt_jitter_deg: float | None = None,
                      scale: float | None = None,
                      peduncle_length_mm: float | None = None,
                      scale_jitter: float | None = None,
                      roll_jitter_deg: float | None = None,
                      seed: int | None = None) -> list:
    """按着生模式返回花序 placement 列表。见模块 docstring。"""
    # 缺省值只写在数据层（AGENTS.md 铁律 3）
    if density_per_length is None:
        density_per_length = float(_d("flower.placement.density_per_length"))
    if ref_length_mm is None:
        ref_length_mm = float(_d("flower.placement.ref_length_mm"))
    if tilt_deg is None:
        tilt_deg = float(_d("flower.placement.tilt_deg"))
    if tilt_jitter_deg is None:
        tilt_jitter_deg = float(_d("flower.placement.tilt_jitter_deg"))
    if scale is None:
        scale = float(_d("flower.placement.scale"))
    if peduncle_length_mm is None:
        peduncle_length_mm = float(_d("flower.placement.peduncle_length_mm"))
    m = str(mode)
    if m not in FLOWER_MODES:
        raise ValueError("flower_placements: mode 必须是 %s 之一，收到 %r"
                         % (FLOWER_MODES, mode))
    if not stations:
        return []

    base_seed = int(seed) if seed is not None else 0
    out: list = []
    tilt = float(np.deg2rad(tilt_deg))
    tj = float(np.deg2rad(abs(tilt_jitter_deg)))
    sc_jit = float(_d("flower.placement.scale_jitter")) if scale_jitter is None else float(scale_jitter)
    roll_jit = float(_d("flower.placement.roll_jitter_deg")) if roll_jitter_deg is None else float(roll_jitter_deg)

    def _jitter(i: int):
        """返回 (方位抖动, 倾角抖动, 缩放倍率, 绕花轴自转°)，确定性。

        缩放/自转只作用于花几何自身（装配层在柄端局部标架内施加），
        花柄着生点与连接位置不动。
        """
        rng = np.random.default_rng(derive_seed(base_seed, "flower.placement.%d" % i))
        d_sc = 1.0 + float(rng.normal(0.0, sc_jit)) if sc_jit > 0 else 1.0
        roll = float(rng.uniform(-roll_jit, roll_jit)) if roll_jit > 0 else 0.0
        return (float(rng.uniform(-np.pi, np.pi)) * 0.0,  # 方位：由 caller 决定是否用
                float(rng.uniform(-tj, tj)),
                d_sc, roll)

    # ── 顶生 ──
    if m in ("terminal", "both"):
        ap = _main_apex(stations)
        if ap is not None:
            t = _unit(ap["tangent"])
            pos = np.asarray(ap["position"], np.float64) + t * (
                float(peduncle_length_mm) + float(ap.get("radius", 0.0)) * 0.5)
            _, d_tilt, d_sc, d_roll = _jitter(0)
            ang = tilt + d_tilt
            # 从宿主轴偏转 ang：在 U 方向偏
            u = np.asarray(ap.get("U", [1.0, 0.0, 0.0]), np.float64)
            axis = _unit(t * np.cos(ang) + _unit(u) * np.sin(ang))
            out.append({
                "station_index": int(ap.get("index", 0)),
                "mode": "terminal",
                # 契约 A-05/A-06：分组与兼容性校验需要 organ_code / attachment_type
                "organ_code": "inflorescence",
                "attachment_type": "terminal",
                "azimuth_deg": 0.0,
                "tilt_deg": float(np.degrees(ang)),
                "scale": float(scale) * d_sc,
                "roll_deg": d_roll,
                "insertion_point": pos.tolist(),
                # ⚠ **真实着生点**（茎表面）：insertion_point 是"沿轴推开 peduncle
                #   长度之后"的位置，两者之间**原本没有任何几何** ⇒ 花悬在空中。
                #   供 generate_plant 生成可见的花梗（peduncle）。
                "host_attach_point": np.asarray(ap["position"], np.float64).tolist(),
                "insertion_axis": t.tolist(),
                "flower_axis": axis.tolist(),
                # **径向参考**（顶生单花的**横滚基准**）：
                # 花轴 = 茎顶切线 + `flower_tilt_deg` 的倾角；绕花轴的自转
                # 由站标架的 U（径向）定基准 ⇒ 与茎的标架一致、可复现。
                "radial_ref": np.asarray(u, np.float64).tolist(),
            })

    # ── 腋生 ──
    if m in ("axillary", "both"):
        lp = leaf_placements or []
        if not lp:
            # 无叶盛花期（先花后叶 / leaves_mode=off）：叶网格不建，但腋生花的着生
            # 位置原本就由叶站给出。退化到用茎站自身作腋芽位点，避免整株零花。
            lp = [{"station_index": i, "insertion_point": _p.get("position"),
                   "insertion_axis": _p.get("tangent"),
                   "axillary_bud_point": _p.get("position"),
                   "axillary_bud_dir": _p.get("tangent")}
                  for i, _p in enumerate(stations)]
            if not lp:
                return out
        # **花只长在当年生枝段**：基部是老年木，不开花。
        # 依据：花芽/花序着生在**当年生枝**的腋芽上；基部多年生枝不再开花。
        # 数据层：flower.coef.axillary_start_frac（占轴长比例，默认 0.35）
        # （不做这一步 ⇒ 均匀抽样会把**最基部**的叶腋选上 ⇒ 根部长出一朵花）
        _start_frac = float(_d("flower.coef.axillary_start_frac"))
        # 植物学：花上当年生细枝梢，不上老粗干。腋生候选站须满足：
        #   · 分枝级 ≥ axillary_min_order（默认 1=一级侧枝起；0=允许主轴腋花）
        #   · 宿主半径 ≤ axillary_host_radius_max_mm（0=关闭上限过滤）
        _min_order = int(_d("flower.coef.axillary_min_order"))
        _r_max = float(_d("flower.coef.axillary_host_radius_max_mm"))
        if (_start_frac > 0.0 or _min_order > 0 or _r_max > 1e-6) and stations:
            _u_max = max(float(st.get("u", 1.0)) for st in stations)
            _keep = []
            for _li in lp:
                try:
                    _si = int(_li.get("station_index", 0) or 0)
                    _st = stations[min(_si, len(stations) - 1)]
                    _u = float(_st.get("u", 0.0)) / max(_u_max, 1e-9)
                    _ord = int(_st.get("order", 0))
                    _rad = float(_st.get("radius", 1e9))
                except Exception:
                    _u, _ord, _rad = 1.0, 0, 1e9
                if _ord < _min_order:
                    continue
                if _r_max > 1e-6 and _rad > _r_max:
                    continue
                if _u >= _start_frac:
                    _keep.append(_li)
            if _keep:
                lp = _keep
        target = max(1, int(round(float(density_per_length)
                                  * float(ref_length_mm) / _MM_PER_M)))
        n_have = len(lp)
        if target >= n_have:
            idxs = list(range(n_have))
        else:
            # 均匀抽样（保持沿枝的分布）
            idxs = [int(round(k * (n_have - 1) / max(target - 1, 1)))
                    for k in range(target)] if target > 1 else [0]
        for j, li in enumerate(idxs):
            it = lp[int(li)]
            pos = np.asarray(it.get("axillary_bud_point",
                                    it["insertion_point"]), np.float64)
            axis = _unit(it.get("axillary_bud_dir", it["insertion_axis"]))
            host_ax = _unit(it["insertion_axis"])
            ang = float(np.degrees(np.arccos(float(np.clip(
                np.dot(axis, host_ax), -1.0, 1.0)))))
            st = stations[min(int(it.get("station_index", 0)),
                              len(stations) - 1)]
            _, d_tilt, d_sc, d_roll = _jitter(j + 1)
            # 倾角抖动：绕宿主轴旋转一点
            if abs(d_tilt) > 1e-9:
                perp = np.cross(host_ax, axis)
                if np.linalg.norm(perp) > 1e-12:
                    perp = _unit(perp)
                    axis = _unit(axis * np.cos(d_tilt) + perp * np.sin(d_tilt))
            out.append({
                "station_index": int(it.get("station_index", 0)),
                "mode": "axillary",
                "organ_code": "inflorescence",
                "attachment_type": "axillary",
                "azimuth_deg": _azimuth_of(axis, st),
                "tilt_deg": ang,
                "scale": float(scale) * d_sc,
                "roll_deg": d_roll,
                "insertion_point": pos.tolist(),
                # 腋生：着生点就是叶腋（宿主表面），花梗从这里长出去
                "host_attach_point": np.asarray(
                    it["insertion_point"], np.float64).tolist(),
                "insertion_axis": host_ax.tolist(),
                "flower_axis": axis.tolist(),
            })

    return out
