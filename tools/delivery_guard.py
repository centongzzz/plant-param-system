#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交付资格守卫（铁律 4 · 旁路收口）。

为什么需要：`plant_build`（调试旁路）与 `webstudio`（覆盖参数生成）都能产出资产，
但它们**没有跑完整交付链**。若不标记，这些产物会和 `plant_produce` 的正式产物
混在一起被打包上架 ⇒ 「调试出来的一棵树被卖出去」。

口径：
  * 正式产物唯一来源 = `tools/plant_chain.py` → `tools/plant_produce.py`（全链）
  * 旁路产物（plant_build / webstudio / plant_check --force）写标记 ⇒ 不可交付
  * 标记文件：`exports/_marks/<preset>.json`（一个 preset 一份，覆盖写）
  * `plant_produce` 成功 ⇒ **清除**标记（正式链跑通即重新取得交付资格）

用法（库调用）：
    from delivery_guard import mark_debug, mark_forced, mark_clean, is_deliverable, read_mark
"""
from __future__ import annotations
import json, os, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARK_DIR = os.path.join(ROOT, "exports", "_marks")
FORCE_LOG = os.path.join(ROOT, "exports", "force_log.jsonl")


def _path(name):
    return os.path.join(MARK_DIR, "%s.json" % name)


def _write(name, rec):
    os.makedirs(MARK_DIR, exist_ok=True)
    rec = dict(rec)
    rec["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    p = _path(name)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    return rec


def mark_debug(name, why, source="plant_build"):
    """旁路产物：不可交付。"""
    return _write(name, {"preset": name, "deliverable": False,
                         "reason": why, "source": source})


def mark_forced(name, gate, reason, source="plant_check --force"):
    """紧急放行：不可交付，且写 force 日志（不可静默）。"""
    rec = _write(name, {"preset": name, "deliverable": False,
                        "reason": "紧急放行（--force）：%s" % reason,
                        "forced_gate": gate, "source": source})
    try:
        os.makedirs(os.path.dirname(FORCE_LOG), exist_ok=True)
        with open(FORCE_LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"preset": name, "gate": gate, "reason": reason,
                                 "ts": rec["ts"]}, ensure_ascii=False) + "\n")
    except Exception:
        pass
    return rec


def mark_clean(name, source="plant_produce"):
    """正式全链跑通 ⇒ 清除标记（重新取得交付资格）。"""
    p = _path(name)
    if os.path.exists(p):
        os.remove(p)
    return {"preset": name, "deliverable": True, "cleared_by": source}


def read_mark(name):
    try:
        with open(_path(name), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def is_deliverable(name):
    """(bool, reason)。无标记 ⇒ 可交付。"""
    m = read_mark(name)
    if not m:
        return True, "无旁路标记"
    return bool(m.get("deliverable", False)), m.get("reason", "有标记")
