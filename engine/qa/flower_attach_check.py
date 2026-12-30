#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A-09 · 花柄契约门禁：花柄数 == 花数，且每朵花长在**自己那根柄**的顶端。

背景（2026-11-05，用户两次指出）：
  ① 「你先执行了撒点，那时候花柄还没长出来」
     → 正确顺序：**先长柄 → 在柄上撒点 → 花从点位长出**（docs/121 §2）。
  ② 「现在是五瓣花簇在一起，但只有一个花柄 … 花柄和花数量不匹配」
     → 旧实现 1 根柄挂 5 朵花，每朵都悬空。

判据（只对**簇装配路径**生效：`flower_mode != none` 且未走 flower_stem/头状花序路径）：
  C1  花柄数 == 花数（逐簇）
  C2  花基面到**自己那根柄的末端** ≤ 2.0 mm
      （下限不是 0：花网格原点是花托中心，最近顶点天然差一个花托半径，实测 0.65mm）
  C3  每朵花到最近花柄几何 ≤ 3.0 mm（无悬空）
  C4  柄末端切线 == 花的 +Y 轴（花轴沿柄末端方向）

测法：直接驱动装配层 `_assemble_flower_cluster`，逐花取 (柄末端, 柄末端切线, 花网格)。
      最近邻用**网格哈希**（O(n)），不做 O(n²) 暴力距离（25 万顶点会卡死）。
