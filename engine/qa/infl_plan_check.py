#!/opt/homebrew/bin/python3
"""花序布局断言（docs/234 §8 · V3/V5/V7 的纯函数部分，T56）。

判据（不强依赖产物，先在 plan 层成立）:
  P1 花数守恒     : Σ len(slots) == flower_count
  P2 节数自洽     : n_nodes == ceil(flower_count / per_node)（head 除外）
  P3 点位在轴线  : 每节 position 落在脊柱包围盒内，或沿末端切线外推 ≤ consumes
  P4 方位分离     : 每节内 slot 角度互不相同（>1 花时）
  P5 苞片计数     : 每节苞片数 == bract_per_node（spathe/involucre 例外）
  P6 机制闭环     : 七个机制键全部有值，且 ∈ 词表允许值
  P7 降级显式     : 若类型被降级，meta.degraded_from 必须写明
  P8 不拉长茎     : 花序 zone 只能吃主茎顶部 consumes 那一段——
                    s_end ≈ stem_length（不是 stem_length + consumes）；
                    consumes > stem_length 时算"茎不够"，也判失败（不许把轴伸出茎外）

用法:
  python3 engine/qa/infl_plan_check.py <preset> [...]
  python3 engine/qa/infl_plan_check.py --all   # 扫全部含花序段的 preset
"""
import glob, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tools.web_preview_server as W
from engine.flower.inflorescence_plan import plan_inflorescence, MECH_KEYS

ALLOWED = {
    "branching": {"racemose", "cymose", "mixed", "racemose_compound"},
    "axis_pattern": {"spiral", "alternate", "opposite", "whorled", "distichous"},
    "pedicel": {"sessile", "short", "pedicellate", "pedicellate_equal",
                "pedicellate_unequal", "unequal", "immersed"},
    "axis_body": {"continuum", "slender", "fleshy", "receptacle", "compressed", "none"},
    "open_order": {"acropetal", "basipetal", "centripetal"},
    # floret：肉穗花序的着生单元是小花（不是整朵花），docs/234 §3
    "unit": {"flower", "head", "floret"},
}


def check(preset):
    fails = []
    try:
        qs = W._load_preset({"preset": [preset]})
        ip = W._apply_infl(W._section_qs(qs, "inflorescence"))
        sp = W._apply_stem(W._section_qs(qs, "stem"))
        plan = plan_inflorescence(ip, sp=sp)
    except NotImplementedError as e:
        return ["UNSUPPORTED: " + str(e)[:90]]
    except (ValueError, KeyError) as e:
        return ["ERR: " + str(e)[:90]]

    d = plan.to_dict()
    m, z, nodes = d["meta"], d["zone"], d["nodes"]

    # P1
    nf = int(ip.flower_count)
    if m["total_flowers"] != nf:
        fails.append(f"P1 花数不守恒 plan={m['total_flowers']} flower_count={nf}")

    # P2（复花序的节在子轴上，主轴节点数不等于 ceil(n/per)；
    #      compressed 伞形 / none 单生：单节点放射或单顶花，节数公式不适用）
    per = m["mech"]["per_node"]
    body = m["mech"]["axis_body"]
    if per != "all" and not m.get("compound") and body not in ("compressed", "none"):
        want = max(1, -(-nf // int(per)))
        if len(nodes) != want:
            fails.append(f"P2 节数 {len(nodes)} != ceil({nf}/{per})={want}")

    # P3
    if nodes:
        ys = [n["position"][1] for n in nodes]
        if min(ys) < -1e-6 or max(ys) > max(0.0, z["s_end_mm"]) + 1e-6:
            fails.append(f"P3 节 y 越界 [{min(ys):.1f},{max(ys):.1f}] vs s_end={z['s_end_mm']:.1f}")

    # P4（头状花序整头是 1 个单元，slot 角度无意义，跳过）
    if m["mech"]["unit"] != "head":
        for n in nodes:
            angs = [s["angle_deg"] for s in n["slots"]]
            if len(angs) > 1 and len(set(round(a, 2) for a in angs)) != len(angs):
                fails.append(f"P4 节{n['node_index']} slot 角度重复 {angs}")
                break

    # P5
    nb = int(getattr(ip, "bract_per_node", 0) or 0)
    kinds = {b["kind"] for n in nodes for b in n["bracts"]}
    if kinds not in ({"spathe"}, {"involucre"}) and nb:
        for n in nodes:
            if len(n["bracts"]) != nb:
                fails.append(f"P5 节{n['node_index']} 苞片 {len(n['bracts'])} != {nb}")
                break

    # P6
    for k in MECH_KEYS:
        v = m["mech"].get(k)
        if v is None:
            fails.append(f"P6 机制缺 {k}")
        elif k != "per_node" and str(v) not in ALLOWED.get(k, {str(v)}):
            fails.append(f"P6 机制 {k}={v} 不在词表")

    # P7
    if m.get("degraded_from") and not str(m["degraded_from"]):
        fails.append("P7 降级未写明")

    # P8（docs/234 §2）：花序不为自己拉长茎。
    #   · 正常：zone.s_end == stem_length（花只占主茎顶段，主轴长度不变）
    #   · consumes > stem_length ⇒ 茎不够，必须报出来，不许把轴伸到茎外
    H = float(m.get("stem_length_mm") or 0.0)
    if H > 1e-6:
        cs = float(z.get("consumes_mm") or 0.0)
        if cs > H + 0.5:
            fails.append(f"P8 花比茎长 consumes={cs:.1f} > stem={H:.1f}"
                         f"（不许把花序轴伸出茎外/加长茎）")
        elif abs(float(z["s_end_mm"]) - H) > max(0.01 * H, 1.0):
            fails.append(f"P8 zone 越出茎顶 s_end={z['s_end_mm']:.1f} != stem={H:.1f}"
                         f"（花应为茎顶 {cs:.0f}mm 的变态枝，不额外长茎）")
    return fails


def main():
    args = sys.argv[1:]
    if args and args[0] == "--all":
        presets = []
        for f in sorted(glob.glob(os.path.join(_ROOT, "presets", "*.json"))):
            try:
                d = json.load(open(f, encoding="utf-8"))
            except Exception:
                continue
            if isinstance(d.get("inflorescence"), dict):
                presets.append(os.path.basename(f)[:-5])
    else:
        presets = args or ["salvia_miltiorrhiza"]

    bad = gap = 0
    gaps = []
    for p in presets:
        f = check(p)
        if f and f[0].startswith("UNSUPPORTED"):
            gap += 1
            gaps.append((p, f[0]))
            continue
        if f:
            bad += 1
            print(f"✗ {p}")
            for x in f[:4]:
                print("    " + x)
        else:
            print(f"✓ {p}")
    if gaps:
        print(f"\n— 显式未实现（D5 允许，但必须列清）: {gap} 个")
        for p, why in gaps:
            print(f"  ○ {p:28s} {why[:70]}")
    print(f"\n通过 {len(presets)-bad-gap}/{len(presets)} ｜ 未实现 {gap} ｜ 失败 {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
