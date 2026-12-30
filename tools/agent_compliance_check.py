#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agent_compliance_check · agent 产出规范性门禁（docs/186）。

把「agent 漏参数 / 参数与调研卡不一致 / 叶花失控 / 缺事实卡与 taxonomy」变成可执行检查。

检查项：
  A 关键参数齐全（不能靠引擎默认兜底）
  B 与调研卡种子值组一致（数值容差）
  C 叶/花密度可控（leaf_max_stations / flower_density）
  D R5 事实卡存在
  E R7 taxonomy 节点存在
  F 调研卡有出处

用法：python3 tools/agent_compliance_check.py <preset>
退出码：0 全过 / 1 有 FAIL
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# A. 必须显式设置的参数（缺失会回退默认，导致形态失真）
REQUIRED_KEYS = [
    "stem.crown_height_ratio",
    "stem.branch_length_ratio",
    "stem.scale",
    "stem.tilt_deg",
    "stem.length_taper",
    "stem.branch_diameter_order_taper",
    "stem.start_ratio",
    "stem.leaf_max_stations",
    "stem.branch_order",
    "stem.count",
]


def load(path):
    p = Path(path)
    return json.load(io.open(p, encoding="utf-8")) if p.exists() else None


def get_preset_value(preset, dotted):
    sec, key = dotted.split(".", 1)
    return (preset.get(sec) or {}).get(key)