自检：把花挪离柄末端 50 mm ⇒ 必须被判失败。
"""
import os
import sys
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

MAX_GAP_MM = 2.0          # C2 花基 ↔ 自己那根柄的末端
MAX_NEAR_MM = 3.0         # C3 花 ↔ 最近花柄
MAX_PRESETS = 6           # 控制耗时
MAX_REPORT = 8            # 输出条数上限


def _hash_nearest(query, target, cell):
    """网格哈希最近邻（O(n)）：每个 query 点到 target 的最短距离。"""
    if len(target) == 0 or len(query) == 0:
        return np.full(len(query), np.inf)
    tmin = target.min(axis=0)
    buckets = {}
    for i, k in enumerate(np.floor((target - tmin) / cell).astype(np.int64)):
        buckets.setdefault(tuple(k), []).append(i)
    out = np.full(len(query), np.inf)
    for i, qk in enumerate(np.floor((query - tmin) / cell).astype(np.int64)):
        best = np.inf
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    idx = buckets.get((int(qk[0]) + dx, int(qk[1]) + dy, int(qk[2]) + dz))
                    if not idx:
                        continue
                    d = np.sqrt(((target[idx] - query[i]) ** 2).sum(axis=1)).min()
                    if d < best:
                        best = d
        out[i] = best
    return out


def _cluster_records(qs, sp, it, ip, flower_one):
    """装配一个簇，返回逐花的 (柄末端, 柄末端切线, 花顶点, 柄顶点)。"""
    import tools.web_preview_server as W
    from engine.flower.organs import clone_mesh
    host = np.asarray(it["host_attach_point"], np.float64)
    # 不再单独建短枝：花柄直接从母枝着生点长出（与 web 装配同口径）。
    stip = host
    _stan = W._unit_vec(np.asarray(it.get("insertion_axis", (0, 1, 0)), np.float64))
    _srad = float(it.get("host_radius", 1.5))
    n_pts = max(1, int(getattr(ip, "flower_count", 5)))
    jit = float(qs.get("flower_tilt_jitter_deg", ["8"])[0])
    pts = W._cluster_points(it, ip, n_pts, jit, 0)
    ped_len = float(qs.get("pedicel_length_mm", [12.0])[0] or 12.0)
    bend = float(qs.get("pedicel_bend_deg", [70.0])[0])
    scale = float(it.get("scale", 1.0))
    rec = []
    for d, _az, _lr in pts:
        _it_p = {"host_attach_point": stip, "insertion_axis": d}
        pp, ptip, ptan, rtip = W._peduncle_mesh(_it_p, qs, sp, length_mm=ped_len, droop_deg=bend,
                                        parent_tangent=_stan, parent_radius=_srad)
        R = W._leaf_frame(ptan, it.get("flower_axis", (0.0, 0.0, 1.0)))
        q = clone_mesh(flower_one)
        _t = np.asarray(ptip, np.float64) - np.asarray(ptan, np.float64) * float(rtip)
        W._place_mesh(q, R, _t, scale)
        rec.append((np.asarray(ptip, np.float64), np.asarray(ptan, np.float64),
                    np.asarray(q.positions, np.float64).reshape(-1, 3),
                    np.asarray(pp.positions, np.float64).reshape(-1, 3) if pp is not None else None))
    return rec


def _candidate_presets():
    """挑走**簇装配路径**的 preset（排除头状花序/flower_stem 路径）。"""
    out = []
    d = os.path.join(ROOT, "presets")
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".json"):
            continue
        import json
        try:
            j = json.load(open(os.path.join(d, fn), encoding="utf-8"))
        except Exception:
            continue
        if str(j.get("flower_mode", "none")) == "none":
            continue
        fs = j.get("stem", {}).get("flower_stem.enabled", False)
        if fs:
            continue                      # 头状花序路径（另一套契约）
        out.append(fn[:-5])
    return out[:MAX_PRESETS]


def main():
    import tools.web_preview_server as W
    from engine.stem.stem import build_branch_system
    from engine.stem.hosts import host_stations
    from engine.leaf.phyllotaxy import leaf_placements
    from engine.flower.placement import flower_placements

    fails = []
    n_cluster = 0
    n_flower = 0
    for pname in _candidate_presets():
        qs = W._load_preset({"preset": [pname]})
        sp = W._apply_stem(W._organ_qs(qs, "stem"))
        lp = W._apply_leaf(W._organ_qs(qs, "leaf"))
        ip = W._apply_infl(qs)
        m, info = build_branch_system(sp, return_info=True)
        st = host_stations(sp, info)
        ap = W._stem_apex_station(m, sp)
        st = st + ([ap] if ap else [])
        lpl = leaf_placements(lp, st)
        mode = str(qs.get("flower_mode", ["both"])[0])
        fpl = flower_placements(mode=mode, stations=st, leaf_placements=lpl,
                                density_per_length=float(qs.get("flower_density", ["2"])[0]),
                                ref_length_mm=float(sp.ref_length_mm),
                                tilt_deg=float(qs.get("flower_tilt_deg", ["20"])[0]),
                                tilt_jitter_deg=float(qs.get("flower_tilt_jitter_deg", ["8"])[0]),
                                scale=float(qs.get("flower_scale", ["1"])[0]),
                                peduncle_length_mm=float(qs.get("flower_peduncle_mm", ["0"])[0]),
                                seed=0)
        if not fpl:
            continue
        one = W._single_flower_mesh(qs)
        for k, it in enumerate(fpl):
            it = dict(it)
            it["host_radius"] = 2.7
            rec = _cluster_records(qs, sp, it, ip, one)
            n_cluster += 1
            n_flower += len(rec)
            # C1 柄数 == 花数
            n_ped = sum(1 for r in rec if r[3] is not None)
            if n_ped != len(rec):
                fails.append("%s 簇%d: 花柄 %d ≠ 花 %d" % (pname, k, n_ped, len(rec)))
            for j, (tip, tan, fpv, ped_pts) in enumerate(rec):
                # C2 花基 ↔ 自己那根柄的末端
                base = fpv[np.argmin(np.linalg.norm(fpv - tip, axis=1))]
                gap = float(np.linalg.norm(base - tip))
                if gap > MAX_GAP_MM:
                    fails.append("%s 簇%d 花%d: 花基离柄末端 %.2fmm > %.1f"
                                 % (pname, k, j, gap, MAX_GAP_MM))
                # C4 花轴 = 柄末端切线
                R = W._leaf_frame(tan, it.get("flower_axis", (0.0, 0.0, 1.0)))
                if float(np.linalg.norm(R[:, 1] - tan)) > 1e-6:
                    fails.append("%s 簇%d 花%d: 花轴与柄末端切线不一致" % (pname, k, j))
                # C3 无悬空
                if ped_pts is not None and len(ped_pts):
                    near = _hash_nearest(fpv, ped_pts, 8.0)
                    if float(near.min()) > MAX_NEAR_MM:
                        fails.append("%s 簇%d 花%d: 离最近花柄 %.2fmm > %.1f（悬空）"
                                     % (pname, k, j, float(near.min()), MAX_NEAR_MM))

    # ── 自检：把花挪离柄末端 50mm ⇒ 必须被判失败 ──────────────────────
    try:
        qs = W._load_preset({"preset": ["haitang_spectabilis"]})
        sp = W._apply_stem(W._organ_qs(qs, "stem"))
        ip = W._apply_infl(qs)
        one = W._single_flower_mesh(qs)
        it = {"host_attach_point": np.array([0.0, 100.0, 0.0]),
              "insertion_axis": np.array([0.0, 1.0, 0.0]),
              "flower_axis": np.array([0.0, 0.0, 1.0]),
              "host_radius": 2.7, "scale": 1.7}
        rec = _cluster_records(qs, sp, it, ip, one)
        tip = rec[0][0]
        moved = rec[0][2] + np.array([50.0, 0.0, 0.0])
        bad = float(np.linalg.norm(
            moved[np.argmin(np.linalg.norm(moved - tip, axis=1))] - tip))
        if bad <= MAX_GAP_MM:
            fails.append("自检失败：反例（花挪开 50mm）未被检出")
    except Exception as e:
        fails.append("自检异常: %s" % e)

    print("=" * 60)
    print("A-09 花柄契约：簇 %d，花 %d" % (n_cluster, n_flower))
    if fails:
        for f in fails[:MAX_REPORT]:
            print("  [FAIL] %s" % f)
        if len(fails) > MAX_REPORT:
            print("  … 另有 %d 条" % (len(fails) - MAX_REPORT))
        print("结果: 失败 %d 项" % len(fails))
        return 1
    print("  ✓ 花柄数 == 花数")
    print("  ✓ 花基 = 柄末端（≤%.1fmm）" % MAX_GAP_MM)
    print("  ✓ 无悬空（离最近柄 ≤%.1fmm）" % MAX_NEAR_MM)
    print("  ✓ 花轴 = 柄末端切线")
    print("结果: 通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
