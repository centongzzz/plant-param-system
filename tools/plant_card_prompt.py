#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**quad 贴图卡片 · 生图提示词生成 + α 卡落盘衔接**（2026-11-12）。

背景：quad 低模线的叶/花是 α-cutout 方片，细节交给贴图。既有管线只做
「黑底/白底图 → RGBA + meta」（plant_leaf_quad.py / split_plant_cards.py），
最前面的「出一张物种叶/花黑底图」一直靠人找照片。本脚本补这一段：

    调研卡 presets/_research/<slug>.json + preset
      → 拼叶卡 / 花卡的**生图提示词**（形态·色·朝向·纯黑底，事实只取自卡与 preset）
      → agent 按提示词调生图模型，把结果存成 <slug>_leaf_black.png / <slug>_flower_black.png
      → --bake 调 plant_leaf_quad.py 出 RGBA + meta（接现有 α 卡管线）

纪律（docs/193 §14.6）：几何参数（叶长/宽/瓣数/尺寸）归 preset，**不从生成图反推**；
提示词只描述「长什么样、什么色、朝哪、什么背景」，不写尺寸数值进图。

用法:
    PY tools/plant_card_prompt.py <preset>                     # 打印叶/花提示词 + 待存路径
    PY tools/plant_card_prompt.py <preset> --bake             # 黑底图已就位 ⇒ 链 leaf_quad 出 RGBA/meta
    PY tools/plant_card_prompt.py <preset> --organ leaf        # 只出叶卡提示词

退出码: 0 成功；2 输入/数据缺失。
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EN = os.path.join(ROOT, "schemas", "enums")
TEX = os.path.join(ROOT, "assets", "leaf_tex")

# preset 叶/花键 → 词表文件（label_cn 取现成译法，不另造同义词）
ENUM_FILES = {
    "outline_shape": "outline_shape.json",
    "apex": "apex.json",
    "base": "base.json",
    "margin_type": "margin_type.json",
    "venation": "venation.json",
}


