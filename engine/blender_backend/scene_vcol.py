# -*- coding: utf-8 -*-
"""Blender 场景：**纯顶点着色**花瓣（无任何贴图）。

材质由顶点属性驱动：
    Col   → Base Color
    rough → Roughness
    spec  → Specular IOR Level
    sheen → Sheen Weight
    trans → Subsurface Weight（薄处透光）
    tint  → Subsurface Radius（透光色）

调用：
    blender.sh -b --factory-startup -P engine/blender_backend/scene_vcol.py -- \
        --input x.json --out y.png --res 1024 --samples 256
"""
import argparse
import json
import math
import sys

import bpy
import bmesh


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--res", type=int, default=1024)
    p.add_argument("--samples", type=int, default=256)
    p.add_argument("--engine", default="CYCLES")
    p.add_argument("--exposure", type=float, default=0.0)
    p.add_argument("--yaw", type=float, default=0.0, help="绕 Y 轴旋转角度(度)")
    p.add_argument("--save-blend", default=None)
    p.add_argument("--glb", default=None)
    return p.parse_args(argv)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for blk in (bpy.data.meshes, bpy.data.materials, bpy.data.objects,
                bpy.data.lights, bpy.data.cameras, bpy.data.images):
        for it in list(blk):
            blk.remove(it)


def build_mesh(d):
    me = bpy.data.meshes.new("petal")
    me.from_pydata([tuple(v) for v in d["positions"]], [], [tuple(f) for f in d["faces"]])
    me.update()

    bm = bmesh.new(); bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    me.update()

    # UV
    uv = me.uv_layers.new(name="UVMap")
    uvs = d["uvs"]
    for poly in me.polygons:
        for li in poly.loop_indices:
            vi = me.loops[li].vertex_index
            uv.data[li].uv = (uvs[vi][0], uvs[vi][1])

    # 顶点色 albedo（POINT 域 FLOAT_COLOR）：RGB = 顶点色，A = flex 摆幅权重
    n = len(d["positions"])
    col = me.color_attributes.new(name="Col", type='FLOAT_COLOR', domain='POINT')
    alb = d["albedo"]
    _fl = d.get("flex")
    for i in range(n):
        c = alb[i]
        a = float(_fl[i]) if _fl is not None else 0.0
        col.data[i].color = (c[0], c[1], c[2], a)
    try:
        me.color_attributes.active_color_index = 0
        me.color_attributes.render_color_index = 0
    except Exception:
        pass

    # 标量属性
    for key in ("rough", "trans", "sheen", "spec", "flex"):
        if key not in d:
            continue
        at = me.attributes.new(name=key, type='FLOAT', domain='POINT')
        vals = d[key]
        for i in range(n):
            at.data[i].value = float(vals[i])

    # tint 作为颜色属性
    if "tint" in d:
        tc = me.color_attributes.new(name="tint", type='FLOAT_COLOR', domain='POINT')
        for i in range(n):
            c = d["tint"][i]
            tc.data[i].color = (c[0], c[1], c[2], 1.0)

    # 双面材质索引
    side = d.get("side") or []
    if side:
        for poly in me.polygons:
            vi = me.loops[poly.loop_start].vertex_index
            poly.material_index = int(side[vi]) if vi < len(side) else 0

    for poly in me.polygons:
        poly.use_smooth = True

    obj = bpy.data.objects.new("petal", me)
    bpy.context.collection.objects.link(obj)
    return obj


def _attr(nodes, name):
    n = nodes.new("ShaderNodeAttribute")
    n.attribute_name = name
    n.location = (-600, 0)
    return n


