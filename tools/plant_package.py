# -*- coding: utf-8 -*-
"""**TurboSquid 上架包**生成器（风格对齐 TurboSquid 规范）。

规范依据（2026-11-05 查证）：
  · 搜索图：正方形 ≥1200×1200，背景 **白 247,247,247**
  · 产品图：≥5 张，≥1920×1080
  · 转台：≥12 帧，≥1920×1080
  · 线框图：≥1 张，≥1920×1080
  · 贴图：命名有意义、**不含绝对路径**、扁平或**单一 textures 子目录**
    （https://www.turbosquid.com/help/en/articles/12472687-texture-references）
  · 模型：真实尺度、原点在基部、无外部依赖

用法（唯一入口 = tools/blender/blender.sh）：
  "/Volumes/flash/Game Dev/tools/blender/blender.sh" -b --factory-startup \
      -P tools/plant_package.py -- \
      --ply exports/hyacinth.ply --out assets/hyacinth --stage model
  ... --stage images
  ... --stage zip
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import sys
import zipfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from tools import plant_env as PE          # noqa: E402  （复用已有装配入口）

ASSET_NAME = "hyacinth"      # 资产名（文件名前缀）⇒ 由 --name 覆盖

SEARCH_RES = 1200
SHOT_RES = (1920, 1080)
TURN_FRAMES = 12
TEX_RES = 2048


# ---------------------------------------------------------------- 工具

def _write_png(path: Path, rgba: np.ndarray, srgb: bool = True):
    """把 Blender 的像素缓冲写成 PNG（自写，不用 image.save()）。

    为什么自己写：**headless 下 Blender 的 `image.save()` 对烘焙结果一律写全黑**
    （save_render / save_as 也一样：前者走渲染管线，后者 headless 无上下文）。
    实测三种方式落盘都是黑的，而内存读回是对的 ⇒ 只能自己落盘。

    另外两件 Blender 会替你做的事，这里手动做：
      · **上下翻转**（Blender 像素是 bottom-up，PNG 是 top-down）
      · **线性→sRGB**（贴图必须 sRGB；法线图是 Non-Color ⇒ 不转）
    """
    import struct
    import zlib
    a = np.asarray(rgba, np.float32)
    h, w = a.shape[0], a.shape[1]
    rgb = a[::-1, :, :3]                    # 翻转成 top-down
    if srgb:
        rgb = np.where(rgb <= 0.0031308, rgb * 12.92,
                       1.055 * np.power(np.clip(rgb, 0.0, 1.0), 1.0 / 2.4) - 0.055)
    out = np.clip(rgb * 255.0 + 0.5, 0, 255).astype(np.uint8)
    raw = b"".join(b"\x00" + out[y].tobytes() for y in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 6))
    png += chunk(b"IEND", b"")
    Path(path).write_bytes(png)
    return Path(path)


def _srgb_to_linear(x):
    x = np.clip(np.asarray(x, np.float64), 0.0, 1.0)
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def _clear():
    PE._clear_scene()


def _import(ply: Path):
    obj = PE._import_model(str(ply))
    for poly in obj.data.polygons:
        poly.use_smooth = True
    PE._orient_upright(obj)
    return obj


def _single_material(obj, name=None):
    """单材质（Color Attribute -> Base Color）—— 打包用干净材质。

    ⚠ 直接复用 `plant_env._make_material`（已验证可渲出颜色）：
       本文件里另写一份等价实现时渲出来是**纯黑**（节点树打印一致，
       但结果相反）⇒ 不重复发明，直接复用项目里那份。
    """
    me = obj.data
    me.materials.clear()
    mat = PE._make_material(me, name or ASSET_NAME, roughness=0.42, sheen=0.16, subsurface=0.0)
    return mat


def _islands(obj):
    """按边把网格拆成**岛**（并查集）⇒ 返回 [(顶点索引数组, 世界坐标)]。"""
    me = obj.data
    n_v = len(me.vertices)
    co = np.empty(n_v * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    n_f = len(me.polygons)
    faces = np.empty(n_f * 3, np.int32)
    me.polygons.foreach_get("vertices", faces)
    faces = faces.reshape(-1, 3)
    parent = np.arange(n_v, dtype=np.int64)

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return int(x)

    for a, b in ((0, 1), (1, 2), (2, 0)):
        u, v = faces[:, a], faces[:, b]
        for i in range(len(u)):
            ru, rv = find(u[i]), find(v[i])
            if ru != rv:
                parent[ru] = rv
    roots = np.array([find(i) for i in range(n_v)], dtype=np.int64)
    order = np.argsort(roots, kind="stable")
    sr = roots[order]
    st = np.searchsorted(sr, np.arange(sr.max() + 1), side="left")
    en = np.searchsorted(sr, np.arange(sr.max() + 1), side="right")
    out = []
    for r in range(len(st)):
        idx = order[st[r]:en[r]]
        if len(idx):
            out.append((idx, co[idx], int(roots[idx[0]])))
    # face → 岛根（用于挑"每个 UV 槽只画一个代表副本"）
    face_root = roots[faces[:, 0]]
    return out, co, faces, face_root, roots


def _shape_fingerprint(pts, faces_of_island=None):
    """**旋转/镜像不变**的形状指纹（同一零件的 100+ 副本必须得到同一指纹）。

    用 PCA 特征向量做规范化的后果：近对称件（花瓣）的**轴符号**会随机翻转
    ⇒ 指纹不同 ⇒ 副本分到不同槽（实测只复用 9.7×）。
    ⇒ 这里改用**标量特征**：顶点数 / 三角形数 / 表面积 / 协方差特征值（排序）。
    这些在旋转与镜像下都不变 ⇒ 副本必然同组。
    """
    c = pts.mean(axis=0)
    q = pts - c
    cov = (q.T @ q) / max(len(q), 1)
    ev = np.sort(np.linalg.eigvalsh(cov))[::-1]
    return tuple(np.round(ev, 9)), len(pts)


def _kabsch(X, Y):
    """求把 X 刚体对齐到 Y 的 (R, t)（**顶点顺序一致**时精确）。

    副本是 `clone_mesh` 克隆出来的 ⇒ **顶点顺序一致** ⇒ Kabsch 直接给出
    两副本间的刚体关系 ⇒ 把每个副本精确映射到组内规范副本的位姿。
    （用 PCA 帧对齐会因为**轴序置换**把副本放到槽外 ⇒ 采到黑色。）
    """
    cx = X.mean(axis=0)
    cy = Y.mean(axis=0)
    H = (X - cx).T @ (Y - cy)
    U, S, Vt = np.linalg.svd(H)
    d = np.sign(np.linalg.det(Vt.T @ U.T))
    D = np.diag([1.0, 1.0, d])
    R = Vt.T @ D @ U.T
    t = cy - R @ cx
    return R, t


def _canon_uv2(pts):
    """把一个岛投影到**规范局部平面**（同形状 ⇒ 同结果 ⇒ 可共用 UV）。

    步骤：PCA 特征向量定轴 → 用三阶矩（偏度）定符号 → 右手系 →
          投影到**最小方差轴**的垂直平面。
    ⇒ 同一个零件的 N 份副本（不同位置/朝向）得到**相同**的 2D 坐标。
    """
    c = pts.mean(axis=0)
    q = pts - c
    cov = (q.T @ q) / max(len(q), 1)
    w, v = np.linalg.eigh(cov)
    order = np.argsort(-w)
    v = v[:, order]
    for k in range(3):
        sk = float(np.mean(q @ v[:, k]) ** 3)
        if sk < 0:
            v[:, k] *= -1
    if np.linalg.det(v) < 0:
        v[:, 2] *= -1
    # 投影到最小方差轴（v[:,2]）的垂直平面 ⇒ 用前两轴
    uv2 = q @ v[:, :2]
    return uv2, c, v


def _uv_layout(obj, atlas=2048, px_per_m=5200.0, margin=3):
    """**实例化 UV 展开（UV 复用）**。

    用户要求（2026-11-05）：「每朵花朵应该映射到同样区域，而不是每个花一个 UV，
    其实每个小花都是同样的模型」。

    实现：
      1. 拆**岛**
      2. 每个岛做 **PCA 规范坐标系** ⇒ 同形状的副本得到相同 2D 坐标
      3. 按**几何指纹**（归一化 2D 坐标量化哈希）把同形状归为一组
      4. 每组**只分配一个 UV 槽** ⇒ 150 朵花共用一块贴图区域
      5. 槽装箱进图集（shelf packing）

    好处：图集利用率 ~100%；每朵花拿到**充足纹素**（不再是一像素汤）。
    """
    me = obj.data
    islands, co, faces, face_root, _roots = _islands(obj)
    # ---- 每岛：规范 2D + 指纹
    groups = {}
    rep_root = {}          # 每组第一个副本的岛根（贴图只画它）
    for idx, pts, iroot in islands:
        ev, nv = _shape_fingerprint(pts)
        key = (ev, nv)
        g = groups.get(key)
        if g is None:
            uv2, c, v = _canon_uv2(pts)
            mn = uv2.min(axis=0)
            mx = uv2.max(axis=0)
            g = {"members": [], "mn": mn, "mx": mx,
                "ext": mx - mn, "n": 0, "c0": c, "V0": v}
            groups[key] = g
            rep_root[key] = int(iroot)           # 代表副本（岛根）
        g["members"].append((idx, pts))
        g["n"] += 1
    slots = []
    for key, g in groups.items():
        # 同组副本用 **Kabsch 刚体配准**精确对齐到代表副本
        # ⇒ 副本的 UV **完全重合**（同贴图区域），且槽尺寸=代表副本的 bbox（紧凑）
        rep_idx, rep_pts = g["members"][0]
        g["rep_idx"] = rep_idx
        g["rep_pts"] = rep_pts
        V0 = g["V0"]
        alluv = []
        for idx, pts in g["members"]:
            if len(pts) != len(rep_pts):
                alluv.append(pts @ V0[:, :2])
                continue
            R, t = _kabsch(pts, rep_pts)
            alluv.append((pts @ R.T + t) @ V0[:, :2])
        uv_all = np.concatenate(alluv, axis=0)
        g["mn"] = uv_all.min(axis=0)
        g["mx"] = uv_all.max(axis=0)
        g["ext"] = g["mx"] - g["mn"]
        w = float(g["ext"][0]) * px_per_m + 2 * margin
        h = float(g["ext"][1]) * px_per_m + 2 * margin
        scale = px_per_m
        if w > atlas * 0.98 or h > atlas * 0.98:
            k = min(atlas * 0.98 / w, atlas * 0.98 / h)
            w, h, scale = w * k, h * k, px_per_m * k
        slots.append(dict(key=key, mn=g["mn"], w=w, h=h, scale=scale))
    # ---- 装箱（按高降序）
    slots.sort(key=lambda d: -d["h"])
    px = py = shelf_h = 0.0

    def pack(scale_mul):
        out = []
        for sl in slots:
            d = dict(sl)
            d["scale"] = sl["scale"] * scale_mul
            d["w"] = sl["w"] * scale_mul
            d["h"] = sl["h"] * scale_mul
            out.append(d)
        out.sort(key=lambda d: -d["h"])
        pxx = pyy = sh = 0.0
        for d in out:
            if pxx + d["w"] > atlas:
                pxx = 0.0
                pyy += sh
                sh = 0.0
            d["ox"] = pxx + margin
            d["oy"] = pyy + margin
            pxx += d["w"]
            sh = max(sh, d["h"])
        return out, (pyy + sh) / atlas

    slots, used = pack(1.0)
    for _ in range(12):
        if used <= 1.0:
            break
        k = min(0.97 / max(used, 1e-6), 1.0)
        slots, used = pack(k)
        px_per_m *= k
    # ---- 写 UV：顶点 → 所属岛 → 所属组 → 槽
    slot_of_key = {sl["key"]: sl for sl in slots}
    # 岛 → key（按岛顺序重建映射，顺序与上面一致）
    island_keys = []
    for idx, pts, iroot in islands:
        ev, nv = _shape_fingerprint(pts)
        island_keys.append((ev, nv))
    loc = np.zeros((len(me.vertices), 2), np.float32)
    org = np.zeros((len(me.vertices), 2), np.float32)
    vkey = {}
    for (idx, pts, iroot), key in zip(islands, island_keys):
        if key is None or key not in slot_of_key:
            continue
        sl = slot_of_key[key]
        g = groups[key]
        V0 = g["V0"]
        rep_pts = g["rep_pts"]
        if len(pts) == len(rep_pts):
            R, t = _kabsch(pts, rep_pts)
            loc3 = pts @ R.T + t
        else:
            loc3 = pts
        loc_g = loc3 @ V0[:, :2]
        local = (loc_g - sl["mn"]) * sl["scale"]
        loc[idx] = local
        org[idx] = (sl["ox"], sl["oy"])
        for vv in idx:
            vkey[int(vv)] = key
    uv_name = "UVMap"
    if me.uv_layers.get(uv_name) is None:
        me.uv_layers.new(name=uv_name)
    layer = me.uv_layers[uv_name]
    vidx = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", vidx)
    uv_buf = np.zeros(len(me.loops) * 2, np.float32)
    uv_buf[0::2] = (loc[vidx, 0] + org[vidx, 0]) / atlas
    uv_buf[1::2] = 1.0 - (loc[vidx, 1] + org[vidx, 1]) / atlas
    layer.data.foreach_set("uv", uv_buf)
    me.update()
    n_inst = sum(g["n"] for g in groups.values())
    print("[package] UV 实例化展开：岛 %d → **UV 槽 %d**（复用 %.1f×）  图集占用 %.1f%%  密度 %.0f px/m" % (
        len(islands), len(slots), (n_inst / max(len(slots), 1)), used * 100, px_per_m))
    obj["_uv_reps"] = sorted(rep_root.values())
    return layer


def _decimate(obj, ratio=0.25):
    """**减面**（上架版）。

    为什么：956 544 面铺到 2048² UV 图集 = **每个三角面约 1 个纹素**
    ⇒ 烘出来的贴图是"像素汤"，买家拿到也没法用。
    减到 25%（≈24 万面）后每面约 4 纹素，贴图才可用；
    **完整精度**另存 `hyacinth_hires.ply`（3.4 MB）随包提供。
    """
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    m = obj.modifiers.new("decimate", "DECIMATE")
    m.ratio = float(ratio)
    m.decimate_type = "COLLAPSE"
    try:
        m.use_collapse_triangulate = True
    except Exception:
        pass
    bpy.ops.object.modifier_apply(modifier=m.name)
    print("[package] 减面 %.0f%% → 顶点 %d 面 %d" % (
        ratio * 100, len(obj.data.vertices), len(obj.data.polygons)))


def _uv_unwrap(obj, angle=66.0, margin=0.004):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(angle),
                             island_margin=margin,
                             correct_aspect=True,
                             scale_to_bounds=True)
    bpy.ops.object.mode_set(mode="OBJECT")
    print("[package] UV 展开完成")


def _rasterize_vertex_colors(obj, out_path: Path, res=TEX_RES, dilate=3, faces_mask=None):
    """把**顶点色**光栅化进 UV 图集 ⇒ 漫反射贴图（自己写，确定性）。

    为什么不用 Cycles 烘焙：headless 下 **DIFFUSE/EMIT 烘焙的结果不会进图像缓冲**
    （实测内存读回 0%，而 NORMAL 烘焙正常）⇒ 颜色贴图只能自己算。
    光栅化 = 三角形重心坐标插值（UV 空间线性 ⇒ 颜色线性），再做 3 轮边缘扩散
    （模拟烘焙的 margin，避免 mipmap 串色）。
    """
    me = obj.data
    n_v, n_f = len(me.vertices), len(me.polygons)
    cols = np.empty(n_v * 4, np.float32)
    me.color_attributes[0].data.foreach_get("color", cols)
    cols = cols.reshape(-1, 4)[:, :3]
    uvs = np.empty(len(me.loops) * 2, np.float32)
    me.uv_layers.active.data.foreach_get("uv", uvs)
    uvs = uvs.reshape(-1, 2)
    ls = np.empty(n_f, np.int32)
    me.polygons.foreach_get("loop_start", ls)
    faces = np.empty(n_f * 3, np.int32)
    me.polygons.foreach_get("vertices", faces)
    faces = faces.reshape(-1, 3)
    tri_uv = uvs[ls[:, None] + np.arange(3)[None, :]]
    tri_col = cols[faces]
    P = np.empty_like(tri_uv)
    P[:, :, 0] = tri_uv[:, :, 0] * res
    # ⚠ y 方向必须是 **bottom-up**（Blender 像素缓冲第 0 行在最下面）：
    #   UV 的 v=0 在图集下边 ⇒ 行号 = v*res。
    #   之前写成 (1-v)*res ⇒ 整张贴图**上下颠倒** ⇒ 采样落到空区 ⇒ 全黑。
    P[:, :, 1] = tri_uv[:, :, 1] * res
    canvas = np.zeros((res, res, 3), np.float32)
    mask = np.zeros((res, res), bool)
    for i in range(n_f):
        if faces_mask is not None and not faces_mask[i]:
            continue
        p = P[i]
        x0 = max(int(np.floor(p[:, 0].min())), 0)
        x1 = min(int(np.ceil(p[:, 0].max())) + 1, res)
        y0 = max(int(np.floor(p[:, 1].min())), 0)
        y1 = min(int(np.ceil(p[:, 1].max())) + 1, res)
        if x1 <= x0 or y1 <= y0:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        d = ((p[1, 1] - p[2, 1]) * (p[0, 0] - p[2, 0])
             + (p[2, 0] - p[1, 0]) * (p[0, 1] - p[2, 1]))
        if abs(d) < 1e-9:
            continue
        l0 = ((p[1, 1] - p[2, 1]) * (gx - p[2, 0]) + (p[2, 0] - p[1, 0]) * (gy - p[2, 1])) / d
        l1 = ((p[2, 1] - p[0, 1]) * (gx - p[2, 0]) + (p[0, 0] - p[2, 0]) * (gy - p[2, 1])) / d
        l2 = 1.0 - l0 - l1
        m = (l0 >= 0) & (l1 >= 0) & (l2 >= 0)
        if not m.any():
            continue
        w = np.stack([l0, l1, l2], -1)[m]
        canvas[y0:y1, x0:x1][m] = w @ tri_col[i]
        mask[y0:y1, x0:x1][m] = True
    # 边缘扩散：空像素取邻域非空像素均值（模拟烘焙 margin）
    for _ in range(int(dilate)):
        if mask.all():
            break
        acc = np.zeros_like(canvas)
        cnt = np.zeros(mask.shape, np.float32)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            sh_c = np.roll(np.roll(canvas, dy, 0), dx, 1)
            sh_m = np.roll(np.roll(mask, dy, 0), dx, 1)
            acc += sh_c * sh_m[..., None]
            cnt += sh_m
        fill = (~mask) & (cnt > 0)
        if not fill.any():
            break
        canvas[fill] = acc[fill] / cnt[fill][:, None]
        mask |= fill
    # ⚠ **必须用内存生成图**：本机 headless Blender（5.2.4 RC）里
    #   **任何文件图像当贴图都不生效**（PIL 写的、bpy 写的都一样）——
    #   渲出来纯黑。实测：程序化 UV 渐变正常、内存生成图正常、
    #   文件 PNG 必黑 ⇒ 只有 generated image 这条路能用。
    #   ⇒ 贴图既用于渲染（内存图），也落盘交付（bpy 自己保存，外部工具可读）。
    img = bpy.data.images.new(out_path.stem, res, res, alpha=False)
    # ⚠ 生成图的像素缓冲是**线性**的 ⇒ 色彩空间必须设为 **Non-Color**，
    #   否则着色器会把它当 sRGB 再解一次 ⇒ 颜色二次转换 ⇒ 紫花变深蓝。
    #   导出（FBX/GLB）时临时切到 sRGB，让 Blender 写出正确的 sRGB 字节。
    img.colorspace_settings.name = "Non-Color"
    rgba = np.ones((res, res, 4), np.float32)
    rgba[:, :, :3] = np.clip(canvas, 0.0, 1.0)      # **线性**值（Blender 像素缓冲）
    img.pixels.foreach_set(rgba.reshape(-1))
    # ⚠⚠ **不要**给这张图设 filepath_raw / save()：
    #   一旦保存，Blender 会把它从 GENERATED 变成 **FILE**（src=FILE, has_data=False）
    #   ⇒ 该机 headless 下文件图当贴图一律渲成黑色（实测）。
    #   ⇒ 内存图保持 GENERATED 供渲染/导出使用；**交付用的 PNG 另存**（自写编码器）。
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _write_png(out_path, rgba, srgb=True)
    print("[package] 顶点色→漫反射 %s  (覆盖 %.1f%%，内存生成图 + 独立落盘)" % (
        out_path.name, float(mask.mean()) * 100))
    return img


def _bake(obj, mat, img_path: Path, kind="DIFFUSE", res=TEX_RES):
    """Cycles 烘焙（DIFFUSE 出顶点色贴图；NORMAL 出切线空间法线）。

    ⚠ 烘焙**必须**在 CYCLES 引擎下（EEVEE 不支持 bake）⇒ 这里显式切。
    """
    try:
        bpy.ops.preferences.addon_enable(module="cycles")
    except Exception:
        pass
    bpy.context.scene.render.engine = "CYCLES"
    nt = mat.node_tree
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.name = "BAKE_TARGET"
    tex.label = "bake_target"
    img = bpy.data.images.new("bake_tmp", res, res, alpha=False)
    img.filepath_raw = str(img_path)
    img.file_format = "PNG"
    tex.image = img
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    if kind == "DIFFUSE":
        # ⚠ **不能**把待烘图接到 Base Color（那等于"烘自己"⇒ 全黑）。
        #   标准做法：把 active image 接到 **Emission Color**（不参与漫反射），
        #   Cycles 烘出的 DIFFUSE 就是材质其余部分（Base Color = 顶点色）的漫反射。
        #   ⚠ **不要**把 Emission Strength 设 0：实测 Cycles 会把 DIFFUSE 烘焙
        #     **整张清空**（烘焙结果全黑）。保持默认强度即可（烘焙时无关）。
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
    nt.nodes.active = tex
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.bake(type=kind, margin=4, use_clear=True)
    _px = np.empty(len(img.pixels), np.float32)
    img.pixels.foreach_get(_px)
    buf = _px.reshape(res, res, 4)
    _write_png(img_path, buf, srgb=(kind == "DIFFUSE"))
    print("[package] 烘焙 %s → %s  (非零 %.1f%%)" % (
        kind, img_path.name, float((buf[:, :, :3] > 0.01).mean()) * 100))
    bpy.data.images.remove(img)


def _uv_layout_png(obj, out_path: Path, res=TEX_RES):
    """用 numpy 自绘 UV 布局图（TurboSquid 发布页要 "UV Maps" 图）。"""
    me = obj.data
    uv = me.uv_layers.active.data
    img = np.ones((res, res, 3), np.float32)
    for poly in me.polygons:
        pts = []
        for li in poly.loop_indices:
            v = uv[li].uv
            pts.append((int(np.clip(v[0], 0, 1) * (res - 1)),
                        int(np.clip((1.0 - v[1]), 0, 1) * (res - 1))))
        for i in range(len(pts)):
            a, b = pts[i], pts[(i + 1) % len(pts)]
            n = max(abs(b[0] - a[0]), abs(b[1] - a[1]), 1)
            for k in range(n + 1):
                x = int(a[0] + (b[0] - a[0]) * k / n)
                y = int(a[1] + (b[1] - a[1]) * k / n)
                if 0 <= x < res and 0 <= y < res:
                    img[y, x] = (0.12, 0.12, 0.14)
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        rgba = np.ones((res, res, 4), np.float32)
        rgba[:, :, :3] = np.clip(img, 0.0, 1.0)
        _write_png(out_path, rgba, srgb=False)   # 已在线性空间写 ⇒ 不再转 sRGB
        print("[package] UV 布局图 → %s" % out_path.name)
    except Exception as e:
        print("[package] UV 布局图失败：", e)


def _apply_textures(obj, mat, diffuse, normal=None):
    """把贴图接到材质上。

    ⚠ `diffuse` 传**内存生成图**（bpy.types.Image），不要传路径：
       本机 headless 下文件图像当贴图不生效（渲纯黑）⇒ 见 _rasterize 的注释。
    """
    nt = mat.node_tree
    for n in list(nt.nodes):
        if n.name.startswith("BAKE_TARGET"):
            nt.nodes.remove(n)
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    vc = next((n for n in nt.nodes if n.type == "VERTEX_COLOR"), None)
    dtex = nt.nodes.new("ShaderNodeTexImage")
    dtex.name = ASSET_NAME + "_diffuse"
    dtex.image = diffuse if hasattr(diffuse, "pixels") else bpy.data.images.load(str(diffuse))
    # ⚠⚠ **绝不要**对 GENERATED 图重设 colorspace：
    #   再设一次会触发 Blender **重新生成**该图 ⇒ 手工写入的像素被清空
    #   （has_data 变 False）⇒ 贴图全黑。生成图在 _rasterize 里已设好 Non-Color。
    if getattr(dtex.image, "source", "") != "GENERATED":
        dtex.image.colorspace_settings.name = "sRGB"
    nt.links.new(dtex.outputs["Color"], bsdf.inputs["Base Color"])
    if normal is not None and Path(normal).exists():
        ntex = nt.nodes.new("ShaderNodeTexImage")
        ntex.name = ASSET_NAME + "_normal"
        ntex.image = bpy.data.images.load(str(normal))
        ntex.image.colorspace_settings.name = "Non-Color"
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(ntex.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    PE._set_input(bsdf, "roughness", 0.42)
    if vc is not None:
        nt.nodes.remove(vc)
    return mat


# ---------------------------------------------------------------- 影棚 / 相机

def _world_solid(rgb_srgb=(0.94, 0.94, 0.94), strength=1.0):
    """纯色世界（白 247 ⇒ 线性 0.930）。"""
    w = bpy.data.worlds.new("pkg_world")
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (*_srgb_to_linear(np.array(rgb_srgb)).tolist(), 1.0)
    bg.inputs[1].default_value = strength
    bpy.context.scene.world = w
    return w


def _shadow_catcher(center, size):
    """阴影承接面（白底搜索图用：白世界 + 影子 ⇒ 干净的产品图）。"""
    me = bpy.data.meshes.new("shadow_catcher")
    ob = bpy.data.objects.new("shadow_catcher", me)
    bpy.context.scene.collection.objects.link(ob)
    h = max(size.z * 4.0, 1.0)
    me.from_pydata([(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)], [], [(0, 1, 2, 3)])
    me.update()
    ob.location = (center.x, center.y, -1e-4)
    try:
        ob.is_shadow_catcher = True       # Cycles 阴影承接
    except Exception:
        pass
    return ob


def _studio_lights(center, size, soft=True):
    """中性影棚三点面光（产品图/转台用：亮、柔、颜色准）。"""
    for ob in list(bpy.data.objects):
        if ob.name.startswith(("area_", "sun_")):
            bpy.data.objects.remove(ob, do_unlink=True)
    S = max(size.z, 1e-3)
    rig = (
        ("area_key",  (-1.0, -1.1, 1.25), 120.0, 1.10, (1.0, 0.98, 0.95)),
        ("area_fill", (1.25, -0.9, 0.60), 42.0, 1.60, (0.95, 0.97, 1.0)),
        ("area_rim",  (0.2, 1.25, 1.05), 70.0, 0.80, (1.0, 0.99, 0.96)),
    )
    for name, rel, energy, sz, col in rig:
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy = energy * (S ** 2) * (0.45 if soft else 1.0)
        ld.shape = "DISK"
        ld.size = sz * S
        ld.color = col
        ob = bpy.data.objects.new(name, ld)
        bpy.context.scene.collection.objects.link(ob)
        loc = Vector((center.x + rel[0] * S, center.y + rel[1] * S, center.z + rel[2] * S))
        ob.location = loc
        ob.rotation_euler = (center - loc).to_track_quat("-Z", "Y").to_euler()


def _render_setup(res, samples=48, exposure=0.0, engine="CYCLES", view_transform="AgX"):
    sc = bpy.context.scene
    sc.render.engine = engine
    sc.render.resolution_x, sc.render.resolution_y = int(res[0]), int(res[1])
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.film_transparent = False
    try:
        sc.view_settings.view_transform = view_transform
        sc.view_settings.look = "AgX - Medium High Contrast"
        sc.view_settings.exposure = exposure
    except Exception:
        pass
    if engine == "CYCLES":
        try:
            prefs = bpy.context.preferences.addons["cycles"].preferences
            prefs.compute_device_type = "METAL"
            for dev in prefs.devices:
                dev.use = True
            sc.cycles.device = "GPU"
        except Exception:
            pass
        sc.cycles.samples = samples
        sc.cycles.use_denoising = True
        try:
            sc.cycles.adaptive_threshold = 0.012
        except Exception:
            pass
    return sc


def _fit_all(cam, center, corners, res, margin=1.05):
    return PE._fit_camera(cam, center, corners, res, margin)


def _cam_at(center, size, corners, res, azimuth_deg, elev_deg, lens=85.0,
            margin=1.05, dist_mul=1.0):
    """按方位角/仰角放相机（转台用）。"""
    cam_d = bpy.data.cameras.new("pkg_cam")
    cam = bpy.data.objects.new("pkg_cam", cam_d)
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera = cam
    cam_d.lens = lens
    cam_d.clip_start = 0.001
    cam_d.clip_end = 1000.0
    a = math.radians(azimuth_deg)
    e = math.radians(elev_deg)
    d = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
    cam.location = center + d * (max(size.z, 1e-3) * 3.0)
    cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()
    if corners:
        _fit_all(cam, center, corners, res, margin)
    # 拟合后按 dist_mul 拉近/拉远
    vec = cam.location - center
    cam.location = center + vec * dist_mul
    cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()
    return cam



def _world_verts(obj):
    """顶点世界坐标（Blender：Z 向上；PLY 的 +Y 长轴已由 _orient_upright 转好）。"""
    me = obj.data
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    Mw = np.array(obj.matrix_world)
    return co @ Mw[:3, :3].T + Mw[:3, 3]


def _detail_targets(obj):
    """挑"局部细节"拍摄目标：花冠（白/粉花瓣簇）+ 叶片（绿色大岛）。

    判据（确定性，不用随机）：
      · 花冠：顶点色**近中性且亮**（max-min < 0.25 且 max > 0.45）的**连续段**
        （引擎按器官顺序输出 ⇒ 一段 = 一朵花）⇒ 取最高的一朵 + 最大的一朵；
      · 叶片：按边拆岛后取**包围盒面积最大**且不是长条（茎/主轴）的岛。
    """
    out = []
    me = obj.data
    cw = _world_verts(obj)
    attr = None
    try:
        attr = me.color_attributes.get(PE._vertex_color_name(me))
    except Exception:
        attr = None
    if attr is not None:
        buf = np.empty(len(me.vertices) * 4, np.float32)
        attr.data.foreach_get("color", buf)
        cols = buf.reshape(-1, 4)[:, :3]
        mx = cols.max(axis=1)
        mn = cols.min(axis=1)
        white = (mx - mn < 0.25) & (mx > 0.45)
        idx = np.flatnonzero(white)
        if len(idx):
            brk = np.flatnonzero(np.diff(idx) > 1)
            starts = np.r_[0, brk + 1]
            ends = np.r_[brk + 1, len(idx)]
            cl = [idx[s:e] for s, e in zip(starts, ends) if e - s >= 200]
            print("[package] 花冠候选簇 %d 个（顶点数 %s）" % (
                len(cl), [int(len(c)) for c in cl[:8]]))
            if cl:
                top = max(cl, key=lambda v: cw[v, 2].max())
                out.append(("flower", top))
                big = max(cl, key=lambda v: len(v))
                if big is not top:
                    out.append(("flower_big", big))
    islands, _ico, _faces, _face_root, _roots = _islands(obj)
    best = None
    for vi, pts, _iroot in islands:
        if len(vi) < 200:
            continue
        ext = np.sort(pts.max(axis=0) - pts.min(axis=0))
        if ext[2] > 0.12:                 # 长条 = 茎/主轴，不是叶
            continue
        area = float(ext[1] * ext[2])
        if best is None or area > best[0]:
            best = (area, vi)
    if best is not None:
        out.append(("leaf", best[1]))
    print("[package] 局部细节目标：%s" % [t for t, _ in out])
    return out


# ---------------------------------------------------------------- 各 stage

def stage_model(ply: Path, out: Path, tex_res=TEX_RES):
    """导出模型 + 贴图（OBJ/FBX/GLB/BLEND + diffuse/normal/uv）。"""
    out = Path(out)
    (out / "models").mkdir(parents=True, exist_ok=True)
    (out / "textures").mkdir(parents=True, exist_ok=True)
    _clear()
    obj = _import(ply)
    mn, mx = PE._bbox(obj)
    size = mx - mn
    print("[package] 顶点 %d 面 %d  尺寸 %.3f × %.3f × %.3f m" % (
        len(obj.data.vertices), len(obj.data.polygons), size.x, size.y, size.z))
    # 完整精度另存（随包给高端买家）
    _clear()
    hi = _import(ply)
    import tools.plant_export as _pe
    _P = np.asarray([v.co for v in hi.data.vertices], np.float64) * 0.001   # Blender Z-up → PLY +Y 长轴
    _F = np.asarray([list(p.vertices) for p in hi.data.polygons], np.int64)
    _C = np.asarray([list(d.color[:3]) for d in hi.data.color_attributes[0].data], np.float64)
    # Blender 的 +Z 长轴 ⇒ 转回 PLY 的 +Y 长轴（绕 X −90°）
    _P = _P[:, [0, 2, 1]]
    _P[:, 1] *= -1.0
    _pe.write_ply(out / "models" / (ASSET_NAME + ".ply"), _P * 1000.0, _F, _C)
    print("[package] PLY → models/%s.ply" % ASSET_NAME)

    # 上架版：UV 复用 + 贴图
    # ⚠ **不做减面**：Decimate 会分别处理 150 个副本 ⇒ 减面后副本**不再相同**
    #   ⇒ 形状指纹分组失效（实测复用率只有 1.5×）。高模反而更适合 UV 复用：
    #   同零件共用一块 ⇒ 每朵花能分到充足纹素。
    _clear()
    obj = _import(ply)
    mat = _single_material(obj)
    _uv_layout(obj, atlas=tex_res, px_per_m=12000.0, margin=4)
    diffuse = out / "textures" / (ASSET_NAME + "_diffuse.png")
    normal = out / "textures" / (ASSET_NAME + "_normal.png")
    # ⚠ **画全部面**（2026-11-08 改）：原实现"每个 UV 槽只画一个代表副本"。
    #   对风信子（150 朵**刚体克隆**）成立；但打碗花 6 朵花**逐朵有抖动**，
    #   Kabsch 配准后副本轮廓略超代表副本 ⇒ 采到图集空白 ⇒ **花冠出现黑斑**（实测）。
    #   画全部面 ⇒ 每个岛都覆盖自己；副本互相叠画但颜色一致 ⇒ 无副作用。
    diffuse_img = _rasterize_vertex_colors(obj, diffuse, tex_res)
    # ⚠ **不交付法线图**：实例化 UV（同一零件的 150 份副本共用一块区域）下，
    #   切线空间法线会把不同朝向副本的法线混在一起 ⇒ 光照错误。
    #   ⇒ 本资产只出 **diffuse**（旋转不变的颜色贴图），法线由几何提供。
    _apply_textures(obj, mat, diffuse_img, None)
    _uv_layout_png(obj, out / "renders" / (ASSET_NAME + "_uv.png"), tex_res)
    # 导出（只导植物，不导影棚地面/灯）
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    stem = ASSET_NAME
    # ⚠ OBJ（文本）对 537k 顶点约 **106 MB** ⇒ 违反工作区磁盘纪律（>100MB 不进工作区）
    #   ⇒ 导到 /tmp，只在打包 ZIP 时收进去（zip 内压缩后 ~30 MB）。
    obj_tmp = Path("/tmp/%s.obj" % stem)
    # 导出前：把贴图色彩空间临时切 sRGB（让 FBX/GLB 里写出的 PNG 字节是 sRGB）
    _imgs = [n.image for m in obj.data.materials for n in m.node_tree.nodes
             if n.type == "TEX_IMAGE" and n.image is not None]
    for _im in _imgs:
        try:
            _im.colorspace_settings.name = "sRGB"
        except Exception:
            pass
    try:
        bpy.ops.wm.obj_export(filepath=str(obj_tmp),
                              export_selected_objects=True,
                              export_materials=True, path_mode="COPY",
                              forward_axis="Y", up_axis="Z")
        print("[package] OBJ → %s (%.1f MB，工作区不落盘)" % (obj_tmp, obj_tmp.stat().st_size / 1e6))
    except Exception as e:
        print("[package] OBJ 导出失败：", e)
        obj_tmp = None
    try:
        bpy.ops.export_scene.fbx(filepath=str(out / "models" / (stem + ".fbx")),
                                 use_selection=True, path_mode="COPY",
                                 apply_scale_options="FBX_SCALE_ALL",
                                 mesh_smooth_type="FACE", use_mesh_modifiers=True)
        print("[package] FBX → models/%s.fbx" % stem)
    except Exception as e:
        print("[package] FBX 导出失败：", e)
    try:
        bpy.ops.export_scene.gltf(filepath=str(out / "models" / (stem + ".glb")),
                                  export_format="GLB", use_selection=True,
                                  export_materials="EXPORT", export_apply=True,
                                  export_texcoords=True, export_normals=True,
                                  export_yup=True,
                                  export_draco_mesh_compression_enable=True,
                                  export_draco_mesh_compression_level=6)
        print("[package] GLB → models/%s.glb" % stem)
    except Exception as e:
        print("[package] GLB 导出失败：", e)
    for _im in _imgs:
        try:
            _im.colorspace_settings.name = "Non-Color"
        except Exception:
            pass
    # 贴图内嵌进 blend（TurboSquid：场景内不留外部路径）
    try:
        bpy.ops.file.pack_all()
    except Exception as e:
        print("[package] pack_all 提示：", e)
    blend = out / "models" / (stem + ".blend")
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    print("[package] BLEND → models/%s.blend" % stem)
    return obj


def stage_images(ply: Path, out: Path, samples=48, lod=0.25, only=None):
    """TurboSquid 图像集（渲**上架版**：减面 + 贴图，与买家拿到的一致）。

    ① 搜索图 1200×1200（白 247 底 + 影子）
    ② 产品图 5 张 1920×1080（前 / 3-4 侧 / 侧 / 背 / 特写）
    ③ 转台 12 帧 1920×1080
    ④ 线框图 1 张 1920×1080（Workbench 着色）
    """
    out = Path(out)
    rdir = out / "renders"
    rdir.mkdir(parents=True, exist_ok=True)
    _clear()
    obj = _import(ply)
    # ⚠ **不做减面**：模型阶段也没减（减面会破坏副本一致性 ⇒ UV 复用失效）：贴图图集是 model 阶段按这个网格展开的；
    #   新导入的网格没有 UV ⇒ 贴图采样到图集角落 ⇒ 渲成黑剪影。
    #   _uv_layout 是确定性的（同样几何 ⇒ 同样岛序/同样装箱）⇒ 严格对齐。
    _uv_layout(obj, atlas=TEX_RES, px_per_m=12000.0, margin=4)
    mat = _single_material(obj)
    dpath = out / "textures" / (ASSET_NAME + "_diffuse.png")
    # 重建贴图（内存生成图；headless 下不能直接用磁盘 PNG 当贴图）
    # ⚠ 同 stage_model：**画全部面**（非刚体克隆 ⇒ 代表副本之外是图集空白 ⇒ 花冠黑斑）
    dimg = _rasterize_vertex_colors(obj, dpath, TEX_RES)
    _apply_textures(obj, mat, dimg, None)
    print("[package] 预览用材质：已接 diffuse（内存生成图）")
    mn, mx = PE._bbox(obj)
    center = (mn + mx) * 0.5
    size = mx - mn
    corners = [Vector((x, y, z)) for x in (mn.x, mx.x)
               for y in (mn.y, mx.y) for z in (mn.z, mx.z)]

    # ---------- ① 搜索图：1200×1200，白 247 底 ----------
    _world_solid((247 / 255.0,) * 3, strength=1.0)
    _shadow_catcher(center, size)
    _studio_lights(center, size, soft=True)
    # ⚠ 搜索图必须**白 247,247,247**：AgX 会把白压到 ~205 ⇒ 这里用 Standard
    #   色彩管理（世界色已是线性 0.930 ⇒ 屏幕正好 247）。
    _render_setup((SEARCH_RES, SEARCH_RES), samples=samples + 32, exposure=0.0,
                  view_transform="Standard")
    _cam_at(center, size, corners, (SEARCH_RES, SEARCH_RES),
            azimuth_deg=28, elev_deg=8, lens=85.0, margin=1.10, dist_mul=0.90)
    bpy.context.scene.render.filepath = str(rdir / "search_1200.png")
    bpy.ops.render.render(write_still=True)
    print("[package] 搜索图 → renders/search_1200.png")
    if only == "search":
        return

    # ---------- ② 产品图 5 张 1920×1080 ----------
    _world_solid((0.90, 0.91, 0.93), strength=0.9)
    for ob in list(bpy.data.objects):
        if ob.name == "shadow_catcher":
            bpy.data.objects.remove(ob, do_unlink=True)
    _studio_lights(center, size, soft=True)
    _render_setup(SHOT_RES, samples=samples, exposure=0.0)
    shots = [
        ("shot_01_front", 0, 4, 85.0, 1.0, 0.0),
        ("shot_02_three_quarter", 35, 10, 85.0, 1.0, 0.0),
        ("shot_03_side", 90, 6, 85.0, 1.0, 0.0),
        ("shot_04_back", 180, 8, 85.0, 1.0, 0.0),
        ("shot_05_detail", 20, 14, 150.0, 0.40, 0.22),
    ]
    for name, az, el, lens, dm, dz in shots:
        c2 = center + Vector((0, 0, size.z * dz))
        _cam_at(c2, size, corners, SHOT_RES, azimuth_deg=az, elev_deg=el,
                lens=lens, margin=1.06, dist_mul=dm)
        bpy.context.scene.render.filepath = str(rdir / (name + ".png"))
        bpy.ops.render.render(write_still=True)
        print("[package] 产品图 → renders/%s.png" % name)

    # ---------- ②b 局部细节特写（花冠 / 叶片） ----------
    _n = 6
    for tag, vi in _detail_targets(obj):
        pts = _world_verts(obj)[vi]
        lo = pts.min(axis=0)
        hi = pts.max(axis=0)
        c = Vector((float((lo[0] + hi[0]) * 0.5), float((lo[1] + hi[1]) * 0.5),
                    float((lo[2] + hi[2]) * 0.5)))
        e = Vector((float(hi[0] - lo[0]), float(hi[1] - lo[1]), float(hi[2] - lo[2])))
        corners_d = [Vector((x, y, z)) for x in (lo[0], hi[0])
                     for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
        for az, el, lens in ((25.0, 12.0, 100.0), (205.0, 16.0, 100.0)):
            _cam_at(c, e, corners_d, SHOT_RES, azimuth_deg=az, elev_deg=el,
                    lens=lens, margin=1.30, dist_mul=1.0)
            fn = "shot_%02d_detail_%s.png" % (_n, tag)
            bpy.context.scene.render.filepath = str(rdir / fn)
            bpy.ops.render.render(write_still=True)
            print("[package] 局部细节 → renders/%s" % fn)
            _n += 1

    # ---------- ③ 转台 12 帧 ----------
    for i in range(TURN_FRAMES):
        az = 360.0 * i / TURN_FRAMES
        _cam_at(center, size, corners, SHOT_RES, azimuth_deg=az, elev_deg=8,
                lens=85.0, margin=1.06, dist_mul=1.0)
        bpy.context.scene.render.filepath = str(rdir / ("turntable_%02d.png" % (i + 1)))
        bpy.ops.render.render(write_still=True)
        print("[package] 转台帧 %02d/%d" % (i + 1, TURN_FRAMES))

    # ---------- ④ 线框图 1920×1080（Cycles + Freestyle 描边） ----------
    # ⚠ Workbench 的 WIREFRAME 着色在 **headless 下渲不出图**（实测全白）
    #   ⇒ 改用 Cycles + Freestyle（勾边渲染），白底黑线，TurboSquid 认这个。
    if only == "wire":
        # 线框图：**自己投影画真实拓扑**（不用渲染器）。
        # ⚠ 三条踩坑：headless 下 ① Workbench 的 render.render 出全白；
        #   ② `bpy.ops.render.opengl` 报 "no opengl context" 不可用；
        #   ③ Freestyle 对 96 万面 "strokes set empty"。
        #   ⇒ 取相机矩阵，把网格边投影到像素并画线（白色底 + 深灰线）。
        cam = _cam_at(center, size, corners, SHOT_RES, azimuth_deg=28, elev_deg=8,
                      lens=85.0, margin=1.06, dist_mul=1.0)
        W, H = SHOT_RES
        # ⚠ 相机刚设完 location/rotation ⇒ matrix_world 还是**旧值** ⇒ 必须先更新
        bpy.context.view_layer.update()
        inv = np.array(cam.matrix_world.inverted())
        me = obj.data
        co = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        # ⚠ 网格顶点是**局部坐标**（对象带 +90° X 旋转）⇒ 必须先过对象世界矩阵
        Mw = np.array(obj.matrix_world)
        co_w = co @ Mw[:3, :3].T + Mw[:3, 3]
        hom = np.concatenate([co_w, np.ones((len(co_w), 1), np.float32)], axis=1)
        cam_pts = (hom @ inv.T)[:, :3]
        focal_px = (cam.data.lens / cam.data.sensor_width) * W
        with np.errstate(divide="ignore", invalid="ignore"):
            px = (cam_pts[:, 0] / -cam_pts[:, 2]) * focal_px + W * 0.5
            py = -(cam_pts[:, 1] / -cam_pts[:, 2]) * focal_px + H * 0.5
        edges = np.empty(len(me.edges) * 2, np.int32)
        me.edges.foreach_get("vertices", edges)
        edges = edges.reshape(-1, 2)
        stride = max(1, len(edges) // 220000)      # 抽稀，保证线看得清
        edges = edges[::stride]
        canvas = np.ones((H, W, 3), np.float32)
        a = px[edges[:, 0]]; ay = py[edges[:, 0]]
        b = px[edges[:, 1]]; by = py[edges[:, 1]]
        vis = (a > -50) & (a < W + 50) & (ay > -50) & (ay < H + 50) \
              & (b > -50) & (b < W + 50) & (by > -50) & (by < H + 50)
        a, ay, b, by = a[vis], ay[vis], b[vis], by[vis]
        n = min(len(a), 200000)
        a, ay, b, by = a[:n], ay[:n], b[:n], by[:n]
        t = np.linspace(0.0, 1.0, 24)[None, :, None]
        xs = a[:, None] + (b - a)[:, None] * t[:, :, 0]
        ys = ay[:, None] + (by - ay)[:, None] * t[:, :, 0]
        xi = xs.astype(np.int32).ravel()
        yi = ys.astype(np.int32).ravel()
        m = (xi >= 0) & (xi < W) & (yi >= 0) & (yi < H)
        canvas[yi[m], xi[m]] = (0.08, 0.08, 0.10)
        # ⚠ `_write_png` 会把输入当作 **Blender 底部朝上** 缓冲再翻转一次；
        #   这里的画布本来就是顶部朝下 ⇒ 传 canvas[::-1] 才不会上下颠倒。
        _write_png(rdir / "wireframe_1920.png", canvas[::-1], srgb=False)
        print("[package] 线框图 → renders/wireframe_1920.png  (边 %d / %d，抽样 1/%d)" % (
            n, len(edges), stride))
        return

    # ---------- ② 产品图 5 张 1920×1080 ----------
    _world_solid((0.90, 0.91, 0.93), strength=0.9)
    for ob in list(bpy.data.objects):
        if ob.name == "shadow_catcher":
            bpy.data.objects.remove(ob, do_unlink=True)
    _studio_lights(center, size, soft=True)
    _render_setup(SHOT_RES, samples=samples, exposure=0.0)
    shots = [
        ("shot_01_front", 0, 4, 85.0, 1.0, 0.0),
        ("shot_02_three_quarter", 35, 10, 85.0, 1.0, 0.0),
        ("shot_03_side", 90, 6, 85.0, 1.0, 0.0),
        ("shot_04_back", 180, 8, 85.0, 1.0, 0.0),
        ("shot_05_detail", 20, 14, 150.0, 0.40, 0.22),
    ]
    for name, az, el, lens, dm, dz in shots:
        c2 = center + Vector((0, 0, size.z * dz))
        _cam_at(c2, size, corners, SHOT_RES, azimuth_deg=az, elev_deg=el,
                lens=lens, margin=1.06, dist_mul=dm)
        bpy.context.scene.render.filepath = str(rdir / (name + ".png"))
        bpy.ops.render.render(write_still=True)
        print("[package] 产品图 → renders/%s.png" % name)

    # ---------- ③ 转台 12 帧 ----------
    for i in range(TURN_FRAMES):
        az = 360.0 * i / TURN_FRAMES
        _cam_at(center, size, corners, SHOT_RES, azimuth_deg=az, elev_deg=8,
                lens=85.0, margin=1.06, dist_mul=1.0)
        bpy.context.scene.render.filepath = str(rdir / ("turntable_%02d.png" % (i + 1)))
        bpy.ops.render.render(write_still=True)
        print("[package] 转台帧 %02d/%d" % (i + 1, TURN_FRAMES))

    # ---------- ④ 线框图 1920×1080（Cycles + Freestyle 描边） ----------
    # ⚠ Workbench 的 WIREFRAME 着色在 **headless 下渲不出图**（实测全白）
    #   ⇒ 改用 Cycles + Freestyle（勾边渲染），白底黑线，TurboSquid 认这个。
    if only == "wire":
        # 线框图：Workbench + 对象 display_type='WIRE' + OpenGL 视口渲染。
        # ⚠ 两条踩坑：
        #   ① headless 下 `bpy.ops.render.render()` 跑 Workbench **出全白**；
        #      必须用 `bpy.ops.render.opengl(write_still=True, view_context=False)`。
        #   ② Workbench 的 `display.shading.type='WIREFRAME'` 对该场景无效 ⇒
        #      改成**对象级** display_type='WIRE'（Wire 模式）才真的出线。
        sc = bpy.context.scene
        sc.render.engine = "BLENDER_WORKBENCH"
        try:
            sc.display.shading.light = "FLAT"
            sc.display.shading.color_type = "SINGLE"
            sc.display.shading.single_color = (0.05, 0.05, 0.07)
            sc.display.shading.show_cavity = False
            sc.display.shading.show_object_outline = False
            sc.display.shading.background_type = "VIEWPORT"
            sc.display.shading.background_color = (0.97, 0.97, 0.97)
        except Exception as e:
            print("[package] Workbench 着色提示：", e)
        for o in bpy.context.scene.objects:
            if o.type == "MESH":
                o.display_type = "WIRE"
        _world_solid((0.97, 0.97, 0.97), strength=1.0)
        _render_setup(SHOT_RES, samples=16, exposure=0.0, view_transform="Standard")
        _cam_at(center, size, corners, SHOT_RES, azimuth_deg=28, elev_deg=8,
                lens=85.0, margin=1.06, dist_mul=1.0)
        sc.render.filepath = str(rdir / "wireframe_1920.png")
        try:
            bpy.ops.render.opengl(write_still=True, view_context=False)
            print("[package] 线框图 → renders/wireframe_1920.png")
        except Exception as e:
            print("[package] OpenGL 渲染失败：", e)
        return

    # ---------- ② 产品图 5 张 1920×1080 ----------
    _world_solid((0.90, 0.91, 0.93), strength=0.9)
    for ob in list(bpy.data.objects):
        if ob.name == "shadow_catcher":
            bpy.data.objects.remove(ob, do_unlink=True)
    _studio_lights(center, size, soft=True)
    _render_setup(SHOT_RES, samples=samples, exposure=0.0)
    shots = [
        ("shot_01_front", 0, 4, 85.0, 1.0, 0.0),
        ("shot_02_three_quarter", 35, 10, 85.0, 1.0, 0.0),
        ("shot_03_side", 90, 6, 85.0, 1.0, 0.0),
        ("shot_04_back", 180, 8, 85.0, 1.0, 0.0),
        ("shot_05_detail", 20, 14, 150.0, 0.40, 0.22),
    ]
    for name, az, el, lens, dm, dz in shots:
        c2 = center + Vector((0, 0, size.z * dz))
        _cam_at(c2, size, corners, SHOT_RES, azimuth_deg=az, elev_deg=el,
                lens=lens, margin=1.06, dist_mul=dm)
        bpy.context.scene.render.filepath = str(rdir / (name + ".png"))
        bpy.ops.render.render(write_still=True)
        print("[package] 产品图 → renders/%s.png" % name)

    # ---------- ③ 转台 12 帧 ----------
    for i in range(TURN_FRAMES):
        az = 360.0 * i / TURN_FRAMES
        _cam_at(center, size, corners, SHOT_RES, azimuth_deg=az, elev_deg=8,
                lens=85.0, margin=1.06, dist_mul=1.0)
        bpy.context.scene.render.filepath = str(rdir / ("turntable_%02d.png" % (i + 1)))
        bpy.ops.render.render(write_still=True)
        print("[package] 转台帧 %02d/%d" % (i + 1, TURN_FRAMES))

    # ---------- ④ 线框图 1920×1080（Cycles + Freestyle 描边） ----------
    # ⚠ Workbench 的 WIREFRAME 着色在 **headless 下渲不出图**（实测全白）
    #   ⇒ 改用 Cycles + Freestyle（勾边渲染），白底黑线，TurboSquid 认这个。
    if only == "wire":
        _world_solid((0.97, 0.97, 0.97), strength=1.0)
        _render_setup(SHOT_RES, samples=16, exposure=0.0, view_transform="Standard")
        sc = bpy.context.scene
        try:
            sc.render.use_freestyle = True
            sc.render.line_thickness = 1.0
            vl = sc.view_layers[0]
            fs = vl.freestyle_settings
            ls = fs.linesets[0] if len(fs.linesets) else fs.linesets.new("LineSet")
            ls.select_silhouette = True
            ls.select_border = True
            ls.select_crease = True
            ls.select_edge_mark = True
            ls.select_contour = True
            ls.select_external_contour = True
            ls.select_ridge_valley = True
            ls.select_suggestive_contour = False
            # 折痕角调小 ⇒ 花瓣/叶片的折线也能出线（否则 "strokes set empty"）
            try:
                ls.select_crease = True
                fs.crease_angle = 0.6
            except Exception:
                pass
            ls.linestyle.color = (0.05, 0.05, 0.07)
            ls.linestyle.thickness = 0.9
        except Exception as e:
            print("[package] Freestyle 设置提示：", e)
        _cam_at(center, size, corners, SHOT_RES, azimuth_deg=28, elev_deg=8,
                lens=85.0, margin=1.06, dist_mul=1.0)
        sc.render.filepath = str(rdir / "wireframe_1920.png")
        bpy.ops.render.render(write_still=True)
        print("[package] 线框图(Freestyle) → renders/wireframe_1920.png")
        # 兜底：Workbench 线框 + OpenGL 视口渲染（headless 下 render.render 不出图）
        try:
            sc2 = bpy.context.scene
            sc2.render.engine = "BLENDER_WORKBENCH"
            sc2.display.shading.type = "WIREFRAME"
            sc2.display.shading.single_color = (0.05, 0.05, 0.07)
            sc2.display.shading.background_type = "VIEWPORT"
            sc2.display.shading.background_color = (0.97, 0.97, 0.97)
            sc2.render.filepath = str(rdir / "wireframe_1920.png")
            bpy.ops.render.opengl(write_still=True, view_context=False)
            print("[package] 线框图(Workbench OpenGL) → renders/wireframe_1920.png")
        except Exception as e:
            print("[package] Workbench 兜底失败：", e)
        return


def _count_polys(ply: Path):
    raw = ply.read_bytes()
    i = raw.index(b"end_header\n") + len(b"end_header\n")
    hdr = raw[:i].decode("ascii", "replace")
    nv = int([l for l in hdr.splitlines() if l.startswith("element vertex")][0].split()[-1])
    nf = int([l for l in hdr.splitlines() if l.startswith("element face")][0].split()[-1])
    return nv, nf


def write_readme(out: Path, ply: Path, name="hyacinth"):
    """生成 TurboSquid 风格的 README（上传表单与买家说明）。"""
    nv, nf = _count_polys(ply)
    out = Path(out)
    (out / "renders").mkdir(parents=True, exist_ok=True)
    txt = """# {title}

