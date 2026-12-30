#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**preset 完备性门禁**：关键植物学参数不能靠默认值兜底。

背景（用户 2026-11-05）：
    「你可能对preset参数做了合法性，但是没有做完备性检测，
      我们当前生成系统如果依赖默认值，生成出来的一定不会好的」

两层判据：
  **L1 客观层（不依赖人工清单）**：把 preset 灌进器官 dataclass，
      与"空 preset"（全默认）的 dataclass 逐字段比：
        · 有效字段   —— 值不同 ⇒ preset 真的设了
        · **回落默认** —— 值相同 ⇒ preset 没设 / 设了等于默认 ⇒ 依赖默认值
      连续量（int/float）才算；枚举/计数也算（一样要显式）。
  **L2 植物学层（可选清单 schemas/_preset_required.json）**：
      若该文件存在，则对清单里 required=true 的参数**额外**强制
      （缺失或=默认 ⇒ 记为缺口）。

另检查 M3：preset 是否带 `seed`（否则未写参数全是固定默认 ⇒ 形态单调）。
"""
import dataclasses
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
PRESET_DIR = os.path.join(ROOT, "presets")
REQUIRED = os.path.join(ROOT, "schemas", "_preset_required.json")
ORGS = ("stem", "leaf", "flower", "organ", "inflorescence")


def _flat(obj, prefix=""):
    out = {}
    def w(node, pfx):
        if dataclasses.is_dataclass(node):
            for f in dataclasses.fields(node):
                v = getattr(node, f.name, None)
                if dataclasses.is_dataclass(v):
                    w(v, (pfx + "." + f.name).strip("."))
                else:
                    out[(pfx + "." + f.name).strip(".")] = v
    w(obj, prefix)
    return out


def _builders():
    import tools.web_preview_server as W
    return {"stem": W._apply_stem, "leaf": W._apply_leaf,
            "flower": W._apply_flower, "organ": W._apply_organ,
            "inflorescence": W._apply_infl}


def analyze(name, req=None):
    import tools.web_preview_server as W
    if req is None:
        if os.path.exists(REQUIRED):
            _d = json.load(open(REQUIRED, encoding="utf-8"))
            req = {sec: [i for i in items if i.get("required")]
                   for sec, items in (_d.get("sections") or {}).items()}
        else:
            req = {}
    qs = W._load_preset({"preset": [name]})
    bs = _builders()
    eff, fell, per_org = 0, [], {}
    for org, b in bs.items():
        try:
            cur = _flat(b(qs))
            dfl = _flat(b({}))
        except Exception:
            continue
        n_eff = 0
        for k, v in cur.items():
            leaf_name = k.split(".")[-1]
            d = dfl.get(k)
            if d is None:
                continue
            same = (abs(float(v) - float(d)) <= 1e-9) if isinstance(v, (int, float)) and not isinstance(v, bool) else (v == d)
            if same:
                fell.append((org, k))
            else:
                n_eff += 1
        per_org[org] = (n_eff, len(cur))
        eff += n_eff
    # L2 植物学层
    req_gap = []
    try:
        import tools.web_preview_server as _W
        ip = _W._apply_infl(qs)
    except Exception:
        ip = None
    if os.path.exists(REQUIRED):
        d = json.load(open(REQUIRED, encoding="utf-8"))
        raw = qs.get("__sections__") or {}
        for sec, items in (d.get("sections") or {}).items():
            b = bs.get(sec)
            if b is None:
                continue
            # **器官适用性**（schemas/_preset_required.json 的 optional_notes）：
            #   「清单缺口只在对应器官存在时才应被当作缺口。无花种（竹、蕨类、
            #   蒲公英全舌状型）不写 organ 段是合理的；…只有叶的种可不写 flower/organ。」
            # ⇒ preset **整段没写** ⇒ 该器官对此物种不适用 ⇒ 本段要求不计入缺口。
            if sec not in raw:
                continue
            try:
                cur = _flat(b(qs))
                dfl = _flat(b({}))
            except Exception:
                continue
            for it in items:
                if not it.get("required"):
                    continue
                # **适用条件**：如头状花序专属参数只对 inflorescence_type=capitulum 生效
                _ap = it.get("applies_to")
                if _ap:
                    _ok = True
                    for _k, _v in _ap.items():
                        if sec == "inflorescence" and _k == "inflorescence_type":
                            if str(getattr(ip, "inflorescence_type", "")) != str(_v):
                                _ok = False
                    if not _ok:
                        continue
                p = it["param"]
                cands = [k for k in cur if k.split(".")[-1] == p]
                if not cands:
                    continue                      # 该器官不适用此参数
                # **判据 = preset 里是否显式写了这个参数**（而不是"值是否等于默认"：
                # 显式写成默认值是合法选择；没写才是真的回落默认）。
                if p not in qs:
                    req_gap.append((sec, p, "未显式写出（回落默认）"))
    tot = sum(t for _e, t in per_org.values())
    return {"name": name, "eff": eff, "tot": tot, "fell": fell, "per_org": per_org,
            "req_gap": req_gap, "has_seed": bool(qs.get("seed"))}


def main(argv):
    from engine.qa.preset_schema_check import SKIP_FILES
    names = sorted(f[:-5] for f in os.listdir(PRESET_DIR)
                   if f.endswith(".json") and not f.startswith("._")
                   and f not in SKIP_FILES)
    rows = []
    for n in names:
        try:
            rows.append(analyze(n))
        except Exception as e:
            rows.append({"name": n, "eff": 0, "tot": 0, "fell": [], "per_org": {},
                         "req_gap": [], "has_seed": False, "err": str(e)})
    tot = sum(r["tot"] for r in rows)
    eff = sum(r["eff"] for r in rows)
    fell = sum(len(r["fell"]) for r in rows)
    gap = sum(len(r["req_gap"]) for r in rows)
    nseed = sum(1 for r in rows if r["has_seed"])
    print("=" * 74)
    print("preset 完备性检查（L1 客观 + L2 植物学清单）")
    print("=" * 74)
    print("preset %d | 器官参数位 %d | 显式有效 %d (%.1f%%) | 依赖默认 %d | 清单缺口 %d | 带种子 %d/%d"
          % (len(rows), tot, eff, 100.0 * eff / max(tot, 1), fell, gap, nseed, len(rows)))
    print("-" * 74)
    for r in sorted(rows, key=lambda r: r["eff"] / max(r["tot"], 1)):
        pct = 100.0 * r["eff"] / max(r["tot"], 1)
        print("  %-26s %5.1f%%  有效 %3d/%3d  依赖默认 %3d  清单缺口 %2d  seed %s"
              % (r["name"], pct, r["eff"], r["tot"], len(r["fell"]), len(r["req_gap"]),
                 "✓" if r["has_seed"] else "✗"))
    if "--report" in argv:
        out = os.path.join(ROOT, "docs", "123-preset-completeness-report.md")
        with open(out, "w", encoding="utf-8") as f:
            f.write("# 123 · preset 完备性报告\n\n")
            f.write("> 自动生成：`/opt/homebrew/bin/python3 engine/qa/preset_completeness_check.py --report`\n")
            f.write("> L1 客观层：器官参数位里**显式有效**（≠引擎默认）的比例。\n")
            f.write("> L2 植物学层：清单 `schemas/_preset_required.json` 里 required=true 的缺口。\n\n")
            f.write("## 总量\n\n| 指标 | 值 |\n|---|---|\n")
            f.write("| preset 数 | %d |\n" % len(rows))
            f.write("| 器官参数位 | %d |\n" % tot)
            f.write("| 显式有效 | %d（%.1f%%） |\n" % (eff, 100.0 * eff / max(tot, 1)))
            f.write("| **依赖默认值** | **%d（%.1f%%）** |\n" % (fell, 100.0 * fell / max(tot, 1)))
            f.write("| 植物学清单缺口 | %d |\n" % gap)
            f.write("| 带 seed | %d / %d |\n\n" % (nseed, len(rows)))
            f.write("## 逐 preset\n\n| preset | 有效率 | 有效/总 | 依赖默认 | 清单缺口 | seed |\n")
            f.write("|---|---|---|---|---|---|\n")
            for r in sorted(rows, key=lambda r: r["eff"] / max(r["tot"], 1)):
                f.write("| %s | %.1f%% | %d/%d | %d | %d | %s |\n" % (
                    r["name"], 100.0 * r["eff"] / max(r["tot"], 1), r["eff"], r["tot"],
                    len(r["fell"]), len(r["req_gap"]), "✓" if r["has_seed"] else "✗"))
            f.write("\n## 明细（依赖默认的参数）\n")
            for r in sorted(rows, key=lambda r: r["eff"] / max(r["tot"], 1)):
                f.write("\n### %s（有效率 %.1f%%）\n\n" % (
                    r["name"], 100.0 * r["eff"] / max(r["tot"], 1)))
                byorg = {}
                for org, k in r["fell"]:
                    byorg.setdefault(org, []).append(k.split(".")[-1])
                if byorg:
                    for org, ks in byorg.items():
                        f.write("- **%s**（%d 个）：%s\n" % (org, len(ks), "、".join("`%s`" % x for x in ks)))
                else:
                    f.write("- 无依赖默认的参数 ✓\n")
                if r["req_gap"]:
                    f.write("- **植物学清单缺口**：%s\n" % "、".join(
                        "`%s.%s`" % (s, p) for s, p, _ in r["req_gap"]))
        print("报告 → docs/123-preset-completeness-report.md")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
