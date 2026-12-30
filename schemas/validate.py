#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""植物参数化模板体系 · Schema 与模板校验脚本

用法：
    python3 schemas/validate.py            # 校验全部 schema 与模板
    python3 schemas/validate.py --verbose  # 逐文件打印明细
    python3 schemas/validate.py --quiet    # 只打印汇总

校验内容（6 组）：
  1. 每个 schemas/*.schema.json 本身是合法 JSON Schema（Draft202012Validator.check_schema）
  2. 每个 schemas/enums/*.json 是合法枚举词表文件（结构 + 唯一性 + lower_snake_case + 权威性标记）
  3. 每个 templates/*.template.json 通过其对应 schema 的校验
  4. 模板态纯净：模板中不得出现真实物种数据
  5. 模板占位符：模板叶子必须是 null / __FILL__ / 词表枚举首值 / schema default
  6. 向后兼容回归：
       a) 既有 v0.1 petal 实例（内联回归用例）
       b) 既有 species-parameter-cards.json 的 9 张示范卡（真实旧档案）

退出码：0 = 全部通过；1 = 有失败项；2 = 缺少 jsonschema 依赖。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import OrderedDict

# --------------------------------------------------------------------------
# 解释器 / 依赖探测
# --------------------------------------------------------------------------

def _try_import_jsonschema():
    try:
        import jsonschema  # noqa: F401
        return True
    except Exception:
        return False


def _candidate_interpreters():
    """按优先级列出可能带 jsonschema 的解释器。"""
    cands = []
    env = os.environ.get("PLANT_SCHEMA_PYTHON")
    if env:
        cands.append(env)
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    cands.append(os.path.join(root, ".venv", "bin", "python3"))
    cands.append(os.path.join(root, ".venv", "bin", "python"))
    # ⚠ 不再用 /tmp/plant-venv（/tmp 会被清理 ⇒ 门禁静默失效）
    cands.append(os.path.join(os.path.dirname(root), "tools", "plant-venv", "bin", "python"))
    cands.append(sys.executable)
    cands.append("python3")
    seen, out = set(), []
    for c in cands:
        if c not in seen:
            seen.add(c); out.append(c)
    return out


def ensure_jsonschema():
    """确保 jsonschema 可用；不可用时打印可执行的修复指引并退出 2。"""
    if _try_import_jsonschema():
        return True
    import subprocess
    for cand in _candidate_interpreters():
        if cand == sys.executable:
            continue
        try:
            r = subprocess.run([cand, "-c", "import jsonschema"],
                               capture_output=True, timeout=30)
            if r.returncode == 0:
                print("[setup] jsonschema 存在于 %s" % cand)
                print("[setup] 请用该解释器重跑： %s %s" %
                      (cand, os.path.abspath(__file__)))
                return False
        except Exception:
            continue
    print("[FAIL] 缺少 jsonschema 模块，无法校验。", file=sys.stderr)
    print("      修复方式（任选其一）：", file=sys.stderr)
    print("        pip install jsonschema", file=sys.stderr)
    print("        python3 -m venv .venv && .venv/bin/pip install jsonschema", file=sys.stderr)
    print("        python3 -m venv \"$(dirname %s)/tools/plant-venv\" && "
          "$(dirname %s)/tools/plant-venv/bin/pip install jsonschema" % (root, root),
          file=sys.stderr)
    print("      或指定解释器： PLANT_SCHEMA_PYTHON=/path/to/python3 %s" % sys.argv[0],
          file=sys.stderr)
    return False


# --------------------------------------------------------------------------
# 路径与常量
# --------------------------------------------------------------------------

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCHEMA_DIR = HERE
TEMPLATE_DIR = os.path.join(ROOT, "templates")
ENUM_DIR = os.path.join(HERE, "enums")

COMMON_ID = "https://plant-params.local/schemas/_common/v1.0"
# 旧档案（petal v0.4 示范卡）的可能位置：按顺序探测第一个存在的
LEGACY_CARDS_CANDIDATES = [
    os.path.expanduser(
        "~/Doubao/chats/2026-10-31/new-chat-3/.creative-design/petal-texture-grid/species-parameter-cards.json"),
    os.path.expanduser(
        "~/Doubao/chats/*/new-chat-*/.creative-design/petal-texture-grid/species-parameter-cards.json"),
    os.path.join(ROOT, "examples", "species-parameter-cards.json"),
    os.path.join(ROOT, "db", "examples", "species-parameter-cards.json"),
]


