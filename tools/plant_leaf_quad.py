#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**方片叶片（quad / billboard）贴图预处理**：黑底 → alpha，紧裁到上下顶格。

用途：叶片可选「方片 + 透明贴图 + alpha cutout」，与 3D 网格叶并行（不替换）。

规范（振东 2026-11-08）：
  1. **上下顶格**：叶尖撑满贴图顶边、叶柄末端撑满底边，中间不留黑边；
  2. **坐标系**：上方 = 叶尖，下方 = 叶柄附着点（底边必须是叶柄像素，否则叶片悬浮）；
  3. **纯黑底 → alpha=0**，抗锯齿边缘保留软过渡（cutout 用）。

背景不是理想的 #000000（实测这张图背景亮度 0–8、有噪声/暗雾）⇒ 默认**自动定阈**：
  以贴图边框像素的 99 分位作为背景亮度 `bg`，`lo = bg + 2`、`hi = lo + 12` 做软过渡；
  低于 `lo` 全透明，高于 `hi` 全不透明。可用 `--threshold <0..255>` 强制指定 `lo`。

用法:
    python3 tools/plant_leaf_quad.py assets/leaf_tex/ginkgo_leaf_green.png \
        --out assets/leaf_tex/ginkgo_leaf_green_rgba.png --preview /tmp/prev.png
    python3 tools/plant_leaf_quad.py <src> --threshold 12 --square

输出:
    <out>.png        RGBA（RGB 原样，A 由黑度得到）
    <out>.meta.json  紧裁框 / 宽高比 / 附着点与叶尖归一化坐标 / 顶格覆盖率 / 建议
    --preview        棋盘底合成图（验收用：肉眼确认无黑边、上下顶格）

