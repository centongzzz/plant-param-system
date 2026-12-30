# -*- coding: utf-8 -*-
"""CI 门禁：档案参数 → 3D 网格必须变（3D 参数有效性）。

**为什么要有这道门禁**（依据 docs/80 §0.3 第 4 步「独立复核」的自动化替代）：

    `engine/qa/param_effective_check.py` 的探针全部走 `render_texture`，
    **只测 2D 贴图**。3D 侧（`engine/mesh/lamina.py` / `engine/morph/`）
    从未验证过「改一个档案参数 → 3D 网格必须变」。
    于是「参数在档案里写了、2D 里也生效、但 3D 里根本没接线」这类缺陷完全不可见。

**本门禁做什么**：

    对每个可扰动的档案字段，单独改它 → 重渲 2D 与 3D → 比较产物：
      · 2D：全部通道（mask/albedo/normal/roughness/vein/pattern/sss）
      · 3D：positions / colors / thickness
    然后做 **2D×3D 交叉分类**：

    | 分类 | 含义 | 处置 |
    |---|---|---|
    | 2D活 3D活 | 两边都生效 | 正常 |
    | 2D活 3D死 | 只在贴图生效 | 若 `docs/10` §3.1 声明落 3D ⇒ 缺陷；否则是设计好的降级 |
    | 2D死 3D死 | 两边都没接线 | **真死参数**，必须处置 |
    | 2D死 3D活 | 只在 3D 生效 | 正常（`deformation.*` 等） |

**方法学要点**（避免误判"死参数"）：
    1. 枚举字段按**算法参数签名**折叠（`algo_registry`）—— 同一 primitive + 同参数
       的多个枚举值只测一个代表，否则会把"本来就等价"的值误判成死参数。
    2. 数值字段取 min 与 max 两个候选，只要**任一**候选有影响即判活。
    3. 逐字段单独扰动；某字段的效果可能被同档案的**显式参数覆盖**
       （例：`geometry.widest_point` 会盖掉 `outline_shape` 枚举自带的 widest_point），
       这类"被覆盖"关系在报告里单独标注，不混进"死参数"。

**退出码**：0 = 通过；1 = 有回归（基线里活的字段现在死了）。
**基线**：`engine/qa/param3d_baseline.json`（首次运行自动建立；`--update` 重建）。
**结果**：`engine/qa/param3d_result.json`（机器可读）。

用法:
    python3 engine/qa/param3d_check.py            # 扫描 + 与基线比对
    python3 engine/qa/param3d_check.py --update   # 重建基线
"""
from __future__ import annotations

import copy
import io
import json
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

ARCHIVE = ROOT / "data" / "measured" / "viola_petal.json"
SCHEMA = ROOT / "schemas" / "petal.schema.json"
ENUMS_DIR = ROOT / "schemas" / "enums"
HERE = Path(__file__).resolve().parent
BASELINE = HERE / "param3d_baseline.json"
RESULT = HERE / "param3d_result.json"

SKIP_MODULES = {"meta", "species", "evidence", "absolute"}

# ---- 探针规模（结构常数：够分辨差异即可，不必高分辨率）----
TEXT_SIZE = 64        # 2D 探针分辨率（px）
NU, NV = 24, 32       # 3D 探针网格分段
LENGTH_MM = 30.0      # 3D 探针瓣长（mm）
MAX_ENUM_CAND = 4     # 每个枚举字段最多试几个"算法参数不同"的代表值
EPS = 1e-9            # 「有影响」的判定阈值


# ============================================================
# 取样：档案 → 2D / 3D 产物
# ============================================================
def _archive_dict() -> dict:
    return json.load(io.open(ARCHIVE, encoding="utf-8"))


def _resolve(arch: dict):
    from engine.resolve import resolve
    return resolve(copy.deepcopy(arch), organ_code="petal")


def _render_2d(rp) -> dict:
    from engine.tex.compose import render_texture
    imgs = render_texture(rp, TEXT_SIZE)
    out = {}
    for k, v in imgs.items():
        a = np.asarray(v, np.float64)
        if a.ndim == 3:
            a = a.reshape(a.shape[0], a.shape[1], -1)
        out[k] = a
    return out


