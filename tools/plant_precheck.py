#!/usr/bin/env python3
"""plant_precheck · 进 3D 之前的关键配置诊断（纯静态 · 不启动引擎）

为什么有它：
  低模的错几乎都不是"生成错了"，而是**配置写了但没生效**。
  `flower_quad_tex` 写了、`flower_workflow` 没写 ⇒ 花静默走实体网格，
  单朵 75,938 三角，280 朵 21,329,272 三角 / 820 MB。
  这类错误只有在**导出之后**才看得见，所以越做越错。

  本工具把反馈提前到"写完 preset 的一秒后"。

闸门递进（三个时间尺度，越靠前越便宜）：
  ① plant_precheck  秒级   配置对不对（线路配对 / 生效性 / 合法性 / 五杠杆 / 表面）
  ② plant_measure   秒级   装配规模闭式估算（不生成模型，不落盘）
  ③ 导出            几分钟 落盘

用法：
    python3 tools/plant_precheck.py <preset> [--json /tmp/p.json]
退出码：0 配置可用 / 2 有阻塞（不要往下走）
"""
import argparse
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

# 低模关键配置：写了但引擎不读 = 白写（这一类最贵，因为不报错）
CRITICAL = [
    "leaf_mode", "quad_tex", "quad_cross", "quad_planes",
    "flower_workflow", "flower_quad_tex", "flower_quad_size_mm",
    "twig_sides", "axial_spacing_mm", "node_ring_count",
    "ribbon_diameter_mm", "ribbon_axial_spacing_mm",
    "leaf_lod", "leaves_mode",
]


def _load(name):
    p = os.path.join(ROOT, "presets", name + ".json")
    if not os.path.exists(p):
        return None, None
    return json.load(io.open(p, encoding="utf-8")), p


def _flat(d):
    """preset 摊平成 {末段键: 值}，用于死键比对。"""
    out = {}
    for sec, body in d.items():
        if not isinstance(body, dict):
            continue
        for k, v in body.items():
            if k.startswith("_"):
                continue
            out[k.split(".", 1)[-1]] = v
    return out



_WHITELIST_PATH = os.path.join(ROOT, "schemas", "_card_whitelist.json")
_TEX_SUFFIX = re.compile(
    r"_(leaf|flower)_(rgba|black|green|alpha|card|tex)$|_(leaf|flower)$")


def _load_whitelist():
    try:
        return json.load(io.open(_WHITELIST_PATH, encoding="utf-8"))
    except Exception:
        return {"generic_cards": {}, "allowed_pairs": []}


def _tex_slug(path):
    """从贴图路径提取物种 slug：assets/leaf_tex/<slug>_leaf_rgba.png → <slug>。"""
    base = os.path.splitext(os.path.basename(path or ""))[0]
    prev = None
    while prev != base:
        prev = base
        base = _TEX_SUFFIX.sub("", base)
    return base