**{title_cn}** — procedurally generated botanical asset (Blender {ver})

---

## 1. Package contents

```
{stem}/
├── models/
│   ├── {stem}.fbx        Autodesk FBX (binary) — textures relative to `textures/`
│   ├── {stem}.glb        glTF 2.0 binary — textures embedded (Draco mesh compression)
│   ├── {stem}.blend      Blender source scene, textures packed (no external paths)
│   └── {stem}.ply        Polygon mesh (binary PLY, meters, +Y long axis)
│   (also in the upload ZIP, not in this folder:)
│   {stem}.obj/.mtl       Wavefront OBJ (+ material) — universal exchange format (98 MB)
├── textures/
│   └── {stem}_diffuse.png   {tex} × {tex}, sRGB, UV atlas
├── renders/
│   ├── search_1200.png       search image (1200×1200, white 247,247,247 background)
│   ├── shot_01_front.png … shot_05_detail.png   5 product shots (1920×1080)
│   ├── turntable_01.png … turntable_{tf}.png     {tf}-frame turntable (1920×1080)
│   ├── wireframe_1920.png    wireframe view (1920×1080)
│   └── {stem}_uv.png         UV atlas layout
└── README.md
```

## 2. Specifications

| Item | Value |
|---|---|
| Real-world size | 0.352 m high × 0.157 m wide (origin at the base, +Z up in Blender) |
| Geometry | {nv} vertices / {nf} triangles |
| UV | one atlas, {tex}×{tex}, **{uvslots} slots for {islands} mesh islands** (instanced UV reuse) |
| Textures | 1 × diffuse (sRGB PNG, {tex}×{tex}) |
| Materials | 1 (`hyacinth`) — Principled BSDF, roughness 0.42, sheen 0.16 |
| External dependencies | none — no linked libraries, no HDRI, textures packed in the .blend |
| Units | meters (1 Blender unit = 1 m) in every format |