def _render_3d_prod(arch: dict):
    """**生产内核**（engine/morph）的 3D 顶点通道。

    为什么需要第二个通道（2026-11-09）：`_render_3d` 走的是 `engine/mesh/lamina.py`
    （mesh 内核：只有轮廓 + 屈曲），而**杯状/卷曲/扭转/厚度**等形变实现在
    `engine/morph/`（生产内核，leaf/flower 实际使用）。只测 mesh 内核会把它们误判成 3D 死。
    """
    from engine.morph.sources import from_archive
    from engine.morph.build import build_petal_mesh
    m = build_petal_mesh(from_archive(arch))
    return np.asarray(getattr(m, "positions", None) if not isinstance(m, dict)
                      else m["positions"], np.float64)


def _render_3d(rp) -> dict:
    from engine.mesh.lamina import build_lamina_shell
    sh = build_lamina_shell(rp, nu=NU, nv=NV, length_mm=LENGTH_MM)
    return {"positions": np.asarray(sh.positions, np.float64),
            "colors": np.asarray(sh.colors, np.float64),
            "thickness": np.asarray(sh.thickness, np.float64)}


# ============================================================
# 档案字段清单（从 schema 取，不手抄）
# ============================================================
_VOCAB_CACHE: dict = {}


def _vocab(enum_id: str):
    """读词表 → {value: algorithm 签名}；读不到返回 None。"""
    if enum_id in _VOCAB_CACHE:
        return _VOCAB_CACHE[enum_id]
    p = ENUMS_DIR / ("%s.json" % enum_id)
    if not p.exists():
        _VOCAB_CACHE[enum_id] = None
        return None
    try:
        d = json.load(io.open(p, encoding="utf-8"))
    except (UnicodeDecodeError, ValueError):
        _VOCAB_CACHE[enum_id] = None
        return None
    out = {}
    for v in d.get("values") or []:
        if not isinstance(v, dict):
            continue
        algo = v.get("algorithm")
        sig = None
        if algo:
            sig = json.dumps([algo.get("primitive"),
                              sorted((algo.get("params") or {}).items())],
                             ensure_ascii=False, sort_keys=True)
        out[v.get("value")] = sig
    _VOCAB_CACHE[enum_id] = out
    return out


def _enum_id_of(spec: dict, values: list):
    """从字段描述里取词表名（'词表 enums/xxx.json'）；取不到按值集合反查。"""
    m = re.search(r"enums/([a-z0-9_]+)\.json", str(spec.get("description") or ""))
    if m:
        return m.group(1)
    vs = set(values)
    for p in sorted(ENUMS_DIR.glob("*.json")):
        if p.name.startswith("._"):
            continue                      # macOS 资源分叉文件，不是词表
        v = _vocab(p.stem)
        if v and vs and vs.issubset(set(v.keys())):
            return p.stem
    return None


def _fields() -> list:
    """返回 [(dotted_path, type, spec, enum_id)]，只含可扰动的标量/枚举/布尔字段。"""
    d = json.load(io.open(SCHEMA, encoding="utf-8"))
    out = []
    for mod, ms in (d.get("properties") or {}).items():
        if mod in SKIP_MODULES or not isinstance(ms, dict):
            continue
        for key, spec in (ms.get("properties") or {}).items():
            if not isinstance(spec, dict):
                continue
            t = spec.get("type")
            t = t[0] if isinstance(t, list) and t else t
            if t in ("object", "array"):
                continue                      # v1 不覆盖复合字段
            if t == "string" and not spec.get("enum"):
                continue                      # 自由文本不算可枚举字段
            eid = _enum_id_of(spec, spec.get("enum") or []) if t == "string" else None
            out.append(("%s.%s" % (mod, key), t, spec, eid))
    return out


