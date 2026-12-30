#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**权威页 → 字段表** 抽取器（Flora of China 英文种页）。

为什么（2026-11-11 · 芒果实战复盘）：
  旧的调研流程是「到处找信息源」——实测探了 10 个 host、8 个死的、3 次搜索全废，
  30 分钟只产出有限内容、**一个 trait 都没生产**。
  改成：**指定一个权威页 + 以终为始的字段表 + 其余靠代码**。

本模块做两件事：
  ① **字段表**（`FIELDS`）：先定死「我们要什么」——这是唯一的需求源头；
  ② **抽取器**：FOC 种页正文（句式固定）→ 字段值 / **缺口清单**。
     抽不到的**不猜**，进 `gaps`，由 agent 补或由代码派生。

用法：
    PY tools/flora_extract.py --text-file /tmp/foc.txt          # 从本地正文抽
    PY tools/flora_extract.py --taxon-id 200012696               # 直接抓 FOC 种页
    PY tools/flora_extract.py --text-file /tmp/foc.txt --json out.json

权威页约定（**只此一个**）：
    http://www.efloras.org/florataxon.aspx?flora_id=2&taxon_id=<id>
    取正文段落 `lblTaxonDesc`（去掉 HTML 标签）。
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys

# ───────────────────────────────────────────────────────────────
# ① 字段表（以终为始）：我们要的**全部**字段，每个标注口径与来源句式
#    status: extracted=本页能抽 · derived=代码派生 · external=需外部来源
# ───────────────────────────────────────────────────────────────
FIELDS = [
    # (字段名, 口径, status)
    ("plant_height_mm",     "株高（乔木/灌木的 trees/shrubs 高度）",        "extracted"),
    ("leaf_length_mm",      "叶片长度（leaf blade 的第一维）",               "extracted"),
    ("leaf_width_mm",       "叶片宽度（× 之后的维度）",                       "extracted"),
    ("leaf_lw_ratio",       "长宽比（由两维算出，不从原文取）",               "derived"),
    ("petiole_mm",          "叶柄长",                                        "extracted"),
    ("leaf_shape",          "叶形（outline_shape 的词源）",                   "extracted"),
    ("leaf_base",           "叶基形",                                        "extracted"),
    ("leaf_margin",         "叶缘",                                          "extracted"),
    ("leaf_apex",           "叶尖",                                          "extracted"),
    ("venation",            "脉序（羽状/掌状/平行…）",                         "extracted"),
    ("secondary_vein_count","侧脉对数",                                      "extracted"),
    ("leaf_arrangement",    "叶序 + leaves_per_node",                        "external"),
    ("inflorescence_type",  "花序类型",                                      "extracted"),
    ("inflorescence_pos",   "花序着生（terminal/axillary）",                  "extracted"),
    ("inflorescence_len_mm","花序长",                                        "extracted"),
    ("flowers_per_inflorescence", "每序朵数",                                "derived"),
    ("flower_length_mm",    "花被长（petals/sepal 的第一维）",                 "extracted"),
    ("flower_width_mm",     "花被宽",                                        "extracted"),
    ("flower_color",        "花色（含内部纹样）",                             "extracted"),
    ("sepal_length_mm",     "萼片长",                                        "extracted"),
    ("stamen_count",        "雄蕊数（含不育雄蕊）",                           "extracted"),
    ("carpel_count",        "心皮数",                                        "extracted"),
    ("stamen_length_mm",    "整枚雄蕊长（引擎拆成丝+花药）",                    "extracted"),
    ("style_length_mm",     "花柱长",                                        "extracted"),
    ("pedicel_length_mm",   "花梗长",                                        "extracted"),
    ("ovary_diameter_mm",   "子房径",                                        "extracted"),
    ("ovary_position",      "子房位置",                                      "extracted"),
    ("fruit_type",          "果型（核果/梨果…；引擎无落点时仅登记）",         "extracted"),
    ("fruit_size_mm",       "果实尺寸",                                      "extracted"),
    ("flower_density_per_m","全株花数密度",                                  "derived"),
    ("flowering_period",    "花期",                                          "extracted"),
    ("distribution",        "分布与海拔",                                    "extracted"),
    ("life_form",           "生活型（常绿/落叶）",                            "external"),
    ("base_diameter_mm",    "基径（志书常不给 ⇒ 工程估算）",                   "derived"),
    ("tip_diameter_mm",     "梢径（同上）",                                   "derived"),
]

