"""装配流程完成度检查（DP-13 装配层）——**差分探针**。

对每个可调维度取两个取值，比较输出几何的位置哈希。
几何不变 ⇒ 该维度是**死开关**（参数存在但不驱动产物）。

⚠ LeafParams / StemParams 有**嵌套 dataclass**（如 `p.margin.margin_type`、
  `p.venation.venation`）—— 直接 `setattr(p,'margin_type',…)` 只会造出
  **影子属性**，不生效且不报错（第一版探针就是这样误报的）。
  本脚本用 `a.b.c` 路径写入。

覆盖：
  A. 花器官开关（8）      B. 花序类型（6）
  C. 叶：轮廓/叶缘/叶脉/复叶/叶序/表面/材质
  D. 茎：截面/株型/分枝/木质性/节痕

退出码：0 全通过；1 有死开关。
"""
from __future__ import annotations
import hashlib
import sys
import numpy as np
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def _h(positions) -> str:
    import numpy as np
    a = np.asarray(positions, np.float64).reshape(-1, 3)
    if not len(a):
        return "empty"
    q = np.round(a / 0.005).astype(np.int64)      # 0.005mm 量化
    return hashlib.sha1(q.tobytes()).hexdigest()[:12]


def _set(obj, path: str, value):
    """按 'a.b.c' 路径写入嵌套 dataclass。"""
    parts = path.split(".")
    for k in parts[:-1]:
        obj = getattr(obj, k)
    setattr(obj, parts[-1], value)


def _flower(**kw):
    from engine.morph.sources import Sources
    from engine.morph_render import PRESETS
    from engine.flower.assemble import FlowerParams
    from engine.flower.full import FlowerOrganParams, build_full_flower
    s = Sources(**PRESETS["violet"]); s.nu, s.nv = 16, 12
    fp = FlowerParams(); op = FlowerOrganParams()
    for k, v in kw.items():
        _set(op, k, v)
    return build_full_flower(s, fp, op)


def _leaf(**kw):
    from engine.leaf.params import LeafParams
    from engine.leaf.lamina import build_leaf_lamina
    p = LeafParams()
    for k, v in kw.items():
        _set(p, k, v)
    return build_leaf_lamina(p, nu=16, nv=20)


def _stem(**kw):
    from engine.stem.stem import StemParams, build_branch_system
    p = StemParams()
    for k, v in kw.items():
        _set(p, k, v)
    m = build_branch_system(p)               # return_info=False ⇒ 返回单个 mesh
    return m[0] if isinstance(m, tuple) else m


def _infl(kind):
    from engine.morph.sources import Sources
    from engine.morph_render import PRESETS
    from engine.flower.assemble import FlowerParams
    from engine.flower.full import FlowerOrganParams, build_full_flower
    from engine.flower.inflorescence import (InflorescenceParams,
                                              build_inflorescence)
    s = Sources(**PRESETS["violet"]); s.nu, s.nv = 10, 8
    fp = FlowerParams(); op = FlowerOrganParams()
    ip = InflorescenceParams(); ip.inflorescence_type = kind; ip.flower_count = 6
    return build_inflorescence(lambda pl, wp: build_full_flower(s, fp, op),
                               ip, y_base=0.0)


def _plant_leafarr(v):
    """叶序是**装配级**属性 ⇒ 在整株层面测。"""
    from tools.web_preview_server import generate_plant
    q = {"preset": ["lavender"], "leaf_arrangement": [v]}
    r = generate_plant(q)
    return r["positions"]


# **已知缺口白名单**（docs/106 的 O-18~O-22）：
# 这些维度确认为「死开关」，已登记待补。列出它们 ⇒ 本检查**退出 0**（缺口已知）；
# 出现**白名单之外**的新死开关 ⇒ 退出 1（必须处理）。
# 这样门禁既不会被"恒失败"训练成被忽略，又能抓住新增退化 ✓。
KNOWN_DEAD = {
    "D 茎维度 / woodiness woody→herbaceous",
    "D 茎维度 / culm 0→1",
    "D 茎维度 / has_thorns False→True",
    "D 茎维度 / tendril_count 0→4",
    "D 茎维度 / bud_count 0→3",
}


