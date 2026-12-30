#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**一次跑完全部验收**（给验收 agent 用：1 条命令 → 1 份 JSON）。

用法:
    python3 tools/plant_check_all.py <preset> [--json <out.json>] [--raw]

跑：① tools/plant_check.py（四闸）② tools/quick_check.py ③ engine/qa/mesh_budget_check.py
     ④ 读 exports/<preset>.ply 的 header（顶点/面/大小）
输出：stdout 一份紧凑 JSON（也写 --json 文件），供上游 agent 直接引用，不必再读长日志。

**失败会带原因**（2026-11-08 加）：任一子检查红掉时，把它的失败行抽出来放进
`checks.<name>.reasons` 与顶层 `failures`（`--raw` 时附完整 stdout）。
⇒ agent 不再需要「红了一次 → 再单独跑 plant_check.py / shape_selfcheck.py 才知道为什么」。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable

MAX_REASONS = 8


def run(cmd, timeout=90):
    """跑子检查；超时返回 124，绝不卡死（2026-11-10 shape_selfcheck 卡死教训）。"""
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout + p.stderr, round(time.time() - t0, 1)
    except subprocess.TimeoutExpired:
        return 124, "[TIMEOUT %ss] %s" % (timeout, " ".join(cmd)), round(time.time() - t0, 1)


# 失败行的口径：显式 ✗ / ⇒（闸的"不进入后续流程"）/ 数量缺口 / 常见判词
_FAIL_RE = re.compile(r"(✗|⇒|缺\s*\d|FAIL|失败|不一致|超出|非法|必须|期望|actual|expected)")
_SKIP_RE = re.compile(r"^(=+|-+|──\s*$)")


def reasons_of(text):
    """从子检查输出里抽失败原因（最多 MAX_REASONS 行）。抽不到时退回末 6 行。"""
    lines = [l.rstrip() for l in text.splitlines()]
    lines = [l for l in lines if l.strip() and not _SKIP_RE.match(l.strip())]
    hit = [l for l in lines if _FAIL_RE.search(l)]
    if not hit:
        hit = lines[-6:]
    return [l[:300] for l in hit[:MAX_REASONS]]


