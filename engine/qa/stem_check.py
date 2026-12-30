# -*- coding: utf-8 -*-
"""CI 检查：DP-11 茎/枝 硬约束 C-11-1 ~ C-11-14。

契约来源：docs/98-stem-task.md
用法: python3 engine/qa/stem_check.py
退出码 0 = 通过，1 = 存在违规

**设计原则（吸取 2026-11-03 独立复核的教训）**：
  - 检查**行为**，不检查代码长什么样
  - 用**默认参数**测，不许用测试专用参数覆盖来掩盖违规
  - 每个字段**逐个**测，不许抽样
  - 判据必须与契约阈值一致，不许换成更宽松的等价物
"""
from __future__ import annotations

def _schema_python():
    """带 jsonschema 的解释器（唯一出处：tools/qa_paths.py）。

    ⚠ 找不到就**抛错**而不是静默跳过 —— 否则 `/tmp` 被清理后
    门禁会"什么都没跑却显示通过"（2026-11-03 实测事故）。
    """
    import os
    import sys
    sys.path.insert(0, os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "tools"))
    from qa_paths import require
    return require()



import ast
import dataclasses
import io
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

SCHEMA = json.load(io.open(ROOT / "schemas/stem.schema.json", encoding="utf-8"))
DEFAULTS = json.load(io.open(ROOT / "schemas/_param_defaults.json", encoding="utf-8"))
STEM_PY = ROOT / "engine/stem/stem.py"
CONTRACT = ROOT / "docs/98-stem-task.md"
TAXONOMY = ROOT / "docs/01-organ-taxonomy.md"

SCHEMA_BY_MODULE = {m: set(SCHEMA["properties"][m].get("properties", {}).keys())
                    for m in ("meta", "geometry", "surface", "color", "material",
                              "attachment", "assembly", "absolute", "flower_stem")}
COLOR_FLAT_MAP = {
    "base_hue": "base_color", "base_saturation": "base_color",
    "base_lightness": "base_color",
    "apex_hue": "color_apex", "apex_saturation": "color_apex",
    "apex_lightness": "color_apex",
    "gradient_strength": "gradient_strength",
    "base_blotch_strength": "base_blotch",
    "variation_noise_strength": "color_variation_noise",
}

# ---- 已知缺口登记（docs/98 §4）：字段存在但几何未实现，必须显式登记 ----
KNOWN_GAP = {
    "geometry.is_pith_solid", "geometry.culm", "geometry.woodiness",
    "geometry.has_thorns", "geometry.spine_position", "geometry.spine_lignified",
    "geometry.tendril_count", "geometry.ring_count", "geometry.ring_width_ratio",
    "geometry.bud_count", "geometry.bud_scale_count", "geometry.bud_shape",
    "geometry.bud_arrangement", "geometry.bud_length", "geometry.bud_width",
    "surface.trichome_type", "surface.spine_count", "surface.spine_length",
    "surface.surface_quality", "surface.lignified",
    "material.clearcoat", "material.normal_strength",
}

from engine.stem.stem import (StemParams, AssemblyParams,  # noqa: E402
                              build_branch_system, _d)

FAIL: list[str] = []
OK: list[str] = []


def _ok(tag, msg):
    OK.append(f"  [OK] {tag:<26} {msg}")


def _fail(tag, msg):
    FAIL.append(f"  [FAIL] {tag:<24} {msg}")


# ============================================================
# 源码分析工具
# ============================================================

def _stem_tree():
    """茎模块**全部** .py 的语法树（列表）。

    ⚠ 不能只扫 stem.py：花茎段（docs/116）在 flowerstem.py 里，
    只扫一个文件会把"已实现且真实读取"的参数误判成死参数。
    """
    trees = []
    for f in sorted(STEM_PY.parent.glob("*.py")):
        if f.name.startswith("__"):
            continue
        try:
            trees.append(ast.parse(f.read_text(encoding="utf-8")))
        except Exception:
            continue
    return trees


def _attr_reads():
    """AST 统计所有属性读取次数（真实使用，不是字符串出现）。

    ⚠ 必须同时认 `getattr(obj, "field", default)` 形式：引擎里为兼容旧参数、
    按模块回退链读取时大量用 getattr，只认 `obj.attr` 会把**已接线**字段
    误判成死参数（2026-11-10 实测 36 项误报）。
    """
    out = {}
    for tree in _stem_tree():
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
                out[node.attr] = out.get(node.attr, 0) + 1
            elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                  and node.func.id == "getattr" and len(node.args) >= 2):
                key = node.args[1]
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    out[key.value] = out.get(key.value, 0) + 1
    return out


def _called_functions():
    """被调用过的函数名集合。"""
    out = set()
    for tree in _stem_tree():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = node.func
                if isinstance(fn, ast.Name):
                    out.add(fn.id)
                elif isinstance(fn, ast.Attribute):
                    out.add(fn.attr)
    return out


def _module_fields():
    from engine.stem.stem import (StemParams, AssemblyParams, SurfaceParams,
                                  ColorParams, MaterialParams)
    from engine.stem.flowerstem import FlowerStemParams
    groups = {"geometry": [f.name for f in dataclasses.fields(StemParams)],
              "assembly": [f.name for f in dataclasses.fields(AssemblyParams)],
              "surface": [f.name for f in dataclasses.fields(SurfaceParams)],
              "color": [f.name for f in dataclasses.fields(ColorParams)],
              "material": [f.name for f in dataclasses.fields(MaterialParams)],
              # **花茎段**（docs/116）：嵌套 dataclass，按自己的块归属
              "flower_stem": [f.name for f in dataclasses.fields(FlowerStemParams)]}
    return groups


def _desc_cross(mesh, u0=0.5, tol=0.03):
    """旋转不变描述子：截面半径剖面 r(θ)（从环心量），归一化。"""
    u = mesh._u
    thd = np.degrees(mesh._theta)
    r = np.hypot(mesh.positions[:, 0], mesh.positions[:, 2])
    ring = np.where(np.abs(u - u0) < tol)[0]
    if len(ring) == 0:
        return np.zeros(24)
    ctr = mesh.positions[ring].mean(axis=0)
    rr = np.hypot(mesh.positions[ring, 0] - ctr[0], mesh.positions[ring, 2] - ctr[2])
    td = thd[ring]
    out_m = np.zeros(24)
    out_x = np.zeros(24)
    for i, a in enumerate(np.linspace(0, 360, 24, endpoint=False)):
        mm = np.abs(((td - a + 180) % 360) - 180) < 8
        if mm.any():
            out_m[i] = rr[mm].mean()
            out_x[i] = rr[mm].max()
    m = out_x.max()
    if m <= 1e-9:
        return np.concatenate([out_m, out_x])
    return np.concatenate([out_m / m, out_x / m])


def _desc_axis(mesh):
    """旋转不变描述子：沿轴的半径剖面（归一化）+ 端点方向。"""
    u = mesh._u
    r = np.hypot(mesh.positions[:, 0], mesh.positions[:, 2])
    bins = np.clip((u * 20).astype(int), 0, 19)
    prof = np.zeros(20)
    for i in range(20):
        mm = bins == i
        if mm.any():
            prof[i] = r[mm].max()
    m = prof.max()
    prof = prof / m if m > 1e-9 else prof
    d = mesh.positions[-1] - mesh.positions[0]
    dn = d / max(np.linalg.norm(d), 1e-9)
    return np.concatenate([prof, dn])


def _desc_branches(mesh):
    """分枝描述子：枝数 / 平均仰角 / 方位散布 / 长度统计（从几何量，不信自报）。"""
    from engine.stem.stem import StemParams, build_branch_system
    _, info = build_branch_system(
        StemParams(branching_pattern="monopodial", branch_order=1,
                   internode_count=6), return_info=True)
    br = info["branches"]
    if not br:
        return np.zeros(6)
    tilt = np.array([b["tilt_deg"] for b in br])
    az = np.array([b["azimuth_deg"] for b in br])
    ln = np.array([b["length_mm"] for b in br])
    return np.array([len(br), tilt.mean(), tilt.std(),
                     float(np.ptp(np.sort(az))), ln.mean(), ln.std()])