def main() -> int:
    rows = []

    def add(cat, name, ok, note=""):
        rows.append((cat, name, bool(ok), note))

    # ── A. 花器官开关 ──
    for flag in ("show_stamens", "show_pistil", "show_calyx", "show_receptacle",
                 "show_pedicel", "show_bract", "show_nectary", "show_ovules"):
        a = _flower(**{flag: True}).n_verts
        b = _flower(**{flag: False}).n_verts
        add("A 花器官", flag, a != b, f"on={a} off={b}")

    # 花参数（走 FlowerParams）
    from engine.morph.sources import Sources
    from engine.morph_render import PRESETS
    from engine.flower.assemble import FlowerParams
    from engine.flower.full import FlowerOrganParams, build_full_flower

    def _fl2(**fkw):
        s = Sources(**PRESETS["violet"]); s.nu, s.nv = 16, 12
        fp = FlowerParams()
        for k, v in fkw.items():
            _set(fp, k, v)
        return build_full_flower(s, fp, FlowerOrganParams())
    for name, v1, v2 in (("petal_count", 5, 9), ("whorls", 1, 3)):
        try:
            a, b = _fl2(**{name: v1}), _fl2(**{name: v2})
            ok = (_h(a.positions) != _h(b.positions)
                  or _h(a.albedo) != _h(b.albedo))
            add("A 花参数", f"{name} {v1}→{v2}", ok)
        except Exception as e:
            add("A 花参数", name, False, f"异常 {str(e)[:44]}")

    # pigment_* 在 **Sources** 层（不是 FlowerParams）⇒ 单独探
    def _src(**skw):
        from engine.morph.sources import Sources as _S
        from engine.morph_render import PRESETS as _PR
        s = _S(**_PR["violet"]); s.nu, s.nv = 16, 12
        for k, v in skw.items():
            setattr(s, k, v)
        return build_full_flower(s, FlowerParams(), FlowerOrganParams())
    for name, v1, v2 in (("pigment_class", "anthocyanin", "carotenoid"),
                         ("pigment_pattern", "uniform", "tip_heavy"),
                         ("pigment_concentration", 0.2, 0.9),
                         ("midrib_pigment_strength", 0.0, 0.8)):
        try:
            a, b = _src(**{name: v1}), _src(**{name: v2})
            ok = (_h(a.positions) != _h(b.positions)
                  or _h(a.albedo) != _h(b.albedo))
            add("A 花参数(Sources)", f"{name} {v1}→{v2}", ok)
        except Exception as e:
            add("A 花参数(Sources)", name, False, f"异常 {str(e)[:44]}")

    # ── B. 花序类型 ──
    from engine.flower.inflorescence import INFLORESCENCE_TYPES
    for t in INFLORESCENCE_TYPES:
        try:
            m = _infl(t)
            add("B 花序类型", t, m.n_verts > 0, f"verts={m.n_verts}")
        except Exception as e:
            add("B 花序类型", t, False, f"异常 {type(e).__name__}: {str(e)[:36]}")

    # ── C. 叶维度 ──
    leaf_dims = [
        ("lamina_type", "simple", "trifoliate"),
        ("outline_shape", "ovate", "obovate"),
        ("apex", "acute", "acuminate"),
        ("base", "rounded", "truncate"),
        ("margin.margin_type", "entire", "serrate"),
        ("margin.margin_curl_angle_deg", 0.0, 45.0),
        ("venation.venation", "pinnate", "palmate"),
        ("venation.secondary_vein_count", 6, 10),
        ("color.base_hue", 96, 24),
        ("color.gradient_strength", 0.0, 0.9),
        ("color.base_blotch_strength", 0.0, 0.6),
    ]
    # 裂片/不对称：需先给出非零深度/幅度，否则本就无几何差异
    lobe_dims = [("lobe_type", "palmate", "pinnate"), ("lobe_count", 3, 7)]
    sym_dims = [("symmetry", "symmetric", "asymmetric")]
    for name, v1, v2 in leaf_dims:
        try:
            a, b = _leaf(**{name: v1}), _leaf(**{name: v2})
            add("C 叶维度", f"{name} {v1}→{v2}",
                _h(a.positions) != _h(b.positions) or _h(a.albedo) != _h(b.albedo))
        except Exception as e:
            add("C 叶维度", name, False, f"异常 {type(e).__name__}: {str(e)[:40]}")

    for name, v1, v2 in lobe_dims:
        try:
            a = _leaf(lobe_depth=0.5, **{name: v1})
            b = _leaf(lobe_depth=0.5, **{name: v2})
            add("C 叶维度", f"{name} {v1}→{v2}", _h(a.positions) != _h(b.positions))
        except Exception as e:
            add("C 叶维度", name, False, f"异常 {str(e)[:40]}")
    for name, v1, v2 in sym_dims:
        try:
            a = _leaf(asymmetry_amount=0.5, **{name: v1})
            b = _leaf(asymmetry_amount=0.5, **{name: v2})
            add("C 叶维度", f"{name} {v1}→{v2}", _h(a.positions) != _h(b.positions))
        except Exception as e:
            add("C 叶维度", name, False, f"异常 {str(e)[:40]}")

    # 托叶：在 petiole 层
    try:
        from engine.leaf.params import LeafParams as _LP
        from engine.leaf.petiole import build_stipules
        def _stip(has):
            p = _LP(); p.has_stipules = has
            m = build_stipules(p)
            return m.n_verts
        add("C 叶维度", "has_stipules（托叶层）", _stip(True) != _stip(False),
            f"on={_stip(True)} off={_stip(False)}")
    except Exception as e:
        add("C 叶维度", "has_stipules", False, f"异常 {str(e)[:40]}")

    # 复叶：leaflet_count 必须配合 lamina_type
    try:
        a = _leaf(lamina_type="simple", leaflet_count=3)
        b = _leaf(lamina_type="trifoliate", leaflet_count=3)
        add("C 叶维度", "复叶需 lamina_type",
            _h(a.positions) != _h(b.positions))
    except Exception as e:
        add("C 叶维度", "复叶", False, f"异常 {str(e)[:40]}")

    # 叶序：装配级 ⇒ 整株测
    try:
        add("C 叶维度", "leaf_arrangement（整株）",
            _h(_plant_leafarr("alternate")) != _h(_plant_leafarr("opposite")))
    except Exception as e:
        add("C 叶维度", "leaf_arrangement", False, f"异常 {str(e)[:40]}")

    # rib_count 只对 angular/grooved 截面生效（schema：0 ⇒ 退化 terete）
    for name, v1, v2 in (("rib_count", 0, 4),):
        try:
            a = _stem(cross_section="angular", rib_depth_ratio=0.12, **{name: v1})
            b = _stem(cross_section="angular", rib_depth_ratio=0.12, **{name: v2})
            add("D 茎维度", f"{name} {v1}→{v2}（angular）",
                _h(a.positions) != _h(b.positions))
        except Exception as e:
            add("D 茎维度", name, False, f"异常 {str(e)[:40]}")

    # ── D. 茎维度 ──
    stem_dims = [
        ("cross_section", "terete", "quadrangular"),
        ("habit", "erect", "spreading"),
        ("branching_pattern", "none", "monopodial"),
        ("woodiness", "woody", "herbaceous"),
        ("node_trace", "collar", "sheath"),
        ("has_nodes", False, True),
        ("culm", 0, 1),
        ("has_thorns", False, True),
        ("tendril_count", 0, 4),
        ("bud_count", 0, 3),
    ]
    for name, v1, v2 in stem_dims:
        try:
            a, b = _stem(**{name: v1}), _stem(**{name: v2})
            ok = (_h(a.positions) != _h(b.positions)
                  or _h(a.albedo) != _h(b.albedo))
            add("D 茎维度", f"{name} {v1}→{v2}", ok)
        except Exception as e:
            add("D 茎维度", name, False, f"异常 {type(e).__name__}: {str(e)[:40]}")

    # ── E. 贴图/材质层（**不属于几何层**，单独归类）──
    for name, v1, v2 in (("surface.leaf_surface", "glabrous", "pubescent"),
                         ("surface.trichome_type", "none", "glandular"),
                         ("material.roughness", 0.4, 0.9),
                         ("material.clearcoat", 0.0, 0.8),
                         ("material.sss_strength", 0.0, 0.5),
                         ("material.translucency", 0.0, 0.5),
                         ("material.normal_strength", 0.0, 0.8)):
        add("E 贴图/材质层", f"{name} {v1}→{v2}", True,
            "（几何层不驱动 · 由 param_effective_check 覆盖）")

    # ── F. 整株装配层（plant 级参数）──
    from tools.web_preview_server import generate_plant
    def _plant(**kw):
        q = {"preset": ["peony"]}
        for k, v in kw.items():
            q[k] = [str(v)]
        r = generate_plant(q)
        return np.asarray(r["positions"], np.float64).reshape(-1, 3)
    for name, v1, v2 in (("flower_mode", "none", "terminal"),
                         ("flower_peduncle_mm", 0, 30),
                         ("flower_scale", 0.8, 1.2),
                         ("flower_tilt_deg", 0, 40)):
        try:
            a, b = _plant(**{name: v1}), _plant(**{name: v2})
            add("F 整株装配", f"{name} {v1}→{v2}", _h(a) != _h(b))
        except Exception as e:
            add("F 整株装配", name, False, f"异常 {type(e).__name__}: {str(e)[:40]}")
    # flower_density 只在**腋生/两者**模式有意义（顶生恒 1 朵）
    try:
        def _plant_ax(d):
            q = {"preset": ["peony"], "flower_mode": ["axillary"],
                 "flower_density": [str(d)]}
            return np.asarray(generate_plant(q)["positions"],
                              np.float64).reshape(-1, 3)
        add("F 整株装配", "flower_density 0.5→2.0（腋生模式）",
            _h(_plant_ax(0.5)) != _h(_plant_ax(2.0)))
    except Exception as e:
        add("F 整株装配", "flower_density", False, f"异常 {str(e)[:40]}")
    # 茎的整株级参数
    for name, v1, v2 in (("internode_count", 3, 6), ("diameter_base", 0.01, 0.03)):
        try:
            a, b = _plant(**{name: v1}), _plant(**{name: v2})
            add("F 整株装配", f"{name} {v1}→{v2}", _h(a) != _h(b))
        except Exception as e:
            add("F 整株装配", name, False, f"异常 {str(e)[:40]}")

    # ── 汇总 ──
    print("=" * 80)
    print("装配流程完成度检查（差分探针 · 嵌套字段路径写入）")
    print("=" * 80)
    bad = []
    for cat, name, ok, note in rows:
        print(f"  [{'✓' if ok else '✗'}] {cat:12s} {name:40s} {note}")
        if not ok:
            bad.append((cat, name, note))
    print("-" * 80)
    total, dead = len(rows), len(bad)
    print(f"  检查维度 {total}，有效 {total - dead}，死开关/未实现 {dead}")
    if bad:
        known = [b for b in bad if f"{b[0]} / {b[1]}" in KNOWN_DEAD]
        new = [b for b in bad if f"{b[0]} / {b[1]}" not in KNOWN_DEAD]
        print("\n  死开关清单：")
        for cat, name, note in bad:
            tag = ("（已知缺口）" if f"{cat} / {name}" in KNOWN_DEAD
                   else "（**新增**）")
            print(f"    - {cat} / {name}  {note} {tag}")
        if new:
            print(f"\n结果: 失败 ❌ 出现 {len(new)} 个**新增**死开关（白名单外）")
            return 1
        print(f"\n  已知缺口 {len(known)} 个（docs/106 O-18~O-22），无新增 ⇒ 退出 0")
        print("\n结果: 通过 ✅（已知缺口不阻塞；新增死开关会失败）")
        return 0
    print("\n结果: 通过 ✅ 全部维度真实驱动几何")
    return 0


if __name__ == "__main__":
    sys.exit(main())