def _candidates(t: str, spec: dict, current, enum_id):
    """造候选测试值：数值取 min/max；枚举按算法参数签名折叠后取代表。"""
    if t in ("number", "integer"):
        cand = []
        if spec.get("minimum") is not None:
            cand.append(float(spec["minimum"]))
        if spec.get("maximum") is not None:
            cand.append(float(spec["maximum"]))
        if not cand:
            if isinstance(current, (int, float)):
                cand.append(float(current) * 1.5 + 0.1)
            else:
                cand.append(1.0)
        out = []
        for c in cand:
            if t == "integer":
                c = int(round(c))
            if current is None or abs(float(c) - float(current)) > 1e-12:
                out.append(c)
        return out
    if t == "boolean":
        return [(not current) if current is not None else True]
    if t == "string":
        vals = [v for v in (spec.get("enum") or []) if v is not None and v != current]
        vocab = _vocab(enum_id) if enum_id else None
        if vocab:
            seen, folded = set(), []
            for v in vals:
                sig = vocab.get(v)
                key = sig if sig else ("raw:" + str(v))
                if key in seen:
                    continue
                seen.add(key)
                folded.append(v)
            vals = folded
        return vals[:MAX_ENUM_CAND]
    return []


DOC_10 = ROOT / "docs" / "10-flower-parts.md"
WHITELIST = HERE / "param3d_declared_dead.json"

# 3D 网格列里这些写法 = "不落 3D"
_NO_3D = ("—", "-", "", "无", "不落贴图", "不可见", "不适用")


def _schema_paths() -> dict:
    """字段裸名 → schema 里的点分路径（如 cup_depth → deformation.cup_depth）。"""
    d = json.load(io.open(SCHEMA, encoding="utf-8"))
    out: dict = {}
    for mod, ms in (d.get("properties") or {}).items():
        if mod in SKIP_MODULES or not isinstance(ms, dict):
            continue
        for key in (ms.get("properties") or {}):
            out.setdefault(key, []).append("%s.%s" % (mod, key))
    return out


def _declared_3d() -> dict:
    """扫描 docs/10 的参数表行 → {schema 路径: 该行原文摘要}。

    **不做列定位**：docs/10 是手写表，存在少写单元格的行，按列号取值会张冠李戴
    （实测把「缺省/备注」列读成「3D 网格」列）。
    改为**整行关键词判定**：该行提到 3D / 网格 ⇒ 候选「契约声明落 3D」。
    候选只作提示，**不作为门禁判失败的依据**（判失败只认基线回归）。
    """
    paths = _schema_paths()
    out: dict = {}
    for ln in io.open(DOC_10, encoding="utf-8"):
        ln = ln.rstrip()
        if not ln.startswith("|"):
            continue
        if not ("3D" in ln or "网格" in ln):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        m = re.match(r"^`([a-z0-9_.]+)`$", cells[0]) if cells else None
        if not m:
            continue
        base = m.group(1).split(".")[-1]
        for full in paths.get(base, []):
            out.setdefault(full, " ".join(cells)[:120])
    return out


def _set_path(d: dict, path: str, value) -> bool:
    """按点分路径写入**嵌套**档案（模块 → 字段）。"""
    parts = path.split(".")
    cur = d
    for p in parts[:-1]:
        if not isinstance(cur.get(p), dict):
            cur[p] = {}
        cur = cur[p]
    cur[parts[-1]] = value
    return True


_ENGINE_FILES: list = []


def _engine_files() -> list:
    """engine/ 下的 .py（排除 qa/ 与缓存）。"""
    global _ENGINE_FILES
    if _ENGINE_FILES:
        return _ENGINE_FILES
    for p in sorted((ROOT / "engine").rglob("*.py")):
        rel = str(p.relative_to(ROOT)).replace("\\", "/")
        if "__pycache__" in rel or rel.startswith("engine/qa/"):
            continue
        try:
            _ENGINE_FILES.append((rel, io.open(p, encoding="utf-8").read()))
        except (UnicodeDecodeError, OSError):
            continue
    return _ENGINE_FILES


def _consumers(field: str) -> list:
    """字段名在 engine/ 哪些文件里被引用（用于区分「真死」与「探针未覆盖」）。"""
    leaf = field.split(".")[-1]
    pat = re.compile(r"[\"']%s[\"']" % re.escape(leaf))
    out = []
    for rel, src in _engine_files():
        if pat.search(src):
            out.append(rel)
    return out


def _delta(a: np.ndarray, b: np.ndarray) -> float:
    """两个产物数组的最大绝对差；形状不同 → 无穷大（视为剧变）。"""
    if a.shape != b.shape:
        return float("inf")
    if a.size == 0:
        return 0.0
    return float(np.abs(a - b).max())