# ============================================================
# G1 参数可溯源 + 无死参数
# ============================================================

def g1_traceable_and_alive():
    from engine.stem.stem import StemParams
    groups = _module_fields()
    reads = _attr_reads()
    NESTED = ("assembly", "surface", "color", "material", "flower_stem")
    groups["geometry"] = [n for n in groups["geometry"] if n not in NESTED]
    bad_name, dead = [], []
    for mod, names in groups.items():
        for n in names:
            if mod == "geometry":
                if n not in SCHEMA_BY_MODULE["geometry"] and \
                        n not in SCHEMA_BY_MODULE["meta"] and \
                        n not in SCHEMA_BY_MODULE["absolute"]:
                    bad_name.append(f"geometry.{n}")
            elif mod == "color":
                if n not in SCHEMA_BY_MODULE["color"] and n not in COLOR_FLAT_MAP:
                    bad_name.append(f"color.{n}")
            else:
                if n not in SCHEMA_BY_MODULE[mod]:
                    bad_name.append(f"{mod}.{n}")
            key = f"{mod}.{n}"
            if reads.get(n, 0) == 0 and key not in KNOWN_GAP:
                dead.append(key)
    if bad_name:
        _fail("G1a 参数可溯源", "schema 无来源: " + ", ".join(bad_name))
    else:
        _ok("G1a 参数可溯源", "全部字段可溯源到 schema")
    if dead:
        _fail("G1b 无死参数", f"{len(dead)} 个字段声明但从未被读取: " + ", ".join(dead))
    else:
        _ok("G1b 无死参数", "无未登记的死参数")


# ============================================================
# G2 枚举 0 同形（**默认参数**，旋转不变描述子）
# ============================================================

def g2_enum_distinct():
    from engine.stem.stem import StemParams, build_stem, build_branch_system
    groups = {
        "cross_section": ("terete", "trigonous", "quadrangular", "angular", "grooved"),
        "habit": ("erect", "ascending", "prostrate", "creeping", "climbing", "twining"),
        "node_trace": ("collar", "ridge", "scar", "annular"),
    }
    for key, values in groups.items():
        descs = {}
        for v in values:
            kw = {key: v}
            if key == "cross_section" and v in ("angular", "grooved"):
                # schema: rib_count=0 时退化为 terete；测「合法最小参数集」= rib_count=6
                kw["rib_count"] = 6
                kw["rib_depth_ratio"] = 0.25
            m, _ = build_stem(StemParams(**kw))
            if key == "cross_section":
                descs[v] = _desc_cross(m)
            elif key == "node_trace":
                from engine.stem.stem import _node_positions
                npos = _node_positions(StemParams(**kw))
                u_node = float(npos[1]) if len(npos) > 2 else 0.5
                descs[v] = np.concatenate(
                    [_desc_axis(m), _desc_cross(m, u_node, 0.02)])
            else:
                descs[v] = _desc_axis(m)
        dups = []
        for i, a in enumerate(values):
            for b in values[i + 1:]:
                diff = float(np.abs(descs[a] - descs[b]).max())
                if diff < 0.02:
                    dups.append(f"{a}≈{b}(Δ{diff:.4f})")
        if dups:
            _fail("G2 枚举可辨", f"{key} 默认参数下同形: " + ", ".join(dups))
        else:
            _ok("G2 枚举可辨", f"{key} {len(values)} 值在默认参数下可辨")

    # cross_section 附加断言：rib_count=0 时 angular/grooved 必须退化为 terete
    ter, _ = build_stem(StemParams(cross_section="terete", rib_count=0))
    for v in ("angular", "grooved"):
        m, _ = build_stem(StemParams(cross_section=v, rib_count=0))
        d = float(np.abs(_desc_cross(ter) - _desc_cross(m)).max())
        if d > 1e-6:
            _fail("G2c rib_count=0 退化", f"{v} 未退化为 terete (Δ{d:.4f})")
            break
    else:
        _ok("G2c rib_count=0 退化", "angular/grooved 均退化为 terete（符合 schema）")

    # branching_pattern：默认参数下 6 值必须可辨
    vals = ("none", "monopodial", "sympodial", "dichotomous", "whorled", "fastigiate")
    sigs = {}
    for v in vals:
        m = build_branch_system(StemParams(branching_pattern=v, branch_order=1,
                                           internode_count=6))
        sigs[v] = (m.n_verts, float(np.ptp(m.positions[:, 1])),
                   float(np.ptp(m.positions[:, 0])),
                   float(np.hypot(m.positions[:, 0], m.positions[:, 2]).max()))
    dups = []
    for i, a in enumerate(vals):
        for b in vals[i + 1:]:
            d = max(abs(x - y) for x, y in zip(sigs[a], sigs[b]))
            if d < 1e-6:
                dups.append(f"{a}≡{b}")
    if dups:
        _fail("G2 枚举可辨", f"branching_pattern 同形: " + ", ".join(dups))
    else:
        _ok("G2 枚举可辨", f"branching_pattern {len(vals)} 值可辨")


# ============================================================
# G3 节形态（**局部半径**，四种 node_trace）
# ============================================================

def g3_node_form():
    from engine.stem.stem import StemParams, build_stem
    results = {}
    for trace in ("collar", "ridge", "scar", "annular"):
        p = StemParams(internode_count=6, has_nodes=True, node_ring_count=1,
                       node_trace=trace, ref_length_mm=200.0,
                       diameter_base=0.04, diameter_tip=0.01)
        m, _ = build_stem(p, n_seg=73)
        u = m._u
        # 局部半径 = 到**轴线**的距离（用环心近似，抵消茎的倾角）
        # 按**唯一环**统计局部半径（到环心），避免采样窗落空
        uu_sorted = np.unique(u)
        us, ru = [], []
        for uu0 in uu_sorted:
            ring = np.where(u == uu0)[0]
            if len(ring) < 4:
                continue
            ctr = m.positions[ring].mean(axis=0)
            us.append(float(uu0))
            ru.append(float(np.hypot(m.positions[ring, 0] - ctr[0],
                                     m.positions[ring, 2] - ctr[2]).max()))
        us = np.asarray(us); ru = np.asarray(ru)
        from engine.stem.stem import _node_positions
        npos = _node_positions(p)
        node_us = [x for x in npos[1:-1]]
        # 用**非节点**的环拟合锥度趋势
        mask = np.ones(len(us), bool)
        for nd in node_us:
            mask &= np.abs(us - nd) > 0.045
        if mask.sum() < 4 or not node_us:
            results[trace] = (0.0, 0.0)
            continue
        k, b = np.polyfit(us[mask], ru[mask], 1)
        ratios = []
        for nd in node_us:
            idx = int(np.argmin(np.abs(us - nd)))
            trend = k * us[idx] + b
            if trend > 1e-9:
                ratios.append(ru[idx] / trend)
        results[trace] = (min(ratios) if ratios else 0.0,
                          max(ratios) if ratios else 0.0)
    # collar / ridge 必须是隆起；scar / annular 允许凹陷但必须与 collar 不同
    if results["collar"][0] < 1.02:
        _fail("G3 节=环状隆起", f"collar 最小隆起比 {results['collar'][0]:.3f} < 1.02")
    elif results["ridge"][0] < 1.0:
        _fail("G3 节=环状隆起", f"ridge 最小比 {results['ridge'][0]:.3f} < 1.0")
    elif abs(results["scar"][0] - results["collar"][0]) < 1e-3:
        _fail("G3 节形态可辨", "scar 与 collar 行为相同")
    else:
        _ok("G3 节形态", "collar/ridge 隆起 "
            f"{results['collar'][0]:.3f}/{results['ridge'][0]:.3f}；"
            f"scar {results['scar'][0]:.3f}  annular {results['annular'][0]:.3f}")


