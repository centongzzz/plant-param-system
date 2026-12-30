"""species_ranges · 物种真值区间与基线常量公共读取（M1/M2 共用）

单一事实源优先级：
  1. 调研卡 presets/_research/<slug>.json 的 ranges；
  2. 退回 schemas/_species_shape_ranges.json#species；
  3. 都无 ⇒ source=none（验收标 no_reference，不判 pass）。

基线常量（k_crown / 成本 / 叶密度）读 schemas/_scale_baselines.json。
本模块只读，不改 preset、不构建网格。
"""
from __future__ import annotations

import glob
import io
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PRESET_DIR = os.path.join(ROOT, "presets")
CARD_DIR = os.path.join(PRESET_DIR, "_research")
RANGES_TABLE = os.path.join(ROOT, "schemas", "_species_shape_ranges.json")
BASELINE_TABLE = os.path.join(ROOT, "schemas", "_scale_baselines.json")

_VAR_RE = re.compile(
    r"_(quad_low|quad|low|lowpoly|mesh|v\d+|s\d+|bloom|web|ref|spindle|env|"
    r"alt\d*|spur|check|final_\d+|lite|small\d*|ancient|mature|sapling|"
    r"autumn|flat\d*|natural|slim|thick|wide|lean|purple|fruit|compact\w*|"
    r"dove|pinkflower|lutea|v2_low|alba_\w+)$")

# shape_ranges habit → 基线表 woodiness 分组
_HABIT_TO_WOODY = {
    "herb": "herbaceous", "geophyte": "herbaceous", "herbaceous": "herbaceous",
    "shrub": "woody", "tree": "woody", "woody": "woody", "semi_woody": "semi_woody",
    "culm": "culm", "bamboo": "culm",
}

_cache = {}


def _load_json(path):
    try:
        return json.load(io.open(path, encoding="utf-8"))
    except Exception:
        return None


def _cards():
    if "cards" not in _cache:
        cards = {}
        for f in sorted(glob.glob(os.path.join(CARD_DIR, "*.json"))):
            slug = os.path.basename(f)[:-5]
            d = _load_json(f)
            if d is not None:
                cards[slug] = d
        _cache["cards"] = cards
    return _cache["cards"]


def _ranges_table():
    if "ranges" not in _cache:
        d = _load_json(RANGES_TABLE) or {}
        _cache["ranges"] = d.get("species") or {}
    return _cache["ranges"]


def _baseline():
    if "baseline" not in _cache:
        _cache["baseline"] = _load_json(BASELINE_TABLE) or {}
    return _cache["baseline"]


def _strip_variant(name):
    return _VAR_RE.sub("", name)


def find_card(name, hint=None):
    """返回 (slug, card)；按 slug 精确 → 剥变体后缀 → 学名属种词干。"""
    cards = _cards()
    if name in cards:
        return name, cards[name]
    base = _strip_variant(name)
    if base in cards:
        return base, cards[base]
    terms = [w for w in re.split(r"[^a-zA-Z]+", str(hint or "")) if len(w) > 3]
    for slug, c in cards.items():
        sci = str(c.get("sci") or "").lower()
        if terms and all(t.lower() in sci for t in terms[:2]):
            return slug, c
    return None, None


def _table_entry(name):
    table = _ranges_table()
    if name in table:
        return table[name]
    base = _strip_variant(name)
    if base in table:
        return table[base]
    # 前缀包含（clivia_lutea → clivia）
    for key, entry in table.items():
        if name.startswith(key) or base.startswith(key):
            return entry
    return None


def load_reference(name, preset_data=None):
    """汇总某 preset 的真值区间来源。

    返回：{source, card_slug, ranges, habit, family, has_reference}
    """
    preset_data = preset_data or {}
    hint = preset_data.get("species_hint")
    family = preset_data.get("family")
    card_slug, card = find_card(name, hint)

    ranges, habit, source = {}, None, "none"
    if card and isinstance(card.get("ranges"), dict):
        ranges = dict(card["ranges"])
        habit = card.get("habit")
        source = "card"
    else:
        entry = _table_entry(name)
        if entry and isinstance(entry.get("ranges"), dict):
            ranges = dict(entry["ranges"])
            habit = entry.get("habit")
            source = "ranges_table"

    if not habit:
        habit = preset_data.get("woodiness") or (preset_data.get("stem") or {}).get("woodiness")
    if not family:
        family = card.get("family") if card else None

    return {
        "source": source,
        "card_slug": card_slug,
        "ranges": ranges,
        "habit": habit,
        "family": family,
        "has_reference": bool(ranges),
    }


def k_crown(habit):
    """株高放大系数 = 实测高 / (ref × axis)；缺省 1.0，样本来自基线表。"""
    bl = _baseline()
    hr = bl.get("height_ratio") or {}
    samples = hr.get("samples") or []
    woody = _HABIT_TO_WOODY.get(str(habit or "").lower())
    for s in samples:
        if _HABIT_TO_WOODY.get(str(s.get("habit") or "").lower()) == woody:
            return float(s["k_crown"])
    defaults = hr.get("defaults") or {}
    return float(defaults.get(woody, 1.0))


def judge(actual, lo, hi, warn_frac=0.15):
    """区间判定。返回 {verdict, dev_pct, actual, expected:[lo,hi]}。

    pass  ∈ [lo,hi]；warn 贴边或偏差 ≤warn_frac；FAIL 越界；
    区间缺失返回 no_reference。
    """
    if actual is None or lo is None or hi is None:
        return {"verdict": "no_reference", "actual": actual,
                "expected": [lo, hi], "dev_pct": None}
    actual = float(actual)
    lo, hi = float(lo), float(hi)
    if lo <= actual <= hi:
        verdict = "pass"
        dev = 0.0
    else:
        mid = (lo + hi) / 2.0
        dev = (actual - mid) / mid if mid else 0.0
        band = hi - lo
        edge = lo if actual < lo else hi
        rel = abs(actual - edge) / band if band > 0 else abs(dev)
        verdict = "warn" if rel <= warn_frac else "FAIL"
    return {"verdict": verdict, "actual": round(actual, 3),
            "expected": [lo, hi], "dev_pct": round(dev * 100, 1)}


def range_get(ref, key):
    """从参考区间取 [lo,hi]；缺失返回 (None, None)。"""
    r = (ref or {}).get("ranges") or {}
    v = r.get(key)
    if isinstance(v, list) and len(v) == 2:
        return v[0], v[1]
    return None, None
