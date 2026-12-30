#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""造物线 T1 · 参数契约生成器（Web 参数手册 → 机器可读契约）。

产物：schemas/_creature_param_contract.json
消费方：造物编译器（brief → preset）与 AI 批量造物的参数菜单。

数据来源（**全部只读导入**，不修改任何既有模块）：
  控件清单 / 值域   ← tools/web_preview_server.py 的 *_PARAM_META / *_ENUM_META
                      （枚举表在 import 时已由 _apply_enum_union() 与 schema 枚举取并集）
  默认值            ← tools/gen_param_manual.py 的 _defaults()（引擎 dataclass 默认值，手册同口径）
                      + 元表自带的装配层默认 + 补充的 InflorescenceParams / BudParams 默认值
  wired / 落点      ← tools/gen_param_manual.py 的 _engine_hits / _known_gap
                      （口径与 docs/130 手册一致：有真实消费点 = 已接线；stem_check 的 KNOWN_GAP 登记 = 死键）
  类型交叉核对      ← engine/qa/preset_schema_check.py 的 load_blocks / flat_owner（本节 schema，仅供参考）
  顶层标量键契约     ← schemas/_preset_top_level.json
  配置骨架          ← schemas/_preset_recipes.json

判定口径（别自己另发明）：
  1. wired = _engine_hits() 非空，且该键未被 _known_gap 登记为缺口。UI/schema 有、引擎不读 ⇒ dead。
  2. min / max / step **只**取手册滑杆口径（面板控件 + 引擎 clamp 的真实值域）。schema 的上下限
     一律不输出：flat_owner 只按键名归块，同名键跨分区会串块（实测径向角类 schema 是 -180~180、
     面板/引擎是 0~360；托叶张角 schema 写比例、面板写度数）⇒ schema 限值不可作判据。
  3. type 按**preset 层约定**判（不是按控件一锅端）：
     · schema 声明 string 的**数值键**（morph 块的历史约定，151 份现存 preset 就写作 "0.5"）⇒ 保留
       string + numeric_string=true，min/max/step 照旧给出（校验时按浮点解析）；
     · schema 明确 number / integer ⇒ 按元表整数性细化 integer（lo/hi/step 全整数，与引擎 int(round())
       同口径）或 number；
     · schema 里没有该键 ⇒ 才按控件推（slider ⇒ integer/number，select ⇒ string）。
  4. preset_writable=false 只出现在 BUD 组：花苞键只在 URL 请求参数里生效（面板 bparams 通道），
     写进 preset 分区会命中 preset_schema_check 的「未知键」闸。

幂等：默认不写时间戳（generated_at=null）⇒ 同仓库状态下两次运行字节一致；--stamp 才写 ISO 时间。
自污染防护：_engine_hits 会扫 tools/ 下所有 .py，本文件因此**刻意不写**任何「点号 + 参数名」的
示例（否则会把死键误标成已接线）；生成后会断言没有任何落点指向本文件。

CLI：
  python3 tools/creature_contract.py              # 写 schemas/_creature_param_contract.json
  python3 tools/creature_contract.py --check      # 比对磁盘与重算结果，漂移 exit 1（缺文件 exit 2）
  python3 tools/creature_contract.py --json       # 打印路径与统计
  python3 tools/creature_contract.py --stamp      # 写入 ISO-8601 UTC 时间戳（默认 null）
  python3 tools/creature_contract.py --out PATH   # 改写目标路径（调试用）
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.web_preview_server as W          # noqa: E402  只读导入（元表 + 枚举并集）
import tools.gen_param_manual as G            # noqa: E402  只读复用判定函数

OUT_REL = "schemas/_creature_param_contract.json"
SELF_REL = "tools/creature_contract.py"
VERSION = "1.0"

# (参数元表, 枚举元表, preset 分区；空串 = 顶层标量键)
GROUPS = [
    ("PARAM_META", "ENUM_META", "flower"),
    ("FLOWER_PARAM_META", "FLOWER_ENUM_META", "flower"),
    ("ORGAN_PARAM_META", "ORGAN_ENUM_META", "organ"),
    ("STEM_PARAM_META", "STEM_ENUM_META", "stem"),
    ("LEAF_PARAM_META", "LEAF_ENUM_META", "leaf"),
    ("INFL_PARAM_META", "INFL_ENUM_META", "inflorescence"),
    ("BUD_PARAM_META", "BUD_ENUM_META", "bud"),
    ("PLANT_PARAM_META", "PLANT_ENUM_META", ""),
]

# 分区 → 该分区自己的 schema 文件（range / type 只在本节内查，避免同名字段串到别的器官）。
SEC_SCHEMAS = {
    "stem": ["stem"],
    "leaf": ["leaf"],
    "flower": ["flower", "petal", "tepal", "corolla_tube", "bract"],
    "organ": ["flower", "sepal", "stamen", "filament", "anther", "carpel",
              "ovary", "style", "stigma", "pedicel", "receptacle"],
    "inflorescence": ["inflorescence", "floret", "ligule"],
    "bud": ["bud"],
}

