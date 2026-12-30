# -*- coding: utf-8 -*-
"""P0-1 门禁：presets/*.json 必须合法（docs/117 R1）。

教训：schemas/validate.py 只校验 schema 与模板，presets/*.json 从未被器官
schema 校验过 => branching_pattern="none"（词表无此值）、茎锥度写反等错值
都能"跑通"，问题要到出图才暴露。

做法：把每个 preset 的分区键按"哪个参数块含该键"归位，再按属性 schema
（enum / range / type）校验；无归属的键报"未知键"。
退出码：0 通过 / 1 违规。
"""
from __future__ import annotations
import glob, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCHEMA_DIR = os.path.join(ROOT, "schemas")
PRESET_DIR = os.path.join(ROOT, "presets")
SKIP_FILES = {  # 非器官预设：命名配色/渲染用例集合（engine/morph_render.py 的数据）
    "morph_render_cases.json",
}
SKIP = {"_readme", "species_hint", "display_name_cn",
        # engine/morph_render.py 的**命名配色用例**（不是器官参数分区）
        "violet", "colors", "cases"}
# 色彩块在 preset 里用扁平别名（引擎侧有 COLOR_FLAT_MAP 映射），合法但不是
# schema 属性名，故放行（与 stem_check 的 COLOR_FLAT_MAP 同源）。
COLOR_FLAT = {"base_hue", "base_saturation", "base_lightness",
              "apex_hue", "apex_saturation", "apex_lightness",
              "throat_hue", "throat_saturation", "throat_lightness",
              "gradient_strength", "base_blotch_strength",
              "variation_noise_strength", "vein_color_delta"}


_BLOCKS_CACHE = {"v": None}


def load_blocks():
    """扫一遍全部 *.schema.json 拿属性块。

    实测整株生成里被调 **276 次**（每朵花的 `seeded_defaults._spec_range` 都要），
    每次重读 9,397 个 JSON 文件 ⇒ 3.3 s 纯浪费。schema 文件在进程生命周期内不变，
    这里缓一份（键含 mtime，改 schema 后新进程/重调即刷新）。
    """
    try:
        stamp = tuple((os.path.basename(f), os.path.getmtime(f))
                      for f in sorted(glob.glob(os.path.join(SCHEMA_DIR, "*.schema.json"))))
    except Exception:
        stamp = None
    if _BLOCKS_CACHE["v"] is not None and _BLOCKS_CACHE.get("stamp") == stamp:
        return _BLOCKS_CACHE["v"]
    blocks = {}
    for f in sorted(glob.glob(os.path.join(SCHEMA_DIR, "*.schema.json"))):
        if os.path.basename(f).startswith("_"):
            continue
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        for b, bs in (d.get("properties") or {}).items():
            if not (isinstance(bs, dict) and bs.get("type") == "object"
                    and isinstance(bs.get("properties"), dict)):
                continue
            tgt = blocks.setdefault(b, {})
            for k, v in bs["properties"].items():
                tgt.setdefault(k, v)
    _BLOCKS_CACHE["v"] = blocks
    _BLOCKS_CACHE["stamp"] = stamp
    return blocks


_OWNER_CACHE = {}


def flat_owner(blocks):
    """属性名 → [(block, spec)]；同一份 blocks 只算一次（实测被调 276+ 次）。"""
    key = id(blocks)
    hit = _OWNER_CACHE.get(key)
    if hit is not None and hit[0] == len(blocks):
        return hit[1]
    owner = {}
    for b, props in blocks.items():
        for k, v in props.items():
            owner.setdefault(k, []).append((b, v))
    _OWNER_CACHE.clear()          # 只留最新一份，避免 id 复用错配
    _OWNER_CACHE[key] = (len(blocks), owner)
    return owner


def check_value(name, val, spec):
    if not isinstance(spec, dict) or "$ref" in spec:
        return None
    typ = spec.get("type")
    types = typ if isinstance(typ, list) else [typ]
    if val is None:
        return None
    tmap = {"number": (int, float), "integer": (int,), "boolean": (bool,),
            "string": (str,), "array": (list, tuple), "object": (dict,)}
    ok = False
    for t in types:
        if t in tmap and isinstance(val, tmap[t]):
            if t == "integer" and isinstance(val, bool):
                continue
            ok = True
            break
    # preset 里数值常被写成字符串（Web 加载层 float()/int() 解析），放行可解析的数字
    if not ok and isinstance(val, str) and ({"number","integer"} & set(types)):
        try:
            float(val); ok = True
        except Exception:
            pass
    if (not ok) and ("boolean" in types) and isinstance(val, str) \
            and val.strip().lower() in ("true", "false", "0", "1", "yes", "no", "on", "off"):
        ok = True          # preset 里布尔也可能写成字符串
    if not ok and ("boolean" in types) and isinstance(val, int) and val in (0, 1):
        ok = True          # preset 里布尔常写 0/1，加载层会转 bool
    if (not ok) and ("array" in types) and not isinstance(val, (list, tuple, dict)):
        items = spec.get("items") or {}
        it_types = items.get("type")
        it_types = it_types if isinstance(it_types, list) else [it_types]
        for t in it_types:
            if t in tmap and isinstance(val, tmap[t]):
                ok = True
                break
    if not ok and any(t in tmap for t in types):
        return "类型不符（%s，期望 %s）" % (type(val).__name__, typ)
    enum = spec.get("enum")
    if enum is not None and val not in enum:
        return "枚举非法（%r 不在允许值内）" % (val,)
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        lo, hi = spec.get("minimum"), spec.get("maximum")
        if lo is not None and val < lo:
            return "低于下限（%r < %s）" % (val, lo)
        if hi is not None and val > hi:
            return "高于上限（%r > %s）" % (val, hi)
    return None