# ============================================================
# 扫描
# ============================================================
BINDINGS = ROOT / "schemas" / "_geometry_bindings.json"


def _bindings() -> dict:
    """字段 → 绑定（含 co_perturb 成对伙伴）。缺失 ⇒ 空表（不影响原有行为）。"""
    try:
        return json.load(io.open(BINDINGS, encoding="utf-8")).get("bindings") or {}
    except Exception:
        return {}


def _archive_get(arch: dict, path: str):
    cur = arch
    for k in path.split("."):
        if not isinstance(cur, dict) or k not in cur:
            return None
        cur = cur[k]
    return cur


def scan() -> dict:
    arch0 = _archive_dict()
    rp0 = _resolve(arch0)
    b2 = _render_2d(rp0)
    b3 = _render_3d(rp0)
    _binds0 = _bindings()
    try:
        b3p = _render_3d_prod(arch0)
    except Exception:
        b3p = None

    records = []
    for path, t, spec, eid in _fields():
        cur = rp0.getv(path)
        cands = _candidates(t, spec, cur, eid)
        if not cands:
            records.append({"path": path, "type": t, "enum_id": eid,
                            "skipped": "造不出测试值"})
            continue
        rec = {"path": path, "type": t, "enum_id": eid,
               "current": cur if isinstance(cur, (int, float, str, bool, type(None))) else None,
               "error": None, "tried": []}
        best_d2 = best_d3 = 0.0
        best_val = None
        for new in cands:
            arch = copy.deepcopy(arch0)
            _set_path(arch, path, new)
            try:
                rp = _resolve(arch)
                r2 = _render_2d(rp)
                r3 = _render_3d(rp)
            except Exception as exc:
                rec["tried"].append({"value": new,
                                     "error": "%s: %s" % (type(exc).__name__,
                                                          str(exc).splitlines()[0][:100])})
                continue
            d2 = 0.0
            for k in b2:
                d2 = max(d2, _delta(b2[k], r2[k]))
            d3 = 0.0
            for k in b3:
                d3 = max(d3, _delta(b3[k], r3[k]))
            d3p = 0.0
            if b3p is not None and ((_binds0.get(path) or {}).get("kind") == "geometry"):
                try:
                    d3p = _delta(b3p, _render_3d_prod(arch))
                except Exception:
                    d3p = 0.0
            if d3p > d3:
                rec["channel"] = "morph"
                d3 = d3p
            rec["tried"].append({"value": new, "d2d": d2, "d3d": d3,
                                 **({"d3d_morph": d3p} if d3p else {})})
            if max(d2, d3) > max(best_d2, best_d3):
                best_d2, best_d3, best_val = d2, d3, new
        rec["value"] = best_val
        rec["d2d"] = best_d2
        rec["d3d"] = best_d3
        rec["alive2d"] = best_d2 > EPS
        rec["alive3d"] = best_d3 > EPS
        records.append(rec)

    # ── 成对探针：单字段无效但「成对」有效（bindings 的 co_perturb）──────────
    _binds = _bindings()
    _fld = {p: (t, spec, eid) for p, t, spec, eid in _fields()}
    for rec in records:
        if rec.get("skipped") or rec.get("alive3d"):
            continue
        _b = _binds.get(rec["path"]) or {}
        partner = _b.get("co_perturb")
        if not partner or partner not in _fld:
            continue
        pt, pspec, peid = _fld[partner]
        pcur = _archive_get(arch0, partner)
        pcands = [c for c in _candidates(pt, pspec, pcur, peid) if c != pcur][:3]
        mine = [x.get("value") for x in rec.get("tried", []) if "d3d" in x][:4]
        best = 0.0
        best_pair = None
        for new in mine:
            for pv in pcands:
                arch = copy.deepcopy(arch0)
                _set_path(arch, rec["path"], new)
                _set_path(arch, partner, pv)
                try:
                    r3 = _render_3d(_resolve(arch))
                except Exception:
                    continue
                d3 = 0.0
                for k in b3:
                    d3 = max(d3, _delta(b3[k], r3[k]))
                if b3p is not None and ((_binds.get(rec["path"]) or {}).get("kind") == "geometry"):
                    try:
                        d3 = max(d3, _delta(b3p, _render_3d_prod(arch)))
                    except Exception:
                        pass
                if d3 > best:
                    best, best_pair = d3, [new, pv]
        if best > EPS:
            rec["probe_mode"] = "paired"
            rec["co_perturb"] = partner
            rec["paired_d3d"] = best
            rec["paired_values"] = best_pair
            rec["d3d"] = max(rec.get("d3d", 0.0), best)
            rec["alive3d"] = True
    return {"records": records}


