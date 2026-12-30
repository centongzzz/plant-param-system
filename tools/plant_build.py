#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**一条命令的自动出图流水线**：只给 preset，程序自己跑完全程。

    plant_build.py <preset名> [--view side|hero|front|top] [--res WxH] [--no-render]
                       [--seed N] [--autotune 0|1|random]
    plant_build.py --all [--view ...] [--no-render]

流程（每一步都有硬闸，任何一步不过就**拒绝往下走**）：
    ① 合法性闸：preset schema 校验（engine/qa/preset_schema_check.py）
                 —— 非法枚举/越界/未知键 ⇒ **不导出**（exit 2）
    ② 生成：    tools/plant_export.py → PLY（顶点色，米制）
    ③ 出图：    tools/plant_view.sh --render → Blender → PNG
    ④ 汇总：    每个 preset 一行状态；--all 时给总表

退出码：0 全部成功 / 1 有失败 / 2 校验不过（未生成）
"""
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
PY = sys.executable
PRESET_DIR = os.path.join(ROOT, "presets")


def validate(name):
    """① 合法性闸：返回 (ok, 违规列表)。"""
    from engine.qa.preset_schema_check import check_preset_file
    path = os.path.join(ROOT, "presets", name + ".json")
    if not os.path.exists(path):
        return False, [("-", "-", "找不到 preset: %s" % path)]
    bad = check_preset_file(path)
    return (not bad), bad


def build_one(name, view="side", res="1200x1500", render=True, seed=None, autotune=None,
              debug_parts=False):
    """seed：临时覆盖 preset 的 seed ⇒ 同一物种的另一个个体（同 seed 可复现）。"""
    # ⚠ 2026-11-09：原来直接改写 presets/<name>.json 且**不还原**（威胁"preset 是唯一事实源"）。
    #   现在：先备份为 .seedbak，进程退出（含异常）自动还原；启动时若发现残留 bak 先自愈。
    _seed_p = os.path.join(PRESET_DIR, name + ".json")
    _seed_bak = _seed_p + ".seedbak"
    if os.path.exists(_seed_bak):
        import shutil as _sh
        _sh.move(_seed_bak, _seed_p)          # 上次异常退出 ⇒ 自愈
    if seed is not None:
        import json as _json, shutil as _sh, atexit as _atexit
        _sh.copyfile(_seed_p, _seed_bak)
        _j = _json.load(open(_seed_p, encoding="utf-8"))
        _j["seed"] = int(seed)
        with open(_seed_p, "w", encoding="utf-8") as _f:
            _json.dump(_j, _f, ensure_ascii=False, indent=2)
            _f.write("\n")
        _atexit.register(lambda: os.path.exists(_seed_bak) and _sh.move(_seed_bak, _seed_p))
        print("[plant_build] seed=%d 为**临时覆盖**（退出后自动还原 presets/%s.json）" % (int(seed), name))
    t0 = time.time()
    ok, bad = validate(name)
    if not ok:
        return {"name": name, "stage": "校验", "ok": False,
                "msg": "；".join("%s.%s -> %s" % (s, k, m) for s, k, m in bad[:3]),
                "sec": time.time() - t0}
    # ④ 形态自检（数据级失败 ⇒ 拒绝生成；E 缺口/不可判不阻塞）
    _sc = os.path.join(ROOT, "engine", "qa", "shape_selfcheck.py")
    _r = subprocess.run([PY, _sc, name, "--json"], capture_output=True, text=True, cwd=ROOT)
    _sum = None
    if _r.returncode in (0, 1):
        try:
            import json as _json
            _sum = _json.loads((_r.stdout or "").strip().splitlines()[-1])["summary"]
        except Exception:
            _sum = None
    if _r.returncode != 0 or _sum is None or _sum["data_fail"] > 0:
        return {"name": name, "stage": "形态自检", "ok": False,
                "msg": "数据级失败 %s；跑 python3 engine/qa/shape_selfcheck.py %s 看明细"
                       % (_sum["data_fail"] if _sum else "运行失败", name),
                "sec": time.time() - t0}
    args = [PY, os.path.join(ROOT, "tools", "plant_export.py"), name]
    if autotune is not None:
        args += ["--autotune", str(autotune)]
    if debug_parts:
        args += ["--debug-parts"]
    r = subprocess.run(args, capture_output=True, text=True, cwd=ROOT)
    if r.returncode != 0:
        return {"name": name, "stage": "生成", "ok": False,
                "msg": (r.stderr or r.stdout).strip().splitlines()[-1:] or ["导出失败"],
                "sec": time.time() - t0}
    msg = (r.stdout or "").strip().splitlines()[-1] if r.stdout else ""
    if render:
        cmd = [os.path.join(ROOT, "tools", "plant_view.sh"), "--render",
               "--view", view, "--res", res, name]
        r2 = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
        if r2.returncode != 0:
            return {"name": name, "stage": "出图", "ok": False,
                    "msg": (r2.stderr or "").strip().splitlines()[-1:] or ["渲染失败"],
                    "sec": time.time() - t0}
    return {"name": name, "stage": "完成", "ok": True, "msg": msg,
            "sec": time.time() - t0}


def main(argv):
    args = list(argv)
    view, res, render = "side", "1200x1500", True
    seed = None
    autotune = None
    debug_parts = False
    names = []
    while args:
        a = args.pop(0)
        if a == "--all":
            d = os.path.join(ROOT, "presets")
            from engine.qa.preset_schema_check import SKIP_FILES
            names = [f[:-5] for f in sorted(os.listdir(d))
                     if f.endswith(".json") and not f.startswith("._")
                     and f not in SKIP_FILES]
        elif a == "--view":
            view = args.pop(0)
        elif a == "--res":
            res = args.pop(0)
        elif a == "--no-render":
            render = False
        elif a == "--seed":
            seed = int(args.pop(0))
        elif a == "--autotune":
            autotune = args.pop(0)
        elif a == "--debug-parts":
            debug_parts = True
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        else:
            names.append(a)
    if not names:
        print(__doc__)
        return 2
    rows = []
    for nm in names:
        row = build_one(nm, view, res, render, seed, autotune, debug_parts)
        rows.append(row)
        flag = "✓" if row["ok"] else "✗"
        print("%s %-28s %-4s %6.1fs  %s" % (flag, row["name"], row["stage"],
                                            row["sec"], row["msg"][:70]))
    nbad = sum(1 for r in rows if not r["ok"])
    print("-" * 64)
    print("完成 %d/%d，失败 %d" % (len(rows) - nbad, len(rows), nbad))
    if nbad:
        st = {r["stage"] for r in rows if not r["ok"]}
        return 2 if "校验" in st else 1
    return 0


if __name__ == "__main__":
    _rc = main(sys.argv[1:])
    if _rc == 0:
        try:
            from delivery_guard import mark_debug
            for _a in sys.argv[1:]:
                if not _a.startswith("-") and _a != "all":
                    mark_debug(_a, "plant_build 是调试旁路（未经 plant_chain→plant_produce 全链）",
                               source="plant_build")
        except Exception:
            pass
    sys.exit(_rc)