def _scale_consistency(d, name, blockers, warns):
    """M1 尺度/自洽前置闸（T-03~T-07）。纯闭式，不构建网格。"""
    from engine.qa import species_ranges as sr

    ref = sr.load_reference(name, d)
    detail = {"source": ref["source"], "card_slug": ref["card_slug"], "checks": []}
    stem = d.get("stem") or {}
    leaf = d.get("leaf") or {}
    infl = d.get("inflorescence") or {}

    def add(check):
        detail["checks"].append(check)
        v = check["verdict"]
        if v == "FAIL":
            blockers.append(check["msg"])
        elif v == "warn":
            warns.append(check["msg"])

    if not ref["has_reference"]:
        detail["reference"] = "none"
        warns.append("[尺度] 无调研卡/基线区间，株高·叶宽·花量无法回检（no_reference）")
        return detail

    # T-03 株高闭式：H_est = axis × ref_length_mm × k_crown
    ref_mm = stem.get("ref_length_mm")
    axis = stem.get("axis_length") or 1.0
    if ref_mm:
        k = sr.k_crown(ref["habit"])
        h_est = axis * ref_mm * k
        lo, hi = sr.range_get(ref, "plant_height_mm")
        j = sr.judge(h_est, lo, hi)
        add({"check": "plant_height", "verdict": j["verdict"], "actual": round(h_est, 1),
             "expected": j["expected"], "dev_pct": j["dev_pct"],
             "msg": "[株高] 闭式估算 %.0fmm（axis×ref×k=%.2f）区间 %s ⇒ %s"
                    % (h_est, k, j["expected"], j["verdict"])})

    # T-04 节间守恒：R = count × internode_length / axis ∈ [0.85,1.30]
    cnt = stem.get("internode_count")
    ilen = stem.get("internode_length")
    if cnt and ilen and axis and cnt >= 2:
        R = cnt * ilen / axis
        ok = 0.85 <= R <= 1.30
        add({"check": "internode_coverage", "verdict": "pass" if ok else "FAIL",
             "actual": round(R, 3), "expected": [0.85, 1.30],
             "msg": "[节间] 守恒比 R=count×internode_length/axis=%.2f（应 0.85–1.30）%s"
                    % (R, "✓" if ok else "✗ 节间与主轴不自洽，叶站会错位")})
    elif cnt and cnt < 2:
        detail["checks"].append({"check": "internode_coverage", "verdict": "n/a",
                                 "actual": cnt, "expected": None,
                                 "msg": "[节间] 单节/基生草本（count=%d），节间守恒不适用" % cnt})

    # T-05 叶宽自洽：W = 叶长 / 长宽比；落叶宽区间且 W ≤ L
    L = leaf.get("ref_length_mm")
    lwr = leaf.get("length_width_ratio")
    if L and lwr:
        W = L / lwr
        lo, hi = sr.range_get(ref, "leaf_width_mm")
        j = sr.judge(W, lo, hi)
        add({"check": "leaf_width", "verdict": j["verdict"], "actual": round(W, 1),
             "expected": j["expected"], "dev_pct": j["dev_pct"],
             "msg": "[叶宽] W=叶长/长宽比=%.1fmm 区间 %s ⇒ %s" % (W, j["expected"], j["verdict"])})
        if W > L:
            blockers.append("[叶宽] 计算宽 %.1f > 叶长 %.1f，长宽比倒挂" % (W, L))

    # T-06 花数闭式下限：n_cluster × flower_count ≥ 区间下沿
    if str(d.get("flower_mode") or "").lower() != "none":
        fm = str(d.get("flower_mode") or "").lower()
        fc = infl.get("flower_count") or 1
        lo, _ = sr.range_get(ref, "flowers_per_inflorescence")
        if fm in ("terminal", "both"):
            n_flower = (1 if fm == "terminal" else 2) * fc
            if lo is not None:
                ok = n_flower >= lo
                add({"check": "flower_count",
                     "verdict": "pass" if ok else "warn",
                     "actual": n_flower, "expected": [lo, None],
                     "msg": ("[花量] 闭式花数 %d ≥ 下沿 %d ✓" % (n_flower, lo)) if ok
                            else ("[花量] 闭式花数 %d < 区间下沿 %d ⇒ 花量不足" % (n_flower, lo))})
        else:
            detail["checks"].append({"check": "flower_count", "verdict": "n/a",
                                     "actual": None, "expected": [lo, None],
                                     "msg": "[花量] 腋生/簇生，闭式簇数口径不可靠，交产物实测回检（M2）"})

    # T-07 贴图归属核对
    wl = _load_whitelist()
    generic = set((wl.get("generic_cards") or {}).keys())
    pairs = wl.get("allowed_pairs") or []
    base_slug = sr._strip_variant(name)
    for role, path in (("leaf", leaf.get("quad_tex")), ("flower", d.get("flower_quad_tex"))):
        if not path:
            continue
        slug = _tex_slug(path)
        if slug in generic or slug == base_slug:
            continue
        if any((p.get("preset") in ("*", name)) and p.get("card_slug") == slug for p in pairs):
            continue
        blockers.append("[贴图] %s 贴图 %s 归属物种 %s，与本 preset %s 不符（未在白名单）"
                         % (role, os.path.basename(path), slug, base_slug))

    return detail


