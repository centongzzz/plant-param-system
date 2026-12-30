#!/usr/bin/env python3
"""lowpoly_variant · 基线 preset → 低模变体（确定性派生，无 LLM 介入）

位置：`plant_chain.produce()` 的 ⓪ precheck **之前**。先派生变体，再对变体跑 precheck / measure。

用法：
  python3 tools/lowpoly_variant.py <preset> [--line mesh|quad] [--json /tmp/v.json]
  python3 tools/lowpoly_variant.py <preset> --apply [--line mesh|quad]

派生规则（docs/198 §4.2）：
  1. 深拷贝基线全段；植物学数值（尺寸/色/器官数/叶序/密度）逐键继承，不改。
  2. 仅覆写 L5 杠杆（twig_sides / axial_spacing_mm / ribbon_*）+ 节环 node_ring_count。
  3. 线路键按 mesh/quad 成套（quad 必须 leaf.quad_tex + flower_workflow=quad
     + flower_quad_tex + flower_quad_size_mm）。
  4. 变体名：mesh → <slug>_low；quad → <slug>_quad_low。基线保留为全量参考。

退出码：0 可派生 / 2 阻塞（线路缺贴图 / 档位判不清 / 杆臂空转未声明）
"""
import json
import sys
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRESETS = ROOT / "presets"

# 档位 → L5 杠杆覆写（docs/198 §3）
TIER_LEVERS = {
    "A": dict(twig_sides=5, axial_spacing_mm=200.0,
              ribbon_diameter_mm=8.0, ribbon_axial_spacing_mm=150.0,
              node_ring_count=0),
    "B": dict(twig_sides=5, axial_spacing_mm=200.0,
              ribbon_diameter_mm=8.0, ribbon_axial_spacing_mm=150.0,
              node_ring_count=0),
    "C": dict(twig_sides=0, axial_spacing_mm=0.0,
              ribbon_diameter_mm=0.0, ribbon_axial_spacing_mm=0.0,
              node_ring_count=0),
    # D 禾本科秆：节环是真实形态，不覆写；秆不用条带
    "D": dict(ribbon_diameter_mm=0.0, ribbon_axial_spacing_mm=0.0),
}


def load(name):
    p = Path(name)
    if not p.is_absolute():
        p = p if str(p).endswith(".json") else PRESETS / (name + ".json")
        if not p.is_absolute():
            p = ROOT / p
    d = json.load(open(p, encoding="utf-8"))
    return d, p


def tier_of(st):
    """只读 stem 段判档，不猜物种名。"""
    culm = st.get("culm")
    if culm in (1, True, "1", "true"):
        return "D", "culm=1（禾本科秆）：节环真实存在，保留"
    wood = str(st.get("woodiness") or "").strip().lower()
    bo = int(st.get("branch_order") or 0)
    if wood in ("herbaceous", "herb", "herbaceous_annual") and bo <= 0:
        return "C", "草本且 branch_order=0（鳞茎/莲座/无枝）：杠杆全关"
    if wood in ("woody", "semi_woody", "ligneous") and bo >= 2:
        return "A", "木本且 branch_order≥2：主干按近景处理"
    return "B", "草本有枝 / 木本单轴：按 B 档"


def lever2_diag(st):
    """杠杆 2 是否真的生效 —— 核心静默失效点。

    `stem.py:1124` 每节 `n_seg = clip(round(节长/spacing), 6, 200)`。
    间距大于「节长/6」时 round 得到 <6，被下限夹回 6 ⇒ 每节仍 6 圈，杠杆 2 空转。
    """
    ref = float(st.get("ref_length_mm") or 0)
    axl = float(st.get("axis_length") or 1)
    n = int(st.get("internode_count") or 0)
    sp = float(st.get("axial_spacing_mm") or 0)
    if not (ref > 0 and n > 0):
        return None
    seg = ref * axl / n
    if sp < 0:
        return dict(seg_mm=seg, spacing=sp, active=True, rings_per_node=None,
                    total_rings=None,
                    note="自适应密度（-1）：主干环位按曲率贪心反算，节点并入环位，不受「节长/6」下限夹取（docs/193 §2.11）")
    if sp <= 0:
        return dict(seg_mm=seg, spacing=sp, active=False, rings_per_node=None,
                    total_rings=None, note="杠杆2 关闭（0）：走旧行为（每节自适应 6+ 圈）")
    raw = seg / sp
    eff = int(min(200, max(6, round(raw))))
    total = eff * n
    if raw < 6:
        return dict(seg_mm=seg, spacing=sp, active=False, rings_per_node=eff,
                    total_rings=total,
                    note="空转：节长 %.1fmm ÷ 间距 %.1fmm = %.2f < 6 ⇒ 被 clip 下限吃回 %d 圈/节"
                         "（共 %d 圈）。要使它生效，间距须 ≤ %.1fmm，或减少 internode_count"
                         % (seg, sp, raw, eff, total, seg / 6.0))
    return dict(seg_mm=seg, spacing=sp, active=True, rings_per_node=eff,
                total_rings=total, note="生效：%d 圈/节，共 %d 圈" % (eff, total))


