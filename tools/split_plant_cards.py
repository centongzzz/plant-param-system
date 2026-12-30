#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**一张图 → 两张 α 卡**（叶卡 + 花卡），走低模（quad）流程。

用途（2026-11-11 · 芒果）：用户给一张含「叶 + 花序」的图，要拆成
  · 叶卡  → preset 的 `leaf.quad_tex`（3D 网格叶做不出薄片细节，方片把细节交给贴图）
  · 花卡  → preset 的 `flower_quad_tex` + `flower_quad_size_mm`

做法（无 AI 分割，纯几何 + 颜色）：
  ① 白底 → α：alpha = clip((250 − min(R,G,B)) × 255/30, 0, 255)，并**去白边**
     （反预乘：C = (C − (1−a)×255)/a）⇒ 半透明边缘不泛白
  ② **按白缝自动分左右**：逐列求 α 和，找图像中部**最宽的零列带**作为切分线
     ⇒ 左=叶、右=花（或反之，按各段面积判定哪个是叶：更长更窄的是叶）
  ③ 各自紧裁到 α 包围盒（叶卡要求**上下顶格**：叶尖=顶边、叶柄末端=底边）
  ④ 输出 PNG（RGBA）+ 一份 meta JSON（尺寸/各段 bbox）

用法：
  PY tools/split_plant_cards.py <src.png> --out-dir assets/leaf_tex \
      --leaf-name mangifera_leaf --flower-name mangifera_panicle
  PY tools/split_plant_cards.py <src.png> --out-dir /tmp/cards --swap   # 左右判定反了就加 --swap
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

from PIL import Image
import numpy as np

WHITE_PIVOT = 250.0      # 亮度高于此值算「白底」
RAMP = 30.0              # 从白到不透明的过渡带


def to_alpha(img: Image.Image):
    """→ RGBA（带透明底）。

    **优先用源 alpha**：很多来图本身就是抠好的 PNG（实测芒果图 85% 像素 alpha=0），
    此时直接沿用，别再用白度重算（否则透明区被当成黑，反而全图不透明）。
    只有源图没有可用 alpha 时才按白度生成。
    """
    if img.mode == "RGBA":
        _a = np.asarray(img)[:, :, 3]
        if (_a == 0).mean() > 0.05:          # 已有可用抠图
            return img.copy()
    rgb = np.asarray(img.convert("RGB"), dtype=np.float32)
    a = np.clip((WHITE_PIVOT - rgb.min(axis=2)) * 255.0 / RAMP, 0, 255)
    # 反预乘：把被白底稀释掉的颜色还原（否则边缘一圈白边）
    af = np.maximum(a, 1e-3)[:, :, None] / 255.0
    un = (rgb - (1.0 - af) * 255.0) / af
    un = np.where(a[:, :, None] > 0, un, rgb)
    out = np.dstack([np.clip(un, 0, 255), a]).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def drop_watermark_band(img: Image.Image, gap_min: int = 20):
    """切掉**孤立的底部低密度带**（AI 生成图的「xx生成」水印）。

    判据（可机械判定）：底部最后一段有内容的行带，若
      ① 与上方主体之间隔着 ≥ gap_min 行**全透明**空带，
      ② 该带的像素密度 < 主体最大密度的 30%
    ⇒ 判为水印 ⇒ 切掉。主体不动。
    """
    a = np.asarray(img)[:, :, 3]
    rows = (a > 4).sum(axis=1)
    bands, y = [], 0
    while y < len(rows):
        if rows[y] > 0:
            y0 = y
            while y < len(rows) and rows[y] > 0:
                y += 1
            bands.append((y0, y))
        else:
            y += 1
    if len(bands) < 2:
        return img, False
    main_dens = max(rows[b0:b1].sum() for b0, b1 in bands[:-1])
    b0, b1 = bands[-1]
    gap = bands[-2][1] and (b0 - bands[-2][1])
    dens = rows[b0:b1].sum()
    if gap >= gap_min and dens < 0.30 * max(1, main_dens):
        return img.crop((0, 0, img.width, b0)), True
    return img, False


