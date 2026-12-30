# -*- coding: utf-8 -*-
"""参数层级图（schemas/_param_hierarchy.json）的代码接口。

把「谁决定谁」变成可执行的约束：
  · level_of(key)     → 该参数的层级 L0–L5
  · can_override(key) → 该参数是否允许 preset 显式覆盖
  · validate(preset)  → 检查 preset 是否违反层级（返回 violations 列表）

依赖单向 L0→L5；反解只能 L1→L2。can_override=false 的参数（growth/反解产物）
不应出现在 preset 显式值里 —— 出现即「人工调参」的信号，供合规门禁拦。
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent.parent
_HIER = _ROOT / "schemas" / "_param_hierarchy.json"

_LEVEL_ORDER = ["L0", "L1", "L2", "L3", "L4", "L5"]


def load() -> dict:
    return json.load(io.open(_HIER, encoding="utf-8"))


def level_of(key: str) -> str | None:
    d = load()
    return (d["params"].get(key) or {}).get("level")


def can_override(key: str) -> bool:
    d = load()
    return bool((d["params"].get(key) or {}).get("can_override", True))


def edges() -> list:
    return load()["edges"]


def _growth_values(fact_card: dict, age_class: str) -> dict:
    """用事实卡 growth 方程重算 L0 值（与 solver 同源）。"""
    if not fact_card:
        return {}
    try:
        sys.path.insert(0, str(_ROOT))
        from engine.phase_a.growth import compute_macro
        anchors = sorted(fact_card.get("anchors") or [],
                         key=lambda a: float(a.get("age_years", 0)))
        if not anchors:
            return {}
        # age_class → 锚点档位（sapling=最幼 / mature=居中 / ancient=最老），数据驱动
        idx = {"sapling": 0, "young": 0, "mature": len(anchors) // 2,
               "middle": len(anchors) // 2, "ancient": len(anchors) - 1,
               "old": len(anchors) - 1}.get(age_class, len(anchors) // 2)
        age = float(anchors[idx].get("age_years", 50))
        m = compute_macro(fact_card, age)
        return {"stem.ref_length_mm": m["H"], "stem.diameter_base": m["D_base"] / m["H"],
                "stem.diameter_tip": m["D_tip"] / m["H"]}
    except Exception:
        return {}


def validate(preset: dict, fact_card: dict | None = None, age_class: str = "mature") -> dict:
    """检查 preset 是否违反层级。返回 {errors, warnings}。

      errors（真层级破坏）：
        inverse_solve 边：preset 同时显式写 L1 目标和 L2 派生值 ⇒ L2 值会被反解覆盖。
      warnings（人工调参信号）：
        can_override=false 的参数显式出现在 preset（solver 生成的 preset 也含 growth 键，
        故只警告，需由 phase_a_verify 锚点回归确认值一致）。
    """
    d = load()
    params = d["params"]
    errors, warnings = [], []
    preset_flat = {}

    # 把 preset 拍平为 stem.x / leaf.x
    for sec in ("stem", "leaf"):
        for k, v in (preset.get(sec) or {}).items():
            preset_flat["%s.%s" % (sec, k)] = v
    for k, v in preset.items():
        if isinstance(v, (int, float, str, bool)):
            preset_flat.setdefault(k, v)

    # 0) L0 参数与 growth 方程比对：一致=正常（solver 产物），不一致=手填覆盖 growth
    gvals = _growth_values(fact_card, age_class) if fact_card else {}
    for key, want in gvals.items():
        if key not in preset_flat:
            continue
        got = preset_flat[key]
        try:
            got_f = float(got)
        except (TypeError, ValueError):
            continue
        rel = abs(got_f - want) / max(abs(want), 1e-9)
        if rel > 0.02:
            errors.append({
                "kind": "growth_override",
                "key": key,
                "evidence": "data/species_facts/<slug>.json :: growth",
                "action": "改事实卡的 growth 系数或树龄（--age-class），不要在 preset 里手填该键",
                "fix_scope": "fact_card",
                "msg": "%s = %s 与 growth 方程算出的 %.6g 差 %.1f%% —— 疑似手填覆盖生长量"
                       % (key, got, want, rel * 100),
            })

    # 1) 不可覆盖参数被显式写了（warning：solver 也写 growth 键，需锚点回归确认）
    for key, meta in params.items():
        if not meta.get("can_override", True) and key in preset_flat:
            if key in gvals:
                continue  # 已由 growth 比对处理
            warnings.append({
                "kind": "cannot_override",
                "key": key,
                "level": meta["level"],
                "msg": "%s 是 %s 产物（%s），preset 显式写了 —— 若是手填覆盖 growth/反解即「人工调参」，应删"
                       % (key, meta["level"], meta["source"]),
            })

    # 2) inverse_solve 边的 L2 显式值会被 L1 反解覆盖（error：真层级破坏）
    for e in d["edges"]:
        if e["kind"] == "inverse_solve" and e["from"] in preset_flat and e["to"] in preset_flat:
            errors.append({
                "kind": "inverse_solve_conflict",
                "from": e["from"], "to": e["to"],
                "evidence": e.get("evidence", ""),
                "action": "删掉 preset 里的 %s（它由 L1 目标 %s 自动反解，写了也会被覆盖）"
                          % (e["to"], e["from"]),
                "fix_scope": "preset",
                "msg": "preset 同时写了 L1 目标 %s 和 L2 派生 %s；%s 会被 %s 反解覆盖"
                       % (e["from"], e["to"], e["to"], e["from"]),
            })
    return {"errors": errors, "warnings": warnings}


def topo_params() -> list:
    """按 L0→L5 排序后的参数列表（solver 按层求解用）。"""
    d = load()
    return sorted(d["params"].items(),
                  key=lambda kv: _LEVEL_ORDER.index(kv[1]["level"]))


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("preset", nargs="?")
    a = ap.parse_args()
    if a.preset:
        import sys
        sys.path.insert(0, str(_ROOT))
        p = json.load(io.open(_ROOT / "presets" / (a.preset + ".json"), encoding="utf-8"))
        r = validate(p)
        print("══ 层级校验：%s ══" % a.preset)
        for v in r["errors"]:
            print("  ✗ ERROR [%s] %s" % (v["kind"], v["msg"]))
        for v in r["warnings"]:
            print("  ⚠ WARN  [%s] %s" % (v["kind"], v["msg"]))
        if not r["errors"] and not r["warnings"]:
            print("  ✓ 无层级冲突")
        else:
            print("  %d error / %d warning" % (len(r["errors"]), len(r["warnings"])))
    else:
        d = load()
        print("参数 %d · 边 %d" % (len(d["params"]), len(d["edges"])))
        for lv in _LEVEL_ORDER:
            ks = [k for k, m in d["params"].items() if m["level"] == lv]
            print("  %s(%d): %s" % (lv, len(ks), ", ".join(ks)))


def fix_cmd(preset: dict, preset_name: str = "") -> str:
    """生成「重出 preset」的命令（Phase A solver），供 chain 的 next_cmd 用。"""
    from engine.phase_a.research_card import species_slug
    slug = species_slug(preset)
    if not slug:
        return ""
    age = (preset.get("age_class") or "mature")
    out = "presets/%s.json" % (preset_name or slug)
    return ("python3 tools/plant_preset_solve.py --species %s --age-class %s --out %s"
            % (slug, age, out))
