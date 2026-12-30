#!/usr/bin/env python3
"""preset 取值分层审计：把每个 preset 的键分成 外部输入 / 科属继承 / 派生 / 待定 四层。

用途：回答「一个物种到底有几项必须真的去查」。不改任何判定、不改 preset。

分层口径（自上而下命中即停）：
  external  调研卡里的根事实（株高、叶长、节间、花长、朵数、计数、叶序、花序型…），
            这些只能从物种资料读出来，量大不来
  inherited 科/属众数表里同科成员高度一致（agree≥0.80，或属级≥0.50）⇒ 直接抄同科值
  derived   由根事实按已定关系算出（归一化比值、计数反解、从属量级），有明确公式
  open      既不一致也推不出 ⇒ 仍需人工/资料，但数量应当很少（用于持续收窄）

用法：
  python3 tools/preset_layer_audit.py presets/prunus_mume
  python3 tools/preset_layer_audit.py --all
"""
import json, glob, os, re, sys, collections, argparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECTIONS = ("stem", "leaf", "flower", "organ", "inflorescence")

# 根事实：只能从物种资料得到（其余都可由这些 + 科表推出）
EXTERNAL = {
    "stem.ref_length_mm": "株高（建模尺度）",
    "stem.diameter_base": "基径",
    "stem.woodiness": "木本/草本",
    "stem.branch_order": "分枝级数",
    "leaf.ref_length_mm": "叶长",
    "leaf.length_width_ratio": "叶长宽比",
    "leaf.leaf_arrangement": "叶序",
    "leaf.count": "每节叶数（由叶序 1/2 定）",
    "leaf.outline_shape": "叶形（定性词表）",
    "leaf.margin_type": "叶缘（定性词表）",
    "flower.length_mm": "花长",
    "flower.pigment_class": "花色类（定性词表）",
    "inflorescence.inflorescence_type": "花序型",
    "inflorescence.flower_count": "每序朵数",
    "organ.stamen_count": "雄蕊数",
    "organ.carpel_count": "心皮数",
    "organ.n_sepal": "萼片数",
    "organ.n_petal": "瓣数",
}

# 派生关系：依赖根事实，按固定公式/比值得出
DERIVED = {
    "stem.axis_length": "恒为 1（ref 已承载 mm）",
    "stem.internode_length": "节间 mm ÷ 株高",
    "stem.internode_count": "round(axis_length / internode_length)",
    "stem.diameter_tip": "基径 × 科内梢/基比众数",
    "leaf.petiole_length": "叶长 × 科内柄长比众数",
    "leaf.ref_width_mm": "叶长 ÷ 长宽比",
    "flower.width_mm": "花长 × 科内长宽比众数",
    "inflorescence.axis_length": "由朵数与花长按排列间距推算",
    "inflorescence.peduncle_length": "由株高与花序占比推算",
    "inflorescence.branch_count": "由朵数与每枝朵数推算",
}
COEF_RE = re.compile(r"\.(coef|assembl|algorithm)\.")
# 观感/材质/装配常量：与物种形态无关，由数据层统一档位给出，不需要逐物种调研
STYLE_RE = re.compile(r"(hue|lightness|saturation|roughness|metallic|opacity|ior|specular|"
                     r"bump|emission|sheen|clearcoat|subsurface|texture|color|colour|"
                     r"material|blend|shader|render|wire|outline|line_width)")


def load(p):
    return json.load(open(p, encoding="utf-8"))


def flat(d):
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            for k2, v2 in v.items():
                if isinstance(v2, (int, float, str)) and not isinstance(v2, bool):
                    out["%s.%s" % (k, k2)] = v2
        elif isinstance(v, (int, float, str)) and not isinstance(v, bool):
            out[k] = v
    return out


def species_of(d, path):
    txt = " ".join(str(d.get(k) or "") for k in ("species_hint", "sci", "latin", "name"))
    m = re.search(r"\b([A-Z][a-z]{2,})\s+([a-z]{2,})\b", txt)
    if m:
        return "%s %s" % (m.group(1), m.group(2))
    base = os.path.basename(path)[:-5]
    base = re.sub(r"_(low|quad|v\d+|a\d+|save|wip|compact|blade|sapling\d+y|env)$", "", base)
    parts = base.split("_")
    return ("%s %s" % (parts[1], parts[2])) if len(parts) >= 3 else base


def genus_of(sp):
    return sp.split(" ")[0]


