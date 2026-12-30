#!/usr/bin/env python3
"""滑杆区间体检 v2 —— 每个键问引擎两件事：动它几何/颜色变不变？行程里哪一段才看得见？

背景（2026-11-30 振东）：`lateral_growth_bias` 滑杆给 [-1,1]，可 0.04 就卷合，
后面 96% 行程是死区；还有一批键是死键（拖到底网格、颜色都不动，比如只在 quad 路由生效、
或当前 flower_workflow=mesh 下根本没接线的键）。

测量口径（不用文档，直接量）：
    score(Δ) = 逐顶点 RMS 位移(mm) + 100 × 顶点色 RMS + 40 × 粗糙度 RMS
    顶点数不变时逐点比对；变了就用包围盒 + 规模差代替。
    · 死键：全行程 score 峰值 < 1e-3 ⇒ 拖了没有任何可见反馈。
    · 有效行程：从**卡片当前值** v0 向两侧各走 1% 行程/步，连续 3 步增量 < 观测峰值的 2%
      就算饱和，停在饱和处 ⇒ 该键真正能拖出效果的窗口。
    · 建议区间 = 窗口 ×1.4（留一点余量），中点为 v0；step = 区间/200 取整。

用法：
    python3 tools/param_range_audit.py                      # 全扫，打印报告
    python3 tools/param_range_audit.py --only petal
    python3 tools/param_range_audit.py --write              # 写 schemas/param_range_overrides.json
"""
from __future__ import annotations
import argparse, json, math, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "http://127.0.0.1:8770"
WALK_STEPS = 40          # 保留字段（旧版自适应走步用）
SAT_RUN = 3
SAT_RATIO = 0.02
DEAD_SCORE = 1e-3
COARSE = 17              # 全区间粗采样点数
EDGE_VIS = 0.03          # 响应 < 峰值 3% 视为「看不出来」
SAT_LEVEL = 0.97         # 响应达到峰值 97% 之后算饱和平台
KEEP_FULL = 0.45
DEGEN_LO = 0.80          # 包围盒缩到 v0 的 80% 以下 ⇒ 花瓣已卷合，后面是死形
DEGEN_HI = 1.35
FLAT = 0.03              # 端部两采样点响应差 < 峰值 3% ⇒ 该端是饱和平台         # 只裁掉 < 30% 就不动它，免得把顺手的长行程改窄


def _get(path: str, params: dict, timeout=240) -> dict:
    url = f"{API}{path}?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


def _rms(a: list, b: list) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    s = 0.0
    for x, y in zip(a, b):
        d = x - y
        s += d * d
    return math.sqrt(s / len(a))


def _diag(d: dict) -> float:
    pos = (d or {}).get("positions") or []
    if not pos:
        return 0.0
    xs, ys, zs = pos[0::3], pos[1::3], pos[2::3]
    return math.dist((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))


def _bbox(pos: list) -> tuple:
    if not pos:
        return (0, 0.0, 0.0)
    xs, ys, zs = pos[0::3], pos[1::3], pos[2::3]
    diag = math.dist((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))
    return (len(xs), diag, sum(zs) / len(zs))


def score(a: dict, b: dict) -> float:
    pa, pb = a.get("positions") or [], b.get("positions") or []
    na, nb = len(pa) // 3, len(pb) // 3
    if na != nb:
        n1, d1, z1 = _bbox(pa)
        n2, d2, z2 = _bbox(pb)
        geo = abs(d1 - d2) * 10 + abs(z1 - z2) * 10 + abs(n1 - n2) / max(n1, n2, 1) * 20
    else:
        geo = _rms(pa, pb)
    col = _rms(a.get("colors") or [], b.get("colors") or []) * 100.0
    ro = _rms(a.get("rough") or [], b.get("rough") or []) * 40.0
    return geo + col + ro


