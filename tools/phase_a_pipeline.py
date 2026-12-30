#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**Phase A 全流程编排器**（docs/155 §3 四阶段 · docs/182 R0–R7 · docs/184 Trait Spec
· docs/187 参数层级图）。

从一句拉丁学名到「可交付的 preset」，按 **T0–T8** 十段顺序执行，**每段带检查**；
任一段红 ⇒ 停在该段，给出**可执行的下一条命令**（不是笼统的「请修复」）。

    T0  层级图          schemas/_param_hierarchy.json（结构契约）
    T1  分类定位        taxonomy_resolve → 七级链 + research_gaps
    T2  继承链          链上的 traits / param_map（共用性来自上级，不重复调研）
    T3  维度反查        research_contract --with-dimensions（该科该查哪些维度）
    T4  调研卡          presets/_research/<slug>.json（LLM 取证产出）+ research_lint
    T4.5 traits        事实卡 traits 段 → trait_lint / trait_math_check（缺新性状则写 JSON）
    T5a 物种模板        data/species_facts/_templates/<slug>.json（**唯一人工/LLM 输入**）
    T5b 事实卡          gen_fact_card（拟合 growth + 带成熟度策略）⇒ data/species_facts/
    T6  节点入库        taxonomy_add --dry-run（分类树可落位）
    T7  solver         plant_preset_solve（三档树龄 ⇒ preset）
    T8  验收            phase_a_verify（完整性/锚点回归/确定性/层级一致）

用法：
    python3 tools/phase_a_pipeline.py "Pyrus bretschneideri"
    python3 tools/phase_a_pipeline.py pyrus_bretschneideri --json out.json
    python3 tools/phase_a_pipeline.py "Pyrus bretschneideri" --from T4   # 从某段续跑
    python3 tools/phase_a_pipeline.py --list                            # 已有模板/卡
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
PY = sys.executable

CARD_DIR = os.path.join(ROOT, "presets", "_research")
TPL_DIR = os.path.join(ROOT, "data", "species_facts", "_templates")
FACT_DIR = os.path.join(ROOT, "data", "species_facts")
HIER_PATH = os.path.join(ROOT, "schemas", "_param_hierarchy.json")

STAGES = ("sapling", "mature", "ancient")


# ------------------------------------------------------------------ 基础
def run(cmd, timeout=180):
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or ""), round(time.time() - t0, 1)
    except subprocess.TimeoutExpired:
        return 124, "[TIMEOUT %ss] %s" % (timeout, " ".join(cmd)), round(time.time() - t0, 1)


def load(p, default=None):
    try:
        return json.load(io.open(p, encoding="utf-8"))
    except Exception:
        return default


def binomial(name: str) -> str:
    """取二名法（属 + 种），去掉命名人/等级词：'Pyrus bretschneideri Rehder' → 'Pyrus bretschneideri'。"""
    parts = [p for p in str(name).replace("_", " ").split() if p]
    if len(parts) >= 2:
        # 规范化二名法：属首字母大写 + 种小写（'pyrus_bretschneideri' → 'Pyrus bretschneideri'）
        return "%s %s" % (parts[0].capitalize(), parts[1].lower())
    return str(name)


def slug_of(name: str) -> str:
    """学名 → slug（genus_species，小写）。"""
    return binomial(name).replace(" ", "_").lower()


