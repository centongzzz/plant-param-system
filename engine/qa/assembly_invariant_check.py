#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**整株装配形态不变量**（纯 preset 数值，零几何、零引擎 import）。

为什么需要（docs/170 §4 的可执行化）：
    「参数 → 门禁」注册表（`schemas/_param_gate_map.json`）只能登记**谁管**，
    管得住不管得住仍要看**判据本身**。今天新增的 36 个键里，
    短枝族 / whip 族 / leader 族 / collar 族 / up_bias 族 / 轴向族
    **一个可执行判据都没有**（docs/170 §1 表：门禁 0/36）。
    本脚本把这些族的不变量写成**纯函数**（读 preset JSON 的数字就能判），
    不 import 引擎、不生成几何 ⇒ 秒级、可进 CI。

用法
----
    python3 engine/qa/assembly_invariant_check.py <preset> [<preset> ...]
    python3 engine/qa/assembly_invariant_check.py --all      # 扫 presets/ 全部

判定口径
--------
    * 每条规则 = 一个纯函数 `fn(preset) -> (status, detail)`
    * status ∈ {PASS, FAIL, WARN, NA}
    * **键缺失即 NA**，不算 FAIL（不预设档案没写就是错）
    * FAIL = 违反硬不变量（会让几何退化/自相矛盾）
    * WARN = 越出建议带但引擎侧有兜底（引擎用 min()/clip() 夹住）

退出码：0 = 无 FAIL；1 = 有 FAIL。
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PRESET_DIR = os.path.join(ROOT, "presets")

PASS, FAIL, WARN, NA = "PASS", "FAIL", "WARN", "NA"

# ── 数据层系数（不在代码里写魔法数）────────────────────────────
def _data_coef(key: str, fallback: float) -> float:
    """读 `schemas/_param_defaults.json`（铁律 3：默认值只写在数据层）。"""
    try:
        with open(os.path.join(ROOT, "schemas", "_param_defaults.json"),
                  encoding="utf-8") as fh:
            return float(json.load(fh).get(key, fallback))
    except Exception:
        return float(fallback)


# 叶总长 ≤ 节间 × 该比（与 engine/plant/allometry.py::clamp_leaf_scale 同源）
LEAF_INTERNODE_RATIO = _data_coef("plant.coef.leaf_internode_ratio_max", 2.6)


def _data_default_enum(key: str, fallback: str) -> str:
    """读 `schemas/_param_defaults.json` 的**枚举**默认值（字符串）。"""
    try:
        with open(os.path.join(ROOT, "schemas", "_param_defaults.json"),
                  encoding="utf-8") as fh:
            return str(json.load(fh).get(key, fallback))
    except Exception:
        return fallback


def _data_default_num(key: str, fallback: float) -> float:
    """读 `schemas/_param_defaults.json` 的**数值**默认值。"""
    try:
        with open(os.path.join(ROOT, "schemas", "_param_defaults.json"),
                  encoding="utf-8") as fh:
            v = json.load(fh).get(key, fallback)
        return float(v)
    except Exception:
        return float(fallback)

# ── preset 取值助手 ────────────────────────────────────────────
def pick(preset: dict, section: str, key: str):
    """取 preset 里的一个键。

    * `section == ""` ⇒ 只看**顶层标量**（flower_* 那些）。
    * `section != ""` ⇒ **只看该分区**，**绝不回退顶层**。

    为什么分区不���退顶层（2026-11-09 修正，4 个 preset 假阳性的根因）：
    顶层 `count` 是 **stem 的每节分枝数**（同名不同义），
    分区里找不到就回退顶层 ⇒ 把 stem.count 当成 leaf.count 判 ⇒ 假阳性。
    """
    if section:
        sec = preset.get(section)
        if isinstance(sec, dict) and key in sec:
            return True, sec[key]
        return False, None
    if key in preset:
        return True, preset[key]
    return False, None


def leaf_arrangement(preset: dict):
    """叶序（`leaf.leaf_arrangement`）；缺失 ⇒ 数据层默认 `alternate`。

    真值键是 **`leaf.leaf_arrangement`**（schema 路径 leaf.geometry.leaf_arrangement），
    **不是** `phyllotaxy_angle_deg`（后者只是 alternate 的推进角，180° ≠ 对生）。
    """
    ok, v = pick(preset, "leaf", "leaf_arrangement")
    if not ok or v is None:
        return _data_default_enum("leaf.geometry.leaf_arrangement", "alternate")
    return str(v).strip().lower()


def leaf_assembly_count(preset: dict):
    """每节叶数真值 = **`leaf.assembly.count`**（嵌套写法）；缺失 ⇒ (False, None)。

    ⚠ 引擎实读的是**扁平** `leaf.count`（web 加载层把 leaf 分区拍平后
    `assembly.count` 落在 `count` 键上）；但**档案契约**的权威写法是
    `leaf.assembly.count`。本规则按契约读嵌套写法 ⇒ 缺失即 NA（不判）。
    """
    lf = preset.get("leaf")
    if not isinstance(lf, dict):
        return False, None
    asm = lf.get("assembly")
    if not isinstance(asm, dict) or "count" not in asm:
        return False, None
    v = asm.get("count")
    if v is None or isinstance(v, bool):
        return False, None
    try:
        return True, float(v)
    except (TypeError, ValueError):
        return False, None


def num(preset: dict, section: str, key: str):
    """取数值；缺失或非数值 → (False, None)。"""
    ok, v = pick(preset, section, key)
    if not ok or v is None or isinstance(v, bool):
        return False, None
    try:
        return True, float(v)
    except (TypeError, ValueError):
        return False, None


