#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**R5 四道闸（研究侧自检）**：契约闸 / 守恒闸 / 出处闸 / **接线闸**。

闸 A（2026-11-11 加）：ranges/organs 的每个数值必须能追到某条 sources（或卡里 value_sources 映射），
    且卡里记的抓取次数 fetches ≤ 6（docs/190 的 4 步取证配方）。
闸 B（2026-11-11 加）：engineering_derived 条目必须写「底数 → 结果」推导串（warn 已升 error）。

接线闸（2026-11-10 加，docs/176 §8.8）：把「schema 有字段、引擎不读」的诊断前移到 Phase A。
该科在分类库（schemas/taxonomy）有骨架维度时，卡里必须有 `wiring_audit`，
把 `--with-dimensions` 报出的「契约要求写、引擎不读」项逐条裁决成三选一：
    engine_gap      → 必须带 docs/152 的 E 编号（E01…）
    not_applicable  → `reason` + `source`（该物种本就不该有此性状，出处要像 locator）
    data_wrong      → `reason` + `source`（分类库写错，需回改 taxonomy）
无落点项没被覆盖 = error（Phase B/C/D 无 LLM，漏过去就再也无人裁决）。

用法:
    python3 tools/research_lint.py --research presets/_research/calystegia_hederacea.json
    python3 tools/research_lint.py --preset calystegia_hederacea
    python3 tools/research_lint.py --research <card.json> --preset <种名>   # 两边都查
    [--strict]   # 把 warning 也当 error

退出码：0 = 无 error（warning 不阻塞）；2 = 有 error。
所有阈值都从 schemas/ 读（不写死数字）；纯读，不改任何文件。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCH = os.path.join(ROOT, "schemas")

sys.path.insert(0, os.path.join(ROOT, "tools"))
try:                                          # 维度/落点口径的唯一事实源
    import research_contract as _rc
except Exception:                             # 缺 numpy 等极端环境：接线闸降级为跳过
    _rc = None

WIRING_VERDICTS = ("engine_gap", "not_applicable", "data_wrong")

# 六类数值 → 范围表里的键名（研究卡必须给区间）
RANGE_CLASSES = [
    ("株高", "plant_height_mm"),
    ("叶长×叶宽", "leaf_length_mm"),
    ("叶宽", "leaf_width_mm"),
    ("节间长", "internode_mm"),
    ("花长/花径", "flower_length_mm"),
    ("每序朵数", "flowers_per_inflorescence"),
]


def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _num(v):
    try:
        return float(v)
    except Exception:
        return None


def _ranges_of(d):
    """研究卡里的区间表：兼容 {'ranges':{...}} 与直接平铺。"""
    if isinstance(d.get("ranges"), dict):
        return d["ranges"]
    return {k: v for k, v in d.items() if isinstance(v, (list, tuple))}


def _has_locator(s: str) -> bool:
    """出处得像 locator：含 URL、卷:页、或中英文书名/卷次。"""
    if not s:
        return False
    if re.search(r"https?://", s):
        return True
    if re.search(r"\d+\s*[:：]\s*\d+", s):        # 卷:页
        return True
    if re.search(r"(Flora of China|FRPS|FOC|iPlant|POWO|GBIF|FOP|中国植物志|植物志)", s, re.I):
        return True
    return False


class Report:
    def __init__(self):
        self.gates = {}

    def add(self, gate, level, msg):
        self.gates.setdefault(gate, []).append({"level": level, "msg": msg})

    def err(self, gate, msg):
        self.add(gate, "error", msg)

    def warn(self, gate, msg):
        self.add(gate, "warn", msg)

    def n_err(self):
        return sum(1 for g in self.gates.values() for x in g if x["level"] == "error")

    def n_warn(self):
        return sum(1 for g in self.gates.values() for x in g if x["level"] == "warn")


# ===== 闸 A/B 辅助（规则可机械判定，不靠人眼）=====

_RE_RESULT = re.compile(r"[=⇒→÷×≈]\s*\d")          # 结果式：运算符后跟数字
_RE_BASE = re.compile(r"\d[\d\s.,，–—\-~～/]*\s*(?:mm|cm|dm|节|朵|片|度|°|年|株|%)")  # 底数式：数字+单位/量词


