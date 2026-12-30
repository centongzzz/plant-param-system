#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase A 验收探针（docs/179 §7 + docs/187 §6）：完整性 + 锚点回归 + 确定性 + **层级一致**。

四项验收（任一红 ⇒ Phase A 不过）：
  ① **完整性**：每档解出的 preset 键数 = 期望值、无空值；
  ② **锚点回归**：三档代表年龄处，宏观量（H/Db/Dt）与事实卡 anchors 的残差 ≤ 容差；
     若存在参考 preset，策略/常量键与之逐键相等；
  ③ **确定性**：同输入连解两次，序列化 JSON 的 SHA-256 一致；
  ④ **层级一致**（2026-11-11 新增）：preset 不得违反 schemas/_param_hierarchy.json
     （L0 只能来自 growth；L1 目标存在时 L2 派生值不许显式写）。

用法：
    python3 tools/phase_a_verify.py                      # 默认 ginkgo_biloba
    python3 tools/phase_a_verify.py --species pyrus_bretschneideri
    python3 tools/phase_a_verify.py --json out.json
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

STAGE_PRESET = {"sapling": "ginkgo_sapling_quad",
                "mature": "ginkgo_mature_quad",
                "ancient": "ginkgo_ancient_quad"}
MACRO_KEY = {"ref_length_mm", "diameter_base", "diameter_tip"}
STAGES = ("sapling", "mature", "ancient")


def _sha(preset: dict) -> str:
    return hashlib.sha256(
        json.dumps(preset, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def declared_keys(card: dict) -> set:
    """事实卡**声明**的键（constants + policies 的 stem/leaf 键）。

    完整性判据 = 这些键在 preset 里都在且非空（而不是写死 101 —— 新物种键数随卡走）。
    """
    out = set()
    const = card.get("constants") or {}
    for sec in ("stem", "leaf"):
        out |= {"%s.%s" % (sec, k) for k in (const.get(sec) or {})}
    for k in (card.get("policies") or {}):
        if "." in k:
            out.add(k)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--species", default="ginkgo_biloba")
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)

    from engine.phase_a import decompose
    from engine.phase_a.facts import load_fact_card
    from engine.phase_a import hierarchy

    species = a.species
    try:
        card = load_fact_card(species)
    except Exception as e:
        print("✗ 读不到事实卡 %s：%s" % (species, e))
        return 2
    tol = card.get("tolerance") or {"height": 0.05, "base_diameter": 0.05,
                                    "tip_diameter": 0.05}
    age_years = (card.get("meta") or {}).get("age_class_years") or {}
    decl = declared_keys(card)
    failures = []
    rows = []

    for stage in STAGES:
        inputs = {"species": species, "age_class": stage}
        preset, trace = decompose(inputs)
        stem, leaf = preset["stem"], preset["leaf"]
        macro = trace["macro"]

        # ① 完整性：事实卡声明的键都在 preset 里 + 无空值
        n_keys = len(stem) + len(leaf)
        empties = [k for k, v in {**stem, **leaf}.items() if v is None]
        missing = []
        for dk in sorted(decl):
            _sec, _k = dk.split(".", 1)
            _got = (stem if _sec == "stem" else leaf).get(_k)
            if _got is None:
                missing.append(dk)
        if missing or empties:
            failures.append("%s 完整性失败 keys=%d 缺声明键%s empty=%s"
                            % (stage, n_keys, missing[:6], empties[:6]))

        # ② 锚点回归 —— 宏观几何容差
        anchor = None
        for a_ in card.get("anchors") or []:
            if float(a_.get("age_years", -1)) == float(age_years.get(stage, -1)):
                anchor = a_
                break
        if anchor is None:
            failures.append("%s 找不到对应锚点（age=%s）" % (stage, age_years.get(stage)))
        else:
            macro_checks = [
                ("H", macro["H"], anchor["height_mm"], tol["height"]),
                ("D_base", macro["D_base"], anchor["base_diameter_mm"],
                 tol["base_diameter"]),
                ("D_tip", macro["D_tip"], anchor["tip_diameter_mm"],
                 tol["tip_diameter"]),
            ]
            for nm, got, exp, t in macro_checks:
                rel = abs(got - exp) / exp
                if rel > t:
                    failures.append("%s 宏观 %s 超差 got=%.2f exp=%.2f rel=%.3f"
                                    % (stage, nm, got, exp, rel))

        # ②b 策略/常量键：与参考 preset 逐键相等（参考不存在则跳过）
        _ref_name = ("%s_%s_quad" % (species, stage)) if species != "ginkgo_biloba" \
            else STAGE_PRESET.get(stage, "")
        ref_path = os.path.join(ROOT, "presets", _ref_name + ".json")
        ref = json.load(io.open(ref_path, encoding="utf-8")) \
            if os.path.exists(ref_path) else None
        if ref:
            exact_miss = []
            # L2 反解产物等 can_override=false 的键：solver 按层级纪律**不产出**
            #（由引擎在生成期解算）⇒ 参考 preset 里若有，不算不一致。
            _hmap = hierarchy.load().get("params") or {}
            for sec, got_d in (("stem", stem), ("leaf", leaf)):
                for k, ref_v in (ref.get(sec) or {}).items():
                    if k in MACRO_KEY:
                        continue
                    _hk = "%s.%s" % (sec, k)
                    if _hmap.get(_hk, {}).get("can_override", True) is False:
                        continue
                    got = got_d.get(k)
                    if got == ref_v:
                        continue
                    # ramp/step 插值有浮点差 ⇒ 数值用相对容差 1e-3
                    try:
                        if abs(float(got) - float(ref_v)) <= 1e-3 * max(abs(float(ref_v)), 1e-9):
                            continue
                    except (TypeError, ValueError):
                        pass
                    exact_miss.append("%s.%s got=%r exp=%r" % (sec, k, got, ref_v))
            if exact_miss:
                failures.append("%s 逐键不一致: %s" % (stage, "; ".join(exact_miss[:6])))

        # ③ 确定性：同输入再解一次
        preset2, _ = decompose(inputs)
        h1, h2 = _sha(preset), _sha(preset2)
        if h1 != h2:
            failures.append("%s 确定性失败 sha 不一致" % stage)

        # ④ 层级一致（docs/187）
        hr = hierarchy.validate(preset, card, stage)
        if hr["errors"]:
            failures.append("%s 层级冲突: %s"
                            % (stage, "; ".join(v["msg"] for v in hr["errors"])))

        rows.append((stage, n_keys,
                     "%.2f/%.2f/%.2f" % (macro["H"], macro["D_base"], macro["D_tip"]),
                     h1[:12], "ok" if not hr["errors"] else "✗"))

    print("Phase A 验收（docs/179 §7 · docs/187）  物种=%s" % species)
    print("-" * 76)
    print("%-9s %-6s %-26s %-14s %s" % ("档", "键数", "H/Db/Dt mm", "SHA-256", "层级"))
    for stage, n, mv, h, lv in rows:
        print("%-9s %-6d %-26s %-14s %s" % (stage, n, mv, h, lv))
    print("-" * 76)
    if failures:
        print("✗ 失败 %d 项:" % len(failures))
        for f in failures:
            print("  -", f)
    else:
        print("✓ 全部通过：完整性(%d 声明键) · 锚点回归 · 双跑 SHA-256 一致 · 层级无冲突"
              % len(decl))
    if a.json:
        io.open(a.json, "w", encoding="utf-8").write(json.dumps(
            {"species": species, "rows": rows, "failures": failures,
             "declared_keys": len(decl)}, ensure_ascii=False, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