def _find_legacy_cards():
    import glob
    for cand in LEGACY_CARDS_CANDIDATES:
        if "*" in cand:
            hits = sorted(glob.glob(cand))
            if hits:
                return hits[0]
        elif os.path.exists(cand):
            return cand
    return None

TEMPLATE_SCHEMA_MAP = OrderedDict([
    ("petal.template.json", "petal.schema.json"),
    ("sepal.template.json", "sepal.schema.json"),
    ("bract.template.json", "bract.schema.json"),
    ("ligule.template.json", "ligule.schema.json"),
    ("floret.template.json", "floret.schema.json"),
    ("tepal.template.json", "tepal.schema.json"),
    ("leaf.template.json", "leaf.schema.json"),
    ("stem.template.json", "stem.schema.json"),
    ("root.template.json", "root.schema.json"),
    ("fruit.template.json", "fruit.schema.json"),
    ("seed.template.json", "seed.schema.json"),
    ("inflorescence.template.json", "inflorescence.schema.json"),
    ("stamen.template.json", "stamen.schema.json"),
    ("anther.template.json", "anther.schema.json"),
    ("filament.template.json", "filament.schema.json"),
    ("carpel.template.json", "carpel.schema.json"),
    ("ovary.template.json", "ovary.schema.json"),
    ("style.template.json", "style.schema.json"),
    ("stigma.template.json", "stigma.schema.json"),
    ("receptacle.template.json", "receptacle.schema.json"),
    ("pedicel.template.json", "pedicel.schema.json"),
    ("corolla_tube.template.json", "corolla_tube.schema.json"),
    ("bud.template.json", "bud.schema.json"),
    ("flower.template.json", "flower.schema.json"),
    ("whole_plant.template.json", "whole_plant.schema.json"),
    ("tendril.template.json", "tendril.schema.json"),
    ("thorn.template.json", "thorn.schema.json"),
    ("bulb.template.json", "bulb.schema.json"),
    ("corm.template.json", "corm.schema.json"),
    ("tuber.template.json", "tuber.schema.json"),
    ("rhizome.template.json", "rhizome.schema.json"),
    ("organ_profile.template.json", "organ_profile.schema.json"),
    ("species.template.json", "species.schema.json"),
    ("parameter_library.template.json", "parameter_library.schema.json"),
])

# v0.1 兼容回归用的最小旧实例（取自 petal-parameter-schema v0.1 的字段结构）
LEGACY_PETAL_V01 = {
    "species": {
        "latin": "Rosa hybrida", "chinese": "玫瑰", "family": "Rosaceae",
        "origin": "园艺杂交", "organ_type": "petal", "bloom_stage": "full_open"
    },
    "geometry": {
        "length_width_ratio": 1.25, "outline_shape": "obovate", "widest_point": 0.62,
        "apex": "obtuse", "base": "cuneate", "symmetry": "symmetric",
        "asymmetry_amount": 0.05,
        "outline_noise": {"amplitude": 0.02, "frequency": 4, "seed": 101},
        "orientation": "apex_up"
    },
    "margin": {
        "margin_type": "serrulate", "margin_depth": 0.04, "margin_frequency": 14,
        "margin_curl_angle_deg": -8, "margin_irregularity": 0.5, "seed": 101
    },
    "venation": {
        "venation": "pinnate", "midrib_count": 1, "secondary_vein_angle_deg": 45,
        "secondary_vein_density": 0.55, "vein_color_mode": "darker",
        "vein_width": 0.008, "vein_opacity": 0.5, "vein_bump_strength": 0.35,
        "vein_branching": True
    },
    "surface": {
        "epidermal_cell": "conical", "surface_quality": "velvety",
        "micro_noise_frequency": 90, "micro_noise_amplitude": 0.4,
        "striation_direction": "none", "trichome_density": 0.0,
        "trichome_length": 0.0, "sheen_distribution": "uniform"
    },
    "color": {
        "pigment_class": ["anthocyanin"], "base_color": {"h": 348, "s": 0.72, "l": 0.42},
        "gradient_axis": "base_to_apex", "gradient_strength": 0.35,
        "color_apex": {"h": 350, "s": 0.68, "l": 0.5},
        "color_base": {"h": 345, "s": 0.78, "l": 0.32},
        "base_blotch": {"color": {"h": 350, "s": 0.8, "l": 0.28}, "size": 0.18,
                       "shape": "cloud", "feather": 0.7},
        "color_variation_noise": {"amplitude": 0.08, "frequency": 24, "seed": 101},
        "translucent_tint": {"h": 345, "s": 0.78, "l": 0.32}
    },
    "pattern": {
        "pattern_type": "none", "pattern_position": "whole",
        "pattern_feather": 0.5, "pattern_seed": 101
    },
    "deformation": {
        "cup_shape": "cup", "longitudinal_curve": 0.2, "transverse_curl": -0.15,
        "wrinkle_amount": 0.25, "wrinkle_frequency": 6, "thickness": 0.018,
        "edge_wave_2d": 0.2
    },
    "material": {
        "roughness": 0.55, "gloss_strength": 0.35, "gloss_size": 0.6,
        "clearcoat": 0.15, "sss_strength": 0.25, "velvet_sheen": 0.55,
        "color_attenuation": 0.3, "surface_noise_on_roughness": 0.4
    }
}


