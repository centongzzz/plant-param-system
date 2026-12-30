# -*- coding: utf-8 -*-
"""L1 数据层：档案加载与校验。

依据：docs/70 §4.1 数据流 ①②③
职责：JSON / 模板 / 数据库 → 原始 dict，并做 Schema 校验。
不做：不合并模板值、不算派生量（那是 resolve 的事）。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

__all__ = ["load_archive", "load_template", "list_templates", "ArchiveError"]

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_DIR = ROOT / "schemas"
TEMPLATE_DIR = ROOT / "templates"


class ArchiveError(Exception):
    """档案加载或校验失败。"""


def load_template(organ_code: str) -> dict[str, Any]:
    """加载模板态空白骨架。"""
    path = TEMPLATE_DIR / f"{organ_code}.template.json"
    if not path.exists():
        raise ArchiveError(f"模板不存在: {path}")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def list_templates() -> list[str]:
    """列出所有可用模板（器官 code）。"""
    out = []
    for p in sorted(TEMPLATE_DIR.glob("*.template.json")):
        if p.name.startswith("._"):
            continue
        out.append(p.name[: -len(".template.json")])
    return out


def load_archive(path: str | Path) -> dict[str, Any]:
    """加载一份待填充/已填充的档案 JSON。"""
    p = Path(path)
    if not p.exists():
        raise ArchiveError(f"档案不存在: {p}")
    with open(p, encoding="utf-8") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError as exc:
            raise ArchiveError(f"JSON 解析失败 {p}: {exc}") from exc
    if not isinstance(data, dict):
        raise ArchiveError(f"档案根节点必须是对象: {p}")
    return data


def schema_path_for(organ_code: str) -> Path:
    """器官 code → 对应 schema 文件路径。"""
    p = SCHEMA_DIR / f"{organ_code}.schema.json"
    if p.exists():
        return p
    raise ArchiveError(f"未找到 schema: {organ_code}")