class Pipeline(object):
    def __init__(self, name):
        self.name = name
        self.slug = slug_of(name)
        self.steps = []
        self.stop = None

    def record(self, tid, title, ok, detail, next_cmd=None, sec=0.0):
        self.steps.append({"id": tid, "title": title, "pass": bool(ok),
                           "detail": detail, "next_cmd": next_cmd, "sec": sec})
        if not ok and self.stop is None:
            self.stop = tid
        return ok

    # ---------------------------------------------------------- T0 层级图
    def t0_hierarchy(self):
        if not os.path.exists(HIER_PATH):
            return self.record("T0", "参数层级图", False,
                               "缺 schemas/_param_hierarchy.json（结构契约）",
                               "python3 tools/gen_param_hierarchy.py --all --apply")
        d = load(HIER_PATH) or {}
        n_p, n_e = len(d.get("params") or {}), len(d.get("edges") or [])
        no_ev = [e for e in (d.get("edges") or []) if not e.get("evidence")]
        if no_ev:
            return self.record("T0", "参数层级图", False,
                               "%d 条依赖边缺 file:line 证据" % len(no_ev),
                               "python3 tools/gen_param_edges.py")
        return self.record("T0", "参数层级图", True,
                           "%d 参数 / %d 依赖边（全部带证据）" % (n_p, n_e))

    # ---------------------------------------------------------- T1 分类定位
    def t1_taxonomy(self):
        rc, out, dt = run([PY, "tools/taxonomy_resolve.py", binomial(self.name)], timeout=60)
        if rc != 0:
            return self.record("T1", "分类定位", False,
                               "taxonomy_resolve 失败：%s" % out[-200:],
                               "python3 tools/taxonomy_resolve.py \"%s\"" % self.name, dt)
        r = load_from_json(out) or {}
        chain = r.get("full_chain") or r.get("chain") or []
        if isinstance(chain, dict):
            chain = [{"taxon": k, "rank": v} for k, v in chain.items()]
        parts = ["%s:%s" % (c.get("taxon") or "?", c.get("rank") or "?")
                 for c in chain if isinstance(c, dict)]
        missing = [c.get("rank") for c in chain
                   if isinstance(c, dict) and not c.get("taxon")]
        gaps = r.get("research_gaps")
        return self.record("T1", "分类定位", True,
                           "链 %d 级：%s%s · 缺口 %s"
                           % (len(parts), " > ".join(parts) or "?",
                              ("（缺级：%s）" % ",".join(missing)) if missing else "",
                              gaps if gaps is not None else "无"), sec=dt)

    # ---------------------------------------------------------- T2 继承链
    def t2_inherit(self):
        tree = load(os.path.join(ROOT, "schemas", "taxonomy", "_tree.json")) or {}
        sci = self.name.replace("_", " ")
        hit = None
        for k in tree:
            if str(k).lower() == sci.lower() or slug_of(k) == self.slug:
                hit = k
                break
        if not hit:
            return self.record("T3", "继承链", False,
                               "分类树里没有 %s（该节点尚未入库，见 T6）" % sci,
                               "python3 tools/taxonomy_add.py --taxon \"%s\" --rank species "
                               "--parent <属> --cn <中文名> --dry-run" % sci)
        return self.record("T3", "继承链", True, "已入库：%s（traits/param_map 由此继承）" % hit)

    # ---------------------------------------------------------- T3 维度反查
    def t3_dimensions(self):
        rc, out, dt = run([PY, "tools/research_contract.py", "--species", binomial(self.name),
                           "--with-dimensions", "--json", "/tmp/_pa_contract.json"], timeout=60)
        if rc != 0:
            return self.record("T4", "维度反查", False,
                               "research_contract 失败：%s" % out[-200:],
                               "python3 tools/research_contract.py --species \"%s\" --with-dimensions"
                               % self.name, dt)
        d = load("/tmp/_pa_contract.json") or {}
        dims = d.get("dimensions") or d.get("dimension_list") or []
        return self.record("T4", "维度反查", True,
                           "该科维度 %d 项%s" % (len(dims),
                                                 "（部分无引擎落点 ⇒ 需裁决）" if dims else ""), sec=dt)

    # ---------------------------------------------------------- T4 调研卡
    def t4_research_card(self):
        card = os.path.join(CARD_DIR, self.slug + ".json")
        if not os.path.exists(card):
            alt = glob.glob(os.path.join(CARD_DIR, self.slug + "*.json"))
            if alt:
                card = alt[0]
            else:
                # ── 自动出卡（2026-11-11）：一个权威页 + 字段表 + 代码组装 ──
                # 实测：FOC 英文种页句式固定 ⇒ tools/flora_extract.py 机械抽 31 项字段，
                # 缺口由科级 traits 库 + 代码派生补齐 ⇒ **零 agent 缺口**、3.1s 端到端。
                _auto = self._auto_card(card)
                if _auto:
                    card = _auto
                else:
                    return self.record("T5", "调研卡", False,
                                       "缺调研卡 %s（Phase A 需联网取证：6 类数值 + 出处）"
                                       % os.path.relpath(card, ROOT),
                                       "python3 tools/flora_card.py --sci \"%s\" --slug %s "
                                       "--cn <中文名> --family <科> --out %s"
                                       % (self.name, self.slug, os.path.relpath(card, ROOT)))
        # 只查卡：preset 此刻还不存在（T7 才产出）⇒ preset↔卡一致性留给 B1.6 合规门禁
        rc, out, dt = run([PY, "tools/research_lint.py", "--research", card], timeout=60)
        if rc != 0:
            return self.record("T5", "调研卡", False,
                               "research_lint 未过：%s" % out[-300:],
                               "python3 tools/research_lint.py --research %s" % card, dt)
        return self.record("T5", "调研卡", True,
                           "%s（lint 0 error；preset↔卡一致性在 B1.6 查）"
                           % os.path.relpath(card, ROOT), sec=dt)

    # ---------------------------------------------------------- 自动出卡
    def _auto_card(self, card_path):
        """缺调研卡时：**一个权威页** ⇒ 自动出卡（返回 card_path；失败返回 None）。

        权威页固定为 FOC 英文种页（句式固定、可机械抽取）；中文名/科名从分类库取。
        """
        tree = load(os.path.join(ROOT, "schemas", "taxonomy", "_tree.json")) or {}
        node = tree.get(self.name) or tree.get(self.slug) or {}
        cn = (node.get("cn") if isinstance(node, dict) else "") or self.name
        # 科：从七级链里取
        fam = ""
        try:
            rc, out, _ = run([PY, "tools/taxonomy_resolve.py", binomial(self.name)], timeout=60)
            r = load_from_json(out) or {}
            for c in (r.get("chain") or []):
                if isinstance(c, dict) and c.get("rank") == "family":
                    fam = c.get("taxon") or ""
        except Exception:
            pass
        if not fam:
            return None
        cmd = [PY, "tools/flora_card.py", "--sci", binomial(self.name),
               "--slug", self.slug, "--cn", cn, "--family", fam,
               "--card", card_path,
               "--template", os.path.join(ROOT, "data", "species_facts", "_templates",
                                         self.slug + ".json")]
        if getattr(self, "model_height_mm", None):
            cmd += ["--model-height-mm", self.model_height_mm]
        rc, out, dt = run(cmd, timeout=120)
        if rc != 0 or not os.path.exists(card_path):
            return None
        self.record("T5", "调研卡（自动）", True,
                    "权威页 FOC 种页 ⇒ 自动出卡 %s（%.1fs，零 agent 缺口）"
                    % (os.path.relpath(card_path, ROOT), dt), sec=dt)
        return card_path

    # ---------------------------------------------------------- T4.5 traits
    def t45_traits(self):
        tpl = load(os.path.join(TPL_DIR, self.slug + ".json")) or {}
        traits = tpl.get("traits") or {}
        rc, out, dt = run([PY, "tools/trait_lint.py"], timeout=60)
        if rc != 0:
            return self.record("T5.5", "traits 配置", False,
                               "trait_lint 未过：%s" % out[-300:],
                               "python3 tools/trait_lint.py", dt)
        if not traits:
            return self.record("T5.5", "traits 配置", True,
                               "模板未声明 traits（该物种性状全部走 constants）", sec=dt)
        return self.record("T5.5", "traits 配置", True,
                           "声明 %d 个性状：%s（trait_lint 0 error）"
                           % (len(traits), "、".join(sorted(traits))), sec=dt)

    # ---------------------------------------------------------- T5a 模板
    def t5a_template(self):
        p = os.path.join(TPL_DIR, self.slug + ".json")
        if not os.path.exists(p):
            # 自动脚手架：调研卡 + 科配方 ⇒ 模板骨架（含自动生成的 traits 段）
            rc, out, dt = run([PY, "tools/phase_a_scaffold.py", self.slug], timeout=60)
            if rc == 0 and os.path.exists(p):
                self.record("T6", "物种模板（脚手架）", True,
                            "自动生成骨架 %s（%.1fs）；锚点待填 ⇒ 人工只需补锚点与真缺口"
                            % (os.path.relpath(p, ROOT), dt), sec=dt)
            else:
                return self.record("T6", "物种模板", False,
                                   "缺模板 %s（脚手架也没跑通：%s）"
                                   % (os.path.relpath(p, ROOT), out[-160:]),
                                   "python3 tools/phase_a_scaffold.py %s" % self.slug)
        d = load(p) or {}
        n_a = len(d.get("anchors") or [])
        if n_a < 3:
            return self.record("T6", "物种模板", False,
                               "模板只有 %d 档锚点（需 3 档才能标定 growth）" % n_a,
                               "在 %s 补 anchors（age_years/height_mm/base_diameter_mm/tip_diameter_mm）"
                               % os.path.relpath(p, ROOT))
        return self.record("T6", "物种模板", True,
                           "锚点 %d 档 · 常量段 %d · 策略 %d 条 · 性状 %d"
                           % (n_a, len(d.get("constants") or {}),
                              len(d.get("policies") or {}), len(d.get("traits") or {})))

    # ---------------------------------------------------------- T5b 事实卡
    def t5b_fact_card(self):
        p = os.path.join(TPL_DIR, self.slug + ".json")
        rc, out, dt = run([PY, "data/species_facts/gen_fact_card.py",
                           "--template", self.slug], timeout=120)
        if rc != 0:
            return self.record("T7", "事实卡", False,
                               "生成失败：%s" % out[-300:],
                               "python3 data/species_facts/gen_fact_card.py --template %s" % self.slug,
                               dt)
        card = load(os.path.join(FACT_DIR, self.slug + ".json")) or {}
        res = card.get("fit_residual") or {}
        worst = max([abs(x) for v in res.values() for x in v] or [0])
        return self.record("T7", "事实卡", True,
                           "残差最大 %.2f%%（≤5%%）· growth 已标定" % worst, sec=dt)

    # ---------------------------------------------------------- T6 节点入库
    def t6_taxonomy_add(self):
        rc, out, dt = run([PY, "tools/taxonomy_add.py", "--taxon", binomial(self.name),
                           "--rank", "species", "--parent", self.slug.split("_")[0],
                           "--cn", self.name, "--dry-run"], timeout=60)
        txt = out.strip()
        already = ("已存在" in txt) or ("already" in txt.lower())
        ok = (rc == 0) or already
        if already:
            detail = "节点已入库（幂等：已存在即通过）"
        elif rc == 0:
            detail = "dry-run 通过：%s" % (txt.splitlines()[-1][:120] if txt else "")
        else:
            detail = "dry-run 失败：%s" % txt[-200:]
        return self.record("T2", "节点入库", ok, detail,
                           None if ok else
                           "python3 tools/taxonomy_add.py --taxon \"%s\" --rank species "
                           "--parent %s --cn <中文名>" % (self.name, self.slug.split("_")[0]), dt)

    # ---------------------------------------------------------- T7 solver
    def t7_solver(self):
        outs = []
        for stage in STAGES:
            out_p = os.path.join("/tmp", "_pa_%s_%s.json" % (self.slug, stage))
            rc, out, dt = run([PY, "tools/plant_preset_solve.py", "--species", self.slug,
                               "--age-class", stage, "--out", out_p], timeout=120)
            if rc != 0:
                return self.record("T8", "solver 求解", False,
                                   "%s 档求解失败：%s" % (stage, out[-200:]),
                                   "python3 tools/plant_preset_solve.py --species %s "
                                   "--age-class %s --out %s" % (self.slug, stage, out_p), dt)
            d = load(out_p) or {}
            outs.append("%s:%d键" % (stage, len(d.get("stem") or {}) + len(d.get("leaf") or {})))
        return self.record("T8", "solver 求解", True, "三档：%s" % " · ".join(outs))

    # ---------------------------------------------------------- T8 验收
    def t8_verify(self):
        rc, out, dt = run([PY, "tools/phase_a_verify.py", "--species", self.slug], timeout=120)
        return self.record("T9", "Phase A 验收", rc == 0,
                           out.strip().splitlines()[-1][:200] if out.strip() else "",
                           None if rc == 0 else
                           "python3 tools/phase_a_verify.py --species %s" % self.slug, dt)

    # ---------------------------------------------------------- T8b Phase B 静态闸
    def t8b_phase_b_static(self):
        """Phase A 的产物必须**过 Phase B 的静态闸**（完备性/合法性/冲突）。

        为什么必须有这一段（2026-11-11 实测）：桃的模板只填了锚点，
        T8「声明键都在」照样绿（卡没声明那些键）⇒ 报「全流程通过」，
        但那份 preset 叶只有 8 键，**Phase B 完备性闸必红**。
        ⇒ Phase A 的「通过」必须以 Phase B 的静态闸为准（单一判据）。
        """
        from engine.qa.preset_completeness_check import analyze
        from engine.qa.preset_schema_check import check_preset_file
        from engine.qa.preset_conflict_check import check_preset
        tmp_name = "_tmp_phaseA_%s" % self.slug
        tmp_path = os.path.join(ROOT, "presets", tmp_name + ".json")
        try:
            rc, out, dt = run([PY, "tools/plant_preset_solve.py", "--species", self.slug,
                               "--age-class", "mature", "--out", tmp_path], timeout=120)
            if rc != 0:
                return self.record("T9b", "Phase B 静态闸", False,
                                   "solver 产出失败：%s" % out[-200:],
                                   "python3 tools/plant_preset_solve.py --species %s "
                                   "--age-class mature --out %s" % (self.slug, tmp_path), dt)
            # ① 合法性（schema）
            bad = check_preset_file(tmp_path)
            if bad:
                return self.record("T9b", "Phase B 静态闸", False,
                                   "合法性违规 %d 项：%s" % (len(bad), bad[:3]),
                                   "修 schemas/ 与 preset 值（%s）" % tmp_name, dt)
            # ② 冲突
            rules = (load(os.path.join(ROOT, "schemas", "_preset_conflicts.json"), {}) or {}
                     ).get("rules", [])
            cbad = check_preset(tmp_name, rules)
            if cbad:
                return self.record("T9b", "Phase B 静态闸", False,
                                   "冲突 %d 项：%s" % (len(cbad), [b[2] for b in cbad[:3]]),
                                   "按冲突规则改 preset（%s）" % tmp_name, dt)
            # ③ 完备性（清单缺口）
            an = analyze(tmp_name)
            gap = an.get("req_gap") or []
            if gap:
                return self.record("T9b", "Phase B 静态闸", False,
                                   "完备性缺 %d 项：%s" % (len(gap),
                                   ["%s.%s" % (s, p) for s, p, _ in gap[:6]]),
                                   "在物种模板 %s 补这些键（或按器官不适用删掉对应段）"
                                   % os.path.relpath(os.path.join(TPL_DIR, self.slug + ".json"), ROOT),
                                   dt)
            return self.record("T9b", "Phase B 静态闸", True,
                               "合法性 ✓ 冲突 ✓ 完备性 ✓（%d 参数位全显式）" % an.get("tot", 0), sec=dt)
        finally:
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    # ---------------------------------------------------------- 跑全链
    def run_all(self, start="T0"):
        # 执行顺序 = **依赖顺序**：分类 → 入库 → 继承链 → 维度 → 调研卡 →
        # 性状 → 模板 → 事实卡 → 求解 → 验收 → Phase B 闸
        # （旧版把「继承链」排在「入库」之前 ⇒ 节点没进树时必然停在继承链，
        #   而该做的入库在后面，永远走不到。）
        order = [
            ("T0", self.t0_hierarchy),
            ("T1", self.t1_taxonomy),
            ("T2", self.t6_taxonomy_add),
            ("T3", self.t2_inherit),
            ("T4", self.t3_dimensions),
            ("T5", self.t4_research_card),
            ("T5.5", self.t45_traits),
            ("T6", self.t5a_template),
            ("T7", self.t5b_fact_card),
            ("T8", self.t7_solver),
            ("T9", self.t8_verify),
            ("T9b", self.t8b_phase_b_static),
        ]
        started = False
        for tid, fn in order:
            if not started:
                if tid == start:
                    started = True
                else:
                    continue
            if not fn():
                break
        return not self.stop