def ply_header(path):
    if not os.path.exists(path):
        return None
    v = f = 0
    with open(path, "rb") as fh:
        while True:
            line = fh.readline()
            if not line:
                break
            if line.startswith(b"element vertex"):
                v = int(line.split()[-1])
            elif line.startswith(b"element face"):
                f = int(line.split()[-1])
            elif line.strip() == b"end_header":
                break
    return {"verts": v, "faces": f,
            "size_mb": round(os.path.getsize(path) / 1048576, 2)}


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    name = argv[0]
    out_json = None
    raw = "--raw" in argv
    no_shape = "--no-shape" in argv   # 跳过 shape_selfcheck（会卡死，2026-11-10 教训）
    # --static：**Phase B（参数层）只跑不生成网格的闸**。
    # 依据四阶段分工（docs/155 §3）：Phase B 保证「preset 质量由程序保证」——
    # 完备性/合法性/冲突/合规/层级/参数覆盖/装配不变量，全部是**读 JSON** 的静态判定。
    # 形态自检/quick_check/mesh_budget 需要**真生成几何**，属 Phase C（生产+验收），
    # 不该在 Phase B 反复跑（实测梨：1216 朵花一次生成 13.4s，其中 86% 是花）。
    static_only = "--static" in argv
    if "--json" in argv:
        out_json = argv[argv.index("--json") + 1]

    res = {"preset": name, "checks": {}, "numbers": {}, "files": {}}
    t0 = time.time()

    _cmd = [PY, "tools/plant_check.py", name]
    if no_shape or static_only:
        _cmd.append("--no-shape")
    rc, text, dt = run(_cmd)
    res["checks"]["gates"] = {"pass": rc == 0, "exit": rc, "sec": dt}
    if rc != 0:
        res["checks"]["gates"]["reasons"] = reasons_of(text)
        if raw:
            res["checks"]["gates"]["stdout"] = text[-4000:]
    # 形态自检的「不可判（UNK）」必须可见：默认不阻塞，但要在 manifest 里报数
    # （2026-11-09：原来只报 ✓X/11，看不出有多少项根本没判）
    if not no_shape and not static_only:
      try:
        _rc2, _t2, _ = run([PY, "engine/qa/shape_selfcheck.py", name, "--json"], timeout=60)
        _j2 = json.loads(_t2[_t2.find("{"):_t2.rfind("}") + 1])
        _cs = _j2.get("checks") or []
        # ⚠ 状态串是 "unknown"（不是 "unk"）；2026-11-09 因写错匹配口径导致 UNK 全被算成 0
        def _st(c):
            v = str(c.get("status", "")).lower()
            return "unk" if v in ("unk", "unknown", "undetermined") else v
        res["shape_unk"] = [c.get("name") for c in _cs if _st(c) == "unk"]
        res["shape_counts"] = {k: sum(1 for c in _cs if _st(c) == k)
                               for k in ("pass", "fail", "na", "unk")}
        _tot = len(_cs) or 1
        res["shape_coverage"] = round(res["shape_counts"]["pass"] / _tot, 3)
      except Exception as e:
        res["shape_counts"] = {"error": str(e)[:120]}
    else:
        res["shape_counts"] = {"skipped": "self_check 已按 --no-shape 跳过（卡死防护，2026-11-10）"}

    m = re.findall(r"形态自检\s*✓\s*(\d+)/(\d+)", text)
    if m:
        res["checks"]["shape_selfcheck"] = "%s/%s" % (m[-1][0], m[-1][1])
        res["shape_selfcheck"] = res["checks"]["shape_selfcheck"]

    if static_only:
        res["checks"]["quick"] = {"pass": True, "exit": 0, "sec": 0.0,
                                  "skipped": "Phase B：几何检查属 Phase C（需生成网格）"}
        res["checks"]["shape_selfcheck"] = {"pass": True, "exit": 0, "sec": 0.0,
                                            "skipped": "Phase B：形态自检需生成几何，属 Phase C"}
        text = ""
        rc = 0
    else:
        rc, text, dt = run([PY, "tools/quick_check.py", name])
    res["checks"].setdefault("quick", {"pass": rc == 0, "exit": rc, "sec": dt})
    if rc != 0:
        res["checks"]["quick"]["reasons"] = reasons_of(text)
        if raw:
            res["checks"]["quick"]["stdout"] = text[-4000:]
    mm = re.search(r"整株:\s*高\s*([\d.]+)\s*mm\s*花序\s*(\d+)\s*花\s*(\d+)\s*花柄\s*(\d+)\s*叶\s*(\d+)", text)
    if mm:
        res["numbers"] = {"height_mm": float(mm.group(1)), "inflorescences": int(mm.group(2)),
                          "flowers": int(mm.group(3)), "pedicels": int(mm.group(4)),
                          "leaves": int(mm.group(5))}
    fm = re.search(r"花顶点\s*(\d+)", text)
    if fm:
        res["numbers"]["flower_verts"] = int(fm.group(1))
    # 叶密度口径见 verify_metrics.py（同域：全株叶数 ÷ 轴系总弧长），本工具不重复算

    # 迭代档（--fast）：mesh_budget 只测整株（省 43% 时间）；交付档跑完整四段
    if static_only:
        res["checks"]["mesh_budget"] = {"pass": True, "exit": 0, "sec": 0.0,
                                        "skipped": "Phase B：几何检查属 Phase C（需生成网格）"}
        rc = 0
    else:
        _mb_cmd = [PY, "engine/qa/mesh_budget_check.py", name]
        if "--fast" in argv:
            _mb_cmd.append("--only-plant")
        rc, text, dt = run(_mb_cmd)
    res["checks"].setdefault("mesh_budget", {"pass": rc == 0, "exit": rc, "sec": dt})
    if rc != 0:
        res["checks"]["mesh_budget"]["reasons"] = reasons_of(text)
        if raw:
            res["checks"]["mesh_budget"]["stdout"] = text[-4000:]

    # ── 参数层门禁（2026-11-09 新增）：参数→门禁覆盖 + 装配不变量 ──
    for _key, _script in (("param_gate_coverage", "engine/qa/param_gate_coverage_check.py"),
                          ("assembly_invariant", "engine/qa/assembly_invariant_check.py")):
        _sp = os.path.join(ROOT, _script)
        if not os.path.exists(_sp):
            # 门禁缺失 = FAIL，不是"跳过通过"（AGENTS §5：工具缺失要报错，不是没输出=通过）
            res["checks"][_key] = {"pass": False, "exit": 127,
                                   "reasons": ["门禁脚本缺失：%s（不许静默跳过）" % _script]}
            continue
        rc, text, dt = run([PY, _script, name])
        res["checks"][_key] = {"pass": rc == 0, "exit": rc, "sec": dt}
        if rc != 0:
            res["checks"][_key]["reasons"] = reasons_of(text)
            if raw:
                res["checks"][_key]["stdout"] = text[-4000:]

    # ── manifest 口径（2026-11-09）：补 seed / leaf_lod / 带路径 / 存在性 ──
    _ppath = os.path.join(ROOT, "presets", name + ".json")
    _seed = None
    try:
        _seed = json.load(open(_ppath, encoding="utf-8")).get("seed")
    except Exception:
        pass
    res["meta"] = {"preset": _ppath, "seed": _seed,
                   "leaf_lod": {"quick": 6, "ply": 18},
                   "generated_by": "tools/plant_check_all.py"}

    ply = os.path.join(ROOT, "exports", name + ".ply")
    _hdr = ply_header(ply)
    res["files"]["ply"] = dict(_hdr or {"verts": 0, "faces": 0, "size_mb": 0.0},
                                path=ply, exists=bool(_hdr))
    for _key, _suf in (("hero", ".png"), ("cinematic", "_cinematic.png")):
        _p = os.path.join(ROOT, "exports", name + _suf)
        _e = os.path.exists(_p)
        res["files"][_key] = {"path": _p, "exists": _e,
                              "size_mb": round(os.path.getsize(_p) / 1048576, 2) if _e else 0.0}
    # 向后兼容旧键（".png" / "_cinematic.png"）
    res["files"][".png"] = res["files"]["hero"]
    res["files"]["_cinematic.png"] = res["files"]["cinematic"]
    try:
        from delivery_guard import is_deliverable, read_mark
        _ok, _why = is_deliverable(name)
        res["delivery"] = {"deliverable": _ok, "reason": _why, "mark": read_mark(name)}
    except Exception as e:
        res["delivery"] = {"deliverable": False, "reason": "守卫不可用：%s" % e}
    res["consistency"] = {
        "ply_exists": res["files"]["ply"]["exists"],
        "hero_exists": res["files"]["hero"]["exists"],
        "cinematic_exists": res["files"]["cinematic"]["exists"],
        "note": "文件缺失不判失败（可能被单独调用）；plant_produce 渲染后会强制校验",
    }

    res["failures"] = [
        {"check": k, "reasons": v.get("reasons", [])}
        for k, v in res["checks"].items()
        if isinstance(v, dict) and not v.get("pass", True)
    ]
    res["pass"] = not res["failures"]
    res["total_sec"] = round(time.time() - t0, 1)
    blob = json.dumps(res, ensure_ascii=False, indent=2)
    print(blob)
    if out_json:
        os.makedirs(os.path.dirname(os.path.abspath(out_json)), exist_ok=True)
        with open(out_json, "w", encoding="utf-8") as fh:
            fh.write(blob + "\n")
    return 0 if res["pass"] else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