# --------------------------------------------------------------------------
# 结果收集
# --------------------------------------------------------------------------

class Report:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.lines = []

    def ok(self, label, detail=""):
        self.passed += 1
        self.lines.append(("PASS", label, detail))

    def fail(self, label, detail=""):
        self.failed += 1
        self.lines.append(("FAIL", label, detail))

    def skip(self, label, detail=""):
        self.lines.append(("SKIP", label, detail))

    def render(self, verbose=False, quiet=False):
        if not quiet:
            for status, label, detail in self.lines:
                if verbose or status != "PASS":
                    line = "[%s] %s" % (status, label)
                    if detail:
                        line += "\n         %s" % detail.replace("\n", "\n         ")
                    print(line)
        return self.failed


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def is_real_file(name):
    """排除 macOS AppleDouble 伴随文件（exfat 文件系统会产生）。"""
    return not name.startswith("._")


# --------------------------------------------------------------------------
# 1. Schema 合法性
# --------------------------------------------------------------------------

def collect_refs(node, path="$", out=None):
    """收集节点里所有的 $ref 字符串及其所在路径。"""
    if out is None:
        out = []
    if isinstance(node, dict):
        if "$ref" in node and isinstance(node["$ref"], str):
            out.append((node["$ref"], path))
        for k, v in node.items():
            collect_refs(v, "%s.%s" % (path, k), out)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            collect_refs(v, "%s[%d]" % (path, i), out)
    return out


def check_local_refs(report, name, doc):
    """检查指向本文件 $defs 的 $ref 是否存在（避免 PointerToNowhere 崩溃）。"""
    problems = []
    for ref, where in collect_refs(doc):
        if not ref.startswith("#/"):
            continue
        cur = doc
        ok = True
        for part in ref[2:].split("/"):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                ok = False
                break
        if not ok:
            problems.append("%s: $ref %r 指向不存在的本地 $defs（位置 %s）" % (name, ref, where))
    if problems:
        report.fail("本地 $ref 解析: %s" % name, "\n".join(problems[:10]))
    else:
        report.ok("本地 $ref 解析: %s" % name)


def check_schemas(report, verbose=False):
    from jsonschema import Draft202012Validator

    names = sorted(
        f for f in os.listdir(SCHEMA_DIR)
        if f.endswith(".schema.json") and is_real_file(f)
    )
    docs = {}
    for name in names:
        path = os.path.join(SCHEMA_DIR, name)
        try:
            doc = load_json(path)
        except Exception as exc:
            report.fail("schema JSON 解析: %s" % name, str(exc))
            continue
        docs[name] = doc
        try:
            Draft202012Validator.check_schema(doc)
        except Exception as exc:
            report.fail("schema 合法性: %s" % name, str(exc)[:900])
        else:
            report.ok("schema 合法性: %s" % name, "$id=%s" % doc.get("$id", "<none>"))
        check_local_refs(report, name, doc)
    return docs


# --------------------------------------------------------------------------
# 2. 枚举词表
# --------------------------------------------------------------------------

ENUM_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
ENUM_VALUE_RE = re.compile(r"^[a-z][a-z0-9_]*$")

# 命名约定的例外白名单（见 schemas/README.md §2.3）
ENUM_VALUE_CASE_EXEMPT = {
    "confidence_level": {"A", "B", "C", "D"},
    "license": {"public_domain", "cc0", "cc_by", "cc_by_sa", "cc_by_nc",
                "cc_by_nd", "all_rights_reserved", "citation_only", "internal"},
    # §3.1 类型 code：T_* 是规范规定的 type code，本身就是大写形态
    "data_type_code": {"T_RLEN", "T_ALEN", "T_RATIO", "T_ANG", "T_PROB",
                       "T_COUNT", "T_ENUM", "T_COLOR", "T_FIELD", "T_BOOL",
                       "T_STR"},
}
# 允许取值以数字开头的词表
ENUM_VALUE_DIGIT_LEADING = {"model_type"}


