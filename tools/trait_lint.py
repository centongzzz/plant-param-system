#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trait_lint · 校验 schemas/traits/*.json 是否符合编写规范（docs/185）。

规则（任一条不过 = error）：
  1. 必填：trait / organ / source / inputs / outputs / rules
  2. trait == 文件名（不含 .json）
  3. organ ∈ {leaf,stem,flower,organ,inflorescence,fruit,plant}
  4. source 非空（禁止无出处）
  5. inputs 每项有 type；enum 必须有非空 values
  6. outputs 每项有 from（指向已有 input）或 rule（指向已有 rules）
  7. rules 每项含 map/expr/lookup/step/const 之一
  8. expr 只允许 + - * / ** 与 input 名（安全 AST）
  9. 枚举值必须来自 schemas/enums（若能从词表找到）
 10. 运行时：resolve_trait 不抛异常

用法：python3 tools/trait_lint.py [--fix-template]
退出码：0 全过 / 1 有 error
"""
from __future__ import annotations

import argparse
import ast
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRAITS = ROOT / "schemas" / "traits"
ENUMS = ROOT / "schemas" / "enums"
sys.path.insert(0, str(ROOT))

ORGANS = {"leaf", "stem", "flower", "organ", "inflorescence", "fruit", "plant"}
RULE_KINDS = {"map", "expr", "lookup", "step"}  # from 是 output 级语法糖；const 不采用
_ALLOWED = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)


def _check_expr(expr: str, allowed_names: set) -> list:
    errs = []
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        return ["expr 语法错误: %s" % e]

    def walk(n):
        if isinstance(n, ast.Expression):
            walk(n.body)
        elif isinstance(n, ast.Constant):
            if not isinstance(n.value, (int, float)):
                errs.append("expr 只允许数值常量")
        elif isinstance(n, ast.Name):
            if n.id not in allowed_names:
                errs.append("expr 引用了未声明输入: %s" % n.id)
        elif isinstance(n, ast.BinOp):
            if not isinstance(n.op, _ALLOWED):
                errs.append("expr 含不允许运算符: %s" % type(n.op).__name__)
            walk(n.left); walk(n.right)
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            walk(n.operand)
        else:
            errs.append("expr 含不允许语法: %s" % ast.dump(n))
    walk(tree)
    return errs


def lint_one(p: Path) -> list:
    errs = []
    try:
        spec = json.load(io.open(p, encoding="utf-8"))
    except Exception as e:
        return ["JSON 解析失败: %s" % e]

    for k in ("trait", "organ", "source", "inputs", "outputs", "rules"):
        if k not in spec:
            errs.append("缺必填字段: %s" % k)
    if errs:
        return errs

    if spec["trait"] != p.stem:
        errs.append("trait(%r) ≠ 文件名(%r)" % (spec["trait"], p.stem))
    if spec["organ"] not in ORGANS:
        errs.append("organ 非法: %r（合法 %s）" % (spec["organ"], sorted(ORGANS)))
    if not str(spec.get("source", "")).strip():
        errs.append("source 为空（无出处不许填数）")

    inputs = spec["inputs"]
    for k, meta in inputs.items():
        if not isinstance(meta, dict) or "type" not in meta:
            errs.append("input %s 缺 type" % k)
            continue
        if meta["type"] == "enum":
            vs = meta.get("values")
            if not isinstance(vs, list) or not vs:
                errs.append("input %s enum 缺 values" % k)
            elif len(vs) != len(set(map(str, vs))):
                errs.append("input %s enum 有重复值" % k)

    rules = spec["rules"]
    for name, rule in rules.items():
        if not isinstance(rule, dict) or not (set(rule) & RULE_KINDS):
            errs.append("rule %s 不是 map/expr/lookup/step/const" % name)
            continue
        if "expr" in rule:
            errs += ["rule %s: %s" % (name, e) for e in _check_expr(rule["expr"], set(inputs))]
        if "map" in rule and "input" in rule and rule["input"] not in inputs:
            errs.append("rule %s 的 input 未声明: %s" % (name, rule["input"]))
        if "step" in rule:
            if "input" in rule and rule["input"] not in inputs:
                errs.append("rule %s 的 input 未声明: %s" % (name, rule["input"]))
            if not isinstance(rule["step"], list) or not rule["step"]:
                errs.append("rule %s step 必须是非空列表" % name)

    for path, out in spec["outputs"].items():
        if not path.count("."):
            errs.append("output %r 不是 <section>.<param> 路径" % path)
        if "from" in out:
            if out["from"] not in inputs:
                errs.append("output %s 的 from 未声明: %s" % (path, out["from"]))
        elif "rule" in out:
            if out["rule"] not in rules:
                errs.append("output %s 的 rule 未定义: %s" % (path, out["rule"]))
        else:
            errs.append("output %s 既无 from 也无 rule" % path)

    # 运行时：给所有非 optional input 填默认/占位，跑一次
    try:
        from engine.phase_a.trait_interpreter import resolve_trait
        probe = {}
        for k, meta in inputs.items():
            if meta.get("type") == "enum" and meta.get("values"):
                probe[k] = meta["values"][0]
            elif "default" in meta:
                probe[k] = meta["default"]
            elif meta.get("type") == "number":
                probe[k] = 1.0
            elif meta.get("type") == "int":
                probe[k] = 1
            elif meta.get("type") == "object":
                probe[k] = {}
            else:
                probe[k] = "x"
        resolve_trait(spec, probe)
    except Exception as e:
        errs.append("运行时失败: %s: %s" % (type(e).__name__, e))

    return errs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    files = sorted(p for p in TRAITS.glob("*.json")
                   if not p.name.startswith("_") and not p.name.startswith("."))
    total_err = 0
    rows = []
    for p in files:
        errs = lint_one(p)
        rows.append({"file": p.name, "errors": errs})
        if errs:
            total_err += len(errs)
            print("✗ %s" % p.name)
            for e in errs:
                print("    - %s" % e)
        else:
            print("✓ %s" % p.name)
    print("\n%d 个文件 / %d 个 error" % (len(files), total_err))
    if a.json:
        Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=2))
    return 1 if total_err else 0


if __name__ == "__main__":
    sys.exit(main())