def load_json(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def enum_label(value, fname):
    """词表 value → label_cn；找不到原样返回 value。"""
    if value is None:
        return None
    fp = os.path.join(EN, fname)
    if not os.path.exists(fp):
        return str(value)
    for v in load_json(fp)["values"]:
        if v["value"] == value:
            return v.get("label_cn") or v.get("label_en") or str(value)
    return str(value)


def hsl_cn(h, s, l):
    """HSL 数值 → 口语色（提示词用；色相只做粗分）。"""
    try:
        h, s, l = float(h), float(s), float(l)
    except (TypeError, ValueError):
        return None
    if s < 0.12:
        return "近白/浅灰" if l > 0.6 else "暗灰"
    if h < 15 or h >= 345:
        hue = "红"
    elif h < 45:
        hue = "橙黄"
    elif h < 75:
        hue = "黄绿"
    elif h < 165:
        hue = "绿"
    elif h < 200:
        hue = "青"
    elif h < 260:
        hue = "蓝"
    elif h < 345:
        hue = "紫"
    else:
        hue = "红"
    if l > 0.75:
        tone = "浅色"
    elif l < 0.35:
        tone = "深色"
    else:
        tone = "中明度"
    return "%s%s" % (tone, hue)


def leaf_prompt(card, preset):
    lf = preset.get("leaf") or {}
    parts = []
    shape = enum_label(lf.get("outline_shape"), "outline_shape.json")
    apex = enum_label(lf.get("apex"), "apex.json")
    base = enum_label(lf.get("base"), "base.json")
    margin = enum_label(lf.get("margin_type"), "margin_type.json")
    ven = enum_label(lf.get("venation"), "venation.json")
    sec = lf.get("secondary_vein_count")
    desc = "单片独立的植物叶片"
    if shape:
        desc += "，轮廓%s" % shape
    if apex:
        desc += "，叶尖%s" % apex
    if base:
        desc += "，叶基%s" % base
    if margin:
        desc += "，叶缘%s" % margin
    if ven:
        desc += "，%s" % ven
    if sec:
        desc += "，每侧 %d 条侧脉" % int(sec)
    parts.append(desc)
    col = hsl_cn(lf.get("base_hue"), lf.get("base_saturation"), lf.get("base_lightness"))
    if col:
        parts.append("叶面自然%s，叶脉颜色略浅于叶面" % col)
    parts.append(
        "单片叶子竖直正对镜头，叶尖朝上、叶柄末端朝下贴住画面底边；"
        "不要枝条、不要花序、不要第二片叶、不要水印和文字；"
        "背景为纯黑色 #000000，叶片与黑底边界清晰、边缘完整无裁切；"
        "写实植物标本风格，均匀柔和光照，无投影落在背景上")
    return "；".join(parts) + "。"


def flower_prompt(card, preset):
    fl = preset.get("flower") or {}
    org = preset.get("organ") or {}
    infl = preset.get("inflorescence") or {}
    cn = card.get("cn") or preset.get("species_hint") or ""
    parts = []
    n = fl.get("petal_count")
    col = fl.get("base_color_hsl")
    hsl = [x.strip() for x in str(col).split(",")] if col else []
    col_cn = hsl_cn(*hsl) if len(hsl) == 3 else None
    bract = org.get("show_bract") and org.get("bract_count")
    if bract:
        # 有大型苞片：观赏主体是苞片 + 中央小花簇（如四照花），不是单朵多瓣花
        head = "一枚独立的%s花序" % cn
        parts.append(head)
        parts.append("外围 %d 枚大型花瓣状苞片展开成盘状（本种第一观赏特征）" % int(org["bract_count"]))
        if col_cn:
            parts.append("中央小花簇%s" % col_cn)
    else:
        head = "单朵独立的%s花" % cn
        if n:
            head += "，%s 枚花被片" % n
        if col_cn:
            head += "，花色%s" % col_cn
        parts.append(head)
    st = org.get("stamen_count")
    if st:
        parts.append("中央可见 %d 枚雄蕊" % int(st))
    # 苞片/花部颜色若调研卡有文字描述，直接带上（苞片色常不走 flower.base_color_hsl）
    infl_desc = card.get("inflorescence") or ""
    if "苞片" in infl_desc:
        for kw in ("白色", "粉红", "红色"):
            if kw in infl_desc:
                parts.append("苞片%s" % kw)
                break
    parts.append(
        "花朵正对镜头、平展开放，居中占满画面；不要花梗、不要叶片、不要枝条、不要水印和文字；"
        "背景为纯黑色 #000000，花部与黑底边界清晰、边缘完整无裁切；"
        "写实植物特写风格，均匀柔和光照，无投影落在背景上")
    return "；".join(parts) + "。"



CARD_MODEL = "seedream_5.5"
CARD_SIZE = "2048x2048"


def base_slug(name):
    """变体名 → 基础物种 slug（_quad_low / _low / _quad 后缀）"""
    for suf in ("_quad_low", "_low", "_quad"):
        if name.endswith(suf):
            return name[: -len(suf)]
    return name


def _research_card(slug):
    fp = os.path.join(ROOT, "presets", "_research", slug + ".json")
    return load_json(fp) if os.path.exists(fp) else {}


def build_card_prompts(name):
    """按 preset + 调研卡生成两张卡的提示词包（docs/195 §2 强制随产物落盘）"""
    slug = base_slug(name)
    preset = load_json(os.path.join(ROOT, "presets", name + ".json"))
    card = _research_card(slug)
    cp = preset.get("card_prompts")
    if isinstance(cp, str) and cp.strip():
        sp = cp if os.path.isabs(cp) else os.path.join(ROOT, cp)
        if os.path.exists(sp):
            card = {**card, **{c["organ"]: c["prompt"]
                              for c in load_json(sp).get("cards", [])}}
    cards = []
    for organ, fn in (("leaf", leaf_prompt), ("flower", flower_prompt)):
        cards.append({
            "organ": organ,
            "black_png": "assets/leaf_tex/%s_%s_black.png" % (slug, organ),
            "rgba_png": "assets/leaf_tex/%s_%s_rgba.png" % (slug, organ),
            "prompt": (card.get(organ) if isinstance(card.get(organ), str) else None) or fn(card, preset),
        })
    return {
        "preset": name,
        "species": preset.get("species_hint") or "",
        "family": preset.get("family") or "",
        "model": preset.get("card_prompts_model") or CARD_MODEL,
        "size_requested": CARD_SIZE,
        "rule": "docs/195 §2：卡的生图提示词必须与模型产物同目录交付；"
                "提示词事实取自调研卡（形态/颜色/枚数），工程取值不写进提示词；"
                "α 卡源图一律纯黑底 #000000（α 阈值取背景所需），整株渲染底用 #ececec",
        "cards": cards,
    }


def write_card_prompts(payload, out_dir, stem_name):
    """写 <out>/<name>_card_prompts.json + .md，返回两个绝对路径"""
    os.makedirs(out_dir, exist_ok=True)
    jp = os.path.join(out_dir, stem_name + "_card_prompts.json")
    with open(jp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    mp = os.path.join(out_dir, stem_name + "_card_prompts.md")
    lines = ["# %s · 叶/花卡生图提示词" % payload.get("preset", ""), "",
             "- 物种：%s（%s）" % (payload.get("species") or "—", payload.get("family") or "—"),
             "- 模型：%s，请求尺寸 %s（实际出图 1536×1536）"
             % (payload.get("model"), payload.get("size_requested")),
             "- 规则：%s" % payload.get("rule"), ""]
    for c in payload.get("cards", []):
        lines += ["## %s" % c["organ"], "",
                  "黑底源图：`%s`" % c["black_png"], "",
                  "α 卡：`%s`" % c["rgba_png"], "",
                  "```text", c["prompt"], "```", ""]
    with open(mp, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return jp, mp


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("preset", help="preset 名（不带 .json / presets/ 前缀）")
    ap.add_argument("--organ", choices=["leaf", "flower", "both"], default="both")
    ap.add_argument("--bake", action="store_true",
                    help="黑底图就位后，链 plant_leaf_quad.py 出 RGBA + meta")
    ap.add_argument("--square", action="store_true", help="RGBA 补正方形（左右补透明，上下不补）")
    a = ap.parse_args(argv)

    p_path = os.path.join(ROOT, "presets", a.preset + ".json")
    if not os.path.exists(p_path):
        print("✗ 找不到 preset：presets/%s.json" % a.preset)
        return 2
    preset = load_json(p_path)
    card_path = os.path.join(ROOT, "presets", "_research", a.preset + ".json")
    card = load_json(card_path) if os.path.exists(card_path) else {}

    os.makedirs(TEX, exist_ok=True)
    slug = base_slug(a.preset)
    jobs = []
    if a.organ in ("leaf", "both"):
        jobs.append(("leaf", slug + "_leaf_black.png", leaf_prompt(card, preset)))
    if a.organ in ("flower", "both"):
        jobs.append(("flower", slug + "_flower_black.png", flower_prompt(card, preset)))
    # 提示词随产物落盘（docs/195 §2）：写到卡片资产同目录
    try:
        payload = build_card_prompts(a.preset)
        if a.organ != "both":
            payload["cards"] = [c for c in payload["cards"] if c["organ"] == a.organ]
        jp, mp = write_card_prompts(payload, TEX, slug)
        print("✓ 提示词落盘：%s / %s"
              % (os.path.relpath(jp, ROOT), os.path.relpath(mp, ROOT)))
    except Exception as e:
        print("! 提示词落盘失败：%s" % e)

    PY = os.environ.get("PLANT_ENGINE_PYTHON") or sys.executable
    for organ, fname, prompt in jobs:
        rel = os.path.join("assets", "leaf_tex", fname)
        black_abs = os.path.join(TEX, fname)
        print("=" * 78)
        print("[%s] 黑底图待存：%s" % (organ, rel))
        print("生图提示词：")
        print(prompt)
        if a.bake:
            if not os.path.exists(black_abs):
                print("✗ 黑底图未就位：%s（先按上面提示词生图并存到此路径）" % rel)
                return 2
            rgba = os.path.join(TEX, a.preset + "_" + organ + "_rgba.png")
            cmd = [PY, os.path.join(ROOT, "tools", "plant_leaf_quad.py"), black_abs,
                   "--out", rgba]
            if a.square:
                cmd.append("--square")
            print("→ bake:", " ".join(os.path.relpath(x, ROOT) for x in cmd))
            rc = subprocess.run(cmd, cwd=ROOT).returncode
            if rc != 0:
                print("✗ leaf_quad 失败（exit %d）：%s" % (rc, rel))
                return rc
            print("✓ RGBA：%s" % os.path.relpath(rgba, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