def classify(keys, d, family, fam_tabs, gen_tabs, global_tab):
    layers = {}
    for k in keys:
        if k in EXTERNAL:
            layers[k] = ("external", EXTERNAL[k]); continue
        if COEF_RE.search(k):
            layers[k] = ("derived", "引擎系数，不在 preset"); continue
        fam = (fam_tabs.get(family) or {}).get("params") or {}
        if k in fam:
            e = fam[k]
            if e.get("agree", 0) >= 0.8 and e.get("n", 0) >= 2:
                layers[k] = ("inherited", "科众数 agree=%.2f n=%d" % (e["agree"], e["n"])); continue
            if e.get("agree", 0) >= 0.5 and e.get("n", 0) >= 2:
                layers[k] = ("inherited", "科分布 agree=%.2f（取众数）" % e["agree"]); continue
        g = (gen_tabs.get(genus_of(species_of(d, "")) or "") or {}).get("params") or {}
        if k in g and g[k].get("agree", 0) >= 0.5 and g[k].get("n", 0) >= 2:
            layers[k] = ("inherited", "属众数 agree=%.2f" % g[k]["agree"]); continue
        if k in DERIVED:
            layers[k] = ("derived", DERIVED[k]); continue
        gl = global_tab.get(k) or {}
        if gl.get("share", 0) >= 0.8:
            layers[k] = ("inherited", "全库众数 %.0f%%" % (100 * gl["share"])); continue
        if STYLE_RE.search(k):
            layers[k] = ("style", "观感/材质常量，取数据层统一档位"); continue
        layers[k] = ("engine", "结构化细节量，按 schema 区间 + seed 生成（不进调研表）")
    return layers


def build_global(presets):
    """全库常量：数值按键相对容差（±10%）聚簇取最大簇占比，字符串按键值精确统计。

    精确比较会把 0.35/0.36 这类差一档的观感值判成「不一致」，而它们在全库其实是同一个常量。
    """
    vals = collections.defaultdict(list)
    for d in presets:
        for k, v in flat(d).items():
            vals[k].append(v)
    out = {}
    for k, vs in vals.items():
        n = len(vs)
        if n < 10:
            continue
        nums = [x for x in vs if isinstance(x, (int, float)) and not isinstance(x, bool)]
        strs = [x for x in vs if isinstance(x, str)]
        if nums and len(nums) >= 0.8 * n:
            best = (0, None)
            for c in nums:
                hit = [x for x in nums if abs(x - c) <= 0.10 * max(abs(c), 1e-6)]
                if len(hit) > best[0]:
                    best = (len(hit), sum(hit) / len(hit))
            if best[0] / n >= 0.8:
                out[k] = {"share": best[0] / n, "n": n, "mode": round(best[1], 4), "kind": "num"}
        elif strs and len(strs) >= 0.8 * n:
            c = collections.Counter(strs)
            v, cn = c.most_common(1)[0]
            if cn / n >= 0.8:
                out[k] = {"share": cn / n, "n": n, "mode": v, "kind": "str"}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("preset", nargs="?")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args()

    tables = load(os.path.join(ROOT, "schemas/_family_param_modes.json"))
    fam_tabs = tables.get("families") or {}
    gen_tabs = tables.get("genera") or {}

    files = sorted(glob.glob(os.path.join(ROOT, "presets/*.json"))
                   if a.all else [a.preset if a.preset.endswith(".json") else a.preset + ".json"])
    files = [f for f in files if not os.path.basename(f).startswith("_")]
    presets = []
    for f in files:
        try:
            d = load(f)
        except Exception:
            continue
        if isinstance(d, dict) and len(flat(d)) >= 40:
            presets.append((f, d))
    glob_tab = build_global([d for _, d in presets])

    summary = []
    for f, d in presets:
        keys = list(flat(d))
        fam = d.get("family") or ""
        layers = classify(keys, d, fam, fam_tabs, gen_tabs, glob_tab)
        c = collections.Counter(v[0] for v in layers.values())
        opens = [k for k, v in layers.items() if v[0] == "open"]
        summary.append({"preset": os.path.basename(f)[:-5], "family": fam,
                        "species": species_of(d, f), "total": len(keys),
                        "counts": dict(c), "open": opens[:40],
                        "layers": {k: v for k, v in layers.items()} if not a.all else None})
    agg = collections.Counter()
    for s in summary:
        for k, v in s["counts"].items():
            agg[k] += v
    if a.all:
        n = len(summary)
        print("样本 %d 份 preset" % n)
        for k in ("external", "inherited", "derived", "style", "engine", "open"):
            print("  %-10s 合计 %6d 项，每 preset 中位 %.0f" %
                  (k, agg[k], sorted(s["counts"].get(k, 0) for s in summary)[n // 2]))
        top = collections.Counter()
        for s in summary:
            for k in s["open"]:
                top[k] += 1
        print("\nopen 项出现最多次：")
        for k, c in top.most_common(15):
            print("   %-34s %d 份" % (k, c))
    else:
        s = summary[0]
        print("%s（%s, %s）共 %d 键" % (s["preset"], s["species"], s["family"], s["total"]))
        for k in ("external", "inherited", "derived", "style", "engine"):
            print("  %-10s %d" % (k, s["counts"].get(k, 0)))
        print("\n外部输入（需查资料）：")
        for k in sorted(s["layers"]):
            if s["layers"][k][0] == "external":
                print("   %-34s %s" % (k, s["layers"][k][1]))
        print("\n待定 open：")
        for k in sorted(s["layers"]):
            if s["layers"][k][0] == "open":
                print("   %s" % k)
    if a.out:
        json.dump({"summary": summary, "agg": dict(agg)}, open(a.out, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        print("\n→ %s" % a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