TOP_LEVEL_FILE = os.path.join(SCHEMA_DIR, "_preset_top_level.json")


def load_top_level():
    """顶层标量键契约（schemas/_preset_top_level.json）。

    背景（2026-11-09）：本检查器原先只遍历 **dict 型**分区，顶层标量键
    （flower_mesh_nu / flower_workflow / flower_quad_* 等）从未被校验 ⇒
    未登记的键也能过闸。顶层标量键的唯一契约来源是本文件。
    """
    try:
        d = json.load(open(TOP_LEVEL_FILE, encoding="utf-8"))
    except Exception:
        return {}
    return d.get("keys") or {}


def check_top_level_scalars(d, owner):
    """校验 preset 的顶层标量键。返回 [(键, 原因), ...]。"""
    spec_keys = load_top_level()
    bad = []
    for k, v in d.items():
        if k.startswith("_") or k in SKIP:
            continue
        if isinstance(v, (dict, list)):
            continue
        if k in spec_keys:
            e = check_value(k, v, spec_keys[k])
            if e:
                bad.append((k, e))
            continue
        specs = owner.get(k)
        if not specs:
            bad.append((k, "未知顶层键 %r（顶层标量键须登记在 schemas/_preset_top_level.json）" % k))
            continue
        errs = []
        for _b, spec in specs:
            e = check_value(k, v, spec)
            if e is None:
                errs = []
                break
            errs.append("%s: %s" % (_b, e))
        if errs:
            bad.append((k, errs[0]))
    return bad


def check_preset_file(path):
    """检查**单个** preset 文件，返回违规列表 [(section, key, msg), ...]。

    供 `tools/plant_build.py` 在导出链上做**硬闸**（preset 不合法 ⇒ 拒绝出图）。
    """
    import glob as _glob
    bad = []
    base = os.path.basename(path)
    try:
        d = json.load(open(path, encoding="utf-8"))
    except Exception as e:
        return [("-", "-", "JSON 解析失败: %s" % e)]
    owner = flat_owner(load_blocks())
    for sec, body in d.items():
        # `_save` / `_readme` / `_forge` 这类**下划线元数据分区**不是器官参数：
        # 2026-12-01 修（web「存为变体」写出的 _save.from/note/saved_at/via 被当成未知键，
        # 每张网页存出来的卡都在预检里多 4 项阻塞）。
        if sec.startswith("_") or sec in SKIP or not isinstance(body, dict):
            continue
        for k, v in body.items():
            if k.startswith("_"):
                continue
            name = k.split(".", 1)[1] if k.startswith("flower_stem.") else k
            if name in COLOR_FLAT:
                continue
            specs = owner.get(name)
            if not specs:
                bad.append((sec, k, "未知键 %r" % k)); continue
            errs = []
            for _b, spec in specs:
                e = check_value(name, v, spec)
                if e is None:
                    errs = []; break
                errs.append("%s: %s" % (_b, e))
            if errs:
                bad.append((sec, k, "%s -> %s" % (k, errs[0])))
        for k, msg in check_top_level_scalars(d, owner):
            bad.append(("<top>", k, msg))
    return bad


def main():
    owner = flat_owner(load_blocks())
    bad, n = [], 0
    for f in sorted(glob.glob(os.path.join(PRESET_DIR, "*.json"))):
        base = os.path.basename(f)
        if base.startswith("._") or base in SKIP_FILES:
            continue
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception as e:
            bad.append((base, "-", "JSON 解析失败: %s" % e)); continue
        n += 1
        for sec, body in d.items():
            if sec.startswith("_") or sec in SKIP or not isinstance(body, dict):
                continue
            for k, v in body.items():
                if k.startswith("_"):
                    continue
                name = k.split(".", 1)[1] if k.startswith("flower_stem.") else k
                if name in COLOR_FLAT:
                    continue
                specs = owner.get(name)
                if not specs:
                    bad.append((base, sec, "未知键 %r" % k)); continue
                errs = []
                for _b, spec in specs:
                    e = check_value(name, v, spec)
                    if e is None:
                        errs = []; break
                    errs.append("%s: %s" % (_b, e))
                if errs:
                    bad.append((base, sec, "%s -> %s" % (k, errs[0])))
        for k, msg in check_top_level_scalars(d, owner):
            bad.append((base, "<top>", msg))
    print("=" * 70)
    print("preset 合法性检查（docs/117 R1）")
    print("=" * 70)
    print("preset 数: %d  违规: %d" % (n, len(bad)))
    seen = set()
    for base, sec, msg in bad:
        key = (base, msg)
        if key in seen:
            continue
        seen.add(key)
        print("  [x] %-28s %-14s %s" % (base, sec, msg))
    print("\n结果: %s" % ("失败 - 请修正 preset 字段名/取值" if bad else "通过 - 全部 preset 字段合法"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