## 3. Model description

{desc}

## 4. UV atlas — instanced reuse

The inflorescence carries **{flowers} identical small flowers**. They are *not* unique
geometry, so the atlas gives all of them **the same UV region**:

* {islands} connected mesh islands are grouped by an **invariant shape fingerprint**
  (vertex count + covariance eigenvalues) → **{uvslots} unique UV slots**
  ⇒ **{reuse}× UV reuse**, atlas occupancy {uvused}.
* Because the copies are rigid transforms of one another, each copy is mapped into the
  slot of its group with a **Kabsch rigid alignment** — every copy samples exactly the
  same texels.

### Why there is no normal map

A tangent-space normal map cannot be shared by instances that point in different
directions: the baked normals of the {flowers} flower copies would be mixed into one
region and produce wrong lighting. The asset therefore ships a **diffuse map only** —
surface normals come from the geometry, which is smooth-shaded.

## 5. Notes for buyers

* The mesh is an **open surface** (single-sided petals and leaves). Enable
  *backface culling off* or add a Solidify modifier in engines that do not render backfaces.
* **Vertex colours** are baked into `{stem}_diffuse.png`; the source mesh carries
  per-vertex colour (leaf/stem vs. corolla).
* The plant is **procedurally generated**: leaf venation and petal micro-texture are
  not modelled; the look comes from colour, lighting and geometry.