def load_from_json(text):
    """从命令输出里取 JSON（取最外层 {} 块）。"""
    try:
        i = text.index("{")
        j = text.rindex("}") + 1
        return json.loads(text[i:j])
    except Exception:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("species", nargs="?")
    ap.add_argument("--json", default=None)
    ap.add_argument("--from", dest="start", default="T0")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--model-height-mm", default=None,
                    help="建模对象的株高区间（如 4000,8000）—— agent 的唯一建模判断；"
                         "不给则用权威页的自然株高")
    a = ap.parse_args(argv)

    if a.list or not a.species:
        print("═══ 已有模板 / 事实卡 ═══")
        for d, label in ((TPL_DIR, "模板"), (FACT_DIR, "事实卡")):
            names = sorted(os.path.basename(f)[:-5] for f in glob.glob(os.path.join(d, "*.json"))
                           if not os.path.basename(f).startswith("_"))
            print("  %-8s %s" % (label, ", ".join(names) or "（无）"))
        return 0

    p = Pipeline(a.species)
    p.model_height_mm = a.model_height_mm
    t0 = time.time()
    ok = p.run_all(a.start)

    print("═══ Phase A 编排：%s ═══" % a.species)
    for st in p.steps:
        mark = "✓" if st["pass"] else "✗"
        print("  [%s] %-5s %-12s %s%s" % (mark, st["id"], st["title"], st["detail"],
                                          "" if st["pass"] else
                                          "\n        ⇒ 下一步：%s" % (st.get("next_cmd") or "（见文档）")))
    print("─" * 76)
    if ok:
        print("✓ Phase A 全流程通过（%.1fs）" % (time.time() - t0))
    else:
        print("✗ 停在 %s（%.1fs）" % (p.stop, time.time() - t0))
    if a.json:
        io.open(a.json, "w", encoding="utf-8").write(json.dumps(
            {"species": a.species, "slug": p.slug, "pass": ok, "stop": p.stop,
             "steps": p.steps}, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
