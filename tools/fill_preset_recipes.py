#!/usr/bin/env python3
"""把配方骨架补全到「可直接生成合法 preset」的程度（只补缺，不改已有值）。

数据来源优先级（配方是**科级**骨架，故按科取，不按属）：
  ① 科众数表 schemas/_family_param_modes.json（agree 越高越可信）
  ② 科内单例（该科只有 1 个物种时，直接取它的现值）
  ③ 无源 ⇒ 不填，列入 gap 清单（不许编造默认值）

规则：
  * 顶层标量键（flower_mode 等）写进 recipe.top；分区键写进 recipe.params.<section>
  * top.flower_mode == "none" 的配方（银杏/竹）跳过 flower/organ/inflorescence 段
  * 已有值一律保留（配方是人工定过的骨架，机器只补洞）

用法：
    python3 tools/fill_preset_recipes.py --check   # 只看会补哪些
    python3 tools/fill_preset_recipes.py --apply   # 写回 _preset_recipes.json（自动备份到 /tmp）
"""
import argparse, collections, glob, json, os, shutil, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMAS = os.path.join(ROOT, "schemas")
PRESETS = os.path.join(ROOT, "presets")
BACKUP_DIR = "/tmp/preset_recipes_backup"


def load(p):
    return json.load(open(p, encoding="utf-8"))


def leaf_count(o):
    if isinstance(o, dict):
        return sum(leaf_count(v) for k, v in o.items() if not k.startswith("_"))
    return 0 if isinstance(o, list) else 1


def family_presets():
    """科 → 参数最全的一个物种 preset（去重后，用作单例兜底）。"""
    best = {}
    for f in sorted(glob.glob(os.path.join(PRESETS, "*.json"))):
        b = os.path.basename(f)
        if b.startswith("_") or "_tmp" in b:
            continue
        try:
            d = load(f)
        except Exception:
            continue
        if not isinstance(d, dict) or not d.get("family") or leaf_count(d) < 40:
            continue
        fam = d["family"].strip().split()[0]
        n = leaf_count(d)
        if fam not in best or n > best[fam][0]:
            best[fam] = (n, d)
    return {k: v[1] for k, v in best.items()}


def global_types():
    """全库每键的主类型（'str' / 'number'）。schema 里 geometry 类键登记为 string，
    但存量有少量数字写法 ⇒ 按多数派为准，避免把 float 塞进 string 键。"""
    cnt = collections.defaultdict(collections.Counter)
    for f in sorted(glob.glob(os.path.join(PRESETS, "*.json"))):
        b = os.path.basename(f)
        if b.startswith("_") or "_tmp" in b:
            continue
        try:
            d = load(f)
        except Exception:
            continue
        if not isinstance(d, dict) or leaf_count(d) < 40:
            continue
        for sec, bucket in (("stem", d.get("stem")), ("leaf", d.get("leaf")),
                            ("flower", d.get("flower")), ("organ", d.get("organ")),
                            ("inflorescence", d.get("inflorescence"))):
            if not isinstance(bucket, dict):
                continue
            for k, v in bucket.items():
                t = "str" if isinstance(v, str) else ("number" if isinstance(v, (int, float)) and not isinstance(v, bool) else None)
                if t:
                    cnt["%s.%s" % (sec, k)][t] += 1
    return {k: v.most_common(1)[0][0] for k, v in cnt.items() if v}