def run(name):
    d, path = _load(name)
    if d is None:
        return {"preset": name, "ok": False,
                "fatal": ["读不到 presets/%s.json" % name]}

    import tools.lowpoly_plan as LP
    base = LP.analyze(d, name, None, path)

    lf = d.get("leaf") or {}
    line = "quad" if str(lf.get("leaf_mode") or "mesh").lower() == "quad" else "mesh"
    blockers = list(base.get("blockers") or [])
    warns = list(base.get("warnings") or [])

    # ── A 线路配对：三键必须成套，缺一个就静默降级
    fwf = str(d.get("flower_workflow") or "").strip().lower()
    fq = d.get("flower_quad_tex") or (d.get("flower") or {}).get("quad_tex")
    fsz = d.get("flower_quad_size_mm")
    pairing = {
        "leaf.leaf_mode": lf.get("leaf_mode"),
        "leaf.quad_tex": lf.get("quad_tex"),
        "flower_workflow": fwf or None,
        "flower_quad_tex": bool(fq),
        "flower_quad_size_mm": fsz,
    }
    if line == "quad":
        if not lf.get("quad_tex"):
            blockers.append("线路断：leaf_mode=quad 但没有 leaf.quad_tex（方片无图）")
        if (fq or fsz) and fwf not in ("quad", "lowpoly"):
            blockers.append(
                "线路断：有花方片贴图/尺寸，但 flower_workflow 不是 quad/lowpoly；"
                "请显式选择花卡或实体低模")
        if fwf == "lowpoly" and (fq or fsz):
            warns.append("flower_workflow=lowpoly：quad 花贴图/尺寸保留但不会参与装配")
        if fwf == "quad" and fsz is None and fq:
            warns.append("flower_quad_size_mm 未写 ⇒ 回落默认 30mm，花方片会偏小")

    # ── B 合法性（未知键 / 类型 / 枚举）：复用四闸的合法性闸
    legal = []
    try:
        from engine.qa.preset_schema_check import check_preset_file
        legal = check_preset_file(path)
    except Exception as exc:                      # noqa: BLE001
        warns.append("合法性闸调用失败：%s" % exc)
    for sec, k, msg in legal:
        blockers.append("[合法性] %s.%s: %s" % (sec, k, msg))

    # ── B2 花序类型归一化：降级近似给提示，无法识别拦成 blocker（不再静默空壳）
    if str(d.get("flower_mode") or "").strip().lower() != "none":
        try:
            from engine.flower.inflorescence import normalize_infl_type
            _infl = d.get("inflorescence") or {}
            _raw = _infl.get("inflorescence_type")
            _canon, _note = normalize_infl_type(_raw)
            if _note == "unsupported":
                blockers.append("[花序] 类型 %r 引擎无实现也无近似落点 ⇒ 整簇配置不生效" % _raw)
            elif _note:
                warns.append("[花序] %s" % _note)
        except Exception as exc:                          # noqa: BLE001
            warns.append("花序类型归一化调用失败：%s" % exc)

    # ── C 生效性：preset 实写的键里，哪些引擎根本不读
    dead_hit = []
    try:
        from engine.qa.preset_deadkey_audit import consumed_keys
        _reg, _alive, dead = consumed_keys()
        flat = _flat(d)
        deadset = set(dead)
        # 只对低模关键键报"死键"：deadkey_audit 靠 `.name` 属性访问判定，
        # 对 getattr / 字符串比较形式的消费会误报（其 docstring 自述曾虚高 49 条）
        dead_hit = sorted(k for k in CRITICAL if k in flat and k in deadset)
        dead_other = sorted(k for k in flat if k not in CRITICAL and k in deadset)
    except Exception as exc:                      # noqa: BLE001
        warns.append("死键审计调用失败：%s" % exc)
    for k in dead_hit:
        blockers.append("[不生效] 低模关键键 %r 写了，但引擎从未读取 ⇒ 整段配置白写" % k)

    # ── D 表面：低模要显式关节环
    ring = (d.get("stem") or {}).get("node_ring_count")
    if ring is None and d.get("node_ring_count") is not None:
        ring = d.get("node_ring_count")
    if ring is None:
        warns.append("[表面] node_ring_count 未写 ⇒ 回落 schema 默认 1（有节环），低模一般应显式写 0")

    # ── F 杠杆2 是否真生效（节长 vs 间距；被 clip 下限吃回 = 空转）
    lev2 = None
    card = None
    try:
        from tools.lowpoly_variant import lever2_diag, card_granularity
        lev2 = lever2_diag(d.get("stem") or {})
        if lev2 and not lev2["active"] and (lev2.get("spacing") or 0) > 0:
            warns.append("[杠杆2] " + lev2["note"])
        card = card_granularity(d)
        if card:
            if card.get("bad"):
                blockers.append("[花卡] " + card["note"])
            else:
                warns.append("[花卡] " + card["note"])
    except Exception as exc:                      # noqa: BLE001
        warns.append("低模变体诊断调用失败：%s" % exc)

    # ── G 无花种残留花方片键（必死配置）
    if str(d.get("flower_mode") or "").strip().lower() == "none":
        if (d.get("flower_quad_tex") or d.get("flower_quad_size_mm")
                or str(d.get("flower_workflow") or "").lower() == "quad"):
            blockers.append("[无花种] flower_mode=none，但残留花方片键 ⇒ 花会凭空出现")

    # ── H 尺度/自洽前置闸（T-03~T-07）──────────────────────────────
    scale_check = _scale_consistency(d, name, blockers, warns)

    # ── E 规模杠杆：只列出可影响规模的键，绝对值交给 plant_measure
    scale = {k: d.get(k) for k in ("internode_count", "leaf_count", "branch_order",
                                   "max_branches", "flower_density") if d.get(k) is not None}
    lfk = (d.get("leaf") or {})
    if lfk.get("count") is not None:
        scale["leaf.count"] = lfk.get("count")
    if lfk.get("internode_count") is not None:
        scale["leaf.internode_count"] = lfk.get("internode_count")

    return {
        "preset": name, "path": path, "line": line, "pairing": pairing,
        "levers": base.get("levers"), "surface": base.get("surface"),
        "legal": len(legal), "dead_hit": dead_hit,
        "dead_other_count": len(dead_other), "scale_keys": scale,
        "blockers": blockers, "warns": warns, "lever2": lev2, "card": card,
        "scale_check": scale_check,
        "ok": not blockers,
        "next_cmd": ("python3 tools/plant_measure.py %s --leaf-lod 12" % name),
    }