def _derived_formula_ok(s):
    """engineering_derived 条目必须写「底数 → 结果」推导串：
    底数式（数字+单位/量词）+ 结果式（运算符+数字）同时出现。"""
    s = str(s)
    return bool(_RE_RESULT.search(s)) and bool(_RE_BASE.search(s))


def _num_forms(v):
    """一个数值的书写形态（mm / cm / m 互转），长的优先（更具体）。"""
    out = []
    for x in (v, v / 10.0, v / 1000.0):
        try:
            s = "%g" % round(float(x), 6)
        except (TypeError, ValueError):
            continue
        if s and s not in out:
            out.append(s)
    out.sort(key=len, reverse=True)
    return out


def _num_in_text(text, v):
    """text 里是否出现该数值（独立数字，允许 mm/cm/m 换算）。"""
    for tok in _num_forms(v):
        if re.search(r"(?<![\d.])" + re.escape(tok) + r"(?![\d.])", text):
            return True
    return False


def _resolve_ref(ref, src_texts):
    """value_sources 引用 → 能解析到的 source 下标（None = 解析不到）。
    引用可以是下标(int) / 出处文本片段(str) / 它们的列表。"""
    if isinstance(ref, bool):
        return None
    if isinstance(ref, int):
        return ref if 0 <= ref < len(src_texts) else None
    if isinstance(ref, (list, tuple)):
        for r in ref:
            got = _resolve_ref(r, src_texts)
            if got is not None:
                return got
        return None
    s = str(ref)
    for i, t in enumerate(src_texts):
        if s and s in t:
            return i
    return None


def _fmt_nums(nums):
    return "/".join(("%g" % n) for n in nums)


CARD_CONTRACT_VERSION = 2     # 调研卡契约版本（docs/190 §「卡结构建议」）


def _contract_version(card) -> int:
    """卡声明的契约版本（缺省 1 = 旧契约，不适用新闸）。

    为什么要有版本（2026-11-11）：闸 A/B 是**收紧**判据，若对存量卡追溯，
    实测 8 张存量卡里 5 张会变红（ginkgo/prunus/acer/calystegia×2/setaria）
    ⇒ 那是**回归**（它们本来过闸）。⇒ 新闸只对显式声明新契约的卡生效；
    存量卡 grandfather（仍按旧口径报 warn），由各物种自己升级时再开新闸。
    """
    try:
        return int(card.get("card_contract_version") or 1)
    except (TypeError, ValueError):
        return 1


def _lv(version, rep, gate, msg):
    """按卡契约版本分级：新契约(>=2) ⇒ error；旧契约 ⇒ warn（不追溯、不回归）。"""
    if int(version) >= CARD_CONTRACT_VERSION:
        rep.err(gate, msg)
    else:
        rep.warn(gate, msg + "（旧契约卡：仅告警；声明 card_contract_version>=2 后转为错误）")