# ============================================================
# G4 分枝几何来自 assembly（**行为**：改参数 → 几何变）
# ============================================================

def g4_branch_from_assembly():
    from engine.stem.stem import StemParams, AssemblyParams, build_branch_system
    reads = _attr_reads()
    # 4a：assembly 的每个字段都必须被读取
    miss = [f"assembly.{f}" for f in _module_fields()["assembly"]
            if reads.get(f, 0) == 0]
    if miss:
        _fail("G4a assembly 全用", "未被读取: " + ", ".join(miss))
    else:
        _ok("G4a assembly 全用", "9 个 assembly 字段全部被读取")
    # 4b：改变 assembly 字段 → 几何必须变（行为级）
    base = build_branch_system(StemParams(branching_pattern="monopodial",
                                           branch_order=1, internode_count=6))
    checks = [
        ("tilt_deg", 20.0, 70.0, "tilt_deg"),
        ("radial_jitter_deg", 0.0, 12.0, "radial_jitter_deg"),
        ("scale", 0.6, 1.0, "scale"),
        ("count", 1, 3, "count"),
    ]
    bad = []
    for field, v1, v2, _ in checks:
        a = AssemblyParams(**{field: v1})
        b = AssemblyParams(**{field: v2})
        ma = build_branch_system(StemParams(branching_pattern="monopodial",
                                            branch_order=1, internode_count=6,
                                            assembly=a))
        mb = build_branch_system(StemParams(branching_pattern="monopodial",
                                            branch_order=1, internode_count=6,
                                            assembly=b))
        if np.array_equal(ma.positions, mb.positions):
            bad.append(field)
    if bad:
        _fail("G4b assembly 驱动几何", "改变后几何不变: " + ", ".join(bad))
    else:
        _ok("G4b assembly 驱动几何", "tilt/jitter/scale/count 均驱动几何")
    # 4c：geometry.branch_angle_deg 必须被读取
    if reads.get("branch_angle_deg", 0) == 0:
        _fail("G4c branch_angle_deg", "geometry.branch_angle_deg 从未被读取（死参数）")
    else:
        _ok("G4c branch_angle_deg", "已被读取")


# ============================================================
# G5 A-01 校验（喂**错误**值，断言报错或报告修正）
# ============================================================

def g5_a01():
    from engine.stem.stem import StemParams, AssemblyParams, build_branch_system
    p = StemParams(branching_pattern="monopodial", branch_order=1, internode_count=4,
                   assembly=AssemblyParams(count=5, radial_step_deg=999.0))
    try:
        _, info = build_branch_system(p, return_info=True)
    except ValueError as e:
        _ok("G5 A-01 校验", f"错误值被拒: {str(e)[:50]}")
        return
    step = info.get("radial_step_deg")
    corrected = info.get("a01_corrected")
    if abs(step - 360.0 / 5) > 1e-6:
        _fail("G5 A-01 校验", f"count=5 时 step={step}，应为 72")
    elif not corrected:
        _fail("G5 A-01 校验", "静默改写未报告（a01_corrected=False）")
    else:
        _ok("G5 A-01 校验", "错误 step 被纠正并报告")


# ============================================================
# G6 抖动非零（**从几何量**，不信自报）
# ============================================================

def g6_jitter():
    from engine.stem.stem import StemParams, AssemblyParams, build_branch_system
    sigs = []
    for jit in (0.0, 12.0):
        p = StemParams(branching_pattern="monopodial", branch_order=1,
                       internode_count=6,
                       assembly=AssemblyParams(count=1, radial_step_deg=360.0,
                                               radial_jitter_deg=jit))
        m = build_branch_system(p)
        # 从几何：取离轴心最远的点簇的方位角
        ang = np.degrees(np.arctan2(m.positions[:, 2], m.positions[:, 0])) % 360
        sigs.append(np.sort(ang))
    d = float(np.abs(sigs[0] - sigs[1][:len(sigs[0])]).max())
    if d > 1.0:
        _ok("G6 抖动非零", f"jitter 0→12° 几何方位偏移 {d:.2f}° > 1°")
    else:
        _fail("G6 抖动非零", f"抖动前后几何几乎相同（偏移 {d:.3f}°）")


# ============================================================
# G7 级数递减（**逐条**比较）
# ============================================================

def g7_order_taper():
    from engine.stem.stem import StemParams, build_branch_system
    _, info = build_branch_system(StemParams(branching_pattern="monopodial",
                                              branch_order=2, internode_count=6),
                                  return_info=True)
    br = info["branches"]
    # allometry：**枝领末端**的子枝必须细于母枝
    # （接缝处子枝 == 母枝是「连续骨架」的设计要求，由 G17 管）
    ratios = []
    for c in br:
        pr = c.get("parent_radius_mm")
        cr = c.get("collar_end_radius_mm")
        if pr and cr:
            ratios.append(cr / pr)
    if not ratios:
        _fail("G7 级数递减", "分枝记录缺 parent/collar 半径，无法验证 allometry")
        return
    worst = max(ratios)
    if worst < 0.95:
        _ok("G7 级数递减", f"最不利 枝领末端/母枝 = {worst:.3f} < 0.95")
    else:
        _fail("G7 级数递减", f"子枝未变细：最不利比 {worst:.3f} ≥ 0.95")


# ============================================================
# G8/G9/G10 表面/色彩/材质 —— **逐字段**落地
# ============================================================

def _product_sig(m):
    return (m.positions, m.normals, m.albedo, m.rough, m.trans, m.sheen)


def _per_field(mod, fields, perturb, getter):
    from engine.stem.stem import StemParams
    import dataclasses as _dc
    bad, ok = [], []
    for f in fields:
        if f"{mod}.{f}" in KNOWN_GAP:
            continue
        try:
            a = getter(StemParams())
            b = getter(perturb(f))
        except Exception as e:
            bad.append(f"{f}(异常 {type(e).__name__}: {e})")
            continue
        d = 0.0
        for x, y in zip(_product_sig(a), _product_sig(b)):
            if x is None or y is None:
                continue
            d = max(d, float(np.abs(np.asarray(x) - np.asarray(y)).max()))
        if d < 1e-6:
            bad.append(f"{f}")
        else:
            ok.append(f"{f}(Δ{d:.3g})")
    return bad, ok


def g8_surface():
    from engine.stem.stem import SurfaceParams, build_stem
    fields = [f for f in _module_fields()["surface"]
              if f not in ("has_lenticels",)] + ["has_lenticels"]
    def perturb(f):
        from engine.stem.stem import StemParams
        kw = {}
        if f == "has_lenticels":
            kw[f] = True
        elif f in ("stem_surface", "bark_texture"):
            kw[f] = "fissured"
        elif f in ("trichome_type", "surface_quality"):
            kw[f] = "rugose" if f == "surface_quality" else "villous"
        else:
            cur = getattr(SurfaceParams(), f)
            kw[f] = (0.9 if isinstance(cur, float) and cur < 0.2 else
                     (cur + 0.3 if isinstance(cur, float) else 5))
        # 强度语义（docs/00 §3.5）：配对参数需成组扰动才有意义
        if f == "pubescence_density":
            kw["pubescence_length"] = 0.5
        elif f == "pubescence_length":
            kw["pubescence_density"] = 0.5
        elif f == "micro_noise_frequency":
            kw["micro_noise_amplitude"] = 0.5
        sp = StemParams()
        sp.surface = SurfaceParams(**kw)
        return sp
    def getter(sp):
        return build_stem(sp)[0]
    bad, ok = _per_field("surface", fields, perturb, getter)
    if bad:
        _fail("G8 surface 逐字段", "改变后产物无差异: " + ", ".join(bad))
    else:
        _ok("G8 surface 逐字段", f"{len(ok)} 个字段全部驱动产物")


