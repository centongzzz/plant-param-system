#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""research_sheet.py — Web 控件「调研总表」生成与拍平回填。

数据源与 docs/130 手册同源（tools/web_preview_server.py 元表），
与 docs/145/146 操作单互补：本工具产出机器可读 CSV + 可交互 HTML，
调研阶段填「调研值/出处」，拍平时 --apply 与 preset diff 回填。

用法：
  生成   python3 tools/research_sheet.py <preset> --out <dir>
  回填   python3 tools/research_sheet.py <preset> --apply <filled.csv> [--write [--in-place]]

规则：
  - 只列 ✅ 已接线项（未接线标灰留档，回填拒收）；
  - 完备性闸必填键（schemas/_preset_required.json）标 [必填]；
  - 回填值按控件类型强制类型化：滑杆 float+夹取值域、枚举必须命中词表、
    布尔归一 True/False；未命中词表/越界 = 拒绝并写进 diff 报告。
"""
import argparse
import re
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.gen_param_manual import (  # noqa: E402
    _defaults, _applicable, _engine_hits, _enum_notes, _fmt, TAB_TITLE,
)

# 组 → preset 落点（None = preset 顶层）
GROUP_SECTION = {
    "PARAM_META": "flower", "FLOWER_PARAM_META": "flower",
    "ORGAN_PARAM_META": "organ", "STEM_PARAM_META": "stem",
    "LEAF_PARAM_META": "leaf", "INFL_PARAM_META": "inflorescence",
    "BUD_PARAM_META": "flower", "PLANT_PARAM_META": None,
    "FLOWER_BOOL_META": "flower", "COLOR_META": "flower",
}
# leaf 的 lowpoly_* query 平铺键 → schema 嵌套落点（leaf.lowpoly.<suffix>，docs/216 §4.4）
LEAF_LOWPOLY_NEST = {"lowpoly_" + k: "leaf.lowpoly." + k for k in (
    "topology", "nu", "nv", "fold_deg", "curl_ratio", "cup_ratio",
    "twist_deg", "derive", "single_sided", "blade_surface")}

# 手册 §1 的曲线/字符串输入（flower 段，调研常要拍平的形状轴）
EXTRA_CURVES = [
    ("longitudinal_curve", "曲线", '"v:val[:slope],…"', "沿瓣长轴线 z 剖面"),
    ("transverse_curve", "曲线", "同上", "截面兜形剖面"),
]

HEADERS = ["组", "键", "preset路径", "中文名", "控件", "取值域/枚举", "单位",
           "引擎默认", "当前值", "必填", "调研值", "出处", "状态", "适用条件", "3D作用"]


def _unit(name, required_map):
    if name in required_map:
        return required_map[name].get("unit", "")
    if name.endswith("_mm"):
        return "mm"
    if name.endswith("_deg"):
        return "deg"
    if name.endswith("_ratio"):
        return "比"
    return ""


def _preset_get(preset, section, key):
    if section and section in preset and isinstance(preset[section], dict) \
            and key in preset[section]:
        return preset[section][key]
    return preset.get(key, "")


def collect_rows(preset):
    import tools.web_preview_server as W
    defs = _defaults()
    appl = _applicable()
    req = json.loads((ROOT / "schemas" / "_preset_required.json").read_text("utf-8"))
    _top_keys = set((json.loads((ROOT / "schemas" / "_preset_top_level.json")
                                .read_text("utf-8")).get("keys") or {}).keys())
    required_map = {}
    for sec, items in (req.get("sections") or {}).items():
        for it in items:
            required_map[it["param"]] = it

    groups = [
        ("PARAM_META", "ENUM_META"), ("FLOWER_PARAM_META", "FLOWER_ENUM_META"),
        ("ORGAN_PARAM_META", "ORGAN_ENUM_META"), ("STEM_PARAM_META", "STEM_ENUM_META"),
        ("LEAF_PARAM_META", "LEAF_ENUM_META"), ("INFL_PARAM_META", "INFL_ENUM_META"),
        ("BUD_PARAM_META", "BUD_ENUM_META"), ("PLANT_PARAM_META", "PLANT_ENUM_META"),
    ]
    rows = []
    seen = set()

    def add(group, name, label, widget, rng, unit, dflt, eff, forced=False):
        if name in seen:
            return
        seen.add(name)
        section = GROUP_SECTION.get(group)
        hits = _engine_hits(name)
        ok, why = appl.get(name, (True, ""))
        st = "已接线" if hits else "未接线"
        if group.startswith("BUD"):
            # bud_* 是 8770 预览的 BudParams 旋钮（_apply_bud），不落 preset（合法键在 flower.coef.*，归引擎）
            st = "UI旋钮"; section = None; group_is_bud = True
        elif section is None and group.endswith("PARAM_META") and name not in _top_keys \
                and name not in preset:
            # PLANT 组里未登记顶层契约、也不在 preset 的键 = 预览派生量，拍平拒收
            st = "UI旋钮"; group_is_bud = True
        else:
            group_is_bud = False
        rr = required_map.get(name)
        if name in LEAF_LOWPOLY_NEST:
            path = LEAF_LOWPOLY_NEST[name]
            section = None
        elif section:
            path = "%s.%s" % (section, name)
        elif group_is_bud:
            path = "—（8770 UI 旋钮，拍平不手写）"
        else:
            path = name  # preset 顶层键
        rows.append({
            "组": TAB_TITLE.get(group, group), "键": name,
            "preset路径": path,
            "中文名": label, "控件": widget, "取值域/枚举": rng, "单位": unit,
            "引擎默认": _fmt(dflt), "当前值": _fmt(_preset_get(preset, section, name)),
            "必填": "是" if (rr and rr.get("required")) else "",
            "调研值": "", "出处": "", "状态": st,
            "适用条件": "总是" if ok else "⚠ " + why, "3D作用": eff,
        })

    for gparam, genum in groups:
        gname = TAB_TITLE.get(gparam, gparam)
        for e in (getattr(W, genum, None) or []):
            if genum == "PLANT_ENUM_META":
                name, label, choices, dflt = e[0], e[1], e[2], e[3]
            elif len(e) == 4:
                name, label, choices = e[1], e[2], e[3]
                dflt = defs.get(name, "—")
            else:
                name, label, choices = e[0], e[1], e[2]
                dflt = defs.get(name, "—")
            notes = _enum_notes(list(choices))
            rng = "；".join("`%s`%s" % (c, ("（%s）" % notes[c][0]) if c in notes else "")
                            for c in choices)
            eff = EFFECT_lookup(genum, name)
            add(gparam, name, label, "枚举", rng, "", dflt, eff)
        for e in (getattr(W, gparam, None) or []):
            if gparam == "PLANT_PARAM_META":
                name, lo, hi, step, label, dflt = e[0], e[1], e[2], e[3], e[5], e[4]
            elif len(e) >= 6:
                name, lo, hi, step, label = e[1], e[2], e[3], e[4], e[5]
                dflt = defs.get(name, "—")
            else:
                name, lo, hi, step, label = e[0], e[1], e[2], e[3], e[4]
                dflt = defs.get(name, "—")
            eff = EFFECT_lookup(gparam, name)
            add(gparam, name, label, "滑杆", "%g … %g（步长 %g）" % (lo, hi, step),
                _unit(name, required_map), dflt, eff)

    for k, lb in (getattr(W, "FLOWER_BOOL_META", None) or []):
        add("FLOWER_BOOL_META", k, lb, "布尔", "True / False", "",
            defs.get(k, True), "开⇒逐轮参数由枚数×轮数派生；关⇒4个轮间滑杆生效")
    for k, lb in (getattr(W, "ORGAN_TOGGLES", None) or []):
        add("ORGAN_TOGGLES", k, lb, "布尔", "True / False", "", defs.get(k, True),
            "关⇒该器官不建网格，相关参数不适用", )
    for k, dflt, lb in (getattr(W, "COLOR_META", None) or []):
        add("COLOR_META", k, lb, "颜色", '"H,S,L"（色相被色素族合法区间夹住）', "",
            dflt, "顶点基色 HSL")

    # 曲线 + 完备性闸必填键里 Web 控件没覆盖的（工程键）
    for k, w, rng, eff in EXTRA_CURVES:
        add("FLOWER_PARAM_META", k, k, w, rng, "", defs.get(k, "—"), eff)
    for name, it in required_map.items():
        if name not in seen:
            add(it.get("section", "PLANT_PARAM_META"), name, it.get("why", "")[:30],
                "工程键", "—", it.get("unit", ""), defs.get(name, "—"),
                "完备性闸必填（无 Web 控件）", )
    return rows


_EFFECT_CACHE = {}


def EFFECT_lookup(genum, name):
    """复用手册 EFFECT 表（gen_param_manual 模块级常量，按需 getattr）。"""
    import tools.gen_param_manual as G
    if not _EFFECT_CACHE:
        _EFFECT_CACHE["EFFECT"] = getattr(G, "EFFECT", {})
        _EFFECT_CACHE["LAYER"] = getattr(G, "LAYER_HINT", {})
    eff = _EFFECT_CACHE["EFFECT"].get("%s:%s" % (genum, name))
    if eff is None:
        eff = _EFFECT_CACHE["EFFECT"].get(name, _EFFECT_CACHE["LAYER"].get(genum, ""))
    return eff


def write_csv(rows, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=HEADERS)
        w.writeheader()
        for r in rows:
            w.writerow({h: r.get(h, "") for h in HEADERS})


def write_html(rows, preset_name, path):
    data = json.dumps(rows, ensure_ascii=False)
    html = HTML_TMPL.replace("__ROWS__", data).replace("__PRESET__", preset_name)
    Path(path).write_text(html, encoding="utf-8")


def coerce(name, widget, rng, value):
    """调研值 → 合法 preset 值；返回 (ok, value, msg)。"""
    v = value.strip()
    if widget == "滑杆":
        try:
            f = float(v)
        except ValueError:
            return False, v, "非数值"
        m = re.search(r"(-?[\d.]+)\s*…\s*(-?[\d.]+)", rng)
        if m:
            f = max(float(m.group(1)), min(float(m.group(2)), f))
        st = re.search(r"步长\s*([\d.]+)", rng)
        if st and float(st.group(1)) >= 1 and float(st.group(1)).is_integer():
            return True, int(round(f)), ""   # integer 键（internode_count 等）schema 要 int
        return True, f, ""
    if widget == "枚举":
        choices = [c for c in rng.replace("`", "").split("；") if c]
        choices = [c.split("（")[0].strip() for c in choices]
        if v in choices:
            return True, v, ""
        return False, v, "不在词表: %s" % "|".join(choices[:8])
    if widget == "布尔":
        s = v.lower()
        if s in ("true", "1", "是", "开", "yes"):
            return True, True, ""
        if s in ("false", "0", "否", "关", "no"):
            return True, False, ""
        return False, v, "布尔值无法识别"
    if widget == "颜色":
        if re.match(r'^"?-?\d+(\.\d+)?\s*,\s*[01]?(\.\d+)?\s*,\s*[01]?(\.\d+)?"?$', v):
            return True, v.strip('"'), ""
        return False, v, "应为 H,S,L"
    return True, v, ""  # 曲线/工程键原样


def apply_sheet(preset_path, csv_path, out_path=None, in_place=False):
    preset = json.loads(Path(preset_path).read_text("utf-8"))
    src = Path(csv_path)
    if src.suffix.lower() == ".json":
        # AI 填充文件：[{"键","调研值","出处"}] → 与同源生成的行合并
        fills = {e["键"]: e for e in json.loads(src.read_text("utf-8"))}
        rows = collect_rows(preset)
        # 先 baseline 垫底（现值/默认），AI 值后合并覆盖——AI 行优先于基线
        _baseline_fill(rows, preset, preset_path)
        for r in rows:
            e = fills.get(r["键"])
            if e:
                r["调研值"] = str(e.get("调研值", ""))
                r["出处"] = "%s(%s)" % (e.get("出处", ""), e.get("置信", "")) if e.get("置信") else e.get("出处", "")
    else:
        rows = list(csv.DictReader(open(csv_path, encoding="utf-8-sig")))
    report = {"preset": str(preset_path), "source": csv_path,
              "changed": [], "unchanged": [], "rejected": [], "skipped_wired": []}
    for r in rows:
        val = (r.get("调研值") or "").strip()
        if not val:
            continue
        if r.get("状态") != "已接线" or r["preset路径"].startswith("—"):
            report["skipped_wired"].append({"键": r["键"], "值": val,
                                            "原因": "未接线/UI旋钮/工程键，拍平不手写"})
            continue
        ok, v, msg = coerce(r["键"], r["控件"], r["取值域/枚举"], val)
        if not ok:
            report["rejected"].append({"键": r["键"], "值": val, "原因": msg})
            continue
        path = r.get("preset路径") or r["键"]
        cur = _preset_get(preset, *(path.split(".", 1) if "." in path else (None, r["键"])))
        _same = (str(cur) == str(v))
        if not _same:
            try:
                _same = (float(str(cur)) == float(str(v)))
            except (TypeError, ValueError):
                pass
        if _same:
            report["unchanged"].append(r["键"])
            continue
        segs = path.split(".")
        if len(segs) >= 2:
            tgt = preset.setdefault(segs[0], {})
            for _s in segs[1:-1]:
                nxt = tgt.get(_s)
                if not isinstance(nxt, dict):
                    nxt = {}
                    tgt[_s] = nxt
                tgt = nxt
            tgt[segs[-1]] = v
        else:
            preset[path] = v
        report["changed"].append({"路径": path, "旧": _fmt(cur), "新": _fmt(v),
                                  "出处": r.get("出处", ""), "控件": r["控件"]})
    dest = preset_path if in_place else (out_path or str(preset_path) + ".patched.json")
    Path(dest).write_text(json.dumps(preset, ensure_ascii=False, indent=2) + "\n", "utf-8")
    # 调研锚点登记：有真实出处（非 baseline）的调研值 ⇒ seed 抖动豁免（presets/<名>_anchors.json）
    _rej = {e["键"] for e in report["rejected"]}
    _new_anchors = {r["键"] for r in rows
                    if (r.get("调研值") or "").strip() and r.get("出处")
                    and str(r["出处"]).strip() != "baseline"
                    and not str(r.get("preset路径") or "").startswith("—")} - _rej
    _side = Path(preset_path).with_name(Path(preset_path).stem + "_anchors.json")
    _old = set()
    try:
        _old = set(json.loads(_side.read_text("utf-8")).get("anchors") or [])
    except Exception:
        pass
    _side.write_text(json.dumps({"anchors": sorted(_old | _new_anchors)},
                                ensure_ascii=False, indent=1) + "\n", "utf-8")
    report["anchors"] = sorted(_old | _new_anchors)
    report["written_to"] = str(dest)
    rp = Path(dest).with_suffix(".diff.json")
    rp.write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
    return report, rp, dest


def _seed_allow_names():
    """seed 变异白名单（数据层 plant.seed_variation.allow 的裸参数名集合）。"""
    d = json.loads((ROOT / "schemas" / "_param_defaults.json").read_text("utf-8"))
    return set(d.get("plant.seed_variation.allow") or [])


def _explicitly_written(preset, path, key):
    """该键是否被 preset 显式写出（按 preset路径 逐段下钻；未写 ⇒ 留给 seed 抖动）。"""
    parts = [x for x in str(path).split(".") if x] if "." in str(path) else [key]
    if any("（" in x for x in parts):        # "—（8770 UI 旋钮…）" 之类
        return True                          # 非 preset 键，不参与 seed 分层
    node = preset
    for seg in parts[:-1]:
        if not isinstance(node, dict) or seg not in node:
            return False
        node = node[seg]
    return isinstance(node, dict) and parts[-1] in node


# 已知引擎默认与 schema 区间冲突的键（数据层缺陷，修复前基线不预填；docs/197 待登记）
BASELINE_SKIP = {"leaf.stipule_direction"}


def _anchor_names(preset_path=None):
    """锚点 sidecar（presets/<名>_anchors.json）：有真出处、已被调研登记过的键。"""
    try:
        if not preset_path:
            return set()
        side = Path(preset_path).with_name(Path(preset_path).stem + "_anchors.json")
        return set(json.loads(side.read_text("utf-8")).get("anchors") or [])
    except Exception:
        return set()


def _baseline_fill(rows, preset=None, preset_path=None):
    """预填调研值：当前值优先，空则引擎默认；只填已接线行（UI旋钮/未接线/工程键留空）。

    seed 变异白名单键且 preset 未显式写出 ⇒ 跳过不填（留给种子 ±15% 抖动）。
    """
    allow = _seed_allow_names() if preset is not None else set()
    n = 0
    for r in rows:
        if r["状态"] != "已接线":
            continue
        if r["preset路径"] in BASELINE_SKIP:
            continue
        if allow and r["键"] in allow \
                and not _explicitly_written(preset, r["preset路径"], r["键"]):
            continue                         # 变异层：不写死，留给 seed
        v = str(r["当前值"]).strip()
        if not v or v == "—":
            v = str(r["引擎默认"]).strip()
        if not v or v == "—":
            continue
        if r["控件"] == "颜色":
            import re as _re
            t = _re.match(r"^\(?([\d.]+),\s*([\d.]+),\s*([\d.]+)\)?$", v)
            if t:
                v = "%s,%s,%s" % (t.group(1), t.group(2), t.group(3))
            elif not _re.match(r"^-?[\d.]+,\s*[01]?[\d.]*,\s*[01]?[\d.]*$", v):
                continue
        if r["控件"] == "滑杆":
            import re as _re2
            try:
                f = float(v)
            except ValueError:
                continue
            m2 = _re2.search(r"(-?[\d.]+)\s*…\s*(-?[\d.]+)", r["取值域/枚举"])
            if m2 and not (float(m2.group(1)) <= f <= float(m2.group(2))):
                continue  # 引擎默认越界（如 stipule_direction 25>1.0）＝数据层缺陷，留白待调研
        if r["控件"] == "枚举":
            choices = [c.split("（")[0].strip() for c in r["取值域/枚举"].replace("`", "").split("；") if c]
            low = {c.lower(): c for c in choices}
            if v.lower() not in low:
                continue          # 引擎默认与词表不一致 ⇒ 不预填，留白待调研
            v = low[v.lower()]
        if r["键"] in _anchor_names(preset_path):
            r["调研值"], r["出处"] = v, "锚点（调研值已登记，勿改）"
        else:
            r["调研值"], r["出处"] = v, "baseline"
        n += 1
    return n


PROMPT_RULES = """你是植物形态参数调研员。下面是 3D 植物引擎的 Web 控件总表（每项一条 3D 塑形指令）。
请针对物种【{name}（{species}）】逐项给出「调研值」与「出处」：

