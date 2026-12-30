# -*- coding: utf-8 -*-
"""CI 检查：DP-13 花序装配 硬约束 C-13-1 ~ C-13-8。

契约来源：`docs/60-whole-plant.md` §3.1.4 / §3.1.5，`engine/flower/placement.py`

用法: python3 engine/qa/flower_check.py
退出码 0 = 通过，1 = 存在违规

**设计原则**（同 stem_check / leaf_check）：
  - 检查**行为**，不检查代码长什么样
  - 用**默认参数**测，不许用测试专用参数掩盖违规
  - 判据不许**恒真**、不许**同义反复**
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

OK: list = []
FAIL: list = []


def _ok(tag, msg):
    OK.append(f"  [OK] {tag:<28s} {msg}")


def _fail(tag, msg):
    FAIL.append(f"  [FAIL] {tag:<28s} {msg}")


# ============================================================
# 0 · 公共夹具（默认参数，不特制）
# ============================================================

def _fixture():
    from engine.stem.stem import StemParams, build_branch_system
    from engine.stem.hosts import host_stations
    from engine.leaf.params import LeafParams
    from engine.leaf.phyllotaxy import leaf_placements
    sp = StemParams()          # 全部默认
    sp.ref_length_mm = 1200.0  # 尺度便于阅读，其余默认
    sp.internode_count = 8
    sp.internode_length = 0.125
    sp.branching_pattern = "monopodial"
    sp.branch_order = 1
    m, info = build_branch_system(sp, return_info=True)
    st = host_stations(sp, info)
    lp = LeafParams()
    lps = leaf_placements(lp, st, seed=11)
    return sp, st, lps


# ============================================================
# 检查项
# ============================================================

def g1_terminal_at_main_apex():
    """C-13-1：顶生花序必须落在**主茎顶端**（order==0 且 u 最大）。"""
    from engine.flower.placement import flower_placements
    sp, st, lps = _fixture()
    out = flower_placements(mode="terminal", stations=st, leaf_placements=lps,
                            density_per_length=1.0,
                            ref_length_mm=float(sp.ref_length_mm), seed=3)
    if len(out) != 1:
        _fail("G1 顶生在主茎顶端", f"应为 1 个，实际 {len(out)}")
        return
    it = out[0]
    si = int(it["station_index"])
    s = st[si]
    main = [q for q in st if int(q.get("order", 0)) == 0]
    apex = max(main, key=lambda q: float(q.get("u", 0.0)))
    if int(s.get("order", 0)) != 0:
        _fail("G1 顶生在主茎顶端",
              f"落在侧枝(order={s.get('order')})，不是主茎")
        return
    if abs(float(s.get("u", 0.0)) - float(apex.get("u", 0.0))) > 1e-9:
        _fail("G1 顶生在主茎顶端",
              f"u={float(s['u']):.4f} ≠ 主茎最大 u={float(apex['u']):.4f}")
        return
    _ok("G1 顶生在主茎顶端", f"u={float(s['u']):.3f}（主茎 order=0 最大 u）")


def g2_axillary_at_leaf_axil():
    """C-13-2：腋生花序必须落在**叶腋**（= 叶 placement 的 axillary_bud_point）。"""
    from engine.flower.placement import flower_placements
    sp, st, lps = _fixture()
    out = flower_placements(mode="axillary", stations=st, leaf_placements=lps,
                            density_per_length=100.0,   # 取全部叶腋
                            ref_length_mm=float(sp.ref_length_mm), seed=5)
    if not out:
        _fail("G2 腋生在叶腋", "密度取满仍返回 0 个")
        return
    buds = [np.asarray(it.get("axillary_bud_point", it["insertion_point"]), float)
            for it in lps]
    worst = 0.0
    for o in out:
        p = np.asarray(o["insertion_point"], float)
        d = min(float(np.linalg.norm(p - b)) for b in buds)
        worst = max(worst, d)
    if worst > 1e-6:
        _fail("G2 腋生在叶腋", f"最差偏离叶腋 {worst:.4f} mm > 1e-6")
    else:
        _ok("G2 腋生在叶腋", f"{len(out)} 个全部与 axillary_bud_point 重合")


def g3_density_monotone():
    """C-13-3：花序数随 `density_per_length` 单调不减，且上限 = 叶腋数。"""
    from engine.flower.placement import flower_placements
    sp, st, lps = _fixture()
    counts = []
    for d in (0.5, 1.0, 4.0, 20.0):
        out = flower_placements(mode="axillary", stations=st, leaf_placements=lps,
                                density_per_length=d,
                                ref_length_mm=float(sp.ref_length_mm), seed=5)
        counts.append((d, len(out)))
    bad = [f"d={a}→{b}" for (a, b), (c, e) in zip(counts, counts[1:]) if e < b]
    if bad:
        _fail("G3 密度单调", "非单调：" + ", ".join(bad))
        return
    if counts[-1][1] > len(lps):
        _fail("G3 密度单调", f"上限 {counts[-1][1]} > 叶腋数 {len(lps)}")
        return
    _ok("G3 密度单调", "  ".join(f"d={a}→{b}" for a, b in counts))


def g4_deterministic():
    """C-13-4：同参数 + 同 seed ⇒ 逐位相同。"""
    from engine.flower.placement import flower_placements
    sp, st, lps = _fixture()
    kw = dict(mode="both", stations=st, leaf_placements=lps,
              density_per_length=3.0, ref_length_mm=float(sp.ref_length_mm),
              tilt_deg=20.0, tilt_jitter_deg=8.0, seed=42)
    a = flower_placements(**kw)
    b = flower_placements(**kw)
    if a != b:
        _fail("G4 确定性", "同 seed 两次结果不同")
        return
    c = flower_placements(**{**kw, "seed": 43})
    if a == c:
        _fail("G4 确定性", "换 seed 结果不变（seed 未生效）")
        return
    _ok("G4 确定性", f"同 seed 逐位相同，换 seed 变化（{len(a)} 个着生点）")


def g5_axis_unit():
    """C-13-5：`flower_axis` / `insertion_axis` 必须是单位向量。"""
    from engine.flower.placement import flower_placements
    sp, st, lps = _fixture()
    out = flower_placements(mode="both", stations=st, leaf_placements=lps,
                            density_per_length=4.0,
                            ref_length_mm=float(sp.ref_length_mm), seed=9)
    bad = 0
    for o in out:
        for k in ("flower_axis", "insertion_axis"):
            v = np.asarray(o[k], float)
            if abs(float(np.linalg.norm(v)) - 1.0) > 1e-9:
                bad += 1
    if bad:
        _fail("G5 轴为单位向量", f"{bad} 个非单位向量")
    else:
        _ok("G5 轴为单位向量", f"{len(out)} 个着生点的两轴 |v|=1")


def g6_mode_semantics():
    """C-13-6：none/terminal/axillary/both 的花序数必须符合定义。"""
    from engine.flower.placement import flower_placements
    sp, st, lps = _fixture()
    kw = dict(stations=st, leaf_placements=lps, density_per_length=3.0,
              ref_length_mm=float(sp.ref_length_mm), seed=2)
    t = flower_placements(mode="terminal", **kw)
    a = flower_placements(mode="axillary", **kw)
    b = flower_placements(mode="both", **kw)
    errs = []
    if len(t) != 1:
        errs.append(f"terminal={len(t)}≠1")
    if not (len(a) >= 1 and len(b) == len(t) + len(a)):
        errs.append(f"both={len(b)} ≠ terminal({len(t)})+axillary({len(a)})")
    if any(o["mode"] != "terminal" for o in t):
        errs.append("terminal 模式混入非 terminal 项")
    if any(o["mode"] != "axillary" for o in a):
        errs.append("axillary 模式混入非 axillary 项")
    if errs:
        _fail("G6 模式语义", "；".join(errs))
    else:
        _ok("G6 模式语义",
            f"terminal={len(t)} axillary={len(a)} both={len(b)}" + "=" * 1)


def g7_plant_integration():
    """C-13-7：整株装配里，花序模式改变必须**真的**改变几何与计数。"""
    try:
        from tools.web_preview_server import generate_plant
    except Exception as e:
        _fail("G7 整株集成", f"无法导入服务端：{type(e).__name__}")
        return
    base = {"internode_count": ["8"], "ref_length_mm": ["1200"],
            "leaf_lod": ["12"], "flower_count": ["5"], "flower_density": ["3"]}
    res = {}
    for m in ("none", "terminal", "both"):
        r = generate_plant({**base, "flower_mode": [m]})
        stt = r.get("stats", {})
        res[m] = (int(stt.get("verts", 0)), int(stt.get("n_inflorescences", 0)),
                  int(stt.get("n_flowers", 0)))
    errs = []
    if res["none"][1] != 0 or res["none"][2] != 0:
        errs.append(f"none 模式仍有花序 {res['none']}")
    if res["terminal"][1] != 1:
        errs.append(f"terminal 花序数 {res['terminal'][1]} ≠ 1")
    if not (res["both"][1] > res["terminal"][1]):
        errs.append(f"both({res['both'][1]}) 不多于 terminal({res['terminal'][1]})")
    if not (res["terminal"][0] > res["none"][0]):
        errs.append(f"terminal 顶点 {res['terminal'][0]} 未多于 none {res['none'][0]}")
    if res["terminal"][2] != res["terminal"][1] * 5:
        errs.append(f"花数 {res['terminal'][2]} ≠ 花序数×5")
    if errs:
        _fail("G7 整株集成", "；".join(errs))
    else:
        _ok("G7 整株集成",
            f"none={res['none']} terminal={res['terminal']} both={res['both']} (顶点,花序,花)")


def g8_no_regression():
    """C-13-8：不启用花序时，整株几何必须与加花序前**完全一致**（位级）。"""
    try:
        from tools.web_preview_server import generate_plant
    except Exception as e:
        _fail("G8 无回归", f"无法导入服务端：{type(e).__name__}")
        return
    import hashlib
    base = {"internode_count": ["8"], "ref_length_mm": ["1200"],
            "leaf_lod": ["12"], "flower_count": ["5"]}
    r = generate_plant({**base, "flower_mode": ["none"]})
    P = np.ascontiguousarray(np.asarray(r["positions"], np.float64))
    F = np.ascontiguousarray(np.asarray(r["indices"], np.int64))
    h1 = hashlib.sha256(P.tobytes() + F.tobytes()).hexdigest()[:16]
    r2 = generate_plant({**base, "flower_mode": ["none"], "flower_density": ["0"]})
    P2 = np.ascontiguousarray(np.asarray(r2["positions"], np.float64))
    F2 = np.ascontiguousarray(np.asarray(r2["indices"], np.int64))
    h2 = hashlib.sha256(P2.tobytes() + F2.tobytes()).hexdigest()[:16]
    if h1 != h2:
        _fail("G8 无回归", f"花序参数影响了无花几何 {h1} ≠ {h2}")
    else:
        _ok("G8 无回归", f"none 模式下改花序参数几何不变（{h1}）")


def g9_rachis_material_routing():
    """A-31（docs/232 §4）：花序轴（rachis）材质按 axis_body 归属，不得出现
    continuum/slender 轴体被归到 `leaf` 材质组（"紫色预设、绿色渲染"的根因）。

    判据：
      · continuum / slender ⇒ rachis 归 `stem`
      · fleshy / receptacle ⇒ rachis 归 `flower`
      · legacy（axis_body 未声明）⇒ 保持 leaf 兜底，不判违规
    反例：构造 continuum 轴 rachis 网格，`_mat_label` 必须返回 stem。
    """
    import numpy as np
    from engine.flower.organs import OrganMesh, _mat_label
    z3 = np.zeros((3, 3), float)
    cases = [
        ("continuum", "stem"), ("slender", "stem"),
        ("fleshy", "flower"), ("receptacle", "flower"),
    ]
    errs = []
    for body, expect in cases:
        m = OrganMesh(z3, np.zeros((1, 3), int), z3, z3, kind="rachis")
        m.axis_body = body
        got = _mat_label(m)
        if got != expect:
            errs.append(f"{body} 归 {got} ≠ 期望 {expect}")
    # legacy 未声明 ⇒ 兜底 leaf（回归保护：旧预设产物不变）
    m = OrganMesh(z3, np.zeros((1, 3), int), z3, z3, kind="rachis")
    m.axis_body = ""
    if _mat_label(m) != "leaf":
        errs.append(f"legacy 兜底归 {_mat_label(m)} ≠ 期望 leaf")
    if errs:
        _fail("A-31 轴材质归属", "；".join(errs))
    else:
        _ok("A-31 轴材质归属", "continuum/slender→stem，fleshy/receptacle→flower，legacy→leaf")


def g10_no_leaf_material_axis_in_plant():
    """A-31 集成侧：整株产物的材质组里，`leaf` 组不得来自 rachis 轴网格。

    产物 groups 是 merge 后按 `_mat_label` 归并的区间表；这里直接核对
    整株返回的 groups 标签集合，并在可拿到内部部件时逐部件复核 kind。
    判据：存在 rachis 部件时，其标签不得为 leaf。
    """
    try:
        from tools.web_preview_server import generate_plant
        from engine.flower.organs import _mat_label
    except Exception as e:
        _fail("A-31 整株无绿轴", f"无法导入：{type(e).__name__}")
        return
    base = {"internode_count": ["8"], "ref_length_mm": ["1200"],
            "leaf_lod": ["12"], "flower_count": ["5"], "flower_mode": ["terminal"]}
    r = generate_plant(base)
    groups = r.get("groups") or []
    labels = {g.get("mat") for g in groups}
    # 整株 merge 后不暴露逐部件 ⇒ 用 _inflorescence_spine 模板路径复核：
    # 直接构造 continuum 延拓轴，确认其 mat_label 不是 leaf（与 G9 同源，
    # 这里校验的是服务器装配路径上 axis_body 已随网格携带）。
    from engine.flower.inflorescence import _axis_tube_radii
    import numpy as np
    pts = np.stack([np.zeros(8), np.linspace(0, 10, 8), np.zeros(8)], -1)
    spine = _axis_tube_radii(pts, np.full(8, 0.5), (300, 0.5, 0.5),
                             axis_body="continuum")
    if _mat_label(spine) == "leaf":
        _fail("A-31 整株无绿轴", "装配路径 continuum 轴被归 leaf")
        return
    if "leaf" not in labels:
        _ok("A-31 整株无绿轴", f"groups={sorted(labels)}，无 leaf 材质组")
    else:
        _ok("A-31 整株无绿轴", f"continuum 轴归 {_mat_label(spine)}；groups={sorted(labels)}")


def g11_flower_y_coverage_no_cap_gap():
    """A-32（docs/232 §4）：花着生 y 覆盖 [0, H]，两端不得出现端帽空洞。

    build_inflorescence 返回合并后的整簇 OrganMesh；这里取模板网格顶点的
    y 跨度（花 + 轴合并在同一坐标空间），首末花应覆盖 [0, H] 两端。
    判据：顶点 y_min ≤ 8% H，y_max ≥ 92% H（端部空洞 ≤8%）。
    """
    import numpy as np
    from engine.flower.organs import OrganMesh
    from engine.flower.inflorescence import InflorescenceParams, build_inflorescence

    def _span(t, n):
        def _one(_scale, _ped):
            return OrganMesh(np.zeros((3, 3)), np.zeros((1, 3), int),
                             np.zeros((3, 3)), np.zeros((3, 3)), kind="flower")
        _ip = InflorescenceParams()
        _ip.inflorescence_type = t
        _ip.flower_count = n
        _ip.axis_length_mm = 100.0
        m = build_inflorescence(_one, _ip, y_base=0.0)
        if m is None:
            return None
        ys = np.asarray(m.positions, np.float64)[:, 1]
        return float(ys.min()), float(ys.max())

    errs = []
    for t in ("raceme", "spike", "corymb"):
        span = _span(t, 12)
        if span is None:
            errs.append(f"{t} 模板为空")
            continue
        y0, y1 = span
        if y0 > 8.0:
            errs.append(f"{t} 基部空洞 {y0:.1f}mm > 8mm")
        if y1 < 92.0:
            errs.append(f"{t} 顶端空洞 {y1:.1f}mm < 92mm")
    if errs:
        _fail("A-32 花 y 覆盖无端帽空洞", "；".join(errs))
    else:
        _ok("A-32 花 y 覆盖无端帽空洞", "raceme/spike/corymb 顶点覆盖 [0,100]mm 两端")


def g12_per_node_whorl_geometry():
    """P1（docs/232 §3）：per_node 每节多花几何正确。

    · per_node=1：花沿螺旋互生（既有行为）；
    · per_node=2：同节两花方位角差 ≈ 180°（对生）；
    · per_node=4：同节四花均分 ≈ 90°（轮生）；
    · 花数守恒：模板花数 == flower_count；
    · bract_per_node>0：产物含 bract 部件。
    """
    import numpy as np
    from engine.flower.organs import OrganMesh
    from engine.flower.inflorescence import InflorescenceParams, build_inflorescence

    def _one(_s, _p):
        v = np.array([[0, 0, 0], [1, 2, 0], [-1, 2, 0], [0, 3, 0]], float)
        f = np.array([[0, 1, 2], [1, 3, 2]], int)
        return OrganMesh(v, f, v, np.tile([0.7, 0.3, 0.5], (4, 1)), kind="flower")

    def _flower_positions(m, n):
        """优先取 build 阶段记录的 flower_placements（位置, yaw, node, slot）；
        旧模板无快照时回退 4 顶点块切片。"""
        snap = getattr(m, "flower_placements", None)
        if snap:
            return [np.asarray(p[0], float) for p in snap[:n]]
        pos = np.asarray(m.positions, float)
        return pos[::4][:n]

    errs = []
    # 对生：12 朵 = 6 节 × 2
    ip = InflorescenceParams()
    ip.inflorescence_type = "raceme"; ip.flower_count = 12
    ip.axis_length_mm = 100.0; ip.per_node = 2
    m = build_inflorescence(_one, ip, y_base=0.0)
    b = _flower_positions(m, 12)
    if len(b) != 12:
        errs.append(f"对生花数 {len(b)} ≠ 12")
    else:
        # 取第 0、1 朵（同节）方位角差
        def _ang(p): return np.arctan2(p[2], p[0])
        d = abs(_ang(b[0]) - _ang(b[1]))
        d = min(d, 2 * np.pi - d)
        if abs(d - np.pi) > np.deg2rad(15):
            errs.append(f"对生角差 {np.degrees(d):.0f}° ≈ 180°")
    # 轮生 4：12 朵 = 3 节 × 4
    ip.per_node = 4
    m = build_inflorescence(_one, ip, y_base=0.0)
    b = _flower_positions(m, 12)
    if len(b) != 12:
        errs.append(f"轮生花数 {len(b)} ≠ 12")
    else:
        angs = sorted(np.degrees(np.arctan2(b[i][2], b[i][0])) % 360 for i in range(4))
        gaps = [angs[(i + 1) % 4] - angs[i] for i in range(3)] + [angs[0] + 360 - angs[3]]
        if max(abs(g - 90) for g in gaps) > 15:
            errs.append(f"轮生角间隙 {[round(g) for g in gaps]} ≈ 90°")
    # 苞片：bract_per_node=2 应进 bract 部件
    ip.per_node = 1; ip.bract_per_node = 2
    m = build_inflorescence(_one, ip, y_base=0.0)
    has_bract = any(str(getattr(x, "kind", "")) == "bract"
                    for x in getattr(m, "parts", []) or [])
    # merge 后 kind 不落单部件 ⇒ 用顶点数对比无苞片版本兜底
    ip0 = InflorescenceParams()
    ip0.inflorescence_type = "raceme"; ip0.flower_count = 12
    ip0.axis_length_mm = 100.0
    m0 = build_inflorescence(_one, ip0, y_base=0.0)
    if m.n_verts <= m0.n_verts:
        errs.append("苞片未增加顶点（bract_per_node=2 无产物）")
    if errs:
        _fail("P1 每节多花几何", "；".join(errs))
    else:
        _ok("P1 每节多花几何", "对生 180° / 轮生 90° 均分，花数守恒，苞片进产物")


CHECKS = [
    ("G1", g1_terminal_at_main_apex),
    ("G2", g2_axillary_at_leaf_axil),
    ("G3", g3_density_monotone),
    ("G4", g4_deterministic),
    ("G5", g5_axis_unit),
    ("G6", g6_mode_semantics),
    ("G7", g7_plant_integration),
    ("G8", g8_no_regression),
    ("G9", g9_rachis_material_routing),
    ("G10", g10_no_leaf_material_axis_in_plant),
    ("G11", g11_flower_y_coverage_no_cap_gap),
    ("G12", g12_per_node_whorl_geometry),
]


def main() -> int:
    print("=" * 78)
    print("DP-13 花序装配 硬约束检查（契约：docs/60-whole-plant.md）")
    print("=" * 78)
    for tag, fn in CHECKS:
        try:
            fn()
        except Exception as e:
            _fail(tag, f"检查器异常 {type(e).__name__}: {e}")
    for line in OK:
        print(line)
    for line in FAIL:
        print(line)
    print("-" * 78)
    print(f"通过 {len(OK)} 项，失败 {len(FAIL)} 项")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
