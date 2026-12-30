# -*- coding: utf-8 -*-
"""L3 语义层：模板合并 + 缺值回退 + 派生量。

依据：docs/70 §2.2（ResolvedProfile 是唯一内存结构）+ docs/00 §4.3 回退链。

三层优先级（高 → 低）：
    instance（实例档案覆盖值）
  > template（器官模板里的非空值）
  > default（schema default / 词表 default）

三态缺测（docs/00 §4.1）：
    null      = 未测量，继续走回退链
    0         = 实测为零，直接采用
    字段省略   = 不适用，不参与

输出带 _resolved 元信息，记录每个值来自哪一层 + 置信度。
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from .loader import SCHEMA_DIR, load_template

__all__ = ["resolve", "ResolvedProfile", "flatten_resolved"]

# 不参与回退的模块（元数据与引用，不做模板合并）
SKIP_MODULES = {"meta", "species", "evidence", "absolute"}


class ResolvedProfile(dict):
    """合并后的有效参数集。

    dict 子类，可直接当 dict 用；额外暴露 resolved 元信息与便利访问器。
    """

    @property
    def resolved(self) -> dict[str, dict[str, Any]]:
        return self.get("_resolved", {})

    def getv(self, path: str, default: Any = None) -> Any:
        """按点分路径取值，如 getv('geometry.outline_shape')。"""
        cur: Any = self
        for part in path.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def source_of(self, path: str) -> str | None:
        """该路径的值来自哪一层：instance / template / default / absent。"""
        meta = self.resolved.get(path)
        return meta.get("source") if meta else None


_CANONICAL: dict[str, Any] | None = None


def _canonical_defaults() -> dict[str, Any]:
    """加载 schemas/_param_defaults.json（规范零值，数据层文件）。"""
    global _CANONICAL
    if _CANONICAL is None:
        fp = SCHEMA_DIR / "_param_defaults.json"
        if fp.exists():
            with open(fp, encoding="utf-8") as f:
                data = json.load(f)
            _CANONICAL = {k: v for k, v in data.items() if not k.startswith("_")}
        else:
            _CANONICAL = {}
    return _CANONICAL


def _module_defaults(organ_code: str) -> dict[str, dict[str, Any]]:
    """提取「模块 → {字段: default}」映射。

    两个来源都要覆盖：
      1. 顶层 properties.<module>.properties.<field>.default（内联定义）
      2. $defs.<lamina_*>.properties.<field>.default（$ref 定义）

    合并规则：内联优先（与 schema 的解析优先级一致）。
    """
    p = SCHEMA_DIR / f"{organ_code}.schema.json"
    if not p.exists():
        return {}
    with open(p, encoding="utf-8") as f:
        sd = json.load(f)

    out: dict[str, dict[str, Any]] = {}

    # 1) $defs（先写入，优先级低）
    for _, spec in (sd.get("$defs") or {}).items():
        if not isinstance(spec, dict):
            continue
        props = spec.get("properties")
        if not isinstance(props, dict):
            continue
        for k, ps in props.items():
            if isinstance(ps, dict) and "default" in ps:
                # 记录到「通配」，由模块名决定挂载位置
                out.setdefault("__defs__", {})[k] = ps["default"]

    # 2) 顶层 inline（后写入，覆盖 $defs）
    for mod, mspec in (sd.get("properties") or {}).items():
        if not isinstance(mspec, dict):
            continue
        props = mspec.get("properties")
        if not isinstance(props, dict):
            continue
        slot = out.setdefault(mod, {})
        defs_defaults = out.get("__defs__") or {}
        for k, ps in props.items():
            if isinstance(ps, dict) and "default" in ps:
                slot[k] = ps["default"]
            elif k in defs_defaults and k not in slot:
                # $defs 里该字段有 default，但 inline 副本没写 → 继承
                slot[k] = defs_defaults[k]

    out.pop("__defs__", None)

    # 3) 规范零值（优先级最低，仅补充前面都没有的字段）
    for key, val in _canonical_defaults().items():
        if "." in key:
            mod, field = key.split(".", 1)
            slot = out.setdefault(mod, {})
            # 支持两级路径（如 color.base_blotch.size）
            if "." in field:
                sub, leaf = field.split(".", 1)
                # base_blotch 这类对象字段整体由档案提供，这里只补子项时跳过
                continue
            slot.setdefault(field, val)
    return out


def _setp(d: dict, path: list[str], value: Any) -> None:
    cur = d
    for part in path[:-1]:
        cur = cur.setdefault(part, {})
    cur[path[-1]] = value


def _merge_module(name: str, inst: dict | None, tmpl: dict | None,
                  defaults: dict, resolved: dict[str, dict],
                  same_as_template: bool = False) -> dict:
    """合并单个模块，并记录每个字段的来源。"""
    inst = inst or {}
    tmpl = tmpl or {}
    out: dict[str, Any] = {}

    # 键集合 = 模板 ∪ 实例 ∪ schema defaults
    # （defaults 里的字段即使模板没写，也要参与回退）
    keys = list(tmpl.keys())
    for k in inst.keys():
        if k not in keys:
            keys.append(k)
    for k in (defaults or {}).keys():
        if k not in keys:
            keys.append(k)

    for k in keys:
        path = f"{name}.{k}"
        iv = inst.get(k, None) if k in inst else None
        tv = tmpl.get(k, None) if k in tmpl else None
        dv = defaults.get(k, None)

        # 模板占位符视为"未填"
        if tv == "__FILL__":
            tv = None
        if iv == "__FILL__":
            iv = None

        # 三态：显式 0（含 False）要保留；None 才继续回退
        if k in inst and iv is not None:
            out[k] = iv
            # 若实例与模板是同一份（即直接解析模板），来源记 template
            src = "template" if same_as_template else "instance"
            resolved[path] = {"source": src, "confidence": _conf(inst, k)}
        elif k in tmpl and tv is not None:
            out[k] = tv
            resolved[path] = {"source": "template", "confidence": _conf(tmpl, k)}
        elif dv is not None:
            out[k] = dv
            resolved[path] = {"source": "default", "confidence": "D"}
        else:
            out[k] = None
            resolved[path] = {"source": "absent", "confidence": "D"}

    return out


def _conf(container: dict, key: str) -> str:
    """从容器里取该字段的置信度，缺省 D。"""
    c = container.get("_confidence")
    if isinstance(c, dict) and key in c:
        return str(c[key])
    return "C" if container is not None and container.get(key) is not None else "D"


def resolve(instance: dict[str, Any], organ_code: str | None = None,
            template: dict[str, Any] | None = None,
            source_kind: str = "instance") -> ResolvedProfile:
    """把实例档案解析为 ResolvedProfile。

    Args:
        instance: 已加载的档案 dict（可为模板态，值多为 null）
        organ_code: 器官 code；None 则从 instance.species.organ_code 取
        template: 可选的模板 dict；None 则按 organ_code 加载

    Returns:
        ResolvedProfile
    """
    inst = copy.deepcopy(instance)
    _same = (source_kind == "template")
    if organ_code is None:
        sp = inst.get("species") or {}
        organ_code = sp.get("organ_code") or sp.get("organ_type") or "petal"
    if template is None:
        try:
            template = load_template(organ_code)
        except Exception:
            template = {}

    defaults_by_module = _module_defaults(organ_code)

    resolved: dict[str, dict] = {}
    out = ResolvedProfile()

    # 公共外壳原样带过
    for m in ("meta", "species", "evidence", "absolute"):
        if m in inst:
            out[m] = inst[m]
        elif m in template:
            out[m] = copy.deepcopy(template[m])

    # 业务模块做三层合并
    modules = [k for k in inst.keys() if k not in SKIP_MODULES]
    for m in template.keys():
        if m not in SKIP_MODULES and m not in modules:
            modules.append(m)

    for m in modules:
        iv = inst.get(m)
        tv = template.get(m)
        if not isinstance(iv, dict) and not isinstance(tv, dict):
            if iv is not None:
                out[m] = iv
            continue
        out[m] = _merge_module(m, iv if isinstance(iv, dict) else None,
                               tv if isinstance(tv, dict) else None,
                               defaults_by_module.get(m, {}),
                               resolved, same_as_template=_same)

    out["_organ_code"] = organ_code
    out["_resolved"] = resolved
    return out


def flatten_resolved(rp: ResolvedProfile) -> dict[str, Any]:
    """把 _resolved 压成可打印的统计（各来源计数）。"""
    counts: dict[str, int] = {}
    for meta in rp.resolved.values():
        s = meta.get("source", "unknown")
        counts[s] = counts.get(s, 0) + 1
    return counts