def _nice_step(span: float) -> float:
    raw = max(span / 200.0, 1e-4)
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 5, 10):
        if raw <= m * mag:
            return round(max(m * mag, 1e-4), 6)
    return round(10 * mag, 6)


def _v0(sig: dict, section: str, key: str, lo: float, hi: float) -> float:
    for pre in ((section + "."), "petal.", "flower."):
        v = sig.get(pre + key)
        if isinstance(v, (int, float)):
            return max(lo, min(hi, float(v)))
    return (lo + hi) / 2.0


def audit_key(section: str, key: str, lo: float, hi: float, preset: str, sig: dict) -> dict:
    """量响应曲线 → 判死键 → 裁掉两端「响应不再长」和「根本看不见」的行程。"""
    path = "/api/petal" if section == "petal" else "/api/flower-full"
    v0 = _v0(sig, section, key, lo, hi)
    try:
        base = _get(path, {"preset": preset, key: v0})
    except Exception as e:
        return {"section": section, "key": key, "min": lo, "max": hi, "error": str(e)[:140]}

    d0 = _diag(base)

    def curve(a: float, b: float, n: int) -> list:
        """返回 [(值, 相对 v0 的形变分数, 包围盒对角线相对 v0 的比), ...]"""
        vs = [a + (b - a) * i / (n - 1) for i in range(n)]
        out = []
        for v in vs:
            try:
                d = _get(path, {"preset": preset, key: v})
            except Exception:
                d = None
            out.append((v, score(base, d) if d else 0.0,
                        (_diag(d) / d0 if (d and d0) else 1.0)))
        return out

    def bounds_of(cv):
        """从两端往里收：裁掉「响应已不动」的平台，和「形已经塌了」的退化段。"""
        n = len(cv)
        rm = max(c[1] for c in cv) or 1e-9
        L, R = 0, n - 1
        while L < n - 4 and abs(cv[L + 2][1] - cv[L][1]) < FLAT * rm:
            L += 1
        while R > L + 3 and abs(cv[R - 2][1] - cv[R][1]) < FLAT * rm:
            R -= 1
        # 退化：花瓣卷成筒/细条后包围盒塌缩、或异常炸开 —— 那段不给人拖
        i0 = min(range(n), key=lambda i: abs(cv[i][0] - v0))
        bad = [not (DEGEN_LO <= cv[i][2] <= DEGEN_HI) for i in range(n)]
        lo_i = i0
        while lo_i - 1 >= 0 and not bad[lo_i - 1]:
            lo_i -= 1
        hi_i = i0
        while hi_i + 1 < n and not bad[hi_i + 1]:
            hi_i += 1
        L = max(L, lo_i)
        R = min(R, hi_i)
        return cv[L][0], cv[R][0]

    c = curve(lo, hi, COARSE)
    rmax = max(x[1] for x in c)
    if rmax < DEAD_SCORE:
        return {"section": section, "key": key, "min": lo, "max": hi, "v0": round(v0, 4),
                "dead": True, "peak": round(rmax, 5)}
    a, b = bounds_of(c)
    if b - a > 0:
        fa, fb = bounds_of(curve(a, b, 9))
        if fb - fa > (hi - lo) * 0.01:
            a, b = fa, fb
    span = b - a
    pad = span * 0.12
    sug_lo = round(max(lo, a - pad), 4)
    sug_hi = round(min(hi, b + pad), 4)
    orig = hi - lo
    shrink = 1 - (sug_hi - sug_lo) / orig if orig else 0.0
    if not (sug_lo <= v0 <= sug_hi):                   # 裁完把当前值裁掉了 ⇒ 结果不可信，别动
        sug_lo, sug_hi, shrink = lo, hi, 0.0
    if shrink < KEEP_FULL:                             # 本来就好用，别动
        sug_lo, sug_hi = lo, hi
        shrink = 0.0
    return {"section": section, "key": key, "min": lo, "max": hi, "v0": round(v0, 4),
            "dead": False, "peak": round(rmax, 4), "window": [round(a, 4), round(b, 4)],
            "suggest": [sug_lo, sug_hi], "shrink": round(shrink, 3),
            "step": _nice_step(sug_hi - sug_lo)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--preset", default="shuangsheng_kurong_r")
    ap.add_argument("--card", default="presets/_forge/luck-019.json")
    ap.add_argument("--only", default="")
    ap.add_argument("--meta", default="/tmp/param_meta.json")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("-j", "--jobs", type=int, default=8)
    a = ap.parse_args(argv)

    meta = json.loads(Path(a.meta).read_text(encoding="utf-8"))
    card = json.loads((ROOT / a.card).read_text(encoding="utf-8"))
    sig = (card.get("creatures") or [{}])[0].get("signature", {})
    want = set(x for x in a.only.split(",") if x)

    COND_PREFIX = ("whorl_", "spiral_", "zygomorphy", "overlap_", "relax_", "tilt_jitter",
                   "calyx_", "pedicel_", "carpel_", "nectary_", "ovule_")
    rows = []
    for sec, lst in meta.items():
        if want and sec not in want:
            continue
        for k, lo, hi, _st in lst:
            if lo is None or hi is None or lo == hi:
                continue
            rows.append((sec, k, float(lo), float(hi)))

    COND_PREFIX = ("whorl_", "spiral_", "zygomorphy", "overlap_", "relax_", "tilt_jitter",
                   "calyx_", "pedicel_", "carpel_", "nectary_", "ovule_")
    out = []
    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        futs = [ex.submit(audit_key, s, k, lo, hi, a.preset, sig) for s, k, lo, hi in rows]
        for f in futs:
            out.append(f.result())

    err = [r for r in out if r.get("error")]
    dead = [r for r in out if r.get("dead")]
    tight = sorted([r for r in out if not r.get("dead") and r["shrink"] >= 0.3],
                   key=lambda r: -r["shrink"])
    print(f"扫描 {len(out)} 键（{a.preset}）：死键 {len(dead)}｜区间过宽 {len(tight)}｜出错 {len(err)}\n")
    for r in dead:
        r["kind"] = "cond" if r["key"].startswith(COND_PREFIX) else "wired"
        tag = "需先开依赖" if r["kind"] == "cond" else "本路由没接线"
        print(f"  ☠ {r['section']}.{r['key']:24s} [{r['min']}, {r['max']}] 峰值 {r['peak']} —— {tag}")
    print()
    for r in tight:
        print(f"  ✂ {r['section']}.{r['key']:24s} [{r['min']}, {r['max']}] → "
              f"[{r['suggest'][0]}, {r['suggest'][1]}]（当前值 {r['v0']}，裁 {r['shrink']*100:.0f}%，step {r['step']}）")
    for r in err:
        print(f"  ‼ {r['section']}.{r['key']}: {r['error']}")

    rep = ROOT / "presets" / "_audit"
    rep.mkdir(parents=True, exist_ok=True)
    (rep / f"param_range_{a.preset}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    if a.write:
        ov = {"_note": "滑杆区间覆盖：tools/param_range_audit.py 实测生成；服务端启动时用它覆盖 META 默认区间",
              "_preset": a.preset, "dead": [], "sections": {}}
        for r in dead:
            ov["dead"].append({"key": f"{r['section']}.{r['key']}", "kind": r.get("kind", "wired")})
        for r in tight:
            ov["sections"].setdefault(r["section"], {})[r["key"]] = {
                "min": r["suggest"][0], "max": r["suggest"][1], "step": r["step"]}
        p = ROOT / "schemas" / "param_range_overrides.json"
        p.write_text(json.dumps(ov, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n写入 {p}：{sum(len(v) for v in ov['sections'].values())} 键收窄 + {len(ov['dead'])} 死键标记")
    return 0


if __name__ == "__main__":
    sys.exit(main())