_SPEC_CACHE = {}


def _sec_specs(section: str) -> dict:
    """本节 schema 的「属性名 → [spec, ...]」（只看 dict 型分区的 properties）。"""
    if section in _SPEC_CACHE:
        return _SPEC_CACHE[section]
    out = {}
    for name in SEC_SCHEMAS.get(section, []):
        fp = ROOT / "schemas" / (name + ".schema.json")
        try:
            d = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        for _block, bs in (d.get("properties") or {}).items():
            if not (isinstance(bs, dict) and isinstance(bs.get("properties"), dict)):
                continue
            for k, spec in bs["properties"].items():
                if isinstance(spec, dict):
                    out.setdefault(k, []).append(spec)
    _SPEC_CACHE[section] = out
    return out


def _jsonable(v):
    """默认值转成可序列化形态（tuple → list；numpy 标量 → python 标量）。"""
    if v is None or isinstance(v, (str, bool, int)):
        return v
    if isinstance(v, float):
        return v
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    item = getattr(v, "item", None)
    if callable(item):
        try:
            return _jsonable(item())
        except Exception:
            pass
    return str(v)


def _is_int_val(x) -> bool:
    if isinstance(x, bool):
        return False
    if isinstance(x, int):
        return True
    if isinstance(x, float):
        return float(x).is_integer()
    return False


def _num_type(lo, hi, step) -> str:
    """滑杆的数值类型：lo / hi / step 三者全为整数 ⇒ integer（引擎 int(round()) 同口径），否则 number。"""
    if lo is not None and hi is not None and step is not None and \
            _is_int_val(lo) and _is_int_val(hi) and _is_int_val(step):
        return "integer"
    return "number"


def _schema_type(specs) -> str | None:
    """schema 里唯一的非 null 类型（多义/nullable 一律当作未知）。"""
    for spec in specs or ():
        t = spec.get("type")
        ts = [x for x in (t if isinstance(t, list) else [t]) if x not in (None, "null")]
        if len(ts) == 1 and ts[0] in ("integer", "number", "string", "boolean"):
            return ts[0]
    return None


def _rows():
    """遍历全部元表，统一成 (kind, group, section, key, lo, hi, step, label, enum, default)。"""
    for gp, ge, sec in GROUPS:
        for e in getattr(W, gp, []) or []:
            if gp == "PLANT_PARAM_META":                  # (key, lo, hi, step, default, label)
                key, lo, hi, step, dflt, label = e
            elif len(e) >= 6:                             # (module, key, lo, hi, step, label)
                _mod, key, lo, hi, step, label = e[:6]
                dflt = None
            else:                                         # (key, lo, hi, step, label)
                key, lo, hi, step, label = e[:5]
                dflt = None
            yield ("param", gp, sec, key, lo, hi, step, label, None, dflt)
        for e in getattr(W, ge, []) or []:
            if ge == "PLANT_ENUM_META":                   # (key, label, choices, default)
                key, label, choices, dflt = e
            elif len(e) == 4:                             # (module, key, label, choices)
                _mod, key, label, choices = e[:4]
                dflt = None
            else:                                         # (key, label, choices)
                key, label, choices = e[:3]
                dflt = None
            yield ("enum", gp, sec, key, None, None, None, label, list(choices), dflt)