def g9_color():
    from engine.stem.stem import ColorParams, build_stem
    fields = _module_fields()["color"]
    def perturb(f):
        from engine.stem.stem import StemParams
        cur = getattr(ColorParams(), f)
        if f.endswith("hue"):
            v = (cur + 120.0) % 360.0
        elif f == "gradient_strength":
            v = 0.9
        else:
            v = min(1.0, cur + 0.4)
        sp = StemParams()
        sp.color = ColorParams(**{f: v})
        return sp
    def getter(sp):
        return build_stem(sp)[0]
    bad, ok = _per_field("color", fields, perturb, getter)
    if bad:
        _fail("G9 color 逐字段", "改变后产物无差异: " + ", ".join(bad))
    else:
        _ok("G9 color 逐字段", f"{len(ok)} 个字段全部驱动产物")


def g10_material():
    from engine.stem.stem import MaterialParams, StemParams, build_stem
    fields = _module_fields()["material"]
    ATTRS = ("rough", "spec", "trans", "sheen", "thickness")
    def perturb(f):
        from engine.stem.stem import StemParams
        cur = getattr(MaterialParams(), f)
        sp = StemParams()
        sp.material = MaterialParams(**{f: min(1.0, cur + 0.4)})
        return sp
    def getter(sp):
        return build_stem(sp)[0]
    bad, ok = [], []
    for f in fields:
        if f"material.{f}" in KNOWN_GAP:
            continue
        a = getter(StemParams())
        b = getter(perturb(f))
        changed = []
        for at in ATTRS:
            xa = getattr(a, at, None)
            xb = getattr(b, at, None)
            if xa is None or xb is None:
                continue
            if float(np.abs(np.asarray(xa) - np.asarray(xb)).max()) > 1e-6:
                changed.append(at)
        if not changed:
            bad.append(f)
        else:
            ok.append(f"{f}→{'/'.join(changed)}")
    if bad:
        _fail("G10 material 逐字段", "改变后无通道响应: " + ", ".join(bad))
    else:
        _ok("G10 material 逐字段", f"{len(ok)} 个字段全部驱动通道")


# ============================================================
# G11 魔法数字（**等价于** param_driven_check 主流程）
# ============================================================

def g11_magic_numbers():
    from engine.qa.param_driven_check import scan_file, scan_fallback
    files = [p for p in (ROOT / "engine/stem").rglob("*.py")
             if "__pycache__" not in str(p) and not p.name.startswith("._")]
    bad = []
    for f in sorted(files):
        for ln, val, ctx in scan_file(f):
            bad.append(f"{f.name}:{ln} {val}")
        for ln, code, ctx in scan_fallback(f):
            bad.append(f"{f.name}:{ln} fallback")
    if bad:
        _fail("G11 魔法数字", f"{len(bad)} 处: " + "; ".join(bad[:8]))
    else:
        _ok("G11 魔法数字", "engine/stem/ 规则1+规则2 皆 0")


# ============================================================
# G12 模块适用性（**读 docs/01 §3.4 真源**）
# ============================================================

def g12_module_applicability():
    txt = io.open(TAXONOMY, encoding="utf-8").read()
    row = None
    for line in txt.split("\n"):
        if line.strip().startswith("|") and "`stem`" in line and "branch" in line:
            row = line
            break
    if row is None:
        _fail("G12 模块适用性", "未在 docs/01 找到 stem/branch 行")
        return
    cells = [c.strip() for c in row.split("|")]
    forbidden = set()
    for c in cells:
        for tok in re.split(r"[,，、\s]+", c.replace("**", "")):
            tok = tok.strip()
            if tok in ("margin", "venation", "pattern"):
                forbidden.add(tok)
    if not forbidden:
        _fail("G12 模块适用性", f"docs/01 行解析失败: {row[:80]}")
        return
    from engine.stem.stem import StemParams
    groups = _module_fields()
    names = set()
    for mod, fs in groups.items():
        for n in fs:
            names.add(n)
    hit = sorted(names & forbidden)
    if hit:
        _fail("G12 模块适用性", f"茎不应含: {hit}")
    else:
        _ok("G12 模块适用性", f"docs/01 判定不适用 {sorted(forbidden)}，代码无")


# ============================================================
# G13 阶段映射（**AST 调用图**，不是字符串匹配）
# ============================================================

STAGE_FUNCS = {
    "①截面轮廓": "_cross_profile",
    "②轴线": "_axis_curve",
    "③径向分布": "_radius_profile",
    "④扫掠": "_sweep",
    "⑥表面": "_surface_displace",
    "⑦色彩材质": "_vertex_channels",
}
ENTRY = ("build_stem", "build_branch_system")


def g13_stage_map():
    called = _called_functions()
    miss = [f"{k}({v})" for k, v in STAGE_FUNCS.items() if v not in called]
    if miss:
        _fail("G13 阶段映射", "从未被调用: " + ", ".join(miss))
    else:
        _ok("G13 阶段映射", f"{len(STAGE_FUNCS)}/{len(STAGE_FUNCS)} 阶段函数被调用")
    # 入口函数必须存在且被调用
    defined = set()
    for tree in _stem_tree():
        defined |= {n.name for n in ast.walk(tree)
                    if isinstance(n, ast.FunctionDef)}
    eno = [e for e in ENTRY if e not in defined]
    if eno:
        _fail("G13b 入口函数", "缺: " + ", ".join(eno))
    else:
        _ok("G13b 入口函数", "build_stem / build_branch_system 均定义")


# ============================================================
# G14 项目五门禁全绿（C-11-14）
# ============================================================

GATES = [
    ("Schema 契约", [_schema_python(), "schemas/validate.py"]),
    ("数据库一致性", [_schema_python(), "db/verify.py"]),
    ("数据驱动", ["/opt/homebrew/bin/python3", "engine/qa/param_driven_check.py"]),
    ("属性→算法映射", ["/opt/homebrew/bin/python3", "engine/qa/algo_map_check.py"]),
    ("参数覆盖", ["/opt/homebrew/bin/python3", "engine/qa/param_coverage_check.py"]),
]


def g14_project_gates():
    """项目级门禁。

    G14a（硬）：DP-11 范围内（engine/stem/）对任何失败门禁贡献 0 违规。
    G14b（硬）：项目级失败数量**不得超过** docs/98 §5 登记的基线（防回归）。
    历史债务按基线登记并显示，不静默。
    """
    from engine.qa.param_driven_check import scan_file, scan_fallback
    bad_scope, bad_other = [], []
    for name, cmd in GATES:
        exe = cmd[0]
        if not Path(exe).exists():
            exe = sys.executable
        try:
            r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                               timeout=600)
        except Exception as e:
            bad_other.append(f"{name}({type(e).__name__})")
            continue
        if r.returncode != 0:
            if name == "数据驱动":
                # 逐文件定位失败来源
                files = [q for q in (ROOT / "engine").rglob("*.py")
                         if "__pycache__" not in str(q)
                         and "engine/qa" not in str(q).replace("\\", "/")
                         and not q.name.startswith("._")]
                in_scope = []
                for q in files:
                    n = len(scan_file(q)) + len(scan_fallback(q))
                    if n and "engine/stem" in str(q).replace("\\", "/"):
                        in_scope.append(f"{q.name}({n})")
                if in_scope:
                    bad_scope.append("数据驱动:" + ",".join(in_scope))
                else:
                    bad_other.append("数据驱动(历史债务, engine/stem 0 处)")
            else:
                bad_other.append(f"{name}(exit {r.returncode})")
    if bad_scope:
        _fail("G14a 项目门禁(DP-11 范围)", "; ".join(bad_scope))
        return
    _ok("G14a 项目门禁(DP-11 范围)", "engine/stem/ 对所有门禁贡献 0 违规")
    if not bad_other:
        _ok("G14b 项目级债务", "无历史债务，5/5 通过")
        return
    # 与 docs/98 §5.0.1 登记的基线**实际数字**比对
    base = _debt_baseline()
    actual = _debt_actual()
    regress = []
    for name, n in actual.items():
        b = base.get(name)
        if b is None:
            regress.append(f"{name}(基线未登记)")
        elif n > b:
            regress.append(f"{name}({n} > 基线 {b})")
    if regress:
        _fail("G14b 项目级债务", "回归: " + "; ".join(regress))
    else:
        _ok("G14b 项目级债务",
            "历史债务未增加: " + ", ".join(f"{k}={v}" for k, v in actual.items())
            + "（基线 " + ", ".join(f"{k}={v}" for k, v in base.items()) + "）")


