"""档案 → morph 内核 的参数有效性门禁（2026-11-04 新增）。

**要验的那条链**：`docs/10` §3.1 声明落 3D 的字段 ⇒ `engine/morph/sources.py::from_archive`
⇒ `engine/morph/build.py::build_petal_mesh` ⇒ **3D 顶点**。
先前这段是断的：档案里的 `cup_shape` / `cup_depth` / `transverse_curl` /
`margin_curl_angle_deg` **在 3D 主入口 grep 为 0** ⇒ 档案填了没用 ✓。

**判据**：扰动该字段 ⇒ 3D 顶点**必须变** ⇒ 不变即 FAIL ✓。

退出码：0 全部有影响；1 有字段对 3D 无影响（= 死参数）。
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np

# ── docs/10 §3.1 声明落 3D 的字段：模块 / 字段 / 扰动值 ──
# （只列**几何类**；贴图/材质类参数本就不该改网格，由 param3d_check 归类 ✓）
# 已登记缺口（docs/171 口径：可见但不判失败，附 GAP 编号）
KNOWN_UNWIRED = {}   # 2026-11-09：GAP-GEO-EDGEWEIGHT-001 已解决

GEOM_3D_FIELDS = [
    # ⚠ cup_shape 与 cup_depth **配套**（docs/10：cup_shape=flat 时 cup_depth
    #   无意义）⇒ 探针要么成对扰动，要么给该用例配一个 base 覆盖 ✓
    ("deformation", "cup_shape", {"cup_shape": "revolute", "cup_depth": 0.85},
     {"cup_shape": "flat", "cup_depth": 0.0}),
    ("deformation", "cup_depth", {"cup_depth": 0.85},
     {"cup_shape": "cup", "cup_depth": 0.0}),
    ("deformation", "transverse_curl", {"transverse_curl": 0.8}, {}),  # 横向卷曲
    ("geometry", "length_width_ratio", {"length_width_ratio": 2.6}, {}),
    ("geometry", "widest_point", {"widest_point": 0.62}, {}),
    ("geometry", "apex", {"apex": "acuminate"}, {}),
    ("geometry", "base", {"base": "cuneate"}, {}),
    ("margin", "margin_curl_angle_deg", {"margin_curl_angle_deg": -120.0}, {}),
    # 2026-11-09 新接线（原为「有落点但不生效」）
    # thickness 只改 thickness 属性/法线，不改中面顶点 ⇒ 本探针（只比 positions）不适用，
    #   由 param3d_check 的 thickness 通道验证
    # 边缘弧长加权（2026-11-09 接线）：需 margin 活性 >0 才进入几何 ⇒ 成对探针
    ("deformation", "growth_edge_weight_exponent", {"growth_edge_weight_exponent": 4.0},
     {"margin.margin_curl_angle_deg": -120.0}),
]


def _base_archive() -> dict:
    return {
        "species": {"organ_code": "petal"},
        "geometry": {"length_width_ratio": 1.5, "widest_point": 0.42,
                     "apex": "rounded", "base": "rounded"},
        "deformation": {"cup_shape": "flat", "cup_depth": 0.0,
                        "transverse_curl": 0.0, "thickness_center_mm": 0.25},
        "margin": {"margin_curl_angle_deg": 0.0},
        "venation": {"vein_count_multiplier": 1.0, "reticulation_density": 0.5},
        "color": {"pigment_class": "anthocyanin",
                  "gradient_stops": [{"h": 345.0, "s": 0.62, "l": 0.52}]},
    }


def _mesh(archive: dict) -> np.ndarray:
    from engine.morph.sources import from_archive
    from engine.morph.build import build_petal_mesh
    s = from_archive(archive)
    m = build_petal_mesh(s)
    return np.asarray(getattr(m, "positions", None) if not isinstance(m, dict)
                      else m["positions"], np.float64)


def main() -> int:
    print("=" * 80)
    print("档案 → morph 内核 参数有效性（docs/10 §3.1 声明落 3D 的字段）")
    print("=" * 80)
    base = _base_archive()
    v0 = _mesh(base)
    ok_n = 0
    fails = []
    for case in GEOM_3D_FIELDS:
        module, field, override = case[0], case[1], case[2]
        base_ov = case[3] if len(case) > 3 else {}
        arch = json.loads(json.dumps(base))
        # base_ov 支持点分写法（跨分区，如 margin.margin_curl_angle_deg）
        for _k, _v in (base_ov or {}).items():
            if "." in _k:
                _sec, _key = _k.split(".", 1)
                arch.setdefault(_sec, {})[_key] = _v
            else:
                arch.setdefault(module, {})[_k] = _v
        ref = _mesh(arch)
        arch.setdefault(module, {}).update(override)
        try:
            v1 = _mesh(arch)
        except Exception as e:
            fails.append((f"{module}.{field}", f"渲染异常 {type(e).__name__}: {e}"))
            print(f"  [✗] {module}.{field:26s} 渲染异常 {e}")
            continue
        d = (float(np.abs(v1 - ref).max()) if v1.shape == ref.shape else float("inf"))
        if d > 1e-9:
            ok_n += 1
            print(f"  [✓] {module}.{field:26s} 顶点最大位移 {d:.4f} mm")
        else:
            fails.append((f"{module}.{field}", "扰动后 3D 顶点**未变** ⇒ 死参数"))
            print(f"  [✗] {module}.{field:26s} 顶点未变 ⇒ 死参数")
    print("-" * 80)
    print(f"  有影响 {ok_n} / 无影响 {len(fails)}")
    out = Path(__file__).with_name("morph_param_result.json")
    out.write_text(json.dumps(
        {"alive": ok_n, "dead": [f[0] for f in fails],
         "detail": [{"field": a, "why": b} for a, b in fails]},
        ensure_ascii=False, indent=2), encoding="utf-8")
    if fails:
        print("\n结果: 失败 ❌ 有字段对 3D 无影响")
        return 1
    print("\n结果: 通过 ✅ 档案声明落 3D 的几何字段全部真实驱动 3D 顶点")
    return 0


if __name__ == "__main__":
    sys.exit(main())