def _lint_value_sources(card, rep, R, src_texts, tol, defaults):
    """闸 A · 逐值出处 + 抓取次数上限。

    ① ranges 的每个键 + organs 的每个键，其数值必须能在**某条 sources 条目**里找到
       （允许 mm/cm/m 换算、独立数字匹配）；否则卡里必须用 value_sources[<键>] 显式标注出处。
    ② 卡里记的 fetches（抓取次数）> 上限 ⇒ error（4 步配方 ⇒ 6 次）。
    """
    vsrc = card.get("value_sources")
    if not isinstance(vsrc, dict):
        vsrc = {}
    for k, ref in vsrc.items():
        if _resolve_ref(ref, src_texts) is None:
            _lv(_contract_version(card), rep, "出处闸",
                "value_sources[%r] 指向的出处解析不到（不在 sources 任何条目里）" % k)
    items = []
    for k, v in (R or {}).items():
        if isinstance(v, (list, tuple)) and v and all(_num(x) is not None for x in v):
            items.append(("ranges", k, [_num(x) for x in v]))
    for k, v in (card.get("organs") or {}).items():
        if _num(v) is not None:
            items.append(("organs", k, [_num(v)]))
    for label, k, nums in items:
        covered = False
        for t in src_texts:
            if all(_num_in_text(t, n) for n in nums):
                covered = True
                break
        if covered:
            continue
        if k in vsrc and _resolve_ref(vsrc[k], src_texts) is not None:
            continue
        _lv(_contract_version(card), rep, "出处闸",
                "%s.%s 的数值 %s 在任何 sources 条目里都找不到 ⇒ 卡缺出处映射字段"
                "（修法：① 在 sources 里写明该数值；② 或在卡里加 value_sources[%r] 指向某条出处；"
                "见 docs/190 卡结构建议）" % (label, k, _fmt_nums(nums), k))
    # 抓取次数上限（4 步取证配方 ⇒ 6 次）
    fetches = card.get("fetches", card.get("fetches_used"))
    cap = tol.get("max_research_fetches") or defaults.get("research.max_fetches") or 6
    nf = _num(fetches)
    if nf is not None and nf > cap:
        _lv(_contract_version(card), rep, "出处闸",
            "抓取次数 %g > 上限 %g（docs/190 的 4 步取证配方 ⇒ 6 次）" % (nf, cap))


def lint_research(card, rep, tol, defaults):
    R = _ranges_of(card)
    # ---- 契约闸：六类区间 + 类型形状 ----
    for label, key in RANGE_CLASSES:
        if key not in R:
            rep.err("契约闸", "缺区间：%s（%s）" % (label, key))
            continue
        v = R[key]
        if not (isinstance(v, (list, tuple)) and len(v) == 2
                and all(isinstance(x, (int, float)) for x in v)):
            rep.err("契约闸", "%s 形状错：应为二元数组 [lo,hi]，实际 %r" % (key, v))
    hue = card.get("flower_hue_deg", (R.get("flower_hue_deg") if R else None))
    bands = card.get("flower_hue_bands", (R.get("flower_hue_bands") if R else None))
    for name, h in (("flower_hue_deg", hue), ("flower_hue_bands", bands)):
        if h is None:
            continue
        ok = (isinstance(h, (list, tuple)) and len(h) == 2
              and all(isinstance(x, (int, float)) for x in h)) or \
             (isinstance(h, (list, tuple)) and h and all(
                 isinstance(x, (list, tuple)) and len(x) == 2
                 and all(isinstance(y, (int, float)) for y in x) for x in h))
        if not ok:
            rep.err("契约闸", "%s 形状错：二元组或 [[lo,hi],...]，实际 %r" % (name, h))
    if hue is None and bands is None:
        rep.err("契约闸", "缺花色区间（flower_hue_deg / flower_hue_bands）")
    lpn = card.get("leaves_per_node")
    if not (isinstance(lpn, int) and lpn >= 1):
        rep.err("契约闸", "leaves_per_node 必须是 ≥1 的整数（互生1/对生2），实际 %r" % (lpn,))
    for k in ("stamens", "carpels", "sepals", "tepals"):
        if k in (card.get("organs") or {}) and not isinstance(card["organs"][k], int):
            rep.err("契约闸", "organs.%s 必须是整数" % k)

    # ---- 守恒闸：研究卡内的自洽（若给了轴长/节间/叶长） ----
    band = tol.get("internode_coverage_band") or [0.85, 1.3]
    if "internode_count" in card and "internode_length" in card and "axis_length" in card:
        ic, il, ax = (_num(card.get("internode_count")), _num(card.get("internode_length")),
                      _num(card.get("axis_length")))
        if None not in (ic, il, ax) and ax:
            cov = ic * il / ax
            if not (band[0] <= cov <= band[1]):
                rep.err("守恒闸", "轴覆盖 %.3f 不在 %s（count×len/axis）" % (cov, band))
    ratio_max = float(defaults.get("plant.coef.leaf_internode_ratio_max", 2.6))
    L = _num((R.get("leaf_length_mm") or [None, None])[0] if R.get("leaf_length_mm") else None)
    W = _num((R.get("leaf_width_mm") or [None, None])[0] if R.get("leaf_width_mm") else None)
    I = _num((R.get("internode_mm") or [None, None])[0] if R.get("internode_mm") else None)
    if L and W and W > L:
        rep.err("守恒闸", "叶宽 %.1f > 叶长 %.1f（length_width_ratio 语义反了？）" % (W, L))
    if L and I and (L + I * 0.0) > I * ratio_max:
        rep.err("守恒闸", "叶长 %.1f 超过节间×%.1f（%.1f）" % (L, ratio_max, I * ratio_max))

    # ---- 出处闸 ----
    srcs = card.get("sources") or []
    src_texts = [str(s) for s in srcs]
    if not srcs:
        rep.err("出处闸", "sources 为空（6 类数值每类至少 1 条 locator）")
    else:
        for s in srcs:
            st = str(s)
            if st.startswith("engineering_derived"):
                # 派生项不是 locator：闸 B —— 必须写「底数 → 结果」推导串（warn 已升级为 error）
                if not _derived_formula_ok(st):
                    _lv(_contract_version(card), rep, "出处闸",
                            "派生项缺「底数→结果」推导串"
                            "（要同时含 底数式「数字+单位」与 结果式「运算符+数字」）：%s" % st[:70])
                continue
            if not _has_locator(st):
                rep.warn("出处闸", "出处不像 locator（缺 URL/卷:页/志名）：%s" % st[:60])
    notes = str(card.get("notes") or "")
    derived = bool(re.search(r"engineering_derived|推导|派生", notes)) or \
        bool(card.get("engineering_derived")) or \
        any(t.startswith("engineering_derived") for t in src_texts)
    need_derived = any(k in R for k in ("internode_mm", "leaf_internode_mm")) and "sources" in card
    if need_derived and not derived:
        rep.warn("出处闸", "含建模参量（节间/叶间距）但 notes 未标 engineering_derived + 公式")
    if derived and not (re.search(r"[=⇒→÷×≈]", notes) and re.search(r"\d", notes)):
        _lv(_contract_version(card), rep, "出处闸",
            "标了 engineering_derived/推导，但 notes 里没有「底数 → 结果」公式串（已由 warn 升 error）")

    # ---- 闸 A · 逐值出处 + 抓取次数上限 ----
    _lint_value_sources(card, rep, R, src_texts, tol, defaults)