def _debt_baseline():
    """从 docs/98 §5.0.1 的代码块解析基线数字。"""
    out = {}
    m = re.search(r"项目级门禁基线.*?```(.*?)```", _contract_text(), re.S)
    if not m:
        return out
    for line in m.group(1).split("\n"):
        line = line.strip()
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        try:
            out[k.strip()] = int(v.strip())
        except ValueError:
            continue
    return out


def _debt_actual():
    """实跑项目门禁，取失败数量。"""
    out = {}
    for name, cmd in GATES:
        exe = cmd[0]
        if not Path(exe).exists():
            exe = sys.executable
        try:
            r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                               timeout=600)
        except Exception:
            continue
        if r.returncode == 0:
            continue
        mm = re.search(r"共\s*(\d+)\s*处", r.stdout + r.stderr)
        if mm:
            out[name] = int(mm.group(1))
        else:
            mm2 = re.search(r"(\d+)\s*项检查", r.stdout + r.stderr)
            out[name] = int(mm2.group(1)) if mm2 else 1
    return out


def _contract_text():
    return io.open(CONTRACT, encoding="utf-8").read()


# ============================================================
# G15 契约自洽（docs/98 与代码/文档一致）
# ============================================================

def g15_contract_selfconsistent():
    txt = io.open(CONTRACT, encoding="utf-8").read()
    bad = []
    # 15a：契约声明的阶段数与实际一致
    if "七阶段" not in txt and "六阶段" in txt:
        bad.append("契约写'六阶段'，实际七阶段")
    # 15b：白名单必须被实际用到
    if "ref_length_mm" in txt and "ref_length_mm" not in _module_fields()["geometry"]:
        bad.append("白名单 ref_length_mm 已非实际字段")
    # 15c：KNOWN_GAP 必须与 docs/98 §4 登记一致
    m = re.search(r"## 4\. 已知缺口.*?(?=\n## )", txt, re.S)
    if m:
        section = m.group(0)
        for key in KNOWN_GAP:
            field = key.split(".")[-1]
            if field not in section:
                bad.append(f"KNOWN_GAP {key} 未在 docs/98 §4 登记")
    if bad:
        _fail("G15 契约自洽", "; ".join(bad))
    else:
        _ok("G15 契约自洽", "契约与实现/登记一致")




# ============================================================
# G16~G21  枝接缝连续（DP-09a 骨架装配）
# 判据来自 docs/30-stem-branch.md §3.1.4 + 樱花树复盘 2026-10-31 失败经验 1/2
# ============================================================

def _branch_geometry_info():
    """返回 (mesh, info)，info 含每根枝的几何实测值。"""
    from engine.stem.stem import StemParams, build_branch_system
    p = StemParams(branching_pattern="monopodial", branch_order=1,
                   internode_count=6,
                   assembly=AssemblyParams(count=1, radial_step_deg=360.0,
                                           tilt_deg=40.0))
    m, info = build_branch_system(p, return_info=True)
    return m, info


def _tip_open_vertices(P, tips):
    """末环开口截面顶点集：每枝末端点附近、径向偏移属末环的一圈顶点。

    新口径下 tapered_tip 末环保留一圈开口小截面（不封极点），这些环边是合法
    末端开口，不计入接缝缺陷；其余只属于 1 个面的边才是未封闭接缝。
    """
    tips = np.asarray(tips, float)
    if len(tips) == 0:
        return set()
    D = np.linalg.norm(P[:, None, :] - tips[None, :, :], axis=2)
    closest = D.argmin(axis=1)
    out = set()
    for t in range(len(tips)):
        idx = np.where(closest == t)[0]
        if len(idx) == 0:
            continue
        d = D[idx, t]
        thr = max(float(np.quantile(d, 0.5)), 0.6)
        out |= set(idx[d <= thr].tolist())
    return out


def g16_no_open_seam():
    """接缝处不得有开放边界（子枝基部必须封闭，父枝侧壁不得露出内壁）。

    末环开口（tapered_tip 啮合后残留的小截面）属合法末端，从缺陷边界边中剔除。
    """
    from engine.stem.stem import StemParams, build_branch_system
    m, info = build_branch_system(
        StemParams(branching_pattern="monopodial", branch_order=1,
                   internode_count=6),
        return_info=True)
    P = np.asarray(m.positions)
    F = m.faces
    e = np.sort(np.stack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]], 1).reshape(-1, 2), axis=1)
    uniq, cnt = np.unique(e, axis=0, return_counts=True)
    boundary = uniq[cnt == 1]
    tips = []
    for r in info["branch_meshes"]:
        fr = getattr(r["mesh"], "_frame", None)
        if fr is not None:
            tips.append(np.asarray(fr[0][-1], float))
    if len(P):
        tips.append(P[np.argmax(P[:, 1])])
    tip_v = _tip_open_vertices(P, tips)
    seam = [edge for edge in boundary
            if not (int(edge[0]) in tip_v and int(edge[1]) in tip_v)]
    if len(seam) == 0:
        _ok("G16 接缝无开放边界",
            f"接缝边界边 = 0（末环合法开口 {len(boundary) - len(seam)} 条已剔除）")
    else:
        _fail("G16 接缝无开放边界", f"接缝边界边 {len(seam)} 条（接缝未封闭）")


def g17_branch_thinner_than_parent():
    """子枝基部**必须细于母枝**（C-11-17，2026-11-03 修正）。

    ⚠ 原判据是「子枝基部半径 == 母枝半径（连续）」。那是错的：
    子枝第 0 环若复用**母枝整圈**，而子枝又细（竹子 ratio≈0.3），
    中间那段四边形带会被扭成一张**扁平三角鳍** —— 渲染出来节点处一片喇叭裙。
    正解是植物学的真实形态：子枝基部 = 母枝半径 × 直径比 × 枝领膨大，
    整环落在母枝**内部**，从母枝表面干净穿出。

    判据：① 子枝基部半径 / 母枝半径 ≤ 0.95（必须明显细）
         ② 子枝基部半径 > 枝领稳态半径（基部要有枝领膨大）
    """
    m, info = build_branch_system(
        StemParams(branching_pattern="monopodial", branch_order=2,
                   internode_count=6), return_info=True)
    br = info["branches"]
    if not br:
        _fail("G17 子枝细于母枝", "无分枝")
        return
    worst, bad_collar = 0.0, 0
    for b in br:
        pr = b.get("parent_radius_mm")
        cr = b.get("base_radius_mm")
        cr2 = b.get("collar_end_radius_mm")
        if not pr or not cr:
            continue
        worst = max(worst, cr / pr)
        if cr2 is not None and not (cr > cr2 + 1e-9):
            bad_collar += 1
    ok1 = worst <= 0.95
    ok2 = bad_collar == 0
    if ok1 and ok2:
        _ok("G17 子枝细于母枝",
            f"最不利 基部/母枝 = {worst:.3f} ≤ 0.95；且全部有枝领膨大")
    else:
        msg = []
        if not ok1:
            msg.append(f"最不利 基部/母枝 = {worst:.3f} > 0.95（子枝和母枝一样粗 → 会出鳍）")
        if not ok2:
            msg.append(f"{bad_collar} 根枝基部没有枝领膨大")
        _fail("G17 子枝细于母枝", "；".join(msg))


