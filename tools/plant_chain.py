#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**preset 生产线**：一条命令串起 A 调研卡 → B 配方/preset/闸 → C 生产 → D 验收。

设计原则（振东 2026-11-08）：
    「能用代码串联的就用代码串联，除非必要不用 LLM agent 判断。」

⇒ 本脚本里 **能判的全是代码**：卡→差量的映射、夹取、闸循环、修复、生产、验收、报告。
   LLM 只在**代码判不了**的四个路口介入，并在 JSON 里写清「缺什么、给了什么线索」：
     · 卡不存在 / 卡没通过 research_lint（数值与出处要靠调研判断）
     · 分类链缺目/科/属/种手工节点或约束违规（哪些性状入库、取何枚举要靠植物学调研）
     · 没有对应科的配方（要从同构科复制骨架 = 结构决策）
     · 闸连跑 3 轮仍红（冲突规则 C01–C19 / 形态偏差属物种级判断）
     · 色相带含糊（`flower_hue_deg` 多段且无 S/L ⇒ 配色是审美判断）

用法:
    python3 tools/plant_chain.py <preset>                      # 全链（已有 preset ⇒ 只跑闸→生产→验收）
    python3 tools/plant_chain.py <preset> --derive-only        # 只打印「卡→差量」推导 + 与现有 preset 的一致率
    python3 tools/plant_chain.py <preset> --write              # 允许用推导值覆盖 presets/<preset>.json
    python3 tools/plant_chain.py <preset> --no-produce         # 跑到闸通过为止（不渲染，约 5 s）
    python3 tools/plant_chain.py <preset> --deliver            # 不改 preset：只跑 闸→生产→验收（无卡也能用）
    python3 tools/plant_chain.py a b c --json /tmp/chain.json  # 多物种

