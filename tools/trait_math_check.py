# -*- coding: utf-8 -*-
"""数学验证 schemas/traits/*.json 的规则是否正确。"""
import sys, math, json
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__))))
from engine.phase_a.trait_interpreter import load_trait, resolve_trait

ok = True
def check(name, got, want, tol=1e-6):
    global ok
    d = abs(float(got) - float(want))
    good = d <= tol
    ok &= good
    print("  %-38s got=%.6f want=%.6f  %s" % (name, got, want, "✓" if good else "✗"))

print("========== A1 叶序：数学验证 ==========")
phi = (1 + math.sqrt(5)) / 2
golden = 360.0 * (1 - 1/phi)          # 黄金角
print("  黄金角 = 360·(1−1/φ), φ=(1+√5)/2 = %.6f°" % golden)

spec = load_trait("phyllotaxy")
cases = {
    "alternate": (1, golden),
    "distichous": (1, 180.0),
    "opposite": (2, 180.0),
    "decussate": (2, 90.0),
    "whorled": (3, 120.0),
    "fascicled": (3, golden),
    "rosulate": (3, golden),
    "basal": (3, golden),
}
for arr, (want_count, want_angle) in cases.items():
    out = resolve_trait(spec, {"arrangement": arr, "leaves_per_node": 3})
    check("%s.count" % arr, out["leaf.count"], want_count)
    check("%s.angle" % arr, out["leaf.phyllotaxy_angle_deg"], want_angle, tol=0.01)

# whorled 任意 n：360/n
for n in (3, 4, 5, 6):
    out = resolve_trait(spec, {"arrangement": "whorled", "leaves_per_node": n})
    check("whorled(%d).angle" % n, out["leaf.phyllotaxy_angle_deg"], 360.0/n)

print("\n========== A6 管道：pipe model 数学验证 ==========")
# da Vinci / pipe model：父横截面积 = Σ 子横截面积
#   等长 n 子枝：d_c/d_p = n^(-1/2)
# 配置：taper = diameter_ratio ** pipe_exponent
spec = load_trait("branching")
ratio = 0.42; exp = 1.2; n = 2
got = resolve_trait(spec, {"diameter_ratio": ratio, "pipe_exponent": exp})["stem.branch_diameter_order_taper"]
want = ratio ** exp
check("taper = ratio^exp", got, want, tol=1e-9)

pipe_ratio = n ** (-1/2)              # pipe model 理论子/父直径比
print("  n=%d 等长子枝 pipe 理论 d_c/d_p = n^(-1/2) = %.6f" % (n, pipe_ratio))
area_ratio = n * (ratio ** 2)          # 子枝总面积 / 父面积
print("  配置 ratio=%.2f ⇒ 子枝总面积/父面积 = n·ratio² = %.6f（pipe=1 才守恒）" % (ratio, area_ratio))
print("  ⇒ ginkgo 标定 ratio=0.42 ≠ pipe 的 %.3f ⇒ 不是严格 pipe model（经验值）" % pipe_ratio)
check("taper < ratio（逐级递减）", 1.0 if got < ratio else 0.0, 1.0)
check("taper 单调：exp 越大 taper 越小", 1.0 if (ratio**1.0 > ratio**1.2 > ratio**1.5) else 0.0, 1.0)

print("\n========== A5 冠形：范围验证 ==========")
spec = load_trait("crown")
tbf = {"conical":0.42,"ovoid":0.68,"round":0.9,"rounded":0.9}
for form, want in tbf.items():
    out = resolve_trait(spec, {"crown_form": form, "target_by_form": tbf})
    check("crown(%s).ratio" % form, out["stem.crown_height_ratio"], want)
    check("crown(%s) ∈ [0,2.5]" % form, 1.0 if 0 <= out["stem.crown_height_ratio"] <= 2.5 else 0.0, 1.0)

print("\n========== 解释器 vs 手算（旁证）==========")
print("  alternate 手算: count=1, angle=360(1-1/φ)=%.4f" % golden)
print("  解释器:        ", resolve_trait(load_trait("phyllotaxy"), {"arrangement":"alternate"}))

print("\n" + ("✓ 全部通过" if ok else "✗ 有失败"))
sys.exit(0 if ok else 1)