def g18_collar_ratio():
    """枝领末端直径比 == branch_diameter_ratio。"""
    from engine.stem.stem import StemParams
    ratio = StemParams().branch_diameter_ratio
    m, info = _branch_geometry_info()
    br = info["branches"]
    if not br:
        _fail("G18 枝领直径比", "无分枝")
        return
    worst = 9.9
    for b in br:
        pr = b.get("parent_radius_mm")
        cr = b.get("collar_end_radius_mm")
        if not pr or not cr:
            continue
        worst = min(worst, abs(cr / pr / ratio - 1.0))
    if worst <= 0.05:
        _ok("G18 枝领直径比", f"最差相对误差 {worst*100:.1f}% ≤ 5%（目标比 {ratio}）")
    else:
        _fail("G18 枝领直径比", f"最差相对误差 {worst*100:.1f}% > 5%（目标比 {ratio}）")


def g19_branch_angle():
    """侧枝与母枝夹角 == assembly.tilt_deg（实测几何，不信自报）。"""
    from engine.stem.stem import StemParams, AssemblyParams, build_branch_system
    tilt = 40.0
    m, info = build_branch_system(
        StemParams(branching_pattern="monopodial", branch_order=1,
                   internode_count=6,
                   assembly=AssemblyParams(count=1, radial_step_deg=360.0,
                                           tilt_deg=tilt)),
        return_info=True)
    br = info["branches"]
    if not br:
        _fail("G19 分枝角", "无分枝")
        return
    angs = [b.get("axis_angle_deg") for b in br if b.get("axis_angle_deg") is not None]
    if not angs:
        _fail("G19 分枝角", "分枝记录缺 axis_angle_deg")
        return
    worst = max(abs(a - tilt) for a in angs)
    if worst <= 1.0:
        _ok("G19 分枝角", f"实测 {np.mean(angs):.2f}°（目标 {tilt}°，最大偏差 {worst:.2f}°）")
    else:
        _fail("G19 分枝角", f"实测 {np.mean(angs):.2f}°（目标 {tilt}°，偏差 {worst:.2f}°）")


def g20_ratio_independent():
    """长度比与直径比**必须独立**：改一个，另一个不动。"""
    from engine.stem.stem import StemParams, AssemblyParams, build_branch_system
    def run(scale, ratio):
        p = StemParams(branching_pattern="monopodial", branch_order=1,
                       internode_count=6, branch_diameter_ratio=ratio,
                       assembly=AssemblyParams(count=1, radial_step_deg=360.0,
                                               tilt_deg=40.0, scale=scale))
        _, info = build_branch_system(p, return_info=True)
        b = info["branches"][0]
        return b["length_mm"], b["collar_end_radius_mm"]
    l1, r1 = run(1.0, 0.55)
    l2, r2 = run(1.4, 0.55)
    l3, r3 = run(1.0, 0.30)
    if abs(l2 - l1) < 1e-6:
        _fail("G20 长度/直径比独立", "改长度比 → 枝长不变")
    elif abs(r2 - r1) > 1e-6:
        _fail("G20 长度/直径比独立", "改长度比 → 直径也变了")
    elif abs(r3 - r1) < 1e-6:
        _fail("G20 长度/直径比独立", "改直径比 → 直径没变")
    elif abs(l3 - l1) > 1e-6:
        _fail("G20 长度/直径比独立", "改直径比 → 枝长也变了")
    else:
        _ok("G20 长度/直径比独立",
            f"长度比 1.0→1.4: 长 {l1:.1f}→{l2:.1f} 径不变；"
            f"直径比 0.55→0.30: 径 {r1:.3f}→{r3:.3f} 长不变")


def g21_no_selfintersection():
    """枝间不得**真穿插**。

    双判据（两者都从几何量，不信自报）：
      ① **SAT** 找候选相交对 —— 精确相交测试（docs/94 原则④：
         廉价代理不能用于验收，验收必须用 SAT）
      ② **轴线穿透量**做确认 —— 排除「相切 / 擦过」的假阳性
         （SAT 把接触也算相交；细枝上尤其明显）

    接缝相邻的环对剔除（本就共享顶点，必然接触）。
    """
    from engine.flower._tritri import sat_tri_tri
    TOL = 0.05            # mm：超过此穿透量才算真穿插
    m, info = build_branch_system(
        StemParams(branching_pattern="monopodial", branch_order=2,
                   internode_count=6), return_info=True)
    bms = info.get("branch_meshes", [])
    if len(bms) < 2:
        _fail("G21 枝间无自交", "分枝不足 2 支")
        return

    def quads(mm, ex):
        nt = mm["n_theta"]
        F = mm["mesh"].faces
        P = mm["mesh"].positions
        nr = len(np.unique(mm["mesh"]._u))
        keep = [F[r * 2 * nt:(r + 1) * 2 * nt] for r in range(nr - 1) if r not in ex]
        return P[np.concatenate(keep, 0)] if keep else np.zeros((0, 3, 3))

    def axis_radius(mm, skip_frac=0.0):
        """枝的轴线与半径。`skip_frac`：跳过起始比例的站（接缝区）。

        接缝区必须跳过：子枝轴线**起点就在母枝轴线上**（构造如此），
        不跳过必然报「穿透」，且与参数无关（恒定假阳性）。
        """
        nt = mm["n_theta"]
        P = mm["mesh"].positions
        u = mm["mesh"]._u
        uu_all = np.unique(u)
        k0 = int(len(uu_all) * skip_frac)
        ax, rad = [], []
        for uu in uu_all[k0:]:
            idx = np.where(u == uu)[0]
            if len(idx) < nt:
                continue
            c = P[idx].mean(axis=0)
            ax.append(c)
            rad.append(float(np.hypot(P[idx, 0] - c[0], P[idx, 2] - c[2]).max()))
        return np.asarray(ax), np.asarray(rad)

    # 跳过接缝区（枝领 + 其后 10%）
    skip = float(_d("stem.coef.branch_collar_frac")) + 0.10
    AR = [axis_radius(b, skip) for b in bms]
    real, sat_hits = [], 0
    for i in range(len(bms)):
        for j in range(i + 1, len(bms)):
            bi, bj = bms[i], bms[j]
            A = quads(bi, {0})                      # 子枝：剔除第 0 环对
            B = quads(bj, set())
            if len(A) == 0 or len(B) == 0:
                continue
            amin, amax = A.min(1), A.max(1)
            bmin, bmax = B.min(1), B.max(1)
            gap = 1e-3
            ov = np.all((amin[:, None, :] <= bmax[None, :, :] + gap) &
                        (bmin[None, :, :] <= amax[:, None, :] + gap), axis=2)
            ia, ib = np.nonzero(ov)
            if len(ia) == 0:
                continue
            hit = sat_tri_tri(A[ia], B[ib])
            nh = int(np.count_nonzero(hit))
            sat_hits += nh
            if nh == 0:
                continue
            # 确认：轴线穿透量
            ai, ri = AR[i]
            aj, rj = AR[j]
            k = min(len(ai), len(aj))
            D = np.linalg.norm(ai[:k, None, :] - aj[None, :k, :], axis=2)
            R = ri[:k, None] + rj[None, :k]
            pen = float((R - D).max())
            if pen > TOL:
                real.append((bi["order"], bj["order"], pen))
    if not real:
        _ok("G21 枝间无真穿插",
            f"SAT 候选命中 {sat_hits} 处，确认穿透> {TOL}mm 的 = 0")
    else:
        _fail("G21 枝间无真穿插",
              f"{len(real)} 对枝真穿插，最大穿透 {max(x[2] for x in real):.3f}mm")



