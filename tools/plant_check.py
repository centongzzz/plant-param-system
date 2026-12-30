#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**preset 质量闸（统一入口）**：完备性 → 合法性 → 冲突 → 才准生成。

用户 2026-11-05：
    「preset 检测的第一步就要包含完备性检查，否则报错，不进入后续流程」
    「如果 preset 完备了，那么需要检测 agent 整理的参数从植物学上是否有相互矛盾」
    「这些需要固化成 agent 的工作流，从而保证 preset 的质量」

顺序（**任一步不过就停，不进入下一步**）：
    ① 完备性  engine/qa/preset_completeness_check.py  —— 必需参数是否都显式写出
    ② 合法性  engine/qa/preset_schema_check.py        —— 枚举/范围/类型/未知键
    ③ 冲突    engine/qa/preset_conflict_check.py       —— 参数间植物学矛盾（规则表在数据层）
    ④ 死键    engine/qa/preset_deadkey_audit.py        —— schema 有但引擎不读（只报告，不拦）

用法：
    plant_check.py <preset> [<preset> ...]      # 检查
    plant_check.py --all                       # 全部
    plant_check.py --affected <preset> [...]    # **L1 迭代档**：preset 四道闸 + 只跑「本次改动受影响」的门禁
    plant_check.py --distinct <preset> <preset> [...]   # 追加**区分度门禁**（docs/176 T5）：多物种骨架指纹成对比较
    plant_check.py --affected <preset> --delivery   # 追加交付档门禁（snap_geo 基线 + 全量）
