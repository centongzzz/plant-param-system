# -*- coding: utf-8 -*-
"""A0 resolve_user_intent（docs/179 §2）：输入归一化、默认填充、年龄档映射。

非法输入直接抛 IntentError，不静默纠正；所有默认值来自事实卡 meta，代码不写死。
"""
from __future__ import annotations


class IntentError(ValueError):
    pass


def _class_for_age(card: dict, age_years: float) -> str:
    table = card["meta"]["age_class_years"]
    return min(table.items(), key=lambda kv: abs(kv[1] - age_years))[0]


def resolve_user_intent(card: dict, inputs: dict | None = None) -> dict:
    inp = dict(inputs or {})
    meta = card["meta"]

    species = inp.get("species", meta["species"])
    if species != meta["species"]:
        raise IntentError("事实卡物种 %s 与输入 species=%s 不一致"
                          % (meta["species"], species))

    age_years = inp.get("age_years")
    age_class = inp.get("age_class")
    if age_years is not None:
        age_years = float(age_years)
        if age_years <= 0:
            raise IntentError("age_years 必须为正数，收到 %r" % age_years)
        if age_class is None:
            age_class = _class_for_age(card, age_years)
    else:
        if age_class is not None:
            table = meta["age_class_years"]
            if age_class not in table:
                raise IntentError("未知 age_class=%r（合法 %s）"
                                  % (age_class, sorted(table)))
            age_years = float(table[age_class])
        else:
            age_class = meta["default_age_class"]
            age_years = float(meta["default_age_years"])

    seed = int(inp.get("seed", meta["default_seed"]))
    overrides = inp.get("overrides") or {}
    if not isinstance(overrides, dict):
        raise IntentError("overrides 必须是 dict")

    return {"species": species, "age_years": age_years, "age_class": age_class,
            "seed": seed, "overrides": dict(overrides)}
