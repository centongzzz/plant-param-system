#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**参数 → 门禁 覆盖门禁**（docs/170 §4 的可执行化）。

背景（docs/170）
    全项目**没有任何地方**登记「参数键 → 覆盖它的门禁 + 判据行号」。
    ⇒ 「引擎能读」被误当成「有人管」：今天新增的 36 个键引擎落点 36/36，
    门禁覆盖 **0/36**（docs/170 §1 表）。

本脚本做四件事（纯静态、零几何、秒级）
    R1 登记有效   —— map 里每个 gate 文件必须存在，且该文件确实含该键名
    R2 债不增长   —— 实际「已登记 ∧ 引擎已读 ∧ 无门禁覆盖」的键数
                     **不得大于** `baseline.uncovered_count`
    R3 新键必登记 —— schema 里有、但既不在 map、也不在 declared_dead、
                     也不在 baseline.uncovered 的键（= 新增键）⇒ FAIL
    R4 门禁自检   —— 对每个登记的 gate 文件确认含该键（与 R1 同机制）+ 统计

用法
    python3 engine/qa/param_gate_coverage_check.py            # 校验
    python3 engine/qa/param_gate_coverage_check.py --regen    # 重生成注册表
    python3 engine/qa/param_gate_coverage_check.py --json     # 机器可读输出