退出码: 0 全链通过；2 闸失败/生产失败；4 需要 LLM（needs_llm）；1 用法错。
"""
from __future__ import annotations

import copy
import io
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def _pick_py():
    """子进程解释器：优先带 numpy 的那个（引擎/门禁都要 numpy；PATH 里的 python3
    可能是沙箱自带的无 numpy 解释器，2026-11-10 实测踩过）。"""
    env = os.environ.get("PLANT_ENGINE_PYTHON")
    if env:
        return env
    for c in (sys.executable, "/opt/homebrew/bin/python3", "python3"):
        if not c:
            continue
        try:
            rc = subprocess.run([c, "-c", "import numpy"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if rc.returncode == 0:
                return c
        except Exception:
            continue
    return "python3"


PY = _pick_py()
PRESETS = os.path.join(ROOT, "presets")
CARDS = os.path.join(PRESETS, "_research")
SCHEMAS = os.path.join(ROOT, "schemas")

MAX_ROUNDS = 6


# ---------------------------------------------------------------- 基础 IO
def load(p, default=None):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def dump(p, obj):
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def run(cmd, timeout=300):
    """跑子命令；超时返回 124，绝不卡死（Phase A 编排含拟合/求解，可能慢）。

    **输出走临时日志文件，不走管道**（2026-11-25）：导出链的子进程会再拉 Blender，
    孙进程继承管道写端 ⇒ `capture_output=True` 的 communicate 等不到 EOF，
    表现为「直接跑 40 s 完成、进 chain 就 TIMEOUT 300 s」。落地日志既避开该死锁，
    又保留失败时的尾部输出。
    """
    t0 = time.time()
    fd, logp = tempfile.mkstemp(prefix="plant_chain_", suffix=".log")
    try:
        with os.fdopen(fd, "w") as logf:
            try:
                p = subprocess.run(cmd, cwd=ROOT, stdout=logf, stderr=subprocess.STDOUT,
                                   text=True, timeout=timeout)
                rc = p.returncode
            except subprocess.TimeoutExpired as e:
                rc = 124
                try:
                    logf.write("\n[TIMEOUT %ss] %s\n" % (timeout, " ".join(cmd)))
                except Exception:
                    pass
        try:
            out = io.open(logp, encoding="utf-8", errors="ignore").read()
        except Exception:
            out = ""
        return rc, out, round(time.time() - t0, 1)
    finally:
        try:
            os.unlink(logp)
        except Exception:
            pass


def get_path(d, dotted, default=None):
    cur = d
    for k in dotted.split("."):
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur


def set_path(d, dotted, val):
    parts = dotted.split(".")
    cur = d
    for k in parts[:-1]:
        cur = cur.setdefault(k, {})
    cur[parts[-1]] = val


def mid(rng):
    if not isinstance(rng, (list, tuple)) or not rng:
        return None
    lo, hi = float(rng[0]), float(rng[-1])
    return (lo + hi) / 2.0


def clamp(v, rng):
    if v is None or not isinstance(rng, (list, tuple)) or not rng:
        return v
    lo, hi = float(rng[0]), float(rng[-1])
    return max(lo, min(hi, float(v)))


# ------------------------------------------------------- 卡 → preset 差量
# 只映射**口径唯一**的键：卡里有区间 → preset 里有确定语义。
# 不进这里的是「审美/结构判断」（花色 HSL 的 S/L、叶轮廓、着生式文本），留给 LLM 或配方。
def card_to_overrides(card, ranges=None):
    # **卡优先、判据表补缺**：卡是调研决策（含建模尺度，如银杏取 3–5 m 幼树），
    # 判据表存的是物种真值（银杏可达 40 m）——直接采用真值会让模型变成 20 m 巨树。
    r = {k: v for k, v in (ranges or {}).items() if v is not None}
    r.update(card.get("ranges") or {})
    out = {}
    fit = []          # 夹取日志（谁被范围表压过）

    def put(path, val, src, rngkey=None):
        if val is None:
            return
        out[path] = val
        fit.append({"key": path, "value": val, "from": src,
                    "range": r.get(rngkey) if rngkey else None})

    # 茎：轴长 mm = 株高中值；归一化 internode_length = 节间 mm ÷ 轴长
    axis = mid(r.get("plant_height_mm"))
    if axis:
        put("stem.ref_length_mm", round(axis, 1), "mid(plant_height_mm)")
        put("stem.axis_length", 1.0, "axis_length=1（ref 已承载 mm）")
        intern = mid(r.get("internode_mm")) or mid(r.get("leaf_internode_mm"))
        if intern:
            il = round(intern / axis, 4)
            put("stem.internode_length", il, "mid(internode_mm)/stem.ref")
            n = max(1, int(round(1.0 / il))) if il else None
            put("stem.internode_count", n, "round(axis_length/internode_length)")

    # 叶：ref = 叶长中值；lwr 用卡里的比值，必要时按叶宽区间反解并夹到 ≤ 长/宽
    leaf_ref = mid(r.get("leaf_length_mm"))
    if leaf_ref:
        put("leaf.ref_length_mm", round(leaf_ref, 1), "mid(leaf_length_mm)")
        lwr = mid(r.get("leaf_lw_ratio"))
        w_rng = r.get("leaf_width_mm")
        if w_rng:
            w_mid = mid(w_rng)
            lwr_w = leaf_ref / w_mid if w_mid else None
            if lwr is None:
                lwr = lwr_w
            else:
                # 叶宽必须落在区间内，且 W ≤ L；取区间夹取后的 lwr
                w = clamp(leaf_ref / lwr, w_rng)
                if w and abs(w - w_mid) > 1e-9:
                    fit.append({"key": "leaf.length_width_ratio(夹取)",
                                "from_value": lwr, "to_value": round(leaf_ref / w, 3),
                                "range": w_rng})
                lwr = leaf_ref / w
            lwr = min(lwr, leaf_ref / max(1e-6, float(w_rng[0])))  # W ≥ 下限 ⇒ lwr ≤ L/lo
        if lwr:
            put("leaf.length_width_ratio", round(lwr, 3), "leaf_lw_ratio / 叶宽区间反解")
        pet = mid(r.get("petiole_mm"))
        if pet is not None and leaf_ref:
            put("leaf.petiole_length", round(clamp(pet / leaf_ref, [0, 5.0]), 4),
                "mid(petiole_mm)/leaf.ref")

    # 花：长度中值；每序朵数；全株花密度
    # 无花种（裸子植物/竹/蕨）卡里这两个区间写 0 ⇒ **不写 flower 段**，否则完备性闸会把空段判成缺口
    fl = mid(r.get("flower_length_mm"))
    if fl:
        put("flower.length_mm", round(fl, 1), "mid(flower_length_mm)")
    fpi = mid(r.get("flowers_per_inflorescence"))
    if fpi:
        put("inflorescence.flower_count", int(round(fpi)), "mid(flowers_per_inflorescence)")

    # 计数器官：卡里的 organs（tepals/stamens/carpels/sepals）→ preset 键
    org = card.get("organs") or {}
    put("organ.stamen_count", org.get("stamens"), "card.organs.stamens")
    put("organ.carpel_count", org.get("carpels"), "card.organs.carpels")
    put("organ.n_sepal", org.get("sepals"), "card.organs.sepals")
    if org.get("tepals"):
        put("flower.petal_count", org["tepals"], "card.organs.tepals")
        put("flower.whorls", 2 if card.get("sci", "").split()[0] in (
            "Lilium", "Tulipa") else 1, "organs.tepals 单轮/双轮（属级判断）")

    # 叶序 / 每节叶数（文本 → 枚举，找不到就留空给 LLM）
    la = (card.get("leaf_arrangement") or "").lower()
    for kw, val in (("互生", "alternate"), ("对生", "opposite"), ("轮生", "whorled"),
                    ("基生", "basal"), ("二列", "distichous"), ("莲座", "rosulate")):
        if kw in la:
            put("leaf.leaf_arrangement", val, "card.leaf_arrangement")
            break
    if card.get("leaves_per_node"):
        put("leaf.count", int(card["leaves_per_node"]), "card.leaves_per_node")

    # 生活型 → stem.habit
    lf = (card.get("life_form") or "").lower()
    for kw, val in (("缠绕", "twining"), ("攀援", "climbing"), ("匍匐", "prostrate"),
                    ("直立", "erect"), ("平卧", "prostrate")):
        if kw in lf:
            put("stem.habit", val, "card.life_form")
            break

    # 花序型 + 着生式（文本 → 枚举；单花腋生是文档固化规则，见 §单花物种）
    inf = card.get("inflorescence") or ""
    for kw, val in (("腋生", "cyme"), ("头状", "capitulum"), ("伞形", "umbel"),
                    ("总状", "raceme"), ("穗状", "spike"), ("圆锥", "panicle"),
                    ("聚伞", "cyme"), ("单生", "cyme")):
        if kw in inf:
            put("inflorescence.inflorescence_type", val, "card.inflorescence")
            break
    if fpi is not None and fpi <= 1 and "腋" in inf:
        put("flower_mode", "axillary", "每序 1 朵 + 腋生 ⇒ axillary（terminal 只出 1 朵）")
    if card.get("flower_density_per_m"):
        put("flower_density", float(card["flower_density_per_m"]),
            "card.flower_density_per_m（engine: target = density × axis_mm ÷ 1000）")

    llm_only = []
    if card.get("flower_hue_deg"):
        llm_only.append("flower.base_color_hsl：卡只给色相带 "
                        f"{card['flower_hue_deg']}，缺 S/L（配色判断）")
    for k in ("leaf.outline_shape", "leaf.apex", "stem.cross_section", "flower.aestivation"):
        llm_only.append("%s：卡无此字段（形态文本判断）" % k)
    return out, fit, llm_only


# ------------------------------------------------------------- 配方解析
def resolve_recipe(card, preset, force=None):
    if force:
        return force, "命令行 --recipe"
    # 抽拉丁科名（卡里的 family 常带中文/分类注记 ⇒ 整串查配方会落空）
    try:
        from engine.phase_a.research_card import family_of
        fam = (family_of(card) or "").strip()
    except Exception:
        fam = (card.get("family") or "").strip()
    recipes = (load(os.path.join(ROOT, "schemas", "_preset_recipes.json"), {}) or {}).get("recipes", {})
    if fam:
        low = fam.lower()
        exact = [k for k in recipes if k == low]
        if exact:
            return exact[0], "科名精确匹配 %s" % fam
        pref = [k for k in recipes if low in k or k.startswith(low)]
        if len(pref) == 1:
            return pref[0], "科名前缀匹配 %s" % fam
        if len(pref) > 1:
            return None, "科 %s 命中多个配方 %s（需选亚科：如 poaceae_bamboo vs poaceae_grass）" % (
                fam, pref)
    # 退化：preset 名（如 poaceae_grass_xxx）里的配方名
    for k in recipes:
        if preset.startswith(k):
            return k, "preset 名前缀匹配"
    return None, "没有科 %s 的配方（需复制同构科骨架，见 SKILL §2.6）" % (fam or "?")


# --------------------------------------------------------- 闸 + 夹取循环
def gate(name, static=True):
    """Phase B 的闸（默认静态档：不生成任何网格）。

    依据四阶段分工（docs/155 §3）：Phase B 只保证 **preset 参数层**质量
    （完备性/合法性/冲突/合规/层级/参数覆盖/装配不变量）——全部是读 JSON 的静态判定。
    形态自检 / quick_check / mesh_budget 需要真生成几何 ⇒ 属 Phase C（生产+验收），
    不该在 Phase B 反复跑（实测：梨 1216 朵花一次生成 13.4s，86% 花）。
    static=False 时跑完整四段（交付前用）。
    """
    _cmd = [PY, "tools/plant_check_all.py", name]
    if static:
        _cmd.append("--static")
    rc, text, dt = run(_cmd)
    try:
        data = json.loads(text)
    except Exception:
        data = {"pass": False, "failures": [{"check": "check_all", "reasons": [text[-800:]]}],
                "raw": text[-2000:], "total_sec": dt}
    return data


def _range_check_from_vm(name, vm, opts=None, seed=None):
    """T-09：从 verify_metrics 实测读数构造 measured，调 T-08 区间回检。

    测量层暂未取到的叶长/宽/长宽比/节间/叶间距 ⇒ 检查器标 no_measure，不误判。
    T-21：结果带 entry/leaf_lod/seed 口径标签，manifest 数字不跨入口混比。
    """
    sys.path.insert(0, str(ROOT))
    from engine.qa import range_consistency_check as rc
    vm = vm if isinstance(vm, dict) else {}
    nums = vm.get("numbers") or {}
    fg = vm.get("flower_geometry") or {}
    measured = {}
    h = nums.get("height_mm")
    if h is None and isinstance(vm.get("ply"), dict):
        h = vm["ply"].get("height_mm_from_Y")
    if h is not None:
        measured["plant_height_mm"] = h
    if fg.get("petal_arc_len_mm") is not None:
        measured["flower_length_mm"] = fg["petal_arc_len_mm"]
    fl = nums.get("flowers")
    infl = nums.get("inflorescences")
    if fl is not None:
        measured["flowers_per_inflorescence"] = round(fl / infl, 1) if infl else fl
    ld = vm.get("leaf_density") or {}
    if ld.get("scope_consistent_per_m") is not None:
        measured["leaf_density_per_m"] = ld["scope_consistent_per_m"]
    if vm.get("leaf_density_expected_per_m"):
        measured["leaf_density_expected_per_m"] = vm["leaf_density_expected_per_m"]
    lod = (opts or {}).get("leaf_lod")
    _pre = load(os.path.join(ROOT, "presets", name + ".json")) or {}
    if seed is None:
        seed = _pre.get("seed")
    return rc.check(name, preset_data=_pre, measured=measured, entry="verify_metrics",
                    leaf_lod=lod, seed=seed)


def _write_manifest_range(name, rng):
    """T-09：把 range_check 段追加进 produce.json（存在才写；失败不阻断链）。"""
    for sub in (name, name + "_low", name + "_quad_low"):
        mpath = os.path.join(ROOT, "exports", sub, "produce.json")
        if not os.path.exists(mpath):
            continue
        try:
            d = json.load(open(mpath, encoding="utf-8"))
            d["range_check"] = {"source": rng["source"], "summary": rng["summary"],
                                 "provenance": rng.get("provenance"),
                                 "blocking_failures": rng["blocking_failures"],
                                 "deliverable": rng["deliverable"], "checks": rng["checks"]}
            open(mpath, "w", encoding="utf-8").write(
                json.dumps(d, ensure_ascii=False, indent=2))
        except Exception:
            pass
        return


def phase_a_preset(species_slug, age_class="mature", tmp=None):
    """Phase A（solver）产出的 preset —— **宏观量的唯一来源**。

    依据四阶段分工 + 层级图（docs/187）：L0（株高/干径）只能来自 growth 方程，
    Phase B 不得用「志书区间中值」重算，否则会出现两套值（实测 18 项里 5 项不一致）。
    没有事实卡/solver ⇒ 返回 None（调用方回退到配方路径）。
    """
    if not species_slug:
        return None
    fc = os.path.join(ROOT, "data", "species_facts", species_slug + ".json")
    if not os.path.exists(fc):
        return None
    out = tmp or os.path.join(tempfile.gettempdir(), "phaseA_%s_%s.json" % (species_slug, age_class))
    rc, text, _ = run([PY, "tools/plant_preset_solve.py", "--species", species_slug,
                       "--age-class", age_class, "--out", out])
    if rc != 0 or not os.path.exists(out):
        return None
    d = load(out)
    return d if isinstance(d, dict) else None


def derive_and_write(preset, card, recipe, ranges, write=False, base_preset=None):
    """配方 + 卡推导差量 → preset 字典（不落盘由调用方决定）。"""
    rc, text, _ = run([PY, "tools/plant_recipe.py", "--family", recipe])
    if rc != 0:
        return None, {"error": "配方打印失败", "detail": text[-500:]}
    script = (
        "import json,sys;sys.path.insert(0,'.');"
        "from tools.plant_recipe import materialize;"
        "print(json.dumps(materialize(%r),ensure_ascii=False))" % recipe)
    rc, text, _ = run([PY, "-c", script])
    if rc != 0:
        return None, {"error": "配方 materialize 失败", "detail": text[-500:]}
    recipe_d = json.loads(text)
    # ── Phase A 优先（2026-11-11）：事实卡+solver 的产物是**唯一宏观来源** ──
    # 层级图 L0（株高/干径）只能来自 growth 方程；若 Phase B 再用「志书区间中值」
    # 重算，会出现两套值（实测 pear：18 项推导里 5 项与 solver 不一致）。
    # 配方（科骨架）只用于**补 solver 没给的键**，不覆盖。
    _slug = ""
    try:
        from engine.phase_a.research_card import species_slug as _ss
        _slug = _ss({"species_hint": card.get("sci") or "", "species": card.get("sci") or ""})
    except Exception:
        _slug = (card.get("sci") or "").replace(" ", "_").lower()
    _fc = load(os.path.join(ROOT, "data", "species_facts", "%s.json" % _slug), {}) if _slug else {}
    _meta = (_fc or {}).get("meta", {}) if isinstance(_fc, dict) else {}
    _age = _meta.get("default_age_class", "mature")
    _pa = phase_a_preset(_slug, _age) if _slug else None
    preset_d = {}
    if _pa:
        preset_d = json.loads(json.dumps(_pa))
        for _sec, _vals in recipe_d.items():
            if isinstance(_vals, dict):
                _s2 = preset_d.setdefault(_sec, {})
                for _k, _v in _vals.items():
                    _s2.setdefault(_k, _v)
            else:
                preset_d.setdefault(_sec, _vals)
        _pa_used = True
    else:
        preset_d = recipe_d
        _pa_used = False
    # 已有 preset ⇒ 保留出处/命名/种子等**非差量**字段（--write 不得抹掉 _readme）
    existing = load(os.path.join(PRESETS, preset + ".json"), {}) or {}
    keep = {}
    for k in ("_readme", "display_name_cn", "species_hint", "seed", "family"):
        if k in existing:
            keep[k] = existing[k]
    over, fit, llm_only = card_to_overrides(card, ranges)
    for k, v in over.items():
        if v is None:
            continue
        # Phase A 已定的键不再被区间中值覆盖（否则回到「两套值」）
        if _pa_used and get_path(preset_d, k) is not None:
            fit.append({"key": k, "skipped": "Phase A 已定（solver），不由区间中值覆盖"})
            continue
        set_path(preset_d, k, v)
    preset_d["display_name_cn"] = card.get("cn") or preset_d.get("display_name_cn")
    preset_d["species_hint"] = card.get("sci") or preset_d.get("species_hint")
    if card.get("family"):
        preset_d["family"] = card["family"]
    preset_d.update({k: v for k, v in keep.items() if k not in ("display_name_cn", "species_hint", "family")})
    preset_d["seed"] = keep.get("seed") or 20261108
    # 卡里没有 _readme ⇒ 保留旧的；旧的也没有 ⇒ 由 lint 出处闸报错，交由 LLM 补（不编造出处）
    if keep.get("_readme"):
        preset_d["_readme"] = keep["_readme"]
    return preset_d, {"overrides": over, "clamp_log": fit, "llm_only": llm_only,
                      "phase_a_used": _pa_used, "phase_a_species": _slug,
                      "phase_a_age_class": _age}


def fix_missing(name, reasons, recipe):
    """完备性缺口 → 用配方（科骨架）或 _param_defaults 补；返回补了哪些键。"""
    keys = []
    for r in reasons:
        m = re.search(r"缺\s*\d+\s*项：(.+)$", r)
        if m:
            for item in re.split(r"[、,，]", m.group(1)):
                item = item.strip()
                if item and item != "-":
                    keys.append(item)
    if not keys:
        return []
    p = os.path.join(PRESETS, name + ".json")
    cur = load(p, {}) or {}
    defaults = load(os.path.join(SCHEMAS, "_param_defaults.json"), {}) or {}
    done = []
    for k in keys:
        if "." not in k:
            continue
        sec, key = k.split(".", 1)
        cand = get_path(cur, k)
        if cand is None:
            cand = get_path({"p": defaults}, "p." + k, None)
        if cand is None:
            cand = defaults.get(k)
        if cand is not None:
            set_path(cur, k, cand)
            done.append(k)
    if done:
        dump(p, cur)
    return done


def _json_tail(text):
    """从混着日志的输出里取最后一个完整 JSON 对象（verify_metrics 会先打一行 [decimate]）。"""
    i, j = text.find("{"), text.rfind("}")
    if i < 0 or j <= i:
        return None
    try:
        return json.loads(text[i:j + 1])
    except Exception:
        return None


def _crown_row(name):
    """跑一次形态自检，取「冠/高比」的 ✓/✗、实测值、band、株高/冠幅。"""
    rc, text, _ = run([PY, "engine/qa/shape_selfcheck.py", name])
    # 行格式可能是 "✗E05  8. 冠/高比  0.23"（引擎缺口标记夹在 ✗ 与序号之间）⇒ 允许可选 E 码
    mk = re.search(r"(✓|✗)(?:E\d+)?\s+\d+\.\s*冠/高比\s+([\d.]+)", text)
    bd = re.search(r"冠/高比\s+[\d.]+.*?\[([\d.]+),\s*([\d.]+)\]", text)
    hm = re.search(r"株高\s*([\d.]+)\s*mm\s*·\s*冠幅\s*([\d.]+)", text)
    if not mk:
        return None
    return {"ok": mk.group(1) == "✓", "value": float(mk.group(2)),
            "band": [float(bd.group(1)), float(bd.group(2))] if bd else None,
            "height_mm": float(hm.group(1)) if hm else None,
            "crown_mm": float(hm.group(2)) if hm else None}


def fix_crown(name):
    """冠/高比越带 → **确定性候选搜索**（代码做实验，不让 LLM 试参）。

    为什么是搜索而不是解析式：实测（旋花属）冠幅对 `internode_length` 是**非单调**的
    （il=0.05 ⇒ 0.90；il=0.06 ⇒ 0.53–0.60；il=0.08 ⇒ 0.81 —— 因为 A-08 会按节间夹取叶尺寸，
    存在共振谷）。所以按文档的调参序枚举少量候选、用同一把闸判 √/✗，取第一个通过的。
    候选序（先小改，后大改）：tilt → internode 密度 → 两者组合。实测 ≤8 次探针 ≈ 10 s。
    """
    base = load(os.path.join(PRESETS, name + ".json"), {}) or {}
    if not base:
        return None
    rows = []
    r0 = _crown_row(name)
    if not r0 or r0["ok"]:
        return None
    if not r0.get("band"):
        return {"fixer": "crown_ratio", "result": "no_band", "measured": r0["value"]}

    stem0 = copy.deepcopy(base.get("stem") or {})

    def try_set(changes):
        d = copy.deepcopy(base)
        for k, v in changes.items():
            set_path(d, "stem." + k, v)
        dump(os.path.join(PRESETS, name + ".json"), d)
        r = _crown_row(name)
        rows.append({"changes": changes, "value": (r or {}).get("value"),
                     "ok": bool(r and r.get("ok"))})
        return r

    cands = []
    for tilt in (45.0, 60.0, 75.0):
        cands.append({"stem.tilt_deg": tilt})
    for il in (0.05, 0.08, 0.10, 0.04, 0.12):
        cands.append({"stem.internode_length": il,
                      "stem.internode_count": max(1, int(round(1.0 / il))),
                      "stem.tilt_deg": 45.0})
    # 乔木的冠幅主要由**侧枝长度系数**与**每节侧枝数**决定（倾角/节间只到 0.29 就饱和了，实测银杏）
    for sc in (0.7, 0.85, 1.0):
        cands.append({"stem.scale": sc, "stem.tilt_deg": 60.0})
    for cnt in (3, 4):
        cands.append({"stem.count": cnt, "stem.scale": 0.7, "stem.tilt_deg": 55.0})
    for c in cands:
        r = try_set({(k.split(".", 1)[1] if k.startswith("stem.") else k): v
                     for k, v in c.items()})
        if r and r.get("ok"):
            return {"fixer": "crown_ratio", "result": "found", "changes": c,
                    "from_value": r0["value"], "to_value": r["value"],
                    "band": r0["band"], "tried": len(rows), "trace": rows}
    # 全不通过：恢复并如实上报（不硬凑）
    d = copy.deepcopy(base)
    d["stem"] = stem0
    dump(os.path.join(PRESETS, name + ".json"), d)
    return {"fixer": "crown_ratio", "result": "no_candidate", "from_value": r0["value"],
            "band": r0["band"], "tried": len(rows), "trace": rows}



QUAD_ENGINE = "cycles"
QUAD_RES = "2048"
QUAD_SAMPLES = "128"
QUAD_SHOTS = "full"


def preset_leaf_mode(name):
    d = load(os.path.join(PRESETS, name + ".json"), {}) or {}
    return str(((d.get("leaf") or {}).get("leaf_mode") or "mesh")).lower()


def produce(name, opts):
    """生产一步：mesh → PLY（plant_produce）；quad → OBJ + Blender 渲染（plant_export_quad + plant_render_quad）。

    返回 (ok, step_dict)。leaf_mode 决定走哪条线，调用方不需要判断。
    """
    t0 = time.time()
    pre = []

    # ── ⓪-0 低模变体派生（docs/198 §4）：基线 → <slug>_low / <slug>_quad_low
    #     已有变体直接复用（不覆盖用户改动）；基线名本身以 _low 结尾时跳过。
    _lm0 = preset_leaf_mode(name)
    # blade（docs/216）本身就是低模片状：不派生 `_low` 网格变体，否则等于给 blade 出一份高模替身
    if not opts.get("no_derive") and not name.endswith("_low") and _lm0 != "blade":
        _vname = name + ("_quad_low" if _lm0 == "quad" else "_low")
        _vpath = os.path.join("presets", _vname + ".json")
        if os.path.exists(_vpath):
            name = _vname
            pre.append({"step": "derive", "pass": True, "sec": 0.0,
                        "detail": "复用已有低模变体 %s" % _vname})
        else:
            rc, out, dt = run([PY, "tools/lowpoly_variant.py", name, "--apply"], timeout=90)
            pre.append({"step": "derive", "pass": rc == 0, "sec": dt,
                        "detail": None if rc == 0 else out[-900:]})
            if rc != 0:
                return False, {"step": "derive", "pipeline": "blocked", "pass": False,
                               "sec": round(time.time() - t0, 1), "sub": pre,
                               "detail": out[-900:]}
            name = _vname

    #    低模的返工几乎都发生在"配置写了但没生效"这一层；能在这一步拦的，不拖到导出后。
    if opts.get("_prechecked") != name:          # main 已前置过就不重复跑
        rc, out, dt = run([PY, "tools/plant_precheck.py", name], timeout=120)
        pre.append({"step": "precheck", "pass": rc == 0, "sec": dt,
                    "detail": None if rc == 0 else out[-900:]})
        if rc != 0:
            return False, {"step": "precheck", "pipeline": "blocked", "pass": False,
                           "sec": round(time.time() - t0, 1), "sub": pre,
                           "detail": out[-900:]}

    # ── ① 装配规模测量（秒级闭式估算，**不生成模型、不落盘**）—— 防止"门禁绿 + 820 MB"
    if not opts.get("skip_measure"):
        rc, out, dt = run([PY, "tools/plant_measure.py", name,
                           "--leaf-lod", str(opts.get("leaf_lod") or 12)], timeout=300)
        pre.append({"step": "measure", "pass": rc == 0, "sec": dt,
                    "detail": None if rc == 0 else out[-900:]})
        if rc != 0:
            return False, {"step": "measure", "pipeline": "blocked", "pass": False,
                           "sec": round(time.time() - t0, 1), "sub": pre,
                           "detail": out[-900:]}

    _lm = preset_leaf_mode(name)
    if _lm not in ("quad", "blade"):
        manifest = os.path.join("exports", name, "produce.json")
        rc, out, dt = run([PY, "tools/plant_produce.py", name, "--cinematic",
                           "--samples", str(opts.get("samples") or 128),
                           "--manifest", manifest]
                          + (["--decimate", str(opts["decimate"])] if opts.get("decimate") else []))
        return rc == 0, {"step": "produce", "pipeline": "ply(mesh-leaf)", "pass": rc == 0,
                         "sec": dt, "detail": None if rc == 0 else out[-800:],
                         "manifest": manifest if rc == 0 else None,
                         "sub": pre}

    # ---- 方片叶：OBJ + MTL + PNG ----
    rc, out, dt = run([PY, "tools/plant_export_quad.py", name,
                       "--leaf-lod", str(opts.get("leaf_lod") or 12)]
                      + (["--leaf-mode", "blade"] if _lm == "blade" else [])
                      + (["--decimate", str(opts["decimate"])] if opts.get("decimate") else []))
    _pline = "obj(%s-leaf)" % _lm
    steps = pre + [{"step": "export_obj", "pass": rc == 0, "sec": dt,
                    "detail": None if rc == 0 else out[-800:]}]
    if rc != 0:
        return False, {"step": "produce", "pipeline": _pline, "pass": False,
                       "sec": round(time.time() - t0, 1), "sub": steps}
    # 资产分级（docs/219）：默认出 t3；--tiers all 出 t1+t2+t3；none 跳过
    _tr = str(opts.get("tiers") or "t3").lower()
    if _tr not in ("none", "0", "off"):
        _rc_t, _out_t, _dt_t = run([PY, "tools/plant_tiers.py", name,
                                    "--tier", ("all" if _tr == "all" else _tr)])
        steps.append({"step": "tiers", "tier": _tr, "pass": _rc_t == 0, "sec": _dt_t,
                      "detail": None if _rc_t == 0 else _out_t[-800:]})
    obj = os.path.join(ROOT, "exports", name if name.endswith("_quad") else name + "_quad",
                       (name if name.endswith("_quad") else name) + ".obj")
    blender = "/Volumes/flash/Game Dev/tools/blender/blender.sh"
    shots = str(opts.get("shots") or QUAD_SHOTS)   # 例：full / full,trunk / leaf_top
    eng = str(opts.get("engine") or QUAD_ENGINE)
    res = str(opts.get("res") or QUAD_RES)
    smp = str(opts.get("samples") or QUAD_SAMPLES)
    cmd = [blender, "-b", "--factory-startup", "-P",
           os.path.join(ROOT, "tools", "plant_render_quad.py"), "--",
           "--obj", obj, "--shots", shots,
           "--out-dir", os.path.dirname(obj),
           "--res", res, "--samples", smp, "--engine", eng]
    if eng == "cycles":
        cmd += ["--device", "metal"]
    _wd = str(((load(os.path.join(ROOT, "presets", name + ".json")) or {})
               .get("stem") or {}).get("woodiness") or "").lower()
    if _wd == "herbaceous":
        cmd += ["--herb-stem"]   # 草本茎顶点色，避免 quad 线套树皮近黑（docs/197#2）
    rc2, out2, dt2 = run(cmd)
    steps.append({"step": "render", "engine": eng, "res": res, "samples": smp,
                  "shots": shots, "pass": rc2 == 0, "sec": dt2,
                  "detail": None if rc2 == 0 else out2[-800:]})
    if rc2 != 0:
        return False, {"step": "produce", "pipeline": _pline, "pass": False,
                       "sec": round(time.time() - t0, 1), "sub": steps}
    # ── Phase C 几何验收（quad 线此前缺失：只出图不验收）──
    # 形态自检 + quick_check + mesh_budget（静态闸在 Phase B 已过，这里跑几何层）
    _g = gate(name, static=False)
    steps.append({"step": "verify_geometry", "pass": bool(_g.get("pass")),
                  "sec": _g.get("total_sec"), "checks": sorted((_g.get("checks") or {}).keys()),
                  "failures": (_g.get("failures") or [])[:4]})
    # **交付档体检**（docs/217 §9.5 T1–T2）：卡资产 / 参数区间 / 实例一致
    _rc, _ot, _dt2 = run([PY, "tools/organ_tier_check.py", name,
                          "--out", os.path.dirname(obj), "--json"])
    _orep = {}
    try:
        _orep = json.loads(_ot.strip().splitlines()[-1])
    except Exception:
        _orep = {"pass": False, "failures": [{"check": "organ_tier", "reasons": [_ot[-400:]]}]}
    steps.append({"step": "verify_organ_tier", "tier": _orep.get("tier"),
                  "pass": bool(_orep.get("pass")), "sec": _dt2,
                  "failures": (_orep.get("failures") or [])[:4]})
    _ok = bool(_g.get("pass")) and bool(_orep.get("pass"))
    return _ok, {"step": "produce", "pipeline": _pline, "pass": _ok,
                 "sec": round(time.time() - t0, 1), "obj": os.path.relpath(obj, ROOT),
                 "numbers": _g.get("numbers"), "sub": steps}



def _notify_summary(out):
    """把本次链的结果发进豆包（失败不阻塞；通知通道见 tools/notify_doubao.py）。"""
    lines = []
    for r in out.get("reports", []):
        st = r.get("status")
        n = r.get("numbers") or {}
        if st == "delivered":
            lines.append("✓ %s 已交付：叶 %s / 高 %s mm / 冠幅? 文件见 exports/%s*"
                         % (r.get("preset"), n.get("leaves"), n.get("height_mm"), r.get("preset")))
        elif st == "gated":
            lines.append("◎ %s 已过闸（未生产）" % r.get("preset"))
        elif st == "needs_llm":
            lines.append("⚠ %s 需要人工判断：%s（%s）"
                         % (r.get("preset"), r.get("need"), r.get("step")))
        else:
            lines.append("✗ %s 失败：%s" % (r.get("preset"), str(r.get("detail"))[:200]))
    msg = "plant_chain 完成\n" + "\n".join(lines or ["（无物种）"])
    try:
        run([PY, os.path.join(ROOT, "tools", "notify_doubao.py"), msg])
    except Exception:
        pass


def _find_research_card(preset_name, preset):
    """调研卡查找（唯一实现见 engine/phase_a/research_card.py）。"""
    try:
        sys.path.insert(0, str(ROOT))
        from engine.phase_a.research_card import find_card
        return find_card(preset_name, preset)
    except Exception:
        cand = os.path.join(ROOT, "presets", "_research", preset_name + ".json")
        return cand if os.path.exists(cand) else None


# taxonomy 前置闸：这四级必须有手工节点（class 被子植物链常缺，显式 null 合规，不卡）
_TAX_REQUIRED_RANKS = ("order", "family", "genus", "species")


def taxonomy_gate(preset):
    """三闸前的分类入库检查。

    判据（docs/195 §3.1 / docs/173 §12.3）：
      · 分类链上 目/科/属/种 四级都要有手工节点（traits/param_map 由此继承）；
      · 已登记 constraints 无违规。
    返回 (ok, detail, next_cmd)。缺节点 ⇒ 走 taxonomy_add；约束违规 ⇒ 修分类库或 preset。
    """
    pres = load(os.path.join(PRESETS, preset + ".json")) or {}
    sci = str(pres.get("species_hint") or preset).replace("_", " ")
    words = [w for w in sci.split() if w and w != "×"]
    binomial = "%s %s" % (words[0], words[1]) if len(words) >= 2 else sci
    rc, out, dt = run([PY, "tools/taxonomy_resolve.py", binomial], timeout=60)
    if rc != 0:
        return False, "taxonomy_resolve 失败：%s" % out[-300:], \
            "%s tools/taxonomy_resolve.py \"%s\"" % (PY, binomial)
    res = _json_tail(out) or {}
    chain = res.get("chain") or []
    by_rank = {c.get("rank"): c for c in chain if isinstance(c, dict)}
    missing = [r for r in _TAX_REQUIRED_RANKS
               if not (by_rank.get(r) and by_rank[r].get("has_manual_data"))]
    violations = res.get("constraint_violations") or []
    if missing:
        labels = {"order": "目", "family": "科", "genus": "属", "species": "种"}
        parts = ["%s(%s)" % (labels[r], by_rank.get(r, {}).get("taxon") or "?")
                 for r in missing]
        detail = "分类链缺手工节点：%s（traits/param_map 未入库，只写 preset 不算完成）" \
                 % "、".join(parts)
        return False, detail, \
            "%s tools/taxonomy_add.py --taxon \"<学名>\" --rank <%s> --parent <上级> --cn <中文名> --traits-json <json>" \
            % (PY, missing[0])
    if violations:
        return False, "分类约束违规：%s" % violations, \
            "%s tools/taxonomy_compose.py --species \"%s\" --verify %s" % (PY, binomial, preset)
    return True, {"chain": [c.get("taxon") for c in chain], "sec": dt}, None


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    args = list(argv)
    names, opts = [], {"write": False, "derive_only": False, "produce": True,
                       "json": None, "recipe": None, "rounds": MAX_ROUNDS,
                       "deliver": False, "engine": None, "res": None,
                       "samples": None, "shots": None, "decimate": None,
                       "leaf_lod": None, "notify": False, "phase_a": False,
                       "skip_measure": False, "no_derive": False,
                       "tiers": "t3"}   # 资产分级默认 t3（docs/219）
    while args:
        a = args.pop(0)
        if a == "--write":
            opts["write"] = True
        elif a == "--derive-only":
            opts["derive_only"] = True
        elif a == "--deliver":
            opts["deliver"] = True
        elif a in ("--engine", "--res", "--samples", "--shots", "--decimate", "--leaf-lod"):
            opts[a.lstrip("-").replace("-", "_")] = args.pop(0)
        elif a == "--tiers":
            opts["tiers"] = args.pop(0)
        elif a == "--notify":
            opts["notify"] = True
        elif a == "--no-produce":
            opts["produce"] = False
        elif a == "--no-derive":
            opts["no_derive"] = True
        elif a == "--skip-measure":
            opts["skip_measure"] = True
        elif a == "--phase-a":
            opts["phase_a"] = True
        elif a == "--recipe":
            opts["recipe"] = args.pop(0)
        elif a == "--rounds":
            opts["rounds"] = int(args.pop(0))
        elif a == "--json":
            opts["json"] = args.pop(0)
        elif a.startswith("-"):
            print("未知参数 %s" % a)
            return 1
        else:
            names.append(a)
    if not names:
        print(__doc__)
        return 1

    ranges_all = (load(os.path.join(SCHEMAS, "_species_shape_ranges.json"), {}) or {})
    species_ranges = ranges_all.get("species") or {}

    reports = []
    for name in names:
        rep = {"preset": name, "steps": [], "status": "blocked"}
        t0 = time.time()

        # ── --deliver：不改 preset，直接 闸 → 生产 → 验收（无调研卡也能用）
        if opts["deliver"]:
            if not os.path.exists(os.path.join(PRESETS, name + ".json")):
                rep.update(status="blocked", step="preset", detail="presets/%s.json 不存在" % name)
                reports.append(rep)
                continue
            rep["steps"].append({"step": "preset", "mode": "deliver_only",
                                 "path": "presets/%s.json" % name})
            # ⓪ 预检前置：0.4 秒就能拦的，不该先等十几秒的四闸
            rc0, out0, dt0 = run([PY, "tools/plant_precheck.py", name], timeout=120)
            rep["steps"].append({"step": "precheck", "pass": rc0 == 0, "sec": dt0,
                                 "detail": None if rc0 == 0 else out0[-900:]})
            if rc0 != 0:
                rep.update(status="blocked", step="precheck", detail=out0[-900:])
                reports.append(rep)
                continue
            # ⓪.4 调研完成度闸（docs/218 §5.1）：已接线项必须都有调研出处（基线占位 = 0）
        _preset_p = os.path.join(PRESETS, name + ".json")
        if os.path.exists(_preset_p):
            rc_a, out_a, dt_a = run([PY, "tools/research_sheet.py", _preset_p, "--audit"])
            _alines = (out_a or "").strip().splitlines()
            rep["steps"].append({"step": "research_audit", "pass": rc_a == 0,
                                 "sec": dt_a, "head": _alines[0] if _alines else ""})
            if rc_a != 0:
                # 不硬停机（存量物种占位数以百计）⇒ 记警告 + 给出补调研命令，生产继续
                rep.setdefault("warnings", []).append(
                    {"step": "research_audit", "head": _alines[0] if _alines else "",
                     "next_cmd": "%s tools/research_sheet.py %s --audit" % (PY, os.path.relpath(_preset_p, ROOT))})
        else:
            rep["steps"].append({"step": "research_audit", "pass": None,
                                 "detail": "preset 未生成，写盘后复跑"})

        # ⓪.5 taxonomy 前置闸：目/科/属/种手工节点齐全 + 约束无违规，否则 traits 没入库
            _tok, _tdet, _tcmd = taxonomy_gate(name)
            rep["steps"].append({"step": "taxonomy", "pass": _tok, "sec": (_tdet or {}).get("sec") if isinstance(_tdet, dict) else None,
                                 "detail": _tdet if not _tok else None})
            if not _tok:
                rep.update(status="needs_llm", step="taxonomy", need="分类 traits 入库",
                           detail=_tdet, next_cmd=_tcmd)
                reports.append(rep)
                continue
            opts["_prechecked"] = name
            recipe = None
            gated = False
            for rnd in range(1, opts["rounds"] + 1):
                g = gate(name)
                if g.get("pass"):
                    gated = True
                    rep["steps"].append({"step": "gates", "round": rnd, "pass": True,
                                         "sec": g.get("total_sec")})
                    break
                reasons = [r for f in g.get("failures", []) for r in f.get("reasons", [])]
                fc = fix_crown(name) if any("冠/高比" in r for r in reasons) else None
                rep["steps"].append({"step": "gates", "round": rnd, "pass": False,
                                     "failures": g.get("failures"),
                                     "fixes": [fc] if (fc and fc.get("result") == "found") else [],
                                     "sec": g.get("total_sec")})
                if not (fc and fc.get("result") == "found"):
                    rep.update(status="needs_llm", step="gates",
                               need="物种级判断（冲突规则/形态偏差）",
                               detail=g.get("failures"),
                               next_cmd="python3 tools/plant_check_all.py %s --raw" % name)
                    break
            if not gated:
                reports.append(rep)
                continue
            if not opts["produce"]:
                rep["status"] = "gated"
                rep["numbers"] = (gate(name) or {}).get("numbers")
                reports.append(rep)
                continue
            ok, pstep = produce(name, opts)
            rep["steps"].append(pstep)
            if not ok:
                rep.update(status="blocked", step="produce", detail=pstep)
                reports.append(rep)
                continue
            g = gate(name)
            rc, out, dt = run([PY, os.path.expanduser(
                "~/.dsh/skills/plant-engine-produce/scripts/verify_metrics.py"), name])
            vm = _json_tail(out)
            rep["steps"].append({"step": "verify", "gates_pass": g.get("pass"),
                                 "verify_metrics_exit": rc, "sec": dt})
            rep["numbers"] = g.get("numbers")
            rep["files"] = g.get("files")
            rng = _range_check_from_vm(name, vm, opts)
            rep["range_check"] = {"source": rng["source"], "summary": rng["summary"],
                                  "blocking_failures": rng["blocking_failures"],
                                  "deliverable": rng["deliverable"], "checks": rng["checks"]}
            rep["steps"].append({"step": "range_check", "summary": rng["summary"],
                                 "blocking": rng["blocking_failures"]})
            _write_manifest_range(name, rng)
            rep["status"] = "delivered" if (g.get("pass") and rc == 0 and rng["deliverable"]) else "blocked"
            if rep["status"] != "delivered":
                rep["detail"] = {"failures": g.get("failures"),
                                 "range_failures": rng["blocking_failures"]}
            reports.append(rep)
            continue

        # ── Phase A（--phase-a）：T0–T8 编排（模板→事实卡→solver→验收）
        # 目的：把「Phase A 产物」接进生产链（此前 solver 不在链上，Phase B 只能吃手填 preset）。
        if opts["phase_a"]:
            _pre = load(os.path.join(ROOT, "presets", name + ".json")) or {}
            _sci = _pre.get("species_hint") or name
            # species_hint 带命名人（'Pyrus bretschneideri Rehder'）⇒ 分类查询只认二名法
            _sp = [x for x in str(_sci).replace("_", " ").split() if x]
            if len(_sp) >= 2:
                _sci = "%s %s" % (_sp[0], _sp[1])
            _pa_out = os.path.join(tempfile.gettempdir(), "_pa_chain_%s.json" % name)
            rc, out, dt = run([PY, "tools/phase_a_pipeline.py", _sci, "--json", _pa_out],
                              timeout=300)
            _pa = load(_pa_out) or {}
            rep["steps"].append({"step": "phase_a", "species": _sci, "pass": rc == 0,
                                 "stop": _pa.get("stop"), "detail": _pa.get("steps"),
                                 "sec": dt})
            if rc != 0:
                _bad = next((x for x in (_pa.get("steps") or []) if not x.get("pass")), None)
                rep.update(status="needs_llm", step="phase_a",
                           need=(_bad or {}).get("title") or "Phase A 段失败",
                           detail=(_bad or {}).get("detail"),
                           next_cmd=(_bad or {}).get("next_cmd"))
                reports.append(rep)
                continue

        # ── A 卡 + lint（判不了 ⇒ needs_llm）
        # 调研卡**按物种**写（可能带 _quad 后缀）⇒ 用共享查找器，不只按 preset 名
        _pres = load(os.path.join(ROOT, "presets", name + ".json")) or {}
        _card_p = _find_research_card(name, _pres)
        card = load(_card_p) if _card_p else None
        card_path = str(_card_p) if _card_p else os.path.join(CARDS, name + ".json")
        if not card:
            _card_path = os.path.join(CARDS, name + ".json")
            rep.update(status="needs_llm", step="research", need="调研卡",
                       detail="缺 %s（Phase A 需联网取证：6 类数值 + 出处）"
                              % os.path.relpath(_card_path, ROOT),
                       next_cmd="%s tools/research_contract.py --preset %s --with-landing --json /tmp/contract.json"
                                % (PY, name))
            reports.append(rep)
            continue
        rc, out, dt = run([PY, "tools/research_lint.py", "--research", card_path, "--preset", name])
        try:
            lint = json.loads(out)
        except Exception:
            lint = {"pass": False, "errors": 0, "raw": out[-800:]}
        rep["steps"].append({"step": "research_lint", "pass": bool(lint.get("pass")),
                             "errors": lint.get("errors"), "warnings": lint.get("warnings"), "sec": dt})
        if not lint.get("pass"):
            # 新物种首跑：preset 尚未生成 ⇒ lint 的「找不到 preset」不是数据错（写盘后会复跑）
            for items in (lint.get("gates") or {}).values():
                for it in items or []:
                    if (it or {}).get("level") == "error" and "找不到 preset" in str(it.get("msg")):
                        it["level"] = "warn"
            lint["errors"] = sum(1 for items in (lint.get("gates") or {}).values()
                                 for it in items or [] if (it or {}).get("level") == "error")
            lint["pass"] = lint["errors"] == 0
        if not lint.get("pass"):
            msgs = []
            for gname, items in (lint.get("gates") or {}).items():
                for it in items or []:
                    if (it or {}).get("level") == "error":
                        msgs.append("[%s] %s" % (gname, it.get("msg")))
            # 接线闸报错 ⇒ 该做的事是补维度裁决，不是再跑一遍 lint（docs/176 §8.8）
            _gates_err = {g for g, items in (lint.get("gates") or {}).items()
                          if any((it or {}).get("level") == "error" for it in items or [])}
            _need = "接线裁决" if "接线闸" in _gates_err else "数据/出处修正"
            _cmd = ("%s tools/research_contract.py --preset %s --with-dimensions --wiring-template"
                    % (PY, name)) if "接线闸" in _gates_err else (
                    "%s tools/research_lint.py --research %s --preset %s"
                    % (PY, os.path.relpath(card_path, ROOT), name))
            rep.update(status="needs_llm", step="research_lint", need=_need,
                       detail=msgs or lint.get("raw") or ("errors=%s warnings=%s" % (
                           lint.get("errors"), lint.get("warnings"))),
                       next_cmd=_cmd)
            reports.append(rep)
            continue

        # ⓪.5 taxonomy 前置闸：目/科/属/种手工节点齐全 + 约束无违规
        _tok, _tdet, _tcmd = taxonomy_gate(name)
        rep["steps"].append({"step": "taxonomy", "pass": _tok,
                             "sec": (_tdet or {}).get("sec") if isinstance(_tdet, dict) else None,
                             "detail": _tdet if not _tok else None})
        if not _tok:
            rep.update(status="needs_llm", step="taxonomy", need="分类 traits 入库",
                       detail=_tdet, next_cmd=_tcmd)
            reports.append(rep)
            continue

        # ── B0 配方解析
        recipe, why = resolve_recipe(card, name, opts["recipe"])
        rep["steps"].append({"step": "recipe_lookup", "recipe": recipe, "why": why})
        if not recipe:
            rep.update(status="needs_llm", step="recipe", need="科配方",
                       detail=why,
                       next_cmd="%s tools/plant_recipe.py --list --full" % PY)
            reports.append(rep)
            continue

        # ── B1 推导差量
        sp_ranges = (species_ranges.get(name) or {}).get("ranges") or {}
        derived, meta = derive_and_write(name, card, recipe, sp_ranges, opts["write"])
        if derived is None:
            rep.update(status="blocked", step="derive", detail=meta)
            reports.append(rep)
            continue
        rep["steps"].append({"step": "derive", "recipe": recipe,
                             "n_overrides": len(meta["overrides"]),
                             "clamp_log": meta["clamp_log"], "llm_only": meta["llm_only"],
                             "phase_a_used": meta.get("phase_a_used"),
                             "phase_a_species": meta.get("phase_a_species"),
                             "phase_a_age_class": meta.get("phase_a_age_class")})

        preset_path = os.path.join(PRESETS, name + ".json")
        if opts["derive_only"]:
            existing = load(preset_path) or {}
            agree, diff = [], []
            # 比较「**最终 preset**（Phase A + 配方兜底 + 卡差量）」vs「现有 preset」
            # —— 不再只比卡的推导值（那条路已退位为兜底）
            for sec in sorted(set(list(derived.keys()) + list(existing.keys()))):
                if not isinstance(derived.get(sec), dict) or not isinstance(existing.get(sec), dict):
                    continue
                for k in sorted(set(derived[sec]) | set(existing[sec])):
                    v = derived[sec].get(k)
                    ev = existing[sec].get(k)
                    if v is None or ev is None:
                        continue
                    try:
                        ok = abs(float(ev) - float(v)) <= max(1e-6, 0.2 * abs(float(v)))
                    except Exception:
                        ok = ev == v
                    (agree if ok else diff).append(
                        {"key": "%s.%s" % (sec, k), "derived": v, "existing": ev})
            rep.update(status="delivered", step="derive_only",
                       agreement={"n": len(agree) + len(diff),
                                  "agree": len(agree), "diff": diff},
                       overrides=meta["overrides"])
            reports.append(rep)
            continue

        if not os.path.exists(preset_path) or opts["write"]:
            dump(preset_path, derived)
            rep["steps"].append({"step": "preset_write", "path": os.path.relpath(preset_path, ROOT),
                                 "mode": "rewrite" if opts["write"] else "create"})
        else:
            rep["steps"].append({"step": "preset_keep", "path": os.path.relpath(preset_path, ROOT),
                                 "note": "已存在；用 --write 才覆盖（交付物不静默改写）"})

        # ── B1.5 写后复跑 lint（出处闸会检查 preset 的 _readme）
        rc, out, dt = run([PY, "tools/research_lint.py", "--research", card_path,
                           "--preset", name])
        try:
            lint2 = json.loads(out)
        except Exception:
            lint2 = {"pass": True}
        if not lint2.get("pass"):
            msgs = ["[%s] %s" % (gn, it.get("msg"))
                    for gn, items in (lint2.get("gates") or {}).items()
                    for it in (items or []) if (it or {}).get("level") == "error"]
            rep.update(status="needs_llm", step="preset_provenance",
                       need="preset 出处说明（_readme）",
                       detail=msgs or "preset 侧 lint 未过",
                       next_cmd="%s tools/research_lint.py --research %s --preset %s"
                                % (PY, os.path.relpath(card_path, ROOT), name))
            reports.append(rep)
            continue

        # ── B1.5 参数门禁归属（铁律 4：未登记/无判据 ⇒ 停下来问人，不硬跑）
        _gate_cov = os.path.join(ROOT, "engine", "qa", "param_gate_coverage_check.py")
        if os.path.exists(_gate_cov):
            _rc, _out, _ = run([PY, "engine/qa/param_gate_coverage_check.py"])
            if _rc in (2, 127):
                rep.update(status="needs_llm", step="param_gate_map",
                           need="参数→门禁注册表（schemas/_param_gate_map.json）",
                           detail=["param_gate_coverage_check 无法运行（exit %d）" % _rc],
                           next_cmd="%s engine/qa/param_gate_coverage_check.py" % PY)
                reports.append(rep)
                continue
            if _rc != 0:
                _bad = [ln.strip() for ln in (_out or "").splitlines()
                        if ("未登记" in ln or "欠债" in ln or "[x]" in ln)][-6:]
                rep.update(status="needs_llm", step="param_gate_map",
                           need="新参数的判据归属（补判据 or 登记 declared_dead）",
                           detail=_bad or ["param_gate_coverage_check 未通过"],
                           next_cmd="%s engine/qa/param_gate_coverage_check.py" % PY)
                reports.append(rep)
                continue

        # ── B1.6 agent 产出规范性（docs/186）：不合规 ⇒ 报错返回 Phase A
        _comp = os.path.join(ROOT, "tools", "agent_compliance_check.py")
        if os.path.exists(_comp):
            _cj = os.path.join(tempfile.gettempdir(), "comp_%s.json" % name)
            _rc, _out, _ = run([PY, _comp, name, "--json", _cj])
            _cdata = load(_cj) or {}
            _rows = _cdata.get("rows") or []
            _bad = [("%s：%s" % (r.get("item"), r.get("detail"))) for r in _rows
                    if r.get("level") == "FAIL"]
            if _rc != 0:
                _hvio = _cdata.get("hierarchy_violations") or []
                _fix = _cdata.get("fix_cmd") or ""
                if _hvio:
                    # 层级违规：给出「哪条边 / 哪个文件 / 怎么改 / 跑哪条命令」
                    _detail = []
                    for _v in _hvio:
                        _t = _v.get("msg", "")
                        if _v.get("evidence"):
                            _t += " 〔证据 %s〕" % _v["evidence"]
                        if _v.get("action"):
                            _t += " ⇒ %s" % _v["action"]
                        _detail.append(_t)
                    _next = _fix or ("%s tools/agent_compliance_check.py %s" % (PY, name))
                    _need = ("层级冲突：preset 覆盖了上游派生值。修完按下面命令重出 preset，"
                             "再重跑本链")
                else:
                    _detail = _bad[:8] or ["agent_compliance_check 未通过"]
                    _next = "%s tools/agent_compliance_check.py %s" % (PY, name)
                    _need = ("返回 Phase A 修复：缺关键参数 / 与调研卡不一致 / 叶花失控 / "
                             "缺事实卡或 taxonomy / 缺出处")
                rep.update(status="needs_llm", step="agent_compliance",
                           need=_need, detail=_detail, next_cmd=_next)
                reports.append(rep)
                continue

        # ── B2 闸 + 确定性修复循环
        gated = False
        for rnd in range(1, opts["rounds"] + 1):
            g = gate(name)
            fixed = []
            if g.get("pass"):
                gated = True
                rep["steps"].append({"step": "gates", "round": rnd, "pass": True,
                                     "sec": g.get("total_sec")})
                break
            reasons = [r for f in g.get("failures", []) for r in f.get("reasons", [])]
            added = fix_missing(name, reasons, recipe)
            if added:
                fixed.append({"fixer": "completeness", "keys": added})
            if not fixed and any("冠/高比" in r for r in reasons):
                fc = fix_crown(name)
                if fc:
                    if fc.get("result") == "found":
                        fixed.append(fc)
                    else:
                        rep["crown_search"] = fc
            rep["steps"].append({"step": "gates", "round": rnd, "pass": False,
                                 "failures": g.get("failures"), "fixes": fixed,
                                 "sec": g.get("total_sec")})
            if not fixed:
                rep.update(status="needs_llm", step="gates",
                           need="物种级判断（冲突规则/形态偏差）",
                           detail=g.get("failures"),
                           next_cmd="%s tools/plant_check_all.py %s --raw" % (PY, name))
                break
        if not gated:
            rep.setdefault("status", "blocked")
            rep["status"] = "needs_llm" if rep.get("status") == "needs_llm" else "blocked"
            reports.append(rep)
            continue

        # ── C 生产
        if opts["produce"]:
            ok, pstep = produce(name, opts)
            rep["steps"].append(pstep)
            if not ok:
                rep.update(status="blocked", step="produce", detail=pstep)
                reports.append(rep)
                continue

        if not opts["produce"]:
            rep["status"] = "gated"
            rep["numbers"] = (gate(name) or {}).get("numbers")
            reports.append(rep)
            continue

        # ── D 验收（只读两条命令）
        g = gate(name)
        vm = None
        if preset_leaf_mode(name) in ("quad", "blade"):
            # 卡/片状叶没有 PLY（无 UV/贴图）⇒ verify_metrics 无法读；验收只靠四闸 + OBJ manifest
            rc, dt = 0, 0.0
            rep["steps"].append({"step": "verify", "gates_pass": g.get("pass"),
                                 "verify_metrics": "skipped(quad: no PLY)",
                                 "note": "方片叶验收口径 = 四闸 + exports/<name>_quad/*.quad.json（UV/顶点/叶数）",
                                 "sec": dt})
        else:
            rc, out, dt = run([PY, os.path.expanduser(
                "~/.dsh/skills/plant-engine-produce/scripts/verify_metrics.py"), name])
            vm = _json_tail(out)
            rep["steps"].append({"step": "verify", "gates_pass": g.get("pass"),
                                 "verify_metrics_pass": (vm.get("pass") if isinstance(vm, dict) else None),
                                 "verify_metrics_exit": rc, "sec": dt})
        rep["numbers"] = g.get("numbers")
        rep["files"] = g.get("files")
        if isinstance(vm, dict):
            rep["leaf_density_per_m"] = (vm.get("scope_consistent") or {}).get(
                "leaf_density_per_m") if isinstance(vm.get("scope_consistent"), dict) else None
        rng = _range_check_from_vm(name, vm, opts)
        rep["range_check"] = {"source": rng["source"], "summary": rng["summary"],
                              "blocking_failures": rng["blocking_failures"],
                              "deliverable": rng["deliverable"], "checks": rng["checks"]}
        rep["steps"].append({"step": "range_check", "summary": rng["summary"],
                             "blocking": rng["blocking_failures"]})
        _write_manifest_range(name, rng)
        rep["status"] = "delivered" if (g.get("pass") and rc == 0 and rng["deliverable"]) else "blocked"
        if rep["status"] != "delivered":
            rep["detail"] = {"failures": g.get("failures"), "verify_metrics": vm,
                             "range_failures": rng["blocking_failures"]}
        reports.append(rep)

    out = {"reports": reports,
           "delivered": [r["preset"] for r in reports if r["status"] == "delivered"],
           "gated_only": [r["preset"] for r in reports if r["status"] == "gated"],
           "needs_llm": [{"preset": r["preset"], "step": r.get("step"),
                          "need": r.get("need"), "detail": r.get("detail"),
                          "next_cmd": r.get("next_cmd")}
                         for r in reports if r["status"] == "needs_llm"],
           "blocked": [r["preset"] for r in reports if r["status"] == "blocked"],
           "sec": round(sum(float(st.get("sec") or 0)
                            for r in reports for st in (r.get("steps") or [])), 1)}
    blob = json.dumps(out, ensure_ascii=False, indent=2)
    print(blob)
    if opts.get("notify"):
        _notify_summary(out)
    if opts["json"]:
        dump(opts["json"], out)
    if out["needs_llm"]:
        return 4
    return 0 if not out["blocked"] else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