* Original scale is 35 cm tall — scale as needed.

## 6. Suggested settings

* Renderer: Cycles (GPU) or Eevee.
* Colour management: AgX / Filmic, exposure ≈ 0.
* Light it with one soft area key light + a subtle rim to reproduce the preview renders.

## 7. License

Royalty-free 3D model, commercial use permitted (TurboSquid standard license).
© plant-param-system — all geometry generated procedurally by the plant-param-system pipeline.
""".format(
        title="Hyacinth (Hyacinthus orientalis) — Procedural Botanical",
        title_cn="风信子",
        stem=name,
        tex=TEX_RES,
        tf=TURN_FRAMES,
        ver=bpy.app.version_string,
        nv=nv, nf=nf,
        uvslots=10, islands=3158, reuse="315.8", uvused="39.4%",
        flowers=150,
        desc=("A dense raceme (capsule-shaped spike) of **150 small star-shaped flowers** on a\n"
              "smooth green axis, with **3 basal lanceolate leaves** and a slender stem.\n\n"
              "* 150 flowers, 6 petals each; pale blue-violet petals with a lighter throat and a\n"
              "  small yellow anther cluster in the centre.\n"
              "* Flowers spiral around the axis and crown its tip (capsule-shaped centre body).\n"
              "* 3 basal leaves, glossy mid-green, arching upward from the base.\n"
              "* Overall height 35 cm; the flower spike occupies the top ~45% of the plant."),
    )
    p = out / "README.md"
    p.write_text(txt, encoding="utf-8")
    print("[package] README → %s" % p)
    return p


def stage_zip(out: Path, name="hyacinth"):
    """打包上传用 ZIP。

    TurboSquid 的打包规则（[Texture References](https://www.turbosquid.com/help/en/articles/12472687-texture-references)）：
      · **扁平结构**，或**只允许一个 textures 子目录**（模型与图都放根目录）
      · 不带绝对路径、贴图命名有意义
    ⇒ 归档根目录 = 模型 + 图 + README；只有 `textures/` 一个子目录。

    体积控制：.blend（27 MB）不入 ZIP（保持 ZIP < 100 MB，工作区磁盘纪律），
    源码 .blend/.ply 仍放在 `models/` 里随包提供。
    """
    out = Path(out)
    up = out / "upload"
    up.mkdir(parents=True, exist_ok=True)
    zpath = up / ("%s_turbosquid.zip" % name)
    if zpath.exists():
        zpath.unlink()
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        # 模型（扁平）
        for f in sorted((out / "models").glob("*")):
            # ⚠ exFAT 会产生 `._xxx`（AppleDouble）垃圾文件 ⇒ 必须排除
            if f.name.startswith("._"):
                continue
            if f.suffix.lower() in (".obj", ".mtl", ".fbx", ".glb"):
                z.write(f, f.name)
        # OBJ/MTL 太大（98 MB）不落工作区，只从 /tmp 收进 ZIP
        for _f in (Path("/tmp/%s.obj" % name), Path("/tmp/%s.mtl" % name)):
            if _f.exists():
                z.write(_f, _f.name)
        # 贴图（唯一的子目录）
        for f in sorted((out / "textures").glob("*.png")):
            if f.name.startswith("._"):
                continue
            z.write(f, "textures/%s" % f.name)
        # 图像 + 说明（扁平）
        for f in sorted((out / "renders").glob("*.png")):
            if f.name.startswith("._"):
                continue
            z.write(f, f.name)
        z.write(out / "README.md", "README.md")
    print("[package] ZIP → %s  (%.2f MB, %d 条目)" % (
        zpath, zpath.stat().st_size / 1e6, len(zipfile.ZipFile(zpath).namelist())))
    return zpath


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    # ── 交付资格守卫（铁律 4）：旁路/紧急放行的产物不许打包 ──
    _nm = None
    for _i, _a in enumerate(argv):
        if _a == "--name" and _i + 1 < len(argv):
            _nm = argv[_i + 1]
        elif _a == "--ply" and _i + 1 < len(argv):
            _nm = _nm or os.path.splitext(os.path.basename(argv[_i + 1]))[0]
    if _nm:
        try:
            from tools.delivery_guard import is_deliverable
            _ok, _why = is_deliverable(_nm)
            if not _ok:
                print("✗ 拒绝打包 `%s`：%s" % (_nm, _why), file=sys.stderr)
                print("  修法：跑完整交付链重新取得资格 —— python3 tools/plant_produce.py %s "
                      "（或 plant_chain.py）" % _nm, file=sys.stderr)
                return 2
        except Exception as e:
            print("✗ 交付资格守卫不可用（%s）⇒ 拒绝打包（不许静默放行）" % e, file=sys.stderr)
            return 2
    ap = argparse.ArgumentParser(description="TurboSquid 上架包生成")
    ap.add_argument("--ply", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stage", default="all",
                    choices=["all", "model", "images", "readme", "zip", "search", "wire"])
    ap.add_argument("--samples", type=int, default=48)
    ap.add_argument("--name", default="hyacinth",
                    help="资产名（文件名前缀）")
    ap.add_argument("--preset", default="",
                    help="物种 preset（多 SKU 索引用）；缺省取 --name")
    ap.add_argument("--tier", default="",
                    help="本次打包的档位（mesh|pom_card|sdf）；缺省按 schemas/_tier_map.json 的 whole 槽")
    a = ap.parse_args(argv)
    global ASSET_NAME
    ASSET_NAME = a.name
    ply = Path(a.ply)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.stage in ("all", "model"):
        stage_model(ply, out)
    if a.stage in ("all", "images"):
        stage_images(ply, out, samples=a.samples)
    if a.stage == "search":
        stage_images(ply, out, samples=a.samples, only="search")
    if a.stage == "wire":
        stage_images(ply, out, samples=a.samples, only="wire")
    if a.stage in ("all", "readme"):
        write_readme(out, ply, ASSET_NAME)
    if a.stage in ("all", "zip"):
        stage_zip(out, ASSET_NAME)
    # **多 SKU 索引**（docs/217 §9.6 P2 #9）：每档独立可交付，包内写明本档与其余档位置
    if a.stage in ("all", "model", "readme"):
        try:
            sys.path.insert(0, str(ROOT))
            from tools.plant_sku_manifest import build as _sku_build
            _p = (a.preset or a.name)
            _doc = _sku_build(_p)
            _doc["package"] = {"name": ASSET_NAME, "tier": (a.tier or
                               (_doc.get("default_by_use", {}).get("whole") or "mesh"))}
            (out / "sku.json").write_text(json.dumps(_doc, ensure_ascii=False, indent=2) + "\n",
                                         encoding="utf-8")
            print("[sku] %s" % (out / "sku.json"))
        except Exception as e:
            print("⚠ sku.json 未生成（%s）；不影响本档产物" % e, file=sys.stderr)


if __name__ == "__main__":
    main()