def flag(preset: dict, section: str, key: str):
    """取布尔；缺失 → (False, None)；'true'/'1'/1 → True。"""
    ok, v = pick(preset, section, key)
    if not ok or v is None:
        return False, None
    if isinstance(v, bool):
        return True, v
    if isinstance(v, (int, float)):
        return True, bool(v)
    return True, str(v).strip().lower() in ("true", "1", "yes", "on")


def internode_phys_mm(preset: dict):
    """主轴节间的**物理长度**（mm）= internode_length × ref_length_mm。"""
    ok_il, il = num(preset, "stem", "internode_length")
    ok_ref, ref = num(preset, "stem", "ref_length_mm")
    if not (ok_il and ok_ref):
        return False, None
    return True, il * ref


# ── 规则表 ─────────────────────────────────────────────────────
RULES = []


_MIN_COUNT = {"alternate": 1, "distichous": 1, "basal": 1, "rosulate": 1,
              "opposite": 2, "decussate": 2, "whorled": 1}


def effective_leaf_count(preset: dict):
    """引擎**实际生效**的每节叶数 = max(_MIN_COUNT[arr], 写入值)。

    写入值取值顺序（与引擎一致）：
      ① 扁平 `leaf.count`（web 加载层拍平后引擎实读这个）
      ② 嵌套 `leaf.assembly.count`（契约权威写法）
      ③ 数据层默认 `leaf.assembly.count`
    再套引擎下限 `_MIN_COUNT[arr]`（opposite/decussate ⇒ 至少 2）。
    ⇒ 判的是**真正驱动几何的那个数**，而不是"档案写法"。
    """
    arr = leaf_arrangement(preset)
    raw, src = None, "默认"
    ok_f, flat = num(preset, "leaf", "count")
    if ok_f:
        raw, src = float(flat), "leaf.count"
    else:
        ok_n, nested = leaf_assembly_count(preset)
        if ok_n:
            raw, src = float(nested), "leaf.assembly.count"
        else:
            raw = float(_data_default_num("leaf.assembly.count", 1))
    eff = max(float(_MIN_COUNT.get(arr, 1)), raw)
    return arr, raw, eff, src


def rule(rid: str, desc: str, sev: str = "FAIL"):
    def deco(fn):
        RULES.append({"id": rid, "desc": desc, "sev": sev, "fn": fn})
        return fn
    return deco


# 1 · 叶序 ↔ 每节叶数（引擎语义，engine/leaf/phyllotaxy.py:96-121）
@rule("INV-01", "叶序 ↔ 每节叶数（按**引擎生效值** = max(_MIN_COUNT[arr], 写入值) 判定）："
      "alternate⇒生效 1；opposite/decussate⇒生效为偶数；whorled⇒≥3（WARN）")
def inv01(preset):
    arr, raw, eff, src = effective_leaf_count(preset)
    if arr == "alternate":
        if eff != 1:
            return FAIL, ("alternate（互生）每节恒 1 叶，%s=%g ⇒ 引擎每节长 %g 叶 ⇒ 真矛盾"
                          % (src, raw, eff))
        return PASS, "arrangement=alternate 生效 %g 叶/节（%s=%g）" % (eff, src, raw)
    if arr in ("opposite", "decussate"):
        if abs(eff / 2 - round(eff / 2)) > 1e-9:
            return FAIL, ("%s：引擎生效 %g 叶/节（%s=%g）非偶数 ⇒ 真矛盾"
                          % (arr, eff, src, raw))
        return PASS, "arrangement=%s 生效 %g 叶/节（%s=%g，下限 %d）" % (
            arr, eff, src, raw, _MIN_COUNT[arr])
    if arr == "whorled":
        if eff < 3:
            return WARN, ("whorled（轮生）每节宜 ≥3 叶，引擎生效 %g（%s=%g）偏少"
                          % (eff, src, raw))
        return PASS, "arrangement=whorled 生效 %g 叶/节" % eff
    return NA, "arrangement=%s 不在本规则判定范围（_MIN_COUNT 下限 1）" % arr


# 1b · 扁平写法与叶序的**数据误导**（只告警：几何没错，只是档案写法含糊）
@rule("INV-01b", "扁平 leaf.count 与叶序的一致性（引擎实读扁平值；"
      "与 leaf.assembly.count 冲突时判 WARN）", "WARN")
def inv01b(preset):
    arr = leaf_arrangement(preset)
    ok_f, flat = num(preset, "leaf", "count")
    ok_n, nested = leaf_assembly_count(preset)
    if not ok_f:
        return NA, "扁平 leaf.count 缺失"
    msgs = []
    bad = False
    if arr == "alternate" and flat != 1:
        bad = True
        msgs.append("扁平 leaf.count=%g 与 alternate（互生每节 1 叶）不符" % flat)
    if arr in ("opposite", "decussate") and flat < 2:
        msgs.append("扁平 leaf.count=%g < opposite/decussate 的引擎下限 2（几何由引擎兜底）" % flat)
    if ok_n and abs(flat - nested) > 1e-9:
        bad = True
        msgs.append("扁平 leaf.count=%g 与 leaf.assembly.count=%g 不一致（引擎实读扁平值）"
                    % (flat, nested))
    if not msgs:
        return PASS, "扁平 leaf.count=%g 与 arrangement=%s 一致" % (flat, arr)
    return (WARN if bad else WARN), "；".join(msgs)