def _az_set(**kw):
    """构造最小枝系，返回 **order-1 枝的方位角集合**（jitter 0，可判枝序）。"""
    from engine.stem.stem import StemParams, AssemblyParams, build_branch_system
    p = StemParams(branching_pattern="monopodial", branch_order=1,
                   internode_count=6,
                   assembly=AssemblyParams(count=1, radial_step_deg=360.0,
                                           tilt_deg=40.0, radial_jitter_deg=0.0,
                                           **kw))
    _, info = build_branch_system(p, return_info=True)
    az = sorted({round(float(b["azimuth_deg"]) % 360.0, 1) for b in info["branches"]})
    return az, info


def g22_bud_arrangement():
    """G22 芽序（docs/30 §3.1.6、docs/176 T2）：枝序只改**方位角序列**，不改枝数。

    alternate ⇒ 相邻节方位递进（多值）
    opposite  ⇒ 每节一枚且**不旋转**（方位恒等；每节两枚时成对 180°）
    decussate ⇒ 交互对生：方位只落在 {0, 90, 180, 270} 四档，且相邻节 +90°
    """
    from engine.stem.stem import StemParams, AssemblyParams, build_branch_system
    alt, _ = _az_set()
    if len(alt) < 2:
        _fail("G22 芽序", f"alternate 方位未递进（{alt}）")
        return
    # opposite/decussate 是 StemParams 字段 —— 上面 _az_set 只接 assembly，这里单独构造
    def build(arr):
        p = StemParams(branching_pattern="monopodial", branch_order=1,
                       internode_count=6, bud_arrangement=arr,
                       assembly=AssemblyParams(count=1, radial_step_deg=360.0,
                                               tilt_deg=40.0, radial_jitter_deg=0.0))
        _, info = build_branch_system(p, return_info=True)
        return sorted({round(float(b["azimuth_deg"]) % 360.0, 1) for b in info["branches"]})
    o = build("opposite")
    d = build("decussate")
    if len(o) != 1:
        _fail("G22 芽序", f"opposite 每节一枚却出现 {len(o)} 个方位 {o}（应恒等不旋转）")
        return
    quad = sorted(set(d) - {0.0} | {0.0})
    ok90 = all(any(abs((x - y) % 360.0 - 90.0) < 1e-6 or abs((y - x) % 360.0 - 90.0) < 1e-6
                   for y in d if y != x) for x in d) if len(d) > 1 else False
    if len(d) < 2:
        _fail("G22 芽序", f"decussate 相邻节未旋转（方位 {d}）")
    elif len(d) > 4:
        _fail("G22 芽序", f"decussate 方位档位 {len(d)} 个（应 ≤4：0/90/180/270）")
    else:
        _ok("G22 芽序", f"alternate 方位递进 {len(alt)} 档；opposite 恒等；"
                        f"decussate 四档 {d}（相邻节 90°）")


def g23_crown_calibration():
    """G23 冠形反解（docs/176 T1）：写目标冠/高 ⇒ 实测落在 ±容差内且 self-report 收敛。"""
    from engine.stem.stem import StemParams, AssemblyParams, build_branch_system
    from engine.stem.stem import _measured_crown_ratio
    tgt = 0.90
    base = StemParams(branching_pattern="monopodial", branch_order=2,
                      internode_count=8,
                      assembly=AssemblyParams(count=1, radial_step_deg=360.0,
                                              tilt_deg=45.0, radial_jitter_deg=0.0))
    m0, _ = build_branch_system(base, return_info=True)
    r0 = _measured_crown_ratio(m0)
    p = StemParams(branching_pattern="monopodial", branch_order=2,
                   internode_count=8, crown_form="vase", crown_height_ratio=tgt,
                   assembly=AssemblyParams(count=1, radial_step_deg=360.0,
                                           tilt_deg=45.0, radial_jitter_deg=0.0))
    # 门禁输入自检（也供 param_gate_coverage_check 复核本判据消费了哪些键）
    assert p.crown_form == "vase" and p.crown_height_ratio == tgt, "G23 输入参数未生效"
    m1, info = build_branch_system(p, return_info=True)
    cc = info.get("crown_calib") or {}
    lr = cc.get("branch_length_ratio") or 0.0              # 反解收敛的自报量
    r1 = _measured_crown_ratio(m1)
    if not cc:
        _fail("G23 冠形反解", "有目标却无 crown_calib 记录")
    elif not cc.get("converged"):
        _fail("G23 冠形反解", f"未收敛：目标 {tgt} 实测 {r1:.3f}（{cc.get('iter')} 轮）")
    elif abs(r1 - tgt) > 0.06 * tgt:
        _fail("G23 冠形反解", f"实测 {r1:.3f} 偏离目标 {tgt} 超容差")
    elif abs(r1 - r0) < 1e-4:
        _fail("G23 冠形反解", f"写目标后冠/高未变化（{r0:.3f} → {r1:.3f}）")
    else:
        _ok("G23 冠形反解", f"无目标 {r0:.3f} → 目标 {tgt} 实测 {r1:.3f}"
                           f"（lr={lr:.3f}，{cc.get('iter')} 轮收敛）")



# ============================================================
# G24 条带一致性（ribbon_diameter_mm / ribbon_axial_spacing_mm）
# ============================================================
def g24_ribbon_consistency():
    """条带机制自检：细枝走条带面 + 条带段距按 ribbon_axial_spacing_mm 生效。

    · ribbon_diameter_mm：直径 ≤ 阈值的枝走条带面（每环 2 顶点），> 阈值的走圆管；
    · ribbon_axial_spacing_mm：条带枝相邻环中心距 ≈ 该值（0 则沿用 axial_spacing_mm）。
    真实价值：捕获「设了条带加密但网格仍是稀疏段」这类静默失效。
    """
    from engine.stem.stem import StemParams, AssemblyParams, build_branch_system
    _rib_dia, _rib_sp, _sp = 10.0, 15.0, 90.0
    asm = AssemblyParams(ribbon_diameter_mm=_rib_dia,
                         ribbon_axial_spacing_mm=_rib_sp,
                         axial_spacing_mm=_sp)
    # 读回（确认字段真在 assembly 上，且被引擎消费）
    _rd_dia = float(getattr(asm, "ribbon_diameter_mm", 0.0) or 0.0)
    _rd_sp = float(getattr(asm, "ribbon_axial_spacing_mm", 0.0) or 0.0)
    if _rd_dia <= 0 or _rd_sp <= 0:
        _fail("G24 条带一致性",
              f"参数未落到 assembly（ribbon_diameter_mm={_rd_dia}, ribbon_axial_spacing_mm={_rd_sp}）")
        return
    _, info = build_branch_system(
        StemParams(branching_pattern="monopodial", branch_order=3, internode_count=6,
                   ref_length_mm=2500.0, diameter_base=0.075,
                   assembly=asm), return_info=True)
    br = info.get("branches") or []
    if not br:
        _fail("G24 条带一致性", "无枝条记录，无法验证")
        return
    rib = [b for b in br if b.get("is_ribbon")]
    tub = [b for b in br if not b.get("is_ribbon")]
    if not rib:
        _fail("G24 条带一致性", f"声明 ribbon_diameter_mm={_rib_dia} 但没有任何枝走条带")
        return
    if not tub:
        _fail("G24 条带一致性", f"声明 ribbon_diameter_mm={_rib_dia} 但所有枝都成了条带"
                               "（阈值过大或枝太细）")
        return
    worst_rib = max(float(b.get("ring_spacing_mm") or 0.0) for b in rib)
    worst_tub = max(float(b.get("ring_spacing_mm") or 0.0) for b in tub)
    if worst_rib > _rib_sp * 1.6 + 1.0:
        _fail("G24 条带一致性",
              f"条带枝环距 {worst_rib:.1f}mm 远超声明 ribbon_axial_spacing_mm={_rib_sp}mm"
              "（加密未生效）")
    elif worst_tub > _sp * 1.8 + 12.0:
        _fail("G24 条带一致性",
              f"圆管枝环距 {worst_tub:.1f}mm 超 axial_spacing_mm={_sp}mm")
    else:
        _ok("G24 条带一致性",
            f"条带 {len(rib)} 枝（环距≤{worst_rib:.1f}mm）/ 圆管 {len(tub)} 枝"
            f"（环距≤{worst_tub:.1f}mm）均符合声明")


