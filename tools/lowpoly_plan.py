#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**低模路径规划**（判断入口）：一个 preset 要走低模，先跑这条命令。

agent 不用再猜三件事，本工具直接打印：
  ① 走哪条线：`leaf.leaf_mode` = mesh（实体叶 → PLY）/ quad（方片叶 → OBJ + 贴图）
  ② 五个杠杆各开到什么程度（值 = 0 就是没开，跑的是旧行为全分辨率）
  ③ 下一条命令敲什么（按有没有调研卡自动选链，并把正确的开关带全）

口径（docs/193-lowpoly-workflow.md · 权威 docs/148 / docs/147 / docs/159）：
  低模不是减枝减面，是「截面边数 → 轴向环数 → 法线补偿 → 细圆柱条带 → 最后减面」
  按顺序拧。减枝会让冠变空；减面不减拓扑会漏面加厚。

用法:
    PY tools/lowpoly_plan.py <preset>                 # preset 名或 json 路径
    PY tools/lowpoly_plan.py <preset> --decimate 0.25 # 按指定减面比给命令
    PY tools/lowpoly_plan.py <preset> --json          # 机读

退出码: 0 = 可走低模；2 = 有阻塞（preset 读不到 / quad 缺贴图 / 参数非法）
"""
from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRESETS = ROOT / "presets"
CARDS = PRESETS / "_research"

# 四个数据层杠杆（第五个是 CLI 减面，法线补偿由导出器自动做）
LEVERS = [
    {"key": "twig_sides", "no": "1", "name": "截面边数", "unit": "",
     "where": "engine/stem/stem.py:1125,1693",
     "desc": "圆管环向分段；-1 = 按枝径自动反算（默认）；0 = 关闭（退回按主轴边数）", "rec": -1},
    {"key": "axial_spacing_mm", "no": "2", "name": "轴向采样间距", "unit": "mm",
     "where": "engine/stem/stem.py:1606",
     "desc": "每根枝按 长度/该间距 算环数；-1 = 按曲率自动反算（默认）；0 = 全株统一（旧行为）", "rec": -1},
    {"key": "ribbon_diameter_mm", "no": "4", "name": "细枝条带阈值", "unit": "mm",
     "where": "engine/stem/stem.py:1675",
     "desc": "直径 ≤ 该值的枝用 2 顶点/环 条带代替圆管；-1 = 按画面投影宽自动定阈值（默认）；0 = 不用条带", "rec": -1},
    {"key": "ribbon_axial_spacing_mm", "no": "4", "name": "条带轴向间距", "unit": "mm",
     "where": "engine/stem/stem.py:1688",
     "desc": "只对条带加密，不影响圆管/树干；0 = 沿用 axial_spacing_mm", "rec": 150},
]

PY = "/opt/homebrew/bin/python3"


def load_preset(name):
    """name 可以是 'ginkgo_ancient_low' 也可以是 'presets/xxx.json'。"""
    p = Path(name)
    if not p.is_absolute():
        if str(p).endswith(".json"):
            p = ROOT / p
            slug = p.stem
        else:
            p = PRESETS / (name + ".json")
            slug = name
    else:
        slug = p.stem
    if not p.exists():
        return None, slug, str(p)
    try:
        return json.load(io.open(p, encoding="utf-8")), slug, str(p)
    except Exception:
        return None, slug, str(p)


def _val(d, key):
    """低模参数写在 preset 的 stem 顶层（工具层 _apply_stem 再映射到 AssemblyParams）。"""
    st = d.get("stem") or {}
    v = st.get(key)
    if v is None and isinstance(st.get("assembly"), dict):
        v = st["assembly"].get(key)
    return v


def _on(v):
    """-1 = 自适应密度（docs/193 §2.11），按开启计；显式负值以外的 -1 之外的负数由 blockers 报。"""
    try:
        return float(v or 0) != 0
    except (TypeError, ValueError):
        return False


def analyze(d, slug, decimate=None, dpath=""):
    lf = d.get("leaf") or {}
    mode = str(lf.get("leaf_mode") or "mesh").lower()
    line = "quad" if mode == "quad" else "mesh"
    tex = lf.get("quad_tex") or lf.get("quad_texture")

    # 档位：C 档（无枝草本/鳞茎/莲座）没有可优化枝干，杠杆 1/2/4 的"未开"不算缺陷
    tier = None
    try:
        import sys as _sys
        _sys.path.insert(0, str(Path(__file__).resolve().parent))
        from lowpoly_variant import tier_of as _tier_of
        tier = _tier_of(d.get("stem") or {})[0]
    except Exception:
        tier = None

    # 未显式写的三个自适应键，数据层默认 -1（自动档，docs/193 §2.11）；工具层须能看到该默认
    AUTO_DEFAULTS = {"twig_sides", "axial_spacing_mm", "ribbon_diameter_mm"}
    levers, blockers, warnings = [], [], []
    for L in LEVERS:
        v = _val(d, L["key"])
        if v is None and L["key"] in AUTO_DEFAULTS:
            v = -1
        on = _on(v)
        levers.append({
            "no": L["no"], "key": L["key"], "name": L["name"],
            "value": ("自动" if v == -1 else v),
            "on": on, "unit": L["unit"], "where": L["where"],
            "desc": L["desc"], "rec": L["rec"],
        })
        if not on and tier != "C":
            warnings.append("杠杆 %s（%s）未开：%s 建议 %s%s" %
                            (L["no"], L["name"], L["key"],
                             L["rec"], L["unit"]))
    # 取值合法性（INV-10 口径）
    ts = _val(d, "twig_sides")
    if ts is not None:
        try:
            tv = float(ts)
            if tv != -1 and tv and not (3 <= tv <= 36):
                blockers.append("twig_sides=%s 越界（INV-10 要求 -1 / 0 / [3,36]）" % ts)
        except (TypeError, ValueError):
            blockers.append("twig_sides 不是数字：%r" % (ts,))

    if line == "quad" and not tex:
        blockers.append("leaf_mode=quad 但没有 leaf.quad_tex ⇒ 方片无贴图，导出无意义")

    # 花方片：quad 与实体 lowpoly 互斥；整株缺省/旧 mesh 一律按 lowpoly。
    fq = d.get("flower_quad_tex") or (d.get("flower") or {}).get("quad_tex")
    fsz = d.get("flower_quad_size_mm") or (d.get("flower") or {}).get("quad_size_mm")
    fwf = str(d.get("flower_workflow") or (d.get("flower") or {}).get("workflow")
              or "lowpoly").strip().lower()
    if fwf == "mesh":
        fwf = "lowpoly"
    flower = {"workflow": fwf, "has_quad_tex": bool(fq), "size_mm": fsz}
    if line == "quad" and (fq or fsz) and fwf != "quad":
        warnings.append("花方片键不参与：当前花朵工作流为 lowpoly（整株默认），"
                        "如需花卡请显式写 flower_workflow=\"quad\"")

    # 表面干净度（不是五杠杆之一，但会毁掉低模观感）：节环隆起
    ring = _val(d, "node_ring_count")
    try:
        rv = int(float(ring)) if ring is not None else None
    except (TypeError, ValueError):
        rv = None
    surface = {"value": ring, "count": rv, "on": bool(rv and rv > 0)}
    if surface["on"]:
        surface["hint"] = ("每个叶痕加 %d 圈隆起来（幅度=半径×stem.coef.node_ring_depth，宽度=节间×"
                           "stem.coef.node_ring_width_frac）⇒ 低面数管会变成一节一节的腊肠形；"
                           "该物种真实无节环就写 stem.node_ring_count=0" % rv)
    elif rv == 0:
        surface["hint"] = "已关（preset 写 0）—— 管面连续光滑，低模首选"
    else:
        surface["hint"] = "未写 ⇒ 回落 schema 默认值（1 = 有节环）；低模物种多数应显式写 0"

    card_hit = None
    for cand in (slug, slug.replace("_low", ""), slug.replace("_quad", "")):
        c = CARDS / (cand + ".json")
        if c.exists():
            card_hit = cand
            break

    dec = decimate if decimate not in (None, "", "1", 1, 1.0, "1.0") else None
    dec_txt = str(dec) if dec else "0.25"

    if line == "quad":
        cmds = ["%s tools/plant_export_quad.py %s --leaf-lod 12%s" %
                (PY, slug, (" --decimate " + dec_txt) if dec_txt else " ")]
        pipeline = "OBJ + MTL + PNG（plant_export_quad.py），无 PLY"
        note_tail = ("出图：Blender 调 tools/plant_render_quad.py"
                     "（完整调用抄 tools/plant_chain.py:540）")
    else:
        cmds = ["%s tools/plant_produce.py %s --decimate %s" % (PY, slug, dec_txt)]
        pipeline = "PLY（plant_produce.py → plant_export.py），顶点色无 UV"
        note_tail = "出图：plant_produce 自带 --cinematic 渲染"

    if card_hit:
        chain = "有调研卡 presets/_research/%s.json ⇒ 可走全自动链" % card_hit
        cmds = ["%s tools/plant_chain.py %s --deliver --decimate %s" % (PY, slug, dec_txt)]
        note_tail = "plant_chain 会按 leaf_mode 自动分流 mesh/quad，无需再判断"
    else:
        chain = "无调研卡 ⇒ plant_chain 会在第一步 needs_llm 退出 4，改用下一条命令"

    return {
        "preset": slug, "path": dpath,
        "line": line, "pipeline": pipeline, "tex": tex,
        "levers": levers, "blockers": blockers, "warnings": warnings,
        "research_card": card_hit, "chain": chain,
        "next_cmd": cmds[0], "note": note_tail,
        "decimate": dec_txt,
        "surface": surface,
        "flower": flower,
        "ok": not blockers,
    }


def render(r):
    out = []
    out.append("低模路径规划 · %s" % r["preset"])
    out.append("=" * 56)
    out.append("[线路] %s → %s" % ("quad 方片叶" if r["line"] == "quad" else "实体叶",
                                  r["pipeline"]))
    if r["tex"]:
        out.append("       贴图 %s" % r["tex"])
    out.append("")
    out.append("[五杠杆]")
    for L in r["levers"]:
        mark = "ON " if L["on"] else "OFF"
        if L["value"] is None:
            vtxt = "未写"
        elif L["value"] == "自动":
            vtxt = "自动"
        elif L["on"]:
            vtxt = ("%g" % float(L["value"])) + L["unit"] if isinstance(L["value"], (int, float)) \
                else str(L["value"]) + L["unit"]
        else:
            vtxt = str(L["value"]) + L["unit"]
        out.append("  %s %-12s %-26s = %-8s [%s]  %s" %
                   (L["no"], L["name"], L["key"], vtxt, mark, L["where"]))
    out.append("  3 法线补偿     导出的 vn（理想圆管法线）  = 自动    [ALW]  导出器负责，无需参数")
    out.append("  5 QEM 减面     --decimate                   = %-8s [需手给] engine/mesh/decimate.py"
               % r["decimate"])
    out.append("")
    if r["warnings"]:
        out.append("[未开项] 这些是 0/未写，跑的是旧行为，不是低模")
        for w in r["warnings"]:
            out.append("  · " + w)
        out.append("")
    if r["blockers"]:
        out.append("[阻塞]")
        for b in r["blockers"]:
            out.append("  ! " + b)
        out.append("")
    if r.get("surface"):
        sv = r["surface"]
        stxt = "未写" if sv["value"] is None else str(sv["value"])
        out.append("[表面] 枝干节环  stem.node_ring_count = %-6s [%s]  %s" %
                   (stxt, "有" if sv["on"] else "无",
                    "engine/stem/stem.py:705"))
        out.append("        " + sv["hint"])
        out.append("")
    out.append("[链路] " + r["chain"])
    out.append("")
    out.append("[下一步]")
    out.append("  " + r["next_cmd"])
    out.append("  " + r["note"])
    out.append("")
    out.append("[验收] 生成后必须过")
    out.append("  %s engine/qa/mesh_budget_check.py %s    # R1 重复顶点≤0.1%% · R3 非流形边=0 · R7 每叶≤1200" % (PY, r["preset"]))
    out.append("  %s tools/plant_check.py %s              # 完备性 / 合法性 / 冲突 / 死键" % (PY, r["preset"]))
    out.append("")
    out.append("结论：%s" % ("可走低模" if r["ok"] else "有阻塞，先按上面 [!] 修 preset"))
    return "\n".join(out)


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    decimate = None
    js = False
    names = []
    a = list(argv)
    while a:
        x = a.pop(0)
        if x == "--decimate":
            decimate = a.pop(0) if a else None
        elif x == "--json":
            js = True
        elif x.startswith("-"):
            print("未知参数 %s" % x)
            return 1
        else:
            names.append(x)
    if not names:
        print(__doc__)
        return 1

    rc = 0
    results = []
    for n in names:
        d, slug, dpath = load_preset(n)
        if not d:
            print("读不到 preset: %s（路径 %s）" % (n, dpath))
            rc = 2
            continue
        r = analyze(d, slug, decimate=decimate, dpath=dpath)
        results.append(r)
        if not r["ok"]:
            rc = 2
    if js:
        print(json.dumps(results if len(results) > 1 else (results[0] if results else {}),
                         ensure_ascii=False, indent=1))
    else:
        for r in results:
            print(render(r))
            print("")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