def build_material(name, dflt_albedo):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial"); out.location = (400, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled"); bsdf.location = (120, 0)

    a_col = _attr(nodes, "Col"); a_col.location = (-620, 300)

    links.new(a_col.outputs["Color"], bsdf.inputs["Base Color"])

    def drive(aname, sock, out_name="Fac", loc=(-620, 0)):
        a = _attr(nodes, aname); a.location = loc
        if sock in bsdf.inputs:
            links.new(a.outputs[out_name], bsdf.inputs[sock])

    drive("rough", "Roughness", "Fac", (-620, 120))
    drive("spec", "Specular IOR Level", "Fac", (-620, -40))
    drive("sheen", "Sheen Weight", "Fac", (-620, -200))
    drive("trans", "Subsurface Weight", "Fac", (-620, -360))

    # 透光色 → Subsurface Radius（颜色转向量）
    a_tint = _attr(nodes, "tint"); a_tint.location = (-620, -520)
    if "Subsurface Radius" in bsdf.inputs:
        links.new(a_tint.outputs["Color"], bsdf.inputs["Subsurface Radius"])
    if "Subsurface Scale" in bsdf.inputs:
        bsdf.inputs["Subsurface Scale"].default_value = 0.05   # mm 级（网格单位）
    if "Sheen Roughness" in bsdf.inputs:
        bsdf.inputs["Sheen Roughness"].default_value = _dv("blender.scene_vcol.sheen_roughness")
    if "IOR" in bsdf.inputs:
        bsdf.inputs["IOR"].default_value = _dv("blender.scene_vcol.tissue_ior")

    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def add_area(name, loc, rot, size, energy, color):
    ld = bpy.data.lights.new(name, 'AREA')
    ld.energy = energy; ld.size = size; ld.color = color
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc; ob.rotation_euler = rot
    bpy.context.collection.objects.link(ob)


def build_lights(L):
    s = L / _dv("blender.scene_vcol.camera_len_div")
    add_area("Key", (-55 * s, 40 * s, 85 * s),
             (math.radians(28), 0, math.radians(-32)), _dv("blender.scene_vcol.key_scale") * s, _dv("blender.scene_vcol.key_power") * s * s, tuple(_dv("blender.scene_vcol.key_color")))
    add_area("Fill", (70 * s, 30 * s, 55 * s),
             (math.radians(42), 0, math.radians(52)), _dv("blender.scene_vcol.fill_scale") * s, _dv("blender.scene_vcol.fill_power") * s * s, tuple(_dv("blender.scene_vcol.fill_color")))
    add_area("Rim", (5 * s, -20 * s, -70 * s),
             (math.radians(160), 0, math.radians(6)), _dv("blender.scene_vcol.rim_scale") * s, _dv("blender.scene_vcol.rim_power") * s * s, tuple(_dv("blender.scene_vcol.rim_color")))
    world = bpy.data.worlds.new("W"); bpy.context.scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (*_dv("blender.scene_vcol.bg_color"), 1.0)
    bg.inputs[1].default_value = _dv("blender.scene_vcol.bg_strength")


def build_camera(L):
    cd = bpy.data.cameras.new("Cam"); cd.lens = 85
    ob = bpy.data.objects.new("Cam", cd)
    bpy.context.collection.objects.link(ob)
    bpy.context.scene.camera = ob
    cy, dist = L * 0.5, L * _dv("blender.scene_vcol.camera_dist_ratio")
    ob.location = (0.0, cy, dist)
    ob.rotation_euler = (0.0, 0.0, 0.0)


def setup_render(args, exposure):
    sc = bpy.context.scene
    sc.render.engine = args.engine
    sc.render.resolution_x = args.res
    sc.render.resolution_y = args.res
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = 'RGBA'
    if args.engine == 'CYCLES':
        prefs = bpy.context.preferences.addons.get("cycles")
        if prefs:
            cp = prefs.preferences
            try:
                cp.compute_device_type = 'METAL'
                cp.get_devices()
                for d in cp.devices:
                    d.use = (d.type != 'CPU')
            except Exception:
                pass
        sc.cycles.samples = args.samples
        sc.cycles.use_denoising = True
        sc.cycles.device = 'GPU'
        sc.cycles.max_bounces = 8
        sc.cycles.transmission_bounces = 8
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.look = 'None'
    sc.view_settings.exposure = exposure


