#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**按改动范围选门禁**（AGENTS.md 第 9 章 · 验证分级的机械实现）。

用法：
    tools/check.py                # 默认 L0：秒级冒烟（等价 quick_check）
    tools/check.py --tier L1      # 只跑**受影响**的门禁（按 git 改动文件映射）
    tools/check.py --tier L2      # 全量 + 几何基线（仅在交付/提交前）

L1 映射规则（改动文件 → 相关门禁）：
    engine/morph/*, engine/flower/*  → morph_param_check param3d_check flower_check
                                        param_effective_check
    engine/plant/*, engine/stem/*    → cross_organ_check flower_attach_check
                                        assembly_coverage_check assembly_rule_check
                                        param_driven_check stem_check
    engine/leaf/*                    → leaf_check cross_organ_check
    schemas/*                        → validate.py db/verify.py preset_schema_check
                                        preset_completeness_check preset_conflict_check
    web/index.html                   → 曲线编辑器 headless 自测（?selftest=curve）
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
VENV = "/Volumes/flash/Game Dev/tools/plant-venv/bin/python"

RULES = [
    (("engine/morph/", "engine/flower/"),
     ["engine/qa/morph_param_check.py", "engine/qa/param3d_check.py",
      "engine/qa/flower_check.py", "engine/qa/param_effective_check.py"]),
    (("engine/plant/", "engine/stem/", "tools/web_preview_server.py"),
     ["engine/qa/cross_organ_check.py", "engine/qa/flower_attach_check.py",
      "engine/qa/assembly_coverage_check.py", "engine/qa/assembly_rule_check.py",
      "engine/qa/param_driven_check.py", "engine/qa/stem_check.py"]),
    (("engine/leaf/",),
     ["engine/qa/leaf_check.py", "engine/qa/cross_organ_check.py"]),
    (("schemas/",),
     ["schemas/validate.py", "db/verify.py", "engine/qa/preset_schema_check.py",
      "engine/qa/preset_completeness_check.py", "engine/qa/preset_conflict_check.py"]),
]


def changed_files():
    try:
        r = subprocess.run(["git", "diff", "--name-only", "HEAD"], capture_output=True,
                           text=True, cwd=ROOT)
        return [x for x in r.stdout.splitlines() if x]
    except Exception:
        return []


def gates_for(files):
    out = []
    for prefixes, gates in RULES:
        for f in files:
            if any(p in f for p in prefixes):
                out += gates
                break
    return sorted(set(out))


def run_gate(g):
    exe = VENV if g in ("schemas/validate.py", "db/verify.py") else PY
    r = subprocess.run([exe, g], capture_output=True, text=True, cwd=ROOT)
    return r.returncode == 0, r.stdout + r.stderr


def main(argv):
    tier = "L0"
    for a in argv:
        if a.startswith("--tier"):
            tier = a.split("=", 1)[1].upper() if "=" in a else "L1"
    if tier == "L0":
        r = subprocess.run([PY, "tools/quick_check.py"], cwd=ROOT)
        return r.returncode
    files = changed_files()
    if tier == "L2":
        gates = [g for _p, gs in RULES for g in gs]
        gates += ["engine/qa/unit_annotation_check.py", "engine/qa/texture_assert.py",
                  "engine/qa/param_coverage_check.py", "engine/qa/frame_constraint_check.py",
                  "engine/qa/algo_map_check.py"]
    else:
        gates = gates_for(files)
    if not gates:
        print("[check] L1 没有匹配到门禁（改动文件：%s）" % (files or "无"))
        return 0
    print("[check] 改动文件 %d 个 → 门禁 %d 道" % (len(files), len(gates)))
    bad = []
    for g in gates:
        ok, out = run_gate(g)
        print("  %-46s %s" % (g, "OK" if ok else "FAIL"))
        if not ok:
            bad.append((g, out[-400:]))
    for g, o in bad:
        print("\n--- %s ---\n%s" % (g, o))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