def card_granularity(d):
    """花卡粒度：多头花序（capitulum/umbel/corymb/raceme…）quad 化时，
    一张卡代表**整个花序**，尺寸必须覆盖花序直径，否则卡比花托还小。
    """
    inf = d.get("inflorescence") or {}
    t = str(inf.get("inflorescence_type") or "").strip().lower()
    fc = int(inf.get("flower_count") or 0)
    R = float(inf.get("capitulum_radius_mm") or 0)
    size = d.get("flower_quad_size_mm")
    if str(d.get("flower_workflow") or "").lower() != "quad" or t == "" or fc <= 1:
        return None
    if size is None:
        return dict(inflorescence=t, flower_count=fc, size_mm=None,
                    note="多头花序 + quad，但 flower_quad_size_mm 未写 ⇒ 回落 30mm")
    size = float(size)
    note = "一卡 = 一头花序（%s，%d 朵小花）" % (t, fc)
    bad = False
    if t == "capitulum" and R > 0 and size < 2.0 * R:
        bad = True
        note += "；但卡高 %.1fmm < 花托直径 %.1fmm ⇒ 卡比花托还小，必错" % (size, 2 * R)
    return dict(inflorescence=t, flower_count=fc, size_mm=size, bad=bad, note=note)


def line_keys(d):
    """quad 线路三键成套检查（缺一个就静默降级）。"""
    lf = d.get("leaf") or {}
    blockers = []
    lmode = str(lf.get("leaf_mode") or "mesh").lower()
    if lmode == "quad" and not (lf.get("quad_tex") or lf.get("quad_texture")):
        blockers.append("leaf_mode=quad 但没有 leaf.quad_tex（方片无图）")
    fwf = str(d.get("flower_workflow") or "").strip().lower()
    fq = d.get("flower_quad_tex") or (d.get("flower") or {}).get("quad_tex")
    fsz = d.get("flower_quad_size_mm")
    fm = str(d.get("flower_mode") or "").strip().lower()
    if fm == "none":
        if fq or fsz or fwf == "quad":
            blockers.append("flower_mode=none 但残留花方片键（必死配置）")
    elif (fq or fsz) and fwf not in ("quad", "lowpoly"):
        blockers.append("有花方片贴图/尺寸，但 flower_workflow 未显式选择 quad/lowpoly")
    return blockers