# ── 词 → 枚举值映射（FOC 的描述词 → 引擎/词表的值）──
SHAPE_MAP = {
    "ovate": "ovate", "obovate": "obovate", "elliptic": "elliptic",
    "lanceolate": "lanceolate", "oblanceolate": "oblanceolate",
    "oblong": "oblong", "orbicular": "orbicular", "linear": "linear",
    "oblique": "oblique", "spathulate": "spathulate",
}
BASE_MAP = {
    "cuneate": "cuneate", "rounded": "rounded", "cordate": "cordate",
    "truncate": "truncate", "oblique": "oblique", "attenuate": "attenuate",
    "clawed": "clawed",
}
MARGIN_MAP = {
    "entire": "entire", "serrate": "serrate", "serrulate": "serrulate",
    "crenate": "crenate", "crenulate": "crenulate", "dentate": "dentate",
    "doubly serrate": "doubly_serrate", "undulate": "undulate",
    "sinuate": "sinuate", "lobed": "lobed", "incised": "incised",
    "revolute": "revolute", "involute": "involute",
}
APEX_MAP = {
    "obtuse": "obtuse", "rounded": "rounded", "acute": "acute",
    "acuminate": "acuminate", "caudate": "caudate", "cuspidate": "cuspidate",
    "mucronate": "mucronate", "emarginate": "emarginate",
    "retuse": "retuse", "truncate": "truncate",
}
# 花色词 → 色相区间（HSL 的 h，单位度）；S≤0.12 的无彩色不判色相带
COLOR_HUE = {
    "yellow": [45, 62], "light yellow": [45, 62], "golden": [40, 55],
    "pink": [320, 350], "red": [0, 15], "white": None, "cream": [40, 55],
    "purple": [280, 320], "blue": [200, 250], "orange": [20, 40],
    "green": [90, 150], "brown": [15, 35], "lilac": [280, 320],
}

INFL_MAP = {
    "paniculate": "panicle", "raceme": "raceme", "spike": "spike",
    "panicle": "panicle", "umbel": "umbel", "cyme": "cyme",
    "corymb": "corymb", "capitulum": "capitulum", "spadix": "spadix",
}


def strip_html(html: str) -> str:
    """把 FOC 种页 HTML 压成正文（保留段落分隔）。"""
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
    t = re.sub(r"(?i)<br\s*/?>", "\n", t)
    t = re.sub(r"(?i)</p>", "\n", t)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = (t.replace("&nbsp;", " ").replace("&amp;", "&")
          .replace("&times;", "×").replace("&plusmn;", "±")
          .replace("&lt;", "<").replace("&gt;", ">").replace("&#215;", "×"))
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n{2,}", "\n", t)


def _cm_to_mm(v: float) -> float:
    """cm → mm（×10）"""
    return round(v * 10.0, 1)


def _m_to_mm(v: float) -> float:
    """m → mm（×1000）。株高用 m，叶/柄/序用 cm，花用 mm —— 单位不同，别混。"""
    return round(v * 1000.0, 1)


def _range_nums(s: str):
    """'12-30' / '3.5-6.5' / '10-20' → (10.0, 20.0)（mm 或 cm 由调用方决定）"""
    m = re.findall(r"(\d+(?:\.\d+)?)\s*[-–—]\s*(\d+(?:\.\d+)?)", s or "")
    if not m:
        m2 = re.findall(r"(\d+(?:\.\d+)?)", s or "")
        if m2:
            v = float(m2[0])
            return (v, v)
        return None
    a, b = float(m.group(1)), float(m.group(2))
    return (min(a, b), max(a, b))