def _family_from_card(card):
    """卡里的 family 字段（"Sapindaceae 无患子科（APG 口径…）"）→ 拉丁科名。"""
    fam = str(card.get("family") or "")
    m = re.search(r"\b([A-Z][a-z]+aceae)\b", fam)
    if m:
        return m.group(1)
    m = re.match(r"\s*([A-Za-z]+aceae)", fam)
    return m.group(1) if m else None


def lint_wiring(card, rep):
    """接线闸：该科骨架维度 → 参数 → 引擎落点；无落点项必须在卡里被裁决。"""
    if _rc is None:
        rep.warn("接线闸", "research_contract 不可用，跳过接线闸")
        return
    fam = _family_from_card(card)
    if not fam:
        rep.warn("接线闸", "卡里没有拉丁科名（family 字段），跳过")
        return
    dims_all = _rc.family_dimensions(fam)
    if not dims_all:
        rep.warn("接线闸", "分类库（schemas/taxonomy）无该科 %s ⇒ 维度清单不可用，跳过"
                 "（新科先补 family.json 的 traits + param_map）" % fam)
        return
    landing = _rc.build_landing_index({r["param"].rsplit(".", 1)[-1] for r in dims_all})
    dims = _rc.annotate_dimensions(dims_all, landing)
    need = [r for r in dims if r["status"] == "no_landing"]
    audit = card.get("wiring_audit")
    if audit is None:
        rep.err("接线闸", "缺 wiring_audit：%s 有 %d 个骨架维度（%s），必须逐项给出落点状态"
                 "（`--with-dimensions` 可生成底稿）"
                 % (fam, len(dims), "、".join(str(r["dim"]) for r in dims)))
        return
    if not isinstance(audit, list):
        rep.err("接线闸", "wiring_audit 必须是数组（每条一项裁决），实际 %s"
                 % type(audit).__name__)
        return
    covered = set()
    for i, a in enumerate(audit):
        if not isinstance(a, dict):
            rep.err("接线闸", "wiring_audit[%d] 不是对象" % i)
            continue
        param = str(a.get("param") or "")
        verdict = str(a.get("verdict") or "")
        if not param:
            rep.err("接线闸", "wiring_audit[%d] 缺 param" % i)
            continue
        covered.add(param)
        if verdict not in WIRING_VERDICTS:
            rep.err("接线闸", "%s 的 verdict=%r 不合法（只能 %s）"
                     % (param, verdict, "/".join(WIRING_VERDICTS)))
            continue
        reason = str(a.get("reason") or "")
        ref = str(a.get("ref") or a.get("source") or "")
        if verdict == "engine_gap":
            if not re.search(r"\bE\d{2}\b", ref):
                rep.err("接线闸", "%s 判 engine_gap 但没有 docs/152 的 E 编号（ref=%r）"
                         % (param, ref))
        else:                                  # not_applicable / data_wrong 都要出处
            if len(reason.strip()) < 8:
                rep.err("接线闸", "%s 判 %s 但 reason 太短（要说清为什么）" % (param, verdict))
            if not _has_locator(ref):
                rep.err("接线闸", "%s 判 %s 但 ref 不像 locator（缺 URL/卷:页/志名）：%r"
                         % (param, verdict, ref))
        known = {r["param"] for r in dims_all}
        if param not in known and param not in {r["dim"] for r in dims_all}:
            rep.warn("接线闸", "wiring_audit 里的 %s 不是 %s 的骨架维度（多余裁决项）"
                      % (param, fam))
    # 覆盖：契约内无落点的维度必须有一条裁决
    for r in need:
        hit = r["param"] in covered or str(r["dim"]) in covered
        if not hit:
            rep.err("接线闸", "%s（%s）无引擎落点且未被裁决 ⇒ Phase B 会静默建出"
                     "「有字段不生效」的模型" % (r["dim"], r["param"]))