def _now_iso() -> str:
    """ISO-8601 UTC（--stamp 才用；默认写 null 以保证字节幂等）。"""
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).replace(
        microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _extra_defaults() -> dict:
    """补两个手册 _defaults() 未覆盖的数据类（花序 / 花苞），口径相同：引擎 dataclass 默认值。"""
    import dataclasses
    out = {}
    try:
        from engine.flower.inflorescence import InflorescenceParams
        from engine.flower.bud import BudParams
        for obj in (InflorescenceParams(), BudParams()):
            for f in dataclasses.fields(obj):
                out.setdefault(f.name, getattr(obj, f.name, None))
    except Exception:
        pass
    return out


def build(stamp: bool = False) -> dict:
    defs = _extra_defaults()
    defs.update(G._defaults())          # 手册口径优先（_defaults 覆盖补充值）
    appl = G._applicable()
    params = {}
    top_level_schema = {}
    try:
        tl = json.loads((ROOT / "schemas" / "_preset_top_level.json").read_text(encoding="utf-8"))
        top_level_schema = dict(tl.get("keys") or {})
    except Exception:
        top_level_schema = {}

    for kind, gp, sec, key, lo, hi, step, label, choices, dflt in _rows():
        path = key if not sec else "%s.%s" % (sec, key)
        specs = _sec_specs(sec).get(key) or []
        hits = G._engine_hits(key)
        gap = G._known_gap("stem", key) if gp.startswith("STEM") else False
        if gap:
            hits = []
        ok, why = appl.get(key, (True, ""))
        is_enum = kind == "enum"

        # 类型按 preset 层约定（见 docstring 第 3 条），不按控件一锅端
        st = _schema_type(specs)
        numeric_string = False
        if is_enum:
            ptype, tsrc = "string", ("schema" if st else "control")
        elif st == "string":
            ptype, tsrc = "string", "schema"
            numeric_string = True      # morph 数值键：preset 里本来就写成字符串
        elif st == "boolean":
            ptype, tsrc = "boolean", "schema"
        elif st in ("number", "integer"):
            ptype, tsrc = _num_type(lo, hi, step), "schema"
        else:
            ptype, tsrc = _num_type(lo, hi, step), "control"

        _d = dflt if dflt is not None else defs.get(key)
        row = {
            "path": path,
            "section": sec,
            "key": key,
            "label": label,
            "control": "select" if is_enum else "slider",
            "type": ptype,
            "type_source": tsrc,
            "min": None if is_enum else _jsonable(lo),
            "max": None if is_enum else _jsonable(hi),
            "step": None if is_enum else _jsonable(step),
            "enum": choices if is_enum else None,
            "default": _jsonable(_d),
            "wired": bool(hits),
            "landing": list(hits),
            "gap": "docs/109" if gap else None,
            "applicable_text": "总是" if ok else ("需 %s" % why if why else "需前序条件"),
            "doc_ref": "docs/130 §%s" % G.TAB_TITLE.get(gp, gp),
        }
        if sec == "" and not is_enum:
            row["preset_writable"] = True
        if gp.startswith("BUD"):
            row["preset_writable"] = False
        if numeric_string:                 # morph 数值键：值是字符串，范围照旧按浮点判
            row["numeric_string"] = True
        params[path] = row

    wired = sum(1 for r in params.values() if r["wired"])
    by_section = {}
    for r in params.values():
        s = r["section"] or "(top_level)"
        b = by_section.setdefault(s, {"params": 0, "wired": 0, "dead": 0})
        b["params"] += 1
        b["wired" if r["wired"] else "dead"] += 1

    recipes = {}
    try:
        rd = json.loads((ROOT / "schemas" / "_preset_recipes.json").read_text(encoding="utf-8"))
        for fam in sorted((rd.get("recipes") or {})):
            rec = rd["recipes"][fam] or {}
            recipes[fam] = {
                "desc": rec.get("desc", ""),
                "top": list((rec.get("top") or {}).keys()),
                "params": {s: list(body.keys()) for s, body in (rec.get("params") or {}).items()
                           if isinstance(body, dict)},
            }
    except Exception as e:
        print("WARN: 读不到 schemas/_preset_recipes.json（%s）" % e, file=sys.stderr)

    _dead_nogap = sorted(k for k, r in params.items() if not r["wired"] and not r["gap"])
    _dead_gap = sorted(k for k, r in params.items() if r["gap"])
    stats = {
        "params_total": len(params),
        "wired": wired,
        "dead": len(params) - wired,
        "dead_known_gap": _dead_gap,
        "dead_without_gap": _dead_nogap,
        "numeric_string": sum(1 for r in params.values() if r.get("numeric_string")),
        "by_section": by_section,
        "docs_130_reference": {
            "params_total": 338, "wired": 316, "dead": 22,
            "note": ("docs/130 生成于元表增补之前（缺 per_node / bract_per_node / axis_pattern 三行，"
                     "前两个已接线、第三个死键）；且手册统计把导语里的状态字样算作一行，"
                     "故其 338/316/22 比真实行数各多 1。本契约以下按行数计，与重新生成的"
                     " tools/gen_param_manual.py 输出（341/318/23 含导语 +1）一致。"),
        },
    }
    return {
        "version": VERSION,
        "generated_at": _now_iso() if stamp else None,
        "source": {
            "generator": SELF_REL,
            "widgets": [
                "tools/web_preview_server.py::PARAM_META/ENUM_META",
                "tools/web_preview_server.py::FLOWER_PARAM_META/FLOWER_ENUM_META",
                "tools/web_preview_server.py::ORGAN_PARAM_META/ORGAN_ENUM_META",
                "tools/web_preview_server.py::STEM_PARAM_META/STEM_ENUM_META",
                "tools/web_preview_server.py::LEAF_PARAM_META/LEAF_ENUM_META",
                "tools/web_preview_server.py::INFL_PARAM_META/INFL_ENUM_META",
                "tools/web_preview_server.py::BUD_PARAM_META/BUD_ENUM_META",
                "tools/web_preview_server.py::PLANT_PARAM_META/PLANT_ENUM_META",
            ],
            "wired_rule": "tools/gen_param_manual.py::_engine_hits + _known_gap（与 docs/130 手册同口径）",
            "defaults": "tools/gen_param_manual.py::_defaults + 装配层元表默认值",
            "applicable": "tools/gen_param_manual.py::_applicable（引擎 applicable_* 声明）",
            "schema": "engine/qa/preset_schema_check.py::load_blocks/flat_owner（本节 schema 优先）",
            "top_level": "schemas/_preset_top_level.json",
            "recipes": "schemas/_preset_recipes.json",
        },
        "stats": stats,
        "params": params,
        "top_level": top_level_schema,
        "recipes": recipes,
        "caveats": [
            "取值范围只有一处真相：元表的 min / max / step（面板控件 + 引擎 clamp）。schema 的上下限"
            "不再输出 —— flat_owner 只按键名归块，同名键跨分区会串块，实测口径分歧 9 处，不可作判据。",
            "type 按 preset 层约定：schema 声明 string 的数值键保留 string + numeric_string=true"
            "（151 份现存 preset 就写成字符串，引擎读入转 float；改成 number 会让 AI 写数字、"
            "plant_check 合法性闸直接红），范围校验请按浮点解析 min/max；其余键 schema 说 number/integer"
            " 时按元表整数性细化，schema 里没有该键才纯按控件推。",
            "BUD 组 preset_writable=false：花苞键只走 URL 请求参数，写进 preset 分区会是未知键。",
            "wired=false 分两档，别一锅端：gap 非空（stats.dead_known_gap）= docs/109 已登记缺口，真死键，应当拒收；gap 为空（stats.dead_without_gap）= 口径没找到落点但未登记缺口 —— 实测这类里有动态读取（成员判断式的请求键判断、按变量名 getattr 取参数）确实生效，_engine_hits 只认点号属性与显式取值调用，看不见它们 ⇒ 只告警、不拒收。",
            "default 在 _defaults() 之外补了花序 / 花苞两个数据类（手册未覆盖它们，故 docs/130 对应格是占位符），"
            "口径相同：引擎 dataclass 默认值。",
        ],
    }


def dumps(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只比对磁盘，漂移 exit 1")
    ap.add_argument("--json", action="store_true", help="打印路径与统计")
    ap.add_argument("--stamp", action="store_true", help="写入生成时间戳（默认 null ⇒ 幂等）")
    ap.add_argument("--out", default=None, help="目标路径（默认 %s）" % OUT_REL)
    args = ap.parse_args()

    contract = build(stamp=args.stamp)
    text = dumps(contract)

    bad = [h for r in contract["params"].values() for h in r["landing"] if h.startswith(SELF_REL)]
    if bad:
        print("ERROR: 本文件的参数名示例污染了 _engine_hits（%s）⇒ 请删掉源码里的点号示例"
              % ", ".join(sorted(set(bad))), file=sys.stderr)
        return 3

    outp = Path(args.out) if args.out else (ROOT / OUT_REL)
    rel = str(outp.relative_to(ROOT)) if str(outp).startswith(str(ROOT)) else str(outp)
    cur = outp.read_text(encoding="utf-8") if outp.exists() else None

    if args.check:
        if cur is None:
            print("缺文件：%s（先跑一次 python3 tools/creature_contract.py）" % rel, file=sys.stderr)
            return 2
        if cur != text:
            print("契约漂移：%s 与重算结果不一致 ⇒ 跑 python3 tools/creature_contract.py 重新生成" % rel,
                  file=sys.stderr)
            return 1
        print("已是最新：%s（%d 参数 / %d 已接线 / %d 死键）"
              % (rel, contract["stats"]["params_total"], contract["stats"]["wired"],
                 contract["stats"]["dead"]))
        return 0

    outp.parent.mkdir(parents=True, exist_ok=True)
    with open(outp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)

    if args.json:
        print(json.dumps({
            "path": rel,
            "params_total": contract["stats"]["params_total"],
            "wired": contract["stats"]["wired"],
            "dead": contract["stats"]["dead"],
            "numeric_string": contract["stats"]["numeric_string"],
            "dead_known_gap": len(contract["stats"]["dead_known_gap"]),
            "top_level": len(contract["top_level"]),
            "recipes": len(contract["recipes"]),
            "bytes": len(text.encode("utf-8")),
            "unstable_ts": contract["generated_at"] is not None,
        }, ensure_ascii=False, indent=2))
    else:
        print("契约 → %s（%d 参数 / %d 已接线 / %d 死键 / %d 顶层键 / %d 配方）"
              % (rel, contract["stats"]["params_total"], contract["stats"]["wired"],
                 contract["stats"]["dead"], len(contract["top_level"]), len(contract["recipes"])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