# 2 · whip 族
@rule("INV-02", "whip 族：whip_ratio∈[0,1]；whip_leaf_spacing_mm≥0 且 ≤ 节间物理长×%.1f"
      % LEAF_INTERNODE_RATIO)
def inv02(preset):
    msgs, bad = [], False
    ok, wr = num(preset, "stem", "whip_ratio")
    if ok:
        if not (0.0 <= wr <= 1.0):
            bad = True
            msgs.append("whip_ratio=%g 越出 [0,1]" % wr)
        else:
            msgs.append("whip_ratio=%g" % wr)
    ok, ws = num(preset, "stem", "whip_leaf_spacing_mm")
    if ok:
        if ws < 0.0:
            bad = True
            msgs.append("whip_leaf_spacing_mm=%g < 0" % ws)
        else:
            ok_i, iph = internode_phys_mm(preset)
            if ws > 0.0 and ok_i:
                cap = iph * LEAF_INTERNODE_RATIO
                if ws > cap:
                    bad = True
                    msgs.append("whip_leaf_spacing_mm=%g > 节间物理长×%.1f=%.1fmm"
                                % (ws, LEAF_INTERNODE_RATIO, cap))
                else:
                    msgs.append("whip_leaf_spacing_mm=%g (≤%.1f)" % (ws, cap))
            else:
                msgs.append("whip_leaf_spacing_mm=%g" % ws)
    if not msgs:
        return NA, "whip 族键缺失"
    return (FAIL if bad else PASS), "；".join(msgs)


# 3 · leader 族
@rule("INV-03", "leader 族：leader_ratio∈[0,1]；leader_droop_deg∈[0,90]")
def inv03(preset):
    msgs, bad = [], False
    ok, lr = num(preset, "stem", "leader_ratio")
    if ok:
        if not (0.0 <= lr <= 1.0):
            bad = True
            msgs.append("leader_ratio=%g 越出 [0,1]" % lr)
        else:
            msgs.append("leader_ratio=%g" % lr)
    ok, ld = num(preset, "stem", "leader_droop_deg")
    if ok:
        if not (0.0 <= ld <= 90.0):
            bad = True
            msgs.append("leader_droop_deg=%g 越出 [0,90]" % ld)
        else:
            msgs.append("leader_droop_deg=%g" % ld)
    if not msgs:
        return NA, "leader 族键缺失"
    return (FAIL if bad else PASS), "；".join(msgs)


# 4 · spur 族
@rule("INV-04", "spur 族：spur_nodes≤internode_count；spur_internode_mm≤节间物理长；"
      "spur_diameter_ratio∈(0,1]；spur_angle_deg∈[0,180]；spur_level≤3")
def inv04(preset):
    msgs, bad = [], False
    ok, sn = num(preset, "stem", "spur_nodes")
    ok_ic, ic = num(preset, "stem", "internode_count")
    if ok and ok_ic:
        if sn > ic:
            bad = True
            msgs.append("spur_nodes=%g > internode_count=%g" % (sn, ic))
        else:
            msgs.append("spur_nodes=%g≤%g" % (sn, ic))
    ok, si = num(preset, "stem", "spur_internode_mm")
    if ok:
        if si <= 0.0:
            bad = True
            msgs.append("spur_internode_mm=%g 须 >0" % si)
        else:
            ok_i, iph = internode_phys_mm(preset)
            if ok_i:
                if si > iph:
                    bad = True
                    msgs.append("spur_internode_mm=%g > 节间物理长=%.1fmm" % (si, iph))
                else:
                    msgs.append("spur_internode_mm=%g (≤%.1f)" % (si, iph))
    ok, sd = num(preset, "stem", "spur_diameter_ratio")
    if ok:
        if not (0.0 < sd <= 1.0):
            bad = True
            msgs.append("spur_diameter_ratio=%g 越出 (0,1]" % sd)
        else:
            msgs.append("spur_diameter_ratio=%g" % sd)
    ok, sa = num(preset, "stem", "spur_angle_deg")
    if ok:
        if not (0.0 <= sa <= 180.0):
            bad = True
            msgs.append("spur_angle_deg=%g 越出 [0,180]" % sa)
        else:
            msgs.append("spur_angle_deg=%g" % sa)
    ok, sl = num(preset, "stem", "spur_level")
    if ok:
        if sl > 3:
            bad = True
            msgs.append("spur_level=%g > 3（短枝层级上限）" % sl)
        else:
            msgs.append("spur_level=%g" % sl)
    if not msgs:
        return NA, "spur 族键缺失"
    return (FAIL if bad else PASS), "；".join(msgs)


# 5 · collar 族
@rule("INV-05", "collar 族：collar_proud∈[0,1]；collar_child_scale≥0（>1 记 WARN，"
      "引擎按 min(rp, child_scale·rb) 封顶）", "FAIL")
def inv05(preset):
    msgs, bad, warn = [], False, False
    ok, cp = num(preset, "stem", "collar_proud")
    if ok:
        if not (0.0 <= cp <= 1.0):
            bad = True
            msgs.append("collar_proud=%g 越出 [0,1]" % cp)
        else:
            msgs.append("collar_proud=%g" % cp)
    ok, cs = num(preset, "stem", "collar_child_scale")
    if ok:
        if cs < 0.0:
            bad = True
            msgs.append("collar_child_scale=%g < 0" % cs)
        elif cs > 1.0:
            warn = True
            msgs.append("collar_child_scale=%g > 1（引擎封顶到母枝半径，判 WARN）" % cs)
        else:
            msgs.append("collar_child_scale=%g" % cs)
    if not msgs:
        return NA, "collar 族键缺失"
    if bad:
        return FAIL, "；".join(msgs)
    if warn:
        return WARN, "；".join(msgs)
    return PASS, "；".join(msgs)


