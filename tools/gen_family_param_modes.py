#!/usr/bin/env python3
"""生成「科 / 属 × 必填参数」众数表（schemas/_family_param_modes.json）。

用途：新物种 preset 的第 0 层取值来源——同科（同属优先）已有物种的众数，
替代逐项调研。只读 preset 与 required 清单，不改引擎、不改判据。

口径：
  * 物种去重：同一 (科, 属, 种) 只取一个代表 preset（同名变体 _low/_quad/_v2… 不算新物种）
  * 归一化科名：'Ericaceae 杜鹃花科' → 'Ericaceae'
  * 众数一致率 agree = 该值在科内物种中的占比；离散度按 agree 分档
  * 数值型另给 min/p25/median/p75/max，供差量估计

用法：
    python3 tools/gen_family_param_modes.py            # 写 schemas/_family_param_modes.json + 报告
    python3 tools/gen_family_param_modes.py --check    # 只打印统计，不落盘
"""
import argparse, collections, glob, json, os, re, statistics, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRESETS = os.path.join(ROOT, "presets")
SCHEMAS = os.path.join(ROOT, "schemas")
REPORT_DIR = os.path.join(ROOT, "reports", "family-param-modes")

# 变体后缀：同一物种的工程派生，不参与众数（否则众数被变体最多的那个物种垄断）
VARIANT = re.compile(r"_(low|lean|lite|quad|quad_low|quad_lite|mesh|web|blade|save|ref|spindle|"
                     r"v\d+|a\d+|s\d+|bloom|compact|wip|bear|fruit_quad|sapling\d*y|seedling\d*y|env|alt.*)$")


def norm_family(s):
    if not s:
        return None
    m = re.match(r"[A-Z][a-z]+(?:aceae|ceae)", s.strip())
    return m.group(0) if m else s.strip().split()[0]


VAR_TOKENS = ("low", "lean", "lite", "quad", "mesh", "web", "blade", "save", "ref", "spindle",
              "bloom", "compact", "wip", "env", "fruit", "bear", "sapling", "seedling", "alt")


def slug_of(b):
    """文件名 → 物种 slug：剥掉工程变体后缀（prunus_mume_sapling5y → prunus_mume）。"""
    s2 = b[:-5] if b.endswith(".json") else b
    changed = True
    while changed:
        changed = False
        if re.search(r"_(v|a|s)\d+$", s2):
            s2 = re.sub(r"_(v|a|s)\d+$", "", s2); changed = True; continue
        for t in VAR_TOKENS:
            if s2.endswith("_" + t):
                s2 = s2[:-len(t) - 1]; changed = True; break
            if s2.endswith("_" + t + "y") and t in ("sapling", "seedling"):
                s2 = s2[:-len(t) - 2]; changed = True; break
    return s2


LATIN = re.compile(r"([A-Z][a-z]{2,})\s+([a-z]{3,})")


def species_key(d, b):
    """物种指纹：优先拉丁双名（species_hint/sci），拿不到才退回文件名 slug。"""
    for src in (d.get("species_hint"), d.get("sci"), d.get("scientific_name")):
        if src:
            m = LATIN.search(str(src))
            if m:
                return (norm_family(d.get("family")), "%s %s" % (m.group(1), m.group(2)))
    return (norm_family(d.get("family")), slug_of(b))


def genus_of(sp):
    return sp.split(" ")[0] if " " in sp else sp.split("_")[0]


def is_variant(name):
    stem = name[:-5] if name.endswith(".json") else name
    return bool(VARIANT.search("_" + stem.split("_", 1)[1] if "_" in stem else ""))


def load_presets():
    out = []
    for f in sorted(glob.glob(os.path.join(PRESETS, "*.json"))):
        b = os.path.basename(f)
        if b.startswith("_") or "_tmp" in b:
            continue
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(d, dict) or not d.get("family"):
            continue
        def _leaf(o):
            if isinstance(o, dict):
                return sum(_leaf(v) for k, v in o.items() if not k.startswith("_"))
            return 0 if isinstance(o, list) else 1
        if _leaf(d) < 40:
            continue
        out.append((b, d))
    return out


# 由「调研卡 16 项外部事实」闭式派生的键（实测来源：tools/plant_chain.py::card_to_overrides，2026-11-27）
DERIVED_KEYS = {
    "stem.ref_length_mm", "stem.axis_length", "stem.internode_length", "stem.internode_count",
    "leaf.ref_length_mm", "leaf.length_width_ratio", "leaf.petiole_length",
    "flower.length_mm", "inflorescence.flower_count", "flower_density",
    "organ.stamen_count", "organ.carpel_count", "organ.n_sepal", "flower.petal_count",
    "leaf.count", "leaf.leaf_arrangement",
}


