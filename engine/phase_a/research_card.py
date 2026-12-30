# -*- coding: utf-8 -*-
"""调研卡查找（**唯一实现**）：preset 名 → 物种 slug → 学名匹配。

调研卡是**按物种**写的（`presets/_research/<slug>.json`），但 preset 名常带
后缀（`_quad` / `_low` / 树龄档如 `_sapling`）⇒ 只按 preset 名找会漏，
导致 Phase B 永远卡在「缺调研卡」。

工具：`tools/plant_chain.py`（A 步）与 `tools/agent_compliance_check.py`（B 项）共用本模块，
避免两处查找逻辑漂移。
"""
from __future__ import annotations

import glob
import io
import json
import os
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent.parent
CARDS_DIR = _ROOT / "presets" / "_research"


def _load(path):
    try:
        return json.load(io.open(path, encoding="utf-8"))
    except Exception:
        return None


def species_slug(preset: dict) -> str:
    """从 preset 取物种 slug（genus_species，小写）。"""
    hint = (preset.get("species_hint") or "").strip()
    m = re.match(r"([A-Za-z]+)\s+([A-Za-z]+)", hint)
    if m:
        return (m.group(1) + "_" + m.group(2)).lower()
    sp = (preset.get("species") or "").strip()
    m = re.match(r"([A-Za-z]+)\s+([A-Za-z]+)", sp)
    if m:
        return (m.group(1) + "_" + m.group(2)).lower()
    return ""


def find_card(preset_name: str, preset: dict | None = None):
    """→ 调研卡路径（Path）或 None。查找顺序见模块 docstring。"""
    preset = preset or {}
    # 1) preset 同名
    cand = CARDS_DIR / (preset_name + ".json")
    if cand.exists():
        return cand
    # 2) 物种 slug（含 _quad 后缀变体）
    slug = species_slug(preset)
    if slug:
        for name in (slug, slug + "_quad"):
            cand = CARDS_DIR / (name + ".json")
            if cand.exists():
                return cand
    # 3) 扫描全部卡，按学名前两词匹配
    hint = (preset.get("species_hint") or "").strip()
    if hint:
        want = hint.split()[0:2]
        for f in sorted(glob.glob(str(CARDS_DIR / "*.json"))):
            if os.path.basename(f).startswith("._"):
                continue
            d = _load(f) or {}
            sci = (d.get("sci") or "").strip()
            if sci and sci.split()[0:2] == want:
                return Path(f)
    return None


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("用法：python3 engine/phase_a/research_card.py <preset>")
        raise SystemExit(1)
    _p = _load(_ROOT / "presets" / (sys.argv[1] + ".json")) or {}
    _c = find_card(sys.argv[1], _p)
    print(_c if _c else "（未找到调研卡）")

_FAMILY_RE = re.compile(r"\b([A-Z][a-z]+aceae)\b")


def family_of(card: dict) -> str:
    """调研卡里的**拉丁科名**（从 family 字段抽）。

    为什么需要（2026-11-11 芒果实战）：卡里的 family 常带中文与分类注记，
    例如 `"Anacardiaceae 漆树科（APG IV：Sapindales 无患子目）"`。
    直接拿整串去查科配方必然落空 ⇒ 脚手架退回最小骨架（结构键全缺 ⇒ 完备性闸必红）。
    ⇒ **抽取口径只有这一处**（research_lint 也有同款实现，此处为共享源）。

    返回空串表示卡里没有拉丁科名（调用方应显式报错，不许猜）。
    """
    fam = str((card or {}).get("family") or "")
    m = _FAMILY_RE.search(fam)
    if m:
        return m.group(1)
    m = re.match(r"\s*([A-Za-z]+aceae)", fam)
    return m.group(1) if m else ""