# 6 · up_bias 族
@rule("INV-06", "up_bias 族：up_bias∈[-1,1]；up_bias_jitter∈[0,0.5]")
def inv06(preset):
    msgs, bad = [], False
    ok, ub = num(preset, "stem", "up_bias")
    if ok:
        if not (-1.0 <= ub <= 1.0):
            bad = True
            msgs.append("up_bias=%g 越出 [-1,1]" % ub)
        else:
            msgs.append("up_bias=%g" % ub)
    ok, uj = num(preset, "stem", "up_bias_jitter")
    if ok:
        if not (0.0 <= uj <= 0.5):
            bad = True
            msgs.append("up_bias_jitter=%g 越出 [0,0.5]" % uj)
        else:
            msgs.append("up_bias_jitter=%g" % uj)
    if not msgs:
        return NA, "up_bias 族键缺失"
    return (FAIL if bad else PASS), "；".join(msgs)


# 7 · flower 族（顶层标量键）
@rule("INV-07", "flower 族：flower_mesh_nu/nv∈[4,160]；flower_quad_size_mm>0；"
      "flower_workflow∈{mesh,quad,lowpoly,blade}；flower_density≥0；flower_tilt_deg∈[0,180]；"
      "flower_tilt_jitter_deg∈[0,90]")
def inv07(preset):
    msgs, bad = [], False
    for k in ("flower_mesh_nu", "flower_mesh_nv"):
        ok, v = num(preset, "", k)
        if ok:
            if not (4 <= v <= 160):
                bad = True
                msgs.append("%s=%g 越出 [4,160]" % (k, v))
            else:
                msgs.append("%s=%g" % (k, v))
    ok, v = num(preset, "", "flower_quad_size_mm")
    if ok:
        if v <= 0.0:
            bad = True
            msgs.append("flower_quad_size_mm=%g 须 >0" % v)
        else:
            msgs.append("flower_quad_size_mm=%g" % v)
    ok, v = pick(preset, "", "flower_workflow")
    if ok and v is not None:
        w = str(v).strip().lower()
        if w not in ("mesh", "quad", "lowpoly", "blade"):
            bad = True
            msgs.append("flower_workflow=%r 不在 {mesh,quad,lowpoly,blade}" % v)
        else:
            msgs.append("flower_workflow=%s" % w)
    ok, v = num(preset, "", "flower_density")
    if ok:
        if v < 0.0:
            bad = True
            msgs.append("flower_density=%g < 0" % v)
        else:
            msgs.append("flower_density=%g" % v)
    ok, v = num(preset, "", "flower_tilt_deg")
    if ok:
        if not (0.0 <= v <= 180.0):
            bad = True
            msgs.append("flower_tilt_deg=%g 越出 [0,180]" % v)
        else:
            msgs.append("flower_tilt_deg=%g" % v)
    ok, v = num(preset, "", "flower_tilt_jitter_deg")
    if ok:
        if not (0.0 <= v <= 90.0):
            bad = True
            msgs.append("flower_tilt_jitter_deg=%g 越出 [0,90]" % v)
        else:
            msgs.append("flower_tilt_jitter_deg=%g" % v)
    if not msgs:
        return NA, "flower 族键缺失"
    return (FAIL if bad else PASS), "；".join(msgs)


# 8 · 轴向族
@rule("INV-08", "轴向族：leaf_spacing_mm>0 ⇒ leaf_end_frac∈(0,1]；"
      "no_side_branches=true ⇒ assembly.count==1（WARN）；terminal_bud=true ⇒ bud_length_mm≥0")
def inv08(preset):
    msgs, bad, warn = [], False, False
    ok, ls = num(preset, "stem", "leaf_spacing_mm")
    if ok and ls > 0.0:
        ok_ef, ef = num(preset, "stem", "leaf_end_frac")
        if ok_ef:
            if not (0.0 < ef <= 1.0):
                bad = True
                msgs.append("leaf_end_frac=%g 越出 (0,1]" % ef)
            else:
                msgs.append("leaf_end_frac=%g" % ef)
    ok, nsb = flag(preset, "stem", "no_side_branches")
    if ok and nsb:
        ok_c, cnt = num(preset, "stem", "count")
        if ok_c and cnt != 1:
            warn = True
            msgs.append("no_side_branches=true 但 assembly.count=%g（长枝型应=1）" % cnt)
        else:
            msgs.append("no_side_branches=true")
    ok, tb = flag(preset, "stem", "terminal_bud")
    if ok and tb:
        ok_bl, bl = num(preset, "stem", "bud_length_mm")
        if ok_bl:
            if bl < 0.0:
                bad = True
                msgs.append("terminal_bud=true 但 bud_length_mm=%g < 0" % bl)
            else:
                msgs.append("bud_length_mm=%g" % bl)
        else:
            msgs.append("terminal_bud=true（bud_length_mm 缺失 → 引擎按末端半径自动）")
    if not msgs:
        return NA, "轴向族键缺失"
    if bad:
        return FAIL, "；".join(msgs)
    if warn:
        return WARN, "；".join(msgs)
    return PASS, "；".join(msgs)