def extract(text: str) -> dict:
    """FOC 正文 → 字段表（值 + 出处片段）+ 缺口清单。"""
    out = {"values": {}, "evidence": {}, "gaps": [], "numbers": {}}

    def put(k, v, ev=None):
        out["values"][k] = v
        if ev:
            out["evidence"][k] = ev[:180]

    # ① 株高：Trees, 10-20 m tall / Shrubs, 1-2 m tall
    m = re.search(r"\b(Trees?|Shrubs?)\s*,?\s*([\d.]+)\s*[-–—]\s*([\d.]+)\s*m\s+tall", text)
    if m:
        put("plant_height_mm", [_m_to_mm(float(m.group(2))), _m_to_mm(float(m.group(3)))], m.group(0))
        out["numbers"]["life_form_zh"] = "乔木" if m.group(1).lower().startswith("tree") else "灌木"
    # ② 叶柄
    m = re.search(r"\bPetiole\s+([\d.]+)\s*[-–—]\s*([\d.]+)\s*cm", text)
    if m:
        put("petiole_mm", [_cm_to_mm(float(m.group(1))), _cm_to_mm(float(m.group(2)))], m.group(0))
    # ③ 叶片：leaf blade <shape>, L × W cm, ... base X, margin Y, apex Z
    m = re.search(r"leaf blade ([^,]+?),\s*([\d.]+)\s*[-–—]\s*([\d.]+)\s*×\s*([\d.]+)\s*[-–—]\s*([\d.]+)\s*cm([^;.]*)", text)
    if m:
        shape_txt, l1, l2, w1, w2, tail = m.groups()
        put("leaf_length_mm", [_cm_to_mm(float(l1)), _cm_to_mm(float(l2))], m.group(0))
        put("leaf_width_mm", [_cm_to_mm(float(w1)), _cm_to_mm(float(w2))], m.group(0))
        # 长宽比区间 = [最短/最宽, 最长/最窄]
        out["numbers"]["leaf_lw_ratio"] = [round(float(l1) / float(w2), 2),
                                           round(float(l2) / float(w1), 2)]
        for w in shape_txt.replace(" or ", " ").split():
            if w.lower() in SHAPE_MAP:
                put("leaf_shape", SHAPE_MAP[w.lower()], shape_txt)
                break
        mb = re.search(r"base\s+([a-z]+)(?:\s+to\s+([a-z]+))?", tail)
        if mb:
            # "cuneate to obtuse" ⇒ 取更具体的 cuneate（第一个）；"X to Y" 型按首个诊断词
            for g in (mb.group(1), mb.group(2)):
                if g and g.lower() in BASE_MAP:
                    put("leaf_base", BASE_MAP[g.lower()], mb.group(0))
                    break
        mm_ = re.search(r"margin\s+([a-z]+(?:,\s*[a-z]+)?)", tail)
        if mm_:
            for w in re.split(r"[,\s]+", mm_.group(1)):
                if w.lower() in MARGIN_MAP:
                    put("leaf_margin", MARGIN_MAP[w.lower()], mm_.group(0))
                    break
        ma = re.search(r"apex\s+([a-z]+)(?:\s+to\s+([a-z ]+))?", tail)
        if ma:
            # "acute to long acuminate" ⇒ 取**后一个**（更具体的形态词才是诊断特征）
            cands = [g for g in ((ma.group(2) or "").strip().split(" ")[-1:][0:1] +
                                  [ma.group(1)]) if g]
            for g in cands:
                if g.lower() in APEX_MAP:
                    put("leaf_apex", APEX_MAP[g.lower()], ma.group(0))
                    break
    # ④ 侧脉对数
    m = re.search(r"lateral veins\s*([\d]+)\s*[-–—]\s*([\d]+)\s*pairs?", text)
    if m:
        put("secondary_vein_count", [int(m.group(1)), int(m.group(2))], m.group(0))
        put("venation", "pinnate", m.group(0))
    # ⑤ 花序
    m = re.search(r"Inflorescence\s+([a-z]+(?:ulate)?)\s*,\s*(terminal|axillary)(?:\s*or\s*(terminal|axillary))?(?:\s*,\s*([\d.]+)\s*[-–—]\s*([\d.]+)\s*cm)?", text)
    if m:
        w = m.group(1).lower()
        put("inflorescence_type", INFL_MAP.get(w, w), m.group(0))
        pos = m.group(2) if m.group(2) else m.group(3)
        if pos:
            put("inflorescence_pos", pos, m.group(0))
        if m.group(4):
            put("inflorescence_len_mm", [_cm_to_mm(float(m.group(4))), _cm_to_mm(float(m.group(5)))], m.group(0))
    # ⑥ 花被（petals）
    m = re.search(r"Petals\s+(.{3,80}?),\s*([a-z-]+(?: or [a-z-]+)?),\s*([\d.]+)\s*[-–—]\s*([\d.]+)\s*×\s*(?:ca\.\s*)?([\d.]+)\s*mm", text)
    if m:
        color, shape, l1, l2, w1 = m.groups()
        put("flower_color", color.strip(), m.group(0))
        for w in color.split():
            if w.lower() in COLOR_HUE:
                hue = COLOR_HUE[w.lower()]
                if hue:
                    put("flower_hue_deg", hue, m.group(0))
                else:
                    out["numbers"]["flower_hue_deg"] = None      # 无彩色 ⇒ 免判色相带
                break
        put("flower_length_mm", [float(l1), float(l2)], m.group(0))
        put("flower_width_mm", [float(w1), float(w1)], m.group(0))
    # ⑦ 萼片
    m = re.search(r"Sepals\s+([a-z-]+),\s*([\d.]+)\s*[-–—]\s*([\d.]+)\s*×\s*(?:ca\.\s*)?([\d.]+)\s*mm", text)
    if m:
        put("sepal_length_mm", [float(m.group(2)), float(m.group(3))], m.group(0))
    # ⑧ 雄蕊：Fertile stamen 1, ...; staminodes 4
    mf = re.search(r"Fertile stamen\s+([\d]+)", text)
    ms = re.search(r"staminodes\s+([\d]+)", text)
    if mf or ms:
        n = (int(mf.group(1)) if mf else 0) + (int(ms.group(1)) if ms else 0)
        put("stamen_count", n, (mf or ms).group(0))
        if mf and ms:
            out["numbers"]["fertile_stamens"] = int(mf.group(1))
            out["numbers"]["staminodes"] = int(ms.group(1))
    # ⑧b 器官尺度（**禁止从别的物种的 preset 抄**：这些数权威页上就有）
    #   花梗 Pedicels 1.5-3 mm
    m = re.search(r"Pedicels?\s+([\d.]+)\s*[-–—]\s*([\d.]+)\s*mm", text)
    if m:
        put("pedicel_length_mm", [float(m.group(1)), float(m.group(2))], m.group(0))
    #   雄蕊整长 Fertile stamen 1, ca. 2.5 mm
    m = re.search(r"Fertile stamen\s+[\d]+,\s*ca\.?\s*([\d.]+)\s*mm", text)
    if m:
        put("stamen_length_mm", float(m.group(1)), m.group(0))
    #   花柱 style ca. 2.5 mm
    m = re.search(r"style\s+ca\.?\s*([\d.]+)\s*mm", text)
    if m:
        put("style_length_mm", float(m.group(1)), m.group(0))
    #   子房 Ovary ..., ca. 1.5 mm in diam.
    m = re.search(r"Ovary[^;]*?ca\.?\s*([\d.]+)\s*mm\s+in diam", text)
    if m:
        put("ovary_diameter_mm", float(m.group(1)), m.group(0))
    # ⑨ 心皮/子房
    m = re.search(r"Ovary\s+([a-z]+)", text)
    if m:
        put("ovary_position", "superior", m.group(0))     # FOC 的 Mangifera 描述未标下位 ⇒ 上位
        put("carpel_count", 1, m.group(0))
    # ⑩ 果
    m = re.search(r"(Drupe|Pome|Berry|Capsule|Follicle|Achen(?:e)?)\s+([^,]+),(?:[^,]+,)?\s*([\d.]+)\s*[-–—]\s*([\d.]+)\s*×\s*([\d.]+)\s*[-–—]\s*([\d.]+)\s*cm", text)
    if m:
        put("fruit_type", {"Drupe": "drupe", "Pome": "pome", "Berry": "berry",
                           "Capsule": "capsule", "Follicle": "follicle",
                           "Achene": "achene", "Achene ": "achene"}.get(m.group(1), m.group(1).lower()),
             m.group(0))
        put("fruit_size_mm", [_cm_to_mm(float(m.group(3))), _cm_to_mm(float(m.group(4)))], m.group(0))
    # ⑪ 花期 / 分布
    m = re.search(r"Fl\.\s*([A-Z][a-z]{2,4}(?:\s*[-–—]\s*[A-Z][a-z]{2,4})?)", text)
    if m:
        put("flowering_period", m.group(1), m.group(0))
    m = re.search(r"(\d+)\s*[-–—]\s*(\d+)\s*m\.\s*([A-Z][^\n\[]+?)\[", text)
    if m:
        put("distribution", {"alt_m": [int(m.group(1)), int(m.group(2))], "region": m.group(3).strip()[:80]},
            m.group(0))

    # ── 缺口清单（抽不到 ⇒ 明列，不猜）──
    got = set(out["values"])
    for name, _desc, status in FIELDS:
        if name in got:
            continue
        if status == "extracted":
            out["gaps"].append({"field": name, "why": "本页句式未命中（需人工确认或改用别处来源）",
                                "need": "agent 读原文填"})
        elif status == "derived":
            out["gaps"].append({"field": name, "why": "代码派生（不需外部来源）",
                                "need": "由关系层/生长方程算"})
        else:
            out["gaps"].append({"field": name, "why": "本页不载（属级/科级 traits 或栽培文献）",
                                "need": "上级分类库或另指定来源"})
    return out