规则：
1. 只输出 JSON 数组，元素 {{"键":"…","调研值":"…","出处":"…","置信":"文献|推算|估计"}}；
2. 调研值必须落在该行取值域内 / 枚举必须命中词表原文（越界和编造会被程序拦截拒收）；
3. 只对有植物学依据的项填值：文献描述（花被枚数、叶长宽比、雄蕊群特征等）标「文献」；
   由文献量纲换算（如 cm→mm、比值）标「推算」；经验估计标「估计」；
4. 没有依据的项不要输出（保持 baseline 现值），宁缺勿编；
5. 出处写具体来源（《中国植物志》卷册/Flora of China 条目/标本照片编号），不许写"网上的"；
6. 「变异层」标了 seed±15% 的键最终都会被随机种子做 ±15% 后处理抖动（同种不同株）。
   你填的值 = 抖动中心：物种典型值照填，但要明白株间会有 ±15% 浮动；
   若该值是绝不能动的硬锚点（如绝对枚举类事实），请改填到非白名单键或说明。
""".format


def write_prompt(rows, name, out, preset=None):
    """导出 AI 填数任务书：仅已接线 + UI 相关说明，AI 返回 JSON 后走 --apply。"""
    import json as _json
    wired = [r for r in rows if r["状态"] == "已接线"]
    species = ""
    try:
        species = _json.loads((ROOT / "presets" / (name + ".json")).read_text("utf-8")).get("species_hint", "")
    except Exception:
        pass
    allow = _seed_allow_names()
    fields = ["键", "preset路径", "中文名", "控件", "取值域/枚举", "单位", "引擎默认", "当前值", "适用条件", "3D作用"]
    data = []
    for r in wired:
        d = {k: r.get(k, "") for k in fields}
        d["变异层"] = "seed±15%" if r["键"] in allow else ""
        # **基线占位 ≠ 调研值**（2026-11-25）：baseline 只是把默认值垫进表里，
        # 没有出处；这些行 AI 必须逐项给真值，不许沿用"当前值"。
        _o = str(r.get("出处") or "")
        d["调研状态"] = "基线占位（未调研，必须给真值）" if _o.strip() == "baseline" else ("已调研" if _o.strip() else "空白")
        data.append(d)
    (out / ("%s_prompt.json" % name)).write_text(
        _json.dumps({"species": species, "rows": data}, ensure_ascii=False, indent=1), "utf-8")
    md = [PROMPT_RULES(name=name, species=species or name),
          "数据见同目录 `%s_prompt.json`（rows 数组，每行含取值域/词表/当前值）。" % name,
          "7. 行里 `调研状态` 标「基线占位」＝ 该值只是引擎默认，**未被调研过**：必须逐项给出真值+出处，不许照抄当前值；标「已调研」的才可跳过。",
          "输出示例：", "```json",
          _json.dumps([{"键": "petal_count", "调研值": "9", "出处": "《中国植物志》30(1)：白玉兰花被片9",
                        "置信": "文献"}], ensure_ascii=False, indent=1), "```"]
    (out / ("%s_prompt.md" % name)).write_text("\n".join(md), "utf-8")
    return len(wired)


HTML_TMPL = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>调研工作表 · __PRESET__</title>
<style>
:root{color-scheme:light dark;--line:#8883;--req:#b45309;--bad:#b91c1c}
body{font:14px/1.5 system-ui,sans-serif;margin:0;padding:12px;background:Canvas;color:CanvasText}
header{display:flex;flex-wrap:wrap;gap:8px;align-items:center;position:sticky;top:0;
background:Canvas;padding:6px 0;border-bottom:1px solid var(--line);z-index:2}
h1{font-size:16px;margin:0 12px 0 0}
button,input[type=search]{font:inherit;padding:4px 10px;border:1px solid var(--line);
border-radius:6px;background:ButtonFace;color:ButtonText}
table{border-collapse:collapse;width:100%;margin-top:8px}
th,td{border:1px solid var(--line);padding:4px 6px;vertical-align:top;text-align:left}
th{position:sticky;top:44px;background:Canvas}
tr[data-req="1"] td:first-child{border-left:4px solid var(--req)}
tr.off{opacity:.45}
td input{width:110px;font:inherit;padding:2px 4px;border:1px solid var(--line);border-radius:4px;
background:Field;color:FieldText;width:100%;box-sizing:border-box}
td.src input{width:100%}
.tag{display:inline-block;padding:0 4px;border-radius:3px;font-size:12px;background:var(--req);color:#fff}
#tb{container-type:inline-size}
@container (max-width:900px){td:nth-child(6),th:nth-child(6),td:nth-child(14),th:nth-child(14){display:none}}
</style></head><body>
<header><h1>调研工作表 · __PRESET__</h1>
<button id="f-all">全部</button><button id="f-req">仅必填</button><button id="f-open">仅未填</button>
<input type="search" id="q" placeholder="搜索键/中文…">
<button id="exp">导出 CSV</button>
<input type="file" id="imp" accept=".csv" hidden><button id="impb">导入 CSV</button>
<span id="stat"></span></header>
<main id="tb" tabindex="0" role="region" aria-label="调研工作表数据表"></main>
<script>
const ROWS=__ROWS__, KEY='research_sheet___PRESET__';
const saved=JSON.parse(localStorage.getItem(KEY)||'{}');
const tb=document.getElementById('tb'), stat=document.getElementById('stat');
const t=document.createElement('table');
t.innerHTML='<thead><tr>'+['组','键','preset路径','中文名','控件','取值域/枚举','单位','引擎默认','当前值','必填','调研值','出处','状态','适用条件','3D作用'].map(h=>'<th>'+h+'</th>').join('')+'</tr></thead>';
const body=t.createTBody();
ROWS.forEach((r,i)=>{
  const tr=document.createElement('tr');
  tr.dataset.g=r['组']; tr.dataset.k=r['键'];
  if(r['必填']==='是') tr.dataset.req='1';
  if(r['状态']!=='已接线') tr.className='off';
  const cells=[r['组'],r['键']+(r['必填']==='是'?' <span class="tag">必填</span>':''),
    r['preset路径'],r['中文名'],r['控件'],r['取值域/枚举'],r['单位'],r['引擎默认'],r['当前值'],
    r['必填'],'','',r['状态'],r['适用条件'],r['3D作用']];
  tr.innerHTML=cells.map((c,j)=>{
    if(j===10) return `<td class="v"><input value="${saved[r['键']]?.v??(r['调研值']||'')}" data-k="${r['键']}" data-i="${i}" placeholder="调研值"></td>`;
    if(j===11) return `<td class="src"><input value="${saved[r['键']]?.src??(r['出处']||'')}" data-k="${r['键']}" data-src="${i}" placeholder="出处"></td>`;
    return '<td>'+c+'</td>';
  }).join('');
  body.appendChild(tr);
});
tb.appendChild(t);
function upd(){const n=ROWS.length,f=body.querySelectorAll('input[data-i]:not([placeholder=""]):not([value=""]),input[data-i][value]:not([value=""])').length;
stat.textContent=`已填 ${body.querySelectorAll('input[data-i]').filter?0:0}`;
let filled=0;body.querySelectorAll('input[data-i]').forEach(x=>{if(x.value)filled++});
stat.textContent=`共 ${ROWS.length} 项 / 已填 ${filled}`;}
body.addEventListener('input',e=>{const k=e.target.dataset.k;if(!k)return;
saved[k]=saved[k]||{};saved[k][e.target.dataset.i!==undefined?'v':'src']=e.target.value;
localStorage.setItem(KEY,JSON.stringify(saved));upd();});
function show(f){body.querySelectorAll('tr').forEach(tr=>{
  const filled=tr.querySelector('input[data-i]')?.value;
  let ok=true;
  if(f==='req')ok=tr.dataset.req==='1';
  if(f==='open')ok=!!filled;
  const q=document.getElementById('q').value.trim();
  if(q&&ok)ok=(tr.dataset.k+tr.children[3]?.textContent).toLowerCase().includes(q.toLowerCase());
  tr.style.display=ok?'':'none';});}
document.getElementById('f-all').onclick=()=>show('all');
document.getElementById('f-req').onclick=()=>show('req');
document.getElementById('f-open').onclick=()=>show('open');
document.getElementById('q').oninput=()=>show('all');
document.getElementById('exp').onclick=()=>{
  const heads=['组','键','preset路径','中文名','控件','取值域/枚举','单位','引擎默认','当前值','必填','调研值','出处','状态','适用条件','3D作用'];
  const lines=[heads.join(',')].concat(ROWS.map((r,i)=>{
    const iv=body.querySelector(`input[data-i="${i}"]`)?.value||'';
    const sv=body.querySelector(`input[data-src="${i}"]`)?.value||'';
    return heads.map(h=>{let c=h==='调研值'?iv:h==='出处'?sv:r[h]??'';
      return '"'+String(c).replaceAll('"','""')+'"';}).join(',');}));
  const blob=new Blob(['\ufeff'+lines.join('\n')],{type:'text/csv'});
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);
  a.download='__PRESET___research.csv';a.click();};
document.getElementById('impb').onclick=()=>document.getElementById('imp').click();
document.getElementById('imp').onchange=e=>{const f=e.target.files[0];if(!f)return;
  f.text().then(txt=>{const rows=txt.replace(/^\ufeff/,'').split('\n').map(l=>l.match(/("([^"]|"")*"|[^,]*)(,|$)/g)?.map(s=>s.replace(/^,|,$/,'').replace(/^"|"$/g,'').replaceAll('""','"')));
  const hi=rows[0]?.indexOf('键'),vi=rows[0]?.indexOf('调研值'),si=rows[0]?.indexOf('出处');
  rows.slice(1).forEach(r=>{if(!r||r.length<hi)return;const k=r[hi];
    const tr=[...body.querySelectorAll('tr')].find(x=>x.dataset.k===k);if(!tr)return;
    const iv=tr.querySelector('input[data-i]'),sv=tr.querySelector('input[data-src]');
    if(iv&&r[vi]!==undefined){iv.value=r[vi];saved[k]=saved[k]||{};saved[k].v=r[vi];}
    if(sv&&r[si]!==undefined){sv.value=r[si];saved[k]=saved[k]||{};saved[k].src=r[si];}});
  localStorage.setItem(KEY,JSON.stringify(saved));upd();});};
upd();
</script></body></html>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("preset")
    ap.add_argument("--out", default=None, help="输出目录（generate）")
    ap.add_argument("--apply", default=None, help="已填写的 CSV（apply）")
    ap.add_argument("--write", action="store_true", help="apply 后写 preset 副本")
    ap.add_argument("--in-place", action="store_true", help="直接写回原 preset（--write）")
    ap.add_argument("--prompt", action="store_true",
                    help="导出 AI 填数任务书（prompt.md + prompt.json），AI 按约束填调研值/出处后用 --apply <json> 回填")
    ap.add_argument("--audit", action="store_true",
                    help="调研完成度闸：输出「基线占位（未调研）」行清单；有占位则退出码 1")
    ap.add_argument("--baseline", action="store_true",
                    help="生成时预填调研值=preset现值/引擎默认（出处=baseline），调研时只覆盖有出处的行")
    args = ap.parse_args()

    preset_path = Path(args.preset)
    if not preset_path.exists():
        print("preset 不存在: %s" % preset_path)
        return 2
    preset = json.loads(preset_path.read_text("utf-8"))
    name = preset_path.stem

    if args.audit:
        rows = collect_rows(preset)
        _baseline_fill(rows, preset, preset_path)
        anchors = _anchor_names(preset_path)
        _wired = [r for r in rows if r["状态"] == "已接线"
                  and not str(r["preset路径"] or "").startswith("—")]
        _todo = [r for r in _wired if r["键"] not in anchors]
        print("调研闸：已接线可回填 %d 项 / 已调研 %d 项 / 基线占位 %d 项"
              % (len(_wired), len(_wired) - len(_todo), len(_todo)))
        print("（口径：此表是「当前生效值登记表」，按行算出处；一个物种真正必须外部输入的"
              "根事实约 17 项，其余由科/属众数、派生公式、风格档位、引擎 seed 生成"
              "——见 tools/preset_layer_audit.py）")
        for r in _todo[:20]:
            print("  未调研 %-32s 当前值=%s" % (r["键"], r["当前值"]))
        if _todo:
            print("⇒ 不通过：%d 项仍是引擎默认，必须补调研值+出处（--apply 登记后转为锚点）" % len(_todo))
            return 1
        print("⇒ 通过：全部已调研")
        return 0

    if args.apply:
        if not args.write:
            rep, rp, dest = apply_sheet(preset_path, args.apply)
        else:
            rep, rp, dest = apply_sheet(preset_path, args.apply,
                                        in_place=args.in_place)
        print("changed=%d unchanged=%d rejected=%d skipped=%d → %s / %s"
              % (len(rep["changed"]), len(rep["unchanged"]),
                 len(rep["rejected"]), len(rep["skipped_wired"]), dest, rp))
        for c in rep["changed"][:20]:
            print("  %s: %s → %s (%s)" % (c["路径"], c["旧"], c["新"], c["出处"] or "-"))
        for r in rep["rejected"][:10]:
            print("  [拒绝] %s = %s（%s）" % (r["键"], r["值"], r["原因"]))
        for r in rep["skipped_wired"][:10]:
            print("  [跳过] %s = %s（%s）" % (r["键"], r["值"], r["原因"]))
        print("下一步: python3 tools/plant_check.py %s" % dest)
        return 0

    out = Path(args.out or ("exports/%s_research" % name))
    out.mkdir(parents=True, exist_ok=True)
    rows = collect_rows(preset)
    if args.baseline:
        _n = _baseline_fill(rows, preset, preset_path)
        print("基线预填：%d 行（调研值=preset现值/引擎默认，出处=baseline）" % _n)
    if args.prompt:
        n = write_prompt(rows, name, out, preset)
        print("AI 任务书：%d 项已接线行 → %s_prompt.md / .json" % (n, name))
    n_req = sum(1 for r in rows if r["必填"] == "是")
    csv_p, html_p = out / ("%s_research.csv" % name), out / ("%s_research.html" % name)
    write_csv(rows, csv_p)
    write_html(rows, name, html_p)
    print("调研表：%d 项（必填 %d / 未接线 %d）" % (
        len(rows), n_req, sum(1 for r in rows if r["状态"] == "未接线")))
    print("  CSV : %s" % csv_p)
    print("  HTML: %s（浏览器打开，填调研值/出处，导出 CSV）" % html_p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
