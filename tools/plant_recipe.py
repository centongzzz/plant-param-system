#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**植物配方（recipe）**：一套维持某类植物特征的 preset 参数组合。

为什么要有配方（用户 2026-11-05）：
    「我们现在需要梳理出一套维持植物特征的 preset 的组合」
    —— 同一个"科的植物"共享同一套形态骨架（枝序/叶序/花器官构成/花序型），
    差别只在尺寸、色泽、数值。配方把这个"骨架"固化下来，
    preset = 配方 + 该物种的差量 ⇒ 新物种不再从零手写。

用法：
    plant_recipe.py --list                          # 列出全部配方
    plant_recipe.py --list --full                    # 连每个配方写了哪些键一起列出（免读 _preset_recipes.json）
    plant_recipe.py --family rosaceae_tree          # 打印配方全文
    plant_recipe.py --family rosaceae_tree --out ha crab
       --set stem.ref_length_mm=1500 --set leaf.base_lightness=0.22
    ⇒ 生成 presets/<out>.json（配方 + 差量），并**过 schema 闸**才落盘
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
RECIPE_FILE = os.path.join(ROOT, "schemas", "_preset_recipes.json")
PRESET_DIR = os.path.join(ROOT, "presets")


def load_recipes():
    if not os.path.exists(RECIPE_FILE):
        return {}
    return json.load(open(RECIPE_FILE, encoding="utf-8")).get("recipes", {})


def materialize(family, overrides=None, seed=None):
    """配方 + 差量 ⇒ preset 字典（分区结构）。"""
    rec = load_recipes().get(family)
    if rec is None:
        raise SystemExit("未知配方: %s（--list 看全部）" % family)
    out = {}
    for sec, body in rec["params"].items():
        out.setdefault(sec, {})
        for k, v in body.items():
            out[sec][k] = v
    for k, v in (rec.get("top") or {}).items():
        out[k] = v
    for dotted, v in (overrides or {}).items():
        if "." in dotted:
            sec, k = dotted.split(".", 1)
            out.setdefault(sec, {})[k] = v
        else:
            out[dotted] = v
    if seed is not None:
        out["seed"] = int(seed)
    return coerce_types(out)


def coerce_types(preset: dict) -> dict:
    """按 schema 把每个值**归一到声明的类型**（整数型不许是 float）。

    为什么必须有（2026-11-11 实测）：配方里 `spur_nodes: 5.0` / `max_branches: 8000.0`
    是 float，而 schema 声明 integer ⇒ materialize 产出的 preset **过不了合法性闸**。
    配方是「所有按配方生成的 preset」的唯一出口 ⇒ 归一放在这里，一处堵住整类问题。
    规则：schema 说 integer 而值是整值 float ⇒ 取整；说 number/string/enum ⇒ 不动。
    """
    try:
        from engine.qa.preset_schema_check import load_blocks, flat_owner
        owner = flat_owner(load_blocks())
    except Exception:
        return preset
    for sec, body in list(preset.items()):
        if not isinstance(body, dict):
            continue
        for k, v in list(body.items()):
            spec = owner.get("%s.%s" % (sec, k))
            if not isinstance(spec, dict):
                continue
            types = spec.get("type")
            if isinstance(types, str):
                types = [types]
            if not types:
                continue
            if "integer" in types and isinstance(v, float) and float(v).is_integer():
                body[k] = int(v)
    return preset


def _derive_stem_counts(p, overrides=None):
    """节间守恒：只给节间长度（归一化）时，节数必须由它反解。

    plant_precheck / stem_check 的守恒比 R = internode_count × internode_length / axis_length
    必须落在 0.85–1.30；手填 count 与 internode_length 不匹配 ⇒ 叶站错位。
    ⇒ internode_count 未显式给出时按 round(axis_length / internode_length) 派生。
    （tools/preset_layer_audit.py 的 DERIVED 表登记的就是这一条）
    """
    st = p.get("stem") or {}
    il = st.get("internode_length")
    axis = st.get("axis_length") or 1.0
    if not isinstance(il, (int, float)) or il <= 0:
        return p
    # 配方骨架自带的 count 是别的物种的节数，物种差量给了节间就必须按它反解
    explicit = (overrides or {}).get("stem.internode_length") is not None
    if explicit or "internode_count" not in st:
        st["internode_count"] = max(1, int(round(float(axis) / float(il))))
    return p


def main(argv):
    args = list(argv)
    recipes = load_recipes()
    if "--list" in args:
        print("配方（%d 个）：" % len(recipes))
        full = "--full" in args or "--keys" in args
        for k, v in recipes.items():
            print("  %-22s %s" % (k, v.get("desc", "")))
            if not full:
                continue
            # --full：直接给出该配方写了哪些键（= 该科骨架的完整键表）。
            # 物种差量只在这张表里挑，不必再去读 schemas/_preset_recipes.json（2026-11-08 加）
            top = v.get("top") or {}
            print("      top            (%d) %s" % (len(top), ", ".join(sorted(top))))
            for sec, body in (v.get("params") or {}).items():
                body = body or {}
                print("      %-14s (%d) %s" % (sec, len(body), ", ".join(sorted(body))))
        return 0
    fam = None
    out_name = None
    overrides = {}
    seed = None
    while args:
        a = args.pop(0)
        if a == "--family":
            fam = args.pop(0)
        elif a == "--out":
            out_name = args.pop(0)
        elif a == "--set":
            kv = args.pop(0)
            k, v = kv.split("=", 1)
            try:
                v = json.loads(v)
            except Exception:
                pass
            overrides[k] = v
        elif a == "--seed":
            seed = int(args.pop(0))
        else:
            print(__doc__)
            return 2
    if fam is None:
        print(__doc__)
        return 2
    if out_name is None:
        print(json.dumps(materialize(fam, overrides, seed), ensure_ascii=False, indent=2))
        return 0
    p = materialize(fam, overrides, seed)
    _derive_stem_counts(p, overrides)
    path = os.path.join(PRESET_DIR, out_name + ".json")
    # **先校验再落盘**（坏 preset 不进仓库）
    from engine.qa.preset_schema_check import check_preset_file
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=2)
        f.write("\n")
    bad = check_preset_file(tmp)
    os.replace(tmp, path)
    if bad:
        print("✗ %s 已生成但**校验不通过**（%d 项）：" % (path, len(bad)))
        for s, k, m in bad[:6]:
            print("    %s.%s -> %s" % (s, k, m))
        return 2
    print("✓ %s（配方 %s + %d 项差量）" % (path, fam, len(overrides)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