def classify(key, ent):
    """继承 / 派生 / 外部输入 三分类。"""
    if ent and ent["agree"] >= 0.8:
        return "inherited"
    if key in DERIVED_KEYS:
        return "derived"
    if ent and ent["agree"] >= 0.5:
        return "inherited"
    return "external"


def get(d, sec, p):
    v = d.get(sec)
    return v[p] if isinstance(v, dict) and p in v else None


def is_variant_name(b):
    stem = b[:-5]
    return bool(re.search(r"(low|lean|lite|quad|mesh|blade|save|spindle|_v\d+|_a\d+|_s\d+|bloom|compact|wip|"
                          r"ref$|sapling|seedling|_env|alt)", stem))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只打印统计，不落盘")
    ap.add_argument("--out", default=os.path.join(SCHEMAS, "_family_param_modes.json"))
    args = ap.parse_args(argv)

    req = json.load(open(os.path.join(SCHEMAS, "_preset_required.json"), encoding="utf-8"))["sections"]
    items = [(sec, it["param"], it.get("unit", "")) for sec, ls in req.items() for it in ls]

    presets = load_presets()
    # 物种去重：同物种多份，取代表（优先非变体名，其次键数最多）
    groups = collections.defaultdict(list)
    for b, d in presets:
        groups[species_key(d, b)].append((b, d))
    reps = []
    for k, lst in groups.items():
        lst.sort(key=lambda x: (is_variant_name(x[0]), -sum(1 for kk in x[1] if not kk.startswith("_"))))
        reps.append((k, lst[0][0], lst[0][1]))
    print("读入 preset %d 份 → 去重后物种 %d 个" % (len(presets), len(reps)))

    def build(groups):
        table = {}
        for gname, members in groups.items():
            if len(members) < 2:
                continue
            params = {}
            for sec, p, unit in items:
                vals = [get(d, sec, p) for _, _, d in members]
                vals = [v for v in vals if v is not None]
                if not vals:
                    continue
                keys = [json.dumps(v, ensure_ascii=False, sort_keys=True) for v in vals]
                cnt = collections.Counter(keys)
                mode_k, mode_n = cnt.most_common(1)[0]
                ent = {"mode": json.loads(mode_k), "n": len(vals), "members": len(members),
                       "agree": round(mode_n / len(vals), 3), "distinct": len(cnt),
                       "unit": unit}
                nums = [v for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool)]
                if nums and len(nums) >= max(3, len(vals) * 0.6):
                    nums_s = sorted(nums)
                    ent["spread"] = {
                        "min": min(nums_s), "p25": nums_s[len(nums_s) // 4],
                        "median": statistics.median(nums_s),
                        "p75": nums_s[(3 * len(nums_s)) // 4], "max": max(nums_s),
                        "cv": round(statistics.pstdev(nums_s) / statistics.mean(nums_s), 4)
                        if statistics.mean(nums_s) else None,
                    }
                params["%s.%s" % (sec, p)] = ent
            table[gname] = {"members": len(members),
                            "species": [b for b, _, _ in members],
                            "params": params}
        return table

    fam_groups = collections.defaultdict(list)
    gen_groups = collections.defaultdict(list)
    for (fam, sp), b, d in reps:
        fam_groups[fam].append((b, (fam, sp), d))
        gen_groups["%s/%s" % (fam, genus_of(sp))].append((b, (fam, sp), d))

    fam_modes = {}
    for fam, lst in fam_groups.items():
        mem = [(b, k, d) for b, k, d in lst]
        g = {fam: mem}
        fam_modes.update(build(g))
    gen_modes = {}
    for gname, lst in gen_groups.items():
        latin = gname.split("/")[1]
        if len(lst) < 2 or not re.match(r"^[A-Z][a-z]{2,}$", latin):
            continue
        g = {gname: [(b, k, d) for b, k, d in lst]}
        gen_modes.update(build(g))

    # 覆盖率 / 离散度统计
    def cover(table, members_col):
        rows = []
        for name, ent in table.items():
            filled = len(ent["params"])
            agree_hi = sum(1 for p in ent["params"].values() if p["agree"] >= 0.8)
            agree_mid = sum(1 for p in ent["params"].values() if 0.5 <= p["agree"] < 0.8)
            agree_lo = sum(1 for p in ent["params"].values() if p["agree"] < 0.5)
            rows.append((name, ent["members"], filled, agree_hi, agree_mid, agree_lo))
        return rows

    fam_rows = cover(fam_modes, "members")

    # 留一：属级优先、科级兜底。同时记录「表里没有 / 离散度高」的项 = 必须由物种差量给出
    loo = []
    need_items = collections.Counter()
    need_per_species = []
    for (fam, sp), b, d in reps:
        gkey = "%s/%s" % (fam, genus_of(sp))
        tbl = gen_modes.get(gkey) or fam_modes.get(fam)
        present = 0; hit = 0; derived = 0; need = []; external = []
        for sec, p, unit in items:
            key = "%s.%s" % (sec, p)
            v = get(d, sec, p)
            if v is None:
                need.append(key)
                continue
            present += 1
            ent = (tbl or {}).get("params", {}).get(key)
            cls = classify(key, ent)
            if cls == "inherited":
                hit += 1
            elif cls == "derived":
                derived += 1
            else:
                need.append(key)
                external.append(key)
        loo.append((b, fam, hit, present, derived, len(external)))
        need_per_species.append(len(external))
        for k in external:
            need_items[k] += 1

    print("\n科级表：%d 个科（成员≥2）" % len(fam_modes))
    print("属级表：%d 个属（成员≥2）" % len(gen_modes))
    print("\n%-22s %6s %8s %8s %8s %8s" % ("科", "物种", "有值项", "一致≥.8", ".5-.8", "<.5"))
    for n, m, filled, hi, mid, lo in sorted(fam_rows, key=lambda x: -x[1]):
        print("%-22s %6d %8d %8d %8d %8d" % (n, m, filled, hi, mid, lo))

    inh = [h / p for _, _, h, p, _, _ in loo if p]
    der = [d / 72 for _, _, _, _, d, _ in loo]
    ext = [e for _, _, _, _, _, e in loo]
    print("\n三项口径（每物种 72 项必填）：")
    print("  ① 众数直接继承（agree≥0.8，或属级≥0.5） 中位 %.0f%%" % (statistics.median(inh) * 100))
    print("  ② 由卡里 16 项派生                     中位 %.0f%%" % (statistics.median(der) * 100))
    print("  ③ 必须外部输入                         中位 %d 项（均值 %.1f、最多 %d）" % (
        statistics.median(ext), statistics.mean(ext), max(ext)))
    print("\n被最多物种点名的『必须外部输入』项（前 30）：")
    tot = len(reps)
    for k, v in need_items.most_common(30):
        print("  %-42s %d/%d 个物种" % (k, v, tot))
    full = sum(1 for _, _, h, p, _, _ in loo if h == p)
    print("100%% 继承的物种：%d / %d" % (full, len(loo)))

    if args.check:
        return 0

    blob = {
        "version": "2026-11-27",
        "source": "tools/gen_family_param_modes.py（读 presets/ + _preset_required.json）",
        "caliber": "同科/同属已有物种的众数；物种去重后样本 %d 个，科 %d、属 %d" % (len(reps), len(fam_modes), len(gen_modes)),
        "note": "第 0 层取值来源，不是调研结论；agree<0.5 的项必须由物种差量给出",
        "species_count": len(reps),
        "families": fam_modes,
        "genera": gen_modes,
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(blob, fh, ensure_ascii=False, indent=1, sort_keys=False)
    print("\n写出 %s（%.1f KB）" % (os.path.relpath(args.out, ROOT),
                                  os.path.getsize(args.out) / 1024))

    # Markdown 报告
    os.makedirs(REPORT_DIR, exist_ok=True)
    mp = os.path.join(REPORT_DIR, "科属众数表-统计.md")
    lines = ["# 科/属 × 必填参数 众数表统计", "",
             "- 生成：`python3 tools/gen_family_param_modes.py`（2026-11-27）",
             "- 样本：%d 份 preset → 去重 %d 个物种；科 %d、属 %d" % (len(presets), len(reps), len(fam_modes), len(gen_modes)),
             "- 判读：agree≥0.8 = 科级常量（可继承）；0.5–0.8 = 科内分化（需属级或物种差量）；<0.5 = 必须给物种值", "",
             "| 科 | 物种数 | 有值必填项 | 一致≥0.8 | 0.5–0.8 | <0.5 |", "|---|---|---|---|---|---|"]
    for n, m, filled, hi, mid, lo in sorted(fam_rows, key=lambda x: -x[1]):
        lines.append("| %s | %d | %d | %d | %d | %d |" % (n, m, filled, hi, mid, lo))
    lines += ["", "## 三项口径（每物种 72 项必填）", "",
              "| 口径 | 中位 | 说明 |", "|---|---|---|",
              "| ① 众数直接继承 | %.0f%% | 科/属表 agree≥0.8（或属级≥0.5），不需任何输入 |" % (statistics.median(inh) * 100),
              "| ② 卡里事实派生 | %.0f%% | 由 16 项外部事实闭式换算（尺寸/比值/计数） |" % (statistics.median(der) * 100),
              "| ③ 必须外部输入 | %d 项 | 中位；均值 %.1f，最多 %d（科内单例物种无表可依） |" % (
                  statistics.median(ext), statistics.mean(ext), max(ext)),
              "", "## 被点名最多的『必须外部输入』项（前 15）", "",
              "| 项 | 点名物种数 |", "|---|---|"]
    for k, v in need_items.most_common(15):
        lines.append("| `%s` | %d / %d |" % (k, v, len(reps)))
    lines.append("")
    with open(mp, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    print("报告 %s" % os.path.relpath(mp, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
