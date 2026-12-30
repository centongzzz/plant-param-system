#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**造物编译器（creature forge）**：概念 brief → 合法 preset → 规则 + 三闸 + studio 深链。

为什么有它（虚构造物线）：
    「造物」不走调研卡 / taxonomy —— 没有真实物种可查。结构键只来自
    `schemas/_preset_recipes.json` 的科配方骨架，数值只来自 brief 的 overrides。
    于是「批量把一个概念表编译成一组合法 preset」必须是一条命令，
    且每一次编译都能被规则 + 闸拦住（而不是靠人事后看）。

流水线（每条造物）：
    brief → plant_recipe.materialize()（骨架+差量，禁止手写结构）
          → plant_recipe._derive_stem_counts()（节间守恒同口径）
          → 注入 `_forge` 元数据 → 规则 R1–R11 → schema 闸 → R6 冲突闸
          → 落盘 presets/<slug>.json（tmp + os.replace）→ 三闸子进程
            （plant_check 三闸①完备②合法③冲突 / plant_precheck / plant_measure --leaf-lod 12）
          → 报告 presets/_forge/<batch>.report.json + studio 深链

报告（docs/236 §6.3 + T3）：
    creatures[] = {slug, ok, recipe, seed, life_form, findings[{id,severity,msg,baseline?}],
                    counts{error,warn}, metrics{non_default_rate, skeleton_distance, axes_covered,
                    axes, judged_keys, vector_keys}, gates{plant_check/precheck/measure},
                    files[preset, report], studio_url}
    stats = {total, ok, ok_total, fail, errors, warns, batch_min_distance,
             pairwise_distances[{a,b,distance,shared_keys}], duplicate_pairs}
    forge_shape = `_forge` 落盘形状说明（--json 里自带，便于后来人）

签名层（T3，用户否掉「换汤不换药」后的门禁）：
    brief 的 `signature`（dotted→值）直接并进 overrides（同一套 R1–R5 校验），
    但**额外**过四道门：
      R12 覆盖：缺 signature / 覆盖轴 < min_axes / 某轴键数 < min_keys_per_axis ⇒ error
      R13 非默认率：签名键里「与默认相对差 ≥10% 或落区间外侧 30%，枚举≠默认」的比例
               < targets.non_default_rate_min ⇒ error
      R14 骨架距离：与「同 recipe 不带 overrides」基线在归一化签名向量上的平均 |Δ|
               < targets.skeleton_distance_min ⇒ error（只落默认值 = 白造）
      R15 批内多样性：两两最小距离 < batch_min_distance ⇒ error；
               < duplicate_below ⇒ 追加「换色号」error
    基线红灯（rules.baseline_red）：同 recipe 的骨架自带冲突/闸红按
    (rule_id, 键, 值) 指纹比对，撞上就降 warn 并标 `baseline:true`（配方债不算造物头上）。

两条已知妥协（别当形状写错）：
  1) `_forge` **落盘时包成单元素 list**。preset_schema_check.check_preset_file 把
     每个 dict 型顶层键当器官分区，dict 形态实测被逐键报「未知键」6 项（plant_check
     ② 闸同一条路径）⇒ list 才过闸。preset 里带 `_forge[0].schema_note` 自述。
  2) morph 类参数（auxin_* / midrib_* / cuticle_waxiness / apex_arrest_* / throat_radius）
     在 preset 层是**数字字符串** `"0.5"`（schema 声明 ["string","null"]，151 份现存
     preset 都这么写）⇒ brief 里也要写字符串；写裸数字报 R4 并给出提示。

用法：
    creature_forge.py BRIEF.json                     # 编译 + 落盘 + 跑闸
    creature_forge.py BRIEF.json --dry-run            # 只编译校验，不落盘（R6 用 /tmp 副本）
    creature_forge.py BRIEF.json --no-gates --json    # 跳过子进程闸，输出 JSON 报告
    creature_forge.py BRIEF.json --force              # 覆盖已存在的 presets/<slug>.json
    creature_forge.py --batch-brief B.json            # 批量 brief（等价位置参数）
    creature_forge.py B.json --contract /tmp/c.json --rules /tmp/r.json   # 自测用外部契约

退出码：0 全部通过 / 1 有造物 fail / 2 输入或契约加载失败（硬报错，不静默跳过）

依赖数据（缺 = exit 2，不降级）：
    schemas/_creature_param_contract.json  参数菜单（type/min/max/enum/default/wired）
    schemas/_creature_rules.json          规则表（R5 conditions / R7 derived / R8 life_form /
                                          R9 budget / R11 naming+provenance）
    两者缺段时降级并打 warning（规则表由 Lead 维护，字段可能增补）。

本文件只读既有工具，不手写 preset 结构：
    tools/plant_recipe.py::materialize / _derive_stem_counts / load_recipes
    engine/qa/preset_schema_check.py::check_preset_file / load_blocks / flat_owner
    engine/qa/preset_conflict_check.py::check_preset        （R6，直接调用）
    tools/plant_check.py / tools/plant_precheck.py / tools/plant_measure.py（闸，子进程）
