#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**物种事实卡生成器**：从物种事实**模板**生成 `data/species_facts/<slug>.json`。

为什么改输入（2026-11-11 破循环）
---------------------------------
旧版从「三档已标定 preset」反推事实卡 ⇒ **用结果当输入**：
    preset → 事实卡 → solver → preset   （环）
于是「事实卡」永远只能是手填的，solver 也进不了生产链。

现在输入是**模板**（`data/species_facts/_templates/<slug>.json`）= 物种事实本身：
    模板（人/LLM 产出：锚点 + 常量 + 关系 + 性状）
        → 事实卡（本脚本：拟合 growth + 生成 policies，纯确定性）
            → preset（solver 按层求解）
                → Phase B（只补 Phase A 没定的槽位）
单向，无环。

职责
----
  · 从模板的 ``anchors``（三档 age/H/Db/Dt）**最小二乘**标定生长系数；
  · 模板 ``constants``（不随年龄变）原样进事实卡；
  · ``policies``（随年龄变）由**规则**生成：macro/ratio（growth 产物）+ step（模板声明）；
  · 残差写进 ``fit_residual``，超容差 ⇒ 退出码 1（不产卡）。

铁律 3：只做拟合与搬运，系数不写死；所有观感数值最终落在事实卡。

用法
----
    python3 data/species_facts/gen_fact_card.py --template pyrus_bretschneideri
    python3 data/species_facts/gen_fact_card.py --list
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TPL_DIR = os.path.join(ROOT, "data", "species_facts", "_templates")
OUT_DIR = os.path.join(ROOT, "data", "species_facts")

# 生长模型的三档代表年龄（工程约定，docs/179 §2）
AGE = {"sapling": 10.0, "mature": 50.0, "ancient": 150.0}
TOL = {"height": 0.05, "base_diameter": 0.05, "tip_diameter": 0.05}
# 容差（比例）：锚点拟合残差上限，超出 ⇒ 拒绝出卡
TOL_FIT = 0.05


def fit_height(age, H):
    """单分子渐近曲线 H=Hmax(1-exp(-k(age-t0)))。

    拟合算法（2026-11-11 改进）：**扫 Hmax + 对数空间线性回归**。
    给定 Hmax 时令 z = 1 - H/Hmax，则 ln z = -k(age - t0) ⇒ 对 age 做线性回归
    直接解出 (k, t0)；再在**原空间**算 SSE 选最优 Hmax。
    （旧版三维粗网格 81×111×17 在银杏锚点上残差 6.91% > 5%，拟合不出可信系数。）

    网格范围按锚点自适应（docs/179 §4.1）：Hmax ≥ 最高锚点株高（渐近线在最高实测之上）；
    t0 下沿放宽到最幼锚点之前，允许迟滞起始（如梨 t0<0）。代码不写死物种尺度。
    """
    import math
    age = np.asarray(age, float)
    H = np.asarray(H, float)
    Hmax_lo = float(np.max(H)) * 1.005   # 算法系数：渐近线至少高于最高锚点
    Hmax_hi = float(np.max(H)) * 2.5     # 算法系数：搜索上界（锚点最高值的 2.5 倍）
    best = None
    for Hmax in np.linspace(Hmax_lo, Hmax_hi, 400):   # 算法系数：Hmax 搜索步数
        z = 1.0 - H / Hmax
        if np.any(z <= 1e-9):
            continue
        y = np.log(z)
        A = np.vstack([age, np.ones_like(age)]).T
        try:
            coef, *_ = np.linalg.lstsq(A, y, rcond=None)
        except Exception:
            continue
        k = -float(coef[0])
        t0 = float(coef[1]) / k if k else 0.0
        if k <= 0:
            continue
        pred = Hmax * (1.0 - np.exp(-k * np.maximum(age - t0, 0.0)))
        ss = float(np.sum((pred - H) ** 2))
        if best is None or ss < best[0]:
            best = (ss, float(Hmax), k, t0)
    if best is None:
        raise ValueError("单分子曲线拟合失败（锚点不可达）")
    _, Hmax, k, t0 = best
    # 局部细化（Hmax 邻域 ±0.5% 再扫 60 步）
    for Hmax2 in np.linspace(Hmax * 0.995, Hmax * 1.005, 60):   # 算法系数：局部细化步数
        z = 1.0 - H / Hmax2
        if np.any(z <= 1e-9):
            continue
        y = np.log(z)
        A = np.vstack([age, np.ones_like(age)]).T
        coef, *_ = np.linalg.lstsq(A, y, rcond=None)
        k2 = -float(coef[0])
        t02 = float(coef[1]) / k2 if k2 else 0.0
        if k2 <= 0:
            continue
        pred = Hmax2 * (1.0 - np.exp(-k2 * np.maximum(age - t02, 0.0)))
        ss = float(np.sum((pred - H) ** 2))
        if ss < best[0]:
            best = (ss, float(Hmax2), k2, t02)
    _, Hmax, k, t0 = best
    return {"model": "monomolecular", "Hmax_mm": round(Hmax, 4),
            "k": round(k, 6), "t0_years": round(t0, 4)}