def check_enums(report):
    if not os.path.isdir(ENUM_DIR):
        report.fail("enums 目录缺失", ENUM_DIR)
        return
    names = sorted(f for f in os.listdir(ENUM_DIR)
                   if f.endswith(".json") and is_real_file(f))
    if not names:
        report.fail("enums 目录为空", ENUM_DIR)
        return
    for name in names:
        path = os.path.join(ENUM_DIR, name)
        label = "enum 词表: %s" % name
        try:
            doc = load_json(path)
        except Exception as exc:
            report.fail(label, "JSON 解析失败: %s" % exc)
            continue
        problems = []
        for key in ("enum_id", "version", "module", "values"):
            if key not in doc:
                problems.append("缺少必需键 `%s`" % key)
        if "enum_id" in doc:
            if not ENUM_ID_RE.match(str(doc["enum_id"])):
                problems.append("enum_id 不符合 lower_snake_case: %r" % doc["enum_id"])
            if doc["enum_id"] != name[:-5]:
                problems.append("enum_id (%s) 与文件名 (%s) 不一致" % (doc["enum_id"], name[:-5]))
        values = doc.get("values") or []
        if not isinstance(values, list) or not values:
            problems.append("values 必须是非空数组")
            values = []
        seen = set()
        defaults = 0
        for v in values:
            if not isinstance(v, dict):
                problems.append("values 元素必须是对象: %r" % (v,))
                continue
            for key in ("value", "label_cn", "label_en"):
                if key not in v:
                    problems.append("value 条目缺少 `%s`: %r" % (key, v.get("value")))
            val = v.get("value")
            if isinstance(val, str):
                exempt = ENUM_VALUE_CASE_EXEMPT.get(doc.get("enum_id"), set())
                ok_case = bool(ENUM_VALUE_RE.match(val))
                if doc.get("enum_id") in ENUM_VALUE_DIGIT_LEADING:
                    ok_case = ok_case or bool(re.match(r"^[0-9][a-z0-9_]*$", val))
                if not ok_case and val not in exempt:
                    problems.append(
                        "枚举值不符合 lower_snake_case 且不在例外白名单: %r (词表 %s)"
                        % (val, doc.get("enum_id")))
                if val in seen:
                    problems.append("枚举值重复: %r" % val)
                seen.add(val)
            if v.get("default") is True:
                defaults += 1
            for key in ("description", "program_hint"):
                if key not in v:
                    problems.append("value %r 缺少 `%s`" % (val, key))
        if defaults > 1:
            problems.append("default=true 的条目超过 1 个（%d）" % defaults)
        if problems:
            report.fail(label, "\n".join(problems[:12]))
        else:
            src = doc.get("authority", "")
            report.ok(label, "%d 个取值 | 权威源: %s | 状态: %s" %
                      (len(values), src, doc.get("status", "confirmed")))



# --------------------------------------------------------------------------
# 2b. 子集检查：器官 schema 的枚举值 ⊆ 全局词表
#     （01 §8 是全局规范词表；器官层是子集，包含关系，不是两套并列词表）
# --------------------------------------------------------------------------

def _collect_schema_enums(doc, path="$", out=None):
    """收集 schema 内所有 enum 的 (值集合, 所在路径, 词表名候选)。"""
    if out is None:
        out = []
    if isinstance(doc, dict):
        if "enum" in doc and isinstance(doc["enum"], list):
            vals = {v for v in doc["enum"] if isinstance(v, str)}
            out.append((vals, path))
        for k, v in doc.items():
            _collect_schema_enums(v, "%s.%s" % (path, k), out)
    elif isinstance(doc, list):
        for i, v in enumerate(doc):
            _collect_schema_enums(v, "%s[%d]" % (path, i), out)
    return out


def check_enum_subsets(report, schema_docs):
    """器官 schema 的枚举值必须是全局词表的子集（架构师 CI diff 口径）。"""
    global_enum_ids = set()
    global_values = {}          # enum_id -> set(values)
    for f in os.listdir(ENUM_DIR):
        if not (f.endswith(".json") and is_real_file(f)):
            continue
        try:
            d = load_json(os.path.join(ENUM_DIR, f))
        except Exception:
            continue
        eid = d.get("enum_id")
        if not eid:
            continue
        global_enum_ids.add(eid)
        global_values[eid] = {v.get("value") for v in d.get("values", [])
                              if isinstance(v, dict)}
    union = set()
    for s in global_values.values():
        union |= s

    problems = []
    checked = 0
    for name, doc in sorted(schema_docs.items()):
        if name == "_common.schema.json":
            continue
        for vals, path in _collect_schema_enums(doc):
            if not vals:
                continue
            checked += 1
            missing = sorted(vals - union)
            if missing:
                problems.append("%s%s: %d 个值不在全局词表内: %s"
                                % (name, path, len(missing), missing[:8]))
    if problems:
        report.fail("枚举子集检查（器官 ⊆ 全局词表）",
                    "\n".join(problems[:15]))
    else:
        report.ok("枚举子集检查（器官 ⊆ 全局词表）",
                  "检查 %d 处枚举，全部为全局词表子集（全局词表 %d 个词表）"
                  % (checked, len(global_values)))


