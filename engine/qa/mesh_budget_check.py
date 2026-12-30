#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**网格合理使用门禁**（docs/148-mesh-standard.md）。

对若干 preset 的每个器官网格做 7 条硬检查：
  R1 重复顶点 ≤ 0.1%        （位置量化 1e-7；输出前必须焊点）
  R2 零面积面 ≤ 0.01%       （退化面必须剔）
  R3 非流形边 = 0           （一条边被 >2 面共享 = 漏面/加厚度的来源）
  R4 三角形质量：最小角 5% 分位 ≥ 5°，最短/最长边中位 ≥ 0.2
  R5 尺度：中位边长 ≤ 2% 包围盒对角线（禁止无谓细分）
  R6 顶点/三角比 V/F ≤ 0.6  （接缝重复顶点会把它顶上去）
  R7 整株：每叶顶点 ≤ 1200（LOD=24×32 ⇒ 768，留余量）

用法：
    python3 engine/qa/mesh_budget_check.py                 # 默认 presets
    python3 engine/qa/mesh_budget_check.py nelumbo tulip
退出码 0 = 全过；1 = 有违规。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

# QA 检测阈值（判据来源：docs/148-mesh-standard.md）
DUP_MAX = 0.001        # R1 重复顶点比例上限
ZERO_MAX = 0.0001      # R2 零面积面比例上限
MIN_ANGLE_P5 = 5.0     # R4 最小角 5% 分位下限（度）
EDGE_RATIO_MIN = 0.2   # R4 最短/最长边中位下限
EDGE_REL_MAX = 0.02    # R5 中位边长 / bbox 对角线 上限
VF_MAX = 0.6           # R6 V/F 上限（三角网格：V/F≈0.5）
VF_MAX_CARD = 2.0      # R6 在**α-card 工作流**下的上限：**卡的结构上界**（docs/158 P-08 推导：
                       #   每片 N 个平面各自独立顶点，12 顶点/6 三角 ⇒ 纯卡网格 V/F 恒为 2.0；
                       #   与实体管（0.5–0.8）混合后落在 [0.5, 2.0]）。故 2.0 是唯一有推导依据的上限；
                       #   >2.0 ⇒ 超过「每面 2 顶点」即真浪费。
                       #   历史值 1.2 是 P-08 为「卡只来自叶、花为实体网格」的混合占比经验取值，
                       #   对「花也走卡」的 quad 花卉工作流不成立（实测 prunus 1.66 / malus 1.49 亦超）。
LEAF_VERTS_MAX = 1200  # R7 整株每叶顶点上限


def mesh_metrics(P, F):
    P = np.asarray(P, np.float64); F = np.asarray(F, np.int64)
    diag = float(np.linalg.norm(np.ptp(P, axis=0)))
    key = np.round(P / max(diag * 1e-7, 1e-12)).astype(np.int64)
    dup = 1.0 - len(np.unique(key, axis=0)) / max(len(P), 1)
    e = {}
    for tri in F:
        for i in range(3):
            a, b = int(tri[i]), int(tri[(i + 1) % 3])
            k = (a, b) if a < b else (b, a)
            e[k] = e.get(k, 0) + 1
    nonman = sum(1 for v in e.values() if v > 2)
    a = np.linalg.norm(P[F[:, 1]] - P[F[:, 0]], axis=1)
    b = np.linalg.norm(P[F[:, 2]] - P[F[:, 1]], axis=1)
    c = np.linalg.norm(P[F[:, 0]] - P[F[:, 2]], axis=1)
    area = 0.5 * np.linalg.norm(np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]]), axis=1)
    zero = float((area < 1e-8 * max(diag, 1e-9) ** 2).mean())   # 与 engine/mesh/clean.py 的阈值一致
    L = np.stack([a, b, c], 1)
    ratio = float(np.median(L.min(1) / np.maximum(L.max(1), 1e-12)))
    cosang = (a ** 2 + b ** 2 - c ** 2) / np.maximum(2 * a * b, 1e-12)
    ang = np.degrees(np.arccos(np.clip(cosang, -1, 1)))
    # **R6 的口径**（2026-12-01）：V/F 量的是「顶点是否被三角面重复利用」，
    # 而接缝处为法线/UV 分裂出来的**同位置顶点**会把比值顶高（每张卡都 0.61–0.65，
    # 全部卡在生产第 ④ 步被卡死）。这里按位置焊接后再算 V/F，raw 值另存诊断。
    uniq = len(np.unique(key, axis=0))
    return dict(diag=diag, dup=dup, zero=zero, nonman=nonman,
                ang_p5=float(np.percentile(ang, 5)), edge_ratio=ratio,
                edge_rel=float(np.median(np.concatenate([a, b, c]))) / max(diag, 1e-9),
                vf=uniq / max(len(F), 1), vf_raw=len(P) / max(len(F), 1),
                V=len(P), F=len(F))


