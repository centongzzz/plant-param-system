# -*- coding: utf-8 -*-
"""solver：串联事实卡/意图/方程/策略/性状，输出完整 preset（docs/179 §6）。

decompose() 返回 (preset, trace)：preset 可直接写 JSON 交给 Phase B，
trace 记录意图、宏观变量与性状派生结果，供审计与锚点回归。
"""
from __future__ import annotations

from .facts import load_fact_card
from .growth import compute_macro
from .intent import resolve_user_intent
from .policy import apply_policy

_DEFAULT_SPECIES = "ginkgo_biloba"
_ROUND_DIGITS = 6
# 性状输出路径允许落到的分区（docs/184 §2）
_TRAIT_SECTIONS = ("stem", "leaf", "flower", "organ", "inflorescence",
                   "fruit", "assembly")


def _normalize(v, spec=None):
    if isinstance(v, bool) or isinstance(v, str):
        return v
    if v is None:
        raise ValueError("派生值为 None")
    if (spec or {}).get("value_type") == "integer":
        return int(round(float(v)))
    if isinstance(v, int):
        return v
    return round(float(v), _ROUND_DIGITS)


def _apply_overrides(sections: dict, overrides: dict):
    for raw_key, val in overrides.items():
        if "." in raw_key:
            sec, key = raw_key.split(".", 1)
            target = sections.get(sec)
            if target is None or key not in target:
                raise ValueError("覆盖键未知: %s" % raw_key)
            target[key] = val
            continue
        if raw_key in sections["stem"]:
            sections["stem"][raw_key] = val
        elif raw_key in sections["leaf"]:
            sections["leaf"][raw_key] = val
        else:
            raise ValueError("覆盖键未知: %s" % raw_key)


def _check_completeness(card: dict, stem: dict, leaf: dict):
    expect_stem = set(card["constants"]["stem"]) | set(card["policies"])
    expect_leaf = set(card["constants"]["leaf"])
    miss_s = expect_stem - set(stem)
    miss_l = expect_leaf - set(leaf)
    if miss_s or miss_l:
        raise ValueError("preset 不完整，缺键 stem=%s leaf=%s"
                         % (sorted(miss_s), sorted(miss_l)))
    for sec, d in (("stem", stem), ("leaf", leaf)):
        for k, v in d.items():
            if v is None:
                raise ValueError("preset 槽位为空: %s.%s" % (sec, k))


def _apply_traits(card: dict, macro: dict, sections: dict) -> dict:
    """执行事实卡声明的性状配置（docs/184 §4）。

    事实卡可选段 ``traits``：``{"<trait>": {"inputs": {...}}}``。
    解释器按配置 outputs 路径写入对应分区；缺性状不阻塞（docs/184 §4）。
    """
    traits_decl = card.get("traits") or {}
    if not traits_decl:
        return {}
    from . import trait_interpreter
    resolved_all = {}
    for tname, t_inputs in traits_decl.items():
        spec = trait_interpreter.load_trait(tname)
        resolved = trait_interpreter.resolve_trait(
            spec, {**macro, **(t_inputs or {})})
        for path, val in resolved.items():
            if "." not in path:
                raise ValueError("性状输出路径须含分区前缀: %s" % path)
            sec, key = path.split(".", 1)
            if sec not in _TRAIT_SECTIONS:
                raise ValueError("性状输出分区未登记: %s" % path)
            sections.setdefault(sec, {})[key] = val
        resolved_all[tname] = resolved
    return resolved_all


def decompose(inputs: dict | None = None, species: str | None = None):
    inp = dict(inputs or {})
    if species is not None and "species" not in inp:
        inp["species"] = species
    sp = inp.get("species", _DEFAULT_SPECIES)

    card = load_fact_card(sp)
    intent = resolve_user_intent(card, inp)
    macro = compute_macro(card, intent["age_years"])

    stem = dict(card["constants"]["stem"])
    leaf = dict(card["constants"]["leaf"])
    for key, spec in card["policies"].items():
        stem[key] = _normalize(apply_policy(spec, macro), spec)

    # A1 叶序图：由 relations 的叶序类型生成（覆盖 constants 的固定值）
    rel = card.get("relations") or {}
    if "phyllotaxy" in rel:
        from .relations import resolve_phyllotaxy
        ph = resolve_phyllotaxy(rel["phyllotaxy"].get("arrangement"),
                                rel["phyllotaxy"].get("leaves_per_node"))
        leaf["leaf_arrangement"] = ph["leaf_arrangement"]
        leaf["count"] = ph["count"]
        leaf["phyllotaxy_angle_deg"] = ph["phyllotaxy_angle_deg"]

    # 全部 constants 段透传（flower/organ/inflorescence 等），保证 preset 完整
    sections = {"stem": stem, "leaf": leaf}
    for _sec, _vals in (card.get("constants") or {}).items():
        if _sec in ("stem", "leaf"):
            continue
        sections[_sec] = dict(_vals)
    traits_out = _apply_traits(card, macro, sections)

    _apply_overrides(sections, intent["overrides"])
    _check_completeness(card, stem, leaf)

    age = intent["age_years"]
    meta = card["meta"]
    base_name = (meta.get("display_name_cn") or meta.get("species_hint")
                 or intent["species"])
    # 顶层：先透传事实卡 top_level 全部键（quad 工作流 / 贴图 / 密度 / 配色…），
    # 再用固定键覆盖（保证这些键一定存在）。
    preset = {k: v for k, v in (card.get("top_level") or {}).items()}
    preset.update({
        "stem": stem,
        "leaf": leaf,
        "flower_mode": card["top_level"].get("flower_mode", "none"),
        "leaves_mode": card["top_level"].get("leaves_mode", "on"),
        "family": meta["family"],
        "seed": intent["seed"],
        "age_class": intent["age_class"],
        "display_name_cn": "%s（%g 年）" % (base_name, age),
        "species_hint": meta["species_hint"],
        "_readme": (
            "由 Phase A 自动生成（docs/179）：species=%s age=%g age_class=%s seed=%d。"
            "株高/干径由生长曲线与幂律方程给出，工程参数由成熟度策略派生，"
            "无 LLM 参与、同输入可复现。"
            % (intent["species"], age, intent["age_class"], intent["seed"])
        ),
    })
    # 其余分区（flower/organ/inflorescence/fruit/assembly）一并带出
    for sec, _vals in sections.items():
        if sec in ("stem", "leaf"):
            continue
        preset[sec] = _vals

    # A5/A6/A7 关系一致性：机制推导值 vs 标定值（差异进 trace，不静默覆盖）
    from .relations import check_consistency
    rel_issues = check_consistency(preset, card)
    trace = {
        "intent": intent,
        "macro": {k: round(float(v), 6) for k, v in macro.items()},
        "key_counts": {"stem": len(stem), "leaf": len(leaf)},
        "traits": traits_out,
        "relations": {"issues": rel_issues, "checked": bool(rel)},
    }
    return preset, trace