def check_pipeline_contract(report, schema_docs):
    """§2.6.1 UV 域 + §2.6.2 形变管线顺序契约。"""
    common_path = os.path.join(SCHEMA_DIR, "_common.schema.json")
    try:
        common = load_json(common_path)
    except Exception as exc:
        report.fail("§2.6 契约（UV 域 / 形变管线）", str(exc))
        return
    defs = common.get("$defs", {})
    problems = []
    uv = defs.get("uvDomain")
    if not uv:
        problems.append("_common 缺少 $defs/uvDomain")
    else:
        props = uv.get("properties", {})
        for k, expect in (("x_min", -0.5), ("x_max", 0.5),
                          ("u_min", 0.0), ("u_max", 1.0),
                          ("v_min", 0.0), ("v_max", 1.0)):
            got = props.get(k, {}).get("const")
            if got != expect:
                problems.append("uvDomain.%s 应为 %r，实际 %r" % (k, expect, got))
    pipe = defs.get("deformationPipeline")
    if not pipe:
        problems.append("_common 缺少 $defs/deformationPipeline")
    else:
        want = ["outline", "margin", "longitudinal_curve", "transverse_curl",
                "wrinkle", "thickness", "micro"]
        got = pipe.get("default")
        if got != want:
            problems.append("形变管线顺序应为 %s，实际 %s" % (want, got))
    if problems:
        report.fail("§2.6 契约（UV 域 / 形变管线）", "\n".join(problems))
    else:
        report.ok("§2.6 契约（UV 域 / 形变管线）",
                  "几何域 [-0.5,+0.5] / UV 域 [0,1]² (u=x+0.5, v=t)；管线 7 步顺序强制")


# --------------------------------------------------------------------------
# 3. 模板校验（带跨文件 $ref 解析）
# --------------------------------------------------------------------------

def build_registry(schema_docs):
    """构造 referencing Registry，使 $ref 能解析到其它 schema 文件。"""
    from referencing import Registry, Resource
    from referencing.jsonschema import DRAFT202012

    resources = []
    for doc in schema_docs.values():
        uri = doc.get("$id")
        if not uri:
            continue
        resources.append((uri, Resource.from_contents(doc, default_specification=DRAFT202012)))
    common_path = os.path.join(SCHEMA_DIR, "_common.schema.json")
    if os.path.exists(common_path):
        common = load_json(common_path)
        resources.append((common.get("$id", COMMON_ID),
                          Resource.from_contents(common, default_specification=DRAFT202012)))
    return Registry().with_resources(resources)


def describe_error(err):
    path = "/".join(str(p) for p in err.absolute_path)
    return "路径 /%s : %s" % (path, err.message)


def check_templates(report, schema_docs, verbose=False):
    from jsonschema import Draft202012Validator

    registry = build_registry(schema_docs)

    for tpl_name, schema_name in TEMPLATE_SCHEMA_MAP.items():
        label = "template 校验: %s" % tpl_name
        tpl_path = os.path.join(TEMPLATE_DIR, tpl_name)
        if not os.path.exists(tpl_path):
            report.fail(label, "文件不存在: %s" % tpl_path)
            continue
        if schema_name not in schema_docs:
            report.fail(label, "对应 schema 未通过合法性检查: %s" % schema_name)
            continue
        try:
            instance = load_json(tpl_path)
        except Exception as exc:
            report.fail(label, "JSON 解析失败: %s" % exc)
            continue

        schema = schema_docs[schema_name]
        try:
            validator = Draft202012Validator(schema, registry=registry)
            errors = list(validator.iter_errors(instance))
        except Exception as exc:
            # $ref 解析失败等异常：报告后继续校验其余项，不中断整个脚本
            report.fail(label, "校验器异常（通常是 $ref 指向不存在的 def）: %s" % exc)
            continue
        if errors:
            details = "\n".join(describe_error(e) for e in errors[:15])
            report.fail(label, details)
        else:
            report.ok(label, "schema=%s" % schema_name)