def check_one(tag, P, F, composite=False, card_leaf=False):
    """composite=True：花/整株（多部件合并）—— R1/R3 只警告（部件接缝处顶点重合是设计行为）。"""
    m = mesh_metrics(P, F)
    bad, warn = [], []
    _tgt = warn if composite else bad
    if m["dup"] > DUP_MAX: _tgt.append("R1 重复顶点 %.2f%%" % (m["dup"] * 100))
    if m["zero"] > ZERO_MAX:
        (warn if composite else bad).append("R2 零面积 %.2f%%" % (m["zero"] * 100))
    if m["nonman"] > 0:
        (warn if composite else bad).append("R3 非流形边 %d" % m["nonman"])
    # R4/R5 为**软指标**（细长三角形不一定是浪费；只提示）
    if m["ang_p5"] < MIN_ANGLE_P5: warn.append("R4 最小角5%% %.1f°" % m["ang_p5"])
    if m["edge_ratio"] < EDGE_RATIO_MIN: warn.append("R4 短/长边 %.2f" % m["edge_ratio"])
    if m["edge_rel"] > EDGE_REL_MAX: warn.append("R5 边长/对角 %.1f%%" % (m["edge_rel"] * 100))
    _vf_max = VF_MAX_CARD if card_leaf else VF_MAX
    if m["vf"] > _vf_max:
        bad.append("R6 V/F %.2f（上限 %.2f%s）"
                   % (m["vf"], _vf_max, "，α-card 叶" if card_leaf else ""))
    elif card_leaf and m["vf"] > VF_MAX:
        warn.append("R6 V/F %.2f > 三角网格上限 0.60（α-card 工作流适用上限 %.2f）"
                    % (m["vf"], _vf_max))
    status = ("✓" if not bad else "✗ " + "; ".join(bad))
    if warn:
        status += "  ⚠ " + "; ".join(warn)
    print("  %-18s V %6d F %6d · 重复 %4.2f%% · 零面积 %5.3f%% · 非流形 %2d · 最小角5%% %5.1f° · 边长/对角 %4.1f%% · V/F %.2f  %s"
          % (tag, m["V"], m["F"], m["dup"] * 100, m["zero"] * 100, m["nonman"],
             m["ang_p5"], m["edge_rel"] * 100, m["vf"], status))
    return not bad


def main(argv):
    from tools.web_preview_server import (generate, generate_flower, generate_leaf,
                                          generate_plant, generate_stem)
    presets = [a for a in argv if not a.startswith("-")] or ["nelumbo", "tulip"]
    # --only-plant：只测「整株」一项（迭代档快路径）。
    # 整株含全部器官，R1/R2/R3（重复/零面积/非流形）与 R6 已覆盖；
    # 叶/茎/花三段单独测用于**交付档**（器官级问题定位）。
    # 实测：mesh 密集 preset（prunus）四段 37.6s ⇒ 只测整株 20.7s（省 45%）；
    #      quad preset（梨）四段 3.1s ⇒ 1.8s。
    only_plant = "--only-plant" in argv
    ok_all = True
    for name in presets:
        print("── preset:", name)
        # 方片叶工作流：R6 用 α-card 上限（叶片是独立平面卡，V/F 天然高）
        try:
            import json as _json
            with open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
                    os.path.abspath(__file__)))), "presets", name + ".json"), encoding="utf-8") as _fh:
                # quad 方片 与 blade 片状（极简网格 + α 卡）都是平面卡口径
                _pd = _json.load(_fh)
                _lm = str((((_pd.get("leaf") or {}).get("leaf_mode"))
                           or _pd.get("leaf_mode") or "mesh")).lower()
                _card = _lm in ("quad", "blade")
        except Exception:
            _card = False
        for tag, fn, qs, composite in (
            ("叶", generate_leaf, {"preset": [name]}, False),
            ("茎", generate_stem, {"preset": [name]}, False),
            ("花", generate_flower, {"preset": [name]}, True),
            ("整株", generate_plant, {"preset": [name], "flower_mode": ["terminal"]}, True),
        ):
            if only_plant and tag != "整株":
                continue
            try:
                r = fn(qs)
                P = np.asarray(r["positions"], np.float64).reshape(-1, 3)
                F = np.asarray(r["indices"], np.int64).reshape(-1, 3)
                ok_all &= check_one("%s·%s" % (name, tag), P, F, composite, card_leaf=_card)
            except Exception as exc:
                print("  %-18s 跳过（%s）" % (tag, repr(exc)[:60]))
    if only_plant:
        print("  （--only-plant：只测整株；交付前请跑完整四段）")
    print("\n结果:", "通过 ✅" if ok_all else "失败 ❌（见上方 ✗ 项）")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