退出码：0 = 通过；1 = 有 FAIL；2 = 用法错误。
"""
from __future__ import annotations

import glob
import io
import json
import os
import re
import sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCHEMA_DIR = os.path.join(ROOT, "schemas")
QA_DIR = os.path.join(ROOT, "engine", "qa")
MAP_PATH = os.path.join(SCHEMA_DIR, "_param_gate_map.json")
SELF = os.path.basename(__file__)

# ── 判定口径（与 docs/170 §4 一致，写在这里以便复核）────────────
# 登记：schemas/*.schema.json 的 **属性块**里的键名（project canonical：
#       engine/qa/preset_schema_check.py::flat_owner(load_blocks())）
# 引擎已读：engine/**.py（**不含** engine/qa）+ tools/web_preview_server.py
#       里出现 `.键名`（属性访问）或 `"键名"`（字面量）
# 门禁覆盖：engine/qa/*.py 里出现 `.键名` 或 `"键名"`
#   （**不含本文件自己** ⇒ 避免自证覆盖）
_STR_LIT = re.compile(r"""["']([^"'\n]{1,120})["']""")
_ATTR = re.compile(r"\.([A-Za-z_][A-Za-z0-9_]*)")
_RULE_TOKEN = re.compile(r"\b(G\d{1,2}[a-z]?|INV-\d{1,2}|A-\d{2}(?:-[A-Z0-9]+)*|R\d{1,2}|T-\d{1,2})\b")

# 未实现器官的 schema（引擎没有对应器官生成器 ⇒ 键属结构性死键）
UNIMPL_ORGANS = ("root", "fruit", "seed", "stamen", "anther", "filament",
                 "carpel", "ovary", "style", "stigma", "receptacle",
                 "pedicel", "corolla_tube", "tendril", "thorn", "bulb",
                 "corm", "tuber", "rhizome")
# 元数据 schema（档案描述用，不进几何）
META_SCHEMAS = ("species", "organ_profile", "parameter_library")


# ── 基础扫描 ────────────────────────────────────────────────────
def _read(path: str) -> str:
    try:
        return io.open(path, encoding="utf-8", errors="ignore").read()
    except Exception:
        return ""


def _tokens(text: str):
    """返回 (字符串字面量集合, 属性名集合)。"""
    lits = set(_STR_LIT.findall(text))
    attrs = set(_ATTR.findall(text))
    return lits, attrs


def schema_keys():
    """已登记的 schema 键 → {键: 登记它的 schema 文件集合}。"""
    sys.path.insert(0, ROOT)
    from engine.qa.preset_schema_check import load_blocks, flat_owner
    owner = flat_owner(load_blocks())
    files = {}
    for path in sorted(glob.glob(os.path.join(SCHEMA_DIR, "*.schema.json"))):
        base = os.path.basename(path)
        try:
            doc = json.load(open(path, encoding="utf-8"))
        except Exception:
            continue
        for block, bs in (doc.get("properties") or {}).items():
            if isinstance(bs, dict) and isinstance(bs.get("properties"), dict):
                for k in bs["properties"]:
                    files.setdefault(k, set()).add(base)
    return {k: files.get(k, set()) for k in owner}


def engine_files():
    """引擎源文件（不含 engine/qa）+ preset 加载层。"""
    out = []
    for path in sorted(glob.glob(os.path.join(ROOT, "engine", "**", "*.py"),
                                 recursive=True)):
        rel = os.path.relpath(path, ROOT)
        if rel.startswith("engine" + os.sep + "qa" + os.sep):
            continue
        if os.sep + "__pycache__" + os.sep in path:
            continue
        out.append(path)
    loader = os.path.join(ROOT, "tools", "web_preview_server.py")
    if os.path.exists(loader):
        out.append(loader)
    return out


def gate_files():
    """门禁脚本（engine/qa/*.py），**不含本文件自己**。"""
    out = []
    for path in sorted(glob.glob(os.path.join(QA_DIR, "*.py"))):
        if os.path.basename(path) == SELF:
            continue
        if os.path.basename(path) == "__init__.py":
            continue
        out.append(path)
    return out


def _key_lines(path: str, keys):
    """{键: 首次出现行号}（字符串字面量或属性访问皆算）。"""
    try:
        lines = io.open(path, encoding="utf-8", errors="ignore").read().splitlines()
    except Exception:
        return {}
    found = {}
    for i, line in enumerate(lines, 1):
        for k in keys:
            if k in found:
                continue
            if re.search(r"[\"']%s[\"']" % re.escape(k), line) or \
               re.search(r"\.\s*%s\b" % re.escape(k), line):
                found[k] = i
    return found


def scan():
    """一次扫描产出全部事实：{registered, wired, covered, gate_lines}。"""
    reg = schema_keys()
    keys = set(reg)
    wired = set()
    for path in engine_files():
        lits, attrs = _tokens(_read(path))
        wired |= (lits & keys)
        wired |= (attrs & keys)
    covered = {}
    gate_lines = {}
    for path in gate_files():
        name = os.path.basename(path)
        lits, attrs = _tokens(_read(path))
        hit = (lits & keys) | (attrs & keys)
        for k in hit:
            covered.setdefault(k, []).append(name)
        gate_lines[name] = _key_lines(path, hit)
    return reg, wired, covered, gate_lines


def uncovered_keys(reg, wired, covered):
    """覆盖债 = 已登记 ∧ 引擎已读 ∧ 无门禁覆盖。"""
    return sorted(k for k in reg if k in wired and k not in covered)


# ── 注册表生成 ──────────────────────────────────────────────────
def _rule_token(lines, line_no):
    """在该行附近找一个判据编号（G12 / INV-07 / A-08-2 …）。"""
    lo = max(0, line_no - 31)
    for i in range(line_no - 1, lo - 1, -1):
        m = _RULE_TOKEN.search(lines[i])
        if m:
            return m.group(1)
    return ""


def build_map(reg, wired, covered, gate_lines):
    """构造 map / baseline / declared_dead 三段。"""
    gate_paths = {os.path.basename(p): p for p in gate_files()}
    lines_cache = {}
    m = {}
    for k in sorted(covered):
        gates = sorted(set(covered[k]))
        primary = gates[0]
        p = gate_paths.get(primary)
        ln = (gate_lines.get(primary) or {}).get(k)
        rule = ""
        if p and ln:
            if p not in lines_cache:
                lines_cache[p] = io.open(p, encoding="utf-8",
                                        errors="ignore").read().splitlines()
            if 1 <= ln <= len(lines_cache[p]):
                rule = _rule_token(lines_cache[p], ln)
        entry = {"gates": gates}
        if rule:
            entry["rule"] = rule
        if ln:
            entry["line"] = int(ln)
        m[k] = entry
    unc = uncovered_keys(reg, wired, covered)
    dead = sorted(k for k in reg if k not in wired)
    declared = {}
    for k in dead:
        files = sorted(reg.get(k) or [])
        stems = {f.split(".")[0] for f in files}
        if stems and stems <= set(UNIMPL_ORGANS):
            why = "未实现器官（%s）：引擎无对应器官生成器" % "、".join(sorted(stems))
        elif stems and stems <= set(META_SCHEMAS):
            why = "元数据（%s）：档案描述用，不进几何" % "、".join(sorted(stems))
        else:
            why = "待接线：引擎未消费（登记于 %s）" % ("、".join(files) or "?")
        declared[k] = why
    return {
        "version": "1.0",
        "_method": {
            "registered": "schemas/*.schema.json 属性块键名（flat_owner(load_blocks())）",
            "wired": "engine/**.py（不含 engine/qa）+ tools/web_preview_server.py "
                     "里出现 .键名 或 \"键名\"",
            "covered": "engine/qa/*.py（不含 param_gate_coverage_check.py 自己）"
                       "里出现 .键名 或 \"键名\"",
            "uncovered": "registered ∧ wired ∧ ¬covered（覆盖债）",
            "regen": "python3 engine/qa/param_gate_coverage_check.py --regen",
        },
        "baseline": {
            "uncovered": unc,
            "registered": len(reg),
            "wired": len(wired),
            "uncovered_count": len(unc),
            "generated_at": date.today().isoformat(),
        },
        "map": m,
        "declared_dead": declared,
    }


def regen():
    reg, wired, covered, gate_lines = scan()
    data = build_map(reg, wired, covered, gate_lines)
    with open(MAP_PATH, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2, sort_keys=False)
        fh.write("\n")
    print("已重生成 %s：登记 %d · 已读 %d · 有覆盖 %d · 覆盖债 %d · 死键 %d"
          % (os.path.relpath(MAP_PATH, ROOT), len(reg), len(wired),
             len(data["map"]), data["baseline"]["uncovered_count"],
             len(data["declared_dead"])))
    return data


# ── 校验（核心，可注入假数据以便自检）──────────────────────────
def evaluate(map_data, registered, uncovered_now, gate_content):
    """返回 (failures, stats)。

    registered       —— 已登记键集合
    uncovered_now    —— 当前覆盖债键列表
    gate_content     —— {gate 文件名: 该文件含有的键集合}（用于 R1/R4 复核）
    """
    fails = []
    m = map_data.get("map") or {}
    declared = map_data.get("declared_dead") or {}
    baseline = map_data.get("baseline") or {}
    base_unc = set(baseline.get("uncovered") or [])
    base_count = baseline.get("uncovered_count")
    if not isinstance(base_count, int):
        base_count = len(base_unc)

    # R1 登记有效
    bad_entries = []
    for k, entry in m.items():
        gates = (entry or {}).get("gates") or []
        if not gates:
            bad_entries.append((k, "无 gates"))
            continue
        for g in gates:
            if g not in gate_content:
                bad_entries.append((k, "gate 文件不存在: %s" % g))
            elif k not in gate_content[g]:
                bad_entries.append((k, "gate 文件 %s 不含该键" % g))
    for k, why in bad_entries:
        fails.append(("R1", k, why))

    # R2 债不增长
    if len(uncovered_now) > base_count:
        new = [k for k in uncovered_now if k not in base_unc]
        fails.append(("R2", "覆盖债 %d > 基线 %d" % (len(uncovered_now), base_count),
                      "新增无门禁键：%s" % ("、".join(new[:12]) or "（集合构成变化）")))

    # R3 新键必登记
    for k in sorted(registered):
        if k in m or k in declared or k in base_unc:
            continue
        fails.append(("R3", k, "新增键未登记门禁，也未声明豁免（declared_dead）"))

    # R4 门禁自检（统计 + 与 R1 同机制的逐条复核）
    verified = 0
    for k, entry in m.items():
        for g in ((entry or {}).get("gates") or []):
            if g in gate_content and k in gate_content[g]:
                verified += 1
    stats = {"registered": len(registered), "mapped": len(m),
             "declared_dead": len(declared),
             "uncovered_now": len(uncovered_now), "baseline_count": base_count,
             "gate_files": len(gate_content), "pairs_verified": verified}
    return fails, stats


def self_test(reg=None, uncovered_now=None, gate_content=None):
    """真反例自检：造假的 map / 假的 schema，断言检查器会报错。"""
    reg = reg if reg is not None else {"k_ok": 1}
    uncovered_now = uncovered_now if uncovered_now is not None else []
    gate_content = gate_content if gate_content is not None else {}
    out = []

    good = {"version": "1.0",
            "baseline": {"uncovered": [], "uncovered_count": 0},
            "map": {"k_ok": {"gates": ["shape_selfcheck.py"]}},
            "declared_dead": {}}
    gc = {"shape_selfcheck.py": {"k_ok"}}
    fails, _ = evaluate(good, reg, uncovered_now, gc)
    ok = not fails
    out.append({"case": "clean", "ok": ok,
                "msg": ("合规注册表不误报 ✓ 登记有效 + 债为 0" % ()) if ok
                else ("合规注册表**误报** ✗ %s" % fails)})

    # R1：登记了不存在的 gate 文件
    bad = json.loads(json.dumps(good))
    bad["map"]["k_ok"]["gates"] = ["no_such_gate.py"]
    fails, _ = evaluate(bad, reg, uncovered_now, gc)
    out.append({"case": "R1", "ok": any(f[0] == "R1" for f in fails),
                "msg": "反例可检出 ✓ gate 文件不存在"
                if any(f[0] == "R1" for f in fails)
                else "反例**未被检出** ✗"})

    # R1：gate 文件存在但不含该键
    gc_bad = {"shape_selfcheck.py": {"other_key"}}
    fails, _ = evaluate(good, reg, uncovered_now, gc_bad)
    out.append({"case": "R1", "ok": any(f[0] == "R1" for f in fails),
                "msg": "反例可检出 ✓ gate 文件存在但不含该键"
                if any(f[0] == "R1" for f in fails)
                else "反例**未被检出** ✗"})

    # R2：覆盖债超过基线
    bad = json.loads(json.dumps(good))
    bad["baseline"]["uncovered_count"] = 0
    fails, _ = evaluate(bad, reg, ["new_debt_key"], gc)
    out.append({"case": "R2", "ok": any(f[0] == "R2" for f in fails),
                "msg": "反例可检出 ✓ 覆盖债 1 > 基线 0"
                if any(f[0] == "R2" for f in fails)
                else "反例**未被检出** ✗"})

    # R3：新增键既不在 map 也不在 declared_dead / baseline
    bad = json.loads(json.dumps(good))
    fails, _ = evaluate(bad, {"k_ok": 1, "brand_new_key": 1}, [], gc)
    out.append({"case": "R3", "ok": any(f[0] == "R3" for f in fails),
                "msg": "反例可检出 ✓ brand_new_key 未登记"
                if any(f[0] == "R3" for f in fails)
                else "反例**未被检出** ✗"})
    return out


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--regen" in argv:
        regen()
        return 0
    if not os.path.exists(MAP_PATH):
        print("缺少注册表 %s ⇒ 先跑 --regen 生成" % os.path.relpath(MAP_PATH, ROOT))
        return 1
    with open(MAP_PATH, encoding="utf-8") as fh:
        map_data = json.load(fh)
    reg, wired, covered, gate_lines = scan()
    unc = uncovered_keys(reg, wired, covered)
    gate_content = {}
    for path in gate_files():
        lits, attrs = _tokens(_read(path))
        gate_content[os.path.basename(path)] = lits | attrs
    fails, stats = evaluate(map_data, set(reg), unc, gate_content)
    st = self_test()
    bad_st = [x for x in st if not x["ok"]]

    print("=" * 78)
    print("参数 → 门禁 覆盖门禁（docs/170 §4）")
    print("=" * 78)
    print("  注册表：%s（generated %s）"
          % (os.path.relpath(MAP_PATH, ROOT),
             (map_data.get("baseline") or {}).get("generated_at", "?")))
    print("  已登记 %d · 引擎已读 %d · 有门禁覆盖 %d · 登记 map %d 条 · "
          "declared_dead %d 条"
          % (stats["registered"], len(wired), len(covered), stats["mapped"],
             stats["declared_dead"]))
    cov_rate = (100.0 * len(covered) / max(len(reg), 1))
    print("  覆盖债：当前 %d · 基线 %d · 覆盖率 %.1f%% · 门禁文件 %d · "
          "登记-命中对 %d"
          % (stats["uncovered_now"], stats["baseline_count"], cov_rate,
             stats["gate_files"], stats["pairs_verified"]))
    for x in st:
        print("  [%s] 自检 %-4s %s" % ("✓" if x["ok"] else "✗", x["case"], x["msg"]))
    if fails:
        print("-" * 78)
        for rule, k, why in fails[:40]:
            print("  [✗] %-3s %-28s %s" % (rule, k, why))
        if len(fails) > 40:
            print("  … 另有 %d 条" % (len(fails) - 40))
    print("-" * 78)
    print("  失败 %d · 自检失败 %d" % (len(fails), len(bad_st)))
    if "--json" in argv:
        print(json.dumps({"fails": [{"rule": r, "key": k, "why": w}
                                     for r, k, w in fails],
                          "stats": stats}, ensure_ascii=False))
    if fails or bad_st:
        print("\n结果: 失败 ❌")
        return 1
    print("\n结果: 通过 ✅ 每个参数键都有门禁归属，覆盖债未增长")
    return 0


if __name__ == "__main__":
    sys.exit(main())