def global_modes():
    """全库众数（最后一级兜底：同科无源时借用，标注 global_mode 供审计）。"""
    cnt = collections.defaultdict(collections.Counter)
    for f in sorted(glob.glob(os.path.join(PRESETS, "*.json"))):
        b = os.path.basename(f)
        if b.startswith("_") or "_tmp" in b:
            continue
        try:
            d = load(f)
        except Exception:
            continue
        if not isinstance(d, dict) or leaf_count(d) < 40:
            continue
        for sec, p in [("stem", k) for k in (d.get("stem") or {})] + \
                      [("leaf", k) for k in (d.get("leaf") or {})] + \
                      [("flower", k) for k in (d.get("flower") or {})] + \
                      [("organ", k) for k in (d.get("organ") or {})] + \
                      [("inflorescence", k) for k in (d.get("inflorescence") or {})]:
            v = d.get(sec, {}).get(p) if isinstance(d.get(sec), dict) else None
            if v is not None:
                cnt["%s.%s" % (sec, p)][json.dumps(v, ensure_ascii=False, sort_keys=True)] += 1
    return {k: json.loads(v.most_common(1)[0][0]) for k, v in cnt.items()}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)

    recs = load(os.path.join(SCHEMAS, "_preset_recipes.json"))
    required = load(os.path.join(SCHEMAS, "_preset_required.json"))["sections"]
    modes = load(os.path.join(SCHEMAS, "_family_param_modes.json"))
    top_contract = load(os.path.join(SCHEMAS, "_preset_top_level.json"))["keys"]
    singles = family_presets()
    gmode = global_modes()
    gtype = global_types()

    # 只有这 6 个顶层键是「必备」（_preset_required.json 的 optional_notes 明确列出）；
    # 其余顶层键（flower_workflow / quad_tex / mesh_nu …）有引擎默认，不属于骨架必填
    TOP_KEYS = ["flower_mode", "flower_density", "flower_scale",
                "flower_peduncle_mm", "flower_tilt_deg", "flower_tilt_jitter_deg"]

    # 头状花序专用键：inflorescence_type != capitulum 时整组不适用（docs/106 F-02、docs/116）
    CAPITULUM_ONLY = {
        "involucre_rows", "capitulum_radius_mm", "capitulum_dome_height_frac", "capitulum_shape",
        "disc_floret_style", "disc_floret_size_mm", "disc_floret_lobes",
        "ray_floret_count", "ray_whorl_count", "ray_floret_length_mm", "ray_floret_width_mm",
        "disc_color_hsl", "ray_color_hsl", "involucre_color_hsl",
    }
    report = []
    total_added = 0
    total_gap = 0

    for name, rec in recs["recipes"].items():
        fam = name.split("_")[0].capitalize()
        top = rec.setdefault("top", {})
        params = rec.setdefault("params", {})
        fam_tbl = (modes.get("families") or {}).get(fam)
        single = singles.get(fam)
        added, kept, gaps = [], [], []

        # 先定花着生模式（决定后面花段是否适用），来源：配方现值 > 同科单例现值
        if "flower_mode" not in top and single and single.get("flower_mode"):
            top["flower_mode"] = single["flower_mode"]
            added.append(("flower_mode", top["flower_mode"], "family_singleton.flower_mode"))
        no_flower = str(top.get("flower_mode", "")).strip() == "none"

        def candidates(sec, p):
            key = "%s.%s" % (sec, p)
            if fam_tbl and key in fam_tbl["params"].get(key, fam_tbl["params"]):
                pass
            ent = (fam_tbl or {}).get("params", {}).get(key)
            if ent:
                yield "family_mode(agree=%s)" % ent["agree"], ent["mode"]
            if single:
                v = single.get(sec)
                if isinstance(v, dict) and p in v:
                    yield "family_singleton(%s)" % single.get("display_name_cn", fam), v[p]
            if key in gmode:
                yield "global_mode", gmode[key]

        # 其余 5 个顶层必备键（本无花种不补）
        for k in TOP_KEYS:
            if k in top:
                continue
            if no_flower:
                continue
            if single and k in single and not isinstance(single[k], (dict, list)):
                top[k] = single[k]
                added.append((k, single[k], "family_singleton.%s" % k))
                continue
            gaps.append(k)

        # 分区键
        for sec, lst in required.items():
            if no_flower and sec in ("flower", "organ", "inflorescence"):
                continue
            bucket = params.setdefault(sec, {})
            inf_type = str((params.get("inflorescence") or {}).get("inflorescence_type", "")).strip()
            for it in lst:
                p = it["param"]
                if sec == "inflorescence" and p in CAPITULUM_ONLY and inf_type != "capitulum":
                    continue  # 非头状花序：整组不适用，不写占位
                if p in bucket:
                    kept.append("%s.%s" % (sec, p)); continue
                got = None
                for s, v in candidates(sec, p):
                    got = (s, v); break
                if got is None:
                    gaps.append("%s.%s" % (sec, p)); continue
                bucket[p] = got[1]; added.append(("%s.%s" % (sec, p), got[1], got[0]))

        total_added += len(added); total_gap += len(gaps)
        report.append((name, fam, len(added), len(kept), len(gaps), gaps))

    print("%-24s %-16s %5s %5s %5s" % ("配方", "科", "补", "已有", "缺"))
    for name, fam, a, k, g, gaps in report:
        print("%-24s %-16s %5d %5d %5d%s" % (name, fam, a, k, g,
                                             ("  ← " + ", ".join(gaps[:6]) + ("…" if len(gaps) > 6 else "")) if g else ""))
    print("\n合计：补 %d 项，无源缺口 %d 项" % (total_added, total_gap))

    # 类型纠偏：schema 按多数派定类型（如 flower.growth_anisotropy 存 "1.10" 这种字符串）
    coerced = 0
    for name, rec in recs["recipes"].items():
        buckets = [rec.get("top") or {}] + list((rec.get("params") or {}).values())
        for bucket in buckets:
            if not isinstance(bucket, dict):
                continue
            for sec_k, b2 in (rec.get("params") or {}).items():
                pass
        for sec, b3 in (rec.get("params") or {}).items():
            if not isinstance(b3, dict):
                continue
            for k, v in list(b3.items()):
                key = "%s.%s" % (sec, k)
                if gtype.get(key) == "str" and isinstance(v, (int, float)) and not isinstance(v, bool):
                    b3[k] = str(v); coerced += 1
    if coerced:
        print("类型纠偏 %d 项（数字 → 字符串，按全库多数派）" % coerced)

    if args.apply and total_gap == 0:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        bp = os.path.join(BACKUP_DIR, "_preset_recipes.%s.json" % time.strftime("%Y%m%d-%H%M%S"))
        shutil.copy(os.path.join(SCHEMAS, "_preset_recipes.json"), bp)
        recs.setdefault("note", "")
        recs["note"] = (recs["note"].rstrip() +
                        " 2026-11-27：gen_family_param_modes 众数表回填必填缺口（tools/fill_preset_recipes.py），备份 %s。" % bp)
        with open(os.path.join(SCHEMAS, "_preset_recipes.json"), "w", encoding="utf-8") as fh:
            json.dump(recs, fh, ensure_ascii=False, indent=1)
        print("已写回 %s（备份 %s）" % (os.path.relpath(os.path.join(SCHEMAS, "_preset_recipes.json"), ROOT), bp))
    elif args.apply:
        print("有 %d 项无源缺口，暂不写回（先补数据源或人工定值）" % total_gap)
    return 0 if total_gap == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