# 9 · stable_skeleton 与 droop_override 语义冲突
@rule("INV-09", "stable_skeleton=true 与 droop_override_deg>0 并存 ⇒ WARN（语义冲突）", "WARN")
def inv09(preset):
    ok_ss, ss = flag(preset, "stem", "stable_skeleton")
    ok_do, do = num(preset, "stem", "droop_override_deg")
    if not ok_ss or not ok_do:
        return NA, "stable_skeleton / droop_override_deg 缺失"
    if ss and do > 0.0:
        return WARN, ("stable_skeleton=true 关掉了有偏向性积分，"
                      "droop_override_deg=%g 又把重力写死 ⇒ 语义冲突" % do)
    return PASS, "stable_skeleton=%s droop_override_deg=%g" % (ss, do)


# 10 · 分枝几何族（branch_spacing / axial_spacing / twig_sides / sub_branch_length_ratio）
@rule("INV-10", "分枝几何族：branch_spacing_mm≥0；axial_spacing_mm∈{-1}∪[0,∞)（-1 = 自适应密度，docs/193 §2.11）；"
      "twig_sides∈{-1,0}∪[3,36]；sub_branch_length_ratio∈[0,1]")
def inv10(preset):
    msgs, bad = [], False
    for k, lo in (("branch_spacing_mm", 0.0), ("axial_spacing_mm", 0.0)):
        ok, v = num(preset, "stem", k)
        if ok:
            if k == "axial_spacing_mm" and v == -1:
                msgs.append("axial_spacing_mm=-1（自适应）")
                continue
            if v < lo:
                bad = True
                msgs.append("%s=%g < %g" % (k, v, lo))
            else:
                msgs.append("%s=%g" % (k, v))
    ok, v = num(preset, "stem", "twig_sides")
    if ok:
        if v not in (-1, 0) and not (3 <= v <= 36):
            bad = True
            msgs.append("twig_sides=%g 须为 -1（自适应）、0（沿用主轴边数）或 3~36" % v)
        else:
            msgs.append("twig_sides=%g" % v)
    ok, v = num(preset, "stem", "sub_branch_length_ratio")
    if ok:
        if not (0.0 <= v <= 1.0):
            bad = True
            msgs.append("sub_branch_length_ratio=%g 越出 [0,1]" % v)
        else:
            msgs.append("sub_branch_length_ratio=%g" % v)
    if not msgs:
        return NA, "分枝几何族键缺失"
    return (FAIL if bad else PASS), "；".join(msgs)


# 11 · 短枝细节族 + 方片片数 + tropism 开关
@rule("INV-11", "短枝细节族：spur_spacing_mm≥2；spur_stem_mesh∈[0,1]；spur_noise_mm∈[0,2]；"
      "spur_leaf_per_node==1（机制 A 恒 1 叶/节）；quad_planes∈[1,3]")
def inv11(preset):
    msgs, bad = [], False
    ok, v = num(preset, "stem", "spur_spacing_mm")
    if ok:
        if v < 2.0:
            bad = True
            msgs.append("spur_spacing_mm=%g < 2mm（短枝会连成一片）" % v)
        else:
            msgs.append("spur_spacing_mm=%g" % v)
    ok, v = num(preset, "stem", "spur_stem_mesh")
    if ok:
        if not (0.0 <= v <= 1.0):
            bad = True
            msgs.append("spur_stem_mesh=%g 越出 [0,1]" % v)
        else:
            msgs.append("spur_stem_mesh=%g" % v)
    ok, v = num(preset, "stem", "spur_noise_mm")
    if ok:
        if not (0.0 <= v <= 2.0):
            bad = True
            msgs.append("spur_noise_mm=%g 越出 [0,2]" % v)
        else:
            msgs.append("spur_noise_mm=%g" % v)
    ok, v = num(preset, "leaf", "spur_leaf_per_node")
    if ok:
        if v != 1:
            bad = True
            msgs.append("spur_leaf_per_node=%g（机制 A 恒为 1；>1 变成机制 B 同节多叶）" % v)
        else:
            msgs.append("spur_leaf_per_node=%g" % v)
    ok, v = num(preset, "leaf", "quad_planes")
    if ok:
        if not (1 <= v <= 3):
            bad = True
            msgs.append("quad_planes=%g 越出 [1,3]" % v)
        else:
            msgs.append("quad_planes=%g" % v)
    if not msgs:
        return NA, "短枝细节/方片族键缺失"
    return (FAIL if bad else PASS), "；".join(msgs)


# 12 · tropism 开关族
@rule("INV-12", "tropism 开关：disable_tropism 须为布尔；disable_tropism=true 且"
      "gravity/light/noise 仍非零 ⇒ WARN（开关与参数矛盾）", "WARN")
def inv12(preset):
    ok_dt, dt = flag(preset, "stem", "disable_tropism")
    if not ok_dt:
        return NA, "disable_tropism 缺失"
    if not dt:
        return PASS, "disable_tropism=false（向性积分生效）"
    live = []
    for k in ("gravity_total_deg", "light_total_deg", "noise_deg"):
        ok, v = num(preset, "stem", k)
        if ok and abs(v) > 1e-9:
            live.append("%s=%g" % (k, v))
    if live:
        return WARN, ("disable_tropism=true 但仍有向性参数（%s）⇒ 开关与参数矛盾"
                      % "、".join(live))
    return PASS, "disable_tropism=true 且无向性参数（自洽）"


# ── 真反例自检（喂坏 preset ⇒ 必须被检出）──────────────────────
def _bad(**kw):
    """构造一个坏 preset（内存，不落盘）。"""
    p = {"stem": {}, "leaf": {}, "flower": {}}
    p["stem"].update(kw.pop("stem", {}))
    p["leaf"].update(kw.pop("leaf", {}))
    p.update(kw.pop("top", {}))
    return p


