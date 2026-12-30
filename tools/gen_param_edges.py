#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_param_edges · 从引擎源码自动抽「参数覆盖/依赖边」。

用 AST 扫引擎模块，找两类事实：
  1) **写**：代码把某个参数改写了（`replace(p.assembly, KEY=...)`、`asm.KEY = ...`）
     ⇒ 该参数不是 preset 说了算 ⇒ can_override 应为 false
  2) **读→写**：某参数被读取后用于计算另一个参数（`getattr(asm,"A")` 与
     `replace(asm,B=...)` 同函数内）⇒ A → B 的依赖边

只读扫描，不改任何引擎文件。输出候选边供人工审。
用法：
  python3 tools/gen_param_edges.py                 # 扫默认引擎模块
  python3 tools/gen_param_edges.py --json out.json
"""
from __future__ import annotations

import argparse
import ast
import io
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_CONTAINER_NAMES = {"assembly", "geometry", "surface", "color", "material", "venation"}

DEFAULT_GLOBS = [
    "engine/stem/*.py",
    "engine/leaf/*.py",
    "engine/flower/*.py",
]
# 尚未实现的器官：留占位槽位，不作为卡点（引擎无实现 ⇒ 无边可抽）
SLOTS = {
    "fruit": {"status": "no_engine_impl", "modules": ["engine/fruit/*.py"],
              "note": "果实尚无引擎实现；槽位已留，出现后用 --modules engine/fruit/*.py 补扫"},
}


def _const_str(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _is_getattr(node, names):
    """node 是 getattr(x, "NAME") 且 NAME 在 names 里。"""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "getattr"):
        return None
    if len(node.args) < 2:
        return None
    name = _const_str(node.args[1])
    return name if name in names else None


def scan_module(path: Path):
    """返回 (writes, reads, pairs) —— pairs: [(read_key, write_key, func, line)]。

    pairs ＝ 同一函数内「读了 A 并写 B」⇒ A → B 的派生依赖候选。
    """
    src = io.open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    writes, reads, pairs = {}, {}, []

    for func in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        # 本函数内读到的 assembly 键（记真实行号）
        read_keys = {}
        write_keys = {}
        for node in ast.walk(func):
            # 写：replace(..., KEY=value)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                    and node.func.id == "replace":
                for kw in node.keywords:
                    if kw.arg:
                        # 目标对象：replace(X.assembly, ...) ⇒ X 是被改写者
                        tgt = "?"
                        if node.args:
                            a0 = node.args[0]
                            if isinstance(a0, ast.Attribute):
                                tgt = a0.attr            # e.g. p.assembly → "assembly"
                            elif isinstance(a0, ast.Name):
                                tgt = a0.id              # e.g. sub → "sub"
                        # 容器名（assembly/geometry/…）不是参数键，排除
                        if kw.arg not in _CONTAINER_NAMES:
                            write_keys.setdefault(kw.arg, (node.lineno, tgt))
            # 写：sub = replace(p, ...) ⇒ 派生副本（不是覆盖）
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) \
                    and isinstance(node.value.func, ast.Name) \
                    and node.value.func.id == "replace":
                for tv in node.targets:
                    if isinstance(tv, ast.Name) and tv.id in ("sub", "_sub"):
                        for kw in node.value.keywords:
                            if kw.arg:
                                write_keys.setdefault(kw.arg, (node.lineno, "sub"))

            # 写：asm.KEY = ...  / p.assembly.KEY = ...
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Attribute) and isinstance(tgt.value, ast.Attribute) \
                            and tgt.value.attr == "assembly":
                        write_keys.setdefault(tgt.attr, (node.lineno, tgt.value.id))
                    elif isinstance(tgt, ast.Attribute) and isinstance(tgt.value, ast.Name) \
                            and tgt.value.id in ("asm", "p", "sp", "sub"):
                        write_keys.setdefault(tgt.attr, (node.lineno, tgt.value.id))
            # 读：getattr(x.assembly, "KEY") / getattr(asm, "KEY")
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id == "getattr" \
                        and len(node.args) >= 2:
                    nm = _const_str(node.args[1])
                    if nm:
                        tgt0 = node.args[0]
                        is_asm = (isinstance(tgt0, ast.Attribute) and tgt0.attr == "assembly") \
                            or (isinstance(tgt0, ast.Name) and tgt0.id in ("asm", "p", "sp", "sub"))
                        if is_asm:
                            read_keys.setdefault(nm, node.lineno)
        rel = str(path.relative_to(ROOT))
        for k, (ln, tgtvar) in write_keys.items():
            writes.setdefault(k, []).append((rel, ln, func.name, tgtvar))
        for k, ln in read_keys.items():
            reads.setdefault(k, []).append((rel, ln, func.name))
        # 同函数内 读→写 ⇒ 派生依赖候选
        # 降噪：只保留短函数（≤25 行）；大函数里所有参数共现，无信号价值
        flen = (func.end_lineno or func.lineno) - func.lineno
        if flen <= 25:
            for rk in read_keys:
                for wk in write_keys:
                    pairs.append((rk, wk, func.name, write_keys[wk][0]))
    return writes, reads, pairs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--modules", nargs="*", default=None,
                    help="模块 glob（默认 stem/leaf/flower 全部）")
    ap.add_argument("--apply", action="store_true", help="把自动抽到的边写回层级图")
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)

    import glob as _glob
    pats = a.modules if a.modules else DEFAULT_GLOBS
    files = []
    for pat in pats:
        files.extend(sorted(_glob.glob(str(ROOT / pat))))
    files = [f for f in files if "__pycache__" not in f and Path(f).suffix == ".py"]

    all_w, all_r, pairs = {}, {}, []
    for f in files:
        p = Path(f)
        w, r, pr = scan_module(p)
        for k, v in w.items():
            all_w.setdefault(k, []).extend(v)
        for k, v in r.items():
            all_r.setdefault(k, []).extend(v)
        for a1, a2, fn, ln in pr:
            pairs.append((a1, a2, str(p.relative_to(ROOT)), ln, fn))

    print("═══ 引擎参数覆盖扫描 ═══")
    print("模块 %d 个 · 被代码改写的参数 %d 个 · 被读取的参数 %d 个\n"
          % (len(files), len(all_w), len(all_r)))

    # 分类：写「被改写者」(p/sp/asm/assembly) = 真覆盖候选；写「子副本」(sub) = 派生
    over, deriv = {}, {}
    for k, v in all_w.items():
        for site in v:
            (deriv if site[3] == "sub" else over).setdefault(k, []).append(site)
    print("【W-1】真覆盖候选：引擎改写了 preset 给的值（can_override 应 false）")
    if not over:
        print("  （无）")
    for k in sorted(over):
        sites = ", ".join("%s:%d %s" % (a, b, c) for a, b, c, _ in over[k][:3])
        print("  %-30s %s" % (k, sites))
    print("\n【W-2】派生：写的是子枝副本(sub)，不是覆盖 preset 值（可忽略）")
    for k in sorted(deriv):
        sites = ", ".join("%s:%d %s" % (a, b, c) for a, b, c, _ in deriv[k][:2])
        print("  %-30s %s" % (k, sites))

    print("\n【R】被引擎读取（其值参与几何计算）")
    for k in sorted(all_r):
        sites = ", ".join("%s:%d %s" % s for s in all_r[k][:2])
        print("  %-32s %s" % (k, sites))

    print("\n【D】同函数内 读→写（自动派生依赖候选）")
    seen, dep = set(), []
    for rk, wk, rel, ln, fn in pairs:
        if rk == wk or (rk, wk) in seen:
            continue
        seen.add((rk, wk))
        dep.append((rk, wk, rel, ln, fn))
    for rk, wk, rel, ln, fn in sorted(dep)[:30]:
        print("  %-28s → %-28s %s:%d %s" % (rk, wk, rel, ln, fn))
    print("  （共 %d 对）" % len(dep))

    print("\n【S】占位槽位（未实现器官，不作卡点）")
    for _nm, _info in SLOTS.items():
        print("  %-8s %-16s %s" % (_nm, _info["status"], _info["note"]))

    if a.json:
        Path(a.json).write_text(json.dumps(
            {"writes": {k: v for k, v in all_w.items()},
             "reads": {k: v for k, v in all_r.items()},
             "derived_pairs": [{"from": a1, "to": a2, "file": f, "line": l, "func": fn}
                               for a1, a2, f, l, fn in dep],
             "override_candidates": sorted(
                 k for k, v in all_w.items() if any(s[3] != "sub" for s in v)),
             "slots": SLOTS},
            ensure_ascii=False, indent=2))
        print("\n已写 %s" % a.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
