# -*- coding: utf-8 -*-
"""物种事实卡加载（docs/179 §3）。事实卡是 phase_a 的唯一数据来源。"""
from __future__ import annotations

import io
import json
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent.parent
_FACT_DIR = _ROOT / "data" / "species_facts"
_REQUIRED_SECTIONS = ("meta", "growth", "anchors", "constants", "policies", "top_level")


def fact_card_path(species: str) -> Path:
    return _FACT_DIR / (str(species) + ".json")


def load_fact_card(species: str) -> dict:
    pth = fact_card_path(species)
    if not pth.exists():
        raise FileNotFoundError("物种事实卡不存在: %s" % pth)
    card = json.load(io.open(pth, encoding="utf-8"))
    for sec in _REQUIRED_SECTIONS:
        if sec not in card:
            raise ValueError("事实卡缺段 %s: %s" % (sec, pth))
    return card
