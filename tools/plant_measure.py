#!/usr/bin/env python3
"""plant_measure · 导出前规模闸（纯闭式估算，零几何、不落盘）

⚠⚠ 硬禁令（AGENTS.md §12「先闭式，后单发」）：
  本工具**禁止**装配 / 构建 / 实例化 / 导出任何网格模型。
    · 不调用 generate_plant / build_branch_system / 任何 mesh 构建；
    · 不写 PLY / OBJ / MTL / 贴图；
    · 规模数字全部由 preset 参数 + 基线常量做**闭式算术**得到。
  单发几何复核（数真实顶点/面）只能走专门的导出/验收工具
  （plant_export_quad.py / engine/qa/mesh_budget_check.py），不在本工具内。

为什么闭式而非真生成：
  预算闸要在出资产前秒级跑完。真重建整株（数万叶 + 上千花 + 枝系统）是
  分钟级成本，而本闸只需要判断「会不会爆预算」。实例数走闭式公式，单件
  成本取一次实测基线常量长期复用（docs/165 §1）。

闭式口径与近似边界（估算 ≠ 实测，不要把数字当真实网格统计）：
  · 花簇 / 花 / 花柄 / 花簇短枝：闭式可靠 —— 簇数 ≈ 花序密度 × 株高(m)。
  · 叶数：基线叶密度 × 株高（近似）。枝系统的密集多级分枝无法从 preset 少数
    枝参数闭式复原，叶数为量级估算，受枝长 / 避让影响会偏。
  · 茎骨架（welded）三角：闭式不可逐枝推算，取基线实测上界常量。
  · 花朵工作流只有 quad / lowpoly；旧 mesh 与缺省在整株一律按 lowpoly 估算。

判据：
  J1  quad 线上叶方片单件必须 2 三角（quad_planes=1）。
  J2  quad 线且该种有花时，花朵必须显式选择 quad 或 lowpoly，禁止高模实体花。
  J3  总体量超预算（默认 25 万三角 / 30 MB）⇒ 拒绝落盘。

用法：
    python3 tools/plant_measure.py <preset> [--leaf-lod 12]
                                   [--budget-tris 250000] [--budget-mb 30] [--json /tmp/m.json]

退出码：0 通过 / 2 判据不过 / 1 用法错
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

BUDGET_TRIS = 250000      # 低模整株三角预算（可 --budget-tris 覆盖）
BUDGET_MB = 30.0          # OBJ 体积预算（可 --budget-mb 覆盖）
QUAD_FACES = 2            # 一个方片 = 2 三角
_MM_PER_M = 1000.0

# ── 基线常量单一事实源：schemas/_scale_baselines.json（T-02）──────────────────
# 表缺失/键缺省时回退到下列内置兜底值，数值与 docs/165 §8.2 一致。
_FALLBACK_COST = {
    "leaf_quad": (4, 2), "flower_quad": (4, 2),
    "flower_lowpoly": (1630, 2480), "spur": (40, 64),
    "pedicel": (20, 18), "petiole": (6, 4),
    "skeleton": (10000, 20000),
}
_FALLBACK_DENSITY = 5200.0


def _load_baseline():
    """读 _scale_baselines.json；失败返回空表，走内置兜底。"""
    bp = os.path.join(ROOT, "schemas", "_scale_baselines.json")
    try:
        return json.load(io.open(bp, encoding="utf-8"))
    except Exception:
        return {}


_BASE = _load_baseline()
_COST_RAW = _BASE.get("instance_cost") or {}


def _cost(kind):
    c = _COST_RAW.get(kind)
    if isinstance(c, dict) and "verts" in c and "tris" in c:
        return (int(c["verts"]), int(c["tris"]))
    return _FALLBACK_COST[kind]


COST_LEAF_QUAD = _cost("leaf_quad")
COST_FLOWER_QUAD = _cost("flower_quad")
COST_FLOWER_LOWPOLY = _cost("flower_lowpoly")
COST_SPUR = _cost("spur")
COST_PEDICEL = _cost("pedicel")
COST_SKELETON = _cost("skeleton")

# 叶密度基线（片 / 米株高）：docs/165 银杏 ≈5000，梅实测 4664–5600；取保守上界
LEAF_DENSITY_PER_M = float(
    (_BASE.get("leaf_density_per_m") or {}).get("value", _FALLBACK_DENSITY))


def _preset_path(name):
    p = os.path.join(ROOT, "presets", name + ".json")
    return p if os.path.exists(p) else None


def _closed_estimate(raw):
    """纯闭式规模估算。

    只读 preset 数值做算术；**不 import 引擎装配、不构建任何网格**。
    返回 groups（按器官聚合实例数 / 顶点 / 三角）与总量。
    """
    st = raw.get("stem") or {}
    lf = raw.get("leaf") or {}
    inf = raw.get("inflorescence") or {}

    H_mm = float(st.get("ref_length_mm") or 0.0)
    H_m = H_mm / _MM_PER_M

    leaf_mode = str(lf.get("leaf_mode") or "mesh").lower()
    is_quad = leaf_mode == "quad"
    flower_wf = str(raw.get("flower_workflow")
                    or (raw.get("flower") or {}).get("workflow")
                    or "lowpoly").lower()
    if flower_wf == "mesh":
        flower_wf = "lowpoly"
    if raw.get("flower_lowpoly") is True:
        flower_wf = "lowpoly"
    flower_mode = str(raw.get("flower_mode") or "both").lower()
    density = float(raw.get("flower_density") or 0.0)
    fc = int(inf.get("flower_count") or 1)
    leaf_count = int(lf.get("count") or 1)

    # 花簇：顶生 1 簇 + 腋生（花序密度 个/米 × 株高 m）
    n_terminal = 1 if flower_mode in ("terminal", "both") else 0
    n_axillary = 0
    if flower_mode in ("axillary", "both") and density > 0:
        n_axillary = max(1 if flower_mode == "axillary" else 0,
                         round(density * H_m))
    n_cluster = n_terminal + n_axillary
    n_flower = n_cluster * max(fc, 1)
    n_pedicel = n_flower          # 花柄数 == 花数（契约 A-09）
    n_spur = n_axillary           # 腋生簇各长一短枝；顶生无短枝
    n_leaf = round(LEAF_DENSITY_PER_M * H_m * leaf_count)

    groups = {}

    def _add(kind, n, v1, f1):
        if n <= 0:
            return
        g = groups.setdefault(kind, {"n": 0, "v": 0, "f": 0, "v1": v1, "f1": f1})
        g["n"] += n
        g["v"] += v1 * n
        g["f"] += f1 * n

    if is_quad:
        _add("leaf_quad", n_leaf, *COST_LEAF_QUAD)
    if n_flower > 0 and flower_wf == "quad":
        _add("flower_quad", n_flower, *COST_FLOWER_QUAD)
    if n_flower > 0 and flower_wf == "lowpoly":
        _add("flower_lowpoly", n_flower, *COST_FLOWER_LOWPOLY)
    _add("spur", n_spur, *COST_SPUR)
    _add("pedicel", n_pedicel, *COST_PEDICEL)
    _add("skeleton", 1, *COST_SKELETON)

    tot_v = sum(g["v"] for g in groups.values())
    tot_f = sum(g["f"] for g in groups.values())
    # OBJ 体积粗估：每顶点 "v x.xxxxxx y z" ≈ 26B；每面 "f a/a/a …" ≈ 26B
    est_mb = (tot_v * 26 + tot_f * 26) / 1024.0 / 1024.0

    return {
        "leaf_mode": lf.get("leaf_mode"), "flower_workflow": flower_wf,
        "flower_mode": flower_mode, "has_flower": n_flower > 0,
        "groups": groups,
        "total_verts": tot_v, "total_tris": tot_f,
        "est_obj_mb": round(est_mb, 1),
        "_counts": {"leaf": n_leaf, "flower": n_flower, "pedicel": n_pedicel,
                    "spur": n_spur, "cluster": n_cluster},
    }


def measure(name, leaf_lod, decimate):
    raw = json.load(io.open(_preset_path(name), encoding="utf-8"))
    r = _closed_estimate(raw)

    is_quad = str(r["leaf_mode"] or "").lower() == "quad"
    flower_wf = r["flower_workflow"]
    has_flower = r["has_flower"]

    fails, warns = [], []

    # J1：quad 线叶方片单件应为 2 三角（闭式单件常量已固定，这里只查配置矛盾）
    if is_quad and "leaf_quad" not in r["groups"]:
        warns.append("J1 quad 线但没有计入 leaf_quad —— 叶可能被 leaves_mode=off 关掉")

    # J2：quad 线 + 有花 ⇒ 必须显式选择 quad 或 lowpoly；旧 mesh 已在上方归一为 lowpoly。
    if is_quad and has_flower and flower_wf not in ("quad", "lowpoly"):
        fails.append(
            "J2 花朵工作流非法：flower_workflow=%r（应为 \"quad\" 或 \"lowpoly\"）" % flower_wf)

    # mesh 线提示：单件成本未闭式，不参与精确面数判定
    if not is_quad:
        warns.append("mesh 线：叶单件成本未闭式，真实面数以单发 mesh_budget_check 为准")

    # J3：总量预算
    if r["total_tris"] > BUDGET_TRIS:
        fails.append("J3 闭式估算 %.0f 三角 > 预算 %d" % (r["total_tris"], BUDGET_TRIS))
    if r["est_obj_mb"] > BUDGET_MB:
        fails.append("J3 OBJ 预估 %.1f MB > 预算 %.0f MB" % (r["est_obj_mb"], BUDGET_MB))

    r.update({
        "preset": name, "line": "quad" if is_quad else "mesh",
        "parts": sum(g["n"] for g in r["groups"].values()),
        "fails": fails, "warns": warns, "ok": not fails,
        # T-21 口径标签：闭式估算入口，数字不跨入口混比
        "provenance": {"entry": "measure", "leaf_lod": leaf_lod,
                       "seed": raw.get("seed")},
    })
    return r


def render(r):
    out = []
    out.append("plant_measure · %s（线路 %s · 闭式估算，未生成模型）" % (r["preset"], r["line"]))
    out.append("  leaf_mode=%r  flower_workflow=%r  部件 %d 个"
               % (r["leaf_mode"], r["flower_workflow"], r["parts"]))
    out.append("")
    out.append("  器官            实例数     单件顶点   单件三角   装配三角")
    out.append("  " + "-" * 56)
    for k, g in sorted(r["groups"].items(), key=lambda kv: -kv[1]["f"]):
        out.append("  %-14s %7d %10d %10d %10d"
                   % (k, g["n"], g["v1"], g["f1"], g["f"]))
    out.append("  " + "-" * 56)
    out.append("  %-14s %7s %10s %10s %10d"
               % ("合计", "", "", "", r["total_tris"]))
    out.append("")
    out.append("  顶点 %d · 三角 %d · OBJ 预估 %.1f MB"
               % (r["total_verts"], r["total_tris"], r["est_obj_mb"]))
    for w in r["warns"]:
        out.append("  ! " + w)
    for f in r["fails"]:
        out.append("  ✗ " + f)
    out.append("")
    out.append("  结果: %s" % ("通过 ✅" if r["ok"] else "不通过 ✗（不要导出）"))
    return "\n".join(out)


def main(argv=None):
    global BUDGET_TRIS, BUDGET_MB
    ap = argparse.ArgumentParser()
    ap.add_argument("preset")
    ap.add_argument("--leaf-lod", type=int, default=12)
    ap.add_argument("--decimate", default=None)
    ap.add_argument("--budget-tris", type=int, default=BUDGET_TRIS)
    ap.add_argument("--budget-mb", type=float, default=BUDGET_MB)
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)

    BUDGET_TRIS = a.budget_tris
    BUDGET_MB = a.budget_mb

    if _preset_path(a.preset) is None:
        print("✗ 读不到 preset：presets/%s.json" % a.preset)
        return 1
    r = measure(a.preset, a.leaf_lod, a.decimate)
    if a.json:
        json.dump(r, open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(render(r))
    return 0 if r["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