def pad_square(img: Image.Image):
    """补成正方形（**左右补透明、上下不补** —— 上下必须顶格：叶尖=顶边、叶柄=底边）。

    为什么必须 1:1（2026-11-11 · 振东）：引擎的方片把贴图 **1:1 铺到平面**，
    平面的纵横比 = w/L = 1/lwr ⇒ **贴图纵横比必须等于 1/lwr**，否则叶被拉伸。
    补成 1:1 后，贴图与平面同纵横比 ⇒ 贴图内叶的原始比例被原样保留，
    叶在方片里的宽度由「内容占宽比」决定（既有 malus 卡：内容占 55%、lwr 1.92 ⇒ 不拉伸）。
    """
    w, h = img.size
    side = max(w, h)
    out = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    out.paste(img, ((side - w) // 2, 0))
    return out


def tight_crop(img: Image.Image):
    """紧裁到 α 包围盒（先切水印带）。"""
    img, cut = drop_watermark_band(img)
    a = np.asarray(img)[:, :, 3]
    ys, xs = np.where(a > 4)
    if len(xs) == 0:
        return img, (0, 0, img.width, img.height)
    box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    return img.crop(box), box


def split_by_gap(rgba: np.ndarray):
    """按中部最宽的零列带切成左右两块。返回切分列 x。"""
    a = rgba[:, :, 3]
    col = (a > 4).sum(axis=0)
    W = rgba.shape[1]
    # 中部 25%–75% 区间内找最长的连续零列带
    lo, hi = int(W * 0.25), int(W * 0.75)
    best = (0, lo)
    i = lo
    while i < hi:
        if col[i] == 0:
            j = i
            while j < hi and col[j] == 0:
                j += 1
            if (j - i) > best[0]:
                best = (j - i, i)
            i = j
        else:
            i += 1
    gap_w, gap_x = best
    if gap_w < 4:
        # 找不到缝 ⇒ 按中线切
        gap_x = W // 2
    return gap_x


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--out-dir", default="assets/leaf_tex")
    ap.add_argument("--leaf-name", default=None, help="叶卡文件名（不含扩展名）")
    ap.add_argument("--flower-name", default=None, help="花卡文件名（不含扩展名）")
    ap.add_argument("--swap", action="store_true", help="左右判定反了（手动对调）")
    ap.add_argument("--square", action="store_true",
                    help="补成 1:1（左右补透明、上下保持顶格）—— 方片工作流必须，否则 quad 拉伸")
    ap.add_argument("--json", default=None, help="meta 输出路径")
    a = ap.parse_args(argv)

    img = Image.open(a.src)
    rgba_img = to_alpha(img)
    arr = np.asarray(rgba_img)
    gap_x = split_by_gap(arr)
    W, H = arr.shape[1], arr.shape[0]

    def piece(x0, x1):
        sub = rgba_img.crop((x0, 0, x1, H))
        im, box = tight_crop(sub)
        box = (box[0] + x0, box[1], box[2] + x0, box[3])   # 换算成源图坐标
        return im, box

    left, lb = piece(0, gap_x)
    right, rb = piece(gap_x, W)
    # 判定：叶更长更窄 ⇒ 用「细长比」；花序块通常更方
    def slender(im):
        b = im.size
        return max(b[0], b[1]) / max(1e-6, min(b[0], b[1]))
    leaf_is_left = slender(left) >= slender(right)
    if a.swap:
        leaf_is_left = not leaf_is_left
    leaf_im, leaf_box = (left, lb) if leaf_is_left else (right, rb)
    flower_im, flower_box = (right, rb) if leaf_is_left else (left, lb)
    if a.square:
        leaf_im = pad_square(leaf_im)
        flower_im = pad_square(flower_im)

    os.makedirs(a.out_dir, exist_ok=True)
    leaf_path = os.path.join(a.out_dir, (a.leaf_name or "leaf_card") + ".png")
    flower_path = os.path.join(a.out_dir, (a.flower_name or "flower_card") + ".png")
    leaf_im.save(leaf_path)
    flower_im.save(flower_path)
    # 仓库既有约定：另存一份黑底版（Blender 贴图用）+ meta（宽高比/附着点）
    for _p, _im in ((leaf_path, leaf_im), (flower_path, flower_im)):
        _bb = _im.split()[-1]
        _blk = Image.new("RGB", _im.size, (0, 0, 0))
        _blk.paste(_im, mask=_bb)
        _blk.save(_p.replace(".png", "_black.png"))
        _a = np.asarray(_im)[:, :, 3]
        _ys, _xs = np.where(_a > 4)
        _cw = (int(_xs.max()) - int(_xs.min()) + 1) if len(_xs) else 0
        _ch = (int(_ys.max()) - int(_ys.min()) + 1) if len(_ys) else 0
        _meta = {"png": os.path.basename(_p),
                 "black": os.path.basename(_p.replace(".png", "_black.png")),
                 "size": list(_im.size),
                 # 引擎读的是 **aspect_h_over_w**（engine/leaf/quad.py::load_tex_meta）
                 # ⇒ 必须是「贴图高/宽」；写错键名 ⇒ 引擎回退默认 1.2 ⇒ 平面宽度错
                 "aspect_h_over_w": round(_im.height / max(1, _im.width), 6),
                 "aspect_ratio": round(_im.width / max(1, _im.height), 6),
                 "content_bbox": [int(_xs.min()), int(_ys.min()), int(_xs.max()), int(_ys.max())]
                                if len(_xs) else None,
                 "content_size": [_cw, _ch],
                 "content_width_frac": round(_cw / max(1, _im.width), 4),
                 "content_aspect_h_over_w": round(_ch / max(1, _cw), 4),
                 "alpha_bbox_is_tight": True,
                 "convention": ("1:1 方卡；上下顶格（叶尖=顶边、叶柄末端=底边）；"
                                "左右为透明 ⇒ 叶在方片里的宽度 = 平面宽 × content_width_frac；"
                                "**要不拉伸须 content_aspect_h_over_w ≈ preset 的 length_width_ratio**")}
        io.open(_p.replace(".png", ".meta.json"), "w", encoding="utf-8").write(
            json.dumps(_meta, ensure_ascii=False, indent=1))

    meta = {
        "src": os.path.abspath(a.src),
        "split_x": int(gap_x),
        "leaf": {"path": leaf_path, "size": leaf_im.size, "bbox_in_src": list(leaf_box)},
        "flower": {"path": flower_path, "size": flower_im.size, "bbox_in_src": list(flower_box)},
        "note": ("叶卡要求上下顶格（叶尖=顶边、叶柄末端=底边）——源图里叶已竖直则紧裁即满足；"
                 "花卡按 flower_quad_tex 使用，需配 flower_quad_size_mm。"),
    }
    if a.json:
        io.open(a.json, "w", encoding="utf-8").write(json.dumps(meta, ensure_ascii=False, indent=1))
    print(json.dumps(meta, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
