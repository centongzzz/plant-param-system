# -*- coding: utf-8 -*-
"""Phase A 性状解释器（docs/184）：读 `schemas/traits/*.json` → 输出引擎参数。

规则类型（4 种，覆盖所有形态性状）：
  from      透传：output = inputs[from]
  map       枚举查表：按 rule.input 查 map；值可为字面量 / @input / expr:...
  expr      算术表达式：只允许 + - * / ** 与输入名（安全 AST）
  lookup    查对象：object:by_key:<key_input>，如 target_by_form:crown_form

设计：配置是数据，代码只执行；新增性状 = 新增 JSON，不改代码。
缺配置时由调用方输出模板，不在此阻塞。
"""
from __future__ import annotations

import ast
import io
import json
from pathlib import Path

_ALLOWED_OPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)
_TRAIT_DIR = Path(__file__).resolve().parent.parent.parent / "schemas" / "traits"


def load_trait(name: str) -> dict:
    p = _TRAIT_DIR / (name + ".json")
    if not p.exists():
        raise FileNotFoundError("性状配置不存在: %s" % p)
    return json.load(io.open(p, encoding="utf-8"))


def list_traits() -> list:
    return sorted(p.stem for p in _TRAIT_DIR.glob("*.json")
                  if not p.name.startswith("_") and not p.name.startswith("."))


def _eval_expr(expr: str, inputs: dict):
    """安全算术：仅 Name / Constant / + - * / **。"""
    tree = ast.parse(expr, mode="eval")

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant):
            return n.value
        if isinstance(n, ast.Name):
            if n.id not in inputs:
                raise ValueError("表达式引用了未定义输入: %s" % n.id)
            return inputs[n.id]
        if isinstance(n, ast.BinOp) and isinstance(n.op, _ALLOWED_OPS):
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Add): return a + b
            if isinstance(n.op, ast.Sub): return a - b
            if isinstance(n.op, ast.Mult): return a * b
            if isinstance(n.op, ast.Div): return a / b
            if isinstance(n.op, ast.Pow): return a ** b
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -ev(n.operand)
        raise ValueError("表达式含不允许的语法: %s" % ast.dump(n))

    return ev(tree)


def _resolve_value(v, inputs):
    """map 里的值：字面量 / @input / expr:..."""
    if isinstance(v, str):
        if v.startswith("@"):
            return inputs[v[1:]]
        if v.startswith("expr:"):
            return _eval_expr(v[5:], inputs)
    return v


def _apply_rule(rule: dict, inputs: dict):
    if "input" in rule and "map" in rule:
        key = inputs[rule["input"]]
        vals = rule["map"]
        if key not in vals:
            raise ValueError("map 无该枚举值: %r" % key)
        return _resolve_value(vals[key], inputs)

    if "map" in rule:
        return _resolve_value(rule["map"], inputs)
    if "expr" in rule:
        return _eval_expr(rule["expr"], inputs)
    if "step" in rule:
        # 阈值阶梯：[[阈值, 值], ...]；x >= 阈值时返回该档，否则 default
        x = inputs[rule["input"]] if "input" in rule else 0.0
        for thr, val in rule["step"]:
            if x >= thr:
                return _resolve_value(val, inputs)
        return rule.get("default")

    if "lookup" in rule:
        # object:by_key:<key_input>
        parts = rule["lookup"].split(":")
        obj_name, mode, key_input = parts[0], parts[1], parts[2]
        obj = inputs.get(obj_name) or {}
        key = inputs.get(key_input)
        if mode != "by_key":
            raise ValueError("lookup 只支持 by_key: %r" % rule["lookup"])
        return obj.get(key, obj.get("_default"))
    raise ValueError("未知规则: %r" % rule)


def resolve_trait(spec: dict, inputs: dict) -> dict:
    """执行性状配置，返回 {引擎参数路径: 值}。"""
    merged = dict(inputs or {})
    # 填 inputs 默认值
    for k, meta in (spec.get("inputs") or {}).items():
        if k not in merged and "default" in meta:
            merged[k] = meta["default"]

    out = {}
    rules = spec.get("rules") or {}
    for path, spec_out in (spec.get("outputs") or {}).items():
        if "from" in spec_out:
            val = merged.get(spec_out["from"])
        elif "rule" in spec_out:
            if spec_out["rule"] not in rules:
                raise ValueError("outputs 引用了未定义规则: %s" % spec_out["rule"])
            val = _apply_rule(rules[spec_out["rule"]], merged)
        else:
            raise ValueError("output 既无 from 也无 rule: %s" % path)
        out[path] = val
    return out


def write_template(name: str, organ: str, inputs: dict) -> dict:
    """缺性状时输出可读模板（不阻塞）。"""
    return {
        "trait": name, "organ": organ,
        "_comment": "自动生成模板：填 inputs 后由 trait_interpreter 执行；请补 source。",
        "source": "TODO",
        "inputs": inputs,
        "outputs": {},
        "rules": {}
    }