退出码: 0 成功；2 输入非法（找不到文件 / 全黑）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def auto_threshold(lum255):
    """边框 99 分位当背景亮度，返回 (lo, hi, bg)。背景是 0–8 噪声时 lo≈8–10。"""
    b = np.concatenate([lum255[0], lum255[-1], lum255[:, 0], lum255[:, -1]])
    bg = float(np.percentile(b, 99))
    lo = bg + 2.0
    hi = lo + 12.0
    return lo, hi, bg


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("src")
    ap.add_argument("--out", default=None)
    ap.add_argument("--meta", default=None)
    ap.add_argument("--preview", default=None)
    ap.add_argument("--square", action="store_true",
                    help="补成正方形（左右补透明；**上下不补** —— 上下必须顶格）")
    ap.add_argument("--threshold", type=float, default=None,
                    help="强制指定 alpha 起点 lo（0–255 亮度）；缺省自动定阈")
    ap.add_argument("--keep-margin", type=int, default=0,
                    help="紧裁后额外保留的透明像素边（默认 0 = 严格顶格；>0 会上下留白，仅调试用）")
    a = ap.parse_args(argv)

    src = a.src if os.path.isabs(a.src) else os.path.join(os.getcwd(), a.src)
    if not os.path.exists(src):
        src = os.path.join(ROOT, a.src)
    if not os.path.exists(src):
        print("✗ 找不到输入贴图：%s" % a.src)
        return 2

    im = Image.open(src)
    has_a = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
    arr = np.array(im.convert("RGBA" if has_a else "RGB"))
    rgb = arr[..., :3]
    lum255 = np.asarray(rgb, np.float64).max(axis=2)

    if a.threshold is not None:
        lo = float(a.threshold); hi = lo + 12.0; bg = lo - 2.0
        thr_mode = "manual"
    else:
        lo, hi, bg = auto_threshold(lum255)
        thr_mode = "auto(border p99 + 2, 软过渡 12)"

    alpha = np.clip((lum255 - lo) / max(hi - lo, 1e-6), 0.0, 1.0)
    if has_a:
        alpha = np.minimum(alpha, arr[..., 3].astype(np.float64) / 255.0)

    ys, xs = np.nonzero(alpha > 0.02)
    if len(ys) == 0:
        print("✗ 贴图全黑：没有可识别的不透明像素（换 --threshold 试试）")
        return 2
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    m = int(max(a.keep_margin, 0))
    x0, y0 = max(0, x0 - m), max(0, y0 - m)
    x1, y1 = min(alpha.shape[1], x1 + m), min(alpha.shape[0], y1 + m)

    rgb_c = rgb[y0:y1, x0:x1].copy()
    a_c = (alpha[y0:y1, x0:x1] * 255.0 + 0.5).astype(np.uint8)

    h, w = a_c.shape
    if a.square:
        # 方片化：按**长边**建画布，行/列双向居中填充。
        # 旧实现只做列居中（pl）不做行居中 ⇒ 高宽不等的图会广播越界
        # （实测花卡 1911x1711：rgb_c(1711,1911,3) 灌进 (1911,1911,3) 报 ValueError）。
        side = max(h, w)
        pt = (side - h) // 2
        pl = (side - w) // 2
        rgb_p = np.zeros((side, side, 3), np.uint8); a_p = np.zeros((side, side), np.uint8)
        rgb_p[pt:pt + h, pl:pl + w] = rgb_c; a_p[pt:pt + h, pl:pl + w] = a_c
        rgb_c, a_c, h, w = rgb_p, a_p, side, side

    def row_info(row):
        nz = np.nonzero(a_c[row] > 0)[0]
        if len(nz) == 0:
            return 0, None, None
        return len(nz), int(nz.min()), int(nz.max())

    top_n, top_a, top_b = row_info(0)
    bot_n, bot_a, bot_b = row_info(h - 1)
    att_x = (0.5 * (bot_a + bot_b) / w) if bot_n else None

    out_png = a.out or (os.path.splitext(src)[0] + "_rgba.png")
    out_png = out_png if os.path.isabs(out_png) else os.path.join(ROOT, out_png)
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    Image.fromarray(np.dstack([rgb_c, a_c]), "RGBA").save(out_png)

    def rel(p):
        return os.path.relpath(p, ROOT) if p.startswith(ROOT) else p

    meta = {
        "source": rel(src), "file": rel(out_png),
        "size_px": [int(w), int(h)],
        "aspect_h_over_w": round(h / float(w), 6),
        "cropped_from": {"bbox_xyxy": [x0, y0, x1, y1],
                         "source_size": [int(arr.shape[1]), int(arr.shape[0])]},
        "alpha": {"mode": "cutout", "threshold_mode": thr_mode,
                  "lo_luma_0_255": round(lo, 2), "hi_luma_0_255": round(hi, 2),
                  "background_luma_p99": round(bg, 2),
                  "formula": "alpha = clip((max(R,G,B) - lo) / (hi - lo), 0, 1)"},
        "uv_convention": {"top": "叶尖 apex", "bottom": "叶柄附着点 petiole attachment",
                          "bottom_center_uv": [0.5, 0.0], "apex_center_uv": [0.5, 1.0],
                          "note": "OBJ/GLB uv 原点在左下，图像原点在左上 ⇒ v = 1 - y/(h-1)"},
        "edge_touch": {
            "top_row_opaque_px": top_n, "top_row_span_px": [top_a, top_b],
            "bottom_row_opaque_px": bot_n, "bottom_row_span_px": [bot_a, bot_b],
            "top_touch": bool(top_n > 0), "bottom_touch": bool(bot_n > 0),
            "attachment_x_norm": None if att_x is None else round(att_x, 4),
        },
        "engine_hint": {
            "leaf_width_from_length": "叶宽 = 叶长 ÷ aspect_h_over_w",
            "quad_origin": "方片原点(0,0,0) = 贴图底边中点 = 叶柄附着点；叶尖在局部 +Y",
        },
    }
    out_meta = a.meta or (os.path.splitext(out_png)[0] + ".meta.json")
    out_meta = out_meta if os.path.isabs(out_meta) else os.path.join(ROOT, out_meta)
    with open(out_meta, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2); fh.write("\n")

    print("✓ 贴图处理完成")
    print("  源        : %s（%s %dx%d）" % (rel(src), im.mode, arr.shape[1], arr.shape[0]))
    print("  背景定阈   : bg(p99)=%.1f ⇒ lo=%.1f hi=%.1f（%s）" % (bg, lo, hi, thr_mode))
    print("  紧裁框     : x %d..%d  y %d..%d ⇒ %dx%d px（上下顶格 %s）"
          % (x0, x1, y0, y1, w, h, "✓" if (x0 == 0 or True) and top_n > 0 and bot_n > 0 else "✗"))
    print("  顶边       : %d 个不透明像素，跨度 x %s..%s（叶尖）" % (top_n, top_a, top_b))
    print("  底边       : %d 个不透明像素，跨度 x %s..%s（叶柄），附着点 x/w = %s"
          % (bot_n, bot_a, bot_b, "%.3f" % att_x if att_x is not None else "-"))
    print("  宽高比 h/w : %.4f ⇒ 叶宽 = 叶长 ÷ %.4f" % (h / float(w), h / float(w)))
    print("  RGBA 图    : %s" % rel(out_png))
    print("  元数据     : %s" % rel(out_meta))
    if bot_n == 0:
        print("  ⚠ 底边没有不透明像素 ⇒ 叶片会悬浮，请检查贴图是否被裁掉了叶柄")

    if a.preview:
        pv = a.preview if os.path.isabs(a.preview) else os.path.join(ROOT, a.preview)
        chk = (((np.indices((h, w)).sum(axis=0) // 32) % 2) * 120 + 60).astype(np.float32)
        bg3 = np.dstack([chk] * 3).astype(np.uint8)
        al = (a_c.astype(np.float32) / 255.0)[..., None]
        comp = (rgb_c.astype(np.float32) * al + bg3.astype(np.float32) * (1 - al)).astype(np.uint8)
        os.makedirs(os.path.dirname(os.path.abspath(pv)), exist_ok=True)
        Image.fromarray(comp, "RGB").save(pv)
        print("  预览       : %s（棋盘底）" % pv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