def _classify(rec: dict) -> str:
    if rec.get("skipped"):
        return "未覆盖"
    if rec.get("error"):
        return "扰动被拒"
    if not rec.get("tried"):
        return "扰动被拒"
    if all("error" in t for t in rec["tried"]):
        return "扰动被拒"
    a2, a3 = rec.get("alive2d"), rec.get("alive3d")
    if a2 and a3:
        return "2D活 3D活"
    if a2 and not a3:
        return "2D活 3D死"
    if not a2 and not a3:
        return "2D死 3D死"
    return "2D死 3D活"


def main() -> int:
    update = "--update" in sys.argv
    print("=" * 78)
    print("3D 参数有效性门禁：档案参数 → 3D 网格必须变")
    print("=" * 78)
    data = scan()
    recs = data["records"]
    for r in recs:
        r["class"] = _classify(r)

    by_class: dict = {}
    for r in recs:
        by_class.setdefault(r["class"], []).append(r)

    probed = [r for r in recs if r["class"] != "未覆盖"]
    print("档案字段 %d 个，可扰动 %d 个\n" % (len(recs), len(probed)))

    order = ["2D活 3D活", "2D死 3D活", "2D活 3D死", "2D死 3D死", "扰动被拒", "未覆盖"]
    for k in order:
        items = by_class.get(k, [])
        if not items:
            continue
        print("── %s：%d 个" % (k, len(items)))
        for r in sorted(items, key=lambda x: x["path"]):
            if k in ("2D活 3D活", "2D死 3D活"):
                d2, d3 = r.get("d2d", 0.0), r.get("d3d", 0.0)
                print("   %-40s 2DΔ=%-11s 3DΔ=%-11s (试值 %s)"
                      % (r["path"], ("%.4g" % d2) if d2 != float("inf") else "∞",
                         ("%.4g" % d3) if d3 != float("inf") else "∞",
                         str(r.get("value"))[:16]))
            elif k == "扰动被拒":
                errs = [t["error"] for t in r.get("tried", []) if "error" in t]
                print("   %-40s ⚠ %s" % (r["path"], (errs[0] if errs else "?")[:70]))
            else:
                cons = _consumers(r["path"])
                if cons:
                    r["consumers"] = cons
                    print("   %-40s 未覆盖层：%s"
                          % (r["path"], ", ".join(c.replace("engine/", "") for c in cons[:3])))
                else:
                    r["consumers"] = []
                    print("   %-40s ★ 全项目无引用 ⇒ 真死参数" % r["path"])
        print()

    # ---- 词表覆盖（schema 内联枚举 vs 词表全集）----
    print("── 词表覆盖（schema 内联枚举 vs schemas/enums 全集）")
    for path, t, spec, eid in _fields():
        if t != "string" or not eid:
            continue
        vocab = _vocab(eid)
        if not vocab:
            continue
        inline = set(v for v in (spec.get("enum") or []) if v)
        full = set(vocab.keys())
        if inline and full and inline != full:
            print("   %-40s 词表 %s：schema 允许 %d / 全集 %d"
                  % (path, eid, len(inline), len(full)))
    print()

    # ---- 契约交叉检查：docs/10 §3.1 声明落 3D 的字段，3D 必须活 ----
    declared = _declared_3d()
    skipped_rows = declared.pop("__skipped__", [])
    wl = {}
    if WHITELIST.exists():
        wl = json.load(io.open(WHITELIST, encoding="utf-8")).get("exceptions", {})
    by_path = {r["path"]: r for r in probed}
    violations = []
    for path, col in sorted(declared.items()):
        r = by_path.get(path)
        if r is None:
            continue
        if r.get("alive3d"):
            continue
        if path in wl:
            continue
        violations.append((path, col))
    # ── 元语言 ↔ 实现 预期一致性（schemas/_geometry_bindings.json）──────────
    #   只覆盖本文件已注册的字段（123）；未注册的 561 个不在本表，另行排期。
    _bp = ROOT / "schemas" / "_geometry_bindings.json"
    if _bp.exists():
        try:
            _b = json.load(io.open(_bp, encoding="utf-8")).get("bindings") or {}
        except Exception:
            _b = {}
        _decl = [r for r in probed if (_b.get(r["path"]) or {}).get("expected_3d")]
        _OKV = ("探针口径已修正（成对扰动）", "已修正分类")
        _fix = [r for r in _decl if not r.get("alive3d")
                and (_b.get(r["path"]) or {}).get("verdict") in _OKV]
        _exp = [r for r in _decl if not r.get("alive3d")
                and (_b.get(r["path"]) or {}).get("verdict") not in _OKV]
        _wired = [r for r in _exp
                  if (_b.get(r["path"]) or {}).get("verdict") == "接了点未生效"]
        print("── 元语言↔实现 预期一致性：应影响 3D 的字段 %d 个，单字段探针判死 %d 个"
              % (len(_decl), len(_exp) + len(_fix)))
        if _fix:
            print("   其中 %d 个是**单字段探针的假阴性**（成对/幅度依赖，已被 morph_param_check "
                  "以顶点位移证实）：%s" % (len(_fix), ", ".join(r["path"].split(".")[-1] for r in _fix)))
        print("   ⇒ 未解决 %d 个" % len(_exp))
        if _wired:
            print("   其中「有 3D 落点但顶点不变」（待查生效条件）：%d 个" % len(_wired))
            for r in _wired:
                print("      ▸ %-42s %s" % (r["path"], (_b[r["path"]].get("impl") or ["-"])[0]))
        print()

    print("── 契约候选（docs/10 参数表提到 3D/网格）但实测 3D 无效：%d 个"
          "  ← 候选，需人工确认；不作为判失败依据" % len(violations))
    for path, col in violations:
        print("   %-40s %s" % (path, col[:60]))
    print()

    base = {}
    if BASELINE.exists():
        base = json.load(io.open(BASELINE, encoding="utf-8")).get("fields", {})
    regressions = []
    for r in probed:
        b = base.get(r["path"])
        if not b:
            continue
        for dim in ("alive2d", "alive3d"):
            if b.get(dim) and not r.get(dim):
                regressions.append((r["path"], dim))

    RESULT.write_text(json.dumps({
        "generated_from": str(ARCHIVE.relative_to(ROOT)),
        "n_fields": len(recs),
        "classes": {k: len(v) for k, v in by_class.items()},
        "declared_3d": len(declared),
        "violations": [{"path": p, "doc": c} for p, c in violations],
        "records": recs,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    if update or not BASELINE.exists():
        with io.open(BASELINE, "w", encoding="utf-8") as f:
            json.dump({"fields": {r["path"]: {"alive2d": r.get("alive2d"),
                                              "alive3d": r.get("alive3d"),
                                              "class": r.get("class")}
                                   for r in probed}}, f,
                      ensure_ascii=False, indent=2)
        print("基线已写入 %s（%d 条）" % (BASELINE.name, len(probed)))
        if not update:
            print("（首次运行建立基线，下次起做回归比对）")

    print("-" * 78)
    summary = "、".join("%s×%d" % (k, len(by_class[k])) for k in order if k in by_class)
    if regressions:
        print("❌ 回归 %d 处（基线里活的字段现在死了）：" % len(regressions))
        for path, dim in regressions:
            print("   %s  %s 由活变死" % (path, dim))
        print("\n结果: 失败")
        return 1
    print("✅ 无回归；分类统计：%s" % summary)
    if violations:
        print("   ⚠ 契约候选 %d 个（见上表）—— 需人工确认后登记进 %s"
              % (len(violations), WHITELIST.name))
    print("   明细：%s" % RESULT.name)
    print("\n结果: 通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
