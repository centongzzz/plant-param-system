# -*- coding: utf-8 -*-
"""CI 门禁：参数不仅被读取，还必须真实影响产物。

**这一类 bug 是 workflow 独立复核发现的**：
  - 参数被 `get()` 读了，但计算中被 `np.maximum(1.0, ·)` 吞掉
  - 参数读了，但作用在已归零的包络上（乘 0）
  - 参数读了，但下游没接收（如 vein 未传给 build_normal）

脚本门禁原来看不出这类问题。本检查通过「改参数 → 产物必须变化」来验证。

依据：docs/80 DP-00 §0.3 第 4 步「独立复核」的自动化替代。

用法: python3 engine/qa/param_effective_check.py
"""
from __future__ import annotations

import copy
import hashlib
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from engine.loader import load_template              # noqa: E402
from engine.resolve import resolve                  # noqa: E402
from engine.tex.compose import render_texture       # noqa: E402

# (模块, 字段, 测试值, 应影响哪个通道)
CASES = [
    ({"geometry.outline_shape": "ligulate"}, "mask", "轮廓形"),
    ({"geometry.apex": "truncate"}, "mask", "平截先端"),
    ({"geometry.apex": "tridentate"}, "mask", "三齿先端"),
    ({"geometry.base": "clawed"}, "mask", "爪状基部"),
    ({"geometry.base": "cordate"}, "mask", "心形基部"),
    ({"geometry.length_width_ratio": 3.0}, "mask", "长宽比"),
    ({"geometry.widest_point": 0.3}, "mask", "最宽处"),
    ({"margin.margin_type": "serrate"}, "mask", "边缘类型-depth回退"),
    ({"margin.margin_type": "lobed"}, "mask", "深裂边缘"),
    ({"margin.margin_depth": 0.18, "margin.margin_type": "serrate"}, "mask", "齿深"),
    ({"venation.venation": "pinnate"}, "vein", "脉序类型"),
    ({"venation.vein_width": 0.05}, "vein", "脉宽"),
    ({"venation.vein_opacity": 0.9}, "albedo", "脉不透明度"),
    ({"venation.vein_bump_strength": 1.0}, "normal", "脉纹凸起到法线"),
    ({"venation.vein_count_multiplier": 8.0}, "vein", "脉数量"),
    ({"surface.epidermal_cell": "flat_striated"}, "normal", "表皮细胞类型"),
    ({"surface.epidermal_cell": "trichome"}, "normal", "发丝细胞"),
    ({"surface.micro_noise_amplitude": 0.9}, "normal", "微观幅度"),
    ({"surface.epidermal_cell": "flat_striated",
      "surface.striation_direction": "radiate"}, "normal", "条纹方向"),
    ({"color.mottle_scale_mix": "fine_dominant"}, "albedo", "斑驳尺度"),
    ({"color.hue_shift_range_deg": 25.0}, "albedo", "色相漂移"),
    ({"color.pigment_darken_amount": 0.4}, "albedo", "色素加深"),
    ({"material.roughness": 0.95}, "roughness", "粗糙度"),
    ({"material.color_attenuation": 0.8}, "albedo", "边缘衰减"),
]


def apply_changes(base, changes):
    t = copy.deepcopy(base)
    for path, val in changes.items():
        mod, field = path.split(".", 1)
        t.setdefault(mod, {})[field] = val
    return t


def sig(images: dict, channel: str) -> str:
    a = images.get(channel)
    if a is None:
        return "MISSING"
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()[:16]


def main() -> int:
    base = load_template("petal")
    rp0 = resolve(base, "petal")
    base_imgs = render_texture(rp0, 192)
    base_sig = {c: sig(base_imgs, c) for c in ("mask", "albedo", "normal", "roughness", "vein")}

    print("=" * 70)
    print("参数有效性检查（改参数 → 产物必须变化）")
    print("=" * 70)

    fails = []
    for changes, channel, note in CASES:
        t = apply_changes(base, changes)
        try:
            imgs = render_texture(resolve(t, "petal"), 192)
        except Exception as exc:
            fails.append((changes, "运行失败: %s" % exc))
            continue
        if sig(imgs, channel) == base_sig[channel]:
            fails.append((changes, channel + " 通道无变化"))
        else:
            print("  [OK] %-52s -> %s" % (note, channel))

    print()
    if fails:
        print("[FAIL] %d 个参数未真实影响产物：" % len(fails))
        for changes, why in fails:
            print("   %s : %s" % (changes, why))
        print()
        print("结果: 失败 ❌ 这些参数被读取但无效果（workflow 复核同类问题）")
        return 1

    print("结果: 通过 ✅ %d 个参数全部真实驱动产物" % len(CASES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