def self_test() -> list:
    """返回自检结果 [{'rule':..., 'ok':bool, 'msg':...}]。"""
    out = []

    def expect_fail(rid, preset, why):
        r = next(x for x in RULES if x["id"] == rid)
        st, msg = r["fn"](preset)
        ok = (st == FAIL)
        out.append({"rule": rid, "ok": ok,
                    "msg": ("反例可检出 ✓ %s" % why) if ok
                    else ("反例**未被检出** ✗（实际 %s: %s）" % (st, msg))})

    def expect_warn(rid, preset, why):
        r = next(x for x in RULES if x["id"] == rid)
        st, msg = r["fn"](preset)
        ok = (st == WARN)
        out.append({"rule": rid, "ok": ok,
                    "msg": ("反例可检出 ✓ %s" % why) if ok
                    else ("反例**未被检出** ✗（实际 %s: %s）" % (st, msg))})

    def expect_pass(rid, preset, why):
        r = next(x for x in RULES if x["id"] == rid)
        st, msg = r["fn"](preset)
        ok = (st in (PASS, NA))
        out.append({"rule": rid, "ok": ok,
                    "msg": ("合规样例不误报 ✓ %s" % why) if ok
                    else ("合规样例**误报** ✗（%s: %s）" % (st, msg))})

    base = {"stem": {"internode_length": 0.1, "ref_length_mm": 1000.0,
                     "internode_count": 10, "count": 1},
            "leaf": {"leaf_arrangement": "alternate",
                     "assembly": {"count": 1}}}

    def merge(**kw):
        p = json.loads(json.dumps(base))
        for sec in ("stem", "leaf"):
            p[sec].update(kw.get(sec, {}))
        p.update(kw.get("top", {}))
        return p

    def merge_leaf_count(arr, cnt):
        """构造 leaf.assembly.count 的真值写法。"""
        return merge(leaf={"leaf_arrangement": arr, "assembly": {"count": cnt}})

    # INV-01 判的是**引擎生效值** = max(_MIN_COUNT[arr], 写入值)
    expect_fail("INV-01", merge_leaf_count("alternate", 3),
                "alternate 给了 3 叶/节（引擎生效 3 ⇒ 真矛盾）")
    expect_fail("INV-01", merge_leaf_count("opposite", 3),
                "opposite 给了 3 叶/节（引擎生效 3，非偶数 ⇒ 真矛盾）")
    expect_pass("INV-01", merge_leaf_count("opposite", 1),
                "opposite 给了 1 叶/节（引擎下限抬到 2 ⇒ 几何正确，惰性值不算错）")
    expect_pass("INV-01", merge_leaf_count("decussate", 1),
                "decussate 给了 1 叶/节（引擎下限 2 ⇒ 几何正确）")
    expect_warn("INV-01", merge_leaf_count("whorled", 2),
                "whorled 给了 2 叶/节（宜 ≥3）")
    expect_fail("INV-01", merge(leaf={"leaf_arrangement": "alternate", "count": 3}),
                "扁平 leaf.count=3 且互生（引擎实读扁平值 ⇒ 真矛盾）")
    expect_fail("INV-02", merge(stem={"whip_ratio": 1.5}), "whip_ratio=1.5")
    expect_fail("INV-02", merge(stem={"whip_leaf_spacing_mm": 9999.0}),
                "whip_leaf_spacing_mm 超节间物理长")
    expect_fail("INV-03", merge(stem={"leader_ratio": 2.0}), "leader_ratio=2")
    expect_fail("INV-03", merge(stem={"leader_droop_deg": 120.0}), "leader_droop_deg=120")
    expect_fail("INV-04", merge(stem={"spur_nodes": 20, "internode_count": 10}),
                "spur_nodes > internode_count")
    expect_fail("INV-04", merge(stem={"spur_internode_mm": 999.0}),
                "spur_internode_mm 超节间物理长")
    expect_fail("INV-04", merge(stem={"spur_diameter_ratio": 0.0}), "spur_diameter_ratio=0")
    expect_fail("INV-04", merge(stem={"spur_angle_deg": 200.0}), "spur_angle_deg=200")
    expect_fail("INV-04", merge(stem={"spur_level": 7}), "spur_level=7")
    expect_fail("INV-05", merge(stem={"collar_proud": 1.4}), "collar_proud=1.4")
    expect_fail("INV-05", merge(stem={"collar_child_scale": -1.0}), "collar_child_scale=-1")
    expect_warn("INV-05", merge(stem={"collar_child_scale": 3.0}),
                "collar_child_scale=3（引擎封顶 → WARN）")
    expect_fail("INV-06", merge(stem={"up_bias": -2.0}), "up_bias=-2")
    expect_fail("INV-06", merge(stem={"up_bias_jitter": 0.9}), "up_bias_jitter=0.9")
    expect_fail("INV-07", merge(top={"flower_mesh_nu": 400}), "flower_mesh_nu=400")
    expect_fail("INV-07", merge(top={"flower_workflow": "bogus"}),
                "flower_workflow=bogus")
    expect_fail("INV-07", merge(top={"flower_density": -1.0}), "flower_density=-1")
    expect_fail("INV-07", merge(top={"flower_tilt_deg": 200.0}), "flower_tilt_deg=200")
    expect_fail("INV-08", merge(stem={"leaf_spacing_mm": 30.0, "leaf_end_frac": 1.5}),
                "leaf_end_frac=1.5")
    expect_warn("INV-08", merge(stem={"no_side_branches": True, "count": 3}),
                "no_side_branches=true 但 count=3")
    expect_fail("INV-08", merge(stem={"terminal_bud": True, "bud_length_mm": -5.0}),
                "terminal_bud=true 且 bud_length_mm=-5")
    expect_warn("INV-09", merge(stem={"stable_skeleton": True, "droop_override_deg": 30.0}),
                "stable_skeleton 与 droop_override 并存")
    expect_fail("INV-10", merge(stem={"twig_sides": 1.0}), "twig_sides=1（非法边数）")
    expect_fail("INV-10", merge(stem={"twig_sides": -2.0}), "twig_sides=-2（哨兵只有 -1）")
    expect_fail("INV-10", merge(stem={"axial_spacing_mm": -2.0}), "axial_spacing_mm=-2（哨兵只有 -1）")
    expect_pass("INV-10", merge(stem={"twig_sides": -1.0, "axial_spacing_mm": -1.0}),
                "twig_sides=-1 / axial_spacing_mm=-1（自适应密度，合法）")
    expect_fail("INV-10", merge(stem={"sub_branch_length_ratio": 1.8}),
                "sub_branch_length_ratio=1.8")
    expect_fail("INV-11", merge(stem={"spur_spacing_mm": 0.5}), "spur_spacing_mm=0.5")
    expect_fail("INV-11", merge(leaf={"spur_leaf_per_node": 3}),
                "spur_leaf_per_node=3（机制 A 恒 1）")
    expect_fail("INV-11", merge(leaf={"quad_planes": 5}), "quad_planes=5")
    expect_warn("INV-12", merge(stem={"disable_tropism": True,
                                       "gravity_total_deg": 6.0}),
                "disable_tropism=true 但 gravity 仍非零")
    expect_pass("INV-12", merge(stem={"disable_tropism": True}), "disable_tropism 自洽")
    expect_pass("INV-01", merge(), "基线 preset 全合规（alternate + count=1）")
    expect_pass("INV-01", merge_leaf_count("opposite", 2),
                "opposite + count=2 合规")
    expect_pass("INV-01", merge_leaf_count("decussate", 2),
                "decussate + count=2 合规（引擎下限 2，不是 4 倍数）")
    expect_pass("INV-02", merge(stem={"whip_ratio": 0.5, "whip_leaf_spacing_mm": 5.0}),
                "whip 合规值")
    expect_pass("INV-09", merge(stem={"stable_skeleton": True}), "只有 stable_skeleton")
    return out