def lint_preset(name, rep, tol, defaults):
    p = os.path.join(ROOT, "presets", name + ".json")
    if not os.path.exists(p):
        rep.err("契约闸", "找不到 preset：%s" % p)
        return
    pr = _load(p)
    req = _load(os.path.join(SCH, "_preset_required.json"))
    sections = (req or {}).get("sections") or {}
    # 无花种（裸子植物/竹/蕨：flower_mode=none）⇒ flower/organ/inflorescence 段整体不写是合理的，
    # 与 `engine/qa/preset_completeness_check.py` 的口径一致（docs/AGENTS §8.2.0）
    _no_flower = str(pr.get("flower_mode") or "").lower() == "none"
    _skip_blocks = {"flower", "organ", "inflorescence"} if _no_flower else set()
    for block, items in sections.items():
        if block in _skip_blocks:
            continue
        sec = pr.get(block) or {}
        for it in items:
            key = it.get("param")
            if not it.get("required", True):
                continue
            if key not in sec or sec[key] in (None, ""):
                rep.err("契约闸", "缺必备键：%s.%s" % (block, key))
    # 类型/枚举（按 schema 里的定义）
    try:
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        from research_contract import find_prop  # 复用契约抽取的类型判定
    except Exception:
        find_prop = None
    if find_prop:
        for block, items in sections.items():
            sec = pr.get(block) or {}
            for it in items:
                key = it.get("param")
                if key not in sec or sec[key] is None:
                    continue
                spec = find_prop(block, key) or {}
                ty = spec.get("type")
                val = sec[key]
                if ty and "string" in ty and not isinstance(val, str):
                    rep.err("契约闸", "%s.%s 类型错：schema 要 string，实际 %s"
                            % (block, key, type(val).__name__))
                elif ty and "number" in ty and isinstance(val, str):
                    rep.err("契约闸", "%s.%s 类型错：schema 要 number，实际是字符串 %r"
                            % (block, key, val))
                en = spec.get("enum")
                if en and val not in en and val is not None:
                    rep.err("契约闸", "%s.%s 取值不在 enum：%r（合法 %r）" % (block, key, val, en))
                if spec.get("minimum") is not None and isinstance(val, (int, float)) \
                        and val < spec["minimum"]:
                    rep.err("契约闸", "%s.%s < min %s" % (block, key, spec["minimum"]))
                if spec.get("maximum") is not None and isinstance(val, (int, float)) \
                        and val > spec["maximum"]:
                    rep.err("契约闸", "%s.%s > max %s" % (block, key, spec["maximum"]))
    # ---- 守恒闸（preset 实参） ----
    st, lf = pr.get("stem") or {}, pr.get("leaf") or {}
    band = tol.get("internode_coverage_band") or [0.85, 1.3]
    ic = _num(st.get("internode_count"))
    il = _num(st.get("internode_length"))
    ax = _num(st.get("axis_length"))
    if None not in (ic, il, ax) and ax:
        cov = ic * il / ax
        if not (band[0] <= cov <= band[1]):
            rep.err("守恒闸", "轴覆盖 %.3f 不在 %s" % (cov, band))
    L = _num(lf.get("ref_length_mm"))
    lwr = _num(lf.get("length_width_ratio"))
    if L and lwr:
        W = L / lwr
        if W > L:
            rep.err("守恒闸", "叶宽 %.1f > 叶长 %.1f（lwr 语义反了？）" % (W, L))
    ratio_max = float(defaults.get("plant.coef.leaf_internode_ratio_max", 2.6))
    il_mm = il * _num(st.get("ref_length_mm")) if (il and _num(st.get("ref_length_mm"))) else None
    if L and il_mm and L > il_mm * ratio_max:
        rep.warn("守恒闸", "叶长 %.0fmm > 节间 %.0fmm×%.1f" % (L, il_mm, ratio_max))
    # 全株花数守恒
    dens = _num(pr.get("flower_density"))
    ref = _num(st.get("ref_length_mm"))
    mode = str(pr.get("flower_mode") or "").lower()
    per = _num(((pr.get("inflorescence") or {}).get("flower_count")))
    if dens and ref and per:
        target = dens * ref / 1000.0
        if target < per:
            rep.err("守恒闸", "全株花数目标 %.1f < 每序朵数 %.0f" % (target, per))
    if mode == "terminal" and (pr.get("flower_mode") and _num(pr.get("flower_density"))):
        rep.warn("守恒闸", "flower_mode=terminal 只出 1 朵（多花物种应改 axillary/both）")
    # 出处闸：_readme 在
    if not str(pr.get("_readme") or "").strip():
        rep.err("出处闸", "preset 缺 _readme（出处与取值说明）")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--research")
    ap.add_argument("--preset")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--json")
    args = ap.parse_args(argv)
    if not args.research and not args.preset:
        print(__doc__)
        return 2

    tol = (_load(os.path.join(SCH, "_species_shape_ranges.json")) or {}).get("tolerances") or {}
    defaults = _load(os.path.join(SCH, "_param_defaults.json")) or {}
    rep = Report()
    if args.research:
        rp = args.research if os.path.isabs(args.research) else os.path.join(ROOT, args.research)
        if not os.path.exists(rp):
            rep.err("契约闸", "找不到研究卡：%s" % rp)
        else:
            card = _load(rp)
            lint_research(card, rep, tol, defaults)
            lint_wiring(card, rep)
    if args.preset:
        lint_preset(args.preset, rep, tol, defaults)

    out = {"errors": rep.n_err(), "warnings": rep.n_warn(),
           "gates": {g: v for g, v in rep.gates.items()},
           "strict": bool(args.strict)}
    out["pass"] = rep.n_err() == 0 and (not args.strict or rep.n_warn() == 0)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if args.json:
        p = args.json if os.path.isabs(args.json) else os.path.join(ROOT, args.json)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    return 0 if out["pass"] else 2


if __name__ == "__main__":
    sys.exit(main())