退出码：0 全通过 / 1 有不过 / 2 用法错
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main(argv):
    args = list(argv)
    names = []
    affected = False
    delivery = False
    distinct = False
    no_shape = False
    while args:
        a = args.pop(0)
        if a == "--all":
            from engine.qa.preset_schema_check import SKIP_FILES
            d = os.path.join(ROOT, "presets")
            names = [f[:-5] for f in sorted(os.listdir(d))
                     if f.endswith(".json") and not f.startswith("._") and f not in SKIP_FILES]
        elif a == "--no-shape":
            no_shape = True   # 形态自检跳过（卡死防护）：闸 ④ 里生效
        elif a == "--affected":
            affected = True
        elif a == "--delivery":
            delivery = True
        elif a == "--distinct":
            distinct = True
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        else:
            names.append(a)
    if not names:
        print(__doc__)
        return 2
    import tools.web_preview_server as W
    from engine.qa.preset_completeness_check import analyze
    from engine.qa.preset_schema_check import check_preset_file
    from engine.qa.preset_conflict_check import check_preset as conflict_check
    std = json.load(open(os.path.join(ROOT, "schemas", "_preset_required.json"), encoding="utf-8"))
    req = {sec: [i for i in items if i.get("required")]
           for sec, items in (std.get("sections") or {}).items()}
    nbad = 0
    for n in names:
        print("── %s" % n)
        # ① 完备性
        try:
            r = analyze(n, req)
            gaps = r["req_gap"]
        except Exception as e:
            print("   ① 完备性  异常 %s" % e); gaps = [("-", "-", str(e))]
        if gaps:
            nbad += 1
            print("   ① 完备性  ✗ 缺 %d 项：%s" % (
                len(gaps), "、".join("%s.%s" % (s, p) for s, p, _ in gaps[:8])))
            print("      ⇒ 不进入后续流程")
            continue
        print("   ① 完备性  ✓（必需项全显式写出）")
        # ② 合法性
        bad = check_preset_file(os.path.join(ROOT, "presets", n + ".json"))
        if bad:
            nbad += 1
            print("   ② 合法性  ✗ %d 项：%s" % (len(bad), "；".join(
                "%s.%s -> %s" % (s, k, m) for s, k, m in bad[:4])))
            print("      ⇒ 不进入后续流程")
            continue
        print("   ② 合法性  ✓")
        # ③ 冲突（**按严重度分流**，2026-12-01）
        # 规则表里 severity 有三档，但旧实现一律当阻塞 ⇒ 一株 0.6m 的木本灌木必定撞
        # C09「株高<1m 却标木本」、披针垂叶必撞 C08「曲率>8°」，于是**连原卡
        # salt_urn_02 / bingdi_tongxin 都过不了闸**，生产第一步就挂。
        # 现在：high 阻塞；medium/low 只打「自洽提醒」，不拦流程。
        cf = conflict_check(n)
        _hard = [c for c in cf if str(c[1]).lower() == "high"]
        _soft = [c for c in cf if str(c[1]).lower() != "high"]
        if _hard:
            nbad += 1
            print("   ③ 冲突    ✗ %d 条（high）：" % len(_hard))
            for rid, sev, why, fix in _hard:
                print("      [%s/%s] %s" % (rid, sev, why))
                if fix:
                    print("          ⇒ %s" % fix)
            print("      ⇒ 不进入后续流程")
            continue
        if _soft:
            print("   ③ 冲突    ⚠ %d 条自洽提醒（medium/low，不拦）：" % len(_soft))
            for rid, sev, why, fix in _soft:
                print("      [%s/%s] %s" % (rid, sev, why))
                if fix:
                    print("          ⇒ %s" % fix)
        else:
            print("   ③ 冲突    ✓（无植物学矛盾）")
        # ④ 形态自检（docs/151 / docs/152 E07；数据层形态规则 C23/C24 的可执行版）
        import subprocess as _sp
        import sys as _sys
        _sc = os.path.join(ROOT, "engine", "qa", "shape_selfcheck.py")
        if no_shape:
            print("   ④ 形态自检  — 已按 --no-shape 跳过（卡死防护，2026-11-10 教训）")
            print("   ⇒ 通过，可生成：tools/plant_build.py %s" % n)
            continue
        try:
            _r = _sp.run([_sys.executable, _sc, n, "--json"], capture_output=True,
                         text=True, cwd=ROOT, timeout=60)
        except _sp.TimeoutExpired:
            nbad += 1
            print("   ④ 形态自检  ✗ 超时 60s（卡死防护）")
            print("      ⇒ 不进入后续流程（加 --no-shape 跳过）")
            continue
        _sum, _fails = None, []
        if _r.returncode in (0, 1):
            try:
                _doc = json.loads((_r.stdout or "").strip().splitlines()[-1])
                _sum = _doc["summary"]
                _fails = [c["name"] for c in _doc.get("checks", [])
                          if c.get("status") == "fail" and not c.get("gap")]
            except Exception:
                _sum = None
        if _sum is None:
            nbad += 1
            print("   ④ 形态自检  ✗ 运行失败（exit %d）" % _r.returncode)
            print("      ⇒ 不进入后续流程")
            continue
        if _sum["data_fail"] > 0:
            nbad += 1
            print("   ④ 形态自检  ✗ 数据级失败 %d 项：%s" % (
                _sum["data_fail"], "、".join(_fails[:6])))
            print("      ⇒ 不进入后续流程（跑 python3 engine/qa/shape_selfcheck.py %s 看明细）" % n)
            continue
        print("   ④ 形态自检  ✓ %d/%d%s" % (
            _sum["passed"], _sum["total"],
            ("（引擎缺口 %s 不计）" % "/".join(_sum.get("gaps") or [])) if _sum.get("gaps") else ""))
        print("   ⇒ 通过，可生成：tools/plant_build.py %s" % n)
    # ⑤ 区分度门禁（docs/176 T5 / T9）：必须在**成对**比较，不是单 preset 能判的
    if distinct and len(names) >= 2:
        import subprocess as _sp
        _dc = os.path.join(ROOT, "engine", "qa", "distinctiveness_check.py")
        _argv = [sys.executable if False else sys.executable, _dc]
        for _n in names:
            _argv += ["--preset", _n]
        _rd = _sp.run(_argv, capture_output=True, text=True, cwd=ROOT)
        print("-" * 60)
        print("   ⑤ 区分度门禁（%d 个 preset 成对比较）" % len(names))
        for _l in (_rd.stdout or "").splitlines():
            print("      " + _l)
        if _rd.returncode != 0:
            nbad += 1
            print("      ⇒ 区分度不足：先调冠形/枝序/叶层差量，别上架")
    print("=" * 60)
    print("通过 %d / %d" % (len(names) - nbad, len(names)))
    if affected:
        files = _changed_files()
        gates, why = _affected_gates(files, delivery=delivery)
        print("-" * 60)
        print("受影响门禁（L1 迭代档%s）：%d 个" % ("＋交付档" if delivery else "", len(gates)))
        for g in gates:
            print("  · %-26s ← %s" % (g, why.get(g, "-")))
        failed, skipped = _run_gates(gates, why)
        if skipped:
            print("  （无脚本、跳过：%s）" % ", ".join(skipped))
        if failed:
            print("-" * 60)
            for g, msg in failed:
                print("  ✗ %-24s %s" % (g, msg))
            nbad += len(failed)
        else:
            print("  ⇒ 受影响门禁全绿")
        if not delivery:
            print("  提示：交付/上架前请加 --delivery（跑 snap_geo 基线 + 全量）")
    return 1 if nbad else 0


