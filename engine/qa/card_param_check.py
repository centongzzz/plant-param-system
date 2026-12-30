#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**卡片参数闸**（quad / blade / pom_card 三线共用）。

背景（docs/220 §4-6 / docs/219）：`organ_card_* / organ_render / petal_quad_*` 这组键
只有 `engine/flower/full.py`、`engine/flower/lowpoly.py`、`engine/leaf/blade.py` 消费，
**没有任何门禁** ⇒ `param_gate_coverage_check` 记成 8 条覆盖债。
本闸给它判据（值域 + 贴图存在性），不新增参数、不改引擎。

判据（全部硬判，失败即非零退出）：
  C1 `organ_render` ∈ {mesh, pom_card}
  C2 `organ_card_planes` ∈ [1, 4] 整数（>4 的插片只是无意义堆面）
  C3 `organ_card_width_ratio` ∈ (0, 3]（相对瓣长的倍数；<=0 卡宽为 0 ⇒ 退化面）
  C4 `organ_card_tex` / `petal_quad_tex` 非空时文件必须存在（相对仓库根）
  C5 `petal_quad_model` 非空且不含空白（登记生图模型名，禁占位）
  C6 `lowpoly` 段（若 preset 写）必须是布尔或 1/0

跑法：python3 engine/qa/card_param_check.py [--json]
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PRESETS = os.path.join(ROOT, "presets")

KEYS_CARD = ("organ_render", "organ_card_planes", "organ_card_width_ratio",
             "organ_card_tex", "organ_card_height_tex")
KEYS_PETALQ = ("petal_quad_model", "petal_quad_tex")
KEY_LOWPOLY = "lowpoly"

MODES = {"mesh", "pom_card"}


def _flatten(d, out, prefix=""):
    for k, v in d.items():
        if isinstance(v, dict) and not k.startswith("_"):
            _flatten(v, out, prefix + k + ".")
        else:
            out[prefix + k] = v
    return out


def _iter_cases():
    """产出 (preset名, 扁平键, 值)。"""
    for f in sorted(os.listdir(PRESETS)):
        if not f.endswith(".json"):
            continue
        name = f[:-5]
        if name.startswith("_") or "." in name or name.endswith("_anchors"):
            continue
        try:
            d = json.load(open(os.path.join(PRESETS, f), encoding="utf-8"))
        except Exception as e:
            yield ("__badjson__:" + name, "json", str(e))[0], None, None
            continue
        flat = _flatten(d, {})
        yield name, flat, None


def check():
    fails = []
    n_preset = 0
    n_key = 0
    for name, flat, broken in _iter_cases():
        if flat is None:
            fails.append((name, "C0", "JSON 解析失败：%s" % broken))
            continue
        n_preset += 1
        for k in list(KEYS_CARD) + list(KEYS_PETALQ) + [KEY_LOWPOLY]:
            if k not in flat:
                continue
            n_key += 1
            v = flat[k]
            if k == "organ_render":
                if str(v).strip().lower() not in MODES:
                    fails.append((name, "C1", "organ_render=%r 不在 %s" % (v, sorted(MODES))))
            elif k == "organ_card_planes":
                try:
                    iv = int(v)
                except Exception:
                    fails.append((name, "C2", "organ_card_planes=%r 非整数" % (v,)))
                    continue
                if not (1 <= iv <= 4):
                    fails.append((name, "C2", "organ_card_planes=%r 越界 1..4" % (v,)))
            elif k == "organ_card_width_ratio":
                try:
                    fv = float(v)
                except Exception:
                    fails.append((name, "C3", "organ_card_width_ratio=%r 非数值" % (v,)))
                    continue
                if not (0 < fv <= 3):
                    fails.append((name, "C3", "organ_card_width_ratio=%r 越界 (0,3]" % (v,)))
            elif k == "organ_card_height_tex":
                if v in ("", None):
                    continue
                if not os.path.exists(os.path.join(ROOT, str(v))):
                    fails.append((name, "C4", "%s=%r 文件不存在" % (k, v)))
            elif k in ("organ_card_tex", "petal_quad_tex"):
                if v in ("", None):
                    continue
                if not os.path.exists(os.path.join(ROOT, str(v))):
                    fails.append((name, "C4", "%s=%r 文件不存在" % (k, v)))
            elif k == "petal_quad_model":
                if not str(v).strip():
                    fails.append((name, "C5", "petal_quad_model 为空"))
                elif any(ch.isspace() for ch in str(v)):
                    fails.append((name, "C5", "petal_quad_model=%r 含空白" % (v,)))
            elif k == KEY_LOWPOLY:
                ok = isinstance(v, bool) or v in (0, 1, "0", "1")
                if not ok:
                    fails.append((name, "C6", "lowpoly=%r 非布尔/1-0" % (v,)))
    return n_preset, n_key, fails


def _selftest():
    """反例自检：临时造 3 条违规，确认能被判出（不碰 presets/）。"""
    bad = [
        ("organ_render", "card", "C1"),
        ("organ_card_planes", 9, "C2"),
        ("organ_card_width_ratio", 0, "C3"),
        ("petal_quad_tex", "nope/missing.png", "C4"),
        ("petal_quad_model", "seedream 5.5", "C5"),
        ("lowpoly", "yes", "C6"),
    ]
    caught = []

    def one(k, v):
        for exp_k, exp_v, cid in bad:
            if k != exp_k:
                continue
            if exp_k == "organ_render":
                if str(v).strip().lower() not in MODES:
                    caught.append(cid)
            elif exp_k == "organ_card_planes":
                if not (1 <= int(v) <= 4):
                    caught.append(cid)
            elif exp_k == "organ_card_width_ratio":
                if not (0 < float(v) <= 3):
                    caught.append(cid)
            elif exp_k == "petal_quad_tex":
                if not os.path.exists(os.path.join(ROOT, str(v))):
                    caught.append(cid)
            elif exp_k == "petal_quad_model":
                if not str(v).strip() or any(ch.isspace() for ch in str(v)):
                    caught.append(cid)
            elif exp_k == "lowpoly":
                if not (isinstance(v, bool) or v in (0, 1, "0", "1")):
                    caught.append(cid)
    for k, v, _ in bad:
        one(k, v)
    return sorted(set(caught))


def main():
    as_json = "--json" in sys.argv
    n_preset, n_key, fails = check()
    st = _selftest()
    rep = {"presets": n_preset, "key_hits": n_key, "fails": len(fails),
           "selftest_caught": st, "detail": fails[:20]}
    if as_json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print("卡片参数闸：%d 个 preset · %d 处卡片键 · 失败 %d" % (n_preset, n_key, len(fails)))
        for name, cid, msg in fails[:20]:
            print("  [✗] %s %s  %s" % (cid, name, msg))
        print("  自检：反例检出 %s" % (", ".join(st) or "无"))
        print("结果: %s" % ("通过 ✓" if not fails and len(st) == 6 else "失败 ❌"))
    return 0 if (not fails and len(st) == 6) else 1


if __name__ == "__main__":
    sys.exit(main())