def derive(d, slug, line):
    st = dict(d.get("stem") or {})
    tier, why = tier_of(st)
    plan = dict(TIER_LEVERS[tier])
    l2 = lever2_diag(st)
    cg = card_granularity(d)
    blockers = list(line_keys(d))
    warns = []

    if line == "quad":
        lf = d.get("leaf") or {}
        if str(lf.get("leaf_mode") or "").lower() != "quad":
            blockers.append("请求 quad 变体，但基线 leaf.leaf_mode 不是 quad")
        if cg and cg.get("bad"):
            blockers.append(cg["note"])
    if l2 and not l2["active"] and l2["spacing"] > 0:
        warns.append("[杠杆2] " + l2["note"])

    # 杠杆2 取值按实际节长算：固定 200 对短节物种反而更空转
    _seg = (l2 or {}).get("seg_mm")
    _n = int(st.get("internode_count") or 0)
    if _seg and tier in ("A", "B") and "axial_spacing_mm" in plan:
        _spmax = _seg / 6.0            # 下限 6 圈 ⇒ 间距上限 = 节长/6
        if _spmax < 15.0:
            # 间距小到没有工程意义：每节恒 6 圈的硬下限，杠杆 2 对本物种无效
            plan["axial_spacing_mm"] = 0.0
            warns.append("[杠杆2] 节长仅 %.1fmm ⇒ 间距上限 %.1fmm，杠杆2 对本物种无意义"
                         "（每节恒 6 圈 / 共 %d 圈）。降环只能改 internode_count（当前 %d 节）"
                         % (_seg, _spmax, 6 * _n, _n))
        else:
            plan["axial_spacing_mm"] = round(min(200.0, _spmax), 1)

    # 节环：D 档保留；其余档写 0（若基线显式写了非 0，也给 warn）
    if tier != "D":
        cur = st.get("node_ring_count")
        if cur is not None and int(cur) != 0:
            warns.append("[节环] 基线 node_ring_count=%s，低模变体将覆写为 0（若志书确认有节环，请改档或保留 D）" % cur)
    else:
        plan.pop("node_ring_count", None)

    return {
        "preset": slug, "line": line, "tier": tier, "tier_reason": why,
        "segment_mm": (l2 or {}).get("seg_mm"), "lever2": l2,
        "card": cg, "overrides": plan, "blockers": blockers, "warns": warns,
        "ok": not blockers,
        "variant_name": "%s%s_low" % (slug, "_quad" if line == "quad" else ""),
    }


def render(r):
    o = ["lowpoly_variant · %s（线路 %s，未落盘）" % (r["preset"], r["line"]), ""]
    o.append("档位判定：%s —— %s" % (r["tier"], r["tier_reason"]))
    if r["segment_mm"]:
        o.append("单节长：%.1f mm" % r["segment_mm"])
    if r["lever2"]:
        o.append("杠杆2：%s" % r["lever2"]["note"])
    if r["card"]:
        o.append("花卡：%s" % r["card"]["note"])
    o.append("")
    o.append("覆写键（其余全部继承基线）：")
    for k, v in r["overrides"].items():
        o.append("  stem.%s = %s" % (k, v))
    o.append("")
    o.append("变体名：%s" % r["variant_name"])
    if r["blockers"]:
        o.append("")
        o.append("阻塞 %d 项 ✗  先修，不要往下走：" % len(r["blockers"]))
        for b in r["blockers"]:
            o.append("  ✗ " + b)
    if r["warns"]:
        o.append("")
        for w in r["warns"]:
            o.append("  ⚠ " + w)
    o.append("")
    o.append("结论：" + ("可派生 ✓" if r["ok"] else "阻塞 ✗"))
    return "\n".join(o)


def apply_variant(d, slug, r):
    out = deepcopy(d)
    st = out.setdefault("stem", {})
    for k, v in r["overrides"].items():
        st[k] = v
    # 新派生变体默认实体低模花；保留叶片 quad，花朵不再默认走花卡或高模。
    out["flower_workflow"] = "lowpoly"
    out.pop("flower_lowpoly", None)
    p = PRESETS / (r["variant_name"] + ".json")
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return p


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__)
        return 2
    name = argv[0]
    do_apply = "--apply" in argv
    line = "mesh"
    if "--line" in argv:
        line = argv[argv.index("--line") + 1]
    d, path = load(name)
    slug = path.stem
    lf = d.get("leaf") or {}
    if "--line" not in argv and str(lf.get("leaf_mode") or "").lower() == "quad":
        line = "quad"
    r = derive(d, slug, line)
    print(render(r))
    if "--json" in argv:
        jp = argv[argv.index("--json") + 1]
        Path(jp).write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
        print("\n[report] %s" % jp)
    if do_apply:
        if not r["ok"]:
            print("\n阻塞未清，拒绝落盘。")
            return 2
        p = apply_variant(d, slug, r)
        print("\n✓ 变体已写出：%s" % p.relative_to(ROOT))
        print("  下一步：python3 tools/plant_precheck.py %s" % r["variant_name"])
    return 0 if r["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