def simplify_material_for_glb(tex):
    """导出前换成简化 Principled：贴图**直连**，导出器才认。

    glTF 导出器只识别简单连接；复杂 Mix 链会导致贴图整个丢失
    （playbook §4 已知坑）。
    """
    mat = bpy.data.materials.new("petal_glb")
    mat.use_nodes = True
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial"); out.location = (400, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled"); bsdf.location = (120, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    if tex.get("albedo"):
        im = bpy.data.images.load(tex["albedo"], check_existing=True)
        im.colorspace_settings.name = 'sRGB'
        t = nodes.new("ShaderNodeTexImage"); t.image = im; t.location = (-400, 200)
        links.new(t.outputs["Color"], bsdf.inputs["Base Color"])

    if tex.get("normal"):
        im = bpy.data.images.load(tex["normal"], check_existing=True)
        im.colorspace_settings.name = 'Non-Color'
        t = nodes.new("ShaderNodeTexImage"); t.image = im; t.location = (-600, -150)
        nm = nodes.new("ShaderNodeNormalMap"); nm.location = (-350, -150)
        links.new(t.outputs["Color"], nm.inputs["Color"])
        links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])

    if "Metallic" in bsdf.inputs:
        bsdf.inputs["Metallic"].default_value = 0.0
    if "Roughness" in bsdf.inputs:
        bsdf.inputs["Roughness"].default_value = _dv("blender.scene_vcol.mat_roughness")
    if "IOR" in bsdf.inputs:
        bsdf.inputs["IOR"].default_value = _dv("blender.scene_vcol.tissue_ior")
    return mat


def export_glb(path, tex=None):
    # 仅在有贴图时才换简化材质；纯顶点色直接用原材质（保留 sheen 等）
    if tex and any(v for v in tex.values()):
        simple = simplify_material_for_glb(tex)
        for obj in bpy.data.objects:
            if obj.type == 'MESH':
                obj.data.materials.clear()
                obj.data.materials.append(simple)
                for poly in obj.data.polygons:
                    poly.material_index = 0
        print("GLB: 已切换到简化材质")

    for obj in bpy.data.objects:
        if obj.type == 'MESH':
            obj.scale = (0.001, 0.001, 0.001)   # 数学常数：mm → m
            obj.rotation_euler = (math.radians(90.0), 0.0, 0.0)   # 结构常数：+Y→+Z
            obj.location = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.export_scene.gltf(filepath=path, export_format='GLB',
                              use_selection=False, export_apply=True,
                              export_yup=True, export_materials='EXPORT',
                              export_vertex_color='MATERIAL',
                              export_cameras=False, export_lights=False)
    print("GLB_OK %s" % path)


# ---- 数据层缺省值 ----
_DEF_PATH = Path(__file__).resolve().parent.parent.parent / "schemas" / "_param_defaults.json"
try:
    with open(_DEF_PATH, encoding="utf-8") as _f:
        _DEF = json.load(_f)
except Exception:
    _DEF = {}


def _dv(key, fallback=None):
    return _DEF.get(key, fallback)


def main():
    args = parse_args()
    d = json.load(open(args.input, encoding="utf-8"))
    clear_scene()
    obj = build_mesh(d["mesh"])
    mo = {"albedo": d.get("tex_albedo"),
          "normal": d.get("tex_normal"),
          "thickness": d.get("tex_thickness")}
    obj.data.materials.append(build_material("petal", mo))
    for poly in obj.data.polygons:
        poly.material_index = 0
    for m in obj.data.materials:
        m.use_backface_culling = False

    L = d.get("length_mm", _dv("blender.scene_vcol.length_mm"))
    build_lights(L); build_camera(L)
    setup_render(args, args.exposure)

    if abs(args.yaw) > 1e-6:
        import math as _m
        obj.rotation_euler = (_m.radians(args.yaw), 0.0, 0.0)   # 绕 X 倾斜，露出沟槽
        bpy.context.view_layer.update()

    if args.save_blend:
        bpy.ops.wm.save_as_mainfile(filepath=args.save_blend)
    bpy.context.scene.render.filepath = args.out
    bpy.ops.render.render(write_still=True)
    print("RENDER_OK %s" % args.out)
    if args.glb:
        export_glb(args.glb, tex=mo)


if __name__ == "__main__":
    main()