def fit_power(H, D):
    """D = a H^b：log-log 线性最小二乘。"""
    b, loga = np.polyfit(np.log(H), np.log(D), 1)
    return {"model": "power_on_height", "a": float(np.exp(loga)), "b": float(b)}


def build_card(tpl: dict) -> dict:
    """模板 → 事实卡（纯确定性）。"""
    # 锚点完整性先查（给人/LLM 一句能照做的提示，而不是 float() 报错）
    miss = []
    for a in tpl.get("anchors") or []:
        for k in ("age_years", "height_mm", "base_diameter_mm", "tip_diameter_mm"):
            if a.get(k) is None:
                miss.append("age_years=%s 的 %s" % (a.get("age_years", "?"), k))
    if miss:
        raise ValueError("模板 anchors 缺值（补上再跑）：%s" % "；".join(miss[:6]))
    if len(tpl.get("anchors") or []) < 3:
        raise ValueError("模板 anchors 只有 %d 档（需 3 档才能标定 growth）"
                         % len(tpl.get("anchors") or []))
    anchors = sorted(tpl["anchors"], key=lambda a: float(a["age_years"]))
    age = np.array([float(a["age_years"]) for a in anchors])
    H = np.array([float(a["height_mm"]) for a in anchors])
    Db = np.array([float(a["base_diameter_mm"]) for a in anchors])
    Dt = np.array([float(a["tip_diameter_mm"]) for a in anchors])

    height = fit_height(age, H)
    # 幼苗段指数（最幼锚点以下的幂律缩放，growth.py 消费）；模板未声明则省略，
    # 引擎回退缺省值。不参与 monomolecular 锚点拟合。
    tpl_height = ((tpl.get("growth") or {}).get("height")) or {}
    if tpl_height.get("seedling_exp") is not None:
        height["seedling_exp"] = float(tpl_height["seedling_exp"])
    base = fit_power(H, Db)
    tip = fit_power(H, Dt)

    # 成熟度 m（各锚点处），作为 ramp 的 x 点
    m = 1.0 - np.exp(-height["k"] * np.maximum(age - height["t0_years"], 0))
    m = [round(float(x), 6) for x in m]

    # 残差（验收容差核对）
    Hh = height["Hmax_mm"] * (1 - np.exp(-height["k"] * np.maximum(age - height["t0_years"], 0)))
    Dbh = base["a"] * Hh ** base["b"]
    Dth = tip["a"] * Hh ** tip["b"]
    resid = {
        "height_pct": [round(float(x), 3) for x in (Hh - H) / H * 100],
        "base_diameter_pct": [round(float(x), 3) for x in (Dbh - Db) / Db * 100],
        "tip_diameter_pct": [round(float(x), 3) for x in (Dth - Dt) / Dt * 100],
    }
    worst = max(max(abs(x) for x in resid[k]) for k in resid)
    if worst > TOL_FIT * 100:
        raise ValueError("锚点残差 %.2f%% > %.0f%% ⇒ 系数不可信，拒绝出卡"
                         % (worst, TOL_FIT * 100))

    constants = {k: dict(v) for k, v in (tpl.get("constants") or {}).items()}
    # L0 产物（growth）不得留在 constants（层级图 L0：唯一来源 = growth）
    for k in ("ref_length_mm", "diameter_base", "diameter_tip"):
        constants.get("stem", {}).pop(k, None)

    # policies：随年龄变的键
    #  · L0（L0 产物）：macro/ratio —— **由 growth 方程生成**，模板不写
    #  · L1–L4 的成熟度策略（step/ramp）：**物种事实**，模板给（原样带入）
    policies = {
        "ref_length_mm": {"rule": "macro", "value": "H"},
        "diameter_base": {"rule": "ratio", "numerator": "D_base", "denominator": "H"},
        "diameter_tip": {"rule": "ratio", "numerator": "D_tip", "denominator": "H"},
    }
    for k, v in (tpl.get("policies") or {}).items():
        # L0 三键不允许模板覆盖（层级图：L0 唯一来源 = growth）
        if k in ("ref_length_mm", "diameter_base", "diameter_tip"):
            continue
        policies[k] = v
    # step 声明（模板另一种写法）：{分区: {键: {档位: 值}}}
    for sec, keys in (tpl.get("steps") or {}).items():
        for key, by_stage in keys.items():
            policies["%s.%s" % (sec, key)] = {
                "rule": "step",
                "stages": {st: by_stage[st] for st in by_stage if st in AGE},
            }

    card = {
        "schema_version": tpl.get("schema_version", "1.0"),
        "meta": dict(tpl["meta"]),
        "anchors": [dict(a) for a in anchors],
        "growth": {"height": height, "base_diameter": base, "tip_diameter": tip},
        "fit_residual": resid,
        "tolerance": dict(TOL),
        "constants": constants,
        "policies": policies,
        "top_level": dict(tpl.get("top_level") or {}),
    }
    if tpl.get("relations"):
        card["relations"] = tpl["relations"]
    if tpl.get("traits"):
        card["traits"] = tpl["traits"]
    if tpl.get("sources"):
        card["sources"] = tpl["sources"]
    card["_generated"] = ("由 data/species_facts/gen_fact_card.py 从模板生成"
                          "（模板 = 物种事实；系数为最小二乘拟合，残差 ≤ %.0f%%）" % (TOL_FIT * 100))
    return card


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", help="模板 slug（data/species_facts/_templates/<slug>.json）")
    ap.add_argument("--out", default=None, help="输出事实卡路径（默认 data/species_facts/<slug>.json）")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)

    if a.list or not a.template:
        for f in sorted(glob.glob(os.path.join(TPL_DIR, "*.json"))):
            slug = os.path.basename(f)[:-5]
            try:
                t = json.load(io.open(f, encoding="utf-8"))
            except Exception:
                continue
            n_anchor = len(t.get("anchors") or [])
            print("  %-28s 锚点 %d · 常量段 %d · 性状 %d"
                  % (slug, n_anchor, len(t.get("constants") or {}), len(t.get("traits") or {})))
        return 0

    tpl_path = os.path.join(TPL_DIR, a.template + ".json")
    if not os.path.exists(tpl_path):
        print("✗ 模板不存在: %s" % tpl_path)
        return 2
    tpl = json.load(io.open(tpl_path, encoding="utf-8"))
    try:
        card = build_card(tpl)
    except Exception as e:
        print("✗ 生成失败：%s" % e)
        return 1

    out = a.out or os.path.join(OUT_DIR, a.template + ".json")
    if a.dry_run:
        print(json.dumps(card, ensure_ascii=False, indent=1)[:2000])
        return 0
    io.open(out, "w", encoding="utf-8").write(json.dumps(card, ensure_ascii=False, indent=1) + "\n")
    r = card["fit_residual"]
    print("✓ 事实卡已生成: %s" % os.path.relpath(out, ROOT))
    print("  残差 株高%s 基径%s 梢径%s（%%）"
          % (r["height_pct"], r["base_diameter_pct"], r["tip_diameter_pct"]))
    print("  growth: %s" % json.dumps(card["growth"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