def load_preset(name: str):
    path = name if os.path.isabs(name) else os.path.join(PRESET_DIR, name + ".json")
    if not os.path.exists(path):
        raise FileNotFoundError("preset 不存在: %s" % path)
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def all_presets():
    out = []
    for fn in sorted(os.listdir(PRESET_DIR)):
        # 跳过 `_xxx`（内部/归档）与 `._xxx`（exFAT AppleDouble 伴生文件，非 preset）
        if not fn.endswith(".json") or fn.startswith("_") or fn.startswith("._"):
            continue
        out.append(fn[:-5])
    return out


ACK_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "assembly_invariant_acknowledged.json")


def load_acknowledged():
    """已人工确认、暂不修的数据债登记册。命中 ⇒ FAIL 降级为 WARN 并附 GAP 编号。"""
    try:
        d = json.load(open(ACK_FILE, encoding="utf-8"))
    except Exception:
        return {}
    return d.get("presets") or {}


def check_one(name: str, verbose=True):
    """跑一遍所有规则 → (summary dict, rows list)。"""
    preset = load_preset(name)
    if verbose:
        print("\n── %s ──" % name)
    rows = []
    acks = load_acknowledged().get(name) or []
    for r in RULES:
        try:
            st, msg = r["fn"](preset)
        except Exception as exc:                      # 规则自身崩 ⇒ 当 FAIL（不能静默）
            st, msg = FAIL, "规则异常 %s: %s" % (type(exc).__name__, exc)
        if st == FAIL:
            for a in acks:
                if a.get("rule") == r["id"]:
                    st = WARN
                    msg = "%s 〔已登记 %s：%s〕" % (msg, a.get("issue", "?"), a.get("reason", ""))
                    break
        rows.append({"rule": r["id"], "desc": r["desc"], "status": st, "msg": msg})
        if verbose:
            mark = {PASS: "✓", FAIL: "✗", WARN: "!", NA: "-"}[st]
            print("  [%s] %-8s %s" % (mark, r["id"], msg))
    n_fail = sum(1 for x in rows if x["status"] == FAIL)
    n_warn = sum(1 for x in rows if x["status"] == WARN)
    n_na = sum(1 for x in rows if x["status"] == NA)
    summary = {"preset": name, "pass": len(rows) - n_fail - n_warn - n_na,
               "warn": n_warn, "na": n_na, "fail": n_fail, "rows": rows}
    if verbose:
        print("  ── %s：通过 %d · 告警 %d · NA %d · **失败 %d**"
              % (name, summary["pass"], n_warn, n_na, n_fail))
    return summary


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    print("=" * 78)
    print("整株装配形态不变量（纯 preset 数值，零几何）")
    print("=" * 78)
    if "--all" in argv:
        names = all_presets()
    else:
        names = [a for a in argv if not a.startswith("-")]
        if not names:
            print(__doc__)
            print("用法: python3 engine/qa/assembly_invariant_check.py <preset> [...]"
                  " | --all")
            return 2
    summaries = []
    for nm in names:
        try:
            summaries.append(check_one(nm))
        except FileNotFoundError as exc:
            print("  [✗] preset 不存在: %s" % exc)
            summaries.append({"preset": nm, "pass": 0, "warn": 0, "na": 0,
                              "fail": 1, "rows": []})
    st = self_test()
    bad = [x for x in st if not x["ok"]]
    for x in st:
        print("  [%s] 自检 %-8s %s" % ("✓" if x["ok"] else "✗", x["rule"], x["msg"]))
    total_fail = sum(s["fail"] for s in summaries)
    total_warn = sum(s["warn"] for s in summaries)
    print("-" * 78)
    print("  preset %d 个 · 失败 %d · 告警 %d · 自检失败 %d"
          % (len(summaries), total_fail, total_warn, len(bad)))
    if total_fail or total_warn:
        print("\n  逐条明细（preset · 规则 · 原因）：")
        for sm in summaries:
            for r in sm["rows"]:
                if r["status"] in (FAIL, WARN):
                    mark = "FAIL" if r["status"] == FAIL else "WARN"
                    print("    %-6s %-24s %-8s %s"
                          % (mark, sm["preset"], r["rule"], r["msg"]))
    if total_fail or bad:
        print("\n结果: 失败 ❌")
        return 1
    print("\n结果: 通过 ✅ 形态不变量全部成立")
    return 0