"""
from __future__ import annotations

import argparse
import datetime
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
PRESET_DIR = os.path.join(ROOT, "presets")
FORGE_DIR = os.path.join(PRESET_DIR, "_forge")
DEFAULT_CONTRACT = os.path.join(ROOT, "schemas", "_creature_param_contract.json")
DEFAULT_RULES = os.path.join(ROOT, "schemas", "_creature_rules.json")

# 工作台深链（web_preview_server 默认端口 8770；只拼链接，不启动服务）
STUDIO_URL = "http://127.0.0.1:8770/plant-studio.html#preset=%s"
SECTIONS = ("stem", "leaf", "flower", "inflorescence", "organ", "capitulum")

# 色彩简写：工作台/引擎口径是 `base_color_hsl`（"h,s,l" 字符串），preset 层只认
# 扁平别名 base_hue / base_saturation / base_lightness（preset_schema_check.COLOR_FLAT）。
# brief 允许写简写，编译时展开（唯一一处"键名翻译"，不改结构）。
COLOR_ALIAS = ("base_color_hsl", "apex_color_hsl", "throat_color_hsl")
PY = "/opt/homebrew/bin/python3" if os.path.exists("/opt/homebrew/bin/python3") else sys.executable

# _forge 元数据：写入 preset 时必须是**非 dict**（见 _disk_view 的注释）
FORGE_REQUIRED_DEFAULT = ["batch", "slug", "concept", "seed", "rules_version", "source"]


# ────────────────────────────────────────────────────────────── 加载
def _die(msg, code=2):
    sys.stderr.write("✗ %s\n" % msg)
    raise SystemExit(code)


def _warn(msg):
    sys.stderr.write("  ! %s\n" % msg)


def _read_json(path, label):
    if not os.path.exists(path):
        _die("%s 不存在：%s\n"
             "  ⇒ 契约由 tools/creature_contract.py 生成（schemas/_creature_param_contract.json）；\n"
             "    规则表 schemas/_creature_rules.json 由维护者落盘；自测可用 --contract/--rules 指向 /tmp stub。"
             % (label, path))
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        _die("%s 解析失败：%s（%s）" % (label, path, e))


def load_contract(path):
    d = _read_json(path, "参数契约")
    if not isinstance(d.get("params"), dict) or not d["params"]:
        _die("参数契约缺 params 段（%s）" % path)
    exact, short = {}, {}
    for k, spec in (d.get("top_level") or {}).items():
        if isinstance(spec, dict):
            exact.setdefault(k, spec)
    for k, spec in d["params"].items():
        if not isinstance(spec, dict):
            continue
        exact.setdefault(k, spec)
        sec, key = spec.get("section"), spec.get("key")
        if sec and key:
            exact.setdefault("%s.%s" % (sec, key), spec)
        if key:
            short.setdefault(key, []).append(spec)
    sha = hashlib.sha256(open(path, "rb").read()).hexdigest()[:12]
    return {"raw": d, "exact": exact, "short": short,
            "version": d.get("version"), "sha": sha, "path": path}


def load_rules(path):
    d = _read_json(path, "规则表")
    for sec in ("conditions", "life_form", "budget", "derived", "naming", "provenance"):
        if not d.get(sec):
            _warn("规则表缺 %r 段 ⇒ 对应规则降级（不判）" % sec)
    return d


# ────────────────────────────────────────────────────────────── brief
def normalize_briefs(doc, src_path):
    """单条 brief 或 {"batch":..,"creatures":[..]} ⇒ (batch, [creature, ...])。"""
    if isinstance(doc, list):
        creatures, batch = doc, None
    elif isinstance(doc, dict) and isinstance(doc.get("creatures"), list):
        creatures, batch = doc["creatures"], doc.get("batch")
    elif isinstance(doc, dict):
        creatures, batch = [doc], None
    else:
        _die("brief 必须是对象或对象数组：%s" % src_path)
    if not creatures:
        _die("brief 里没有造物条目：%s" % src_path)
    batch = batch or os.path.splitext(os.path.basename(src_path))[0]
    bad = [i for i, c in enumerate(creatures) if not isinstance(c, dict)]
    if bad:
        _die("creatures[%s] 不是对象：%s" % (bad, src_path))
    return str(batch), creatures


# ────────────────────────────────────────────────────────────── 编译
def _stamp(seed):
    """generated_at **由 seed 派生**，不写系统时间 ⇒ 同 brief 两次运行字节一致。"""
    try:
        t = 1704067200 + (int(seed) % 31536000)      # 2024-01-01 起的确定性偏移
    except Exception:
        t = 1704067200
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _expand_color_alias(overrides, ctx):
    """色彩简写归一：`section.base_color_hsl = "190,42,55"` ⇒ `"190,0.42,0.55"`。

    ⚠ 2026-11-29 实测修正：花部颜色**只认 `base_color_hsl` 这个 tuple 键**
    （`engine/morph/sources.py::Sources.base_color_hsl`），`base_hue/base_saturation/
    base_lightness` 是茎/叶的颜色字段，花部路径根本不读。
    旧实现把简写拆成三个扁平键 ⇒ 花仍然是配方默认的红色（暗伞灯花出来是红铃）。
    现在只做一件事：把 S/L 归一（>1.5 视为百分数 ÷100），原样写回同名键。
    """
    for k in list(overrides):
        short = k.split(".", 1)[-1]
        if short not in COLOR_ALIAS:
            continue
        raw = str(overrides[k]).replace(";", ",")
        try:
            nums = [float(x) for x in raw.split(",")]
            if len(nums) != 3:
                raise ValueError("需要 3 个分量")
        except Exception as e:
            ctx["warnings"].append("色彩简写 %s=%r 解析失败（%s）⇒ 忽略" % (k, raw, e))
            continue
        if nums[1] > 1.5 or nums[2] > 1.5:
            ctx["warnings"].append(
                "%s 的饱和度/明度 %s/%s 超 0–1，按百分数 ÷100" % (k, nums[1], nums[2]))
            nums[1] /= 100.0
            nums[2] /= 100.0
        h = int(nums[0]) if float(nums[0]).is_integer() else nums[0]
        overrides[k] = "%s,%s,%s" % (h, round(nums[1], 4), round(nums[2], 4))
    return overrides


def compile_preset(creature, ctx):
    """recipe + overrides ⇒ preset 字典（结构全来自 plant_recipe.materialize）。"""
    import tools.plant_recipe as R
    recipe = creature.get("recipe")
    overrides = dict(creature.get("overrides") or {})
    # 签名 = 设计决策，优先级高于普通 overrides（同键不同值时给 warning）
    for k, v in (creature.get("signature") or {}).items():
        if k in overrides and overrides[k] != v:
            ctx["warnings"].append("签名键 %s 同时出现在 overrides(%r) 与 signature(%r)，取签名"
                                   % (k, overrides[k], v))
        overrides[k] = v
    overrides = _expand_color_alias(overrides, ctx)
    seed = creature.get("seed")
    p = R.materialize(recipe, overrides, seed)
    # 节间守恒：**总是**把 count 按 round(axis/internode) 反解（造物的 axis 与配方骨架不同源）。
    # 口径不自己写：把当前 internode_length 标成"显式给出"，让 _derive_stem_counts 走派生分支
    # （该函数只在 il 显式给出或 count 缺失时才反解；配方骨架自带的是别的物种的节数）。
    R._derive_stem_counts(p, dict(overrides, **{"stem.internode_length":
                          ((p.get("stem") or {}).get("internode_length"))}))
    if creature.get("name_cn"):
        p["display_name_cn"] = creature["name_cn"]   # schema 的 SKIP 键，只做展示
    # **花朵整株缩放必须显式**：配方骨架自带的 `flower_scale`（百合科 1.8）是
    # 装配层的乘数，只在整株/花序里生效，花朵 tab 看不到 ⇒ 两个 tab 的花大小差 1.8 倍
    # （用户 2026-11-29 报「整株和花序的花朵差很大」的一半原因）。
    # 造物默认 1.0；要放大就在 brief 里显式写 overrides["flower_scale"]。
    p["flower_scale"] = float(overrides["flower_scale"]) if "flower_scale" in overrides else 1.0
    # **花产线必须写死**：`flower_workflow` 不写时，`/api/inflorescence` 与 `/api/plant`
    # 对低模开关的判断不同（一个读 preset 缺失键 ⇒ 高模，一个走页面 QS ⇒ 低模），
    # 同一物种在花序 tab 15 万三角、整株 1.2 万三角（用户 2026-11-29 报的切 tab 变样）。
    p["flower_workflow"] = str(overrides.get("flower_workflow") or "lowpoly")
    p["_forge"] = build_forge_meta(creature, ctx, recipe)
    return p, overrides


def build_forge_meta(creature, ctx, recipe):
    seed = creature.get("seed")
    sig = creature.get("signature") or {}
    return {
        # 落盘形态见 _disk_view()：包成 list 才能过合法性闸（已知妥协，不是形状错）
        "schema_note": "这段元数据落盘时被包成一个单元素列表，因为合法性闸会把 dict 型"
                       "顶层键当成器官分区逐键报未知键；读取请取 [0]",
        "signature_intent": creature.get("signature_intent") or "",
        "signature": sig,
        "batch": ctx["batch"],
        "slug": creature.get("slug"),
        "concept": creature.get("concept") or "",
        "seed": seed,
        "generated_at": _stamp(seed),
        "rules_version": ctx["rules"].get("version") or "unknown",
        "source": {
            "recipe": recipe,
            "contract": "sha256:%s" % ctx["contract"]["sha"],
            "contract_path": "schemas/_creature_param_contract.json",
            "rules": "schemas/_creature_rules.json",
            "forged_by": "tools/creature_forge.py",
            "tool": "tools/creature_forge.py",
            "brief": os.path.basename(ctx["brief_path"]),
            "life_form": creature.get("life_form") or "herb",
        },
    }


def _disk_view(p):
    """落盘视图：`_forge` 改成**单元素列表**。

    为什么（实测）：preset_schema_check.check_preset_file 只跳过 SKIP 里的下划线键
    （`_readme` 等），`_forge` 若是 dict 就会被当成器官分区逐个键报「未知键」。
    非 dict 的顶层值直接 `continue` ⇒ 元数据用 [ {..} ] 承载，闸不误判。
    """
    out = dict(p)
    if isinstance(out.get("_forge"), dict):
        out["_forge"] = [out["_forge"]]
    return out


def _dump(p):
    return json.dumps(_disk_view(p), ensure_ascii=False, indent=2) + "\n"


# ────────────────────────────────────────────────────────────── 求值器（R5）
_TOK_ID = re.compile(r"[A-Za-z_][A-Za-z0-9_.]*")
_TOK_NUM = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
_KWS = {"and", "or", "not", "in"}


def _tokenize(expr):
    toks, i, n = [], 0, len(expr)
    while i < n:
        c = expr[i]
        if c.isspace():
            i += 1
            continue
        if c in "()":
            toks.append((c, c)); i += 1; continue
        if expr[i:i + 2] in ("==", "!=", "<=", ">="):
            toks.append(("op", expr[i:i + 2])); i += 2; continue
        if c in "<>":
            toks.append(("op", c)); i += 1; continue
        if c in "'\"":
            j = expr.find(c, i + 1)
            if j < 0:
                raise ValueError("字符串未闭合：%r" % expr)
            toks.append(("str", expr[i + 1:j])); i = j + 1; continue
        m = _TOK_NUM.match(expr, i)
        if m:
            txt = m.group(0)
            toks.append(("num", float(txt) if any(x in txt for x in ".eE") else int(txt)))
            i = m.end(); continue
        m = _TOK_ID.match(expr, i)
        if m:
            w = m.group(0)
            if w in _KWS:
                toks.append(("kw", w))
            elif w in ("True", "true"):
                toks.append(("const", True))
            elif w in ("False", "false"):
                toks.append(("const", False))
            elif w in ("None", "null"):
                toks.append(("const", None))
            else:
                toks.append(("id", w))
            i = m.end(); continue
        raise ValueError("无法识别的字符 %r（表达式 %r）" % (c, expr))
    return toks


class _Eval:
    """**受限**表达式求值：只允许 preset 字段 + 数字/字符串字面量 + 比较/逻辑。

    没有 import / 属性访问 / 下标 / 函数调用 ⇒ 规则表里写不进代码。
    """

    def __init__(self, toks, resolve):
        self.t = toks
        self.i = 0
        self.resolve = resolve

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def take(self):
        tok = self.peek()
        self.i += 1
        return tok

    def parse(self):
        v = self.or_()
        if self.i != len(self.t):
            raise ValueError("表达式有多余 token")
        return v

    def or_(self):
        v = self.and_()
        while self.peek() == ("kw", "or"):
            self.take()
            rhs = self.and_()
            v = bool(_truth(v)) or bool(_truth(rhs))
        return v

    def and_(self):
        v = self.not_()
        while self.peek() == ("kw", "and"):
            self.take()
            rhs = self.not_()
            v = bool(_truth(v)) and bool(_truth(rhs))
        return v

    def not_(self):
        if self.peek() == ("kw", "not"):
            self.take()
            return not bool(_truth(self.not_()))
        return self.cmp()

    def cmp(self):
        left = self.atom()
        kind, val = self.peek()
        if kind == "op":
            self.take()
            return _compare(val, left, self.atom())
        if (kind, val) == ("kw", "in"):
            self.take()
            right = self.atom()
            if left is None or right is None:
                return False
            try:
                return left in right
            except TypeError:
                return False
        return left

    def atom(self):
        kind, val = self.take()
        if kind in ("num", "str", "const"):
            return val
        if kind == "id":
            return self.resolve(val)
        if kind == "(":
            v = self.or_()
            if self.take()[0] != ")":
                raise ValueError("括号未闭合")
            return v
        raise ValueError("表达式片段非法：%r" % (val,))


def _truth(v):
    if v is None:
        return False
    if isinstance(v, str):
        return v.strip() not in ("", "0", "false", "False", "none", "None")
    return bool(v)


def _compare(op, a, b):
    if a is None or b is None:
        return False
    if isinstance(a, bool) or isinstance(b, bool):
        a, b = _truth(a), _truth(b)
    elif isinstance(a, str) and isinstance(b, str):
        pass
    else:
        try:
            a, b = float(a), float(b)
        except (TypeError, ValueError):
            return False
    try:
        if op == "==":
            return a == b
        if op == "!=":
            return a != b
        if op == "<":
            return a < b
        if op == ">":
            return a > b
        if op == "<=":
            return a <= b
        return a >= b
    except TypeError:
        return False


def eval_expr(expr, resolve):
    return _Eval(_tokenize(expr), resolve).parse()


def flatten_preset(p):
    """{'section.key': v} + 无歧义的短名 + 顶层键。"""
    flat, seen = {}, {}
    for sec in SECTIONS:
        body = p.get(sec)
        if not isinstance(body, dict):
            continue
        for k, v in body.items():
            if k.startswith("_"):
                continue
            flat["%s.%s" % (sec, k)] = v
            seen.setdefault(k, []).append(v)
    for k, v in p.items():
        if isinstance(v, dict) or k.startswith("_"):
            continue
        flat[k] = v
    for k, vs in seen.items():
        if k not in flat and len(vs) == 1:
            flat[k] = vs[0]
    return flat


# ────────────────────────────────────────────────────────────── 规则引擎
def _add(rows, rid, severity, msg):
    rows.append({"id": rid, "severity": severity, "msg": msg})


def _schema_index():
    """短名 → **该键的全部** block spec 列表。

    同名键可能被多个 block 以不同类型声明（实测 `pigment_class`：color 块是
    array+items，preset 里却写标量字符串）。合法性闸的做法是「任一 spec 通过即通过」
    ⇒ 这里也必须保留列表，否则 R4 会比真闸更严（判出假红）。
    """
    from engine.qa.preset_schema_check import load_blocks, flat_owner
    owner = flat_owner(load_blocks())
    idx = {}
    for short, specs in owner.items():
        idx[short] = [spec for _b, spec in specs if isinstance(spec, dict)]
    return idx


def _schema_top():
    """顶层标量键契约（schemas/_preset_top_level.json）+ 配方骨架的顶层键。"""
    from engine.qa.preset_schema_check import load_top_level, SKIP
    import tools.plant_recipe as R
    tops = set()
    for rec in R.load_recipes().values():
        tops.update((rec.get("top") or {}).keys())
    return load_top_level(), tops | set(SKIP)


def _type_only(spec):
    return {"type": (spec or {}).get("type"), "items": (spec or {}).get("items")}


def _merge_spec(sc, ss):
    """契约 + schema 合并：**类型/枚举/范围以 schema 为准**（它是合法性闸的唯一判据），
    契约补 wired/default/控件区间。

    为什么必须合并（实测）：morph 类参数（auxin_* / midrib_* / cuticle_waxiness /
    apex_arrest_* / throat_radius …）在 preset 层是**数字字符串** `"0.5"`，
    schema 声明 `["string","null"]`；契约早期版本把它们记成 number ⇒ 只读契约会
    把合法 preset 判成 R4。类型必须听 schema，范围仍按数值比（见 R3 的数字字符串分支）。
    """
    out = dict(sc or {})
    if ss:
        if ss.get("type"):
            out["type"] = ss["type"]
        if ss.get("items"):
            out["items"] = ss["items"]
        if ss.get("enum"):
            out["enum"] = ss["enum"]
        for src, dst in (("minimum", "min"), ("maximum", "max")):
            if ss.get(src) is not None:
                out[dst] = ss[src]
        if out.get("default") is None and ss.get("default") is not None:
            out["default"] = ss["default"]
    return out


def _spec_for(dotted, contract, schema, value=None):
    """参数 spec（契约 ∩ schema 合并）。两个硬约束：

    ① 短名回落**必须同分区**：contract 里 `leaf.base_hue` 与 `flower.base_hue` 是不同
       条目（后者没登记），跨分区回落会把叶的 integer 判到花头上（实测踩过）。
    ② 同一短名有多个 schema spec 时，挑**能接受该值**的那个（合法性闸的语义），
       否则 array+items 这类声明会把合法标量判成类型不符（实测 pigment_class）。
    """
    from engine.qa.preset_schema_check import check_value
    short = dotted.split(".", 1)[-1]
    sec = dotted.split(".", 1)[0] if "." in dotted else None
    specs = schema.get(short) or []
    pick = None
    for sp in specs:
        if value is None or check_value(short, value, _type_only(sp)) is None:
            pick = sp
            break
    if pick is None and specs:
        pick = specs[0]
    cs = contract["exact"].get(dotted)
    if cs is None:
        cands = contract["short"].get(short) or []
        same = [c for c in cands if (sec is None or c.get("section") == sec)]
        cs = same[0] if same else None
    if cs is not None:
        return _merge_spec(cs, pick), ("schema∩contract" if pick else "contract")
    if pick is not None:
        return dict(pick), "schema"
    return None, None


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def rules_engine(p, creature, overrides, ctx):
    """R1–R5、R7–R11（R6 冲突闸要落盘文件，见 run_conflict）。"""
    rules, contract, schema = ctx["rules"], ctx["contract"], ctx["schema"]
    flat = flatten_preset(p)
    rows = []

    # R1/R2/R3/R4：overrides 逐个键
    from engine.qa.preset_schema_check import COLOR_FLAT
    top_specs, top_known = ctx["schema_top"], ctx["schema_top_known"]
    from engine.qa.preset_schema_check import check_value
    for dotted, v in overrides.items():
        spec, src = _spec_for(dotted, contract, schema, v)
        if spec is None and "." not in dotted and dotted in top_specs:
            spec, src = top_specs[dotted], "schema(top)"
        if spec is None and dotted.split(".", 1)[-1] in COLOR_FLAT:
            continue                     # 色彩扁平别名：合法但不在 schema 属性里
        if spec is None and ("." not in dotted and dotted in top_known):
            continue                     # 顶层键：_preset_top_level 已确认存在
        if spec is None and dotted.split(".")[-2:-1] == ["flower_stem"]:
            # 花茎段是**扁平点号键**（preset 里就是 "flower_stem.enabled"），schema 里是嵌套对象，
            # 契约按短名登记不到 ⇒ 这里放行（引擎 `_apply_stem` 认这个点号键）。
            spec, src = {"type": None}, "flower_stem"   # 类型交给引擎自己 coerce
        if spec is None:
            _add(rows, "R1", "error",
                 "未知键 %s（不在参数契约 / 配方骨架 / schema 里 ⇒ 写了引擎也读不到）" % dotted)
            continue
        # wired 只由契约提供（schema 侧没有这个字段）；合并 spec 后仍按它判死键。
        # 分档（契约 stats）：已知 gap ⇒ error；无 gap 的口径盲区 ⇒ warn（引擎按变量名动态读）
        if spec.get("wired") is False:
            known = dotted in ctx["dead_known_gap"]
            blind = dotted in ctx["dead_without_gap"]
            if known:
                _add(rows, "R2", "error",
                     "死键 %s：引擎无落点（gap=%s）⇒ 写了不生效" % (dotted, spec.get("gap") or "未登记"))
            elif blind:
                _add(rows, "R2", "warn",
                     "疑似死键 %s：引擎按变量名动态读取，手册 AST 扫描漏判（口径盲区，不计错）" % dotted)
            else:
                _add(rows, "R2", "error",
                     "死键 %s：契约 wired=false 且未登记 gap ⇒ 写了不生效" % dotted)
        types = spec.get("type")
        types = [types] if isinstance(types, str) else list(types or [])
        # 类型判定交给**权威实现** check_value（它会放行数字字符串 / array+items 标量 /
        # 布尔 0-1 等 preset 层约定），只把 type+items 交给它，范围另算，避免重复判。
        if v is not None:
            terr = check_value(dotted.split(".", 1)[-1], v, _type_only(spec))
            if terr:
                hint = ""
                if "string" in types and _is_num(v):
                    hint = "（该键约定写字符串，如 \"%s\"，不是裸数字）" % v
                _add(rows, "R4", "error",
                     "类型不符 %s=%r：%s 声明 %s%s" % (dotted, v, src, "/".join(types) or "?", hint))
        items = spec.get("items") if isinstance(spec.get("items"), dict) else {}
        enum = spec.get("enum") or items.get("enum")
        if enum and v not in enum:
            _add(rows, "R3", "error", "枚举非法 %s=%r：合法值 %s" % (dotted, v, enum))
        lo, hi = spec.get("min", spec.get("minimum")), spec.get("max", spec.get("maximum"))
        # morph 类参数（auxin_* / midrib_* / cuticle_* …）在 preset 层是**数字字符串**，
        # schema 也声明 string ⇒ 范围要 parse 成 float 再比（否则会被当成无类型字符串放行）。
        num_v = v if _is_num(v) else None
        if num_v is None and isinstance(v, str) and (lo is not None or hi is not None):
            try:
                num_v = float(v.strip())
            except (TypeError, ValueError):
                num_v = None
        if num_v is not None:
            if lo is not None and num_v < lo:
                _add(rows, "R3", "error", "越界 %s=%s < 下限 %s" % (dotted, v, lo))
            if hi is not None and num_v > hi:
                _add(rows, "R3", "error", "越界 %s=%s > 上限 %s" % (dotted, v, hi))

    # R5：适用条件（expr 假 且 显式写过 且 值≠契约默认 ⇒ 用了不生效的键）
    conds = rules.get("conditions") or {}
    if not isinstance(conds, dict):
        _warn("规则表 conditions 不是字典 ⇒ R5 跳过")
        conds = {}
    missing_paths = set()

    def _resolve(name):
        if name in flat:
            return flat[name]
        spec, _src = _spec_for(name, contract, schema)
        if spec is not None and spec.get("default") is not None:
            return spec["default"]
        if spec is None:
            missing_paths.add(name)     # 契约与 schema 都没有这个路径 ⇒ 规则表 token 可疑
        return None

    for path, body in conds.items():
        if not isinstance(body, dict) or not body.get("expr"):
            _warn("conditions[%s] 缺 expr ⇒ 跳过" % path)
            continue
        try:
            ok = _truth(eval_expr(body["expr"], _resolve))
        except Exception as e:
            _add(rows, "R5", "warn", "条件 %s 求值失败（%s）：%s" % (path, e, body["expr"]))
            continue
        if ok:
            continue
        if path not in overrides:
            continue                        # 没显式写，只是骨架里的存量值 —— 不是造物决策
        spec, _src = _spec_for(path, contract, schema)
        dflt = (spec or {}).get("default")
        if dflt is not None and overrides[path] == dflt:
            _add(rows, "R5", "warn",
                 "%s=%r 等于契约默认值，但适用条件不成立（%s）⇒ 写了也等于没写"
                 % (path, overrides[path], body["expr"]))
        else:
            _add(rows, "R5", "warn",
                 "%s 当前不适用（条件 `%s` 为假，%s）⇒ 造物允许保留，但它在当前组合下不改变形态"
                 % (path, body["expr"], body.get("why", "")))
    if missing_paths:
        _add(rows, "R5-expr", "warn",
             "条件表达式引用了 %d 个契约/schema 都没有的路径（规则表 token 待复核）：%s"
             % (len(missing_paths), ", ".join(sorted(missing_paths)[:8])))

    # R7：派生守恒（数值判定，不靠 expr）
    der = rules.get("derived") or {}
    if not der:
        _warn("规则表缺 derived 段 ⇒ R7 跳过")
    st, lf, fl = p.get("stem") or {}, p.get("leaf") or {}, p.get("flower") or {}
    if "leaf_width" in der:
        L, lwr = lf.get("ref_length_mm"), lf.get("length_width_ratio")
        sev = der["leaf_width"].get("severity", "error")
        if _is_num(L) and _is_num(lwr):
            if lwr <= 0:
                _add(rows, "R7", "error", "leaf.length_width_ratio=%s ≤ 0，叶宽无解" % lwr)
            else:
                W = float(L) / float(lwr)
                if W > float(L):
                    _add(rows, "R7", sev,
                         "叶宽 %.2fmm > 叶长 %.2fmm（lwr=%s 是长/宽，不是宽/长）" % (W, L, lwr))
    if "internode" in der:
        tol = float(der["internode"].get("tolerance") or 0.15)
        il, axis = st.get("internode_length"), st.get("axis_length") or 1.0
        cnt = st.get("internode_count")
        if _is_num(il) and il > 0 and _is_num(axis) and _is_num(cnt):
            R = int(round(float(axis) / float(il)))
            ratio = float(cnt) * float(il) / float(axis)
            if abs(ratio - 1.0) > tol:
                _add(rows, "R7", der["internode"].get("severity", "error"),
                     "节间守恒 R=count*len/axis=%.3f 偏出 ±%.0f%%（count=%s 应为 %d）"
                     % (ratio, tol * 100, cnt, R))
    if "taper" in der:
        db, dt = st.get("diameter_base"), st.get("diameter_tip")
        if _is_num(db) and _is_num(dt) and float(dt) > float(db):
            _add(rows, "R7", der["taper"].get("severity", "error"),
                 "倒锥：diameter_tip=%s > diameter_base=%s" % (dt, db))
    if "flower_size" in der:
        flen, fsc = fl.get("length_mm"), p.get("flower_scale", 1.0)
        height = None
        if _is_num(st.get("ref_length_mm")) and _is_num(st.get("axis_length")):
            height = float(st["ref_length_mm"]) * float(st["axis_length"])
        if _is_num(flen) and _is_num(fsc) and height:
            size = float(flen) * float(fsc)
            if size > 0.33 * height:
                _add(rows, "R7", der["flower_size"].get("severity", "warn"),
                     "花径 %.1fmm > 株高 %.1fmm 的 1/3（比例失真/穿插）" % (size, height))

    # R8：生活型
    lfm = rules.get("life_form") or {}
    life = (creature.get("life_form") or "herb").lower()
    if lfm:
        height = None
        if _is_num(st.get("ref_length_mm")) and _is_num(st.get("axis_length")):
            height = float(st["ref_length_mm"]) * float(st["axis_length"])
        if life in ("herb", "herbaceous"):
            hit = [k for k in (lfm.get("herb_forbidden") or []) if k in flat]
            mine = [k for k in hit if k in overrides]          # brief 亲手写的 = 逐键打补丁
            inherited = [k for k in hit if k not in overrides]  # 配方骨架自带
            if mine:
                _add(rows, "R8", "warn",
                     "生活型混搭：life_form=herb + 写了木本键（%d 个）：%s"
                     " ⇒ 造物允许，但草本上木本短枝/树冠多半不生效，确认是有意的"
                     % (len(mine), ", ".join(mine[:6])))
            if inherited:
                _add(rows, "R8", "warn",
                     "配方骨架自带 %d 个草本禁用的木本键（非本次决策，配方层待清理）：%s"
                     % (len(inherited), ", ".join(inherited[:6])))
            hw = lfm.get("herb_height_warn_mm")
            if height and hw and height > float(hw):
                _add(rows, "R8", "warn",
                     "草本株高 %.0fmm > %s mm（树冠/短枝键禁入草本，先建变体配方）" % (height, hw))
        elif life in ("woody", "tree", "shrub", "liana", "wood"):
            bo = st.get("branch_order")
            minb = lfm.get("woody_min_branch_order")
            if minb is not None and _is_num(bo) and bo < minb:
                _add(rows, "R8", "warn", "木本 branch_order=%s < %s（单轴不分枝）" % (bo, minb))
            minh = lfm.get("woody_min_height_mm")
            if minh is not None and height and height < float(minh):
                _add(rows, "R8", "warn", "木本株高 %.0fmm < %s mm" % (height, minh))

    # R9：性能预算
    bud = rules.get("budget") or {}
    if not bud:
        _warn("规则表缺 budget 段 ⇒ R9 跳过")
    mb = st.get("max_branches")
    if _is_num(mb):
        if bud.get("max_branches_hard") is not None and mb > bud["max_branches_hard"]:
            _add(rows, "R9", "error", "stem.max_branches=%s > 硬顶 %s" % (mb, bud["max_branches_hard"]))
        elif bud.get("max_branches_warn") is not None and mb > bud["max_branches_warn"]:
            _add(rows, "R9", "warn", "stem.max_branches=%s > 软顶 %s" % (mb, bud["max_branches_warn"]))
    lms = st.get("leaf_max_stations")
    if _is_num(lms) and bud.get("leaf_max_stations_warn") is not None \
            and lms > bud["leaf_max_stations_warn"]:
        _add(rows, "R9", "warn", "stem.leaf_max_stations=%s > %s（N_leaf 随分支数放大）"
             % (lms, bud["leaf_max_stations_warn"]))
    pc, wh = fl.get("petal_count"), fl.get("whorls")
    if _is_num(pc) and _is_num(wh) and bud.get("petal_total_warn") is not None \
            and pc * wh > bud["petal_total_warn"]:
        _add(rows, "R9", "warn", "花瓣总数 petal_count×whorls=%s×%s > %s"
             % (pc, wh, bud["petal_total_warn"]))
    fc = (p.get("inflorescence") or {}).get("flower_count")
    if _is_num(fc) and bud.get("flower_count_warn") is not None and fc > bud["flower_count_warn"]:
        _add(rows, "R9", "warn", "inflorescence.flower_count=%s > %s" % (fc, bud["flower_count_warn"]))

    # R10：无花一致性
    if str(p.get("flower_mode") or "").lower() in ("none", "null", ""):
        if str(p.get("flower_mode") or "").lower() == "none":
            stuck = [s for s in ("flower", "organ", "inflorescence") if p.get(s)]
            if stuck:
                _add(rows, "R10", "error",
                     "flower_mode=none 但仍有 %s 段（%d 键）⇒ 换无花配方或删段"
                     % (", ".join(stuck), sum(len(p[s]) for s in stuck)))

    # R11：身份与来源
    nam = rules.get("naming") or {}
    slug = creature.get("slug") or ""
    pat = nam.get("slug_pattern")
    if not slug:
        _add(rows, "R11", "error", "缺 slug")
    elif pat and not re.match(pat, slug):
        _add(rows, "R11", "error", "slug %r 不匹配 %s" % (slug, pat))
    for bad_slug in (nam.get("forbidden_slugs") or []):
        if slug.startswith(bad_slug):
            _add(rows, "R11", "error", "slug %r 用了保留前缀 %r" % (slug, bad_slug))
    if creature.get("seed") is None:
        _add(rows, "R11", "error", "缺 seed（造物必须可复现）")
    prov = (rules.get("provenance") or {}).get("_forge_required") or FORGE_REQUIRED_DEFAULT
    forge = p.get("_forge") or {}
    lack = [k for k in prov if forge.get(k) in (None, "", {})]
    if lack:
        _add(rows, "R11", "error", "_forge 缺字段：%s" % ", ".join(lack))
    if not creature.get("concept"):
        _add(rows, "R11", "warn", "缺 concept（报告与 _forge 概念留空）")
    return rows


# ────────────────────────────────────────────────────────────── 签名层（R12–R14 + 基线红灯）
def _canon(v):
    """指纹用的稳定值表示（None / 布尔 / 数值 / 字符串统一成可比较字符串）。"""
    if v is None:
        return "∅"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(round(float(v), 6))
    if isinstance(v, (list, tuple)):
        return "[" + ",".join(str(x) for x in v) + "]"
    return str(v)


def load_conflict_keys():
    """冲突规则 id → 该规则喂进去的条件键。

    指纹只比对「这条规则的输入」，不重算判定（判定仍是 preset_conflict_check 的）。
    """
    path = os.path.join(ROOT, "schemas", "_preset_conflicts.json")
    try:
        rules = json.load(open(path, encoding="utf-8")).get("rules") or []
    except Exception:
        return {}
    out = {}
    for r in rules:
        keys = set((r.get("scope") or {}).keys())
        keys |= set((r.get("when") or {}).keys())
        keys |= set((r.get("conflict_if") or {}).keys())
        out[r.get("id")] = sorted(k.split(".", 1)[-1] for k in keys)
    return out


def conflict_fp(rid, flat, ctx):
    """(rule_id, 键, 值) 指纹 —— 基线与造物同指纹 ⇒ 同一条配方债。"""
    keys = ctx["conflict_keys"].get(rid)
    if keys is None:
        return (rid,)
    return (rid,) + tuple((k, _canon(flat.get(k))) for k in keys)


def build_sig_vector(sig, ctx):
    """签名（dotted→值）⇒ 可比较向量。数值归一化到 [0,1]，枚举保留原值。

    `base_color_hsl`（无色号前缀）按 `flower.base_hue` 的区间归一（色号轴用色相代表）。
    """
    contract, schema = ctx["contract"], ctx["schema"]
    vec = {}
    for key, raw in sig.items():
        if raw is None:
            continue
        short = key.split(".", 1)[-1]
        if short in COLOR_ALIAS:
            spec, _src = _spec_for("flower.base_hue", contract, schema)
            if spec is None:                      # 花部色号未登记 ⇒ 退到同名扁平别名（区间 0–360 一致）
                cands = contract["short"].get("base_hue") or []
                spec = dict(cands[0]) if cands else None
            try:
                num = float(str(raw).split(",")[0])
            except Exception:
                num = None
        else:
            spec, _src = _spec_for(key, contract, schema)
            num = None
            if isinstance(raw, bool):
                num = None
            elif isinstance(raw, (int, float)):
                num = float(raw)
            elif isinstance(raw, str):
                try:
                    num = float(raw.strip())
                except ValueError:
                    num = None
        if spec is None:
            continue
        enum = spec.get("enum")
        lo, hi = spec.get("min"), spec.get("max")
        if enum and not spec.get("numeric_string"):
            vec[key] = {"kind": "enum", "val": str(raw), "spec": spec}
        elif num is not None and lo is not None and hi is not None and float(hi) > float(lo):
            vec[key] = {"kind": "num", "val": num, "lo": float(lo), "hi": float(hi), "spec": spec}
        elif num is None:
            vec[key] = {"kind": "enum", "val": str(raw), "spec": spec}
    return vec


def _norm(e):
    if e["kind"] != "num":
        return None
    lo, hi = e["lo"], e["hi"]
    return (e["val"] - lo) / (hi - lo) if hi > lo else None


def sig_non_default(e):
    """True 非默认 / False 仍在默认区 / None 无法判定（缺默认与区间）。"""
    spec = e.get("spec") or {}
    d = spec.get("default")
    if e["kind"] == "enum":
        return None if d is None else (e["val"] != str(d))
    val = e["val"]
    flags = []
    if d is not None:
        d = float(d)
        if abs(d) > 1e-9:
            flags.append(abs(val - d) / abs(d) >= 0.10)
        else:
            flags.append(abs(val) > 1e-9)
    if e["kind"] == "num":
        lo, hi = e["lo"], e["hi"]
        band = 0.30 * (hi - lo)
        flags.append(val <= lo + band or val >= hi - band)
    return any(flags) if flags else None


def vec_distance(a, b):
    """共有键上的平均 |Δ|（数值归一化差 / 枚举不同=1）。返回 (dist, 共有键数, 明细)。"""
    ds, detail = [], []
    for k in sorted(set(a) & set(b)):
        ea, eb = a[k], b[k]
        if ea["kind"] == "num" and eb["kind"] == "num":
            # 归一化差（按元表区间）+ 相对差（对计数类敏感：petal_count 6→5 在 3–100 区间
            # 只值 0.01，但观感差一整轮）取大者；相对差按对比值的 5% 区间饱和。
            span = max(float(ea["hi"]) - float(ea["lo"]), 1e-9)
            norm_d = abs(_norm(ea) - _norm(eb))
            rel_d = abs(float(eb["val"]) - float(ea["val"])) / max(
                abs(float(eb["val"])), span * 0.05, 1e-9)
            d = max(norm_d, min(1.0, rel_d))
        elif ea["kind"] == "enum" and eb["kind"] == "enum":
            d = 0.0 if ea["val"] == eb["val"] else 1.0
        else:
            continue
        ds.append(d)
        detail.append((k, d))
    if not ds:
        return None, 0, []
    return sum(ds) / len(ds), len(ds), sorted(detail, key=lambda kv: -kv[1])


def baseline_for(recipe, ctx, with_gates=False):
    """同 recipe **不带 overrides** 的基线（每 recipe 只算一次）：冲突指纹 + 三闸红 token。

    plant_check / precheck / measure 只认 presets/<name>.json ⇒ 基线要临时落一个
    `_forge_base_<recipe>.json`（下划线开头不进工作台下拉），跑完立刻删。
    """
    ck = (recipe, with_gates)
    if ck in ctx["baseline"]:
        return ctx["baseline"][ck]
    import tools.plant_recipe as R
    from engine.qa import preset_conflict_check as C
    p = R.materialize(recipe, {}, ctx["baseline_seed"])
    R._derive_stem_counts(p, {"stem.internode_length": (p.get("stem") or {}).get("internode_length")})
    p["_forge"] = [{"batch": "_baseline", "slug": "_forge_base_" + recipe,
                    "concept": "配方骨架基线（不含任何 overrides）", "seed": ctx["baseline_seed"],
                    "generated_at": _stamp(ctx["baseline_seed"]), "rules_version": "baseline",
                    "source": {"forged_by": "tools/creature_forge.py", "recipe": recipe}}]
    base = {"preset": p, "conflict_fp": set(), "conflict_ids": set(), "tokens": {}}
    tmp = os.path.join("/tmp", "_forge_base_%s.json" % re.sub(r"\W", "_", recipe))
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(_dump(p))
    try:
        flat = flatten_preset(p)
        for rid, sev, why, fix in C.check_preset(tmp):
            base["conflict_fp"].add(conflict_fp(rid, flat, ctx))
            base["conflict_ids"].add(rid)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    if with_gates:
        name = "_forge_base_" + recipe
        fpath = os.path.join(PRESET_DIR, name + ".json")
        try:
            with open(fpath, "w", encoding="utf-8") as f:
                f.write(_dump(p))
            base["tokens"] = {k: set(v.get("tokens") or []) for k, v in run_gates(name).items()}
        except Exception as e:
            ctx["warnings"].append("基线闸跑不动（%s）：%s" % (recipe, e))
            base["tokens"] = {}
        finally:
            try:
                os.unlink(fpath)
            except OSError:
                pass
    ctx["baseline"][ck] = base
    return base


_SEM = None


def _bundle_keys(name):
    """语义包声明的键（这些键由包决定，可能是中性值 ⇒ 不计入非默认率）。"""
    global _SEM
    if _SEM is None:
        try:
            _SEM = json.load(open(os.path.join(ROOT, "schemas", "_param_semantics.json"),
                                  encoding="utf-8")).get("bundles") or {}
        except Exception:
            _SEM = {}
    b = _SEM.get(name) or {}
    return set(b.get("keys") or ())


def signature_engine(p, creature, ctx):
    """R12 覆盖 / R13 非默认率 / R14 骨架距离；返回 (findings, metrics)。"""
    rules = ctx["rules"].get("signature") or {}
    rows = []
    sig = creature.get("signature") or {}
    _exempt = _bundle_keys(creature.get("bundle") or "")
    metrics = {"axes_covered": 0, "axes": {}, "non_default_rate": None,
               "skeleton_distance": None, "signature_keys": len(sig), "judged_keys": 0}
    if not rules:
        _warn("规则表缺 signature 段 ⇒ R12–R14 跳过")
        return rows, metrics

    min_axes = int(rules.get("min_axes") or 4)
    min_keys = int(rules.get("min_keys_per_axis") or 2)
    axes = rules.get("axes") or {}
    covered = {ax: [k for k in keys if k in sig] for ax, keys in axes.items()}
    metrics["axes"] = {ax: len(v) for ax, v in covered.items() if v}
    metrics["axes_covered"] = sum(1 for v in covered.values() if v)

    if rules.get("required", True) and not sig:
        _add(rows, "R12", "error",
             "缺 signature：一个被创作的显著量都没有 ⇒ 出来就是配方默认值的复制品")
        return rows, metrics
    if metrics["axes_covered"] < min_axes:
        got = ", ".join("%s×%d" % (a, len(v)) for a, v in covered.items() if v) or "无"
        _add(rows, "R12", "error",
             "签名只覆盖 %d 轴 < %d（%s）⇒ 骨架形状仍是配方原样"
             % (metrics["axes_covered"], min_axes, got))
    for ax, hit in covered.items():
        if hit and len(hit) < min_keys:
            _add(rows, "R12", "error", "签名轴 %s 只有 %d 键 < %d：%s"
                 % (ax, len(hit), min_keys, ", ".join(hit)))
    known = {k for ks in axes.values() for k in ks}
    stray = [k for k in sig if k not in known]
    if stray:
        _add(rows, "R12", "warn", "%d 个签名键不在任何签名轴里（可能拼错）：%s"
             % (len(stray), ", ".join(stray[:6])))

    vec = build_sig_vector(sig, ctx)
    metrics["vector_keys"] = len(vec)
    # 语义包声明的键由包决定（可能是「中性」值，比如「直立」包把 curvature 压到 0.01），
    # 这些键不算「沉默落默认值」，从分母里剔除；否则直立/垂枝包会被误判成复制品。
    judged = [k for k in vec if k not in _exempt and sig_non_default(vec[k]) is not None]
    metrics["judged_keys"] = len(judged)
    targets = rules.get("targets") or {}
    if judged:
        nd = [k for k in judged if sig_non_default(vec[k])]
        rate = len(nd) / float(len(judged))
        metrics["non_default_rate"] = round(rate, 3)
        tmin = float(targets.get("non_default_rate_min") or 0.80)
        if rate < tmin:
            still = [k for k in judged if not sig_non_default(vec[k])]
            _add(rows, "R13", "error",
                 "非默认率 %.2f < %.2f（%d/%d 键仍落在默认/区间中位）：%s"
                 % (rate, tmin, len(still), len(judged), ", ".join(still[:6])))
    else:
        _add(rows, "R13", "warn", "签名键都查不到默认值/区间 ⇒ 非默认率无法判定")

    base = baseline_for(creature.get("recipe"), ctx)
    bflat = flatten_preset(base["preset"])
    bvals = {}
    for k in sig:
        v = flat_lookup(bflat, k)
        if v is not None:
            bvals[k] = v
    bvec = build_sig_vector(bvals, ctx)
    dist, shared, detail = vec_distance(vec, bvec)
    smin = float(targets.get("skeleton_distance_min") or 0.25)
    if dist is None:
        _add(rows, "R14", "warn", "签名向量与骨架基线没有可比共有键 ⇒ 骨架距离无法判定")
    else:
        metrics["skeleton_distance"] = round(dist, 3)
        metrics["skeleton_shared_keys"] = shared
        if dist < smin:
            same = [k for k, d in detail if d < 0.05][:6]
            _add(rows, "R14", "error",
                 "骨架距离 %.3f < %.2f（%d 个共有键）⇒ 与配方骨架没拉开；最没差别的键：%s"
                 % (dist, smin, shared, ", ".join(same) or "—"))
    # R18：叶片卷向。`_curl_tip` 的 +turns 是把叶尖卷向**局部 +Z（近轴面）**；
    # 叶子的自然拱垂是局部 −Z，所以正卷 = 叶尖往茎的方向回勾 ⇒ 穿插。
    # 实测（2026-11-29，/api/leaf）：无卷时叶尖 z=-33mm；+0.5 圈时 z=+24mm 且叶长从 83 缩到 39。
    _lr = (p.get("leaf") or {})
    _cr, _ct = _lr.get("curl_radius_ratio"), _lr.get("curl_turns")
    if _is_num(_cr) and float(_cr) > 0 and _is_num(_ct) and float(_ct) > 0:
        _add(rows, "R18", "warn",
             "leaf.curl_turns=%.2f > 0：叶尖卷向近轴面（朝茎）⇒ 会穿插；"
             "叶尖要外卷用负值（-0.3～-1.0），不加卷就设 curl_radius_ratio=0" % float(_ct))

    # R17：偏离是「声明式」的——意图里没说，就别把中性值写成强偏离。
    # 实测：30 只里 23 只茎中位曲率 0.19，而现存 291 份 preset 中位 0.04。
    _intent = (str(creature.get("signature_intent") or "") + " " +
               str(creature.get("concept") or "")).lower()
    _auth = (ctx.get("explicit_keys") or {}).get(creature.get("slug")) or set()
    _flat = flatten_preset(p)
    for _k, _thr, _words, _hint in (
            ("stem.curvature", 0.08, ("弯", "垂", "弧", "扭", "倾", "伏", "arch", "weep", "twist", "lean", "bend"), "要直就 0.01–0.04"),
            ("flower.petal_cup_deg", 80, ("杯", "兜", "筒", "漏斗", "cup", "tube", "funnel"), "平展就 0–10"),
            ("flower.tip_incurvature_deg", 35, ("内卷", "卷", "curl", "incur", "twist"), "直瓣靠近 0"),
            ("flower.margin_activity", 0.30, ("皱", "褶", "波", "齿", "crinkle", "ruffle", "wave"), "平滑取 ≤0.15"),
            ("flower.curl_turns", 0.30, ("卷", "curl", "twist"), "不卷取 0"),
            ("stem.tilt_taper", 0.30, ("垂", "拱", "伞", "arch", "weep", "droop"), "直枝取 ≤0.1"),
    ):
        if _k not in _auth:
            continue
        _v = (p.get(_k.split(".")[0]) or {}).get(_k.split(".")[1]) if "." in _k else p.get(_k)
        if not _is_num(_v) or float(_v) <= _thr:
            continue
        if not any(w in _intent for w in _words):
            _add(rows, "R17", "warn",
                 "%s=%.2f 超过强偏离阈值 %.2f，但意图里没提（%s）" % (_k, float(_v), _thr, _hint))

    # R7-infl：花数 > 1 但花序轴长为 0 ⇒ 所有花落在同一点（渲染成一团紫色疙瘩）。
    # 实测（2026-11-29）：forge_umbra_lantern 用 liliaceae_bulb 骨架（单顶花，无轴长）
    # + flower_count=22 ⇒ 花序 tab 是一坨，整株却只长一朵，两个 tab 对不上。
    inf = p.get("inflorescence") or {}
    _fc, _ax = inf.get("flower_count"), inf.get("axis_length_mm")
    if _is_num(_fc) and float(_fc) > 1 and (not _is_num(_ax) or float(_ax) <= 0):
        _add(rows, "R7-infl", "error",
             "花序花数=%s 但 inflorescence.axis_length_mm 缺失/为 0 ⇒ 花全堆在一点（紫团）；"
             "要么补 axis_length_mm（flowers×5.5+10 起步），要么把 flower_count 改成 1" % _fc)

    # R7-whorl：petal_count 是**每轮**枚数，骨架的 whorls 会把它成倍放大。
    # 造物最常见的事故：brief 写「6 枚花被」，骨架 whorls=2 ⇒ 出来 12 枚。
    fl = p.get("flower") or {}
    pc, wh = fl.get("petal_count"), fl.get("whorls")
    if _is_num(pc) and _is_num(wh):
        metrics["petal_total"] = int(pc) * int(wh)
        authored_pc = "flower.petal_count" in (ctx.get("explicit_keys") or {}).get(
            creature.get("slug"), set())
        authored_w = "flower.whorls" in (ctx.get("explicit_keys") or {}).get(
            creature.get("slug"), set())
        if authored_pc and not authored_w and int(wh) > 1:
            _add(rows, "R7-whorl", "warn",
                 "flower.petal_count=%s 是**每轮**枚数，骨架 whorls=%s ⇒ 实际 %s 枚；"
                 "要 %s 枚就写 whorls=1（或 petal_count=%s）"
                 % (pc, wh, int(pc) * int(wh), pc, int(pc) // int(wh) or 1))
    return rows, metrics


def flat_lookup(flat, key):
    """签名键 → preset 里的实际值（色号简写落到分区扁平别名 base_hue）。"""
    short = key.split(".", 1)[-1]
    if short in COLOR_ALIAS:
        sec = key.split(".", 1)[0] if "." in key else "flower"
        return flat.get("%s.base_hue" % sec, flat.get("base_hue"))
    return flat.get(key, flat.get(key.split(".", 1)[-1]))


def pair_distance(a, b, ctx):
    """两条造物的签名距离：键集取**并集**，值取各自编译后的 preset（未签名的键
    用其骨架值）—— 否则两只签了不同键的造物交集太小，会被误判成「重复」。"""
    keys = set(a.get("_sigkeys") or ()) | set(b.get("_sigkeys") or ())
    va, vb = {}, {}
    for k in keys:
        x = flat_lookup(a["_flat"], k)
        y = flat_lookup(b["_flat"], k)
        if x is not None:
            va[k] = x
        if y is not None:
            vb[k] = y
    return vec_distance(build_sig_vector(va, ctx), build_sig_vector(vb, ctx))


def apply_diversity(rows, ctx):
    """R15：批内两两签名距离（最小距离 + 近重复对）。"""
    rules = ctx["rules"].get("signature") or {}
    targets = rules.get("targets") or {}
    min_d = float(targets.get("batch_min_distance") or 0.20)
    dup_d = float(targets.get("duplicate_below") or 0.12)
    live = [r for r in rows if r.get("_sigkeys")]
    best, dups, pairs = None, [], []
    for i in range(len(live)):
        for j in range(i + 1, len(live)):
            a, b = live[i], live[j]
            dist, shared, detail = pair_distance(a, b, ctx)
            if dist is None:
                continue
            pairs.append({"a": a["slug"], "b": b["slug"], "distance": round(dist, 3),
                          "shared_keys": shared})
            if best is None or dist < best:
                best = dist
            if dist >= min_d:
                continue
            keys = "、".join("%s Δ%.2f" % (k, d) for k, d in detail[:4])
            msg = ("批内距离 %.3f < %.2f（%s ↔ %s，共有键 %d）：%s"
                   % (dist, min_d, a["slug"], b["slug"], shared, keys))
            for e in (a, b):
                e["findings"].append({"id": "R15", "severity": "error", "msg": msg})
            if dist < dup_d:
                dups.append({"a": a["slug"], "b": b["slug"], "distance": round(dist, 3)})
                diff = [(k, d) for k, d in detail if d >= 0.0005]
                top = "、".join("%s Δ%.2f" % (k, d) for k, d in (diff[:4] or detail[:2]))
                dmsg = ("换色号：%s 与 %s 只差 %d 键（%s），其余 %d 键完全相同；距离 %.3f < %.2f"
                        % (a["slug"], b["slug"], len(diff), top or "—",
                           len(detail) - len(diff), dist, dup_d))
                for e in (a, b):
                    e["findings"].append({"id": "R15", "severity": "error", "msg": dmsg})
    ctx["batch_min_distance"] = None if best is None else round(best, 3)
    ctx["duplicate_pairs"] = dups
    ctx["pairwise"] = sorted(pairs, key=lambda x: x["distance"])


# ────────────────────────────────────────────────────────────── 闸
def run_schema_gate(p):
    """合法性闸（与 plant_recipe.main 同一判据），返回与 R1/R3/R4 对齐的 findings。"""
    from engine.qa.preset_schema_check import check_preset_file
    tmp = os.path.join("/tmp", "_creature_forge_schema_%d.json" % os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(_dump(p))
    try:
        bad = check_preset_file(tmp)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    rows, seen = [], set()
    for sec, key, msg in bad[:20]:
        if (sec, key, msg) in seen:
            continue
        seen.add((sec, key, msg))
        rid = "R1" if "未知键" in msg else ("R4" if "type" in msg or "类型" in msg else "R3")
        rows.append({"id": rid, "severity": "error", "msg": "合法性闸 %s.%s：%s" % (sec, key, msg)})
    if len(bad) > 20:
        rows.append({"id": "R3", "severity": "error", "msg": "合法性闸另有 %d 项未列出" % (len(bad) - 20)})
    return rows


STRUCTURAL_CONFLICTS = {
    "C06-inverted-taper",              # 梢径 > 基径：倒锥，几何直接破
    "C31-axis-thicker-than-stem",      # 花序轴比茎粗：接缝穿帮
    "C32-axis-stem-seam-step",         # 轴/茎接缝台阶
    "C33-axis-flowerstem-y-overlap",   # 轴与花茎区间重叠
}


def run_conflict(p, creature, slug, ctx):
    """R6：直接调用 engine.qa.preset_conflict_check.check_preset（/tmp 副本，dry-run 同口径）。

    基线红灯（rules.baseline_red）：命中 (rule_id, 键, 值) 与配方骨架基线同指纹 ⇒
    降 warn 并标 baseline:true（配方层的债不算造物头上）；基线没有的新红 ⇒ error。
    """
    from engine.qa import preset_conflict_check as C
    tmp = os.path.join("/tmp", "_creature_forge_conflict_%s_%d.json" % (re.sub(r"\W", "_", slug), os.getpid()))
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(_dump(p))
    try:
        hits = C.check_preset(tmp)
    except Exception as e:
        return [{"id": "R6", "severity": "warn", "msg": "冲突闸调用失败：%s" % e}]
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    flat = flatten_preset(p)
    base, base_on = {}, False
    if ctx["rules"].get("baseline_red"):
        base_on = True
        base = baseline_for(creature.get("recipe"), ctx)
    explicit = {k.split(".", 1)[-1] for k in (ctx.get("explicit_keys") or {}).get(slug, set())}
    rows = []
    for rid, sev, why, fix in hits:
        why_base = ""
        if base_on:
            if conflict_fp(rid, flat, ctx) in base["conflict_fp"]:
                why_base = "基线同 (rule_id, 键, 值)"
            elif rid in base["conflict_ids"] and \
                    not (set(ctx["conflict_keys"].get(rid) or []) & explicit):
                why_base = "同规则且相关键全未改动（配方骨架自带）"
        if why_base:
            rows.append({"id": "R6", "severity": "warn", "baseline": True,
                         "msg": "[%s/%s] 配方骨架自带红灯（%s，不计造物）：%s"
                                % (rid, sev, why_base, why)})
        else:
            structural = rid in STRUCTURAL_CONFLICTS
            rows.append({"id": "R6",
                         "severity": "error" if structural else "warn",
                         "msg": "[%s/%s]%s %s ⇒ %s"
                                % (rid, sev, "（结构性，必改）" if structural else "（植物学建议，造物可保留）",
                                   why, fix)})
    return rows


def _tail_lines(text, patterns, limit=8):
    keep = []
    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            continue
        if any(p in s for p in patterns):
            keep.append(s[:220])
    return (keep or [ln.strip()[:220] for ln in text.splitlines() if ln.strip()][-limit:])[-limit:]


def _run_tool(argv, timeout):
    try:
        r = subprocess.run([PY] + argv, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "超时 %ss" % timeout
    except Exception as e:
        return 1, "调用失败：%s" % e


def gate_tokens(name, text):
    """闸红的**可比较 token**：plant_check 用「失败闸号 + C 规则号」，另两道用去空白行。

    只有 token 也可比，基线与造物才能判「同一条红灯」（rules.baseline_red）。
    """
    toks = set()
    for ln in (text or "").splitlines():
        line = ln.strip()
        if not line:
            continue
        if name == "plant_check":
            m = re.match(r"([①②③④])\s*\S*\s*✗", line)
            if m:
                toks.add("gate%s" % m.group(1))
            for cid in re.findall(r"\[([A-Z]+\d+[^\]]*?)/", line):
                toks.add("conflict:%s" % cid)
        elif "✗" in line or line.startswith("[阻塞") or line.startswith("   ! "):
            toks.add(re.sub(r"\s+", " ", line)[:160])
        elif line.startswith("结论") and ("不" in line or "阻塞" in line):
            toks.add(re.sub(r"\s+", " ", line)[:160])
    return sorted(toks)


def run_gates(slug):
    """三道闸（docs/236 §6.1）：plant_check → precheck → measure，任一红该条 fail。"""
    out = {}
    code, txt = _run_tool(["tools/plant_check.py", slug], 300)
    out["plant_check"] = {"cmd": "plant_check.py %s" % slug, "exit": code, "ok": code == 0,
                          "lines": _tail_lines(txt, ("✗", "⇒", "通过 ", "①", "②", "③")),
                          "tokens": gate_tokens("plant_check", txt)}
    code2, txt2 = _run_tool(["tools/plant_precheck.py", slug], 180)
    out["precheck"] = {"cmd": "plant_precheck.py %s" % slug, "exit": code2, "ok": code2 == 0,
                       "lines": _tail_lines(txt2, ("结论", "[阻塞", "合法性", "[关键键")),
                       "tokens": gate_tokens("precheck", txt2)}
    code3, txt3 = _run_tool(["tools/plant_measure.py", slug, "--leaf-lod", "12"], 180)
    out["measure"] = {"cmd": "plant_measure.py %s --leaf-lod 12" % slug, "exit": code3,
                      "ok": code3 == 0,
                      "lines": _tail_lines(txt3, ("结果", "顶点", "合计", "判据", "[阻塞")),
                      "tokens": gate_tokens("measure", txt3)}
    return out


# ────────────────────────────────────────────────────────────── 单条
def evaluate_one(creature, ctx):
    """第一遍：编译 + 规则（R1–R14）+ 签名指标，不落盘、不跑闸。"""
    import tools.plant_recipe as R
    slug = str(creature.get("slug") or "").strip()
    entry = {"slug": slug, "recipe": creature.get("recipe"), "name_cn": creature.get("name_cn"),
             "life_form": (creature.get("life_form") or "herb"), "seed": creature.get("seed"),
             "ok": False, "findings": [], "counts": {"error": 0, "warn": 0}, "gates": {}, "files": [],
             "metrics": {"axes_covered": 0, "non_default_rate": None, "skeleton_distance": None},
             "studio_url": STUDIO_URL % (urllib.parse.quote(slug or "_"))}
    entry["signature_intent"] = creature.get("signature_intent") or ""
    recipe = creature.get("recipe")
    if not recipe:
        entry["findings"].append({"id": "R1", "severity": "error", "msg": "缺 recipe（结构只来自配方骨架）"})
        return entry
    if recipe not in R.load_recipes():
        entry["findings"].append({"id": "R1", "severity": "error",
                                  "msg": "未知配方 %r（plant_recipe.py --list 看全部）" % recipe})
        return entry
    if slug in ctx["seen"]:
        entry["findings"].append({"id": "R11", "severity": "error", "msg": "slug 与本批已编译条目重名"})
    ctx["seen"].add(slug)
    target = os.path.join(PRESET_DIR, slug + ".json")
    entry["_target"] = target
    if os.path.exists(target) and not ctx["force"]:
        # dry-run 不写盘 ⇒ 同名只是提示；真实编译必须 --force 才覆盖（slug 唯一性）
        entry["findings"].append(
            {"id": "R11", "severity": "warn" if ctx["dry_run"] else "error",
             "msg": "slug 已被 presets/%s.json 占用（%s）"
                    % (slug, "dry-run 不写盘" if ctx["dry_run"] else "--force 覆盖")})

    try:
        p, overrides = compile_preset(creature, ctx)
    except SystemExit:
        raise
    except Exception as e:
        entry["findings"].append({"id": "R1", "severity": "error", "msg": "编译失败：%s" % e})
        return entry
    entry["_preset"] = p
    entry["_flat"] = flatten_preset(p)
    entry["_sigkeys"] = [k for k in (creature.get("signature") or {})]
    ctx.setdefault("explicit_keys", {})[slug] = set(overrides)
    # 参数覆盖率（用户 2026-11-29：不能只填那 20 个键）
    _cov = {}
    for _k in overrides:
        _sec = _k.split(".", 1)[0] if "." in _k else "(top)"
        _cov[_sec] = _cov.get(_sec, 0) + 1
    entry["coverage"] = _cov
    entry["coverage_total"] = len(overrides)
    if len(overrides) < 60:
        entry["findings"].append({"id": "R16", "severity": "warn",
            "msg": "只填了 %d 个参数（<60）⇒ 大概率是复制同一小撮键，器官/叶脉/茎棱没动" % len(overrides)})
    entry["_sigvec"] = build_sig_vector(creature.get("signature") or {}, ctx)
    entry["compiled_keys"] = sum(len(v) for v in p.values() if isinstance(v, dict))
    entry["forge"] = p.get("_forge")

    entry["findings"] += rules_engine(p, creature, overrides, ctx)
    sig_rows, metrics = signature_engine(p, creature, ctx)
    entry["findings"] += sig_rows
    entry["metrics"].update(metrics)
    return entry


def finalize_one(entry, ctx):
    """第二遍：schema 闸 → R6（含基线降级）→ 落盘 → 三闸（含基线降级）。"""
    if not entry.get("_preset"):
        entry["reason"] = "编译未完成"
        return entry
    p, slug, target = entry["_preset"], entry["slug"], entry["_target"]
    if not any(f["severity"] == "error" for f in entry["findings"]):
        entry["findings"] += run_schema_gate(p)
    if not any(f["severity"] == "error" for f in entry["findings"]):
        entry["findings"] += run_conflict(p, ctx["_creatures"][slug], slug, ctx)

    errors = [f for f in entry["findings"] if f["severity"] == "error"]
    if errors:
        entry["reason"] = "规则不过（%d 条 error）⇒ 不落盘、不跑闸" % len(errors)
        return entry
    if ctx["dry_run"]:
        entry["ok"] = True
        entry["reason"] = "dry-run：规则通过，未落盘、未跑闸"
        return entry

    tmp = target + ".tmp"           # 先 tmp 再 replace（坏 preset 不进仓库）
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(_dump(p))
    os.replace(tmp, target)
    entry["files"].append(os.path.relpath(target, ROOT))

    if ctx["no_gates"]:
        entry["ok"] = True
        entry["reason"] = "--no-gates：规则通过，闸未跑"
        return entry

    entry["gates"] = run_gates(slug)
    base_tokens = {}
    if ctx["rules"].get("baseline_red"):
        base_tokens = baseline_for(entry["recipe"], ctx, with_gates=True).get("tokens") or {}
    gate_errors = 0
    for name, g in entry["gates"].items():
        if g.get("ok"):
            continue
        new = sorted(set(g.get("tokens") or []) - set(base_tokens.get(name) or []))
        if not new:
            entry["findings"].append({
                "id": "GATE-%s" % name, "severity": "warn", "baseline": True,
                "msg": "%s 红，但与配方骨架基线同款（配方债，不计造物）：%s"
                       % (name, "; ".join((g.get("tokens") or [])[:3]))})
        elif name == "plant_check" and new and all(t.startswith("conflict:") for t in new) \
                and not any(any(x in t for x in ("C06", "C31", "C32", "C33")) for t in new):
            # 造物不是还原植物：C 类植物学冲突只判建议，不阻断；结构性冲突（C06 倒锥 /
            # C31 轴比茎粗 / C32 接缝 / C33 区间重叠）仍阻断，因为几何会破。
            entry["findings"].append({
                "id": "GATE-%s" % name, "severity": "warn",
                "msg": "%s 只剩植物学冲突（造物可保留）：%s" % (name, "; ".join(new[:4]))})
        else:
            gate_errors += 1
            entry["findings"].append({
                "id": "GATE-%s" % name, "severity": "error",
                "msg": "%s 红（新增 %d 项）：%s" % (name, len(new), "; ".join(new[:4]))})
    bad = [k for k, g in entry["gates"].items() if not g.get("ok") and
           any(f["id"] == "GATE-%s" % k and f["severity"] == "error" for f in entry["findings"])]
    entry["ok"] = not bad
    entry["reason"] = "三闸通过（或仅配方基线债）" if not bad else "闸不过：%s" % ", ".join(bad)
    return entry


# ────────────────────────────────────────────────────────────── main
def _public(entry):
    """报告用视图：去掉内部字段（下划线开头）。"""
    return {k: v for k, v in entry.items() if not k.startswith("_")}


def _fmt_pct(v):
    return "  —  " if v is None else "%.2f" % v


def _print_table(rows):
    rows = sorted(rows, key=lambda r: (-sum(1 for f in r["findings"] if f["severity"] == "error"),
                                       -sum(1 for f in r["findings"] if f["severity"] == "warn"),
                                       r["slug"]))
    hdr = "%-22s %-20s %3s %3s %9s %9s %7s %8s %8s %-5s %s" % (
        "SLUG", "RECIPE", "E", "W", "CHECK", "PRECHECK", "MEASURE", "非默认率", "骨架距离", "OK", "STUDIO")
    print(hdr)
    print("-" * 152)
    for r in rows:
        e = sum(1 for f in r["findings"] if f["severity"] == "error")
        w = sum(1 for f in r["findings"] if f["severity"] == "warn")
        g = [(r["gates"].get(k) or {}).get("exit") for k in ("plant_check", "precheck", "measure")]
        m = r.get("metrics") or {}
        print("%-22s %-20s %3d %3d %9s %9s %7s %8s %8s %-5s %s"
              % (r["slug"][:22], str(r["recipe"])[:20], e, w,
                 "skip" if g[0] is None else g[0], "skip" if g[1] is None else g[1],
                 "skip" if g[2] is None else g[2],
                 _fmt_pct(m.get("non_default_rate")), _fmt_pct(m.get("skeleton_distance")),
                 "✓" if r["ok"] else "✗", r["studio_url"]))
        for f in r["findings"][:6]:
            tag = " (baseline)" if f.get("baseline") else ""
            print("    %-9s %-5s %s%s" % (f["id"], f["severity"], f["msg"][:150], tag))
    nok = sum(1 for r in rows if r["ok"])
    print("-" * 152)
    print("通过 %d / %d" % (nok, len(rows)))


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=True, description="造物编译器：brief → preset + 签名层 + 三闸 + studio 深链")
    ap.add_argument("brief", nargs="?", help="brief JSON（单条或 {batch,creatures:[...]}）")
    ap.add_argument("--batch-brief", dest="batch_brief", help="等价的批量 brief 路径")
    ap.add_argument("--dry-run", action="store_true", help="只编译校验，不落盘、不跑闸")
    ap.add_argument("--force", action="store_true", help="覆盖已存在的 presets/<slug>.json")
    ap.add_argument("--no-gates", action="store_true", help="跳过 plant_check / plant_precheck / plant_measure 子进程")
    ap.add_argument("--json", action="store_true", help="stdout 打 JSON 报告（不打印表格）")
    ap.add_argument("--contract", default=DEFAULT_CONTRACT, help="参数契约路径")
    ap.add_argument("--rules", default=DEFAULT_RULES, help="规则表路径")
    ap.add_argument("--out-report", help="报告路径（默认 presets/_forge/<batch>.report.json）")
    a = ap.parse_args(argv)
    brief_path = a.brief or a.batch_brief
    if not brief_path:
        ap.print_help()
        return 2
    if not os.path.exists(brief_path):
        _die("brief 不存在：%s" % brief_path)

    contract = load_contract(a.contract)
    rules = load_rules(a.rules)
    doc = _read_json(brief_path, "brief")
    batch, creatures = normalize_briefs(doc, brief_path)

    _tops, _top_known = _schema_top()
    stats = contract["raw"].get("stats") or {}
    ctx = {"batch": batch, "rules": rules, "contract": contract, "schema": _schema_index(),
           "schema_top": _tops, "schema_top_known": _top_known,
           "force": a.force, "dry_run": a.dry_run, "no_gates": a.no_gates,
           "brief_path": brief_path, "seen": set(), "warnings": [],
           "conflict_keys": load_conflict_keys(),
           "dead_known_gap": set(stats.get("dead_known_gap") or []),
           "dead_without_gap": set(stats.get("dead_without_gap") or []),
           "baseline": {}, "baseline_seed": 20260101, "batch_min_distance": None,
           "duplicate_pairs": [], "pairwise": [], "_creatures": {}}

    rows = []
    for c in creatures:                      # ① 编译 + 规则 R1–R14
        r = evaluate_one(c, ctx)
        ctx["_creatures"][r["slug"]] = c
        rows.append(r)
    apply_diversity(rows, ctx)               # ② R15 批内多样性（要全批向量）
    for r in rows:                           # ③ schema / R6 / 落盘 / 三闸
        finalize_one(r, ctx)
    for r in rows:                           # ④ 计数（集成方直接读）
        r["counts"] = {"error": sum(1 for f in r["findings"] if f["severity"] == "error"),
                       "warn": sum(1 for f in r["findings"] if f["severity"] == "warn")}

    report = {
        "tool": "creature_forge", "version": 2,
        "rules_version": rules.get("version"), "contract_version": contract.get("version"),
        "contract_short_sha": contract["sha"],
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "batch": batch, "brief": os.path.abspath(brief_path),
        "dry_run": a.dry_run, "no_gates": a.no_gates, "warnings": ctx["warnings"],
        "forge_shape": {
            "on_disk": "_forge 是一个**单元素列表**：[{batch, slug, concept, seed, generated_at, "
                       "rules_version, signature_intent, signature, source, schema_note}]",
            "why": "preset_schema_check 把每个 dict 型顶层键当器官分区，dict 直写会被逐键报未知键"
                   "（实测 6 项），包成 list 才能过 plant_check ② 合法性闸",
            "read": "p['_forge'][0] if isinstance(p.get('_forge'), list) else p.get('_forge')",
        },
        "stats": {"total": len(rows),
                  "ok": sum(1 for r in rows if r["ok"]),
                  "ok_total": "%d/%d" % (sum(1 for r in rows if r["ok"]), len(rows)),
                  "fail": sum(1 for r in rows if not r["ok"]),
                  "errors": sum(1 for r in rows for f in r["findings"] if f["severity"] == "error"),
                  "warns": sum(1 for r in rows for f in r["findings"] if f["severity"] == "warn"),
                  "batch_min_distance": ctx["batch_min_distance"],
                  "pairwise_distances": ctx.get("pairwise") or [],
                  "duplicate_pairs": ctx["duplicate_pairs"]},
        "creatures": [_public(r) for r in rows],
    }
    if not a.dry_run:
        os.makedirs(FORGE_DIR, exist_ok=True)
        rp = a.out_report or os.path.join(FORGE_DIR, batch + ".report.json")
        os.makedirs(os.path.dirname(os.path.abspath(rp)), exist_ok=True)
        rel = os.path.relpath(rp, ROOT)
        for r in rows:                       # 报告路径要在写盘**之前**进报告（否则自述缺失）
            r["files"].append(rel)
        report["creatures"] = [_public(r) for r in rows]
        report["files"] = {"report": rel}
        with open(rp, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
            f.write("\n")

    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_table(rows)
        if not a.dry_run:
            print("报告 → %s" % report["files"]["report"])
    return 0 if all(r["ok"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