def find_research_card(preset_name, preset):
    """调研卡查找（唯一实现见 engine/phase_a/research_card.py：preset 名 → 物种 slug → 学名）。"""
    sys.path.insert(0, str(ROOT))
    from engine.phase_a.research_card import find_card
    return find_card(preset_name, preset)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("preset")
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)

    preset = load(ROOT / "presets" / (a.preset + ".json"))
    if not preset:
        print("✗ preset 不存在: %s" % a.preset)
        return 1

    fails, warns, rows = [], [], []
    _hvio = []          # 层级违规（结构化，供 --json / chain 用）

    def add(level, item, detail):
        # 只把 FAIL/WARN 计入计数；PASS 仅进 rows（此前 PASS 被误计入 warns）
        if level == "FAIL":
            fails.append("%s: %s" % (item, detail))
        elif level == "WARN":
            warns.append("%s: %s" % (item, detail))
        rows.append({"item": item, "level": level, "detail": detail})

    # A 关键参数齐全（层级图 can_override=false 的键由引擎/growth 自动解，preset 可省）
    try:
        sys.path.insert(0, str(ROOT))
        from engine.phase_a import hierarchy as _h
        _hmap = _h.load()["params"]
    except Exception:
        _hmap = {}
    auto_keys = [k for k in REQUIRED_KEYS
                 if _hmap.get(k, {}).get("can_override", True) is False]
    need_keys = [k for k in REQUIRED_KEYS if k not in auto_keys]
    missing = [k for k in need_keys if get_preset_value(preset, k) is None]
    if missing:
        add("FAIL", "A 关键参数", "缺 %d 个: %s" % (len(missing), ", ".join(missing)))
    else:
        add("PASS", "A 关键参数", "%d 键齐全（%d 键由引擎自动解）" % (len(need_keys), len(auto_keys)))

    # B 与调研卡一致
    card = find_research_card(a.preset, preset)
    if card is None:
        add("WARN", "B 调研卡", "未找到调研卡（跳过一致性检查）")
    else:
        card_d = load(card) or {}
        ranges = card_d.get("ranges") or {}
        checks = []
        # lwr
        want = ranges.get("leaf_lw_ratio")
        got = get_preset_value(preset, "leaf.length_width_ratio")
        if want and got is not None:
            mid = sum(want) / 2
            if not (0.8 * mid <= float(got) <= 1.2 * mid):
                checks.append("lwr %.2f ∉ [%.2f,%.2f] 中值%.2f" % (got, 0.8*mid, 1.2*mid, mid))
        # flower_density
        want_fd = card_d.get("flower_density_per_m")
        got_fd = preset.get("flower_density")
        if want_fd and got_fd is not None:
            if not (0.7 * want_fd <= float(got_fd) <= 1.3 * want_fd):
                checks.append("flower_density %.1f vs 卡 %.1f" % (got_fd, want_fd))
        # leaf ref
        want_lr = ranges.get("leaf_length_mm")
        got_lr = get_preset_value(preset, "leaf.ref_length_mm")
        if want_lr and got_lr is not None:
            mid = sum(want_lr) / 2
            if not (0.7 * mid <= float(got_lr) <= 1.3 * mid):
                checks.append("leaf_ref %.1f vs 卡中值 %.1f" % (got_lr, mid))
        if checks:
            add("FAIL", "B 调研卡一致", "; ".join(checks))
        else:
            add("PASS", "B 调研卡一致", "lwr/flower_density/leaf_ref 在容差内")

    # C 叶/花可控
    lms = get_preset_value(preset, "stem.leaf_max_stations")
    bo = get_preset_value(preset, "stem.branch_order")
    cnt = get_preset_value(preset, "stem.count")
    if lms is None:
        add("FAIL", "C 叶数可控", "leaf_max_stations 缺失（叶数失控风险）")
    elif bo and cnt and (int(lms) * int(cnt) ** max(int(bo) - 1, 0) > 20000):
        add("FAIL", "C 叶数可控", "leaf_max_stations×count^(order-1)=%d > 20000" % (lms * cnt ** max(bo-1, 0)))
    else:
        add("PASS", "C 叶数可控", "leaf_max_stations=%s branch_order=%s count=%s" % (lms, bo, cnt))
    fd = preset.get("flower_density")
    if fd is not None and float(fd) > 500:
        add("WARN", "C 花数", "flower_density=%.0f 偏高" % fd)

    # D R5 事实卡
    hint = preset.get("species_hint") or ""
    m = re.match(r"([A-Za-z]+)\s+([A-Za-z]+)", hint)
    fact_ok = False
    if m:
        slug = (m.group(1) + "_" + m.group(2)).lower()
        fact_ok = (ROOT / "data" / "species_facts" / (slug + ".json")).exists()
    if fact_ok:
        add("PASS", "D 事实卡", "存在")
    else:
        add("FAIL", "D 事实卡", "data/species_facts/ 无该物种（R5 未做）")

    # E R7 taxonomy（去学名作者后缀，用属+种匹配）
    tree = load(ROOT / "schemas" / "taxonomy" / "_tree.json") or {}
    mm = re.match(r"([A-Za-z]+)\s+([A-Za-z]+)", hint)
    binomial = ("%s %s" % (mm.group(1), mm.group(2))) if mm else hint
    if hint in tree or binomial in tree:
        add("PASS", "E taxonomy", "已入库（%s）" % (binomial if binomial in tree else hint))
    else:
        add("FAIL", "E taxonomy", "分类树无 %r（R7 未做）" % (binomial or hint))

    # F 出处
    if card:
        card_d = load(card) or {}
        if card_d.get("sources"):
            add("PASS", "F 出处", "%d 条" % len(card_d["sources"]))
        else:
            add("FAIL", "F 出处", "调研卡 sources 空")
    else:
        add("WARN", "F 出处", "无调研卡")

    # G 参数层级一致（层级图 schemas/_param_hierarchy.json）
    try:
        sys.path.insert(0, str(ROOT))
        from engine.phase_a import hierarchy
        # 找事实卡（用于 growth 方程比对 L0）
        _fc = None
        _slugs = []
        if hint:
            _mm = re.match(r"([A-Za-z]+)\s+([A-Za-z]+)", hint)
            if _mm:
                _slugs.append((_mm.group(1) + "_" + _mm.group(2)).lower())
        for _sp in _slugs:
            _fp = ROOT / "data" / "species_facts" / (_sp + ".json")
            if _fp.exists():
                _fc = load(_fp)
                break
        _age = (preset.get("age_class") or (preset.get("meta") or {}).get("age_class")
                or ((_fc or {}).get("meta") or {}).get("default_age_class") or "mature")
        hr = hierarchy.validate(preset, _fc, _age)
        _hvio.extend(hr["errors"])
        if hr["errors"]:
            _parts = []
            for v in hr["errors"]:
                _t = v["msg"]
                if v.get("evidence"):
                    _t += " 〔证据 %s〕" % v["evidence"]
                if v.get("action"):
                    _t += " ⇒ %s" % v["action"]
                _parts.append(_t)
            add("FAIL", "G 层级一致", " | ".join(_parts))
        elif hr["warnings"]:
            add("WARN", "G 层级一致", "%d 处人工覆盖信号：%s"
                % (len(hr["warnings"]), hr["warnings"][0]["msg"]))
        else:
            add("PASS", "G 层级一致", "无层级冲突")
    except Exception as e:
        add("WARN", "G 层级一致", "层级图不可用：%s" % e)

    print("══ agent 产出规范性：%s ══" % a.preset)
    for r in rows:
        print("  [%s] %-18s %s" % (r["level"], r["item"], r["detail"]))
    print("\n%s（FAIL %d / WARN %d）" % ("✗ 不合格" if fails else "✓ 通过", len(fails), len(warns)))

    if a.json:
        _out = {"rows": rows, "hierarchy_violations": _hvio}
        try:
            sys.path.insert(0, str(ROOT))
            from engine.phase_a import hierarchy as _hh
            _out["fix_cmd"] = _hh.fix_cmd(preset, a.preset)
        except Exception:
            _out["fix_cmd"] = ""
        Path(a.json).write_text(json.dumps(_out, ensure_ascii=False, indent=2))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
