#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""树皮**高模 → 烘焙贴图**（geometry-first）：

  ① 高密度圆柱网格（周向 512 × 轴向 1024）作为**真高模**
  ② 顶点按植物学特征做几何位移（裂隙沟槽 / 皮孔唇形隆起 / 木栓颗粒），位移后
     modifier 被 **apply** ⇒ 网格本身就是树皮形状（不是贴图假象）
  ③ 每个顶点写**特征顶点色**（R=裂隙 G=皮孔缝 B=皮孔隆起 A=地衣），着色由特征驱动
  ④ 从高模烘焙到 UV（长条 1024×2048，覆盖 400×1200mm）：
       albedo  ← 高模表面颜色（DIFFUSE/COLOR）
       normal  ← 高模几何 → 低模（selected_to_active，tangent space）
       AO      ← 高模自遮蔽（裂隙里的暗部来自几何）
       roughness ← 高模表面粗糙度
  ⑤ 输出 baked 贴图 + 高模/低模渲染

用法：
  tools/blender/blender.sh --background --python tools/bark_bake.py -- \
      --texdir assets/bark/prunus_persica_sculpt_s1 --outdir exports/_compare --res 1024x2048
"""
import argparse
import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS)
import plant_env as PE  # noqa: E402

ROOT = os.path.dirname(TOOLS)


def _args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--texdir", required=True)
    ap.add_argument("--outdir", default="exports/_compare")
    ap.add_argument("--res", default="1024x2048")
    ap.add_argument("--seg-u", type=int, default=512)
    ap.add_argument("--seg-v", type=int, default=1024)
    ap.add_argument("--low-u", type=int, default=96)
    ap.add_argument("--low-v", type=int, default=8)
    ap.add_argument("--samples", type=int, default=48)
    ap.add_argument("--device", default="metal")
    return ap.parse_args(argv)


def _cylinder(name, seg_u, seg_v, radius, height):
    ii, jj = np.meshgrid(np.arange(seg_u, dtype=np.float32), np.arange(seg_v + 1, dtype=np.float32))
    ang = 2 * np.pi * ii / seg_u
    verts = np.stack([radius * np.cos(ang), radius * np.sin(ang), height * jj / seg_v], -1).reshape(-1, 3)
    p0 = (jj[:-1, :-1] * seg_u + ii[:-1, :-1]).ravel().astype(np.int32)
    p1 = (jj[:-1, :-1] * seg_u + (ii[:-1, :-1] + 1) % seg_u).ravel().astype(np.int32)
    p2 = ((jj[:-1, :-1] + 1) * seg_u + (ii[:-1, :-1] + 1) % seg_u).ravel().astype(np.int32)
    p3 = ((jj[:-1, :-1] + 1) * seg_u + ii[:-1, :-1]).ravel().astype(np.int32)
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts.tolist(), [], np.stack([p0, p1, p2, p3], 1).tolist())
    me.update()
    uvl = me.uv_layers.new(name="UVMap")
    # UV 必须按【顶点索引】算（Blender 会按顶点索引重排 polygon 顺序，按"面序号"推会全部错位
    # ⇒ u/v 错配成螺旋，烘出来是斜带）。顶点索引 = j*seg_u + i，实测已验证。
    vi = np.empty(len(me.loops), dtype=np.int32)
    me.loops.foreach_get("vertex_index", vi)
    u = (vi % seg_u) / float(seg_u)
    v = (vi // seg_u) / float(seg_v)
    # 唯一需要特判的是首尾相接那一圈面：i=seg_u-1 的面 u 要取 1.0（否则跨越整张贴图 ⇒ 竖线伪影）
    u4 = u.reshape(-1, 4).copy()
    wrap = (u4.min(axis=1) == 0.0) & (u4.max(axis=1) > 0.9)
    for r in np.where(wrap)[0]:
        u4[r][u4[r] == 0.0] = 1.0
    uv = np.stack([u4.ravel(), v], 1).ravel()
    uvl.data.foreach_set("uv", uv)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def _img(path, non_color=False, size=None, name=None):
    if path and os.path.exists(path):
        im = bpy.data.images.load(path, check_existing=True)
    else:
        im = bpy.data.images.new(name, width=size[0], height=size[1], alpha=False)
    if non_color:
        try:
            im.colorspace_settings.name = "Non-Color"
        except Exception:
            pass
    return im


def _mat_high(name, palette, rough, target_img, fd_mm, lent_max, gran_max):
    """高模材质：特征顶点色 → 各特征各自的着色（裂隙暗、皮孔深、地衣灰、颗粒微亮）。"""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.attribute_name = "feat"
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(attr.outputs["Color"], sep.inputs["Color"])

    def mix(color1, color2, fac_node, fac_mul):
        m = nt.nodes.new("ShaderNodeMixRGB")
        m.inputs["Color1"].default_value = (*color1, 1.0)
        m.inputs["Color2"].default_value = (*color2, 1.0)
        f = nt.nodes.new("ShaderNodeMath")
        f.operation = "MULTIPLY"
        f.inputs[1].default_value = float(fac_mul)
        nt.links.new(fac_node, f.inputs[0])
        nt.links.new(f.outputs["Value"], m.inputs["Fac"])
        return m

    c = mix(palette["base"], palette["deep"], sep.outputs["Red"], 1.0)          # 裂隙
    m2 = nt.nodes.new("ShaderNodeMixRGB")
    nt.links.new(c.outputs["Color"], m2.inputs["Color1"])
    m2.inputs["Color2"].default_value = (*palette["lent"], 1.0)
    g = nt.nodes.new("ShaderNodeMath"); g.operation = "MULTIPLY"; g.inputs[1].default_value = 0.85
    nt.links.new(sep.outputs["Green"], g.inputs[0])
    nt.links.new(g.outputs["Value"], m2.inputs["Fac"])
    m3 = nt.nodes.new("ShaderNodeMixRGB")
    nt.links.new(m2.outputs["Color"], m3.inputs["Color1"])
    m3.inputs["Color2"].default_value = (*palette["high"], 1.0)
    bfac = nt.nodes.new("ShaderNodeMath"); bfac.operation = "MULTIPLY"; bfac.inputs[1].default_value = 0.45
    nt.links.new(sep.outputs["Blue"], bfac.inputs[0])
    nt.links.new(bfac.outputs["Value"], m3.inputs["Fac"])
    m4 = nt.nodes.new("ShaderNodeMixRGB")
    nt.links.new(m3.outputs["Color"], m4.inputs["Color1"])
    m4.inputs["Color2"].default_value = (*palette["lichen"], 1.0)
    afac = nt.nodes.new("ShaderNodeMath"); afac.operation = "MULTIPLY"; afac.inputs[1].default_value = 0.55
    nt.links.new(attr.outputs["Alpha"], afac.inputs[0])   # 地衣（顶点色 A 通道）
    nt.links.new(afac.outputs["Value"], m4.inputs["Fac"])
    nt.links.new(m4.outputs["Color"], bsdf.inputs["Base Color"])

    # roughness 由特征驱动：裂隙更深 → 更粗糙；皮孔缝更光
    rb = nt.nodes.new("ShaderNodeMath"); rb.operation = "MULTIPLY_ADD"
    rb.inputs[1].default_value = rough["deep"] - rough["base"]
    rb.inputs[2].default_value = rough["base"]
    nt.links.new(sep.outputs["Red"], rb.inputs[0])
    rs = nt.nodes.new("ShaderNodeMath"); rs.operation = "MULTIPLY_ADD"
    rs.inputs[1].default_value = -(rough["base"] - rough["lent"])
    rs.inputs[2].default_value = 0.0
    nt.links.new(sep.outputs["Green"], rs.inputs[0])
    add = nt.nodes.new("ShaderNodeMath"); add.operation = "ADD"
    nt.links.new(rb.outputs["Value"], add.inputs[0])
    nt.links.new(rs.outputs["Value"], add.inputs[1])
    nt.links.new(add.outputs["Value"], bsdf.inputs["Roughness"])

    tgt = nt.nodes.new("ShaderNodeTexImage")
    tgt.name = "BAKE_TARGET"
    tgt.image = target_img
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _mat_low(name, target_img):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tgt = nt.nodes.new("ShaderNodeTexImage")
    tgt.name = "BAKE_TARGET"
    tgt.image = target_img
    nt.links.new(tgt.outputs["Color"], out.inputs["Surface"])
    return mat


def _bake(obj, img, btype, high=None, **kw):
    mat = obj.data.materials[0]
    nt = mat.node_tree
    tgt = nt.nodes["BAKE_TARGET"]
    tgt.image = img
    nt.nodes.active = tgt
    for o in bpy.context.scene.objects:
        o.select_set(False)
    if high is not None:
        high.select_set(True)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.bake(type=btype, **kw)


def _save(img, path):
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    print("  →", path)


def main():
    a = _args()
    texdir = a.texdir if os.path.isabs(a.texdir) else os.path.join(ROOT, a.texdir)
    outdir = a.outdir if os.path.isabs(a.outdir) else os.path.join(ROOT, a.outdir)
    meta = json.load(open(os.path.join(texdir, "meta.json"), encoding="utf-8"))
    npz = np.load(os.path.join(texdir, "feats.npz"))
    def _s2l(c):
        return [float(v) ** 2.2 for v in c]        # sRGB → 线性（Blender 的 Base Color 是线性）
    palette = {k: _s2l(v) for k, v in meta["palette"].items()}
    prm = meta.get("params", {})
    rough = dict(base=float(prm.get("rough_base", 0.55)),
                 deep=float(prm.get("rough_deep", 0.78)),
                 lent=float(prm.get("rough_lent", 0.44)))
    fd = max(1e-3, float(meta.get("fissure_depth_mm", 2.0)))

    tu, tv = meta["tile_mm_u"] / 1000.0, meta["tile_mm_v"] / 1000.0
    radius = tu / (2 * math.pi)          # 周长 = tile 宽 ⇒ u 0-1 正好一个 tile
    H = tv
    px_u, px_v = meta["px_u"], meta["px_v"]
    res = tuple(int(v) for v in a.res.split("x"))

    PE._clear_scene()

    # ---------- ① 高模 ----------
    seg_u, seg_v = a.seg_u, a.seg_v
    hi = _cylinder("bark_high", seg_u, seg_v, radius, H)
    # 顶点色：几何特征
    me = hi.data
    ca = me.color_attributes.new(name="feat", type="BYTE_COLOR", domain="POINT")
    nv = (seg_v + 1) * seg_u
    vi = np.arange(nv)
    uu = (vi % seg_u) / seg_u
    vv = (vi // seg_u) / seg_v
    pix = np.minimum(px_u - 1, (uu * px_u).astype(np.int32))
    piy = np.minimum(px_v - 1, (vv * px_v).astype(np.int32))
    R = np.clip(npz["fissure"][piy, pix] / fd, 0, 1)
    G = np.clip(npz["lent_open"][piy, pix], 0, 1)
    Bn = np.clip(npz["lenticel"][piy, pix], 0, 1)
    A = np.clip(npz["lichen"][piy, pix], 0, 1)
    rgba = np.stack([R, G, Bn, A], 1).astype(np.float32)
    ca.data.foreach_set("color", rgba.ravel())

    # 位移（真几何）→ apply 成高模网格
    tex = bpy.data.textures.new("bark_height", "IMAGE")
    tex.image = _img(os.path.join(texdir, "height.png"), True)
    md = hi.modifiers.new("displace", "DISPLACE")
    md.texture = tex
    md.texture_coords = "UV"
    md.uv_layer = "UVMap"
    md.mid_level = 0.5
    md.strength = 2.0 * float(meta["height_abs_mm"]) / 1000.0
    bpy.context.view_layer.objects.active = hi
    hi.select_set(True)
    bpy.ops.object.modifier_apply(modifier=md.name)
    print("[bark_bake] 高模 %d 顶点 / %d 面，位移已 apply" % (len(me.vertices), len(me.polygons)))

    # ---------- ② 低模 ----------
    lo = _cylinder("bark_low", a.low_u, a.low_v, radius, H)
    lo.location = (0, 0, 0)

    # ---------- ③ 烘焙 ----------
    PE._setup_render(res=res, engine="CYCLES", samples=a.samples, exposure=0.0)
    PE.setup_cycles_device(a.device)
    try:
        bpy.context.scene.render.bake.margin = 8
    except Exception:
        pass
    # AO 的遮蔽半径：与树皮特征深度同量级（cm 级），否则裂隙全黑、整体糊
    try:
        bpy.context.scene.world.light_settings.distance = 0.05
    except Exception:
        pass

    i_albedo = bpy.data.images.new("baked_albedo", width=res[0], height=res[1], alpha=False)
    i_normal = bpy.data.images.new("baked_normal", width=res[0], height=res[1], alpha=False)
    i_ao = bpy.data.images.new("baked_ao", width=res[0], height=res[1], alpha=False)
    i_rough = bpy.data.images.new("baked_rough", width=res[0], height=res[1], alpha=False)
    for im, nc in ((i_normal, True), (i_ao, True), (i_rough, True)):
        try:
            im.colorspace_settings.name = "Non-Color"
        except Exception:
            pass

    hi.data.materials.append(_mat_high("m_high", palette, rough, i_albedo, fd,
                                       np.clip(Bn.max(), 1e-3, 1), np.clip(npz["granule"].max(), 1e-3, 1)))
    lo.data.materials.append(_mat_low("m_low", i_normal))

    _bake(hi, i_albedo, "DIFFUSE", pass_filter={"COLOR"})
    _save(i_albedo, os.path.join(outdir, "bark_baked_albedo.png"))
    _bake(hi, i_rough, "ROUGHNESS")
    _save(i_rough, os.path.join(outdir, "bark_baked_rough.png"))
    sc = bpy.context.scene
    sc.cycles.samples = 160          # AO 需要更多采样，否则竖条噪点
    _bake(hi, i_ao, "AO")
    sc.cycles.samples = a.samples
    _save(i_ao, os.path.join(outdir, "bark_baked_ao.png"))
    _bake(lo, i_normal, "NORMAL", high=hi, use_selected_to_active=True,
          cage_extrusion=0.02, max_ray_distance=0.12, normal_space="TANGENT")
    _save(i_normal, os.path.join(outdir, "bark_baked_normal.png"))

    # 高模资产留档（可查/可复用）
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(outdir, "bark_highpoly.blend"))
    print("[bark_bake] 高模已存 bark_highpoly.blend")

    # ---------- ④ 验收渲染：左 = 高模（真几何） / 右 = 低模 + 烘焙贴图 ----------
    gap = 0.24
    hi.location = (-gap / 2, 0, 0)
    lo.location = (gap / 2, 0, 0)
    lo.data.materials.clear()
    mb = bpy.data.materials.new("m_baked")
    mb.use_nodes = True
    nt = mb.node_tree
    nt.nodes.clear()
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    uv = nt.nodes.new("ShaderNodeUVMap")
    ta = nt.nodes.new("ShaderNodeTexImage"); ta.image = i_albedo
    tn = nt.nodes.new("ShaderNodeTexImage"); tn.image = i_normal
    tr = nt.nodes.new("ShaderNodeTexImage"); tr.image = i_rough
    tao = nt.nodes.new("ShaderNodeTexImage"); tao.image = i_ao
    nm = nt.nodes.new("ShaderNodeNormalMap")
    for n in (ta, tn, tr, tao):
        nt.links.new(uv.outputs["UV"], n.inputs["Vector"])
    nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    nt.links.new(tr.outputs["Color"], b.inputs["Roughness"])
    # AO 乘进 albedo（烘焙出的遮蔽直接进颜色，省一张贴图也可直接留独立通道）
    mul = nt.nodes.new("ShaderNodeMixRGB")
    mul.blend_type = "MULTIPLY"
    mul.inputs["Fac"].default_value = 0.40
    nt.links.new(ta.outputs["Color"], mul.inputs["Color1"])
    nt.links.new(tao.outputs["Color"], mul.inputs["Color2"])
    nt.links.new(mul.outputs["Color"], b.inputs["Base Color"])
    nt.links.new(b.outputs["BSDF"], o.inputs["Surface"])
    lo.data.materials.append(mb)

    view_m = 0.52
    cam_d = bpy.data.cameras.new("cam")
    cam = bpy.data.objects.new("cam", cam_d)
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera = cam
    cam_d.lens = 85.0
    cam_d.clip_start = 0.001
    dist = view_m * cam_d.lens / 36.0
    cam.location = (0.0, -dist, H * 0.5)
    cam.rotation_euler = (Vector((0.0, 0.0, H * 0.5)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    PE._setup_world(strength=1.2)
    PE._setup_lights(Vector((0, 0, H * 0.5)), Vector((gap, 0.12, H)))
    PE._setup_render(res=(1500, 900), engine="CYCLES", samples=a.samples, exposure=0.0)
    PE.setup_cycles_device(a.device)
    bpy.context.scene.render.film_transparent = False
    png = os.path.join(outdir, "bark_hp_vs_baked.png")
    bpy.context.scene.render.filepath = png
    bpy.ops.render.render(write_still=True)
    print("[bark_bake] 验收图", png)


main()