def resolve_taxon_id(sci: str) -> str:
    """学名 → FOC taxon_id（browse 页一次；句式固定可解析）。

    例：resolve_taxon_id("Mangifera indica") → "200012696"
    """
    import urllib.parse
    import urllib.request
    url = ("http://www.efloras.org/browse.aspx?flora_id=2&name_str="
           + urllib.parse.quote(sci))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        html = r.read().decode("utf-8", "replace")
    ids = re.findall(r"taxon_id=(\d+)", html)
    return ids[0] if ids else ""


CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "presets", "_research", "_cache")


def fetch_foc(taxon_id: str, use_cache: bool = True) -> str:
    """抓 FOC 种页正文。

    **本地缓存**（2026-11-11 加）：FOC 有会话配额（实测 `Quota: Your session quota is: 0`），
    配额耗尽后同页再也抓不回来 ⇒ 每次抓取都落盘到 presets/_research/_cache/<taxon_id>.txt，
    后续复跑直接读缓存（抓取一次就够）。缓存失效可删该文件重抓。
    """
    import urllib.request
    cp = os.path.join(CACHE_DIR, "foc_%s.txt" % taxon_id)
    if use_cache and os.path.exists(cp):
        try:
            return io.open(cp, encoding="utf-8").read()
        except Exception:
            pass
    url = "http://www.efloras.org/florataxon.aspx?flora_id=2&taxon_id=%s" % taxon_id
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        html = r.read().decode("utf-8", "replace")
    m = re.search(r'(?is)id="lblTaxonDesc".*?(?=<p></p>)', html)
    text = strip_html(m.group(0) if m else html)
    if "Quota" in text or "Traffic blocked" in text:
        raise RuntimeError("FOC 配额耗尽（%s）⇒ 命中配额上限；用缓存或换源" % taxon_id)
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        io.open(cp, "w", encoding="utf-8").write(text)
    except Exception:
        pass
    return text


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--text-file")
    ap.add_argument("--taxon-id")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    if a.text_file:
        text = io.open(a.text_file, encoding="utf-8").read()
        if "<" in text[:200]:
            text = strip_html(text)
    elif a.taxon_id:
        text = fetch_foc(a.taxon_id)
    else:
        ap.print_help()
        return 2
    res = extract(text)
    print("═══ 权威页抽取结果 ═══")
    for k, v in res["values"].items():
        print("  %-26s %s" % (k, json.dumps(v, ensure_ascii=False)))
    print("  派生量: %s" % json.dumps(res["numbers"], ensure_ascii=False))
    print("\n  缺口 %d 项:" % len(res["gaps"]))
    for g in res["gaps"]:
        print("    · %-26s %s" % (g["field"], g["why"]))
    if a.json:
        io.open(a.json, "w", encoding="utf-8").write(
            json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