if __name__ == "__main__":
    sys.exit(main())

# 13 · 骨架整形族（2026-11-21 桃：短干长枝 / 去顶整形 / 内膛裸枝）
@rule("INV-13", "骨架整形族：scaffold_band∈[0,1.5] 且窗口不出主干；apex_damp_scale∈[-1,3]；"
      "apex_clearance_scale∈[-1,3]；limb_len_ratio∈[0,3]；leaf_min_order∈[0,6] 且 ≤ branch_order；"
      "limb_droop_deg∈[0,180]；length_peak_u∈[0,1]；crown_profile 需有 crown_form")
def inv13(preset):
    msgs, bad = [], False
    ok, band = num(preset, "stem", "scaffold_band")
    ok2, start = num(preset, "stem", "start_ratio")
    if ok and band > 0.0:
        _s = start if ok2 else 0.0
        if band > 1.5:
            bad = True
            msgs.append("scaffold_band=%g > 1.5（窗口比主干还长）" % band)
        elif _s + band > 1.0001:
            bad = True
            msgs.append("start_ratio=%g + scaffold_band=%g = %g 越出主干 [0,1]"
                        % (_s, band, _s + band))
        else:
            msgs.append("scaffold_band=%g（窗口 %.2f~%.2f）" % (band, _s, _s + band))
    for k, lo, hi in (("apex_damp_scale", -1.0, 3.0), ("apex_clearance_scale", -1.0, 3.0),
                      ("limb_len_ratio", 0.0, 3.0), ("limb_droop_deg", 0.0, 180.0),
                      ("length_peak_u", 0.0, 1.0)):
        ok, v = num(preset, "stem", k)
        if ok and not (lo <= v <= hi):
            bad = True
            msgs.append("%s=%g 越出 [%g,%g]" % (k, v, lo, hi))
        elif ok:
            msgs.append("%s=%g" % (k, v))
    ok, lo = num(preset, "stem", "leaf_min_order")
    if ok and lo > 0:
        ok2, bo = num(preset, "stem", "branch_order")
        if not (1 <= lo <= 6):
            bad = True
            msgs.append("leaf_min_order=%g 越出 [1,6]" % lo)
        elif ok2 and lo > bo:
            bad = True
            msgs.append("leaf_min_order=%g > branch_order=%g ⇒ 整株无叶站" % (lo, bo))
        else:
            msgs.append("leaf_min_order=%g" % lo)
    # 冠形算法开关：envelope 必须有目标（否则退化成 legacy，等于空转）
    try:
        cm = preset.get("stem", {}).get("crown_mode")
        cm = str(cm) if cm is not None else None
    except Exception:
        cm = None
    if cm is not None:
        if cm not in ("legacy", "envelope"):
            bad = True
            msgs.append("crown_mode=%s 非法（legacy/envelope）" % cm)
        elif cm == "envelope":
            ok_r, ratio = num(preset, "stem", "crown_height_ratio")
            _form = str(preset.get("stem", {}).get("crown_form") or "none")
            if not ((ok_r and ratio > 0.0) or _form != "none"):
                bad = True
                msgs.append("crown_mode=envelope 但无 crown_form / crown_height_ratio ⇒ 退化空转")
            else:
                msgs.append("crown_mode=envelope（目标 %s / %.2f）" % (_form, ratio if ok_r else 0.0))
        else:
            msgs.append("crown_mode=legacy")
    # 冠形档案：打开却没写 crown_form ⇒ 空转（档案按 form 取名，form=none 无档案）
    try:
        cpr = preset.get("stem", {}).get("crown_profile")
        cpr = bool(cpr) if cpr is not None else None
    except Exception:
        cpr = None
    if cpr:
        _form2 = str(preset.get("stem", {}).get("crown_form") or "none")
        if _form2 in ("none", ""):
            bad = True
            msgs.append("crown_profile=True 但 crown_form=none ⇒ 无档案可套（空转）")
        else:
            msgs.append("crown_profile=True（%s 档案）" % _form2)
    if not msgs:
        return NA, "骨架整形族键缺失"
    return (FAIL if bad else PASS), "；".join(msgs)