def render(r):
    if r.get("fatal"):
        return "✗ " + "\n✗ ".join(r["fatal"])
    o = ["plant_precheck · %s（线路 %s，**未启动引擎**）" % (r["preset"], r["line"]), ""]
    o.append("[线路配对]")
    for k, v in r["pairing"].items():
        o.append("  %-22s = %r" % (k, v))
    o.append("")
    o.append("[五杠杆]")
    for L in (r["levers"] or []):
        state = "ON" if L["on"] else "OFF"
        # 杠杆2 写了但被 clip 下限吃回 ⇒ 标"空转"，别让人以为生效
        if (L.get("key") == "axial_spacing_mm" and r.get("lever2")
                and not r["lever2"]["active"]
                and (r["lever2"].get("spacing") or 0) > 0):
            state = "ON·空转"
        o.append("  %s %-16s = %-10s %s" % (L["no"], L["name"], L["value"], state))
    o.append("")
    o.append("[表面] node_ring_count = %r  %s" % (r["surface"]["value"], r["surface"]["hint"]))
    if r.get("lever2"):
        o.append("[杠杆2 生效性] " + r["lever2"]["note"])
    if r.get("card"):
        o.append("[花卡粒度] " + r["card"]["note"])
    o.append("[合法性] %d 项违规" % r["legal"])
    o.append("[关键键不生效] %d 个%s" % (len(r["dead_hit"]),
                                        ("：" + "、".join(r["dead_hit"])) if r["dead_hit"] else "")
             + ("（另 %d 个非关键键疑似死键，属审计器已知误报，不计入）" % r["dead_other_count"]
                if r.get("dead_other_count") else ""))
    if r["scale_keys"]:
        o.append("[规模杠杆] " + "，".join("%s=%s" % (k, v) for k, v in r["scale_keys"].items()))
    sc = r.get("scale_check") or {}
    if sc.get("checks"):
        o.append("[尺度自洽 · %s]" % sc.get("source"))
        for c in sc["checks"]:
            o.append("  %s %s" % ({"FAIL": "✗", "warn": "!", "pass": "✓"}.get(c["verdict"], "·"),
                                  c["msg"]))
    o.append("")
    if r["blockers"] or r["warns"]:
        o.append("[阻塞 / 提示]")
        for b in r["blockers"]:
            o.append("  ✗ " + b)
        for w in r["warns"]:
            o.append("  ! " + w)
        o.append("")
    if r["ok"]:
        o.append("结论：配置可用 ✅  下一步 → %s" % r["next_cmd"])
    else:
        o.append("结论：有 %d 项阻塞 ✗  先修配置，**不要往下走**" % len(r["blockers"]))
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("preset")
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    r = run(a.preset)
    if a.json:
        json.dump(r, open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(render(r))
    return 0 if r["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
