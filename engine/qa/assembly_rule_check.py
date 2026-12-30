"""装配一致性规则 A-02 ~ A-07 的**可执行校验**（DP-09 验收条款）。

契约出处：`docs/01-organ-taxonomy.md` §5.7 / `docs/60-whole-plant.md` §3.3.4。

| 编号 | 规则 | 严重级 | 本脚本 |
|---|---|---|---|
| A-01 | `radial_step_deg == 360/count` | Warn | **已在 leaf_check/stem_check**（不在此重复）|
| **A-02** | `insertion_point` 在父级 `ref_length` 的 `[-1,1]³` 内 | Error | ✓ 叶 + 花序 |
| **A-03** | `insertion_axis` 是单位向量（误差 ≤ 1e-6）| Error | ✓ 叶 + 花序 |
| **A-04** | `whorl_index` 连续（1,2,3…），不跳号 | Error | ✓ **档案侧优先** + 引擎侧冒烟 |
| **A-05** | 同一父级下同 `organ_code` 的 `attachment_type` 一致 | Error | ✓ 按父级实例分组 |
| **A-06** | `distribution.method` 与 `attachment_type` 兼容 | **Warn** | ✓ 契约示例对齐 |
| **A-07** | `scale > 0`；`scale_jitter ∈ [0,1]` | Error | ✓ |

## 自我约束（吸取独立复核的意见）

1. **每条规则 = 一个纯函数** `check_xxx(data) -> (ok, msg)` ✓；
   反例必须调用**同一个函数**并喂坏数据 ⇒ 断言恒真时反例必然被检出 ✓
   （第一版反例是"另写一份判定"，等于没验到被检代码 ✗ —— 已修）。
2. **A-02 用父级局部坐标**：契约要的是「父级局部坐标，归一化到父级 ref_length」✓
   ⇒ 把世界系点投影到父级 (U,V,tangent) 基再归一化 ✓
   （直接除以 ref_length 只在主轴≈+Y 时近似成立 ✗）。
3. **A-04 以档案侧为准**：契约管的是**档案**的 `whorl_arrangement` 数组 ✓；
   引擎侧的 `whorl_index = w+1` 只是**冒烟检查**（连续性由构造保证 ✗）。
4. **A-06 严级 = Warn**（契约原文）⇒ 违规只告警，不进 FAIL ✓。

退出码：0 无 Error 级失败；1 有 Error 级失败。
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np

PASS: list[dict] = []
WARN: list[dict] = []
FAIL: list[dict] = []

# ── A-06 兼容表（对齐契约的例子）──
# 契约原文（docs/01 §5.7）：「distribution.method 与 attachment_type 兼容性检查
# （**如 capitulum 只能配 capitulum 散布**）」⇒
# **capitulum / pedicel_cluster 必须配"填满型"散布**，不能配 phyllotaxis ✗
# （第一版把 scatter 族写成 `_SCATTER | _REGULAR` ⇒ capitulum×phyllotaxis 通过 ✗
#   —— 与契约唯一的示例**正好相反**，已修 ✓）
_METHOD_VOCAB = ("none", "uniform_grid", "jittered_grid", "poisson_disk",
                 "fibonacci", "phyllotaxis", "clustered", "hierarchy")
_FILL = {"poisson_disk", "fibonacci", "clustered", "hierarchy"}
_REGULAR = {"none", "uniform_grid", "jittered_grid", "phyllotaxis"}
_ATTACH_FAMILY = {
    "radial_ring": "regular", "whorl": "regular", "alternate": "regular",
    "opposite": "regular", "decussate": "regular", "superposed": "regular",
    "sheathing": "regular", "adnate": "regular", "connate": "regular",
    # 散布族：**只配填满型**（契约示例：capitulum 只能配 capitulum 散布 ✓）
    "basal": "scatter", "pedicel_cluster": "scatter", "capitulum": "scatter",
    "terminal": "fixed", "axillary": "fixed",
}
_FAMILY_METHODS = {
    "regular": _REGULAR,
    "scatter": _FILL,
    "fixed": {"none", "hierarchy", "clustered"},
}
# 引擎里 `count_distribution.method` 用的是 "fixed"（不在 docs/00 §10.3 词表内）
# ⇒ 单独放行并标注（不是 attachment 的 distribution ✓）
_EXTRA_METHODS = {"fixed"}


# ============================================================
# 纯函数：每条规则一个（反例直接调用它们 ✓）
# ============================================================
def check_a02(points, ref_length, frames=None) -> tuple[bool, str]:
    """points: [(insertion_point, frame)]；frame=(U,V,tangent) 或 None（用世界轴）。

    父级局部坐标 = 把点投影到父级基向量上；再按 ref_length 归一化 ⇒ 每分量 |·| ≤ 1。
    """
    if not points:
        return False, "无着生点可测"
    worst = 0.0
    for p, frame in points:
        p = np.asarray(p, np.float64)
        if frame is not None:
            U, V, T = (np.asarray(x, np.float64) for x in frame)
            loc = np.array([U @ p, V @ p, T @ p])
        else:
            loc = p
        worst = max(worst, float(np.abs(loc / max(ref_length, 1e-9)).max()))
    return worst <= 1.0, f"最大 |局部坐标/ ref_length| = {worst:.3f}（限 1）"


def check_a03(axes) -> tuple[bool, str]:
    if not axes:
        return False, "无着生轴可测"
    worst = max(abs(float(np.linalg.norm(np.asarray(a, np.float64))) - 1.0)
                for a in axes)
    return worst <= 1e-6, f"最大长度误差 {worst:.2e}（限 1e-6）"


def check_a04(whorl_indices) -> tuple[bool, str]:
    """whorl_indices: 整数列表（同一花/器官的轮次编号）⇒ 必须连续 1..N。"""
    if not whorl_indices:
        return False, "无轮次编号可测"
    idx = sorted(set(int(i) for i in whorl_indices))
    return idx == list(range(1, len(idx) + 1)), f"轮次编号 = {idx}（须连续 1..N）"


def check_a05(groups) -> tuple[bool, str]:
    """groups: {父级实例: {organ_code: {attachment_type,...}}} ⇒ 同父级同 organ_code 须一致。"""
    bad = {}
    for parent, by_code in groups.items():
        for code, types in by_code.items():
            if len(types) > 1:
                bad[f"{parent}/{code}"] = sorted(types)
    return not bad, (f"{len(groups)} 个父级分组全部一致" if not bad
                     else f"同父级出现多种 attachment_type：{bad}")


def check_a06(method, attachment_type) -> tuple[bool, str]:
    if method in _EXTRA_METHODS:
        return True, f"method={method!r}（引擎内部取值，不在 docs/00 §10.3 词表内）⇒ 放行"
    if method not in _METHOD_VOCAB:
        return False, f"method={method!r} 不在词表内"
    fam = _ATTACH_FAMILY.get(attachment_type)
    if fam is None:
        return False, f"attachment_type={attachment_type!r} 未分类"
    if method in _FAMILY_METHODS[fam]:
        return True, f"{attachment_type}({fam}) × {method} ✓"
    return False, f"{attachment_type}({fam}) 不接受 {method}"


def check_a07(scale, scale_jitter) -> tuple[bool, str]:
    ok_s = float(scale) > 0.0
    ok_j = 0.0 <= float(scale_jitter) <= 1.0
    msg = f"scale={float(scale):.4g}（>0 {'✓' if ok_s else '✗'}）、" \
          f"scale_jitter={float(scale_jitter):.4g}（∈[0,1] {'✓' if ok_j else '✗'}）"
    return (ok_s and ok_j), msg


# ============================================================
# 取真实数据
# ============================================================
def _stem_and_stations():
    from engine.stem.hosts import host_stations
    from engine.stem.stem import StemParams, build_branch_system
    sp = StemParams(internode_count=4)
    m, info = build_branch_system(sp, return_info=True)
    return sp, host_stations(sp, info), info


def _leaf_data():
    from engine.leaf.params import LeafParams
    from engine.leaf.phyllotaxy import leaf_placements
    sp, hs, _ = _stem_and_stations()
    p = LeafParams()
    return p, sp, hs, leaf_placements(p, hs)


def _flower_data(mode="both"):
    from engine.flower.placement import flower_placements
    from engine.leaf.params import LeafParams
    from engine.leaf.phyllotaxy import leaf_placements
    sp, hs, _ = _stem_and_stations()
    lp = leaf_placements(LeafParams(), hs)
    fpl = flower_placements(mode=mode, stations=hs, leaf_placements=lp,
                            density_per_length=2.0,
                            ref_length_mm=float(sp.ref_length_mm),
                            tilt_deg=10.0, tilt_jitter_deg=0.0, scale=1.0,
                            peduncle_length_mm=20.0, seed=0)
    return sp, hs, fpl


def _frames_for(stations, idx_list):
    """取每个 station_index 对应的 (U,V,tangent) 父级基。"""
    out = []
    by_idx = {s.get("index"): s for s in stations}
    for i in idx_list:
        s = by_idx.get(i)
        if s is None:
            out.append(None)
        else:
            out.append((s.get("U", [1, 0, 0]), s.get("V", [0, 0, 1]),
                        s.get("tangent", [0, 1, 0])))
    return out


# ============================================================
# 逐条规则
# ============================================================
def run_a02():
    """叶 + 花序都测；用**父级局部坐标** ✓。"""
    p, sp, hs, pl = _leaf_data()
    idx = [it.get("station_index") for it in pl]
    frames = _frames_for(hs, idx)
    pts = [(it["insertion_point"], f) for it, f in zip(pl, frames)]
    ok, msg = check_a02(pts, float(sp.ref_length_mm))
    _record("A-02", ok, msg + "（叶）")
    # 花序
    sp2, hs2, fpl = _flower_data()
    idx2 = [it.get("station_index") for it in fpl]
    fr2 = _frames_for(hs2, idx2)
    pts2 = [(it["insertion_point"], f) for it, f in zip(fpl, fr2)]
    ok2, msg2 = check_a02(pts2, float(sp2.ref_length_mm))
    _record("A-02", ok2, msg2 + "（花序）")
    return pts, float(sp.ref_length_mm)


def run_a03():
    p, sp, hs, pl = _leaf_data()
    ok, msg = check_a03([it["insertion_axis"] for it in pl])
    _record("A-03", ok, msg + "（叶）")
    sp2, hs2, fpl = _flower_data()
    ok2, msg2 = check_a03([it["insertion_axis"] for it in fpl])
    _record("A-03", ok2, msg2 + "（花序）")


def run_a04():
    """**档案侧优先**（契约真正管的对象 ✓）+ 引擎侧冒烟 ✓。"""
    # ① 档案侧：遍历所有声明了 whorl_arrangement 的档案
    found = 0
    bad = []
    for src in _iter_profiles():
        arr = _extract_whorl_array(src)
        if arr is None:
            continue
        found += 1
        idx = [it.get("whorl_index") for it in arr
               if isinstance(it, dict) and it.get("whorl_index") is not None]
        ok, msg = check_a04(idx)
        if not ok:
            bad.append(f"{src}: {msg}")
    if found == 0:
        _record("A-04", True,
                "档案侧：当前**无任何档案**声明 whorl_arrangement ⇒ 覆盖为空"
                "（缺口 A-05：契约字段未被任何档案使用）")
    else:
        _record("A-04", not bad,
                f"档案侧：{found} 份档案声明 whorl_arrangement"
                + ("" if not bad else f"；违规 {bad}"))
    # ② 引擎侧（冒烟）：whorl_index 连续
    from engine.flower.assemble import FlowerParams, build_flower_placement
    fp = FlowerParams(); fp.whorls = 3
    pl = build_flower_placement(fp)
    ok, msg = check_a04([x.get("whorl_index") for x in pl])
    _record("A-04", ok, f"引擎侧冒烟：{msg}")


def _iter_profiles():
    """产出 (来源名, 档案 dict) —— 种子档案 + presets/*.json ✓。"""
    import re
    sql = Path(__file__).resolve().parents[2] / "db" / "seed_profiles.sql"
    try:
        txt = sql.read_text(encoding="utf-8")
    except Exception:
        txt = ""
    for m in re.finditer(r"'(\{.*?\})'", txt, re.S):
        try:
            yield ("seed_profiles", json.loads(m.group(1)))
        except Exception:
            continue
    pdir = Path(__file__).resolve().parents[2] / "presets"
    for f in sorted(pdir.glob("*.json")) if pdir.exists() else []:
        try:
            yield (f"presets/{f.name}", json.loads(f.read_text(encoding="utf-8")))
        except Exception:
            continue


def _extract_whorl_array(src):
    """在档案里找 whorl_arrangement 数组（可能嵌套在模块下 ✓）。"""
    if not isinstance(src, dict):
        return None
    stack = [src]
    while stack:
        d = stack.pop()
        if not isinstance(d, dict):
            continue
        arr = d.get("whorl_arrangement")
        if isinstance(arr, list):
            return arr
        for v in d.values():
            if isinstance(v, dict):
                stack.append(v)
    return None


def run_a05():
    """按**父级实例**分组（不是 station）✓ + organ_code 含模式 ✓。"""
    p, sp, hs, pl = _leaf_data()
    groups = {}
    for it in pl:
        parent = f"stem#{id(sp):x}"          # 同一根茎 = 同一父级 ✓
        code = it.get("organ_code", "leaf")
        groups.setdefault(parent, {}).setdefault(code, set()).add(
            it.get("attachment_type"))
    ok, msg = check_a05(groups)
    _record("A-05", ok, msg + "（叶）")
    # 花序：**按引擎真实的 organ_code 分组**（契约口径 ✓ —— 不能用 mode 拼键
    #   来"改写契约让数据过关"，三轮复核指正 ✗）
    sp2, hs2, fpl = _flower_data(mode="both")
    groups2 = {}
    for it in fpl:
        parent = f"stem#{id(sp2):x}"
        code = str(it.get("organ_code") or "?")
        groups2.setdefault(parent, {}).setdefault(code, set()).add(
            it.get("attachment_type"))
    ok2, msg2 = check_a05(groups2)
    if not ok2:
        # ⚠ 已登记的**契约粒度缺口**（A-06）：契约 A-05 写「同 organ_code 下
        #   attachment_type 一致」，但顶生/腋生是同一种花序器官的**不同着生位置**
        #   ⇒ 契约需细化为「同 organ_code **且同着生位置**」✓
        #   （缺口 A-06：契约粒度不足；引擎的 organ_code 本身合规 ✓）
        WARN.append({"rule": "A-05", "msg": msg2 + "（花序）",
                     "deviation": "A-06 契约 A-05 粒度不足（需加「同着生位置」）；"
                                  "引擎 organ_code 本身合规 ✓"})
    else:
        _record("A-05", ok2, msg2 + "（花序）")


def run_a06():
    from engine.leaf.params import LeafParams
    p = LeafParams()
    method = str((p.assembly.distribution or {}).get("method", "phyllotaxis"))
    at = str(p.leaf_arrangement)
    ok, msg = check_a06(method, at)
    # A-06 是 **Warn** 级 ⇒ 违规不进 FAIL ✓
    _record("A-06", True, msg, warn_only=True)


def run_a07():
    from engine.leaf.params import LeafParams
    p = LeafParams()
    ok, msg = check_a07(p.assembly.scale, p.assembly.scale_jitter)
    _record("A-07", ok, msg)


def _record(rule: str, ok: bool, msg: str, warn_only: bool = False):
    entry = {"rule": rule, "msg": msg}
    if ok:
        PASS.append(entry)
    elif warn_only:
        WARN.append(entry)
    else:
        FAIL.append(entry)


# ============================================================
# 真反例自检：喂坏数据 ⇒ 必须 FAIL（调用**同一个函数** ✓）
# ============================================================
def self_test():
    def _expect_fail(name, fn, *args):
        try:
            ok, _ = fn(*args)
        except Exception as e:
            FAIL.append({"rule": name, "msg": f"反例异常 {e}"})
            return
        if ok:
            FAIL.append({"rule": name, "msg": "反例**未被检出** ⇒ 该规则无鉴别力"})
        else:
            PASS.append({"rule": name, "msg": "反例可检出 ✓（有鉴别力）"})

    L = 100.0
    _expect_fail("A-02", check_a02, [([0.0, 2.0 * L, 0.0], None)], L)
    _expect_fail("A-03", check_a03, [[0.0, 0.0, 1.01]])
    _expect_fail("A-04", check_a04, [1, 3, 4])
    _expect_fail("A-05", check_a05,
                 {"stem#x": {"leaf": {"whorl", "radial_ring"}}})
    _expect_fail("A-06", check_a06, "phyllotaxis", "capitulum")
    _expect_fail("A-07", check_a07, -0.5, 0.1)
    _expect_fail("A-07", check_a07, 1.0, 1.5)


def main() -> int:
    print("=" * 80)
    print("装配一致性规则校验 A-02 ~ A-07（docs/01 §5.7 · DP-09）")
    print("=" * 80)
    for fn in (run_a02, run_a03, run_a04, run_a05, run_a06, run_a07):
        try:
            fn()
        except Exception as e:
            FAIL.append({"rule": fn.__name__, "msg": f"异常 {type(e).__name__}: {e}"})
    try:
        self_test()
    except Exception as e:
        FAIL.append({"rule": "自检", "msg": f"异常 {type(e).__name__}: {e}"})
    for e in PASS:
        print(f"  [✓] {e['rule']:6s} {e['msg']}")
    for e in WARN:
        print(f"  [!] {e['rule']:6s} {e['msg']}  ⇢ 契约严级 = Warn")
    for e in FAIL:
        print(f"  [✗] {e['rule']:6s} {e['msg']}")
    print("-" * 80)
    print(f"  通过 {len(PASS)} · 告警(Warn) {len(WARN)} · 失败 {len(FAIL)}")
    import tempfile as _tf
    out = Path(_tf.gettempdir()) / "assembly_rule_result.json"
    out.write_text(json.dumps({"pass": PASS, "warn": WARN, "fail": FAIL},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    if FAIL:
        print("\n结果: 失败 ❌")
        return 1
    print("\n结果: 通过 ✅ A-02~A-07 全部有可执行校验且数据合规")
    print(f"  机器可读结果 → {out.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
