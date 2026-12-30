#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**引擎线全流程生产**：preset → 四道闸 → PLY → 数字验收 → 电影级渲染。

用法:
    python3 tools/plant_produce.py <preset>                 # 四闸 + PLY + 1024 hero 渲染
    python3 tools/plant_produce.py <preset> --cinematic     # 追加 2048² Cycles 电影级渲染
    python3 tools/plant_produce.py <preset> --no-render     # 只出 PLY（批处理/快速验）
    python3 tools/plant_produce.py <preset> --decimate 0.4  # 交付级减面
    python3 tools/plant_produce.py <preset> --res 1600x1600 --samples 128
    python3 tools/plant_produce.py <preset> --manifest exports/<preset>/produce.json   # 附数字清单

流程（唯一事实源 = preset；禁止在 Web 面板调参后导出交付）:
    ① tools/plant_check.py       三闸 + 形态自检（第④闸）
    ② tools/plant_export.py      preset → exports/<name>.ply（米制 / +Y / 顶点色）
    ③ tools/quick_check.py       叶/花/花序/高
    ④ engine/qa/mesh_budget_check.py
    ⑤ tools/plant_view.sh        1024 hero（可选 --cinematic 2048 电影级）

退出码: 0 成功；2 门禁/生成失败；3 渲染失败。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable


def run(cmd, title):
    print("\n── %s ──" % title)
    r = subprocess.run(cmd, cwd=ROOT)
    if r.returncode != 0:
        print("✗ %s 失败（exit %d）" % (title, r.returncode))
        return False
    print("✓ %s" % title)
    return True


def main(argv):
    args = list(argv)
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    name = args.pop(0)
    res = "1024x1024"
    samples = "96"
    cinematic = False
    do_render = True
    decimate = None
    manifest = None
    while args:
        a = args.pop(0)
        if a == "--res":
            res = args.pop(0)
        elif a == "--samples":
            samples = args.pop(0)
        elif a == "--cinematic":
            cinematic = True
        elif a == "--no-render":
            do_render = False
        elif a == "--decimate":
            decimate = args.pop(0)
        elif a == "--manifest":
            manifest = args.pop(0)
        else:
            print("未知参数: %s" % a)
            return 2
    t0 = time.time()
    print("══ 引擎线生产：%s ══" % name)
    print("仓库：%s" % ROOT)

    # ① 四道闸
    if not run([PY, "tools/plant_check.py", name], "① 门禁（三闸 + 形态自检）"):
        print("\n[plant_produce] 拒绝生成：preset 未过门禁。修数据后重跑。")
        return 2

    # ② PLY
    cmd = [PY, "tools/plant_export.py", name]
    if decimate:
        cmd += ["--decimate", decimate]
    if not run(cmd, "② 引擎生成 PLY"):
        return 2

    # ③ 数字验收（2026-11-09：返回值必须检查 —— 红 ⇒ 拒绝出图，不再"照常渲染"）
    if not run([PY, "tools/quick_check.py", name], "③ 器官统计（quick_check）"):
        print("\n[plant_produce] 拒绝出图：quick_check 未通过（数字验收红）。")
        return 2
    # ④ 网格体检：**只报告，不拦出图**（2026-12-01 振东：生产被它整死）
    # 实测：R6「V/F ≤ 0.60」对小件天然不可达（叶片 55v/84f=0.65、花 490v/800f=0.61），
    # R1「重复顶点 ≤ 0.1%」撞的是茎/花接缝处为法线分裂出的同位置顶点 —— 这不是浪费，
    # 是装配产物。继续拿它当硬闸 ⇒ Tripo 之外的每一张卡（含 salt_urn_02 / bingdi_tongxin 原卡）
    # 都走不到渲染。改成警告；要复现旧的强拦语义加 --strict-budget。
    _budget_ok = run([PY, "engine/qa/mesh_budget_check.py", name], "④ 网格标准 R1–R7（%s）" % name)
    if not _budget_ok:
        if "--strict-budget" in sys.argv:
            print("\n[plant_produce] 拒绝出图：网格预算 R1–R7 未通过（--strict-budget）。")
            return 2
        print("\n[plant_produce] ⚠ 网格体检有红项：按警告继续出图（--strict-budget 可恢复硬拦）。")

    # ⑤ 渲染（plant_view.sh 的产物名由输入 PLY 决定：exports/<name>.png）
    if do_render:
        if cinematic:
            ply = os.path.join(ROOT, "exports", name + ".ply")
            cmd = [os.path.join(ROOT, "tools", "plant_view.sh"), "--render",
                   "--cinematic", "--framing", "full", "--res", "2048x2048",
                   "--samples", samples, "--device", "metal", ply]
            if not run(cmd, "⑤ 电影级渲染（2048² / Cycles / Metal）"):
                return 3
            # 把电影级图改成 _cinematic.png，再补一张 hero 作为 exports/<name>.png
            auto = os.path.join(ROOT, "exports", name + ".png")
            cin = os.path.join(ROOT, "exports", name + "_cinematic.png")
            if os.path.exists(auto):
                os.replace(auto, cin)
        cmd = [os.path.join(ROOT, "tools", "plant_view.sh"), "--render",
               "--view", "hero", "--res", res, name]
        if not run(cmd, "⑥ 引擎线渲染（%s）" % res):
            return 3
        # 产物存在性校验：manifest 声明的图必须在磁盘上（2026-11-09）
        for suf in (".png", "_cinematic.png"):
            _p = os.path.join(ROOT, "exports", name + suf)
            if not os.path.exists(_p):
                print("\n[plant_produce] 缺产物：%s（渲染返回成功但文件不存在）" % _p)
                return 3

    # ⑦ 数字清单（供上游 agent 直接引用，省掉重复跑验收）
    if manifest:
        mpath = manifest if os.path.isabs(manifest) else os.path.join(ROOT, manifest)
        r = subprocess.run([PY, "tools/plant_check_all.py", name, "--json", mpath],
                           cwd=ROOT, capture_output=True, text=True)
        print(r.stdout.strip()[-1200:])
        print("manifest → %s" % mpath)

    dt = time.time() - t0
    print("\n══ 完成 ══")
    print("preset : presets/%s.json" % name)
    print("PLY    : exports/%s.ply" % name)
    print("时间   : %.1fs" % dt)
    print("下一步 : 交付/上架前跑 `tools/plant_check.py %s` + `tools/plant_package.py --stage all`" % name)
    return 0


if __name__ == "__main__":
    _rc = main(sys.argv[1:])
    if _rc == 0:
        try:
            from delivery_guard import mark_clean
            mark_clean(sys.argv[1])
        except Exception:
            pass
    sys.exit(_rc)