def _changed_files():
    """本次改动的文件（git diff + 未跟踪）。拿不到 git 就返回空。"""
    import subprocess
    try:
        r = subprocess.run(["git", "diff", "--name-only", "HEAD"], cwd=ROOT,
                           capture_output=True, text=True, timeout=20)
        files = [l.strip() for l in r.stdout.splitlines() if l.strip()]
        r2 = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=ROOT,
                            capture_output=True, text=True, timeout=20)
        files += [l.strip() for l in r2.stdout.splitlines() if l.strip()]
    except Exception:
        files = []
    return files


def _affected_gates(files, delivery=False):
    """按 schemas/_gate_map.json 把改动文件映射成门禁集合。"""
    gm_path = os.path.join(ROOT, "schemas", "_gate_map.json")
    if not os.path.exists(gm_path):
        return [], {}
    gm = json.load(open(gm_path, encoding="utf-8"))
    gates, why = [], {}
    for f in files:
        rel = f
        for rule in gm.get("file_rules", []):
            if rel.startswith(rule["pattern"]):
                for g in rule["gates"]:
                    if g == "__SELF__":
                        g = os.path.basename(rel).replace(".py", "")
                    if g not in gates:
                        gates.append(g); why[g] = rel
                break
    for g in gm.get("always", []):
        if g not in gates:
            gates.append(g); why[g] = "always"
    if delivery:
        for g in gm.get("delivery_only", []):
            if g not in gates:
                gates.append(g); why[g] = "delivery"
    return gates, why


def _run_gates(gates, why):
    """跑选中的门禁脚本；返回 (失败名单, 无脚本名单)。"""
    import subprocess
    py = sys.executable
    failed, skipped = [], []
    for g in gates:
        script = os.path.join(ROOT, "engine", "qa", g + ".py")
        if not os.path.exists(script):
            skipped.append(g); continue
        try:
            r = subprocess.run([py, script], cwd=ROOT, capture_output=True, text=True, timeout=900)
        except subprocess.TimeoutExpired:
            failed.append((g, "timeout")); continue
        if r.returncode != 0:
            tail = [l for l in (r.stdout or "").splitlines() if l.strip()][-3:]
            failed.append((g, " | ".join(tail)[:200]))
        else:
            print("  \u2713 %-26s (因 %s)" % (g, why.get(g, "-")))
    return failed, skipped


def _guard_main(argv):
    """--force 紧急通道：写 force_log + 把相关 preset 标成不可交付（留痕，不静默）。"""
    if "--force" not in argv:
        return main(argv)
    args = [a for a in argv if a not in ("--force",)]
    reason = "未填"
    if "--reason" in args:
        i = args.index("--reason")
        reason = args[i + 1] if i + 1 < len(args) else "未填"
        args = args[:i] + args[i + 2:]
    names = [a for a in args if not a.startswith("-")]
    rc = main(args)
    if rc != 0:
        try:
            from delivery_guard import mark_forced
            for n in names:
                mark_forced(n, "plant_check", reason)
            print("\n[--force] 已放行并留痕：%s ⇒ 产物标记为**不可交付**" % reason)
            print("[--force] 日志：exports/force_log.jsonl；plant_package 将拒绝打包")
        except Exception as e:
            print("[--force] 留痕失败（%s）⇒ 仍然拒绝放行" % e)
            return rc
        return 0
    return rc


if __name__ == "__main__":
    sys.exit(_guard_main(sys.argv[1:]))