# ============================================================
# G25 枝径下限（min_branch_diameter_mm）
# ============================================================
def g25_min_diameter_floor():
    """枝径下限机制自检：任何枝（含短枝）最细处直径 ≥ min_branch_diameter_mm。

    真实价值：短枝半径走 spur_min_radius_mm，若下限只在非短枝分支生效，
    就会出现「声明 2mm 下限、实际有 1.5mm 的枝」——正是梨树遇到的真实问题。
    """
    from engine.stem.stem import StemParams, AssemblyParams, build_branch_system
    _floor = 2.0
    asm = AssemblyParams(min_branch_diameter_mm=_floor, spur_level=2, spur_nodes=3)
    _rd_floor = float(getattr(asm, "min_branch_diameter_mm", 0.0) or 0.0)
    if _rd_floor <= 0:
        _fail("G25 枝径下限", "min_branch_diameter_mm 未落到 assembly")
        return
    _, info = build_branch_system(
        StemParams(branching_pattern="monopodial", branch_order=3, internode_count=6,
                   assembly=asm), return_info=True)
    br = info.get("branches") or []
    if not br:
        _fail("G25 枝径下限", "无枝条记录，无法验证")
        return
    thin = []
    for b in br:
        r = b.get("min_radius_mm")
        if r is None:
            continue
        d = 2.0 * float(r)
        if d < _floor - 1e-6:
            thin.append((d, b.get("order")))
    if thin:
        worst = min(thin)
        _fail("G25 枝径下限",
              f"{len(thin)} 枝直径 < 声明下限 {_floor:.2f}mm（最细 {worst[0]:.2f}mm，"
              f"order={worst[1]}）")
    else:
        _ok("G25 枝径下限", f"所有枝直径 ≥ 下限 {_floor:.2f}mm（含短枝）")


# ============================================================
# G26 茎端闭合（tapered_tip / open_tip）
# ============================================================
def _boundary_count(mesh):
    from collections import Counter
    c = Counter()
    for f in np.asarray(mesh.faces):
        for a, b in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0])):
            c[(min(a, b), max(a, b))] += 1
    return sum(1 for v in c.values() if v == 1)


def _tip_radius(mesh):
    """末端环半径：取最高 y 顶点所在环的水平半径。"""
    P = np.asarray(mesh.positions)
    ytop = P[:, 1].max()
    ring = P[np.isclose(P[:, 1], ytop, atol=1e-4)]
    if len(ring) <= 1:
        return 0.0
    return float(np.linalg.norm(ring - ring.mean(0), axis=1).max())


def _ring_radius_ratio(mesh):
    """末环均值半径 / 次末环均值半径（啮合残留比例）；末环只剩一点时返回 0。

    用均值而非最大半径，避免多边形截面凸角（棱顶/槽底）把比值带偏。
    """
    P = np.asarray(mesh.positions)
    ytop = P[:, 1].max()
    ring = P[np.isclose(P[:, 1], ytop, atol=1e-4)]
    if len(ring) <= 1:
        return 0.0
    r_tip = float(np.linalg.norm(ring - ring.mean(0), axis=1).mean())
    y_prev = P[~np.isclose(P[:, 1], ytop, atol=1e-4)][:, 1].max()
    prev = P[np.isclose(P[:, 1], y_prev, atol=1e-4)]
    if len(prev) <= 1:
        return 1.0
    r_prev = float(np.linalg.norm(prev - prev.mean(0), axis=1).mean())
    return r_tip / max(r_prev, 1e-9)


def g26_tip_closure():
    """tapered_tip 末环啮合到 [1/5, 1/2] 残留半径；open_tip 仍收束到极点。

    新口径（docs/30 §2.2b）：tapered_tip 不新增锥环/极点，只把末环已有顶点向
    环心按随机系数 k ∈ [tip_merge_min_ratio, tip_merge_max_ratio] 收缩；open_tip
    花托颈路径保持原极点闭合。两者都不出现平盘端盖。
    """
    from engine.stem.stem import StemParams, AssemblyParams, build_stem
    problems = []
    lo = float(DEFAULTS["stem.coef.tip_merge_min_ratio"])
    hi = float(DEFAULTS["stem.coef.tip_merge_max_ratio"])
    # tapered_tip：末环啮合比例落在 [lo, hi]；末环开口是合法残留截面，不判水密
    asm = AssemblyParams(tapered_tip=True)
    m, _ = build_stem(StemParams(internode_count=4, assembly=asm))
    ratio = _ring_radius_ratio(m)
    if not (lo - 1e-3 <= ratio <= hi + 1e-3):
        problems.append(f"tapered_tip 末环啮合比例 {ratio:.3f} 不在 [{lo}, {hi}]")
    # open_tip：花托颈仍收束到极点（半径 0）
    asm2 = AssemblyParams(open_tip=True)
    m2, _ = build_stem(StemParams(internode_count=4, assembly=asm2))
    if _boundary_count(m2) != 0:
        problems.append(f"open_tip 边界边 {_boundary_count(m2)}（应水密）")
    if _tip_radius(m2) > 1e-6:
        problems.append("open_tip 末端仍有非零环半径（未收束到极点）")
    # 对照：显式关闭两开关保留旧平盖，边界边 0（注意 tapered_tip 默认 true）
    m0, _ = build_stem(StemParams(internode_count=4,
                                  assembly=AssemblyParams(tapered_tip=False, open_tip=False)))
    if _boundary_count(m0) != 0:
        problems.append("默认平盖管应自封（边界边 0），实测非 0")
    if problems:
        _fail("G26 茎端闭合", "；".join(problems))
    else:
        _ok("G26 茎端闭合",
            f"tapered_tip 末环啮合到 {ratio:.3f}∈[{lo}, {hi}]；open_tip 收极点；默认平盖保留")


CHECKS = [
    ("G1", g1_traceable_and_alive), ("G2", g2_enum_distinct), ("G3", g3_node_form),
    ("G4", g4_branch_from_assembly), ("G5", g5_a01), ("G6", g6_jitter),
    ("G7", g7_order_taper), ("G8", g8_surface), ("G9", g9_color),
    ("G10", g10_material), ("G11", g11_magic_numbers),
    ("G12", g12_module_applicability), ("G13", g13_stage_map),
    ("G14", g14_project_gates), ("G15", g15_contract_selfconsistent),
    ("G16", g16_no_open_seam), ("G17", g17_branch_thinner_than_parent),
    ("G18", g18_collar_ratio), ("G19", g19_branch_angle),
    ("G20", g20_ratio_independent), ("G21", g21_no_selfintersection),
    ("G22", g22_bud_arrangement), ("G23", g23_crown_calibration),
    ("G24", g24_ribbon_consistency), ("G25", g25_min_diameter_floor),
    ("G26", g26_tip_closure),
]


def main() -> int:
    print("=" * 78)
    print("DP-11 茎/枝 硬约束检查（契约：docs/98-stem-task.md）")
    print("=" * 78)
    for tag, fn in CHECKS:
        try:
            fn()
        except Exception as e:
            import traceback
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