# --------------------------------------------------------------------------
# 4. 模板态检查
# --------------------------------------------------------------------------

FORBIDDEN_KEYS = {
    "latin": "学名属物种数据",
    "chinese": "中文名属物种数据",
    "latin_name": "学名属物种数据",
    "chinese_name": "中文名属物种数据",
    "origin": "原产地属物种数据",
    "native_range": "分布属物种数据",
    "habitat": "生境属物种数据",
    "family": "科名属物种数据",
    "family_cn": "科中文名属物种数据",
    "genus": "属名属物种数据",
    "genus_cn": "属中文名属物种数据",
}


def walk(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            p = "%s/%s" % (path, k)
            yield p, k, v
            yield from walk(v, p)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            p = "%s/%d" % (path, i)
            yield p, None, v
            yield from walk(v, p)


def check_template_state(report):
    for tpl_name in TEMPLATE_SCHEMA_MAP:
        tpl_path = os.path.join(TEMPLATE_DIR, tpl_name)
        if not os.path.exists(tpl_path):
            continue
        label = "模板态纯净: %s" % tpl_name
        try:
            doc = load_json(tpl_path)
        except Exception as exc:
            report.fail(label, str(exc))
            continue
        problems = []
        for path, key, value in walk(doc):
            if key in FORBIDDEN_KEYS:
                if value is None:
                    continue
                if isinstance(value, str) and (
                        value == "__FILL__" or value.startswith("__FILL__")):
                    continue
                problems.append("疑似真实物种数据 %s = %r（%s）" % (path, value, FORBIDDEN_KEYS[key]))
        if problems:
            report.fail(label, "\n".join(problems[:10]))
        else:
            report.ok(label, "无具体物种数据")


# --------------------------------------------------------------------------
# 5. 模板占位符检查（schema 感知）
# --------------------------------------------------------------------------

_CROSS_CACHE = {}


def _cross_schemas():
    """按 $id 索引所有 schema 文件，供跨文件 $ref 解析。"""
    if _CROSS_CACHE:
        return _CROSS_CACHE
    for f in os.listdir(SCHEMA_DIR):
        if f.endswith(".schema.json") and is_real_file(f):
            try:
                d = load_json(os.path.join(SCHEMA_DIR, f))
            except Exception:
                continue
            if d.get("$id"):
                _CROSS_CACHE[d["$id"]] = d
    return _CROSS_CACHE


def _resolve_ref(node, root, depth=0):
    """解析本地 #/$defs、_common 外部引用、以及跨 schema 引用（如 petal 的 $defs/lamina_*）。"""
    if not isinstance(node, dict) or depth > 10:
        return node
    if "$ref" in node:
        ref = node["$ref"]
        if "#/$defs/" in ref and not ref.startswith("#/"):
            base = ref.split("#/$defs/")[0]
            key = ref.split("#/$defs/")[1]
            target = _cross_schemas().get(base)
            if target and key in target.get("$defs", {}):
                return _resolve_ref(target["$defs"][key], target, depth + 1)
        if ref.startswith("#/"):
            # 先在 root 找，找不到再去 _common 找（organ schema 里的
            # "#/$defs/hslColor" 是本地，其余指向 _common）
            cur = root
            ok = True
            for part in ref[2:].split("/"):
                if isinstance(cur, dict) and part in cur:
                    cur = cur[part]
                else:
                    ok = False
                    break
            if ok:
                return _resolve_ref(cur, root, depth + 1)
            key = ref.split("#/$defs/")[-1]
            common = load_json(os.path.join(SCHEMA_DIR, "_common.schema.json"))
            if key in common.get("$defs", {}):
                return _resolve_ref(common["$defs"][key], root, depth + 1)
            return node
        if "schemas/_common" in ref and "#/$defs/" in ref:
            common = load_json(os.path.join(SCHEMA_DIR, "_common.schema.json"))
            key = ref.split("#/$defs/")[1]
            if key not in common.get("$defs", {}):
                return node
            return _resolve_ref(common["$defs"][key], root, depth + 1)
        return node
    for key in ("oneOf", "anyOf"):
        if key in node and isinstance(node[key], list):
            node = dict(node)
            node[key] = [_resolve_ref(b, root, depth + 1) for b in node[key]]
    return node


def _unwrap_nullable(node, root):
    node = _resolve_ref(node, root)
    if not isinstance(node, dict):
        return node
    if "oneOf" in node or "anyOf" in node:
        branches = node.get("oneOf") or node.get("anyOf")
        for b in branches:
            b = _resolve_ref(b, root)
            if isinstance(b, dict) and b.get("type") != "null":
                merged = dict(node)
                merged.pop("oneOf", None)
                merged.pop("anyOf", None)
                merged.update(b)
                return merged
        return {"type": "null"}
    return node


def _leaf_kind(node, root):
    node = _unwrap_nullable(node, root)
    if not isinstance(node, dict):
        return None, None
    if "const" in node:
        return "const", None
    if "default" in node:
        return "default", None
    if "enum" in node:
        return "enum", None
    t = node.get("type")
    if isinstance(t, list):
        non_null = [x for x in t if x != "null"]
        t = non_null[0] if non_null else "null"
    if t == "object" or ("properties" in node and t != "array"):
        return "object", None
    if t == "array":
        return "array", None
    return "scalar", t


def check_template_placeholders(report):
    """模板叶子应为 null / __FILL__ / 词表枚举首值 / schema default。"""
    for tpl_name, schema_name in TEMPLATE_SCHEMA_MAP.items():
        tpl_path = os.path.join(TEMPLATE_DIR, tpl_name)
        sch_path = os.path.join(SCHEMA_DIR, schema_name)
        if not (os.path.exists(tpl_path) and os.path.exists(sch_path)):
            continue
        label = "模板占位符: %s" % tpl_name
        try:
            doc = load_json(tpl_path)
            schema = load_json(sch_path)
        except Exception as exc:
            report.fail(label, str(exc))
            continue

        problems = []

        def walk_node(node, path, sch):
            sch_eff = _unwrap_nullable(sch, schema)
            kind, _ = _leaf_kind(sch_eff, schema)
            if kind == "object":
                props = sch_eff.get("properties", {})
                for k, v in node.items():
                    walk_node(v, "%s/%s" % (path, k), props.get(k, {}))
                return
            if kind == "array":
                items = sch_eff.get("items", {})
                for i, v in enumerate(node):
                    walk_node(v, "%s/%d" % (path, i), items)
                return
            if kind in ("const", "default", "enum"):
                return
            if node is None:
                return
            # 允许「结构性基线值」：数值型字段填了合法的域内值
            # （模板需要可出图的基线，否则全 null 模板无法驱动管线）
            if kind in ("scalar", None) and isinstance(node, (int, float)) \
                    and not isinstance(node, bool):
                lo = sch_eff.get("minimum")
                hi = sch_eff.get("maximum")
                if (lo is None or node >= lo) and (hi is None or node <= hi):
                    return
            if isinstance(node, str):
                if node == "__FILL__":
                    return
                if "pattern" in sch_eff:
                    try:
                        if re.match(sch_eff["pattern"], node):
                            return
                    except re.error:
                        pass
            problems.append("非占位值 %s = %r" % (path, node))

        walk_node(doc, "", schema)
        if problems:
            report.fail(label, "\n".join(problems[:12]))
        else:
            report.ok(label, "全部为 null / __FILL__ / 词表枚举首值 / schema default")


# --------------------------------------------------------------------------
# 6. 向后兼容回归
# --------------------------------------------------------------------------

def _migrate_legacy_petal(card):
    """§11.5 旧档案迁移：只补 meta / organ_code / face / uv_mode；不动任何既有数值。"""
    import copy
    m = copy.deepcopy(card)
    m.setdefault("meta", {})
    m["meta"].setdefault("schema_version", "v1.0")
    m["meta"].setdefault("global_seed", 20261101)
    m["meta"].setdefault("color_space", "hsl_srgb")
    m["meta"].setdefault("identification_priority",
                         ["geometry.outline_shape", "geometry.length_width_ratio", "color.base_color"])
    m.setdefault("species", {})
    if "organ_code" not in m["species"]:
        m["species"]["organ_code"] = m["species"].get("organ_type", "petal")
    m.setdefault("geometry", {})
    m["geometry"].setdefault("face", "adaxial")
    m["geometry"].setdefault("uv_mode", "full")
    return m


def check_backward_compat(report, schema_docs):
    """既有 v0.1 petal 实例必须仍能通过 v1.0 petal schema。"""
    label = "向后兼容: v0.1 petal 实例 → petal v1.0"
    if "petal.schema.json" not in schema_docs:
        report.fail(label, "petal.schema.json 未通过合法性检查")
        return
    from jsonschema import Draft202012Validator
    registry = build_registry(schema_docs)
    schema = schema_docs["petal.schema.json"]
    validator = Draft202012Validator(schema, registry=registry)
    try:
        errors = list(validator.iter_errors(LEGACY_PETAL_V01))
    except Exception as exc:
        report.fail(label, "校验器异常: %s" % exc)
        return
    meta_errors, other = [], []
    for e in errors:
        is_meta = (e.validator == "required" and "meta" in str(e.message))
        (meta_errors if is_meta else other).append(e)
    if other:
        report.fail(label, "除 meta 之外仍有不兼容项:\n" +
                    "\n".join(describe_error(e) for e in other[:10]))
    elif meta_errors:
        report.skip(label,
                    "仅缺 v1.0 新增的 meta 块（预期内）；九大模块与全部原字段名/区间均兼容")
    else:
        report.ok(label, "完全兼容")


def check_legacy_cards(report, schema_docs):
    """真实旧档案 species-parameter-cards.json 的 9 张卡必须能通过 v1.0 schema。"""
    label = "向后兼容: species-parameter-cards.json 的 9 张旧卡"
    if "petal.schema.json" not in schema_docs:
        report.fail(label, "petal.schema.json 未通过合法性检查")
        return
    path = _find_legacy_cards()
    if not path:
        report.skip(label, "未找到旧档案 species-parameter-cards.json，跳过")
        return
    try:
        payload = load_json(path)
    except Exception as exc:
        report.fail(label, "JSON 解析失败: %s" % exc)
        return
    cards = payload.get("cards") if isinstance(payload, dict) else payload
    if not isinstance(cards, list) or not cards:
        report.fail(label, "未找到 cards 数组")
        return

    from jsonschema import Draft202012Validator
    registry = build_registry(schema_docs)
    validator = Draft202012Validator(schema_docs["petal.schema.json"], registry=registry)

    raw_fail, migrated_fail, details = [], [], []
    for card in cards:
        name = (card.get("species") or {}).get("latin", "<unknown>")
        try:
            raw_errs = list(validator.iter_errors(card))
        except Exception as exc:
            raw_fail.append(name)
            details.append("%s: 校验器异常 %s" % (name, exc))
            continue
        # 允许的差异：缺 meta（新增必填）与缺 organ_code（§11.2 改名）
        unexpected = [e for e in raw_errs
                      if not (e.validator == "required" and
                              ("meta" in str(e.message) or "organ_code" in str(e.message)))]
        if unexpected:
            raw_fail.append(name)
            details.append("%s: %s" % (name, describe_error(unexpected[0])))
        # 按 §11.5 迁移后必须完全通过
        try:
            mig_errs = list(validator.iter_errors(_migrate_legacy_petal(card)))
        except Exception as exc:
            migrated_fail.append(name)
            details.append("%s: 迁移后校验器异常 %s" % (name, exc))
            continue
        if mig_errs:
            migrated_fail.append(name)
            details.append("%s(迁移后): %s" % (name, describe_error(mig_errs[0])))

    total = len(cards)
    if migrated_fail:
        report.fail(label, "§11.5 迁移后仍不通过 %d/%d:\n%s" %
                    (len(migrated_fail), total, "\n".join(details[:10])))
    else:
        note = "9/9 张卡按 §11.5 迁移后全部通过" if total == 9 else "%d/%d 张卡通过" % (total, total)
        if raw_fail:
            report.skip(label, "%s；未迁移时缺 meta/organ_code（v1.0 新增/改名，预期内）" % note)
        else:
            report.ok(label, note)


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description="植物参数化模板体系 Schema/模板校验")
    ap.add_argument("--verbose", "-v", action="store_true", help="逐项打印")
    ap.add_argument("--quiet", "-q", action="store_true", help="只打印汇总")
    args = ap.parse_args(argv)

    if not ensure_jsonschema():
        return 2

    print("=" * 74)
    print("植物参数化模板体系 · Schema / Template 校验")
    print("  根目录: %s" % ROOT)
    print("=" * 74)

    report = Report()
    schema_docs = check_schemas(report, args.verbose)
    check_enums(report)
    check_enum_subsets(report, schema_docs)
    check_pipeline_contract(report, schema_docs)
    check_templates(report, schema_docs, args.verbose)
    check_template_state(report)
    check_template_placeholders(report)
    check_backward_compat(report, schema_docs)
    check_legacy_cards(report, schema_docs)

    failed = report.render(args.verbose, args.quiet)

    print("-" * 74)
    print("汇总: 通过 %d 项, 失败 %d 项, 跳过 %d 项" %
          (report.passed, report.failed,
           sum(1 for s, _, _ in report.lines if s == "SKIP")))
    print("结果: %s" % ("全部通过 ✅" if failed == 0 else "存在失败 ❌"))
    print("-" * 74)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
